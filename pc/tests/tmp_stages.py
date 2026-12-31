"""TEMPORARY: where does the time go between the due time and the paint?"""
import os, sys, time, statistics as st
sys.path.insert(0, os.path.dirname(__file__))
import test_smooth as T
if sys.argv[1:] == ["phone"]:
    T.phone(); sys.exit()
from PySide6 import __version__ as V
from ccnc import app as A, stream as S
log = {k: [] for k in ("oversleep", "arrive_late", "decode_late", "convert", "emit_to_slot", "slot_to_paint", "paint")}
pc = time.perf_counter
real_sleep = time.sleep
class Clock:
    monotonic = staticmethod(time.monotonic); time = staticmethod(time.time); perf_counter = staticmethod(pc)
    @staticmethod
    def sleep(s):
        t = pc(); real_sleep(s)
        if s > 0: log["oversleep"].append(pc() - t - s)
        else: log["decode_late"].append(1e-3)
S.time = Clock
orig = S.StreamClient._to_qimage
marks = {}
def conv(frame):
    t = pc(); i = orig(frame); e = pc(); log["convert"].append(e - t); marks["emit"] = e; return i
S.StreamClient._to_qimage = staticmethod(conv)
si, pe = A.VideoView.set_image, A.VideoView.paintEvent
def set_image(self, img):
    marks["slot"] = pc(); log["emit_to_slot"].append(marks["slot"] - marks["emit"]); si(self, img)
    if os.environ.get("REPAINT"): self.repaint()
def paint(self, e):
    t = pc()
    if "slot" in marks: log["slot_to_paint"].append(t - marks["slot"])
    pe(self, e); log["paint"].append(pc() - t)
A.VideoView.set_image, A.VideoView.paintEvent = set_image, paint
print("PySide", V, "REPAINT", os.environ.get("REPAINT"), "FPS", T.FPS)
T.test_smooth()
for k, v in log.items():
    v = sorted(x * 1000 for x in v)
    if v: print(f"  {k:14} n={len(v):4} mean {st.mean(v):5.1f}  p50 {v[len(v)//2]:5.1f}  p95 {v[len(v)*95//100]:5.1f}  max {v[-1]:5.1f} ms")
