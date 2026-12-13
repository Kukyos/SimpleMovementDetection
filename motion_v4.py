"""v4: v3 + a depth meter, and connected parts grouped into one thing.

Depth (Depth Anything V2 Small) tells near from far. That decides when boxes belong together:
a wheel inside a bicycle box at the same depth is part of the bicycle, a person standing in
front of a bus is not part of the bus. Grouping can be switched off to see every part.

All knobs live in `Settings`; the desktop app (motion_studio.py) edits them while a video plays.

Usage: python motion_v4.py [source] [--out out.mp4] [--settings settings.json]
"""
import argparse
import dataclasses
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

import motion_v3
import motion_yolo
from motion_v3 import WORN, Everything
from motion_yolo import CameraMotion, chip, draw_mask

BASE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))   # bundled exe or repo


@dataclasses.dataclass
class Settings:
    show: str = "everything"     # "everything" = grey boxes from the start, "moved" = only once moved
    people: bool = True
    objects: bool = True
    move_ratio: float = 0.08     # box edges must shift this share of the thing's height
    shape_change: float = 0.5    # new body area needed for a pose change (arm raised)
    confirm: int = 2             # frames in a row a change must hold
    still_seconds: float = 1.0   # no real move for this long = stopped (red)
    camera_fix: bool = True
    entering: bool = True        # things coming in from the frame edge are moving at once
    edge: float = 0.02
    group_parts: bool = True     # wheel + frame + handlebar = one bicycle
    part_overlap: float = 0.7    # share of a part that must lie inside its parent box
    depth_check: bool = True     # parts must also be at the parent's depth
    depth_tolerance: float = 0.25   # a car's far-side wheels sit ~0.2 deeper than its middle;
                                    # a person in front of a bus is ~0.5 nearer
    depth_meter: bool = True
    depth_view: bool = False
    depth_every: int = 3         # run the depth model every N frames
    conf: float = 0.25
    imgsz: int = 0               # 0 = video's own width (1280-1920)
    masks: bool = True
    labels: bool = True
    color_moving: str = "#a6e3a1"   # Catppuccin Mocha, the app's default theme
    color_still: str = "#f38ba8"
    color_idle: str = "#9399b2"
    theme: str = "Catppuccin Mocha"  # app look only
    cameras: list = dataclasses.field(default_factory=list)   # saved network cameras: {name, url}

    @classmethod
    def load(cls, path):
        try:
            with open(path) as f:
                saved = json.load(f)
            return cls(**{k: v for k, v in saved.items() if k in cls.__dataclass_fields__})
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self, path):
        with open(path, "w") as f:
            json.dump(dataclasses.asdict(self), f, indent=2)


def bgr(hex_color):
    h = hex_color.lstrip("#")
    return int(h[4:6], 16), int(h[2:4], 16), int(h[0:2], 16)


