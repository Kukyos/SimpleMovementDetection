"""Know-our-data report: stats for the 3 datasets + how well each model detects them.
Writes docs/data_stats.md and a sample montage per dataset into docs/.
Usage: python data_report.py        (after get_datasets.py and unzipping MOT20 into data/crowd_mot20)
"""
import configparser
import csv
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO

DATA, DOCS = Path("data"), Path("docs")
OI_SETS = ["movable_openimages", "immovable_openimages"]
MOT = DATA / "crowd_mot20" / "MOT20" / "train"
MOT_STEP = 25        # evaluate every 25th frame (neighbouring frames are near-duplicates)
MOT_MIN_VIS = 0.25   # skip people more than 75% hidden: nobody can see those
CONF, IOU = 0.25, 0.5
out = []


def say(s=""):
    print(s)
    out.append(s)


def iou_matrix(a, b):
    """IoU between every box in a (N,4) and b (M,4), xyxy."""
    lt = np.maximum(a[:, None, :2], b[None, :, :2])
    rb = np.minimum(a[:, None, 2:], b[None, :, 2:])
    inter = np.prod(np.clip(rb - lt, 0, None), 2)
    area = lambda x: np.prod(x[:, 2:] - x[:, :2], 1)
    return inter / (area(a)[:, None] + area(b)[None] - inter + 1e-9)


def match(gt, pred):
    """Greedy one-to-one matching at IOU; pred sorted by confidence. Returns true positives."""
    if len(gt) == 0 or len(pred) == 0:
        return 0
    m, tp = iou_matrix(pred, gt), 0
    for row in m:
        j = row.argmax()
        if row[j] >= IOU:
            tp += 1
            m[:, j] = 0
    return tp


def size_bucket(rel_area):
    return "small (<1% of image)" if rel_area < 0.01 else "medium (1-10%)" if rel_area < 0.1 else "large (>10%)"


