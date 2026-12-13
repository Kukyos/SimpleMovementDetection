# SimpleMovementDetection

Red light / green light movement detection. Nothing is marked until it actually moves. Then it
turns **green** while moving and **red** once it stops.

Two modes, which can run at the same time:

- **people**: segments and tracks every person with body-shaped masks (YOLO11m-seg).
- **objects**: tracks movable things (train, car, bus, truck, bike...) the same way, and draws
  immovable things (street light, traffic light, sign, hydrant) in blue as STATIC
  (YOLOv8m trained on Open Images). A STATIC thing that "moves" is counted as a false alarm.
- **both** (default): the two models run in parallel threads on every frame, and their results
  are drawn on one picture.

## Versions

Each upgrade is a separate file and a git tag, so older versions stay runnable for comparison.

| version | file | what it does |
|---|---|---|
| v1 | `motion.py` | OpenCV background subtraction, no AI model. Noisy outdoors. |
| v2 | `motion_yolo.py` | people + objects modes in parallel. Nothing is drawn until it moves. Measured on MOT20. |
| v3 | `motion_v3.py` | **boxes everything from the first frame** (grey), then green when it moves, red when it stops. Anything that comes in from the frame edge is green from its first frame. |

| v4 | `motion_v4.py` + `motion_studio.py` | v3 + **depth meter** and **connected parts grouped** (wheels into the bicycle, plates into the car), all settings live in a desktop app. |

## Motion Studio (v4 desktop app)

`python motion_studio.py`, or build a standalone Windows app with `.\build_studio.ps1`
(output: `dist\MotionStudio\MotionStudio.exe`, models included, about 4 GB because of CUDA, ~15 min).
The app's own `.py` files are not frozen into the exe: they run from `dist\MotionStudio\app\`, so after
a code change `.\build_studio.ps1 -CodeOnly` updates the built app in under a second. A full rebuild
is only needed when a library changes. `MotionStudio.exe --check` loads every model once and writes
`check.log` with every failure, not just the first.

Open a video, the webcam, or drop a file onto the window. Every setting applies while the video
plays and is saved automatically. Settings that aren't obvious have a small animated picture
showing what they do.

Themes (Settings → Look): Catppuccin Mocha (default) and Latte, Dracula, Tokyo Night, GitHub Dark
and Light, One Dark, Nord, Gruvbox Dark, using each theme's official colours. These are among the
most-installed editor themes. Picking a theme also gives the video boxes that theme's
green/red/grey, which you can still override with the colour buttons.

How depth is used: Depth Anything V2 Small gives every pixel a near/far value. A box counts as a
**part** of a bigger box when it sits mostly inside it (70% by default) **and** is at about the
same depth (within 0.25 on a 0-1 scale). So a bicycle's wheels join the bicycle, but a car parked
in front of a building does not join the building. People are never parts, and a part that moved on
its own never joins something that never moved (a car passing a building). A moving part makes
its whole thing green. Turn "Group parts into one thing" off to box every part separately.
The depth meter is the bar beside each box: fuller = closer. `python test_v4.py` checks the grouping rules.

v3 details:
- People use the YOLO11m-seg model. Everything else uses the 600-class Open Images model, minus
  body parts and clothing (those belong to the person). Overlapping duplicate boxes are merged.
- "Came in" = first seen after the first half second **and** touching the frame edge.
  Something appearing mid-frame (out of a door, a flickery detection) starts grey until it really moves.
- If something counted as "came in" never makes a real move of its own, it's a late detection
  of a thing that sat at the edge all along (a window, a parked car). It falls back to grey after
  1 s, not red.
- Movement rules, camera fix and drawing are reused unchanged from v2.
- `python test_v3.py` checks these rules.

```
python motion_v3.py clip.mp4               # live window
python motion_v3.py clip.mp4 --out v3.mp4  # render to file
```

## Run (v2)

```
pip install -r requirements.txt
python motion_yolo.py clip.mp4                       # both modes, live window (q quits)
python motion_yolo.py 0 --mode people                # webcam, people only
python motion_yolo.py clip.mp4 --mode objects --out out.mp4   # render to a file
```

Models download automatically on first run. A GPU is used if available (about 25 fps for people
on an RTX 4060 laptop, 10-16 fps for both modes). Useful flags: `--imgsz` (input size, defaults to
the video's own width), `--no-cam` (turn off shake compensation), `--shape-change` (pose
sensitivity), `--log file.csv` (write every track per frame).

## How it decides "moved"

Every track remembers where it last stood still. It counts as moved when, for 2 frames in a row:

1. **2+ box edges shifted more than 8% of its own height.** That's relative, so near and far are
   judged alike. If the box is cut off by the frame edge (a long train), one edge is enough.
2. **or new body area appeared outside its resting shape.** The mask is drawn into a fixed grid,
   and if more than 50% new area appears, an arm moved inside the same box. Only *added*
   area counts: someone walking in front of you removes area, and that used to be the top
   false alarm in crowds.

