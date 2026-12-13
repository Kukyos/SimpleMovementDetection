"""v5: v4 without PyTorch. Same rules, same settings, same app.

The three models (people, objects, depth) run as ONNX files on ONNX Runtime with DirectML, so any
DirectX 12 graphics card works (NVIDIA, AMD or Intel), with the processor as fallback. Tracking is a
small ByteTrack-style tracker instead of Ultralytics' BoT-SORT. The Windows app shrinks from about
4 GB to a few hundred MB. Models: python export_onnx.py (once, in the v4 environment).

Usage: python motion_v5.py [source] [--out out.mp4] [--settings settings.json]
"""
import ast
import os
import sys
import threading
import types

try:
    import ultralytics  # noqa: F401  (dev machine: the real thing)
except ImportError:   # ponytail: v2/v3 import YOLO at module level; v5 never calls it, so a stub will do
    sys.modules["ultralytics"] = types.ModuleType("ultralytics")
    sys.modules["ultralytics"].YOLO = None

import cv2
import numpy as np
import onnxruntime as ort

import motion_v3
import motion_v4
from motion_v3 import WORN, Everything
from motion_yolo import CameraMotion, Mover

MODELS = os.path.join(motion_v4.BASE, "models", "onnx")
GPU = threading.Lock()   # DirectML fails when two threads run models at the same moment; pre/post-processing stays parallel


class Net:
    """One ONNX model on DirectML (any DX12 GPU) or, without one, the processor.
    The files accept any image size, but DirectML runs 2.5x faster when the size is fixed when the
    session is made, so there is one session per input size (a video keeps one size)."""

    def __init__(self, name):
        self.path = os.path.join(MODELS, name)
        self.sessions = {}
        quiet = ort.SessionOptions()
        quiet.log_severity_level = 3
        probe = ort.InferenceSession(self.path, quiet, providers=["CPUExecutionProvider"])
        self.input = probe.get_inputs()[0]
        self.dtype = np.float16 if "float16" in self.input.type else np.float32
        self.meta = probe.get_modelmeta().custom_metadata_map

    def run(self, x, **extra):
        h, w = x.shape[2:]
        if (h, w) not in self.sessions:
            so = ort.SessionOptions()
            so.enable_mem_pattern = False   # DirectML requirement
            so.log_severity_level = 3
            for dim, v in zip(self.input.shape, x.shape):
                if isinstance(dim, str):
                    so.add_free_dimension_override_by_name(dim, v)
            providers = [p for p in ("DmlExecutionProvider", "CPUExecutionProvider") if p in ort.get_available_providers()]
            self.sessions[(h, w)] = ort.InferenceSession(self.path, so, providers=providers)
        with GPU:
            return self.sessions[(h, w)].run(None, {self.input.name: x.astype(self.dtype, copy=False), **extra})


def letterbox(img, size):
    """Scale the long side to `size`, pad each side to a multiple of 32 (as Ultralytics does)."""
    h, w = img.shape[:2]
    r = size / max(h, w)
    nw, nh = round(w * r), round(h * r)
    W, H = -(-nw // 32) * 32, -(-nh // 32) * 32
    px, py = (W - nw) // 2, (H - nh) // 2
    canvas = np.full((H, W, 3), 114, np.uint8)
    canvas[py:py + nh, px:px + nw] = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LINEAR)
    return canvas, r, px, py


