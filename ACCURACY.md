# Accuracy

These are all the accuracy measurements made so far. The samples are small and all from daylight, so read them as a first check, not as a citywide accuracy figure.

## Summary

| What was checked | Sample | Result |
| --- | --- | --- |
| Cars on two general cameras, by eye | 2 clips of about 15 s, 7 cars | 7 of 7 counted, no extras |
| Motorcycles on the same two cameras, by eye | same clips, about 33 motorcycles | about 8 counted (about 1 in 4) |
| Motorcycles on the Antapani test clip, general counter | 40 s, 53 reviewed motorcycles | 0 before the rider rule, 26 after with 3 extras on the selected-camera settings |
| Motorcycles on the Antapani test clip, Antapani's own model | 40 s, 53 reviewed motorcycles | 44 matched, 7 extras, 9 missed |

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

## 3. Antapani's own model

Fly Over Antapani 01 has its own two-line counter and a two-wheeler classifier trained on a separate 60-second clip (`site/dist/antapani.mp4`). On the 40-second test clip, with each prediction matched to at most one reviewed crossing on the same line within 0.35 seconds:

| Detector | Matched | Extra | Missed | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Fast, before tuning | 40 | 6 | 13 | 87.0% | 75.5% | 80.8% |
| Fast, after tuning | 44 | 7 | 9 | 86.3% | 83.0% | 84.6% |
| Original 640 × 640 | 33 | 2 | 20 | 94.3% | 62.3% | not reported |

These results cover one camera in daylight. They don't measure other cameras, other vehicle classes or the congestion labels. Rerun with `python benchmark.py --detector fast` or `--detector original`. More detail is in [docs/DETAILS.md](docs/DETAILS.md).

## Not yet measured

- Night-time accuracy.
- Trucks and buses, which didn't appear in the hand-counted clips.
- Hand counts on the newer settings (rider rule, `--dense`) on general cameras.
- The congestion labels and the daily estimates.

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
