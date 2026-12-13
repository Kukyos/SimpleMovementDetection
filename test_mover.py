"""Run: python test_mover.py - checks the movement + camera logic of motion_yolo.py (no model)."""
import cv2
import numpy as np
from motion_yolo import CameraMotion, Mover, warp_box

I = np.eye(2, 3)
person = lambda x, arm=0: np.array([x, 100, x + 50, 250], float)  # 150 px tall box
body = lambda x, arm=0: np.array([[x, 100], [x + 50, 100], [x + 50, 250], [x, 250]], float) if not arm \
    else np.array([[x, 100], [x + 50, 100], [x + 50, 160], [x + 20, 160], [x + 20, 250], [x, 250]], float)

# 1) jitter of a few px never counts as a move
m = Mover(hold=10)
for f in range(30):
    assert m.update(1, person(100 + f % 3), body(100 + f % 3), f) is None, "jitter flagged"

# 2) walking: moving, then still once `hold` frames pass without moving
for f in range(30, 40):
    m.update(1, person(100 + (f - 29) * 15), body(100 + (f - 29) * 15), f)
assert m.update(1, person(250), body(250), 40) is True
for f in range(41, 60):
    last = m.update(1, person(250), body(250), f)
assert last is False

# 3) same box, body appears where there was none (arm goes out) -> moving
m = Mover(hold=10)
m.update(2, person(100), body(100, arm=1), 0)
m.update(2, person(100), body(100), 1)
assert m.update(2, person(100), body(100), 2) is True, "pose change missed"

# 3b) same box, part of the body vanishes (someone walks in front) -> not a move
m = Mover(hold=10)
m.update(2, person(100), body(100), 0)
for f in (1, 2, 3):
    assert m.update(2, person(100), body(100, arm=1), f) is None, "occlusion flagged as movement"

# 4) camera pans 40 px: everyone shifts, but with the pan known nobody moved
m = Mover(hold=10)
m.update(3, person(100), body(100), 0)
pan = np.array([[1, 0, 40], [0, 1, 0]], float)
for f in range(1, 5):
    m.camera_moved(pan if f == 1 else I)
    assert m.update(3, person(140), body(140), f) is None, "camera pan flagged as movement"
assert np.allclose(warp_box(person(100), pan), person(140))

# 4b) a train running off the right edge: only its left edge moves, still counts
m = Mover(hold=10)
for f, x in enumerate([300, 330, 360, 390]):
    state = m.update(5, np.array([x, 270, 1280, 540], float), None, f, at_border=True)
assert state is True, "train cut off by the frame edge missed"

# 5) CameraMotion finds a known shift in a textured picture
rng = np.random.default_rng(0)
img = cv2.GaussianBlur((rng.random((480, 640)) * 255).astype(np.uint8), (5, 5), 0)
img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
cam = CameraMotion()
cam(img, [])
A = cam(np.roll(img, (3, 7), axis=(0, 1)), [])   # 7 px right, 3 px down
assert abs(A[0, 2] - 7) < 0.5 and abs(A[1, 2] - 3) < 0.5, A
print("ok")
