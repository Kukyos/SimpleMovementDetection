"""Run: python test_tracker.py - checks the tracker logic with fake boxes (no video needed)."""
from motion import Tracker, MOVING_FRAMES, CONFIRM_HITS

box = lambda x, y=100: (x, y, 50, 50)

# 1) noise: a blob that flickers in place never gets an id
t = Tracker()
for f in range(1, 40):
    t.update([box(100 + f % 3)], f)
assert t.objects == {}, "jitter must not be detected"

# 2) a blob that really travels: no id at first, id 1 once it has moved with intent
t = Tracker()
t.update([box(100)], 1)
assert t.objects == {}
for f in range(2, 20):
    t.update([box(100 + f * 10)], f)
assert list(t.objects) == [1] and t.is_moving(1, 19)

# 3) a second object far away gets its own id after it also moves
for f in range(20, 20 + CONFIRM_HITS + 5):
    t.update([box(300), box(f * 10, 300)], f)
assert list(t.objects) == [1, 2], t.objects.keys()

# 4) it stops: after MOVING_FRAMES it flips to NOT MOVING, keeps its id
last = 20 + CONFIRM_HITS + 5
for f in range(last, last + MOVING_FRAMES + 1):
    t.update([box(300), box(300, 300)], f)
assert not t.is_moving(2, last + MOVING_FRAMES)
print("ok")
