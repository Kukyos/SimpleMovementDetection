"""v3: box EVERYTHING from the first frame, then colour by what it does.

  grey  - seen, hasn't moved (yet)
  green - moving
  red   - moved, then stopped (1 s without a real move)

Anything that walks/drives into the picture from the frame edge after the start is MOVING from
its first frame, and stays green until it stops inside the frame.

People: YOLO11m-seg (body masks). Everything else: YOLOv8m Open Images (600 classes), minus
body parts and clothing, which belong to the person. Both models run side by side in threads.
Movement rules, camera-shake fix and drawing come unchanged from v2 (motion_yolo.py).

Usage: python motion_v3.py [source] [--out out.mp4]     (source = file or webcam number, q quits)
"""
import argparse
import time
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
from ultralytics import YOLO

from motion_yolo import GREEN, RED, SHOW_WIDTH, STILL_SECONDS, CameraMotion, Mover, chip, draw_mask

GREY = (170, 170, 170)
WARMUP_SECONDS = 0.5   # things first seen in the first half second were already there
EDGE = 0.02            # a new box within 2% of the frame edge has just walked/driven in
WORN = {"Person", "Man", "Woman", "Boy", "Girl", "Clothing", "Coat", "Dress", "Footwear", "Boot",
        "Sandal", "High heels", "Sock", "Jeans", "Trousers", "Shorts", "Skirt", "Miniskirt", "Shirt",
        "Suit", "Jacket", "Swimwear", "Brassiere", "Tie", "Scarf", "Glove", "Hat", "Cowboy hat",
        "Fedora", "Sombrero", "Sun hat", "Swim cap", "Helmet", "Bicycle helmet", "Football helmet",
        "Glasses", "Sunglasses", "Goggles", "Earrings", "Necklace", "Watch", "Belt",
        "Fashion accessory", "Headphones"}


def entered(box, frame_no, warmup, w, h):
    """True if a track first seen now has just come into the picture: it appears after the
    start AND touches the frame edge. ponytail: something appearing mid-frame (out of a door,
    from behind a pillar, a flickery detection) starts grey; its first real move turns it green."""
    m = EDGE * max(w, h)
    at_edge = box[0] < m or box[1] < m or box[2] > w - m or box[3] > h - m
    return frame_no > warmup and at_edge


class Everything:
    """One model + tracker + Mover; draws every track, not only the ones that moved."""

    def __init__(self, weights, classes, hold, warmup, imgsz, conf, masks):
        self.model = YOLO(weights)   # own instance per thread: tracker state lives on the model
        self.classes = [i for i, n in self.model.names.items() if classes(n)]
        self.mover, self.warmup, self.imgsz, self.conf, self.masks = Mover(hold), warmup, imgsz, conf, masks
        self.entered_at = {}   # id -> frame it came in from the edge

    def judge(self, tid, box, poly, frame_no, w, h):
        """None = never moved (grey), True = moving, False = moved then stopped."""
        new = tid not in self.mover.rest
        at_border = box[0] < 2 or box[1] < 2 or box[2] > w - 2 or box[3] > h - 2
        moving = self.mover.update(tid, box, poly, frame_no, at_border)
        if new and entered(box, frame_no, self.warmup, w, h):
            self.mover.last_move[tid] = frame_no   # came in from outside: moving from frame 1
            self.entered_at[tid] = frame_no
            moving = self.mover.update(tid, box, poly, frame_no, at_border)
        if moving is False and self.mover.last_move[tid] == self.entered_at.get(tid):
            # "entered" but never made a real move of its own: a late detection of something
            # that sat at the frame edge all along (a window, a parked car). Back to grey.
            del self.mover.last_move[tid], self.mover.state[tid]
            moving = None
        return moving

    def step(self, frame, A, frame_no):
        """Returns (draw list, boxes of things that moved, moving count, still count)."""
        self.mover.camera_moved(A)
        r = self.model.track(frame, persist=True, tracker="botsort.yaml", classes=self.classes,
                             imgsz=self.imgsz, conf=self.conf, quantize=16, agnostic_nms=True,
                             verbose=False)[0]
        draw, moved_boxes, n_moving, n_still = [], [], 0, 0
        if r.boxes is None or r.boxes.id is None:
            return draw, np.zeros((0, 4)), 0, 0
        h, w = frame.shape[:2]
        polys = r.masks.xy if r.masks is not None else []
        for i, (tid, cls, box) in enumerate(zip(r.boxes.id.int().tolist(), r.boxes.cls.int().tolist(),
                                                r.boxes.xyxy.cpu().numpy())):
            poly = polys[i] if i < len(polys) else None
            moving = self.judge(tid, box, poly, frame_no, w, h)
            name = self.model.names[cls]
            if moving is None:
                draw.append(("box", box, GREY, f"{name}", box, 1))
                continue
            moved_boxes.append(box)
            n_moving, n_still = n_moving + moving, n_still + (not moving)
            use_mask = self.masks and poly is not None and len(poly) >= 3
            draw.append(("mask" if use_mask else "box", poly if use_mask else box, GREEN if moving else RED,
                         f"#{tid} {name} {'MOVING' if moving else 'STILL'}", box, 2))
        return draw, np.array(moved_boxes).reshape(-1, 4), n_moving, n_still


