"""Red light / green light detector: YOLO finds + tracks every person, but a box is only
drawn once that person actually moves. Movement is measured relative to each person's own
height, so a far-away (small) person and a close (big) one are judged alike.
Usage: python motion_yolo.py [video_file]      (no argument = webcam, press q to quit)
"""
import sys
import cv2
import numpy as np
from ultralytics import YOLO

MOVE_RATIO = 0.08    # moved = a box edge shifted 8% of the person's height since they last rested
MOVING_FRAMES = 10   # "MOVING" stays on this many frames after the last real move
SHOW_WIDTH = 960     # display size only; detection runs on the full frame


def main(source):
    model = YOLO("yolo11s.pt")  # person detector (n = faster, s = default, m = sees farther)
    anchors = {}      # track id -> box (x1, y1, x2, y2) where the person last stood still
    last_move = {}    # track id -> frame number of their last real move
    frame_no = 0

    # track(): detect people every frame; ByteTrack keeps the same id on the same person
    for r in model.track(source, stream=True, persist=True, tracker="bytetrack.yaml",
                         classes=[0], imgsz=1280, conf=0.25, verbose=False):
        frame_no += 1
        scale = SHOW_WIDTH / r.orig_img.shape[1]
        frame = cv2.resize(r.orig_img, None, fx=scale, fy=scale)  # draw on the display-size frame
        if r.boxes.id is not None:
            for tid, box in zip(r.boxes.id.int().tolist(), r.boxes.xyxy.cpu().numpy()):
                if tid not in anchors:           # first sighting: remember where they stand
                    anchors[tid] = box
                    continue
                height = box[3] - box[1]
                # how far each edge moved (left, top, right, bottom), as a fraction of body height.
                # 2nd-biggest: one wobbly edge can't trigger it; walking or a raised arm moves 2+ edges
                shift = np.sort(np.abs(box - anchors[tid]) / height)[-2]
                if shift > MOVE_RATIO:
                    last_move[tid] = frame_no
                    anchors[tid] = box             # new resting reference

                if tid not in last_move:          # never moved: no box at all
                    continue
                moving = frame_no - last_move[tid] < MOVING_FRAMES
                color = (0, 255, 0) if moving else (0, 0, 255)  # green = moving, red = still
                x1, y1, x2, y2 = (box * scale).astype(int)
                cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                label = f"#{tid} {'MOVING' if moving else 'STILL'}"
                cv2.putText(frame, label, (x1, y1 - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1)

        ids = ", ".join(f"#{i}" for i in last_move)
        cv2.putText(frame, f"Moved: [{ids}]", (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        cv2.imshow("motion", frame)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else 0)
