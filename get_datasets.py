"""Downloads the two image datasets (movable + immovable objects) from Open Images V7 and
writes them in YOLO format. The crowd dataset (MOT20) is a plain zip, see README.
Usage: python get_datasets.py [images_per_set]     (default 300)
"""
import csv
import io
import sys
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

OI = "https://storage.googleapis.com/openimages"
IMG = "https://open-images-dataset.s3.amazonaws.com/{split}/{id}.jpg"  # public bucket, no login
SPLITS = ["validation", "test"]  # human-verified boxes; train split's 2 GB csv isn't needed
SETS = {  # dataset folder -> Open Images classes in it (names = the yolov8m-oiv7 class names)
    "movable_openimages": ["Train", "Car", "Bus", "Truck"],
    "immovable_openimages": ["Street light", "Traffic light", "Traffic sign", "Fire hydrant"],
}
ROOT = Path("data")


def fetch(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return r.read()


def main(per_set):
    names = {row[0]: row[1] for row in csv.reader(io.StringIO(
        fetch(f"{OI}/v7/oidv7-class-descriptions-boxable.csv").decode()))}
    boxes = defaultdict(list)  # (split, image id) -> rows
    for split in SPLITS:
        print("reading", split, "boxes...")
        for row in csv.DictReader(io.StringIO(fetch(f"{OI}/v5/{split}-annotations-bbox.csv").decode())):
            row["Name"] = names.get(row["LabelName"], "?")
            boxes[(split, row["ImageID"])].append(row)

    for folder, classes in SETS.items():
        # ponytail: take images in round-robin over classes so a big class (Car) can't crowd out Train
        by_class = {c: [k for k, rows in boxes.items() if any(r["Name"] == c for r in rows)] for c in classes}
        picked, i = [], 0
        while len(picked) < per_set and any(i < len(v) for v in by_class.values()):
            for c in classes:
                if i < len(by_class[c]) and by_class[c][i] not in picked and len(picked) < per_set:
                    picked.append(by_class[c][i])
            i += 1
        out = ROOT / folder
        (out / "images").mkdir(parents=True, exist_ok=True)
        (out / "labels").mkdir(parents=True, exist_ok=True)

        def save(key):
            split, iid = key
            img = out / "images" / f"{iid}.jpg"
            if not img.exists():
                img.write_bytes(fetch(IMG.format(split=split, id=iid)))
            # YOLO label: class cx cy w h, all 0-1. Only our classes; flags kept in meta.csv
            lines = []
            for r in boxes[key]:
                if r["Name"] in classes:
                    x1, x2, y1, y2 = (float(r[k]) for k in ("XMin", "XMax", "YMin", "YMax"))
                    lines.append(f"{classes.index(r['Name'])} {(x1+x2)/2:.6f} {(y1+y2)/2:.6f} {x2-x1:.6f} {y2-y1:.6f}")
            (out / "labels" / f"{iid}.txt").write_text("\n".join(lines) + "\n")

        with ThreadPoolExecutor(16) as pool:
            list(pool.map(save, picked))
        with open(out / "meta.csv", "w", newline="") as f:  # per-box flags for the data report
            w = csv.writer(f)
            w.writerow(["image", "class", "w", "h", "occluded", "truncated", "group", "depiction"])
            for key in picked:
                for r in boxes[key]:
                    if r["Name"] in classes:
                        w.writerow([key[1], r["Name"], float(r["XMax"]) - float(r["XMin"]),
                                    float(r["YMax"]) - float(r["YMin"]), r["IsOccluded"],
                                    r["IsTruncated"], r["IsGroupOf"], r["IsDepiction"]])
        (out / "data.yaml").write_text(  # so `yolo val data=...` works directly
            f"path: {out.resolve().as_posix()}\ntrain: images\nval: images\nnames:\n"
            + "".join(f"  {i}: {c}\n" for i, c in enumerate(classes)))
        print(folder, len(picked), "images")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 300)
