"""RTP reception from UxPlay: H.264 (rtph264pay) and PCM (rtpL16pay) from GStreamer test pipelines.

Needs gst-launch-1.0 with x264enc (gstreamer1.0-tools, gstreamer1.0-plugins-ugly), otherwise the test is skipped.
"""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "pc"))

from PySide6.QtCore import QCoreApplication  # noqa: E402

from ccnc.airplay_stream import AirPlayStream, H264Depacketizer  # noqa: E402


def test_depacketizer_fu_a():
    nal = bytes([0x65]) + bytes(range(256)) * 10      # an IDR slice split into FU-A
    payload, packets, seq = nal[1:], [], 100
    chunks = [payload[i:i + 1000] for i in range(0, len(payload), 1000)]
    for i, chunk in enumerate(chunks):
        fu_ind = (nal[0] & 0xE0) | 28
        fu_hdr = (0x80 if i == 0 else 0) | (0x40 if i == len(chunks) - 1 else 0) | (nal[0] & 0x1F)
        marker = 0x80 if i == len(chunks) - 1 else 0
        header = bytes([0x80, marker | 96]) + seq.to_bytes(2, "big") + bytes(8)
        packets.append(header + bytes([fu_ind, fu_hdr]) + chunk)
        seq += 1
    d = H264Depacketizer()
    out = [d.push(p) for p in packets]
    assert out[:-1] == [None] * (len(packets) - 1)
    assert out[-1] == b"\x00\x00\x00\x01" + nal


def test_stream_from_gstreamer():
    gst = shutil.which("gst-launch-1.0")
    if not gst or subprocess.run([shutil.which("gst-inspect-1.0") or "false", "x264enc"],
                                 capture_output=True).returncode != 0:
        print("SKIP: gst-launch-1.0/x264enc is missing")
        return
    app = QCoreApplication.instance() or QCoreApplication([])
    st = AirPlayStream()
    got = {"frames": 0, "size": None}
    st.frame_ready.connect(lambda img: got.update(frames=got["frames"] + 1, size=(img.width(), img.height())))
    audio_bytes = [0]
    feed = st.audio.feed
    st.audio.feed = lambda b: (audio_bytes.__setitem__(0, audio_bytes[0] + len(b)), feed(b))
    st.start()
    video = subprocess.Popen([gst, "-q", "videotestsrc", "is-live=true", "!",
                              "video/x-raw,width=498,height=1080,framerate=30/1", "!",
                              "x264enc", "tune=zerolatency", "!",
                              "rtph264pay", "config-interval=-1", "mtu=16000", "!",
                              "udpsink", "host=127.0.0.1", f"port={st.video_port}"])
    audio = subprocess.Popen([gst, "-q", "audiotestsrc", "is-live=true", "!", "audioconvert", "!",
                              "audio/x-raw,format=S16BE,rate=44100,channels=2", "!", "rtpL16pay", "pt=96", "!",
                              "udpsink", "host=127.0.0.1", f"port={st.audio_port}"])
    try:
        end = time.time() + 5
        while time.time() < end:
            app.processEvents()
            time.sleep(0.02)
    finally:
        video.kill()
        audio.kill()
        st.stop()
    print(got, "audio bytes:", audio_bytes[0])
    assert got["frames"] > 60 and got["size"] == (498, 1080), got
    assert audio_bytes[0] > 44100 * 4 * 2, audio_bytes


if __name__ == "__main__":
    test_depacketizer_fu_a()
    test_stream_from_gstreamer()
    print("OK")
