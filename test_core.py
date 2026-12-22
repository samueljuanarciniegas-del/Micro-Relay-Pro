import time, core

def wait(cond, s=5):
    end = time.time() + s
    while not cond() and time.time() < end:
        time.sleep(0.02)
    assert cond()

def test_link_and_reconnect():
    code, port = core.new_code(), 50999
    pcm = b"\x01\x02" * 240
    for _ in range(2):
        r = core.Receiver(code, "RX", port=port); r.buffer.target_ms = 10; r.start()
        if _ == 0:
            s = core.Sender(code, "TX", "127.0.0.1", port=port); s.start()
        wait(lambda: s.connected)
        def got():
            s.send_audio(pcm); return r.received > 3
        wait(got)
        assert r.buffer.pull(len(pcm)) == pcm and r.peer == "TX"
        r.close()
        wait(lambda: not s.connected, 6)
    s.close()

def test_wrong_code():
    r = core.Receiver(core.new_code(), "RX", port=50998); r.start()
    s = core.Sender(core.new_code(), "TX", "127.0.0.1", port=50998); s.start()
    time.sleep(1.5)
    assert not s.connected and not r.connected
    s.close(); r.close()

def test_close_before_start():
    # Closing after an audio-device startup failure must not mask that error.
    node = core.Receiver(core.new_code(), "RX", port=50997)
    node.close()


if __name__ == "__main__":
    test_close_before_start()
    test_link_and_reconnect()
    test_wrong_code()
    print("OK")
