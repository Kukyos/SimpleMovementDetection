"""Red light / green light detector with two modes that can run at the same time.

  people  - YOLO segments + tracks every person; a person is only marked once they move.
  objects - Open Images YOLO tracks movable things (train, car, bus...) the same way, and
            draws immovable things (street light, traffic light, sign...) as STATIC. Those
            should never move, so any "movement" on them is counted as a false alarm.
  both    - the two run in parallel threads on every frame and share one picture.

Movement is judged against where each track last stood still, relative to its own size
(so near and far are judged alike), after cancelling camera shake/pan.

Usage: python motion_yolo.py [source] [--mode people|objects|both] [--out out.mp4]
       source = video file or webcam number (default 0); q quits the window
"""
import argparse
import time
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
from ultralytics import YOLO

MOVE_RATIO = 0.08     # moved = 2+ box edges shifted 8% of the track's height since it last rested...
SHAPE_CHANGE = 0.5    # ...or new body area outside its resting shape > 50% of it (arms/hands);
                      # 0.25 and 0.5 tied box-only on MOT20 crowds, 0.5 = fewer false alarms
CONFIRM = 2           # the change must hold this many frames in a row (kills one-frame glitches)
STILL_SECONDS = 1.0   # only turn red after this long with no real move (kills green/red flicker)
SHOW_WIDTH = 960      # display size only; detection runs on the full frame
GRID = (48, 96)       # (w, h) a body shape is drawn into, so shapes compare at any distance
GREEN, RED, BLUE = (0, 220, 0), (0, 0, 255), (255, 160, 0)   # BGR

MOVABLE = ["Train", "Car", "Bus", "Truck", "Van", "Taxi", "Ambulance", "Bicycle", "Motorcycle",
           "Boat", "Airplane"]
STATIC = ["Street light", "Traffic light", "Traffic sign", "Stop sign", "Fire hydrant",
          "Parking meter", "Bench"]


def warp_box(box, A):
    """Move a box with the camera: apply the 2x3 affine A to its corners, re-fit a box."""
    x1, y1, x2, y2 = box
    pts = np.array([[x1, y1], [x2, y1], [x1, y2], [x2, y2]], np.float64) @ A[:, :2].T + A[:, 2]
    return np.array([*pts.min(0), *pts.max(0)])


def shape(poly, box):
    """Body outline drawn into a fixed GRID, in the coordinates of `box`."""
    out = np.zeros(GRID[::-1], np.uint8)
    if poly is None or len(poly) < 3:
        return None
    wh = np.maximum(box[2:] - box[:2], 1)
    cv2.fillPoly(out, [np.rint((poly - box[:2]) / wh * GRID).astype(np.int32)], 1)
    return out.astype(bool)


def iou(a, b):
    return (a & b).sum() / max((a | b).sum(), 1)


class Mover:
    """Decides, per track id, whether it has moved and whether it is moving right now."""

    def __init__(self, hold):
        self.hold = hold   # frames a track stays "moving" after its last real move
        self.rest = {}     # id -> (box, shape) where it last stood still
        self.streak = {}   # id -> frames in a row the change has held
        self.last_move = {}
        self.state, self.flips = {}, 0   # flips = moving<->still switches (flicker gauge)

    def camera_moved(self, A):
        """The camera moved by A: move every resting reference with it."""
        for tid, (box, shp) in self.rest.items():
            self.rest[tid] = (warp_box(box, A), shp)

    def update(self, tid, box, poly, frame_no, at_border=False):
        """Returns None if this track never moved, else True (moving) / False (stopped).
        at_border: box touches the frame edge (e.g. a long train running through the picture)."""
        if tid not in self.rest:                     # first sighting: remember where it stands
            self.rest[tid] = (box, shape(poly, box))
            return None
        rbox, rshape = self.rest[tid]
        # how far each edge moved (left, top, right, bottom) as a fraction of height.
        # 2nd-biggest: one wobbly edge can't trigger it; walking or a raised arm moves 2+ edges.
        # Cut off by the frame edge, the pinned edge says nothing, so 1 moving edge is enough
        shift = np.sort(np.abs(box - rbox) / max(rbox[3] - rbox[1], 1))[-1 if at_border else -2]
        changed = shift > MOVE_RATIO
        if not changed and rshape is not None:      # same box, different pose? (hands, arms)
            now = shape(poly, rbox)
            # only count body that appeared where there was none: an arm going out adds pixels,
            # someone walking in front only removes them (in crowds that was the #1 false alarm)
            changed = now is not None and (now & ~rshape).sum() / max(rshape.sum(), 1) > SHAPE_CHANGE
        self.streak[tid] = self.streak.get(tid, 0) + 1 if changed else 0
        if self.streak[tid] >= CONFIRM:
            self.last_move[tid] = frame_no
            self.rest[tid] = (box, shape(poly, box))  # new resting reference
            self.streak[tid] = 0
        if tid not in self.last_move:
            return None
        moving = frame_no - self.last_move[tid] < self.hold
        self.flips += self.state.get(tid, moving) != moving
        self.state[tid] = moving
        return moving


