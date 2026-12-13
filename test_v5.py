"""Run: python test_v5.py - checks v5's tracker and image prep (no model needed)."""
import numpy as np
from motion_v5 import Tracker, greedy, iou, letterbox

B = lambda *b: np.array(b, float).reshape(-1, 4)
ONE = np.array([0.9])

assert np.isclose(iou(B(0, 0, 10, 10), B(5, 0, 15, 10))[0, 0], 1 / 3)
assert greedy(np.array([[0.9, 0.8], [0.85, 0.1]]), 0.2) == [(0, 0)], "each track and box used once"

# a new thing only shows from its second sighting; a one-frame flicker never shows
t = Tracker()
assert t.update(B(0, 0, 40, 100), ONE, 0.25)[0][0] == 0
assert t.update(B(1, 0, 41, 100), ONE, 0.25)[0][0] == 1
t = Tracker()
t.update(B(300, 0, 340, 100), ONE, 0.25)
t.update(B(), np.array([]), 0.25)
assert not t.tracks, "a flicker is forgotten at its first miss"

# a walker keeps its id, and the smoothed box keeps up with it (no lag at steady speed)
t = Tracker()
for f in range(15):
    ids, out = t.update(B(10 + 8 * f, 0, 50 + 8 * f, 100), ONE, 0.25)
assert ids[0] == 1 and abs(out[0, 0] - (10 + 8 * 14)) < 2, out

# detector jitter on something still is damped
t, rng = Tracker(), np.random.default_rng(0)
shown = [t.update(B(100, 100, 140, 300) + rng.normal(0, 4, 4), ONE, 0.25)[1][0] for _ in range(40)]
assert np.std(np.array(shown[10:])[:, 0]) < 3, "smoothed box moves less than the raw +-4 px jitter"

# two people crossing paths keep their own ids (speed carries them through the overlap)
t = Tracker()
for f in range(12):
    a, b = 20 * f, 220 - 20 * f
    got = t.update(B(a, 0, a + 40, 100, b, 0, b + 40, 100), np.array([0.9, 0.9]), 0.25)[0]
    if f == 1:
        first = got.copy()
assert list(got) == list(first) and 0 not in got, (got, first)

# a weak box keeps a track alive but never starts one
t = Tracker()
t.update(B(0, 0, 40, 100), ONE, 0.25)
t.update(B(0, 0, 40, 100), ONE, 0.25)
assert t.update(B(2, 0, 42, 100), np.array([0.15]), 0.25)[0][0] == 1, "half-hidden: same person"
assert t.update(B(500, 0, 540, 100), np.array([0.15]), 0.25)[0][0] == 0, "weak and new: ignored"

# gone for longer than max_age = forgotten; back later = new id
t = Tracker(max_age=3)
t.update(B(0, 0, 40, 100), ONE, 0.25)
t.update(B(0, 0, 40, 100), ONE, 0.25)
for _ in range(5):
    t.update(B(), np.array([]), 0.25)
t.update(B(0, 0, 40, 100), ONE, 0.25)
assert t.update(B(0, 0, 40, 100), ONE, 0.25)[0][0] == 2

canvas, r, px, py = letterbox(np.zeros((1080, 1920, 3), np.uint8), 1280)
assert canvas.shape == (736, 1280, 3) and r == 1280 / 1920 and (px, py) == (0, 8)
print("ok")