class Depth:
    """Relative depth map, 0 = far .. 1 = near, normalised per frame."""

    def __init__(self):
        import torch
        from transformers import AutoModelForDepthEstimation
        self.torch = torch
        self.dev = "cuda" if torch.cuda.is_available() else "cpu"
        path = os.path.join(BASE, "models", "depth-anything-v2-small")
        self.model = AutoModelForDepthEstimation.from_pretrained(
            path if os.path.isdir(path) else "depth-anything/Depth-Anything-V2-Small-hf")
        self.model = self.model.to(self.dev).eval().half() if self.dev == "cuda" else self.model.eval()
        self.mean = torch.tensor([0.485, 0.456, 0.406], device=self.dev).view(1, 3, 1, 1)
        self.std = torch.tensor([0.229, 0.224, 0.225], device=self.dev).view(1, 3, 1, 1)

    def __call__(self, frame):
        h, w = frame.shape[:2]
        H = 392                                   # multiple of 14 (ViT patch); enough for boxes
        W = max(14, round(w * H / h / 14) * 14)
        x = cv2.cvtColor(cv2.resize(frame, (W, H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
        t = self.torch.from_numpy(x).to(self.dev).permute(2, 0, 1)[None].float() / 255
        t = (t - self.mean) / self.std
        with self.torch.inference_mode():
            d = self.model(pixel_values=t.half() if self.dev == "cuda" else t).predicted_depth[0].float()
        lo, hi = self.torch.quantile(d.flatten()[::7], self.torch.tensor([0.02, 0.98], device=self.dev))
        return ((d - lo) / (hi - lo + 1e-6)).clamp(0, 1).cpu().numpy()   # model output: big = near


def box_depth(dmap, box, w, h):
    """Median depth of the middle half of a box (edges are often background)."""
    if dmap is None:
        return None
    sy, sx = dmap.shape[0] / h, dmap.shape[1] / w
    x1, y1, x2, y2 = box
    cx, cy, bw, bh = (x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) / 4, (y2 - y1) / 4
    a = dmap[max(int((cy - bh) * sy), 0):int((cy + bh) * sy) + 1, max(int((cx - bw) * sx), 0):int((cx + bw) * sx) + 1]
    return float(np.median(a)) if a.size else None


def group(items, overlap, tolerance, use_depth):
    """parent[i] = index of the thing item i is a part of, or -1.
    A part lies mostly inside a bigger box (and, with depth, at about the same depth).
    People are never parts. A part that moved on its own never joins a thing that never moved
    (a car driving past a building is not part of the building)."""
    area = [max((b[2] - b[0]) * (b[3] - b[1]), 1) for b in (it["box"] for it in items)]
    parent = [-1] * len(items)
    for i, a in enumerate(items):
        if a["person"]:
            continue
        best = -1
        for j, b in enumerate(items):
            if j == i or area[j] <= area[i]:
                continue
            ix = max(0, min(a["box"][2], b["box"][2]) - max(a["box"][0], b["box"][0]))
            iy = max(0, min(a["box"][3], b["box"][3]) - max(a["box"][1], b["box"][1]))
            if ix * iy / area[i] < overlap:
                continue
            if use_depth and a["depth"] is not None and b["depth"] is not None \
                    and abs(a["depth"] - b["depth"]) > tolerance:
                continue
            if a["state"] is not None and b["state"] is None:
                continue
            if best < 0 or area[j] < area[best]:
                best = j   # the tightest box around it: wheel -> bicycle, not wheel -> street
        parent[i] = best
    for i in range(len(items)):     # wheel -> bicycle -> ... : point straight at the top thing
        seen = {i}
        while parent[i] >= 0 and parent[parent[i]] >= 0 and parent[parent[i]] not in seen:
            seen.add(parent[i])
            parent[i] = parent[parent[i]]
    return parent


class Engine:
    """Runs everything for one video. Reads `self.s` every frame, so settings change live."""

    def __init__(self, settings, fps=30.0):
        self.s, self.fps = settings, fps
        self.models, self.depth, self.dmap = {}, None, None
        self.pool, self.camera = ThreadPoolExecutor(3), CameraMotion()
        self.moved, self.frame_no, self.t0 = np.zeros((0, 4)), 0, time.time()

    def weights(self, name):
        p = os.path.join(BASE, name)
        return p if os.path.exists(p) else name

    def model(self, key):
        """Load a model the first time it's switched on."""
        if key not in self.models:
            if key == "people":
                self.models[key] = Everything(self.weights("yolo11m-seg.pt"), lambda n: n == "person",
                                              30, 15, 1280, 0.25, True)
            else:
                self.models[key] = Everything(self.weights("yolov8m-oiv7.pt"),
                                              lambda n: n not in WORN and not n.startswith("Human"),
                                              30, 15, 1280, 0.25, False)
        return self.models[key]

    def track(self, m, img, A, imgsz):
        s, h, w = self.s, *img.shape[:2]
        m.mover.hold = round(s.still_seconds * self.fps)
        m.warmup = round(motion_v3.WARMUP_SECONDS * self.fps) if s.entering else 10 ** 9
        m.mover.camera_moved(A)
        r = m.model.track(img, persist=True, tracker="botsort.yaml", classes=m.classes, imgsz=imgsz,
                          conf=s.conf, quantize=16, agnostic_nms=True, verbose=False)[0]
        if r.boxes is None or r.boxes.id is None:
            return []
        polys = r.masks.xy if r.masks is not None else []
        out = []
        for i, (tid, cls, box) in enumerate(zip(r.boxes.id.int().tolist(), r.boxes.cls.int().tolist(),
                                                r.boxes.xyxy.cpu().numpy())):
            poly = polys[i] if i < len(polys) else None
            out.append(dict(tid=tid, name=m.model.names[cls], box=box, poly=poly, person=m.masks,
                            state=m.judge(tid, box, poly, self.frame_no, w, h)))
        return out

    def process(self, img, show_width=960):
        """One frame in, (annotated frame, stats) out."""
        s = self.s
        # ponytail: v2/v3 read their thresholds as module constants; set them here, not edit them
        motion_yolo.MOVE_RATIO, motion_yolo.SHAPE_CHANGE, motion_yolo.CONFIRM = s.move_ratio, s.shape_change, s.confirm
        motion_v3.EDGE = s.edge
        self.frame_no += 1
        h, w = img.shape[:2]
        imgsz = s.imgsz or int(min(max(w, 1280), 1920)) // 32 * 32
        A = self.camera(img, self.moved) if s.camera_fix else np.eye(2, 3)
        want_depth = s.depth_meter or s.depth_view or (s.group_parts and s.depth_check)
        jobs = [self.pool.submit(self.track, self.model(k), img, A, imgsz)
                for k in ("people", "objects") if getattr(s, k)]
        djob = None
        if want_depth and (self.dmap is None or self.frame_no % max(s.depth_every, 1) == 0):
            if self.depth is None:
                self.depth = Depth()
            djob = self.pool.submit(self.depth, img)
        items = [it for j in jobs for it in j.result()]
        if djob:
            self.dmap = djob.result()
        dmap = self.dmap if want_depth else None
        for it in items:
            it["depth"] = box_depth(dmap, it["box"], w, h)
        self.moved = np.array([it["box"] for it in items if it["state"] is not None]).reshape(-1, 4)

        parent = group(items, s.part_overlap, s.depth_tolerance, s.depth_check) if s.group_parts else [-1] * len(items)
        rank = {None: 0, False: 1, True: 2}
        for i, p in enumerate(parent):   # a part moving = its thing moving (wheel -> bicycle)
            if p >= 0:
                items[p]["parts"] = items[p].get("parts", 0) + 1
                if rank[items[i]["state"]] > rank[items[p]["state"]]:
                    items[p]["state"] = items[i]["state"]
        shown = [it for it, p in zip(items, parent) if p < 0 and (s.show == "everything" or it["state"] is not None)]

        scale = show_width / w
        frame = cv2.resize(img, None, fx=scale, fy=scale)
        col = {None: bgr(s.color_idle), True: bgr(s.color_moving), False: bgr(s.color_still)}
        for it in sorted(shown, key=lambda it: it["state"] is not None):   # grey first
            c, st = col[it["state"]], it["state"]
            b = it["box"] * scale
            if st is not None and s.masks and it["poly"] is not None and len(it["poly"]) >= 3:
                draw_mask(frame, it["poly"] * scale, c)
            else:
                x1, y1, x2, y2 = b.astype(int)
                cv2.rectangle(frame, (x1, y1), (x2, y2), c, 1 if st is None else 2)
            if s.depth_meter and it["depth"] is not None:
                x2, y1, y2 = int(b[2]) + 3, int(b[1]), int(b[3])
                cv2.rectangle(frame, (x2, y1), (x2 + 4, y2), (40, 40, 40), -1)
                cv2.rectangle(frame, (x2, y2 - int((y2 - y1) * it["depth"])), (x2 + 4, y2), c, -1)
            if s.labels:
                text = it["name"] if st is None else f"#{it['tid']} {it['name']} {'MOVING' if st else 'STILL'}"
                if it.get("parts"):
                    text += f" +{it['parts']}"
                chip(frame, text, b[0], b[1] - 3, c)
        if s.depth_view and dmap is not None:
            tw = frame.shape[1] // 4
            th = int(tw * dmap.shape[0] / dmap.shape[1])
            inset = cv2.applyColorMap((cv2.resize(dmap, (tw, th)) * 255).astype(np.uint8), cv2.COLORMAP_TURBO)
            frame[8:8 + th, -tw - 8:-8] = inset
            cv2.rectangle(frame, (frame.shape[1] - tw - 9, 7), (frame.shape[1] - 8, 8 + th), (255, 255, 255), 1)
        stats = dict(moving=sum(it["state"] is True for it in shown), still=sum(it["state"] is False for it in shown),
                     things=len(shown), parts=sum(p >= 0 for p in parent),
                     fps=self.frame_no / max(time.time() - self.t0, 1e-6))
        return frame, stats


def main(a):
    s = Settings.load(a.settings) if a.settings else Settings()
    cap = cv2.VideoCapture(int(a.source) if a.source.isdigit() else a.source)
    eng, writer = Engine(s, cap.get(cv2.CAP_PROP_FPS) or 30), None
    while True:
        ok, img = cap.read()
        if not ok or eng.frame_no == a.frames > 0:
            break
        frame, st = eng.process(img)
        chip(frame, f"MOVING {st['moving']}", 10, 28, bgr(s.color_moving))
        chip(frame, f"STILL {st['still']}", 120, 28, bgr(s.color_still))
        chip(frame, f"v4 | {st['things']} things, {st['parts']} parts grouped | {st['fps']:.1f} fps", 10, 54, bgr(s.color_idle))
        if a.out:
            writer = writer or cv2.VideoWriter(a.out, cv2.VideoWriter_fourcc(*"mp4v"), eng.fps, frame.shape[1::-1])
            writer.write(frame)
            continue
        cv2.imshow("motion v4", frame)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
    cap.release()
    if writer:
        writer.release()
    cv2.destroyAllWindows()
    print(f"frames={eng.frame_no} fps={st['fps']:.1f}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("source", nargs="?", default="0")
    p.add_argument("--out")
    p.add_argument("--settings", help="settings.json saved by the app")
    p.add_argument("--frames", type=int, default=0)
    main(p.parse_args())