class CameraMotion:
    """Frame-to-frame camera movement, from corners on the background (tracked things masked
    out), as a 2x3 affine in full-frame pixels. Identity when the camera is still."""
    WIDTH = 640

    def __init__(self):
        self.prev = None

    def __call__(self, frame, boxes):
        s = self.WIDTH / frame.shape[1]
        gray = cv2.cvtColor(cv2.resize(frame, None, fx=s, fy=s), cv2.COLOR_BGR2GRAY)
        A = np.eye(2, 3)
        if self.prev is not None:
            mask = np.full(gray.shape, 255, np.uint8)
            for x1, y1, x2, y2 in (np.asarray(boxes).reshape(-1, 4) * s).astype(int):
                mask[max(y1, 0):y2, max(x1, 0):x2] = 0
            p0 = cv2.goodFeaturesToTrack(self.prev, 400, 0.01, 8, mask=mask)
            if p0 is not None and len(p0) >= 20:
                p1, ok, _ = cv2.calcOpticalFlowPyrLK(self.prev, gray, p0, None)
                ok = ok.ravel() == 1
                if ok.sum() >= 20:
                    M, _ = cv2.estimateAffinePartial2D(p0[ok], p1[ok], method=cv2.RANSAC,
                                                       ransacReprojThreshold=1.0)
                    if M is not None:
                        A = M
                        A[:, 2] /= s   # translation back to full-frame pixels
        self.prev = gray
        return A


class Mode:
    """One detector + tracker + Mover. Each mode owns its YOLO instance: tracker state lives
    on the model, so two threads must never share one."""

    def __init__(self, weights, wanted, static, hold, imgsz, conf):
        self.model = YOLO(weights)
        self.static = {i for i, n in self.model.names.items() if n in static}
        self.classes = [i for i, n in self.model.names.items() if n in wanted or i in self.static]
        self.mover = Mover(hold)
        self.static_moves = 0   # times an immovable thing "moved" = a false alarm
        self.imgsz, self.conf = imgsz, conf
        self.log = []           # (frame, id, x1, y1, x2, y2, state) for movement_eval.py

    def step(self, frame, A, frame_no):
        """Track one frame. Returns (draw list, boxes seen, moving count, still count)."""
        self.mover.camera_moved(A)
        r = self.model.track(frame, persist=True, tracker="botsort.yaml", classes=self.classes,
                             imgsz=self.imgsz, conf=self.conf, quantize=16, verbose=False)[0]
        draw, n_moving, n_still = [], 0, 0
        boxes = r.boxes.xyxy.cpu().numpy() if r.boxes is not None else np.zeros((0, 4))
        if r.boxes is None or r.boxes.id is None:
            return draw, boxes, 0, 0
        polys = r.masks.xy if r.masks is not None else []
        for i, (tid, cls, box) in enumerate(zip(r.boxes.id.int().tolist(),
                                                r.boxes.cls.int().tolist(), boxes)):
            name = self.model.names[cls]
            poly = polys[i] if i < len(polys) else None
            h, w = frame.shape[:2]
            at_border = box[0] < 2 or box[1] < 2 or box[2] > w - 2 or box[3] > h - 2
            moving = self.mover.update(tid, box, poly, frame_no, at_border and cls not in self.static)
            if cls in self.static:
                if moving:   # ponytail: a lamp post "moving" = tracker/camera error, just counted
                    self.static_moves += 1
                draw.append(("box", box, BLUE, f"{name} STATIC"))
                continue
            self.log.append((frame_no, tid, *box.round(1), {None: "unmarked", True: "moving", False: "still"}[moving]))
            if moving is None:                 # never moved: not marked at all
                continue
            n_moving += moving
            n_still += not moving
            label = f"#{tid} {'' if name == 'person' else name + ' '}{'MOVING' if moving else 'STILL'}"
            draw.append(("mask" if poly is not None and len(poly) >= 3 else "box",
                         poly if poly is not None and len(poly) >= 3 else box,
                         GREEN if moving else RED, label, box))
        return draw, boxes, n_moving, n_still


def draw_mask(frame, poly, color):
    """Body-shaped translucent fill + crisp outline (mask look from
    github.com/chrisoh-zip/instance-segmentation)."""
    poly = np.rint(poly).astype(np.int32)
    x, y, w, h = cv2.boundingRect(poly)
    x, y = max(x, 0), max(y, 0)
    roi = frame[y:y + h, x:x + w]   # only blend inside the outline's box: fast even in crowds
    mask = np.zeros(roi.shape[:2], np.uint8)
    cv2.fillPoly(mask, [poly - (x, y)], 255)
    sel = mask > 0
    roi[sel] = (roi[sel] * 0.55 + np.array(color) * 0.45).astype(np.uint8)
    cv2.polylines(frame, [poly], True, color, 2, cv2.LINE_AA)


