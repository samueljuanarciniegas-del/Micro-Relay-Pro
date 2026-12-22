"""Red, cifrado y búfer de audio (sin dependencias de hardware)."""
import hashlib, hmac, os, secrets, socket, struct, threading, time
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PORT = 50555
HELLO, WELCOME, AUDIO, PING, PONG = (bytes([i]) for i in range(1, 6))
DISCOVER = b"MRP?"

def new_code():
    return "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(10))

def master_key(code):
    return hashlib.scrypt(code.strip().upper().encode(), salt=b"MicroRelayPro-v1", n=2**14, r=8, p=1, dklen=32)

def seal(key, kind, data):
    nonce = os.urandom(12)
    return kind + nonce + AESGCM(key).encrypt(nonce, data, kind)

def unseal(key, packet):
    try:
        return AESGCM(key).decrypt(packet[1:13], packet[13:], packet[:1])
    except (InvalidTag, ValueError):
        return None

class JitterBuffer:
    def __init__(self, target_ms=40):
        self.target_ms, self.lock = target_ms, threading.Lock()
        self.reset(48000, 1)
    def reset(self, rate, channels):
        with self.lock:
            self.bps = rate * channels * 2
            self.data, self.filling = bytearray(), True
    def push(self, pcm):
        with self.lock:
            self.data += pcm
            target = self.bps * self.target_ms // 1000
            if len(self.data) > target * 3 + len(pcm):
                cut = len(self.data) - target
                del self.data[:cut - cut % 4]
    def pull(self, n):
        with self.lock:
            if self.filling and len(self.data) < self.bps * self.target_ms // 1000:
                return bytes(n)
            out = bytes(self.data[:n])
            del self.data[:n]
            self.filling = len(out) < n
            return out.ljust(n, b"\\0")

class Node:
    def __init__(self, code, port):
        self.key = master_key(code)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("", port))
        self.sock.settimeout(0.2)
        self.running = True
        self.thread = threading.Thread(target=self._loop, daemon=True)
    def start(self):
        self.thread.start()
    def close(self):
        self.running = False
        # A stream may fail before start() is reached; joining an unstarted
        # thread raises RuntimeError and hides the original audio error.
        if self.thread.ident is not None:
            self.thread.join(1)
        try:
            self.sock.close()
        except OSError:
            pass
    def _send(self, data, addr):
        try:
            self.sock.sendto(data, addr)
        except OSError:
            pass
    def _loop(self):
        while self.running:
            try:
                packet, addr = self.sock.recvfrom(4096)
            except OSError:
                packet = None
            if packet:
                self.handle(packet, addr)
            self.tick()
    def tick(self):
        pass

class Receiver(Node):
    def __init__(self, code, name, on_format=lambda r, c: None, port=PORT):
        super().__init__(code, port)
        self.name, self.on_format = name, on_format
        self.buffer = JitterBuffer()
        self.pending, self.session, self.peer = {}, None, ""
        self.last = self.seq = self.received = self.lost = 0
    @property
    def connected(self):
        return time.time() - self.last < 3
    def handle(self, p, addr):
        if p == DISCOVER:
            return self._send(b"MRP!" + self.name.encode()[:60], addr)
        if p[:1] == HELLO:
            d = unseal(self.key, p)
            if d is None or len(d) < 21:
                return
            sid, rate, ch = struct.unpack("!16sIB", d[:21])
            if rate not in (16000, 44100, 48000) or ch not in (1, 2):
                return
            challenge = os.urandom(16)
            key = hmac.new(self.key, sid + challenge, "sha256").digest()
            if len(self.pending) > 8:
                self.pending.clear()
            self.pending[addr] = (key, rate, ch, d[21:].decode(errors="replace"))
            return self._send(seal(self.key, WELCOME, sid + challenge), addr)
        kind, d = p[:1], None
        if self.session and addr == self.session[0]:
            d = unseal(self.session[1], p)
        if d is None and addr in self.pending:
            key, rate, ch, name = self.pending[addr]
            d = unseal(key, p)
            if d is None or (self.connected and self.session[0][0] != addr[0]):
                return
            del self.pending[addr]
            self.session, self.peer, self.seq = (addr, key), name, 0
            self.buffer.reset(rate, ch)
            self.on_format(rate, ch)
        if d is None:
            return
        self.last = time.time()
        if kind == AUDIO:
            # Ignore malformed or empty audio frames instead of killing the
            # UDP worker with struct.error.
            if len(d) <= 4 or (len(d) - 4) % 2:
                return
            seq = struct.unpack("!I", d[:4])[0]
            if seq <= self.seq:
                return
            self.lost += seq - self.seq - 1 if self.seq else 0
            self.seq, self.received = seq, self.received + 1
            self.buffer.push(d[4:])
        elif kind == PING:
            if len(d) != 8:
                return
            self._send(seal(self.session[1], PONG, d), addr)

class Sender(Node):
    def __init__(self, code, name, host, rate=48000, channels=1, port=PORT):
        super().__init__(code, 0)
        self.addr = (socket.gethostbyname(host), port)
        self.name, self.rate, self.channels = name, rate, channels
        self.sid, self.session = os.urandom(16), None
        self.seq = self.rtt = self.last = self.next = 0
    @property
    def connected(self):
        return self.session is not None and time.time() - self.last < 3
    def tick(self):
        now = time.time()
        if now < self.next:
            return
        self.next = now + 1
        if self.connected:
            self._send(seal(self.session, PING, struct.pack("!d", now)), self.addr)
        else:
            self.sid, self.session = os.urandom(16), None
            head = struct.pack("!16sIB", self.sid, self.rate, self.channels)
            self._send(seal(self.key, HELLO, head + self.name.encode()[:60]), self.addr)
    def handle(self, p, addr):
        if p[:1] == WELCOME:
            d = unseal(self.key, p)
            if d and d[:16] == self.sid and self.session is None:
                self.session = hmac.new(self.key, d, "sha256").digest()
                self.seq, self.last, self.next = 0, time.time(), 0
        elif p[:1] == PONG and self.session:
            d = unseal(self.session, p)
            if d is not None and len(d) == 8:
                self.last = time.time()
                self.rtt = (self.last - struct.unpack("!d", d)[0]) * 1000
    def send_audio(self, pcm):
        session = self.session
        if session and self.connected:
            self.seq += 1
            self._send(seal(session, AUDIO, struct.pack("!I", self.seq) + pcm), self.addr)

def discover(timeout=0.8, port=PORT):
    """Busca receptoras en la LAN. Devuelve {ip: nombre}."""
    found, end = {}, time.time() + timeout
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.settimeout(0.2)
        try:
            s.sendto(DISCOVER, ("255.255.255.255", port))
        except OSError:
            return found
        while time.time() < end:
            try:
                data, addr = s.recvfrom(128)
                if data[:4] == b"MRP!":
                    found[addr[0]] = data[4:].decode(errors="replace")
            except OSError:
                pass
    return found
