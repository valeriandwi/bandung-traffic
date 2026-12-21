# Bandung Traffic Atlas: details

The full reference for the dashboard, detectors, calibration and benchmarks. Start with the [README](../README.md).

## Run the monitor

Run `.venv/bin/python traffic.py --open` from this folder with the dependencies installed, or double-click **Start Bandung.command** on macOS. The dashboard opens at [127.0.0.1:8765](http://127.0.0.1:8765/). The default database is `counts.sqlite`. To use the earlier sampler's history and calibration instead, stop any running monitor and use `.venv/bin/python traffic.py --database data/vps.sqlite --open` if that file exists. The two databases stay separate. Past completed samples remain available in History CSV. The live map only uses timestamped observations from the active monitor and its saved recent readings.

On a small Linux VPS, see the [systemd setup](../VPS.md). It runs the same program with one background slot and a selected camera.

## Detector settings

The desktop, VPS and Linux monitoring workers default to **fast**. The included `rect512.onnx` uses the trained YOLO11n weights with 512 × 384 input and a matching prediction grid. Images retain their aspect ratio. The original 640 × 640 detector is available with `--detector original`. Restart the process after changing the setting. Calibration lines and SQLite history are preserved. Training and historical benchmark commands retain their original defaults.

On an Apple M1, one CPU thread processed the same 98 frames from the two bundled videos. Median detector time fell from 150.8 ms to 71.9 ms. Total detector CPU time fell from 15.17 to 7.38 seconds. This measures inference and preprocessing, excluding video download, decoding and tracking. On the 40-second Antapani test, the fast detector with its tuned classifier matched 44 of 53 reviewed crossings with 7 extras, compared with 33 matches and 2 extras using the original detector. Peak process memory on that test was 159 MiB for fast and 146 MiB for original. These figures vary with hardware, camera and scene. Lower resolution can lose distant motorcycles. Use the original option if false detections are more costly.

Run `python speed_check.py` to compare detector speed on your machine. Use `python benchmark.py --detector fast` and `python benchmark.py --detector original` to compare reviewed crossings. To regenerate the rectangular model in a separate build environment with NumPy and onnx 1.17.0, run `python build_detector.py 512 384 rect512.onnx`. The build tool is optional at runtime.

## Local monitoring

**All cameras** starts with Python. It schedules the 506 direct streams in the bundled directory. The 17 Cimahi listings open in the provider player. Some streams may be offline, too old to use or still learning a counting line.

One slot follows the selected camera and retries if it goes offline. The remaining slots work through every other direct feed in a fixed ring order. A turn keeps analyzing consecutive segments until it has 12 seconds of video, the minimum for a crossings-per-minute rate, or 60 seconds have passed, so each reachable feed is screened once per pass and waits at most one pass for its next turn. A feed that fails sits out 0, 1, 3 and then 7 passes, so it is retried at least once every eight passes without taking slot time from live feeds. Calibrated views come first in each pass and the survey's offline feeds last. Each camera keeps its own tracker for back-to-back segments. Between turns a camera keeps its last reading on the map, faded and marked `held` with its age, for up to an hour or until its next turn replaces it. The congestion layer works the same way: a road keeps its last estimate, faded with its age, until the camera's next turn produces a new one. The motion estimator can report during a turn, as soon as the footage shows a clear traffic pattern. Offline cameras still show the offline icon. Capacity is chosen at startup from CPU and memory. A feed watched in real time measured 0.11 to 0.14 of a CPU core and 45 to 75 MB at 720p and 25 fps, so the service plans 0.15 core and 90 MB of free memory per slot on half the cores, up to 16 slots. A 4-core computer gets 13 slots. An 8-core Mac gets 16 slots, 15 of them in the rotation, so a pass over 506 feeds takes roughly 7 minutes instead of about 37 with four slots. Each slot downloads one feed continuously, so network use grows with the slot count. `--workers N` sets the number of background slots by hand. `--hw-decode` decodes video on the GPU where OpenCV's FFmpeg build supports it and falls back to the CPU otherwise. `--small-streams` follows the smallest stream a camera lists that still fills the detector's 512 by 288 input; cameras that list one stream or no resolutions are unchanged, and a low-bitrate stream can miss vehicles, so compare counts before keeping it. `python3 slot_bench.py` reports the CPU and memory one slot uses on this computer, with `--hw-decode` and `--slots N` to compare. `/status` reports the pass count, the last pass length and the longest current wait under `coverage.rotation`. Continuous simultaneous coverage requires enough capacity for every stream.

- **Counting now** shows active feeds with a usable counting line. A valid count can be zero.
- **Measured** counts cameras with a reading on the map: live, recent or held from an earlier turn. The volume indicator uses up to 45 seconds of analyzed video per feed. The congestion layer needs enough tracked movement to estimate a condition.
- **On queue** counts cameras waiting for their next turn, including those showing a held reading. A missing measurement means unknown traffic. The activity panel also shows how many cameras are learning, offline or delayed.

The live CCTV view is hidden by default. Use **Show live view** in the camera panel to watch it; the choice is remembered in the browser, and counting continues either way. The panel's × button closes it, and **Panel** on the map controls or choosing a camera opens it again.
- **Pause** stops local capture and counting. **Resume** restarts them. **Focus only** uses the selected feed. Choose **All cameras** to restart background analysis.

Keep the Mac awake and the Python service running. Closing a browser tab leaves the service working. Video downloads and inference consume bandwidth and power, and the local history grows over time. To pause automatically about 25 seconds after the dashboard stops checking in, start with `python3 traffic.py --while-open --open`. Use `--workers 0` for a single camera or `--workers 1` for one background feed plus the selected camera.

In All cameras mode, the general tracker uses optical flow between neural network detections, refreshing detections every two to five analysis frames depending on load. On nearly static background views with zero detections, inference can wait up to two seconds. The motion check uses the last empty detection frame as its reference. Fast or small vehicles may be missed. The accuracy figures below apply only to the separate Antapani model, which keeps its original detector cadence. For general views, choose Focus only to run detection on each analyzed frame starting with the next segment.

## Daily traffic

**Daily** in the header opens the day's estimate from the local history: vehicle crossings for the whole day by type, and every road ranked from the worst traffic to the best (or the reverse). It needs the Python service, and `/daily?day=YYYY-MM-DD` returns the same report as JSON.

Each camera is only analysed in turns, so the day is built hour by hour. A camera's rate in an hour is the vehicles it counted divided by the video seconds analysed in that hour, with at least 12 seconds of video. An hour the camera missed while others were screened uses its own average rate for the day, scaled by how busy that hour was at the other cameras (the median ratio of their rate in that hour to their own average). The hourly rates times 3600 add up to the camera's day. Hours when the service was stopped are left out and shown as gaps, so a day is only complete when the service ran all day.

The total adds every measured camera, so a vehicle that passes several cameras is counted at each one. It is a count of crossings at camera points, not of distinct vehicles. A road shows the average per camera on that road, with roads named by the matched OpenStreetMap street or the camera title. Roads are ranked by their congestion readings, scored moving 0, slow 1, heavy 2 and stopped 3, then by vehicles per day. Each analysed segment saves its congestion estimate in the `roads` table, so road rankings start from the first day this version runs; counts from earlier days still give daily totals.

## Server monitoring

For 24/7 monitoring on Linux, use the [server guide](../SERVER.md). The server runs continuously once deployed.

## Congestion layer

Select **Congestion** to see camera-based road conditions. Select **Volume** for crossings per minute. Solid road lines use the motion estimator in `congestion.py`. It uses movement and queue persistence independently of vehicle counts. It does not provide measured speed or travel time.

The bundled local dashboard connects automatically. If Python disconnects, the dashboard clears live readings and retries. Choose **Saved samples** while disconnected to inspect the 18 December 2026 archive. Saved road samples have separate timestamps from the volume samples. The Antapani replay shows estimates for the recorded clip. Live readings expire 45 seconds after the estimated video timestamp. The estimate uses the segment request time, HTTP date information when available and the position in the clip. Provider buffering, missing dates and clock errors can hide additional delay.

When a camera lacks a usable congestion estimate, the map uses volume after 12 seconds of counted video. It also switches if motion lags the count by at least 12 seconds, or if a fresh count replaces a motion reading older than 45 seconds. Dashed roads and numeric /min labels use the volume colors below. Solid lines return automatically when the motion estimate catches up. Historical readings stay faded. A high crossing rate alone cannot establish a queue.

### Reading the colors

On solid roads, green means moving, amber means slow, red means heavy queues, and dark red means predominantly stopped. Gray is unknown. The estimator compares center displacement to the size of each tracked vehicle near the counting line. The estimator checks conditions about every 0.4 seconds of video. Clear conditions can produce a first reading after 2.4 seconds. A short window uses up to 3.2 seconds of recent movement, with at least three tracks, ten observations and usable motion in at least half the frames. A queue requires two or more nearly stationary vehicles in a frame. An early heavy reading requires a queue in at least 55% of frames and at least 40% stopped observations. Stopped traffic requires 60% and 72% respectively.

When the short window has too little evidence, the estimator considers more of the turn. From 7.5 seconds onward it can use up to 18 seconds, with at least three tracks and 16 observations. This longer sample can identify intermittent heavy queues visible in at least 28% of frames. The dashboard refresh interval and camera buffering add to the time before a change appears on the map.

A vehicle that stands still for 20 seconds while other vehicles move past it is treated as parked and left out, so cars parked at the curb no longer make a free-flowing road read slow or heavy. When every vehicle stands still, as in a jam, none is treated as parked, and a stop shorter than 20 seconds still counts. Interrupted segments reset motion history. Antapani uses the first counting line. A temporarily red traffic signal held longer than 20 seconds beside moving lanes, perspective, partial coverage and tracking errors can affect the result. These are heuristic estimates and have not been validated against ground-truth vehicle speeds.

`site/dist/road-links.json` contains 300 approximate links for 500 geolocated cameras. Each is a nearby named road centerline clipped to at most 132 metres. Matches use street names and proximity, or a single nearby major road. The links cannot verify which lane or direction the camera sees. Review them before operational use. The layer does not extrapolate across neighborhoods or unobserved junctions. For overlapping coverage, the selected camera is drawn on top. Camera views without a confident road association can show a condition on the panel only.

Road geometry is derived from [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) via [OpenFreeMap](https://openfreemap.org/) and [OpenMapTiles](https://openmaptiles.org/). The road geometry database is available under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/).

## Map traffic indicators

The map estimates line crossings per minute from the total of both directions divided by analyzed video seconds, multiplied by 60. It waits for 12 seconds of video and rounds to whole vehicles per minute. Green indicates 1–19, amber 20–49 and coral 50 or more. Gray covers missing measurements and zero crossings. These are display thresholds, not estimates of travel speed or congestion. A queue at a red light can produce a low reading.

Map labels show congestion or crossings per minute. A clock marks saved readings. Select a camera to see when it was processed, the sample length, and counts by vehicle type. Zoom in to separate nearby labels. **Labels on** toggles them without changing filters. The archive includes 101 dated aggregate samples plus the reviewed Antapani minute. They cover different time windows on 18 December 2026. The server view uses only worker data.

**Camera network.** The map links every camera to its neighbours along the roads between them, so the dots form one connected traffic network. The links come from the main roads (motorway to tertiary) in the map tiles the page has loaded: each camera claims the roads nearest to it, up to 2.5 km away, and wherever two cameras' roads meet, the shortest road between them becomes a link. Cameras at the same junction share their end of each link. Each camera colours its half of every link with its congestion; grey halves have no reading. The network is kept in the browser between visits and grows as more of the city loads; zoom out to the whole city once to build it fully. Hover a stretch for its camera, or click it to open that camera.

**Vehicles on** runs cars, motorcycles, and trucks or buses along the network in both directions, keeping left (MapLibre map only). The flow on a link is the average of its two cameras' counted flow, and each half drives at its own camera's congestion speed, so vehicles bunch up on the congested half the way a real queue does. The mix follows the counted classes. Ends with no reading use the city average and are drawn fainter, as are held readings. Vehicles are drawn on the GPU in step with each map frame, capped at 5,000 on screen (1,800 on small screens) by thinning every link evenly; the counter beside the button shows vehicles on screen, cameras linked and links. Hover a vehicle for the two cameras it drives between and its rate, or click it to open the camera behind it. **Vehicles off** stops the animation and keeps the network, and it starts off when the system asks for reduced motion.

To regenerate the local static snapshot from SQLite, run `python snapshot.py` in the same Python environment used for the desktop service. It only uses samples from the current line, groups nearby segments, and excludes short windows. It writes aggregate measurements to `site/dist/traffic-samples.json`. It does not automatically republish the private website.

## Quick start on macOS

1. Keep the extracted Bandung folder together. Double-click **Start Bandung.command**. It uses Python 3, checks the installed libraries and creates a local virtual environment if needed. On first use, allow time for any Python packages to install. The ONNX model is included.
2. Open [the local dashboard](http://127.0.0.1:8765/). Keep the Python window open. Use **Pause** to stop processing or Control-C in the Python window to stop the service.
3. Choose **City view** to see the city. Zoom in and select a camera dot, or use search. Click the star to save a camera in this browser. The map uses approximate building heights and yellow street lines. The lines do not indicate congestion.
4. Fly Over Antapani 01 starts with a trained two-wheeler classifier and two fixed lines. Selecting a custom line switches to the general tracker with the Bandung classifier. Choose **Restore Antapani model** to switch back. Click **Set line** on an active camera. Pick two points so that the connecting line crosses the traffic lanes. Aim for large, unobstructed vehicles. Check the view again after a camera moves. A line change restarts counting and the choice is saved.
5. Use **Export CSV** for completed video segments. The current segment may still be in progress.

## Terminal setup

Tested using Python 3.12 on an Apple silicon Mac. Run these commands from the Bandung directory.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python test_traffic.py
.venv/bin/python traffic.py --open
```

The bundled browser interface is in `site/dist`. The script binds to the loopback interface on port 8765. The server accepts the local site as a browser origin, plus any addresses listed in the `ATLAS_ORIGINS` environment variable. Do not expose the server on the internet. Close other dashboards before changing cameras. A webcam and microphone are unnecessary.

## Automatic counting lines

Open the camera list and choose **Auto lines**. Try **Cicadas - Cikutra 02** for an example with repeat crossings. On a live view, the yellow line marks the counting boundary. The line is fitted across the main traffic flow. A single line can miss turning vehicles, side roads or separate carriageways. It does not measure every approach to a junction.

- **Learning** shows video and waits for enough consistent motion. It withholds counts and writes no new crossing records during fitting. A successful fit restarts counting and stays in the local SQLite database. A quiet view can stay in learning indefinitely. Learning progress is saved to the same database after every segment, so it carries over between rotation turns and across a restart of the service. Selecting the camera can help it observe enough continuous motion.
- **After a restart** the service reloads learned lines, learning progress, each camera's last reading (shown as held for up to an hour) and which feeds were offline. Readings and offline feeds are saved every 30 seconds and when the service stops.
- **Recalibrate line** discards the active automatic fit for that camera and learns a new one. Use it after a camera pans or zooms. The service does not continuously detect changes in camera position.
- **Set line** saves a manual override. **Restore automatic line** removes the override and resumes the available automatic fit or learning. Antapani retains its separate dual-line model. The report covers the initial survey only. Manual edits and later fits remain local to each installation.
- Counts can include bicycles. Poor visibility, occlusions, parked vehicles, lighting changes and short clips can all affect results. Review a sample before using estimates for decisions.

### Survey on 18 December 2026

The code checked all 506 direct listings in the 523-camera Bandung Raya directory. It used 1,672 short video windows from 326 cameras, including 287 in Kota Bandung. Later samples were available for 309 cameras. The raw survey recordings are excluded from this package.

| Baseline profile | Cameras | Interpretation |
| --- | ---: | --- |
| Auto | 231 | A line fits at least three consistent track segments spanning two or more time windows |
| Special | 1 | Fly Over Antapani 01 has two previously calibrated lines |
| Learning | 94 | Footage decoded but lacks a stable fit |
| Unavailable | 180 | Missing, stale, unsupported or unreachable direct stream at sampling time |
| External | 17 | Player-only listings in Cimahi |

The survey tracked corners inside detected vehicles forward and backward with optical flow. It rejected unstable views, short displacements and erratic paths. The line crosses a cluster of similarly oriented trajectories in either direction. For 154 cameras, a first-clip line could be tested independently in the next clip. At least one tracked vehicle crossed that fixed line on 128 cameras. Where the check failed or was unavailable, the procedure tried fitting across all usable clips. The other 103 automatic lines have only fitting evidence. Repeat crossings indicate that a line intersects traffic. They cannot establish counting accuracy, full lane coverage or direction accuracy.

Open `camera-report.csv` for each camera's outcome. Endpoints are fractions of image width and height from the top left. A blank second-sample result means no independent test. A zero means the first line had no observed repeat and the final fitted line may differ. Counts of supporting tracks are short motion segments and may include the same vehicle across windows.

### Training and reproducibility

The included YOLO11n network supplies candidate boxes and approximate labels. The new local logistic regression model in `twowheel.json` uses image gradients, intensity patterns and shape to verify weaker two-wheeler proposals. The original YOLO weights remain unchanged. The classifier only adds low-score proposals that do not overlap existing vehicle detections. The tracker still requires movement and a crossing.

There were 4,811 training examples from 326 cameras. Of these, 576 were two-wheeler examples from 153 cameras. Other examples included pedestrians, larger vehicles and background patches. The classifier accepted 139 examples in an 82-camera holdout, 127 of which agreed with the positive labels among 199 detector-labeled two-wheelers. These are comparisons to automatic labels on individual crops. They do not measure real motorcycle crossing precision or recall. The final fit uses all examples. The separate reviewed Antapani benchmark below applies only to that specialized model.

Run these commands from a copy of the Bandung folder with the Python environment activated. Training and reporting replace the corresponding bundled files. Restart the server after changing weights or lines.

```sh
python -m pip install -r requirements.txt "scikit-learn>=1.4,<2"
python train.py
python report.py
python -m unittest test_traffic test_calibration
```

These commands use `training-features.npz` and `track-evidence.json` offline. The model uses NumPy arrays and JSON parameters. For a new survey, run `python survey.py --refresh` in a separate copy. This contacts the public sources, takes a second sample and retries quiet or transiently unavailable views. It uses several GB of temporary storage and replaces the baseline, weights, evidence and report. Temporary images and segments are removed on normal exit. Use only where authorized. Results vary with traffic and availability.

## Fast rotation accuracy check

Fast detection and rotation are the defaults for `python traffic.py`. The general tracker checks the actual intersection of a vehicle path and the counting line. This avoids counting a vehicle that passes beyond the endpoint and only later moves into the span of the line. When tracking loses a vehicle close to a counting line, a new detection can run earlier. Extra checks are limited to one per three seconds of analyzed video per segment.

The specialized fast classifier in `riders-fast.json` applies only to the original Antapani 01 view. It uses the existing YOLO weights. The 60-second training clip supplied 174 candidate tracks. We tested settings on five time blocks within that clip before fitting the classifier on the full training clip. Train again with `python benchmark.py --detector fast --fit` and scikit-learn installed. This replaces only the fast classifier. Run `python benchmark.py --detector fast` to evaluate.

| Antapani 01 two-wheelers | Matched | Extra | Missed | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Fast before tuning | 40 | 6 | 13 | 87.0% | 75.5% | 80.8% |
| Fast after tuning | 44 | 7 | 9 | 86.3% | 83.0% | 84.6% |
| Fast after tuning with 16-second resets | 44 | 7 | 9 | 86.3% | 83.0% | 84.6% |

The 40-second test recording has 53 reviewed two-wheeler crossings. Each prediction can match at most one event on the same line within 0.35 seconds. The reset replay clears tracking at 16 and 32 seconds and still analyzes the entire clip. Real rotation leaves unobserved gaps between visits. These results cover one camera in daylight. They do not estimate citywide accuracy or validate other vehicle classes or congestion labels. The 51 predicted crossings include seven unmatched events, so the small difference in totals hides individual mistakes.

## Antapani motorcycle benchmark with the original detector

The camera-specific classifier runs on Fly Over Antapani 01. Search for Antapani and connect Python to see it. A yellow line covers the far side and a white line covers the near side. A green circle indicates an accepted two-wheeler crossing. Boxes show individual detections, so a weak detection confirmed by motion can yield a crossing without a visible box. Other views use the general Bandung classifier. The original model weights are unchanged.

The additional logistic regression model uses the speed, direction, dimensions and class scores of tracked candidates, including possible riders partly obscuring motorcycles. It was fit on 182 track candidates from the original 60-second recording using approximate visual crossing times as weak labels. Six temporal folds were used for development. It checks for nearby duplicates before counting. A new 40-second daytime sample from the same camera was kept separate for evaluation. No imagery is sent to a hosted ML service.

| Two-wheeler crossings | Reviewed | Matched | Extra | Missed | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Previous tracker, both sides | 53 | 2 | 0 | 51 | 100% | 3.8% |
| Updated, far | 25 | 19 | 2 | 6 | 90.5% | 76.0% |
| Updated, near | 28 | 14 | 0 | 14 | 100% | 50.0% |
| Updated, both sides | 53 | 33 | 2 | 20 | 94.3% | 62.3% |

The comparison uses the same YOLO11n inputs at 6 frames per second and the same two lines for both trackers. Match one prediction per reviewed event on the same side within 0.35 seconds. Previous event timestamps come from track confirmation. The new tracker interpolates the crossing time. The improved counts still miss traffic, especially in the near lanes. Motorcycles, scooters and possible bicycles share a class. These results do not establish motorcycle-only accuracy or performance under different lighting, viewpoints or locations. The review was visual and has timing uncertainty.

Run `python3 benchmark.py` to repeat the evaluation. The training sample is `site/dist/antapani.mp4`. The separate test sample is `antapani-test.mp4`. Neither clip is in the repo; see [Sample clips](../README.md#sample-clips). The reference times are in `crossings.csv`. To refit the classifier in the same Python environment, install `scikit-learn` and run `python3 benchmark.py --fit`. This overwrites `riders.json`. Tested with ONNX Runtime 1.21.1 and scikit-learn 1.4.2. Numerical results can vary by inference backend.

## Regional directory

The [Isola Bandung directory](https://isolabandung.or.id/cctv) links to four providers. Isola says its own local network is still in development. The updated atlas includes 523 listings and 500 mapped positions, some shared. Search includes 23 listings without reliable map coordinates. Existing camera indices remain unchanged.

| Source | Listings | Mapped | Access |
| --- | ---: | ---: | --- |
| [Pelindung](https://pelindung.bandung.go.id/) | 436 | 435 | Public HLS |
| [Bandung Regency](https://dishub.bandungkab.go.id/cctv/) | 12 | 7 | Public HLS, five ambiguous locations omitted from the map |
| [West Bandung](https://atcs.bandungbaratkab.go.id/) | 58 | 58 | HLS when the public player is available |
| [Cimahi](https://smartcity.cimahikota.go.id/cctv) | 17 | 0 | Provider player only, no local counts |

Use the source selector to filter the map and list. Some providers restrict embedding, in which case use the linked player below the panel. All 506 HLS entries are eligible for analysis, subject to availability. The scheduler skips the Cimahi entries. The app resolves regional playlists on demand. Feeds may be delayed, offline or unavailable. See the camera report for individual availability.

## What the numbers mean

- The Pelindung directory snapshot from 18 December 2026 contains 436 listings and 435 usable coordinate pairs. CCTV TPS Tegalega 03 lacks coordinates. Six malformed single-slash HTTPS prefixes were normalized. Camera availability and positions can change. A listing does not guarantee a working road view.
- The local service requests the newest completed MPEG-TS segment listed by the public HLS player. A delayed moving image is expected. The overlay clock can be minutes behind. Processing time is the local time in WIB and is independent of the camera clock. The code can skip intervening segments if processing falls behind. It clears active tracks after a sequence gap. A failed selected stream retries after roughly 30 seconds.
- Active cameras and recent observations are shown separately. The map can show a short sample while another camera is being processed. Check the sample length and timestamp.
- The foreground view shows recent counts for the selected camera. The model predicts object boxes, associates short tracks by motion and size, and counts each track once if its center crosses the finite line. Approaching a line without crossing should not count. The classes are two-wheelers including bicycles, cars, trucks and buses. The detector has no class for angkots and other minivans, so it calls them car, bus or truck from one frame to the next. A bus or truck whose car score is at least 35% of its own score is counted as a car, unless its box is more than 2.2 times the biggest car at the same distance from the camera. Box trucks and large buses keep their class. Carts need a retrained detector.

The detector often boxes a motorcycle's rider but not the motorcycle, so a person box is a two-wheeler candidate, and a two-wheeler crossing counts only when it moves faster than walking pace. The selected camera is analysed at 12 frames per second with the detector on every second frame. Background slots stay at 5 frames per second with the detector on every third. `--dense` analyses background slots like the selected camera; it costs about three times the CPU per slot, so the service plans fewer slots and a pass takes longer. On the 40-second Antapani test clip with an ordinary counting line, where 53 motorcycles were reviewed, the earlier settings counted none of them as two-wheelers. The rider rule counts 8 at the same cost, and the selected-camera settings count 26 with 3 extra. Antapani's own rider model is unchanged.
- History records segment increments, video seconds processed, processing time, counting line and camera name. A and B have separate columns for each class. Avoid adding overlapping samples, different lines or views along the same route to estimate distinct vehicles. Individual vehicles can pass several cameras. Local storage contains aggregate counts and calibration, without face or plate recognition. Temporary video segments are discarded during normal operation.

## Continuous monitoring across machines

The optional `fleet.py` runs a small fixed camera group continuously. Each machine needs a copy of the package and access to the same private mounted directory. Use the same camera list and group size everywhere. The folder exchanges aggregate snapshots and calibration lines. Keep system clocks synchronized. Use only a trusted directory.

For example, on a worker with a mounted directory named /Volumes/Atlas, first check a planned group without contacting any cameras.

```sh
python3 fleet.py /Volumes/Atlas --group 34 --size 2 --plan
```

Remove `--plan` to run the two Antapani channels. Stop a worker with Control-C. On the dashboard computer, stop the ordinary server first, then start the receiver.

```sh
python3 traffic.py --fleet-dir /Volumes/Atlas --workers 0 --open
```

Group IDs start at 0. With size 2, the 506 eligible streams span groups 0 through 252. Assign each group once. The dashboard receives worker status every few seconds, excludes expired snapshots and processes the selected camera locally for video preview. Each worker stores its segment history in its own group SQLite database. The dashboard CSV covers its own local database only. With zero background workers leave local rotation off.

A one-channel worker and receiver were tested together. No citywide fleet was provisioned. Before expanding, confirm the provider's capacity for sustained access and measure network bandwidth, CPU usage and the number of video seconds processed per wall-clock minute. More workers than the hardware can sustain will skip footage. Continuous analysis remains subject to camera availability and source delay.

## Sources

- [Pelindung Kota Bandung](https://pelindung.bandung.go.id/) supplies the public listings, coordinates, streams and Antapani example. The directory is a snapshot in `site/dist/cameras.json`.
- [OpenFreeMap](https://openfreemap.org/), [OpenMapTiles](https://openmaptiles.org/) and [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) supply the map through MapLibre GL JS. Leaflet supplies a 2D fallback. Third-party library and font notices are in `site/dist`.
- [Ultralytics YOLO11n weights](https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.pt) exported to ONNX with Ultralytics 8.4.245, input 640 × 640, opset 12, simplify disabled. [Upstream source](https://github.com/ultralytics/ultralytics). The Python detector and supporting code are supplied under the included AGPL-3.0 license. Third-party data, footage and libraries retain their own terms.
