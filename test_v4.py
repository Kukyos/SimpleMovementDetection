"""Run: python test_v4.py - checks v4's part grouping (no model needed)."""
import numpy as np
from motion_v4 import Settings, group

it = lambda box, depth, state=None, person=False: dict(box=np.array(box, float), depth=depth, state=state, person=person)

bike, wheel, plate = it([100, 100, 300, 250], 0.6), it([100, 180, 170, 250], 0.62), it([140, 120, 180, 140], 0.6)
assert group([bike, wheel, plate], 0.7, 0.12, True) == [-1, 0, 0], "wheel and part of frame join the bicycle"
assert group([bike, wheel], 0.7, 0.12, False) == [-1, 0]

# a person in front of a bus (inside its box, much nearer): never a part
bus, person = it([0, 0, 800, 400], 0.3), it([300, 100, 380, 380], 0.8, person=True)
assert group([bus, person], 0.7, 0.12, True) == [-1, -1]
# a sign far behind a lamp post's box: different depth = not a part
post, sign = it([0, 0, 100, 400], 0.8), it([20, 50, 80, 100], 0.2)
assert group([post, sign], 0.7, 0.12, True) == [-1, -1]
assert group([post, sign], 0.7, 0.12, False) == [-1, 0], "without the depth check it would merge"
# a car that moved never joins a building that never moved
building, car = it([0, 0, 900, 500], 0.4), it([100, 300, 300, 450], 0.45, state=True)
assert group([building, car], 0.7, 0.12, True) == [-1, -1]
# chains point at the top thing: bolt -> wheel -> bicycle
bolt = it([120, 200, 130, 210], 0.6)
assert group([bike, wheel, bolt], 0.7, 0.12, True) == [-1, 0, 0]

import os, tempfile
p = os.path.join(tempfile.mkdtemp(), "s.json")
Settings(move_ratio=0.2, show="moved").save(p)
assert Settings.load(p).move_ratio == 0.2 and Settings.load("nope.json") == Settings()
print("ok")
