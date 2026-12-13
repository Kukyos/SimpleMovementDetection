"""Same measurements for v4 and v5, so a port can't quietly get worse.

  python bench_versions.py v4         (v4 environment, with PyTorch)
  .venv5\\Scripts\\python bench_versions.py v5

1. People: MOVING/STILL against MOT20-02's hand-labelled tracks (movement_eval.py, balanced accuracy).
2. False alarms: frames where something that can't move (tree, sign, light, building...) is MOVING,
   on the level-crossing clip.
"""
import csv
import importlib
import sys
import time

import cv2

VERSION = importlib.import_module({"v4": "motion_v4", "v5": "motion_v5"}[sys.argv[1]])   # v5 first: it stubs ultralytics
from motion_v4 import Settings  # noqa: E402

FIXED = {"Tree", "Traffic sign", "Traffic light", "Street light", "Building", "House", "Window", "Stop sign",
         "Fire hydrant", "Lamp", "Billboard", "Skyscraper", "Tower", "Palm tree", "Door", "Fence", "Pole"}


def run(engine_cls, clip, settings, frames, on_items):
    cap = cv2.VideoCapture(clip)
    eng = engine_cls(settings, cap.get(cv2.CAP_PROP_FPS) or 25)
    orig = eng.track

    def spy(m, img, A, imgsz):
        items = orig(m, img, A, imgsz)
        on_items(eng.frame_no, items)
        return items
    eng.track = spy
    t0 = time.time()
    while eng.frame_no < frames:
        ok, img = cap.read()
        if not ok:
            break
        eng.process(img)
    return eng.frame_no / (time.time() - t0)


def main(ver):
    engine_cls = VERSION.Engine
    rows = []
    people = Settings(objects=False, depth_meter=False, group_parts=False, imgsz=1920)
    fps = run(engine_cls, "clips/crowd_mot20-02.mp4", people, 750, lambda f, items: rows.extend(
        (f, it["tid"], *it["box"].round(1), {None: "unmarked", True: "moving", False: "still"}[it["state"]])
        for it in items))
    log = f"out/bench_{ver}_mot20.csv"
    with open(log, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["frame", "id", "x1", "y1", "x2", "y2", "state"])
        w.writerows(rows)
    print(f"{ver} people: {fps:.1f} fps")
    import movement_eval
    movement_eval.main(log, "data/crowd_mot20/MOT20/train/MOT20-02")

    alarms, seen = [], set()
    objects = Settings(people=False, depth_meter=False)
    fps = run(engine_cls, "clips/train_crossing.webm", objects, 600, lambda f, items: alarms.extend(
        it["name"] for it in items if it["name"] in FIXED and it["state"] is True))
    print(f"{ver} crossing: {fps:.1f} fps, fixed things shown MOVING: {len(alarms)} frames "
          f"({', '.join(sorted(set(alarms)))})")


if __name__ == "__main__":
    main(sys.argv[1])
