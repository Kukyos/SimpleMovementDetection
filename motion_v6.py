"""v6: v5 + small-motion check, a zone, an event log, GPU switch and frame skipping.

v5 calls a person moving when their box shifts or their outline grows (an arm going out). Talking,
blinking or a turned head change neither. v6 can also look at the pixels inside each person's
outline: enough of them changing since the last frame counts as a change, and goes through the
same "frames to confirm" and "stop delay" as v5's box and pose tests.

Also: `zone` (a box drawn on the picture; only things centred inside it count), `gpu` (off = run
the models on the processor), `detect_every` (run the detector every Nth frame; the tracker moves
the boxes along in between), and `events` (who started or stopped moving this frame, for the log).

Usage: python motion_v6.py [source] [--out out.mp4] [--settings settings.json]
       python motion_v6.py --check   (self-test)
"""
import dataclasses

import cv2
import numpy as np
import onnxruntime as ort

import motion_v5   # first: stands in for ultralytics (see motion_v5)
import motion_v4
import motion_yolo
from motion_yolo import Mover, shape

WIDTH = 320          # the check runs at this width: cheap, and sensor noise averages out
LEVEL = 20           # grey levels a pixel must change by
ERODE = 4            # px (at WIDTH) shaved off the outline, so its jitter against the background never counts
EXPOSURE = 0.3       # more than this share of the whole picture changed = lighting/exposure, not motion


@dataclasses.dataclass
class Settings(motion_v4.Settings):
    fine_motion: bool = False    # count small motion inside a person (mouth, eyes, fingers)
    fine_change: float = 0.002   # changed pixels needed, as a share of the picture
    zone: list = dataclasses.field(default_factory=list)   # [x1, y1, x2, y2] as fractions of the picture; [] = all
    gpu: bool = True             # off = models on the processor
    detect_every: int = 1        # run the detector every Nth frame
    save_events: bool = True     # events.csv (engine_v6)
    save_clips: bool = False     # a clip around every movement (engine_v6)


class Net(motion_v5.Net):
    """v5's Net with a processor-only switch: one session per (size, gpu)."""
    use_gpu = True   # set by Engine.process from Settings.gpu
    on_gpu = False   # the last model run actually ran on the graphics card

    def run(self, x, **extra):
        h, w = x.shape[2:]
        key = (h, w, Net.use_gpu)
        if key not in self.sessions:
            so = ort.SessionOptions()
            so.enable_mem_pattern = False   # DirectML requirement
            so.log_severity_level = 3
            for dim, v in zip(self.input.shape, x.shape):
                if isinstance(dim, str):
                    so.add_free_dimension_override_by_name(dim, v)
            want = ("DmlExecutionProvider", "CPUExecutionProvider") if Net.use_gpu else ("CPUExecutionProvider",)
            self.sessions[key] = ort.InferenceSession(self.path, so, providers=[p for p in want if p in ort.get_available_providers()])
        sess = self.sessions[key]
        Net.on_gpu = "DmlExecutionProvider" in sess.get_providers()
        with motion_v5.GPU:
            return sess.run(None, {self.input.name: x.astype(self.dtype, copy=False), **extra})


motion_v5.Net = Net   # ponytail: v5's Yolo and Depth look Net up at call time; patch, don't edit v5

_group = motion_v4.group


def group_marking_parts(items, *a):
    """v4's group(), also marking parts so the event log skips a wheel that "starts moving"."""
    parent = _group(items, *a)
    for it, p in zip(items, parent):
        it["part"] = p >= 0
    return parent


motion_v4.group = group_marking_parts


def in_zone(box, zone, w, h):
    if len(zone) != 4:
        return True
    cx, cy = (box[0] + box[2]) / 2 / w, (box[1] + box[3]) / 2 / h
    return zone[0] <= cx <= zone[2] and zone[1] <= cy <= zone[3]


def changed_pixels(prev, gray):
    """Binary map of pixels that changed between two blurred grey frames (WIDTH wide), or None when
    most of the picture changed at once (auto-exposure, a light switched on).
    ponytail: no camera-shake compensation; a moving camera fires this, but it shifts boxes anyway."""
    diff = (cv2.absdiff(gray, prev) > LEVEL).astype(np.uint8)
    if diff.mean() > EXPOSURE:
        return None
    return cv2.morphologyEx(diff, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))   # drop single-pixel noise


