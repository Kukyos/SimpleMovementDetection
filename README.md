# SimpleMovementDetection

Red light / green light style movement detection. A person gets a box only once they actually move.

## Run

```
pip install -r requirements.txt
python motion_yolo.py clip.mp4     # no argument = webcam, press q to quit
```

The YOLO model (`yolo11s.pt`) downloads automatically on first run. A GPU is used if available.

## Files

- `motion_yolo.py` - main version. YOLO detects and tracks people (ByteTrack). A person counts as
  moving when 2+ box edges shift more than `MOVE_RATIO` (8%) of their own height, so near and far
  people are judged the same. Green = moving, red = stopped after moving.
- `motion.py` - first, simpler version using OpenCV background subtraction (no AI model).
  Works on clean footage, noisy on real outdoor CCTV.
- `test_tracker.py` - checks the tracker logic in `motion.py` with fake boxes.