Before comparing, the resting positions are shifted by the **camera's own motion**. That motion
is estimated from background corners (optical flow + RANSAC, with tracked objects masked out),
so a shaky or panning camera doesn't make everyone "move". A track only turns red after
**1 second** with no real move, which stops green/red flicker.

## Accuracy (measured, not guessed)

`movement_eval.py` scores MOVING/STILL against the hand-annotated tracks of MOT20-02
(a crowded station, 750 frames). The truth is *walking* = the annotated box centre travelled
>10% of the person's height in the last second, *standing* = <4%.

The headline number is **balanced accuracy**, (walkers caught + standers left alone) / 2. Plain
F1 is useless on this clip: almost everyone is walking (about 15,700 walking vs only about 470
standing person-frames), so a "detector" that calls everyone MOVING already gets F1 0.98.

| version | balanced acc. | walkers caught | standing left alone | person-frames never detected |
|---|---|---|---|---|
| trivial: call everyone MOVING | 0.50 | 1.00 | 0.00 | - |
| old: yolo11s-seg, 640 px, box test, no camera fix | 0.77 | 0.91 | 0.63 | 7,557 |
| yolo11m-seg, 1280 px, box test | **0.90** | 0.92 | **0.88** | 3,807 |
| + pose test (mask overlap 25%) | 0.65 | 0.97 | 0.34 | 3,807 |
| same, camera fix off | 0.61 | 0.98 | 0.25 | 3,807 |
| + native 1920 px | 0.69 | 0.99 | 0.40 | 2,019 |
| 1920 px, pose test counts only *added* area (25%) | 0.84 | 0.96 | 0.71 | 2,019 |
| **default now: same, 50% threshold** | **0.85** | 0.95 | 0.75 | **2,019** |
| 1920 px, box test only | 0.85 | 0.95 | 0.76 | 2,019 |

What the numbers say:

- **The trade-off is resolution.** 1280 px judges the people it finds best (0.90), but 1920 px
  finds about 1,800 more person-frames in the crowd and then judges them slightly worse (0.85).
  The extra people it finds are small and half hidden, and their boxes jitter. The default is
  native resolution. Pass `--imgsz 1280` if false alarms matter more than finding everyone.
- **The first pose test was a mistake in crowds.** Mask overlap flagged a standing person every
  time someone walked past them (0.40). Counting only added area fixed that, and at 50% it ties
  box-only. The pose test exists for close-up gestures (the webcam game), and MOT20 can't measure
  that, so it is kept as a tie, not a proven win.
- **Only about 470 standing person-frames were judged**, so differences of a few points between rows
  are a handful of people. Treat them as rough.
- **Camera compensation is unproven.** MOT20-02 has a static camera. Turning it off there scored
  slightly *worse* on standing people (0.25 vs 0.34), but we have no ground truth for handheld
  footage, where it's meant to help (the Kolkata clip's camera travelled 17,000 px).

Dataset choice, dataset statistics and detection accuracy per class are in [DATASETS.md](DATASETS.md).

## Files

- `motion_studio.py` + `build_studio.ps1`: the desktop app and its Windows build.
- `motion_v4.py` + `test_v4.py`: v4 (depth, part grouping, `Settings`). Also runs on its own: `python motion_v4.py clip.mp4 --settings settings.json`.
- `motion_v3.py` + `test_v3.py`: v3 (box everything, entering = moving).
- `motion_yolo.py`: v2 (both modes, camera compensation, movement logic).
- `get_datasets.py`: downloads the Open Images movable / immovable subsets in YOLO format.
- `data_report.py`: dataset statistics + model accuracy → `docs/data_stats.md` and montages.
- `movement_eval.py`: scores MOVING/STILL against MOT20 ground truth.
- `test_mover.py`: self-check of the movement + camera logic (`python test_mover.py`, no model needed).
- `motion.py` + `test_tracker.py`: first, simpler version using OpenCV background subtraction (no AI model).

Mask style borrowed from [chrisoh-zip/instance-segmentation](https://github.com/chrisoh-zip/instance-segmentation).

## Known limits

- Very crowded scenes: people who are more than half hidden are mostly missed (recall around 0.3).
- Street lights are hard to detect (recall 0.21) because they're thin and tiny. Fine-tuning on the
  Open Images subset is the next step if lamp posts matter.
- A train that fills the entire frame isn't recognised as a train (handheld Kolkata clip). On the
  crossing clip the detector loses the train for stretches while it spans the full width, in v2 and v3.
- v3 also boxes object parts (wheels, number plates) as their own things, because it boxes everything.
- v4 depth is relative (near/far within each frame), not metres. Depth costs speed: about 7 fps
  for everything on the RTX 4060 laptop; raise "Measure depth every" to speed up.
- v3 only boxes things in its 600 classes. Something unknown that moves gets no box.
- On the level-crossing clip, STATIC things registered 87 frames of false "movement" out of 1,683.
  The cause isn't investigated yet. Logging static tracks with `--log` would be the first step.