def inside(diff, poly, box, s):
    """Changed pixels inside a person's outline (or box), shrunk by ERODE."""
    m = np.zeros(diff.shape, np.uint8)
    if poly is not None and len(poly) >= 3:
        cv2.fillPoly(m, [np.round(poly * s).astype(np.int32)], 1)
    else:
        x1, y1, x2, y2 = np.round(box * s).astype(int)
        m[max(y1, 0):y2, max(x1, 0):x2] = 1
    m = cv2.erode(m, np.ones((2 * ERODE + 1, 2 * ERODE + 1), np.uint8))
    return int((diff & m).sum())


class FineMover(Mover):
    """v2's Mover, plus a per-frame "small motion seen" flag set by the engine before update()."""

    def __init__(self, hold):
        super().__init__(hold)
        self.fine = {}

    def update(self, tid, box, poly, frame_no, at_border=False):
        if not (self.fine.pop(tid, False) and tid in self.rest):
            return super().update(tid, box, poly, frame_no, at_border)
        # small motion counts like a box or pose change (same streak, same hold)
        self.streak[tid] = self.streak.get(tid, 0) + 1
        if self.streak[tid] >= motion_yolo.CONFIRM:
            self.last_move[tid] = frame_no
            self.rest[tid] = (box, shape(poly, box))
            self.streak[tid] = 0
        if tid not in self.last_move:
            return None
        moving = frame_no - self.last_move[tid] < self.hold
        self.flips += self.state.get(tid, moving) != moving
        self.state[tid] = moving
        return moving