def chip(frame, text, x, y, color):
    """Label on a solid colour background so it reads on any footage."""
    (w, h), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
    x, y = max(0, int(x)), max(h + 6, int(y))
    cv2.rectangle(frame, (x, y - h - 6), (x + w + 6, y), color, -1)
    cv2.putText(frame, text, (x + 3, y - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)


def main(a):
    source = int(a.source) if a.source.isdigit() else a.source
    cap = cv2.VideoCapture(source)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    hold = round(STILL_SECONDS * fps)
    if not a.imgsz:   # native width, 1280-1920: on MOT20 1920 found 0.74 of visible people vs 0.51 at 1280
        a.imgsz = int(min(max(cap.get(cv2.CAP_PROP_FRAME_WIDTH), 1280), 1920)) // 32 * 32
    modes = []
    if a.mode in ("people", "both"):
        modes.append(Mode(a.people_model, ["person"], [], hold, a.imgsz, a.conf))
    if a.mode in ("objects", "both"):
        modes.append(Mode(a.objects_model, MOVABLE, STATIC, hold, a.imgsz, a.conf))
    pool = ThreadPoolExecutor(len(modes))   # modes run side by side on the same frame
    camera = CameraMotion()
    boxes, frame_no, writer, t0 = np.zeros((0, 4)), 0, None, time.time()
    pan = 0.0   # total camera travel in pixels (how much compensation had to do)
    while True:
        ok, img = cap.read()
        if not ok or frame_no == a.frames > 0:
            break
        frame_no += 1
        A = camera(img, boxes) if not a.no_cam else np.eye(2, 3)   # boxes = last frame's
        pan += float(np.hypot(*A[:, 2]))
        results = list(pool.map(lambda m: m.step(img, A, frame_no), modes))

        scale = SHOW_WIDTH / img.shape[1]
        frame = cv2.resize(img, None, fx=scale, fy=scale)
        n_moving = n_still = 0
        for draw, _, m, s in results:
            n_moving, n_still = n_moving + m, n_still + s
            for kind, geom, color, label, *box in draw:
                if kind == "mask":
                    draw_mask(frame, geom * scale, color)
                else:
                    x1, y1, x2, y2 = (geom * scale).astype(int)
                    cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                bx = (box[0] if box else geom) * scale
                chip(frame, label, bx[0], bx[1] - 3, color)
        boxes = np.concatenate([b for _, b, _, _ in results]) if results else boxes
        chip(frame, f"MOVING {n_moving}", 10, 28, GREEN)
        chip(frame, f"STILL {n_still}", 120, 28, RED)
        chip(frame, f"{a.mode} | {frame_no / (time.time() - t0):.1f} fps", 10, 54, (200, 200, 200))
        if a.out:
            if writer is None:
                writer = cv2.VideoWriter(a.out, cv2.VideoWriter_fourcc(*"mp4v"), fps, frame.shape[1::-1])
            writer.write(frame)
            continue
        cv2.imshow("motion", frame)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
    cap.release()
    if writer:
        writer.release()
    cv2.destroyAllWindows()
    if a.log:
        with open(a.log, "w") as f:
            f.write("frame,id,x1,y1,x2,y2,state\n")
            f.writelines(",".join(map(str, row)) + "\n" for m in modes for row in m.log)
    flips =sum(m.mover.flips for m in modes)
    tracks = sum(len(m.mover.state) for m in modes)
    static = sum(m.static_moves for m in modes)
    print(f"frames={frame_no} fps={frame_no / (time.time() - t0):.1f} movers={tracks} "
          f"flips={flips} static_false_moves={static} camera_travel_px={pan:.0f}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("source", nargs="?", default="0")
    p.add_argument("--mode", choices=["people", "objects", "both"], default="both")
    p.add_argument("--out", help="render to this mp4 instead of a window")
    p.add_argument("--people-model", default="yolo11m-seg.pt")   # n/s/m/l: speed vs accuracy
    p.add_argument("--objects-model", default="yolov8m-oiv7.pt")  # Open Images: has Street light
    p.add_argument("--imgsz", type=int, default=0)   # 0 = native width; bigger sees smaller/farther things
    p.add_argument("--conf", type=float, default=0.25)
    p.add_argument("--no-cam", action="store_true", help="turn off camera-motion compensation")
    p.add_argument("--shape-change", type=float, default=SHAPE_CHANGE, help="1 turns the pose test off")
    p.add_argument("--frames", type=int, default=0, help="stop after this many frames (0 = all)")
    p.add_argument("--log", help="write every track's box + state per frame to this csv")
    args = p.parse_args()
    SHAPE_CHANGE = args.shape_change
    main(args)
