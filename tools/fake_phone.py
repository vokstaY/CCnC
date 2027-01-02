"""Simulates a phone so the PC program can be tested without Android.

Run:  python tools/fake_phone.py
CCNC_FAKE_DELAY=2: answer after 2 s, CCNC_FAKE_REJECT=1: refuse ("Don't allow").
CCNC_FAKE_BURST=1: 90 frames at once (the network "hung"), then the screen is still: only sound goes on.
CCNC_FAKE_LOCK=1: at the end, report that the phone was locked.
Answers discovery, sends a test H.264 picture and a 440 Hz tone.
"""
import itertools
import math
import os
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
from fractions import Fraction
from pathlib import Path

import av
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
from ccnc import protocol as P  # noqa: E402

NAME = "Test phone"
BURST_FRAMES = 90


def tls_context() -> ssl.SSLContext:
    """A fresh self-signed certificate, like the one a phone makes for itself (needs openssl in PATH)."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    with tempfile.TemporaryDirectory() as tmp:
        cert, key = Path(tmp, "cert.pem"), Path(tmp, "key.pem")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
                        "-nodes", "-subj", "/CN=CCnC", "-days", "2", "-keyout", key, "-out", cert],
                       check=True, capture_output=True)
        ctx.load_cert_chain(cert, key)
    return ctx


def discovery_responder():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("", P.DISCOVERY_PORT))
    while True:
        data, addr = s.recvfrom(256)
        if data.startswith(b"CCNC?"):
            s.sendto(f"CCNC!|{NAME}|{P.STREAM_PORT}|0".encode(), addr)


def send(conn, lock, *packets):
    """Each packet is (type, pts, payload)."""
    with lock:
        conn.sendall(b"".join(P.PACKET_HEADER.pack(next(numbers), t, pts, len(data)) + data for t, pts, data in packets))


def serve(conn, frames_limit=None):
    global numbers
    numbers = itertools.count()
    f = conn.makefile("rb")
    assert f.read(4) == P.MAGIC
    _v, n = struct.unpack(">BH", f.read(3))
    print("PC connected:", f.read(n).decode())
    assert len(f.read(P.PEER_KEY_BYTES)) == P.PEER_KEY_BYTES
    if f.read(1) != b"\0":  # this phone is busy with the first lane and refuses the second
        f.close()
        conn.close()
        return
    time.sleep(float(os.environ.get("CCNC_FAKE_DELAY", "0")))
    if os.environ.get("CCNC_FAKE_REJECT"):
        f.close()
        conn.close()
        return
    name = NAME.encode()
    conn.sendall(P.MAGIC + struct.pack(">BH", P.VERSION, len(name)) + name + bytes([P.FLAG_AUDIO]))
    lock = threading.Lock()
    stop = threading.Event()

    opus = av.CodecContext.create("libopus", "w")
    opus.sample_rate, opus.layout, opus.format = 48000, "stereo", "s16"
    opus.open()

    def audio():
        t = 0
        while not stop.is_set():
            n = opus.frame_size
            x = (np.sin(2 * math.pi * 440 * (np.arange(t, t + n) / 48000)) * 3000).astype(np.int16)
            frame = av.AudioFrame.from_ndarray(np.repeat(x, 2).reshape(1, -1), format="s16", layout="stereo")
            frame.sample_rate, frame.pts = 48000, t
            t += n
            try:
                for pkt in opus.encode(frame):
                    send(conn, lock, (P.TYPE_AUDIO_OPUS, 0, bytes(pkt)))
                if t % 48000 < n:
                    send(conn, lock, (P.TYPE_PHONE_STATS, 0, P.PHONE_STATS.pack(5180, -55, 433, 30, 8000, 2)))
            except OSError:
                break
            time.sleep(n / 48000)

    threading.Thread(target=audio, daemon=True).start()
    w, h = 540, 960
    enc = av.CodecContext.create("libx264", "w")
    enc.width, enc.height, enc.pix_fmt = w, h, "yuv420p"
    enc.time_base = Fraction(1, 30)
    enc.options = {"tune": "zerolatency", "preset": "ultrafast", "g": "1000" if os.environ.get("CCNC_FAKE_BURST") else "60"}
    send(conn, lock, (P.TYPE_VIDEO_SIZE, 0, struct.pack(">ii", w, h)))
    i = 0
    burst = [] if os.environ.get("CCNC_FAKE_BURST") else None
    try:
        while frames_limit is None or i < frames_limit:
            img = np.zeros((h, w, 3), np.uint8)
            img[:, :] = (30, 30, 40)
            y = int((i * 8) % (h - 100))
            img[y:y + 100, 100:440] = (46, 107, 255)
            frame = av.VideoFrame.from_ndarray(img, format="rgb24")
            frame.pts = i
            for pkt in enc.encode(frame):
                t = P.TYPE_VIDEO_KEYFRAME if pkt.is_keyframe else P.TYPE_VIDEO_FRAME
                if burst is None:
                    send(conn, lock, (t, i, bytes(pkt)))
                else:
                    burst.append((t, i, bytes(pkt)))
            i += 1
            if burst is not None:
                if i < BURST_FRAMES:
                    continue
                send(conn, lock, *burst)
                time.sleep(60)
                break
            time.sleep(1 / 30)
        if os.environ.get("CCNC_FAKE_LOCK"):
            send(conn, lock, (P.TYPE_END, 0, bytes([P.END_LOCKED])))
    except OSError:
        pass
    stop.set()
    conn.close()
    print("PC disconnected")


def main():
    tls = tls_context()
    threading.Thread(target=discovery_responder, daemon=True).start()
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("", P.STREAM_PORT))
    srv.listen(1)
    print(f"Waiting for the PC on port {P.STREAM_PORT}…")
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else None
    while True:
        conn, _ = srv.accept()
        try:
            conn = tls.wrap_socket(conn, server_side=True)
        except OSError as e:
            print("TLS:", e)
            conn.close()
            continue
        serve(conn, limit)


if __name__ == "__main__":
    main()