def main(a):
    source = int(a.source) if a.source.isdigit() else a.source
    cap = cv2.VideoCapture(source)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    hold, warmup = round(STILL_SECONDS * fps), round(WARMUP_SECONDS * fps)
    imgsz = a.imgsz or int(min(max(cap.get(cv2.CAP_PROP_FRAME_WIDTH), 1280), 1920)) // 32 * 32
    models = [Everything(a.people_model, lambda n: n == "person", hold, warmup, imgsz, a.conf, True),
              Everything(a.objects_model, lambda n: n not in WORN and not n.startswith("Human"),
                         hold, warmup, imgsz, a.conf, False)]
    pool, camera = ThreadPoolExecutor(len(models)), CameraMotion()
    moved, frame_no, writer, t0 = np.zeros((0, 4)), 0, None, time.time()
    while True:
        ok, img = cap.read()
        if not ok or frame_no == a.frames > 0:
            break
        frame_no += 1
        # camera fix ignores only things that moved: grey boxes ARE the background (buildings,
        # trees, signs), masking them out would leave nothing to measure camera motion from
        A = camera(img, moved)
        results = list(pool.map(lambda m: m.step(img, A, frame_no), models))
        moved = np.concatenate([b for _, b, _, _ in results])

        scale = SHOW_WIDTH / img.shape[1]
        frame = cv2.resize(img, None, fx=scale, fy=scale)
        everything = sorted((d for res in results for d in res[0]), key=lambda d: d[2] != GREY)
        for kind, geom, color, label, box, thick in everything:   # grey first, coloured on top
            if kind == "mask":
                draw_mask(frame, geom * scale, color)
            else:
                x1, y1, x2, y2 = (geom * scale).astype(int)
                cv2.rectangle(frame, (x1, y1), (x2, y2), color, thick)
            chip(frame, label, *(box[:2] * scale - (0, 3)), color)
        n_moving, n_still = sum(r[2] for r in results), sum(r[3] for r in results)
        chip(frame, f"MOVING {n_moving}", 10, 28, GREEN)
        chip(frame, f"STILL {n_still}", 120, 28, RED)
        chip(frame, f"v3 | {sum(len(m.mover.rest) for m in models)} things | "
                    f"{frame_no / (time.time() - t0):.1f} fps", 10, 54, GREY)
        if a.out:
            if writer is None:
                writer = cv2.VideoWriter(a.out, cv2.VideoWriter_fourcc(*"mp4v"), fps, frame.shape[1::-1])
            writer.write(frame)
            continue
        cv2.imshow("motion v3", frame)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
    cap.release()
    if writer:
        writer.release()
    cv2.destroyAllWindows()
    print(f"frames={frame_no} fps={frame_no / (time.time() - t0):.1f} "
          f"things={sum(len(m.mover.rest) for m in models)} "
          f"moved={sum(len(m.mover.last_move) for m in models)} flips={sum(m.mover.flips for m in models)}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("source", nargs="?", default="0")
    p.add_argument("--out", help="render to this mp4 instead of a window")
    p.add_argument("--people-model", default="yolo11m-seg.pt")
    p.add_argument("--objects-model", default="yolov8m-oiv7.pt")
    p.add_argument("--imgsz", type=int, default=0, help="0 = native width (1280-1920)")
    p.add_argument("--conf", type=float, default=0.25)
    p.add_argument("--frames", type=int, default=0, help="stop after this many frames (0 = all)")
    main(p.parse_args())
