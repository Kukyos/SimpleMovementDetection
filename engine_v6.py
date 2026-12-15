"""Engine process for the v6 Motion Studio (Rust/Rune window). The window starts this with
`python engine_v6.py` and talks to it over stdin/stdout:

  in  (stdin, one JSON object per line):
      {"cmd": "settings", ...Settings fields}   {"cmd": "open", "source": "clip.mp4" | 0}
      {"cmd": "pause", "on": true}  {"cmd": "record", "path": "out.mp4" | null}  {"cmd": "stop"}
  out (stdout, binary): u32 LE header length, header JSON; a header with "w" and "h" is
      followed by w*h*4 RGBA bytes. Headers: {"status": str} | {"w", "h", "st": {...}, "ev": [...]}
      | {"ended": true} | {"folder": str} (where events.csv and clips go)

Events (something started moving / stopped) go to <folder>/events.csv; with save_clips on, every
movement is also saved as a clip from PRE seconds before it starts to POST seconds after it ends.

`python engine_v6.py --check` runs the protocol on a synthetic clip and exits.
"""
import collections
import csv
import datetime
import json
import os
import re
import struct
import sys
import threading
import time
import traceback

import motion_v6   # first: its motion_v5 import stands in for ultralytics, which v2/v3 import but v5 never uses
import cv2
from motion_v6 import Settings

OUT = sys.stdout.buffer
OUT_LOCK = threading.Lock()
FOLDER = os.path.join(os.path.expanduser("~"), "Videos", "Motion Studio")
PRE, POST = 3.0, 3.0   # seconds of video kept before a movement starts / after it ends


# ---- camera helpers, copied from motion_studio so the engine doesn't load PySide6 (Qt)
def hide_password(url):
    return re.sub(r"(://[^:/@]+:)[^@]*@", r"\1•••@", url)


def is_live(source):
    return isinstance(source, int) or "://" in str(source)


def describe(source, cameras=()):
    if isinstance(source, int):
        return f"webcam {source + 1}"
    for c in cameras:
        if c["url"] == source:
            return c["name"]
    return hide_password(source) if "://" in source else os.path.basename(source)


def no_picture_help(source):
    if isinstance(source, int):
        return ("Close other apps using the camera (Zoom, Teams, Camera) and check Windows Settings > "
                "Privacy > Camera lets desktop apps use it.")
    if source.startswith("http"):
        return ("Check the phone and this PC are on the same Wi-Fi, the IP Webcam app is running "
                "(Start server), and the address opens in a browser.")
    return "Check the IP address, username and password, and that RTSP is turned on in the camera's settings."


def open_source(source):
    if isinstance(source, int):
        return cv2.VideoCapture(source, cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY)
    return cv2.VideoCapture(source, cv2.CAP_FFMPEG, [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 8000,
                                                     cv2.CAP_PROP_READ_TIMEOUT_MSEC, 8000])


class Latest:
    """Reads a live camera on its own thread and keeps only the newest frame. Reconnects by itself."""

    def __init__(self, source):
        self.source, self.frame, self.lost, self.alive = source, None, False, True
        self.lock = threading.Lock()
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        cap = open_source(self.source)
        while self.alive:
            ok, f = cap.read() if cap.isOpened() else (False, None)
            if ok:
                self.lost = False
                with self.lock:
                    self.frame = f
                continue
            self.lost = True
            cap.release()
            time.sleep(2)
            if self.alive:
                cap = open_source(self.source)
        cap.release()

    def take(self):
        with self.lock:
            f, self.frame = self.frame, None
        return f


# ---- event log and clips
def log_events(rows, folder=None):
    """Append rows (dicts) to <folder>/events.csv, writing the header for a new file."""
    path = os.path.join(folder or FOLDER, "events.csv")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["date", "time", "source", "video_time", "id", "thing", "event", "clip"])
        if new:
            w.writeheader()
        w.writerows(rows)


