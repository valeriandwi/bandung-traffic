# Accuracy

These measurements describe small samples from specific cameras. Performance varies with lighting, camera angle, traffic and frame rate.

## Summary

| What was checked | Sample | Result |
| --- | --- | --- |
| Cars on two general cameras, by eye | 2 clips of about 15 s, 7 cars | 7 of 7 counted, no extras |
| Motorcycles on the same two cameras, by eye | same clips, about 33 motorcycles | about 8 counted (about 1 in 4) |
| Motorcycles on 26 rotation cameras, by eye | 23 December 2026, 26 clips of 14 to 28 s, 294 motorcycles | 117 found before the quick looks at the line, 169 after, extras rose from 18 to 32 |
| Motorcycles on the Antapani test clip, earlier single-line check | 40 s, 53 reviewed motorcycles | 0 before the rider rule, 26 after with 3 extras on the selected-camera settings |
| Motorcycles on the Antapani test clip, general counter on both lines | 40 s, 53 reviewed crossings | 25 matched before, 37 after, extras rose from 2 to 5 |
| Motorcycles on the Antapani test clip, historical run of Antapani's own model | 40 s, 53 reviewed motorcycles | 44 matched, 7 extras, 9 missed |

## Rotation at 5 fps

The fast detector now uses two small logistic classifiers for background counting. The motion classifier scores short tracks that the standard crossing rules would miss. It uses box shape, detector evidence and movement relative to the line and vehicle height. Rotation also keeps weaker rider and motorcycle candidates for tracking. The appearance classifier uses image gradients and brightness to check uncertain bus and truck labels. Strong detections and boxes clearly larger than nearby cars keep their labels.

### Two-wheelers

The motion model was fit using the 60-second Antapani training clip with 116 reviewed crossings. Replaying the clip at eight start offsets yielded 137 candidate tracks for the extra check, including repeated views of the same vehicles. We evaluated the combined update with the separate 40-second clip and its 53 reviewed crossings. Both clips were used during development. Two-wheelers include bicycles.

| General tracker at 5 fps | Matches per replay | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: |
| Previous | 7–13 | 96.2% | 17.7% | 29.9% |
| Updated | 12–17 | 92.2% | 25.2% | 39.6% |

Each run started zero to seven source frames into the clip. Across the eight replays there were 75 matches and 3 extras before, then 107 matches and 9 extras. These are repeated measurements of the same 53 events. The benchmark uses the general tracker on both lines, optical flow, a three-frame detector interval with rechecks near the far line and a reset every 12 seconds. Predictions match once on the same line within 0.35 seconds. The replay excludes gaps between live visits and does not measure the dedicated Antapani classifier.

### Quick looks at the counting line

