"""Micrófono Relay Pro: interfaz y dispositivos de audio."""
import json, os, pathlib, socket, tkinter as tk
from tkinter import ttk, messagebox
import numpy as np
import sounddevice as sd
import core

CFG = pathlib.Path(os.getenv("APPDATA", pathlib.Path.home())) / "MicroRelayPro.json"

def devices(kind):
    apis = sd.query_hostapis()
    return {d["name"]: i for i, d in enumerate(sd.query_devices())
            if d[f"max_{kind}_channels"] > 0
            and (os.name != "nt" or apis[d["hostapi"]]["name"] == "MME")}

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Micrófono Relay Pro")
        self.resizable(False, False)
        try:
            self.cfg = json.loads(CFG.read_text("utf-8"))
        except (OSError, ValueError):
            self.cfg = {}
        self.node = self.stream = None
        self.level, self.gain, self.muted = 0.0, 1.0, False
        f = ttk.Frame(self, padding=16)
        f.grid()
        self.mode = tk.StringVar(value=self.cfg.get("mode", "send"))
        self.name = tk.StringVar(value=self.cfg.get("name", socket.gethostname()))
        self.code = tk.StringVar(value=self.cfg.get("code", ""))
        self.host = tk.StringVar(value=self.cfg.get("host", ""))
        self.rate = tk.StringVar(value=self.cfg.get("rate", "48000"))
        self.stereo = tk.BooleanVar(value=self.cfg.get("stereo", False))
        self.buf = tk.IntVar(value=self.cfg.get("buf", 40))
        def row(r, text, widget):
            ttk.Label(f, text=text).grid(row=r, column=0, sticky="w", pady=3)
            widget.grid(row=r, column=1, sticky="ew", pady=3)
            return widget
        modes = ttk.Frame(f)
        for text, value in (("ENVIAR AUDIO", "send"), ("RECIBIR AUDIO", "recv")):
            ttk.Radiobutton(modes, text=text, value=value, variable=self.mode,
                            command=self.change_mode).pack(side="left", padx=6)
        modes.grid(row=0, column=0, columnspan=2)
        row(1, "Nombre de esta PC", ttk.Entry(f, textvariable=self.name))
        self.dev = row(2, "Dispositivo de audio", ttk.Combobox(f, width=36, state="readonly"))
        row(3, "Código de emparejamiento", ttk.Entry(f, textvariable=self.code))
        self.peers = row(4, "IP de la receptora", ttk.Combobox(f, textvariable=self.host))
        self.search = row(5, "", ttk.Button(f, text="Buscar en la red local", command=self.find))
        row(6, "Calidad (Hz)", ttk.Combobox(f, textvariable=self.rate, state="readonly",
                                           values=("16000", "44100", "48000")))
        row(7, "Estéreo", ttk.Checkbutton(f, variable=self.stereo))
        row(8, "Búfer (ms)", ttk.Spinbox(f, from_=10, to=300, increment=10, textvariable=self.buf))
        vol = row(9, "Volumen", ttk.Scale(f, from_=0, to=2, command=lambda v: setattr(self, "gain", float(v))))
        vol.set(1)
        self.meter = row(10, "Nivel de audio", ttk.Progressbar(f, maximum=100))
        self.start_btn = row(11, "", ttk.Button(f, command=self.toggle))
        self.mute_btn = row(12, "", ttk.Button(f, text="Silenciar", command=self.mute))
        self.status = tk.Label(f, text="Detenido", font=("Segoe UI", 11, "bold"), wraplength=420)
        self.status.grid(row=13, column=0, columnspan=2, pady=8)
        self.change_mode()
        self.protocol("WM_DELETE_WINDOW", lambda: (self.stop(), self.destroy()))
        self.tick()

    def change_mode(self):
        self.stop()
        send = self.mode.get() == "send"
        found = devices("input" if send else "output")
        self.map = found
        self.dev["values"] = list(found)
        cable = next((n for n in found if "CABLE Input" in n), None)
        saved = self.cfg.get("dev_" + self.mode.get())
        self.dev.set(saved if saved in found else (not send and cable) or next(iter(found), ""))
        for w in (self.peers, self.search):
            w["state"] = "normal" if send else "disabled"
        if not send and not self.code.get():
            self.code.set(core.new_code())
        self.start_btn["text"] = "Iniciar transmisión" if send else "Activar recepción"

    def find(self):
        found = core.discover()
        self.peers["values"] = list(found)
        if found:
            self.host.set(next(iter(found)))
        messagebox.showinfo("Búsqueda", "\n".join(f"{n}: {ip}" for ip, n in found.items())
                            or "No se encontró ninguna receptora activa.")

    def toggle(self):
        if self.node:
            return self.stop()
        try:
            if len(self.code.get().strip()) < 10:
                raise ValueError("El código debe tener 10 caracteres (lo genera la receptora).")
            self.buf_ms = max(10, self.buf.get())
            index = self.map[self.dev.get()]
            if self.mode.get() == "send":
                rate = int(self.rate.get())
                ch = min(2 if self.stereo.get() else 1,
                         sd.query_devices(index)["max_input_channels"])
                if not self.host.get().strip():
                    raise ValueError("Escribe la IP de la receptora.")
                self.node = core.Sender(self.code.get(), self.name.get(), self.host.get().strip(), rate, ch)
                self.stream = sd.RawInputStream(rate, rate // 200, index, ch, "int16",
                                                latency="low", callback=self.capture)
                self.stream.start()
            else:
                self.node = core.Receiver(self.code.get(), self.name.get(),
                                          lambda r, c: self.after(0, self.open_output, r, c))
                self.node.buffer.target_ms = self.buf_ms
                self.output_index = index
            self.node.start()
            self.start_btn["text"] = "Desconectar"
            self.save()
        except Exception as e:
            self.stop()
            messagebox.showerror("Error", str(e))

    def scale(self, raw):
        audio = np.frombuffer(raw, np.int16).astype(np.float32) * self.gain
        audio = np.clip(audio, -32768, 32767).astype(np.int16)
        self.level = float(np.abs(audio).max(initial=0)) / 327.68
        return audio.tobytes()

    def capture(self, data, frames, time_info, status):
        pcm = self.scale(bytes(data))
        if not self.muted and self.node:
            self.node.send_audio(pcm)

    def open_output(self, rate, channels):
        if not self.node:
            return
        self.close_stream()
        def play(out, frames, time_info, status):
            out[:] = self.scale(self.node.buffer.pull(len(out)) if self.node else bytes(len(out)))
        try:
            self.stream = sd.RawOutputStream(rate, rate // 200, self.output_index, channels,
                                             "int16", latency="low", callback=play)
            self.stream.start()
        except Exception as e:
            self.stop()
            messagebox.showerror("Error de audio", str(e))

    def mute(self):
        self.muted = not self.muted
        self.mute_btn["text"] = "Reanudar" if self.muted else "Silenciar"

    def close_stream(self):
        if self.stream:
            self.stream.close()
            self.stream = None

    def stop(self):
        node, self.node = self.node, None
        self.close_stream()
        if node:
            node.close()
        self.level = 0
        if hasattr(self, "start_btn"):
            self.start_btn["text"] = "Iniciar transmisión" if self.mode.get() == "send" else "Activar recepción"

    def tick(self):
        n, text, color = self.node, "Detenido", "gray"
        if n and self.stream and not self.stream.active:
            self.stop()
            n, text = None, "Se perdió el dispositivo de audio. Vuelve a iniciar."
        if isinstance(n, core.Sender):
            if not n.connected:
                text, color = "Conectando con la receptora…", "orange"
            elif self.muted:
                text, color = "Conectado · SILENCIADO", "orange"
            else:
                text, color = f"● TRANSMITIENDO MICRÓFONO · ida y vuelta {n.rtt:.0f} ms", "red"
        elif n:
            if n.connected:
                loss = 100 * n.lost / max(1, n.lost + n.received)
                text, color = f"Recibiendo de {n.peer} · pérdida {loss:.1f} % · búfer {self.buf_ms} ms", "green"
            else:
                text, color = f"Esperando emisora (puerto UDP {core.PORT})…", "orange"
        self.status.config(text=text, fg=color)
        self.meter["value"] = self.level
        self.after(100, self.tick)

    def save(self):
        self.cfg.update(mode=self.mode.get(), name=self.name.get(), code=self.code.get(),
                        host=self.host.get(), rate=self.rate.get(),
                        stereo=self.stereo.get(), buf=self.buf_ms)
        self.cfg["dev_" + self.mode.get()] = self.dev.get()
        try:
            CFG.write_text(json.dumps(self.cfg), "utf-8")
        except OSError:
            pass

if __name__ == "__main__":
    App().mainloop()