class Clips:
    """Keeps the last PRE seconds of frames. start() writes them into a new clip; the clip then
    takes every frame until POST seconds pass with nothing moving.
    ponytail: holds PRE s of 960-wide frames in memory (~140 MB at 30 fps); no cap on clip length."""

    def __init__(self, fps, folder=None):
        self.fps, self.folder = fps, folder or FOLDER
        self.pre = collections.deque(maxlen=max(1, round(PRE * fps)))
        self.writer, self.name, self.left = None, None, 0

    def add(self, frame, moving, started):
        """One annotated frame. Returns the clip's file name when a clip was just finished."""
        if self.writer is None and started:
            os.makedirs(self.folder, exist_ok=True)
            self.name = datetime.datetime.now().strftime("clip_%Y-%m-%d_%H-%M-%S.mp4")
            self.writer = cv2.VideoWriter(os.path.join(self.folder, self.name), cv2.VideoWriter_fourcc(*"mp4v"),
                                          round(self.fps, 1), frame.shape[1::-1])
            for f in self.pre:
                self.writer.write(f)
            self.pre.clear()
        if self.writer is None:
            self.pre.append(frame)
            return None
        self.writer.write(frame)
        self.left = round(POST * self.fps) if moving else self.left - 1
        return self.close() if self.left <= 0 else None

    def close(self):
        if self.writer is None:
            return None
        self.writer.release()
        self.writer = None
        return self.name


def send(head, rgba=None):
    h = json.dumps(head).encode()
    with OUT_LOCK:
        OUT.write(struct.pack("<I", len(h)) + h)
        if rgba is not None:
            OUT.write(rgba)
        OUT.flush()


class Player:
    def __init__(self, source, s):
        self.source, self.s = source, s
        self.running, self.paused, self.rec_path, self.writer = True, False, None, None
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def stop(self):
        self.running = False
        self.thread.join()

    def run(self):
        try:
            self.play()
        except Exception as e:
            traceback.print_exc(file=sys.stderr)
            send({"status": f"Stopped: {type(e).__name__}: {e}"})
        finally:
            if self.writer is not None:
                self.writer.release()
            send({"ended": True})

    def play(self):   # motion_studio.Worker.play, minus Qt
        live, what = is_live(self.source), describe(self.source, self.s.cameras)
        send({"status": f"Connecting to {what}…"})
        if live:
            feed = Latest(self.source)
            t = time.time()
            while feed.frame is None and self.running and time.time() - t < 15:
                time.sleep(0.05)
            if feed.frame is None:
                feed.alive = False
                send({"status": f"No picture from {what}. {no_picture_help(self.source)}"})
                return
            fps = 10.0
        else:
            cap = cv2.VideoCapture(self.source)
            if not cap.isOpened():
                send({"status": f"Can't open {what}. Is it a video file?"})
                return
            fps = cap.get(cv2.CAP_PROP_FPS) or 30
        send({"status": "Loading models (first time takes a moment)…"})
        eng = motion_v6.Engine(self.s, fps)
        clips, n = None, 0
        try:
            while self.running:
                if self.paused:
                    time.sleep(0.03)
                    continue
                t0 = time.time()
                if live:
                    img = feed.take()
                    if img is None:
                        if feed.lost:
                            send({"status": f"Lost {what}, reconnecting…"})
                        time.sleep(0.01)
                        continue
                else:
                    ok, img = cap.read()
                    if not ok:
                        send({"status": "Finished. Open another video or press Play to restart."})
                        break
                frame, st = eng.process(img)
                n += 1
                if live:
                    eng.fps = 0.9 * eng.fps + 0.1 / max(time.time() - t0, 1e-3)
                ev, clip = self.events(eng.events, what, live, n, fps), None
                if self.s.save_clips:
                    clips = clips or Clips(eng.fps)
                    clip = clips.add(frame, st["moving"] > 0, any(e["event"] == "started moving" for e in eng.events))
                elif clips:
                    clip, clips = clips.close(), None
                if clip:
                    ev.append({"t": ev[-1]["t"] if ev else time.strftime("%H:%M:%S"), "text": f"Saved {clip}"})
                    if self.s.save_events:
                        now = datetime.datetime.now()
                        log_events([dict(date=now.strftime("%Y-%m-%d"), time=now.strftime("%H:%M:%S"), source=what,
                                         event="clip saved", clip=clip)])
                if self.rec_path:
                    if self.writer is None:
                        self.writer = cv2.VideoWriter(self.rec_path, cv2.VideoWriter_fourcc(*"mp4v"),
                                                      round(eng.fps, 1), frame.shape[1::-1])
                    self.writer.write(frame)
                elif self.writer is not None:
                    self.writer.release()
                    self.writer = None
                rgba = cv2.cvtColor(frame, cv2.COLOR_BGR2RGBA)
                send({"w": rgba.shape[1], "h": rgba.shape[0], "st": {k: (float(v) if k == "fps" else int(v)) for k, v in st.items()},
                      "ev": ev}, rgba.tobytes())
                if not live:
                    time.sleep(max(0.0, 1 / fps - (time.time() - t0)))
        finally:
            if clips:
                clips.close()
            if live:
                feed.alive = False
            else:
                cap.release()

    def events(self, events, what, live, n, fps):
        """Log this frame's events to events.csv; returns them as {"t", "text"} for the window.
        Live cameras are stamped with the clock, files with the position in the video."""
        if not events:
            return []
        now = datetime.datetime.now()
        pos = "" if live else f"{int(n / fps // 60)}:{n / fps % 60:04.1f}"
        if self.s.save_events:
            log_events([dict(date=now.strftime("%Y-%m-%d"), time=now.strftime("%H:%M:%S"), source=what,
                             video_time=pos, id=e["id"], thing=e["what"], event=e["event"]) for e in events])
        return [{"t": pos or now.strftime("%H:%M:%S"), "text": f"#{e['id']} {e['what']} {e['event']}"} for e in events]


