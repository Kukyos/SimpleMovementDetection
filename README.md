<p align="center"><img src="assets/icon.png" width="96" alt="Motion Studio icon"></p>

<h1 align="center">Motion Studio</h1>

<p align="center">
  <b>Red light, green light for any video.</b><br>
  It boxes everything it sees, turns things <b>green</b> while they move and <b>red</b> once they stop.<br>
  Works on video files, your webcam, a phone, or the CCTV cameras you already have.
</p>

<p align="center">
  <a href="https://github.com/Kukyos/SimpleMovementDetection/releases/latest"><b>⬇ Download for Windows</b></a>
  &nbsp;·&nbsp; <a href="#how-to-use">How to use</a>
  &nbsp;·&nbsp; <a href="#connect-cameras">Connect cameras</a>
  &nbsp;·&nbsp; <a href="#how-it-works">How it works</a>
</p>

<p align="center"><img src="docs/media/crossing.gif" width="760" alt="Cars driving through a level crossing turn green; signs, lights and trees stay grey"></p>

## What it does

|  |  |
|---|---|
| <img src="docs/media/people.gif" width="420" alt="People walking across a room, outlined in green"> | **People get body outlines.** Every person is traced, not just boxed. Raising an arm counts as moving even if they don't walk. |
| <img src="docs/media/grouping.gif" width="420" alt="Left: car and bicycle as single boxes. Right: every wheel boxed separately"> | **Parts stay with their thing.** Left: grouping on, the car is one box (+2 parts) and so is the bicycle. Right: grouping off, every wheel gets its own box. Depth decides what belongs together, so the rider stays a separate person. |
| <img src="docs/media/depth.gif" width="420" alt="A car with a depth bar beside its box and a depth map in the corner"> | **Depth meter.** The bar beside each box shows how close it is (full = near). Turn on the depth picture to see the whole scene in near (warm) to far (cool). |

- **Grey** = seen, hasn't moved. **Green** = moving. **Red** = moved, then stopped for 1 second.
- Anything that **enters from the edge** of the picture is green from its first frame.
- Shaky or panning camera? The camera's own motion is measured and removed.
- About **600 kinds of things** (people, vehicles, animals, signs, furniture...).

## The app

<p align="center"><img src="docs/studio_v6.png" width="900" alt="Motion Studio window: video with boxes, GO/STOP lamps and event log on the left, settings on the right"></p>

Every setting changes the video **while it plays**, and every setting that isn't obvious has a small
animated picture showing what it does. Four presets (**Street**, **Laptop**, **Close-up**, **Crowd**)
set everything up for a kind of scene in one click. Nine themes are built in: Catppuccin, Dracula,
Tokyo Night, GitHub, One Dark, Nord and Gruvbox.

## Get it

**Windows app (easiest)**

