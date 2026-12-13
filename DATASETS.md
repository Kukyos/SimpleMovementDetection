# Datasets: why we picked them and what's in them

Our project decides **who or what is moving** in a video (red light / green light). We need
data for three kinds of things:

| role | dataset | what we took | size | license |
|---|---|---|---|---|
| movable objects | [Open Images V7](https://storage.googleapis.com/openimages/web/index.html) subset | 300 photos: Train, Car, Bus, Truck | 525 boxes | annotations CC BY 4.0, images CC BY 2.0 |
| immovable objects | [Open Images V7](https://storage.googleapis.com/openimages/web/index.html) subset | 300 photos: Street light, Traffic light, Traffic sign, Fire hydrant | 832 boxes | annotations CC BY 4.0, images CC BY 2.0 |
| human crowds | [MOT20](https://motchallenge.net/data/MOT20/) (MOTChallenge) | 4 annotated videos, 8,931 frames | 1,134,614 person boxes, 2,215 tracked people | CC BY-NC-SA 3.0 |

Reproduce: `python get_datasets.py` (Open Images subsets, about 2 minutes), then download
`https://motchallenge.net/data/MOT20.zip` (5 GB) and unzip it into `data/crowd_mot20/`.
`python data_report.py` regenerates every number below ([docs/data_stats.md](docs/data_stats.md)).

---

## 1. Movable objects: Open Images V7 (Train, Car, Bus, Truck)

**Why this dataset**
- It has a real **Train** class with boxes drawn and checked by people, not machine-generated.
  We only use the `validation` and `test` splits, where every box was human-verified.
- The photos come from Flickr, so trains and vehicles appear at every distance, angle, time
  of day and weather. That is closer to random real footage than a dataset filmed from one camera.
- Our objects mode runs `yolov8m-oiv7`, a model trained on Open Images. Same class names, same
  labelling rules, so we can measure exactly how well our model sees each class (table below).
- Each box has quality flags (hidden, cut off, group, drawing), so we can describe the data honestly.
- It downloads without an account: one script, about 2 minutes.
- We added cars, buses and trucks next to trains. They count as "movable" in the same way, and
  trains alone are rare in normal street footage.

**What's in it**
- 300 images, 525 boxes: Car 247, Truck 95, Bus 93, Train 90. 1.8 boxes per image (max 8).
- Mostly 1024x768 or 1024x683 photos.
- Objects are big: 62% of boxes cover more than 10% of the image, 13% are small (<1%).
- 29% are partly hidden and 32% are cut off by the image edge. A detector has to handle that.
- 4% are "group" boxes (one box around several cars) and 1% are toys or drawings.

![movable](docs/movable_openimages.jpg)

## 2. Immovable objects: Open Images V7 (Street light, Traffic light, Traffic sign, Fire hydrant)

**Why this dataset**
- It is one of the few large public datasets with a **Street light** (lamp post) class. COCO,
  the dataset most YOLO models learn from, has no lamp post and no traffic sign.
- **Their job in our project is a control group.** A lamp post can never walk away. If our
  system ever calls one "moving", that's a false alarm caused by camera shake or a tracking
  mistake. The program counts these (`static_false_moves`), which gives us a built-in false-alarm meter.
- Same source and format as set 1, so the two object sets can be compared fairly.

**What's in it**
- 300 images, 832 boxes: Street light 353, Traffic light 224, Traffic sign 180, Fire hydrant 75.
  2.8 boxes per image, up to 24 (rows of street lights).
- **These objects are small**: 56% of boxes cover less than 1% of the image. That's the
  opposite of set 1, and it's why street lights are the hardest class (recall 0.21, see below).
- 31% are partly hidden and 11% are cut off.

![immovable](docs/immovable_openimages.jpg)

## 3. Human crowds: MOT20

**Why this dataset**
- **It's video with identities.** Every person has a track id across frames, so for each frame
  we know who is *actually* walking and who is standing. That lets us score the core feature,
  the MOVING/STILL decision, against ground truth (`movement_eval.py`). A photo dataset
  like CrowdHuman can only test whether a person is found, not whether they moved.
- **It's the worst case.** Up to 220 people in one frame, 62% of people in some sequences more
  than half hidden, plus night scenes. If tracking holds up here, it holds up in a classroom.
- Static elevated cameras (train station, plaza) are what a real CCTV deployment looks like.
- It's a standard research benchmark, so it's well documented and the boxes are carefully drawn.
- It's free with no account.

**What's in it**

| sequence | frames | resolution | people (unique) | people per frame (mean / max) | median height | >50% hidden |
|---|---|---|---|---|---|---|
| MOT20-01 | 429 | 1920x1080 | 74 | 46 / 55 | 175 px | 54% |
| MOT20-02 | 2782 | 1920x1080 | 270 | 56 / 97 | 175 px | 62% |
| MOT20-03 | 2405 | 1173x880 | 702 | 130 / 199 | 97 px | 32% |
| MOT20-05 | 3315 | 1654x1080 | 1169 | 195 / 220 | 149 px | 48% |

All four run at 25 fps. Note that MOT20 draws the **whole body even when it's hidden** behind
someone, while a detector only boxes what it can see. Hidden people therefore score badly in
the detection numbers below, which is expected.

![crowd](docs/crowd_mot20.jpg)

---

## What the data taught us (and what we changed because of it)

**Person detection on MOT20 (recall = share of people found):**

| model, input size | fully visible (>75%) | half visible (50-75%) | mostly hidden (25-50%) |
|---|---|---|---|
| yolo11m-seg, 1280 px | 0.51 | 0.28 | 0.10 |
| yolo11m-seg, 1280 px, conf 0.10 | 0.72 | 0.56 | 0.27 |
| **yolo11m-seg, 1920 px (native)** | **0.74** | **0.60** | **0.30** |

Feeding the full-resolution frame instead of shrinking it gained more than any model change.
Small, medium and large models (s/m/l) scored within 4 points of each other (0.31-0.35 overall
at 1280 px). Precision was 0.86-0.89 in every setting where we measured it (640/1280 px,
conf 0.25), so when the model says "person" it's almost always right. The problem in crowds is the
people it misses.

**Objects, Open Images (IoU 0.5, conf 0.25):**

| class | yolov8m-oiv7 recall / precision | yolo11m (COCO) recall / precision |
|---|---|---|
| Train | 0.66 / 0.66 | 0.63 / 0.56 |
| Car | 0.78 / 0.55 | 0.67 / 0.45 |
| Bus | 0.68 / 0.60 | 0.60 / 0.56 |
| Truck | 0.39 / 0.71 | 0.69 / 0.34 |
| Street light | 0.21 / 0.62 | not a class |
| Traffic light | 0.53 / 0.73 | 0.83 / 0.61 |
| Traffic sign | 0.44 / 0.49 | not a class |
| Fire hydrant | 0.75 / 0.92 | 0.83 / 0.58 |

- We use the Open Images model for objects because it's the only one that knows street lights
  and traffic signs at all, and it's more precise on trains, cars and buses.
- Street lights are the weak spot (recall 0.21): they are thin and usually tiny (56% of boxes are
  <1% of the image). Fine-tuning on this subset is the next step if lamp posts matter.
- Trucks show a labelling difference: Open Images and COCO disagree about what counts as a
  truck versus a van, so neither model wins on both recall and precision.

## Test clips (`clips/`, not in git)

| file | what | source | license |
|---|---|---|---|
| crowd_mot20-02.mp4 | 30 s of the MOT20-02 station crowd, built from its frames | MOT20 | CC BY-NC-SA 3.0 |
| people_walking.mp4 | people crossing a room, fisheye CCTV | [intel-iot-devkit/sample-videos](https://github.com/intel-iot-devkit/sample-videos) | CC BY 4.0 |
| street_mixed.mp4 | parking lot with people, bikes, cars | [intel-iot-devkit/sample-videos](https://github.com/intel-iot-devkit/sample-videos) | CC BY 4.0 |
| train_crossing.webm | train through a level crossing, static camera | [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Railway_Crossing_In_Action_with_Train_Passing_Through.webm) | CC BY 4.0 |
| train_kolkata.webm | handheld, train passing very close at night (hard case) | [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Passing_train_in_Kolkata.webm) | CC BY-SA 4.0 |
| train_liminka.webm | train passing a station | [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Train_passing_liminka_station.webm) | CC BY-SA 4.0 |