def probe(source):
    """Add-camera dialog's Test button: does the address give a picture within ~8 s?"""
    cap = open_source(source)
    ok = cap.isOpened() and cap.read()[0]
    cap.release()
    send({"probe": source, "ok": bool(ok), "help": "" if ok else no_picture_help(source)})


def main(lines):
    s, player = Settings(), None
    send({"folder": FOLDER})
    for line in lines:
        try:
            m = json.loads(line)
        except ValueError:
            continue
        cmd = m.pop("cmd", None)
        if cmd == "settings":
            for k, v in m.items():
                if k in Settings.__dataclass_fields__:
                    setattr(s, k, v)   # the running engine reads these live
        elif cmd == "open":
            if player:
                player.stop()
            player = Player(m["source"], s)
        elif cmd == "pause" and player:
            player.paused = bool(m.get("on"))
        elif cmd == "record" and player:
            player.rec_path = m.get("path")
        elif cmd == "probe":
            threading.Thread(target=probe, args=(m["source"],), daemon=True).start()
        elif cmd == "stop":
            break
    if player:
        player.stop()


def check():
    """Writes a 1 s synthetic clip, plays it through main() and checks frames come back."""
    import io
    import numpy as np
    clip = os.path.join(os.environ.get("TEMP", "."), "engine_v6_check.mp4")
    w = cv2.VideoWriter(clip, cv2.VideoWriter_fourcc(*"mp4v"), 10, (320, 240))
    for i in range(10):
        f = np.zeros((240, 320, 3), np.uint8)
        cv2.rectangle(f, (20 + 20 * i, 80), (80 + 20 * i, 160), (255, 255, 255), -1)
        w.write(f)
    w.release()
    global OUT
    OUT = io.BytesIO()
    done = threading.Event()
    real_send = send

    def feed():
        yield json.dumps({"cmd": "open", "source": clip})
        done.wait(120)
        yield json.dumps({"cmd": "stop"})
    globals()["send"] = lambda head, rgba=None: (real_send(head, rgba), head.get("ended") and done.set())
    main(feed())
    data, i, frames = OUT.getvalue(), 0, 0
    while i < len(data):
        n = struct.unpack_from("<I", data, i)[0]
        head = json.loads(data[i + 4:i + 4 + n])
        i += 4 + n
        if "w" in head:
            i += head["w"] * head["h"] * 4
            frames += 1
    assert i == len(data), "stream misaligned"
    assert frames >= 5, f"only {frames} frames"
    assert "PySide6" not in sys.modules, "engine pulled in Qt"
    folder = os.path.join(os.environ.get("TEMP", "."), "engine_v6_clips")
    c, f, names = Clips(10, folder), np.zeros((240, 320, 3), np.uint8), []
    for i in range(100):   # still 0-39, moving 40-59, still after: one clip, 30 pre + 20 moving + 30 post frames
        names.append(c.add(f, 40 <= i < 60, i == 40))
    done_at = [i for i, x in enumerate(names) if x]
    assert done_at == [89], f"clip should end 3 s after the movement: {done_at}"
    cap = cv2.VideoCapture(os.path.join(folder, names[89]))
    assert int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) == 80, cap.get(cv2.CAP_PROP_FRAME_COUNT)
    cap.release()
    log_events([dict(date="d", time="t", source="s", event="started moving")], folder)
    assert "started moving" in open(os.path.join(folder, "events.csv")).read()
    print(f"ok: {frames} frames, clips, events")


if __name__ == "__main__":
    if "--check" in sys.argv:
        check()
    else:
        main(sys.stdin)
