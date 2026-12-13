"""Run: python test_v3.py - checks v3's "came into the picture = moving" rule (no model needed)."""
import numpy as np
from motion_v3 import Everything, entered
from motion_yolo import Mover

W, H, WARM = 1280, 720, 12
box = lambda x1, y1, x2, y2: np.array([x1, y1, x2, y2], float)


def tracker():
    e = Everything.__new__(Everything)   # skip loading a model: judge() only needs these
    e.mover, e.warmup, e.entered_at = Mover(hold=10), WARM, {}
    return e


assert not entered(box(0, 300, 80, 500), 5, WARM, W, H), "at the edge during warm-up = was already there"
assert entered(box(1200, 300, 1279, 500), 50, WARM, W, H), "right edge after warm-up = walked in"
assert not entered(box(600, 300, 680, 500), 50, WARM, W, H), "mid-frame = starts grey"

# 1) walks in from the left: green on its first frame, green while walking, red once it stops
e = tracker()
assert e.judge(1, box(0, 300, 80, 500), None, 50, W, H) is True, "entering must be moving at once"
for f, x in enumerate(range(20, 200, 20), start=51):
    assert e.judge(1, box(x, 300, x + 80, 500), None, f, W, H) is True, f
for f in range(60, 75):
    last = e.judge(1, box(180, 300, 260, 500), None, f, W, H)
assert last is False, "stopped inside the frame = red"

# 2) a window at the top edge, detected late, never moves: green briefly, then grey (not red)
e = tracker()
for f in range(50, 65):
    last = e.judge(7, box(600, 0, 700, 150), None, f, W, H)
assert last is None, "late detection at the edge must fall back to grey"

# 3) there from the start, mid-frame: grey until it really moves
e = tracker()
assert e.judge(3, box(600, 300, 680, 500), None, 1, W, H) is None
print("ok")