1. Download **`MotionStudio-v6-setup.exe`** (213 MB) from the [latest release](https://github.com/Kukyos/SimpleMovementDetection/releases/latest).
2. Run it. It installs for your user only, so no administrator password is needed, and adds Motion
   Studio to the Start menu. Windows may say "Windows protected your PC" because the app isn't signed:
   click **More info → Run anyway**. Already have v5? The v6 installer replaces it.
3. Uninstall any time from **Settings → Apps**.

Needs Windows 10/11 (64-bit). Any **DirectX 12 graphics card** makes it fast: NVIDIA, AMD or Intel.
That's about 15 frames per second on an RTX 4060 laptop; only NVIDIA has been tested so far. Without
a graphics card it runs on the processor at under 1 frame per second. The first video takes a few
seconds to start while the models load.

**From source (any OS)**

```
pip install numpy opencv-python onnxruntime-directml   # the engine (onnxruntime on macOS/Linux)
python export_onnx.py                # once, needs the v4 requirements (requirements.txt) to export the models
cd studio_v6 && cargo run --release  # the v6 app (needs Rust); it starts the Python engine itself
python motion_v6.py clip.mp4         # no app, just a video window (q quits)
```

The window looks for `.venv5\Scripts\python.exe` in the project, else `MOTION_PYTHON`, else `python`.
The v5 Qt app still runs with `pip install PySide6-Essentials` and `python studio_v5.py`.

## How to use

| I want to... | Do this |
|---|---|
| Check a video file | **Open video**, or drag the file onto the window |
| Use my laptop webcam | **Camera ▾ → Webcam (built-in)** |
| Use a USB webcam | **Camera ▾ → Webcam 2 (USB)** (or 3) |
| Use my phone or CCTV | **Camera ▾ → Add phone or CCTV camera…** (see below) |
| Save what it shows | **Record**, pick where to save. Press again to stop. |
| See every wheel and plate separately | Settings → Connected parts → turn off **Group parts into one thing** |
| Only show things once they move | Settings → Boxes → **Only things that moved** |
| Make it less jumpy | Raise **Movement needed** and **Stop delay** |
| Set up for a kind of scene | Settings → **Preset**: Street, Laptop (webcam demo), Close-up (talking and blinking count), Crowd |
| Change the look | Settings → **Look** → pick a theme |
| Watch only part of the picture (v6) | Drag a box on the video. Only things inside it count; the rest is dimmed. **Clear zone** removes it |
| See what moved and when (v6) | The event list under the video. Every event also goes to `events.csv` in **Videos\Motion Studio** (**Open saved folder**) |
| Keep a clip of every movement (v6) | Settings → Saving → **Save clips**: 3 s before it starts to 3 s after it stops |
| Make it faster (v6) | Settings → Speed → **Find things every** 2 or 3 frames (about twice as fast at 3) |
| Run without a graphics card (v6) | Settings → Speed → turn off **Use graphics card** |

**Webcam not showing anything?** Close other apps that use the camera (Zoom, Teams, the Camera
app), then check **Windows Settings → Privacy & security → Camera →** *Let desktop apps access your
camera* is on. A USB webcam plugged in after the app started is still found: just pick it from the menu.

## Connect cameras

Pick **Camera ▾ → Add phone or CCTV camera…**, fill in the form, press **Test connection**, then
**Add and connect**. Saved cameras stay in the Camera menu (**✕** forgets one).

### Phone as a camera (IP Webcam)

1. Install the free **IP Webcam** app on an Android phone.
2. Connect the phone to the **same Wi-Fi** as the PC.
3. In the app tap **Start server**. It shows an address like `http://192.168.1.23:8080`.
4. In Motion Studio choose **Phone** and type just the IP (`192.168.1.23`). The app adds `:8080/video` itself.

iPhone: use any camera app that gives an RTSP or MJPEG address, and add it under **Other link**.

### CCTV cameras and recorders (RTSP)

Almost every IP camera and NVR/DVR streams over **RTSP**. Choose **CCTV camera**, then enter:

- **IP address** of the camera or recorder (from its app, its screen menu, or your router's device list)
- **Username / password** you log in to it with
- **Brand**, which fills in the stream path:

| Brand | Stream path | Recorder channel *N* |
|---|---|---|
| Hikvision | `/Streaming/Channels/101` | `/Streaming/Channels/N01` |
| Dahua / Amcrest | `/cam/realmonitor?channel=1&subtype=0` | `channel=N` |
| Reolink | `/h264Preview_01_main` | `/h264Preview_0N_main` |
| TP-Link Tapo | `/stream1` | n/a |
| Uniview | `/media/video1` | n/a |

Other brands: search "*brand* RTSP URL" and use **Other link** with the full address, e.g.
`rtsp://admin:password@192.168.1.64:554/stream1`.

If it won't connect: make sure **RTSP is turned on** in the camera's settings (some brands turn it off
by default), that the PC is on the **same network**, and that the username and password are correct.
For cameras at another site, use a VPN rather than exposing RTSP to the internet.

Saved cameras, passwords included, are stored on this PC only, in plain text in
`%APPDATA%\MotionStudio6\settings.json`. Use a camera account that can only watch, not change settings.

## How it works

1. **Find everything.** Two models run side by side on every frame: YOLO11m-seg traces people,
   YOLOv8m (trained on Open Images, 600 classes) finds everything else. Each thing gets a track id.
2. **Did it move?** Every track remembers where it last stood still. It counts as moved when two
   or more box edges shift more than 8% of its own height (so near and far things are judged alike),
   or new body area appears outside its resting shape (an arm going up). The change has to last 2
   frames in a row, which removes one-frame glitches.
3. **Ignore the camera.** Before comparing, resting positions are moved by the camera's own motion,
   measured from background corners (optical flow + RANSAC).
4. **Group parts with depth.** Depth Anything V2 Small gives every pixel a near/far value. A box is
   a part of a bigger box when it sits at least 70% inside it and at about the same depth. People
   are never parts, and something that moved on its own never joins something that never moved
   (a car driving past a building).
5. **Green → red.** After 1 second without a real move, green turns red.

### Accuracy (measured, not guessed)

`movement_eval.py` scores MOVING/STILL against the hand-annotated tracks of MOT20-02, a crowded
station of 750 frames. *Walking* = the annotated box centre travelled more than 10% of the person's
height in the last second. *Standing* = less than 4%.

The headline number is **balanced accuracy**: (walkers caught + standers left alone) / 2. Plain F1
is useless here because almost everyone walks (about 15,700 walking vs 470 standing person-frames),
so calling everyone MOVING already scores F1 0.98.

| version | balanced acc. | walkers caught | standing left alone | person-frames never detected |
|---|---|---|---|---|
| trivial: call everyone MOVING | 0.50 | 1.00 | 0.00 | - |
| yolo11s-seg, 640 px, box test, no camera fix | 0.77 | 0.91 | 0.63 | 7,557 |
| yolo11m-seg, 1280 px, box test | **0.90** | 0.92 | **0.88** | 3,807 |
| + pose test (mask overlap 25%) | 0.65 | 0.97 | 0.34 | 3,807 |
| same, camera fix off | 0.61 | 0.98 | 0.25 | 3,807 |
| + native 1920 px | 0.69 | 0.99 | 0.40 | 2,019 |
| 1920 px, pose test counts only *added* area (25%) | 0.84 | 0.96 | 0.71 | 2,019 |
| **default: same, 50% threshold** | **0.85** | 0.95 | 0.75 | **2,019** |
| 1920 px, box test only | 0.85 | 0.95 | 0.76 | 2,019 |

- **Resolution is the trade-off.** 1280 px judges the people it finds best (0.90). 1920 px finds
  about 1,800 more person-frames in the crowd but judges those small, half-hidden people slightly
  worse (0.85). Detail = 1280 in the app if false alarms matter more than finding everyone.
- **Counting only added body area** fixed the pose test in crowds: someone walking in front of you
  removes area, and that used to be the top false alarm.
- Only about 470 standing person-frames exist in this clip, so differences of a few points are a
  handful of people. Camera compensation is unproven: MOT20-02 is filmed by a static camera.

Datasets, why we chose them and per-class detection accuracy: **[DATASETS.md](DATASETS.md)**.

## Known limits

- Very crowded scenes: people more than half hidden are mostly missed (recall around 0.3).
- Street lights are hard to detect (recall 0.21): thin and tiny.
- A train filling the whole frame is lost for stretches; it's only recognised when it fits in view.
- Something moving in front of a still thing can make the still thing look like it moved (a
  level-crossing barrier arm lowering in front of a sign).
- Depth is relative (near/far within each picture), not metres. A wheel on the far side of a big
  near car can differ too much in depth to be grouped; raise "Depth difference allowed".
- Only the 600 known kinds of things get boxes; an unknown moving object gets none.

## Versions

Each upgrade is a separate file and a git tag, so older versions stay runnable for comparison.

| version | file | what it does |
|---|---|---|
| v1 | `motion.py` | OpenCV background subtraction, no AI model. Noisy outdoors. |
| v2 | `motion_yolo.py` | People and objects modes in parallel. Nothing drawn until it moves. Measured on MOT20. |
| v3 | `motion_v3.py` | Boxes everything from the first frame. Things entering from the edge are moving at once. |
| v4 | `motion_v4.py` + `motion_studio.py` | Depth meter, connected parts grouped, desktop app with webcam, phone and CCTV input. |
| v5 | `motion_v5.py` + `studio_v5.py` | Same app without PyTorch: models on ONNX Runtime + DirectML (any DX12 GPU), own tracker. 210 MB installer instead of a 4 GB folder. |
| v6 | `motion_v6.py` + `engine_v6.py` + `studio_v6/` | New window in Rust (Rune) with the Python engine as a child process, no Qt. Small movements (talking, blinking), zones drawn on the video, event log (`events.csv`), clips of every movement, GPU on/off switch, detector every N frames (crossing clip: 8 → 20 fps at every 3rd frame). |

**v6 on MOT20-02** (crowd, first 600 frames, Crowd preset, RTX 4060 laptop; `eval_v6.py`):

| | detect every frame | detect every 3rd frame |
|---|---|---|
| speed | 6.0 fps | **13.2 fps** |
| tracker MOTA | 0.491 | 0.480 |
| ID switches | 305 | 221 |
| moving/standing, balanced accuracy | 0.85 | 0.84 |
| walking people called MOVING | 94% | 93% |
| standing people left alone | 75% | 76% |

Balanced accuracy counts walkers and standers equally, so calling everyone MOVING scores 0.50. MOTA
here uses greedy matching and no ignore regions, so it reads a little below the official tool.

**v4 vs v5, measured with `bench_versions.py`:**

| | v4 (PyTorch) | v5 (ONNX Runtime) |
|---|---|---|
| Download | 2.1 GB archive (4 GB unpacked) | **210 MB installer** (460 MB installed) |
| App build time | ~15 min | **~1.5 min** |
| Speed, level-crossing clip | 11.7 fps | **15.0 fps** |
| People MOVING/STILL on MOT20-02 (balanced accuracy) | 0.82 | 0.81 (same within noise) |
| Frames where a fixed thing (tree, sign, light) shows MOVING, crossing clip | 146 | **120** |

What changed under the hood: the three models are exported to ONNX (`export_onnx.py`) with the
best-class pick done on the GPU, input sizes are fixed per video (DirectML runs 2.5x faster that way),
tracking is a small ByteTrack-style tracker with box smoothing, and camera motion under half a pixel
is ignored (on a still camera it made fixed things drift into "moving").

<details>
<summary>Developer notes: building, tests, files</summary>

**Build the Windows app (v6):** `.\build_v6.ps1` (needs `.venv5` from `build_v5.ps1`, Rust, and
`models\onnx`). It builds the Rust window, freezes the engine with PyInstaller into `MotionEngine.exe`,
puts both in `dist\v6\MotionStudio\`, runs `MotionEngine.exe --check`, and makes
`release\MotionStudio-v6-setup.exe` (`studio_v6.iss`). The engine's `.py` files run from the `app`
folder beside it, so `.\build_v6.ps1 -CodeOnly` pushes engine changes in seconds. The icon is
`assets/icon.ico` (`python assets/make_icon.py assets/icon` redraws it); `studio_v6/build.rs` embeds it
and the version from `Cargo.toml` into the exe.

**Build the Windows app (v5):** `python export_onnx.py` once (needs the v4 environment), then
`.\build_v5.ps1`. It makes a torch-free `.venv5`, builds `dist\v5\MotionStudio\` and the installer
`release\MotionStudio-v5-setup.exe` in about 1.5 minutes. `.\build_v5.ps1 -CodeOnly` copies code changes
into the built app. `python bench_versions.py v4` / `.venv5\Scripts\python bench_versions.py v5`
compares the two versions. `python test_v5.py` checks the tracker.

**Build the Windows app (v4):** `.\build_studio.ps1` (about 15 min, output `dist\MotionStudio\`, about 4 GB
because of CUDA). The app's own `.py` files are not frozen: they run from `dist\MotionStudio\app\`, so
after a code change `.\build_studio.ps1 -CodeOnly` updates the build in under a second. A full rebuild
is only needed when a library changes. `MotionStudio.exe --check` loads every model once and writes
`check.log` listing every failure.

**Run v6:** `cd studio_v6 && cargo run --release` (finds `.venv5` itself; or set `MOTION_PYTHON`).
`.venv5\Scripts\python motion_v6.py --check` and `.venv5\Scripts\python engine_v6.py --check` test the
engine (zone, coasting, clips, event log, no Qt loaded); `cargo test` in `studio_v6/` tests the window's
zone maths and presets. macOS/Linux: the window builds there, and the engine runs on the processor
with `pip install onnxruntime` instead of `onnxruntime-directml` (untested).

**Tests (no model or camera needed):** `python test_v4.py` (grouping), `python test_studio.py`
(camera addresses), `python test_v3.py`, `python test_mover.py`, `python test_tracker.py`.

**Older versions from the command line:**
```
python motion_yolo.py clip.mp4 --mode people --out out.mp4   # v2
python motion_v3.py clip.mp4                                  # v3
python motion_v4.py rtsp://user:pass@192.168.1.64/stream1     # v4 works on camera addresses too
```

**Files:** `studio_v6/` (v6 window, Rust) · `engine_v6.py` (v6 engine process) · `engine_launcher.py`
(`MotionEngine.exe` entry) · `motion_v6.py` · `motion_v5.py` (ONNX models, tracker) · `motion_studio.py` (v4 app) · `studio_launcher.py` (exe entry) · `motion_v4.py` (depth, grouping,
`Settings`) · `motion_v3.py` · `motion_yolo.py` (v2: movement rules, camera fix) · `motion.py` (v1) ·
`get_datasets.py`, `data_report.py`, `movement_eval.py` (data and accuracy).
</details>

## Credits

- Example clips: [Railway crossing](https://commons.wikimedia.org/wiki/File:Railway_Crossing_In_Action_with_Train_Passing_Through.webm)
  (Wikimedia Commons, CC BY 4.0) and two clips from [intel-iot-devkit/sample-videos](https://github.com/intel-iot-devkit/sample-videos)
  (CC BY 4.0). The GIFs above are this program's output on them.
- Models: [Ultralytics YOLO](https://github.com/ultralytics/ultralytics), [Depth Anything V2](https://github.com/DepthAnything/Depth-Anything-V2).
- Mask style from [chrisoh-zip/instance-segmentation](https://github.com/chrisoh-zip/instance-segmentation).
  Themes use the published palettes of Catppuccin, Dracula, Tokyo Night, GitHub Primer, One Dark, Nord and Gruvbox.
