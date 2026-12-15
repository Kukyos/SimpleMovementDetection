"""Scores v6 on a MOT20 sequence: the tracker (MOTA, ID switches) and the MOVING/STILL calls
(movement_eval.py, against the hand-annotated tracks).

Usage: .venv5/Scripts/python eval_v6.py data/crowd_mot20/MOT20/train/MOT20-02 [--frames 600] [--every 1]

ponytail: MOTA here matches boxes greedily at IoU 0.5 and ignores MOT20's "distractor" regions, so it
reads a little lower than the official tool's; fine for comparing our own versions and settings.
"""
import argparse
import csv
import os
import time
from collections import defaultdict

import motion_v6   # first: stands in for ultralytics
import cv2
import numpy as np

import movement_eval
from motion_v5 import greedy, iou


def tracker_scores(seq, log):
    """MOTA and ID switches for the logged people boxes against gt (pedestrians only)."""
    gt = defaultdict(list)
    for line in open(f"{seq}/gt/gt.txt"):
        f, tid, x, y, w, h, flag, cls = map(float, line.split(",")[:8])
        if cls == 1 and flag == 1:
            gt[int(f)].append((int(tid), [x, y, x + w, y + h]))
    pred = defaultdict(list)
    for r in log:
        pred[r["frame"]].append((r["id"], [r["x1"], r["y1"], r["x2"], r["y2"]]))
    n_gt = fn = fp = sw = 0
    last = {}   # gt id -> pred id it was last matched to
    for f in sorted({r["frame"] for r in log}):
        g, p = gt.get(f, []), pred.get(f, [])
        n_gt += len(g)
        pairs = greedy(iou(np.array([b for _, b in g]).reshape(-1, 4), np.array([b for _, b in p]).reshape(-1, 4)), 0.5) if g and p else []
        fn += len(g) - len(pairs)
        fp += len(p) - len(pairs)
        for i, j in pairs:
            gid, pid = g[i][0], p[j][0]
            sw += gid in last and last[gid] != pid
            last[gid] = pid
    return 1 - (fn + fp + sw) / max(n_gt, 1), sw, fn, fp, n_gt


def run(seq, frames, every):
    s = motion_v6.Settings(objects=False, imgsz=1920, detect_every=every,   # the Crowd preset
                           depth_meter=False, group_parts=False, camera_fix=True)
    eng = motion_v6.Engine(s, 25.0)   # MOT20 is 25 fps
    imgs = sorted(os.listdir(f"{seq}/img1"))[:frames]
    log, t0 = [], time.time()
    for n, name in enumerate(imgs, 1):
        eng.process(cv2.imread(f"{seq}/img1/{name}"))
        for it in eng.everything:
            x1, y1, x2, y2 = map(float, it["box"])
            log.append(dict(frame=n, id=it["tid"], x1=x1, y1=y1, x2=x2, y2=y2,
                            state={True: "moving", False: "still", None: "none"}[it["state"]]))
    return log, len(imgs) / (time.time() - t0)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("seq")
    p.add_argument("--frames", type=int, default=600)
    p.add_argument("--every", type=int, default=1, help="detect_every")
    a = p.parse_args()
    log, fps = run(a.seq, a.frames, a.every)
    mota, sw, fn, fp, n_gt = tracker_scores(a.seq, log)
    print(f"{os.path.basename(a.seq)}, {a.frames} frames, detect every {a.every}: {fps:.1f} fps")
    print(f"tracker: MOTA {mota:.3f} | ID switches {sw} | missed {fn} | false boxes {fp} | of {n_gt} people-frames")
    path = f"out/eval_v6_{os.path.basename(a.seq)}_every{a.every}.csv"
    os.makedirs("out", exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, ["frame", "id", "x1", "y1", "x2", "y2", "state"])
        w.writeheader()
        w.writerows(log)
    print("movement: ", end="")
    movement_eval.main(path, a.seq)