Between full detections, rotation detects again only around the counting line (see [the settings](docs/DETAILS.md#detector-settings)). Crossings on 26 random cameras were counted by eye from a picture of the line over time, before any version ran on them. The clips were recorded on 23 December 2026 from 09:27 to 09:28, in daylight. The rule against counting a rider and a bike twice was tuned on the first 16 cameras only.

| | Motorcycles found | Extras | Cars, trucks and buses counted |
| --- | ---: | ---: | ---: |
| 16 cameras used for tuning, before | 78 of 186 (42%) | 11 | 40 of 53 |
| 16 cameras used for tuning, after | 104 of 186 (56%) | 22 | 48 of 53 |
| 10 other cameras, before | 39 of 108 (36%) | 7 | 39 of 58 |
| 10 other cameras, after | 65 of 108 (60%) | 10 | 42 of 58 |

A match is on the same line within 0.7 seconds and 30% of its length. One reviewer counted, so dense groups are approximate. Vehicles are totals per camera, not matched one by one. Many of the remaining misses are small, dark or hidden behind other vehicles. Night counts were not checked.

Congestion was compared on 138 clips labeled by eye, from the morning rush, mid-morning and the evening. Readings within the label rose from 96 of 112 to 105 of 120, because 8 more cameras had enough tracks for a reading. On one clip replayed on an Apple M1, a slot went from 0.095 to 0.137 CPU core.

### Buses and trucks

The appearance model used 2,203 survey crops with automatic vehicle labels and 103 visually reviewed crops. Together these represent 276 cameras. The reviewed feature file contains 95 cars or angkots, one pickup and seven bus examples, including repeated views. They received six times the weight of the automatic labels. The saved features contain no video frames.

A separate development check used 25 selected boxes in later clips, including several views of the same vehicles. Cars and angkots labeled correctly rose from 6 of 13 to 12 of 13, trucks from 3 of 9 to 4 of 9, and buses stayed at 2 of 3. Two missed truck detections count as errors. Pickups and covered loads remain difficult. These spot checks cannot establish bus or truck crossing accuracy across the city.

### Resource check

On the development Mac, one background slot replaying the test clip twice used about 0.10 CPU core in both versions. The measured increase in process memory after loading the detector was 40 MiB before and 44 MiB after. Both runs made 140 detector calls over 80 seconds of video. This excludes the selected camera, base model and other process overhead. The VPS itself has not been benchmarked.

Run `python train_rotation.py` with the original test clip to repeat the two-wheeler comparison. To compare costs on a local video, run `python slot_bench.py --video antapani-test.mp4 --repeat 2` with and without `--baseline`. The updated benchmark completes the final requested pass before calculating cost.

## 1. Hand counts on Tegalega_01 and Moh Toha-Depan Hubdam 01

Counted on 19 December 2026 in daylight, before the rider rule and the 12-frames-a-second setting described in section 2.

| Camera, about 15 s each | Motorcycles: hand / Atlas | Cars: hand / Atlas | Trucks and buses: hand / Atlas |
| --- | --- | --- | --- |
| CCTV TEGALEGA_01 | about 26 / 7 | 4 / 4 | 0 / 0 |
| CCTV MOH TOHA-DEPAN HUBDAM 01 | 7 / 1 | 3 / 3 | 0 / 0 |
| **Both** | **about 33 / 8** | **7 / 7** | **0 / 0** |

- **Cars:** every crossing matched. The two angkots on Hubdam were counted as cars, though the detector's label switched between bus and car from frame to frame. Parked cars were not counted.
- **Motorcycles:** the Atlas caught about 1 in 4. Most missed bikes never got a detection box.

**How it was counted.** The Atlas's own frames were saved at about 2 to 3 a second, along with its counts at the start and end of each clip, and each vehicle was followed across the counting line. A vehicle that crossed between saved frames could be missed, so the hand counts may be off by one or two. The Tegalega motorcycle count is an estimate, because about 15 bikes crossed together when the light turned green.

**Sample size.** 2 clips, about 40 vehicles, daytime only. A third clip from Fly Over Antapani 01 was recorded but left out, because its motorcycles came in groups too dense to follow at 3 frames a second.

## 2. Motorcycles on the Antapani test clip with the general counter

This measures the change that made the detector count riders. The detector often boxes a motorcycle's rider but not the motorcycle, so a person box moving faster than walking pace now counts as a two-wheeler.

The clip is `antapani-test.mp4` (not included in the repo, see [Sample clips](README.md#sample-clips)), 40 seconds from Fly Over Antapani 01, with 53 motorcycle crossings reviewed by hand (times in `crossings.csv`). It was run through the general counter with an ordinary single counting line, as on cameras like Tegalega.

| Setting | Motorcycles counted (of 53) | Extras | CPU per camera |
| --- | --- | --- | --- |
| Before | 0 | not measured | 0.07 core |
| Riders counted as two-wheelers | 8 | not measured | 0.07 core |
| Riders, plus 12 frames a second with detection on every second frame | 26 | 3 | 0.21 core |
| A larger detector instead | about the same as the fast one | not measured | about twice the cost |

The rider rule is on for every camera. The 12-frames-a-second setting is used for the selected camera, and for every camera with `--dense`. Background cameras otherwise run at 5 frames a second with detection on every third frame.

**Caveats.** One camera, one 40-second daytime clip, and the same clip was used while choosing the settings, so these numbers are likely optimistic. CPU is from one test computer.

### General counter with rider pairing and motion checks

Run `python benchmark.py --general --detector fast` with the test clip installed. This comparison runs the general tracker separately on each of Antapani’s two reviewed lines. The replay uses 12 frames per second, runs the detector every second frame and follows boxes with optical flow between detections. It matches each prediction to at most one reviewed event on the same line within 0.35 seconds. The earlier single-line check above used a different setup.

| General tracker | Matched | Extra | Missed | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Before (a3f49ab) | 25 | 2 | 28 | 92.6% | 47.2% | 62.5% |
| Updated | 37 | 5 | 16 | 88.1% | 69.8% | 77.9% |

The updated tracker found 12 more reviewed crossings and produced three more unmatched counts. The two-wheeler category includes bicycles. We used this clip during development, so the results may be optimistic.

At 5 fps, a separate simulation using cached detector outputs, a three-frame detection interval and gate rechecks gave 8–15 matches with the update and 4–10 before. We shifted the start by zero through seven source frames on the same recording. One start gave fewer matches after the change. These runs covered the clip continuously. Live rotation also leaves gaps between visits.

### Bus and truck spot checks

On short clips from Soeta Metro, Setiabudi Bungur and Kebon Kopi, five apparent false bus or truck crossings disappeared. A full-size bus at Kopo Leuwi Panjang and a pickup at Terminal Ledeng kept their correct labels. A covered truck at Ledeng and a pickup at Soroja were counted as cars. These checks used selected examples and temporary counting lines for the bus and pickup checks. A representative labeled sample is still needed for per-class scores.

## 3. Antapani's own model

Fly Over Antapani 01 has its own two-line counter and a two-wheeler classifier trained on a separate 60-second clip (`site/dist/antapani.mp4`). On the 40-second test clip, with each prediction matched to at most one reviewed crossing on the same line within 0.35 seconds:

| Detector | Matched | Extra | Missed | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Fast, before tuning | 40 | 6 | 13 | 87.0% | 75.5% | 80.8% |
| Fast, after tuning | 44 | 7 | 9 | 86.3% | 83.0% | 84.6% |
| Original 640 × 640 | 33 | 2 | 20 | 94.3% | 62.3% | not reported |

A local rerun with the fast detector matched 43 crossings with 6 extras and 10 misses both before and after the general tracker update. The table records the earlier measurements. These results cover one camera in daylight. They don't measure other cameras or other vehicle classes. Rerun with `python benchmark.py --detector fast` or `--detector original`. More detail is in [docs/DETAILS.md](docs/DETAILS.md).

## Congestion labels

On 22 December 2026, 209 clips of about 14 seconds were labelled by eye from four still frames each, before looking at the reading. Heavy and stopped count as one level, and a borderline clip accepts two neighbouring levels. The rules were tuned on 162 of the clips. The other 47 were recorded afterwards, about half of them from cameras that read heavy or stopped at that moment.

| 47 clips not used for tuning | Before | After |
|---|---:|---:|
| Correct level | 38 | 40 |
| Heavy or stopped readings that were a queue | 8 of 13 | 8 of 9 |
| Queues read as heavy or stopped | 8 of 9 | 8 of 9 |

These are small numbers: 8 of 9 is compatible with anything from about 57% to 98%. The clips are from 17:55 to 18:15, so there is no full daylight or late night. Each clip was read without the memory of parked cars, as just after a restart. The labels come from one reviewer, an AI model, and nobody has checked them.

## Not yet measured

- Night-time accuracy.
- Precision and recall for trucks and buses across cameras.
- Hand counts on the newer settings (rider rule, `--dense`) on general cameras.
- The congestion labels at night and at midday, and the daily estimates.

## Rerun the check yourself

`accuracy_check.py` saves short live clips together with the Atlas's own count, so you can count the same clips by hand. Run it on the computer that runs the service:

```sh
python3 accuracy_check.py collect --cameras 315 196 68 --clips 2
```

Cameras 315, 196 and 68 are Tegalega_01, Moh Toha-Depan Hubdam 01 and Fly Over Antapani 01. For each clip it saves about 12 seconds of video in `accuracy/`, counts it the same way a rotation turn does with the camera's current counting line, and writes the Atlas count per class to `accuracy/accuracy.csv`. Each clip also gets a `-line.mp4` copy with the line drawn in yellow and no detection boxes, so the boxes don't sway your count. It works on a copy of the database, so the Atlas itself doesn't change. Cameras still learning a line are skipped.

1. Watch each `-line.mp4` and count every vehicle whose centre crosses the line, in either direction.
2. Fill in `hand_2w`, `hand_car`, `hand_truck` and `hand_bus` in `accuracy/accuracy.csv`. Two-wheelers include bicycles, and angkots count as cars.
3. Run `python3 accuracy_check.py score`. It prints, per class, the difference between the Atlas and your count, overall and for day and night.

Run `collect` once in daylight and once after dark. The script contacts the live camera streams, so use it only where you're allowed to. The `accuracy/` folder is ignored by git.