class Yolo:
    """A YOLO (detect or segment) ONNX model: boxes, scores, classes and, for segment models, outlines."""

    def __init__(self, name):
        self.net = Net(name)
        self.names = ast.literal_eval(self.net.meta["names"])
        self.mask, self.mask_for = None, None

    def detect(self, img, size, low, classes, iou=0.7):
        """Every box scoring above `low` (weak ones keep half-hidden tracks alive), overlaps merged
        across classes. Returns boxes (n,4) in image pixels, scores, class ids."""
        canvas, self.r, self.px, self.py = letterbox(img, size)
        x = cv2.dnn.blobFromImage(canvas, 1 / 255, swapRB=True)   # (1,3,H,W) float32 RGB, in C++
        if self.mask_for is not classes:   # 1 for wanted classes; the model zeroes the rest on the GPU
            self.mask = np.isin(np.arange(len(self.names)), classes).astype(np.float16)
            self.mask_for = classes
        out = self.net.run(x, class_mask=self.mask)      # boxes, best score, best class (+ mask coefs, protos)
        boxes, score, cls = out[0][0], out[1][0], out[2][0]
        keep = np.nonzero(score > low)[0]
        cx, cy, bw, bh = boxes[:, keep]
        xywh = np.stack([cx - bw / 2, cy - bh / 2, bw, bh], 1)
        idx = np.array(cv2.dnn.NMSBoxes(xywh.tolist(), score[keep].tolist(), low, iou), int).reshape(-1)
        keep = keep[idx]
        boxes = xywh[idx].copy()
        boxes[:, 2:] += boxes[:, :2]
        self.coef = out[3][0][:, keep].T if len(out) > 3 else None
        self.proto = out[4][0] if len(out) > 3 else None
        self.in_boxes = boxes.copy()
        h, w = img.shape[:2]
        boxes = (boxes - [self.px, self.py, self.px, self.py]) / self.r
        boxes = np.clip(boxes, 0, [w, h, w, h])
        return boxes, score[keep], cls[keep]

    def outline(self, i):
        """Body outline of detection i from the last detect(), as an (n,2) polygon in image pixels."""
        if self.proto is None:
            return None
        c, mh, mw = self.proto.shape                     # proto is 1/4 of the input size
        x1, y1, x2, y2 = self.in_boxes[i] / 4
        x1, y1 = max(int(x1), 0), max(int(y1), 0)
        x2, y2 = min(int(np.ceil(x2)), mw), min(int(np.ceil(y2)), mh)
        if x2 - x1 < 2 or y2 - y1 < 2:
            return None
        m = (self.coef[i] @ self.proto[:, y1:y2, x1:x2].reshape(c, -1)).reshape(y2 - y1, x2 - x1)
        ow, oh = (x2 - x1) * 4 / self.r, (y2 - y1) * 4 / self.r
        m = cv2.resize(m, (max(int(ow), 1), max(int(oh), 1))) > 0   # logit > 0 = sigmoid > 0.5
        cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not cs:
            return None
        poly = max(cs, key=cv2.contourArea).reshape(-1, 2).astype(np.float32)
        return poly + [(x1 * 4 - self.px) / self.r, (y1 * 4 - self.py) / self.r] if len(poly) >= 3 else None


def iou(a, b):
    """IoU between every box in a (n,4) and b (m,4)."""
    tl = np.maximum(a[:, None, :2], b[None, :, :2])
    br = np.minimum(a[:, None, 2:], b[None, :, 2:])
    inter = np.prod(np.clip(br - tl, 0, None), 2)
    area = lambda x: np.prod(x[:, 2:] - x[:, :2], 1)
    return inter / (area(a)[:, None] + area(b)[None] - inter + 1e-9)


def greedy(m, thresh):
    """Pairs (row, col) by highest IoU first, each row/col used once. ponytail: greedy instead of
    Hungarian; same result whenever boxes don't overlap two tracks equally."""
    pairs, used_r, used_c = [], set(), set()
    for r, c in zip(*np.unravel_index(np.argsort(-m, axis=None), m.shape)):
        if m[r, c] < thresh:
            break
        if r not in used_r and c not in used_c:
            pairs.append((r, c))
            used_r.add(r)
            used_c.add(c)
    return pairs


class Tracker:
    """ByteTrack-style. Confident boxes are matched to tracks first; weak boxes (a half-hidden person)
    may then keep an existing track alive but never start one. A new track only counts once it is
    seen a second time (one-frame flickers never become things). Boxes are smoothed with an
    alpha-beta filter (a light Kalman filter): detector jitter on a lamp post stays out, real motion
    gets through without lag. A track unseen for `max_age` frames is dropped."""
    ALPHA, BETA = 0.5, 0.2   # how much of each new measurement to trust: position, speed

    def __init__(self, max_age=30):
        self.max_age, self.tracks, self.next_id = max_age, {}, 1   # id -> [box, velocity, frames unseen, sightings]

    def update(self, boxes, scores, high):
        """Returns (track id per box, smoothed boxes). Id 0 = not shown (unmatched weak box, or a track
        seen only once so far)."""
        ids = np.zeros(len(boxes), int)
        out = boxes.copy()
        tids = list(self.tracks)
        pred = np.array([b + v * (lost + 1) for b, v, lost, _ in self.tracks.values()]).reshape(-1, 4)
        strong = np.nonzero(scores >= high)[0]
        weak = np.nonzero(scores < high)[0]
        free = set(range(len(tids)))
        for stage, (dets, thresh) in enumerate(((strong, 0.2), (weak, 0.5))):
            rows = sorted(free) if stage == 0 else [t for t in sorted(free) if self.tracks[tids[t]][2] == 0]
            if not len(dets) or not rows:
                continue
            for r, c in greedy(iou(pred[rows], boxes[dets]), thresh):
                t, d = rows[r], dets[c]
                _, v, lost, seen = self.tracks[tids[t]]
                miss = boxes[d] - pred[t]
                box = pred[t] + self.ALPHA * miss
                self.tracks[tids[t]] = [box, v + self.BETA * miss / (lost + 1), 0, seen + 1]
                ids[d], out[d] = tids[t], box
                free.discard(t)
        for t in free:
            tr = self.tracks[tids[t]]
            tr[2] += 1
            if tr[2] > self.max_age or tr[3] < 2:   # never-confirmed tracks go at their first miss
                del self.tracks[tids[t]]
        for d in strong:
            if not ids[d]:
                self.tracks[self.next_id] = [boxes[d], np.zeros(4), 0, 1]
                ids[d] = -self.next_id   # tentative
                self.next_id += 1
        ids[ids < 0] = 0
        return ids, out