class Engine(motion_v5.Engine):
    def __init__(self, settings, fps=30.0):
        super().__init__(settings, fps)
        self.prev, self.diff, self.scale = None, None, 1.0
        self.seen, self.everything, self.was, self.events = [], [], {}, []

    def model(self, key):
        fresh = key not in self.models
        m = super().model(key)
        if fresh and key == "people":
            m.mover = FineMover(30)
        return m

    def track(self, m, img, A, imgsz):
        s, (h, w) = self.s, img.shape[:2]
        last = getattr(m, "last", None)
        if self.frame_no % max(int(s.detect_every), 1) and last is not None:
            m.mover.camera_moved(A)
            out = coast(m, last)
        else:
            out = m.last = self.detect(m, img, A, imgsz)
        self.everything += out
        out = [it for it in out if in_zone(it["box"], s.zone, w, h)]
        self.seen += out
        return out

    def detect(self, m, img, A, imgsz):   # motion_v5.Engine.track + the small-motion flag
        s, (h, w) = self.s, img.shape[:2]
        m.mover.hold = round(s.still_seconds * self.fps)
        m.warmup = round(motion_v5.motion_v3.WARMUP_SECONDS * self.fps) if s.entering else 10 ** 9
        m.mover.camera_moved(A)
        boxes, scores, cls = m.net.detect(img, imgsz, min(0.1, s.conf), m.classes)
        ids, boxes = m.tracker.update(boxes, scores, s.conf)
        need = s.fine_motion and m.masks and self.diff is not None   # m.masks = this is the people model
        out = []
        for i in np.nonzero(ids)[0]:
            poly = m.net.outline(i) if m.masks else None
            tid = int(ids[i])
            if need:
                m.mover.fine[tid] = inside(self.diff, poly, boxes[i], self.scale) >= s.fine_change * self.diff.size
            out.append(dict(tid=tid, name=m.net.names[int(cls[i])], box=boxes[i], poly=poly, person=m.masks,
                            state=m.judge(tid, boxes[i], poly, self.frame_no, w, h)))
        return out

    def process(self, img, show_width=960):
        Net.use_gpu = self.s.gpu
        self.seen, self.everything = [], []
        frame, st = self.process_v6(img, show_width)
        # v4 keeps moving things out of the camera-shake estimate using only the boxes it was given;
        # with a zone that would let a train outside the zone count as the camera moving
        self.moved = np.array([it["box"] for it in self.everything if it["state"] is not None]).reshape(-1, 4)
        self.events = []
        for it in self.seen:
            key, now = (it["person"], it["tid"]), it["state"]
            before = self.was.get(key)
            self.was[key] = now
            if it.get("part"):
                continue
            if now is True and before is not True:
                self.events.append(dict(id=it["tid"], what=it["name"], event="started moving"))
            elif now is False and before is True:
                self.events.append(dict(id=it["tid"], what=it["name"], event="stopped"))
        z = self.s.zone
        if len(z) == 4:   # dim everything outside the zone
            H, W = frame.shape[:2]
            x1, y1, x2, y2 = int(z[0] * W), int(z[1] * H), int(z[2] * W), int(z[3] * H)
            inside = frame[y1:y2, x1:x2].copy()
            frame //= 2
            frame[y1:y2, x1:x2] = inside
            cv2.rectangle(frame, (x1, y1), (x2 - 1, y2 - 1), (255, 255, 255), 1)
        st["gpu"] = Net.on_gpu
        return frame, st

    def process_v6(self, img, show_width):
        if self.s.fine_motion:
            self.scale = WIDTH / img.shape[1]
            gray = cv2.GaussianBlur(cv2.cvtColor(cv2.resize(img, None, fx=self.scale, fy=self.scale,
                                                            interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY), (5, 5), 0)
            self.diff = None if self.prev is None or self.prev.shape != gray.shape else changed_pixels(self.prev, gray)
            self.prev = gray
        else:
            self.prev = self.diff = None
        return super().process(img, show_width)


def coast(m, last):
    """A frame without detection: move each box on by its track's speed and keep its state.
    Advancing the track's box keeps the next detection's prediction right (one frame ahead).
    ponytail: states only update on detection frames, so they lag by up to detect_every - 1 frames."""
    out = []
    for it in last:
        tr = m.tracker.tracks.get(it["tid"])
        if tr is None:
            continue
        tr[0] = tr[0] + tr[1]
        d = tr[0][:2] - it["box"][:2]
        # only the detector's own keys: process() adds parts/depth to these dicts in place
        out.append(dict(tid=it["tid"], name=it["name"], person=it["person"], state=it["state"],
                        box=tr[0].copy(), poly=None if it["poly"] is None else it["poly"] + d))
    return out


def check():
    rng = np.random.default_rng(0)
    base = cv2.GaussianBlur(rng.integers(60, 200, (240, 320)).astype(np.uint8), (5, 5), 0)
    poly = np.array([[80, 40], [240, 40], [240, 230], [80, 230]], float)
    box = np.array([80, 40, 240, 230], float)
    need = 0.002 * base.size
    blob = base.copy()
    cv2.circle(blob, (160, 120), 12, 255, -1)   # a mouth-sized change inside the person
    assert inside(changed_pixels(base, blob), poly, box, 1.0) >= need, "small change inside missed"
    noisy = np.clip(base + rng.normal(0, 4, base.shape), 0, 255).astype(np.uint8)
    assert inside(changed_pixels(base, noisy), poly, box, 1.0) < need, "sensor noise counted as motion"
    assert changed_pixels(base, cv2.add(base, 40)) is None, "exposure jump counted as motion"
    outside = base.copy()
    cv2.circle(outside, (20, 20), 12, 255, -1)
    assert inside(changed_pixels(base, outside), poly, box, 1.0) == 0, "change outside the person counted"
    m = FineMover(hold=10)
    motion_yolo.CONFIRM = 2
    assert m.update(1, box, None, 0) is None
    for f in (1, 2):
        m.fine[1] = True
        state = m.update(1, box, None, f)
    assert state is True, "two frames of small motion should make it moving"
    assert m.update(1, box, None, 5) is True and m.update(1, box, None, 20) is False, "hold, then stop"
    assert in_zone(box, [], 320, 240) and in_zone(box, [0.4, 0.4, 0.8, 0.8], 320, 240)
    assert not in_zone(box, [0, 0, 0.3, 0.3], 320, 240), "zone"
    t = motion_v5.Tracker()
    t.tracks[7] = [np.array([0., 0, 10, 10]), np.array([2., 0, 2, 0]), 0, 3]
    fake = type("M", (), {"tracker": t})()
    moved = coast(fake, [dict(tid=7, name="car", person=False, box=np.array([0., 0, 10, 10]), poly=None, state=True),
                         dict(tid=8, name="gone", box=box, poly=None, state=None)])
    assert len(moved) == 1 and moved[0]["box"][0] == 2 and moved[0]["state"] is True, "coast"
    print("ok")


if __name__ == "__main__":
    import argparse
    import sys
    if "--check" in sys.argv:
        check()
        sys.exit()
    motion_v4.Engine, motion_v4.Settings = Engine, Settings
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("source", nargs="?", default="0")
    p.add_argument("--out")
    p.add_argument("--settings", help="settings.json saved by the app")
    p.add_argument("--frames", type=int, default=0)
    motion_v4.main(p.parse_args())