def montage(images, boxes_per_image, path, names):
    tiles = []
    for img, boxes in zip(images[:12], boxes_per_image[:12]):
        img = img.copy()
        for c, (x1, y1, x2, y2) in boxes:
            cv2.rectangle(img, (int(x1), int(y1)), (int(x2), int(y2)), (0, 220, 0), max(2, img.shape[1] // 300))
            cv2.putText(img, names[c], (int(x1), int(y1) - 4), cv2.FONT_HERSHEY_SIMPLEX,
                        img.shape[1] / 900, (0, 220, 0), max(1, img.shape[1] // 500))
        tiles.append(cv2.resize(img, (320, 240)))
    while len(tiles) % 4:
        tiles.append(np.zeros_like(tiles[0]))
    cv2.imwrite(str(path), np.vstack([np.hstack(tiles[i:i + 4]) for i in range(0, len(tiles), 4)]))


def load_oi(name):
    """Images + gt boxes (pixels) + flags for one Open Images subset."""
    root = DATA / name
    names = [l.split(": ", 1)[1] for l in (root / "data.yaml").read_text().splitlines() if l.startswith("  ")]
    meta = defaultdict(list)
    with open(root / "meta.csv") as f:
        for r in csv.DictReader(f):
            meta[r["image"]].append(r)
    items = []
    for img_path in sorted((root / "images").glob("*.jpg")):
        img = cv2.imread(str(img_path))
        h, w = img.shape[:2]
        gt = []
        for line, flags in zip((root / "labels" / f"{img_path.stem}.txt").read_text().split("\n"), meta[img_path.stem]):
            if line.strip():
                c, cx, cy, bw, bh = map(float, line.split())
                gt.append((int(c), [(cx - bw / 2) * w, (cy - bh / 2) * h, (cx + bw / 2) * w, (cy + bh / 2) * h], flags))
        items.append((img, gt))
    return names, items


def oi_stats(name, names, items):
    say(f"### {name}\n")
    res = Counter(f"{img.shape[1]}x{img.shape[0]}" for img, _ in items)
    per_img = [len(g) for _, g in items]
    boxes = [(names[c], b, f) for _, g in items for c, b, f in g]
    sizes = Counter(size_bucket((b[2] - b[0]) * (b[3] - b[1]) / (img.shape[0] * img.shape[1]))
                    for img, g in items for _, b, _ in g)
    say(f"- images: **{len(items)}**, boxes: **{len(boxes)}**, boxes per image: mean {np.mean(per_img):.1f}, max {max(per_img)}")
    say(f"- most common resolutions: {', '.join(f'{k} ({v})' for k, v in res.most_common(3))}")
    say("- boxes per class: " + ", ".join(f"{k} {v}" for k, v in Counter(n for n, _, _ in boxes).most_common()))
    say("- box sizes: " + ", ".join(f"{k} {100 * v / len(boxes):.0f}%" for k, v in sorted(sizes.items())))
    for flag, label in [("occluded", "partly hidden"), ("truncated", "cut off by image edge"),
                        ("group", "one box for a group"), ("depiction", "a drawing/toy, not real")]:
        say(f"- {label}: {100 * np.mean([f[flag] == '1' for _, _, f in boxes]):.0f}%")
    montage([i for i, _ in items], [[(c, b) for c, b, _ in g] for _, g in items], DOCS / f"{name}.jpg", names)
    say(f"\n![{name}](docs/{name}.jpg)\n")


def oi_eval(name, names, items, model_path):
    """Per-class recall/precision; group boxes are not counted (models find individuals)."""
    model = YOLO(model_path)
    lookup = {n.lower(): i for i, n in model.names.items()}
    tp, n_gt, n_pred = Counter(), Counter(), Counter()
    for img, gt in items:
        r = model.predict(img, conf=CONF, imgsz=1280, verbose=False, quantize=16)[0]
        pb, pc = r.boxes.xyxy.cpu().numpy(), r.boxes.cls.int().cpu().numpy()
        for ci, cname in enumerate(names):
            if cname.lower() not in lookup:
                continue
            g = np.array([b for c, b, f in gt if c == ci and f["group"] != "1"]).reshape(-1, 4)
            grp = [b for c, b, f in gt if c == ci and f["group"] == "1"]
            p = pb[pc == lookup[cname.lower()]]
            # predictions inside a group box are neither right nor wrong: drop them
            p = np.array([b for b in p if not any(gx1 <= (b[0] + b[2]) / 2 <= gx2 and gy1 <= (b[1] + b[3]) / 2 <= gy2
                                                  for gx1, gy1, gx2, gy2 in grp)]).reshape(-1, 4)
            tp[cname] += match(g, p)
            n_gt[cname] += len(g)
            n_pred[cname] += len(p)
    rows = []
    for cname in names:
        if cname.lower() not in lookup:
            rows.append(f"| {model_path} | {cname} | not a class in this model | - |")
        else:
            rows.append(f"| {model_path} | {cname} | {tp[cname] / max(n_gt[cname], 1):.2f} | {tp[cname] / max(n_pred[cname], 1):.2f} |")
    return rows


def mot_frames():
    """(image path, gt boxes) for every MOT_STEP-th frame of each MOT20 train sequence."""
    for seq in sorted(MOT.iterdir()):
        gt = defaultdict(list)
        for line in (seq / "gt" / "gt.txt").read_text().splitlines():
            f, tid, x, y, w, h, flag, cls, vis = line.split(",")[:9]
            if int(cls) == 1 and int(flag) == 1:   # 1 = pedestrian; flag 0 = ignore region
                gt[int(f)].append((int(tid), float(x), float(y), float(w), float(h), float(vis)))
        yield seq, gt


def mot_stats_and_eval():
    say("### crowd_mot20\n")
    say("| sequence | frames | resolution | fps | people (unique ids) | people per frame (mean / max) | median height px | >50% hidden |")
    say("|---|---|---|---|---|---|---|---|")
    samples = []
    for seq, gt in mot_frames():
        ini = configparser.ConfigParser()
        ini.read(seq / "seqinfo.ini")
        s = ini["Sequence"]
        per = [len(v) for v in gt.values()]
        allb = [b for v in gt.values() for b in v]
        say(f"| {seq.name} | {s['seqLength']} | {s['imWidth']}x{s['imHeight']} | {s['frameRate']} | "
            f"{len({b[0] for b in allb})} | {np.mean(per):.0f} / {max(per)} | {np.median([b[4] for b in allb]):.0f} | "
            f"{100 * np.mean([b[5] < 0.5 for b in allb]):.0f}% |")
        for f in range(1, int(s["seqLength"]) + 1, MOT_STEP):
            samples.append((seq / "img1" / f"{f:06d}.jpg",
                            np.array([[x, y, x + w, y + h] for _, x, y, w, h, v in gt[f] if v >= MOT_MIN_VIS]).reshape(-1, 4)))
    imgs = [cv2.imread(str(p)) for p, _ in samples[::len(samples) // 12][:12]]
    montage(imgs, [[(0, b) for b in g] for _, g in samples[::len(samples) // 12][:12]], DOCS / "crowd_mot20.jpg", ["person"])
    say("\n![crowd_mot20](docs/crowd_mot20.jpg)\n")

    say(f"Person detection on {len(samples)} MOT20 frames (every {MOT_STEP}th, people at least {MOT_MIN_VIS:.0%} visible):\n")
    say("| model | imgsz | recall | precision | ms / frame |")
    say("|---|---|---|---|---|")
    for weights in ["yolo11s-seg.pt", "yolo11m-seg.pt", "yolo11l-seg.pt"]:
        model = YOLO(weights)
        for imgsz in [640, 1280]:
            tp = n_gt = n_pred = 0
            ms = []
            for path, g in samples:
                r = model.predict(str(path), classes=[0], conf=CONF, imgsz=imgsz, verbose=False, quantize=16)[0]
                ms.append(sum(r.speed.values()))
                p = r.boxes.xyxy.cpu().numpy()
                tp, n_gt, n_pred = tp + match(g, p), n_gt + len(g), n_pred + len(p)
            say(f"| {weights} | {imgsz} | {tp / n_gt:.2f} | {tp / max(n_pred, 1):.2f} | {np.median(ms[3:]):.0f} |")


def main():
    DOCS.mkdir(exist_ok=True)
    say("## Dataset statistics (generated by data_report.py)\n")
    loaded = {n: load_oi(n) for n in OI_SETS}
    for n, (names, items) in loaded.items():
        oi_stats(n, names, items)
    if MOT.exists():
        mot_stats_and_eval()
    say("\n## Detection accuracy on the Open Images sets (IoU 0.5, conf 0.25)\n")
    say("| model | class | recall | precision |")
    say("|---|---|---|---|")
    for n, (names, items) in loaded.items():
        for w in ["yolov8m-oiv7.pt", "yolo11m-seg.pt"]:
            for row in oi_eval(n, names, items, w):
                say(row)
    (DOCS / "data_stats.md").write_text("\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