class Depth:
    """Depth Anything V2 Small on ONNX Runtime. Same output as v4's: 0 = far .. 1 = near."""

    def __init__(self):
        self.net = Net("depth-anything-v2-small.onnx")
        self.mean = np.array([0.485, 0.456, 0.406], np.float32)
        self.std = np.array([0.229, 0.224, 0.225], np.float32)

    def __call__(self, frame):
        h, w = frame.shape[:2]
        H = 392
        W = max(14, round(w * H / h / 14) * 14)
        x = cv2.cvtColor(cv2.resize(frame, (W, H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
        x = ((x.astype(np.float32) / 255 - self.mean) / self.std).transpose(2, 0, 1)[None]
        d = self.net.run(x)[0][0].astype(np.float32)
        lo, hi = np.percentile(d[::4, ::4], [2, 98])
        return np.clip((d - lo) / (hi - lo + 1e-6), 0, 1)


class SteadyCamera(CameraMotion):
    """v2's camera-motion estimate with a dead zone. On a still camera, big things moving through the
    background (a barrier arm, a train) make the estimate wobble by fractions of a pixel; added up
    over hundreds of frames, that dragged still things' resting boxes until they "moved". Under half a
    pixel of shift (and 0.1% of zoom or turn) now counts as no camera motion. Real shake and pans
    are far larger. ponytail: a pan slower than 0.5 px per frame (15 px/s) isn't compensated."""

    def __call__(self, frame, boxes):
        A = super().__call__(frame, boxes)
        if np.abs(A[:, 2]).max() < 0.5 and np.abs(A[:, :2] - np.eye(2)).max() < 1e-3:
            return np.eye(2, 3)
        return A


class Engine(motion_v4.Engine):
    """v4's engine with the PyTorch parts swapped out: detection, tracking and depth."""

    def __init__(self, settings, fps=30.0):
        super().__init__(settings, fps)
        self.camera = SteadyCamera()

    def model(self, key):
        if key not in self.models:
            people = key == "people"
            m = Everything.__new__(Everything)   # v3's judge() + v2's Mover, without a YOLO object
            m.mover, m.warmup, m.entered_at, m.masks = Mover(30), 15, {}, people
            m.net = Yolo("yolo11m-seg.onnx" if people else "yolov8m-oiv7.onnx")
            wanted = (lambda n: n == "person") if people else (lambda n: n not in WORN and not n.startswith("Human"))
            m.classes = np.array([i for i, n in m.net.names.items() if wanted(n)])
            # remember an unseen thing for 3 s: forgetting sooner made a sign that flickered out of
            # detection come back as "new", and things new at the frame edge count as moving
            # (fixed things shown MOVING on the crossing clip: 248 frames at 1 s, 120 at 3 s; v4: 146)
            m.tracker = Tracker(max_age=round(3 * self.fps))
            self.models[key] = m
        return self.models[key]

    def track(self, m, img, A, imgsz):
        s, (h, w) = self.s, img.shape[:2]
        m.mover.hold = round(s.still_seconds * self.fps)
        m.warmup = round(motion_v3.WARMUP_SECONDS * self.fps) if s.entering else 10 ** 9
        m.mover.camera_moved(A)
        boxes, scores, cls = m.net.detect(img, imgsz, min(0.1, s.conf), m.classes)
        ids, boxes = m.tracker.update(boxes, scores, s.conf)
        out = []
        for i in np.nonzero(ids)[0]:
            poly = m.net.outline(i) if m.masks else None
            out.append(dict(tid=int(ids[i]), name=m.net.names[int(cls[i])], box=boxes[i], poly=poly, person=m.masks,
                            state=m.judge(int(ids[i]), boxes[i], poly, self.frame_no, w, h)))
        return out

    def process(self, img, show_width=960):
        if self.depth is None:
            self.depth = Depth()   # v4 would build its PyTorch depth model here
        return super().process(img, show_width)


if __name__ == "__main__":
    import argparse
    motion_v4.Engine = Engine   # v4's command line, running this engine
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("source", nargs="?", default="0")
    p.add_argument("--out")
    p.add_argument("--settings", help="settings.json saved by the app")
    p.add_argument("--frames", type=int, default=0)
    motion_v4.main(p.parse_args())
