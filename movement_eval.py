"""Scores MOVING/STILL against MOT20's hand-annotated tracks.
Truth: a person is walking if their annotated box centre travelled > 10% of their height in the
last second, standing if < 4%; in between is ambiguous and skipped.
Usage: python motion_yolo.py clips/crowd_mot20-02.mp4 --mode people --log out/log.csv --out out/x.mp4
       python movement_eval.py out/log.csv data/crowd_mot20/MOT20/train/MOT20-02
"""
import csv
import sys
from collections import defaultdict

import numpy as np
from data_report import iou_matrix

FPS, WALK, STAND, MIN_VIS = 25, 0.10, 0.04, 0.25


def truth(seq):
    """frame -> list of (box, state) with state 'moving' / 'still' / None (ambiguous)."""
    tracks = defaultdict(dict)
    for line in open(f"{seq}/gt/gt.txt"):
        f, tid, x, y, w, h, flag, cls, vis = map(float, line.split(",")[:9])
        if cls == 1 and flag == 1:
            tracks[int(tid)][int(f)] = (np.array([x, y, x + w, y + h]), vis)
    out = defaultdict(list)
    for t in tracks.values():
        for f, (box, vis) in t.items():
            if vis < MIN_VIS or f - FPS not in t:
                continue
            old = t[f - FPS][0]
            d = np.hypot(*((box[:2] + box[2:]) / 2 - (old[:2] + old[2:]) / 2)) / (box[3] - box[1])
            out[f].append((box, "moving" if d > WALK else "still" if d < STAND else None))
    return out


def main(log, seq):
    pred = defaultdict(list)
    for r in csv.DictReader(open(log)):
        pred[int(r["frame"])].append((np.array([float(r[k]) for k in ("x1", "y1", "x2", "y2")]), r["state"]))
    tp = fp = fn = tn = missed = 0
    for f, gts in truth(seq).items():
        if f not in pred:
            continue
        pb = np.array([b for b, _ in pred[f]])
        m = iou_matrix(np.array([b for b, _ in gts]), pb)
        for i, (_, real) in enumerate(gts):
            j = m[i].argmax()
            if m[i, j] < 0.5:
                missed += real is not None
                continue
            m[:, j] = 0
            if real is None:
                continue
            said = pred[f][j][1] == "moving"
            tp += said and real == "moving"
            fp += said and real == "still"
            fn += not said and real == "moving"
            tn += not said and real == "still"
    p, r, spec = tp / max(tp + fp, 1), tp / max(tp + fn, 1), tn / max(fp + tn, 1)
    walk = (tp + fn) / max(tp + fp + fn + tn, 1)
    # balanced accuracy: walking and standing count equally, so "everyone moves" can't win.
    # F1 alone is misleading here: calling everyone MOVING already gets F1 2w/(1+w)
    print(f"balanced accuracy {(r + spec) / 2:.2f} (always-MOVING baseline 0.50, its F1 {2 * walk / (1 + walk):.2f}) | "
          f"moving: precision {p:.2f} recall {r:.2f} F1 {2 * p * r / max(p + r, 1e-9):.2f} | "
          f"standing left alone {spec:.2f} | "
          f"accuracy {(tp + tn) / max(tp + fp + fn + tn, 1):.2f} | judged {tp + fp + fn + tn} person-frames, "
          f"walking {tp + fn}, standing {fp + tn}, not detected {missed}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
