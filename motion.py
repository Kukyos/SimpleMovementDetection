"""Motion detector: tracks objects once they first move, labels each MOVING / NOT MOVING.
Usage: python motion.py [video_file]      (no argument = webcam, press q to quit)
"""
import sys
import cv2

WIDTH = 640         # frames are shrunk to this width first: faster, and less pixel noise
WARMUP = 60         # frames spent just learning the background before tracking starts
LOST_FRAMES = 75    # forget an object not seen for this long (ghosts, things that left)
MIN_AREA = 500      # ignore blobs smaller than this (pixels) - filters noise
MATCH_DIST = 80     # a blob this close to a known object is the same object
MOVE_PX = 8         # object must shift this far from its anchor to count as moved
MOVING_FRAMES = 15  # "MOVING" stays on this many frames after the last real move
CONFIRM_HITS = 8    # a new blob must be seen this many frames before it gets a box...
INTENT_PX = 50      # ...and must have travelled this far from where it first appeared
CANDIDATE_LOST = 5  # a candidate unseen for this many frames is dropped (it was noise)


class Tracker:
    def __init__(self):
        self.objects = {}      # id -> confirmed object (these get boxes)
        self.candidates = []   # unconfirmed blobs on probation (no box, no id yet)
        self.next_id = 1

    def update(self, boxes, frame_no):
        """boxes: list of (x, y, w, h) found this frame. Updates objects and candidates."""
        taken = set()  # blobs already claimed this frame (by python id())
        for x, y, w, h in boxes:
            c = (x + w // 2, y + h // 2)
            o = nearest(c, self.objects.values(), taken)  # 1) a known object?
            if o is None:
                cand = nearest(c, self.candidates, taken)  # 2) a candidate on probation?
                if cand is None:  # 3) brand new blob: start probation
                    cand = {"start": c, "hits": 0}
                    self.candidates.append(cand)
                cand["hits"] += 1
                o = cand
                # promote only if seen several frames AND it travelled: noise flickers in place
                if cand["hits"] >= CONFIRM_HITS and dist(c, cand["start"]) > INTENT_PX:
                    self.candidates.remove(cand)
                    o = {"anchor": c, "last_move": frame_no}
                    self.objects[self.next_id] = o
                    self.next_id += 1
            taken.add(id(o))
            o["center"], o["box"], o["seen"] = c, (x, y, w, h), frame_no
            if "anchor" in o and dist(c, o["anchor"]) > MOVE_PX:  # real movement, not jitter
                o["anchor"], o["last_move"] = c, frame_no

        # forget confirmed objects not seen for a long time, candidates not seen for a short time
        self.objects = {i: o for i, o in self.objects.items() if frame_no - o["seen"] < LOST_FRAMES}
        self.candidates = [c for c in self.candidates if frame_no - c["seen"] < CANDIDATE_LOST]

    def is_moving(self, oid, frame_no):
        return frame_no - self.objects[oid]["last_move"] < MOVING_FRAMES


def nearest(c, things, taken):
    """Closest thing (within MATCH_DIST) to point c that isn't already claimed, else None."""
    best, best_d = None, MATCH_DIST
    for t in things:
        d = dist(c, t["center"])
        if id(t) not in taken and d < best_d:
            best, best_d = t, d
    return best


def dist(a, b):
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5


def find_blobs(mask):
    """Turn a black/white motion mask into a list of bounding boxes."""
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, None, iterations=2)  # erase speckle noise
    mask = cv2.dilate(mask, None, iterations=3)  # merge nearby fragments (e.g. a person's limbs)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    return [cv2.boundingRect(c) for c in contours if cv2.contourArea(c) > MIN_AREA]


def main(source):
    cap = cv2.VideoCapture(source)
    bg = cv2.createBackgroundSubtractorMOG2(varThreshold=40, detectShadows=True)  # learns the still background
    tracker = Tracker()
    frame_no = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frame_no += 1
        frame = cv2.resize(frame, (WIDTH, int(frame.shape[0] * WIDTH / frame.shape[1])))

        mask = bg.apply(cv2.GaussianBlur(frame, (7, 7), 0))  # blur hides camera/compression noise
        _, mask = cv2.threshold(mask, 200, 255, cv2.THRESH_BINARY)  # drop shadow pixels (gray=127)
        if frame_no > WARMUP:  # first frames: everything looks "new", so just learn
            tracker.update(find_blobs(mask), frame_no)

        for oid, o in tracker.objects.items():
            moving = tracker.is_moving(oid, frame_no)
            color = (0, 255, 0) if moving else (0, 0, 255)  # green = moving, red = still
            x, y, w, h = o["box"]
            cv2.rectangle(frame, (x, y), (x + w, y + h), color, 2)
            label = f"#{oid} {'MOVING' if moving else 'NOT MOVING'}"
            cv2.putText(frame, label, (x, y - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)

        ids = ", ".join(f"#{i}" for i in tracker.objects)
        cv2.putText(frame, f"Objects: [{ids}]", (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        cv2.imshow("motion", frame)
        if cv2.waitKey(30) & 0xFF == ord("q"):
            break
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else 0)
