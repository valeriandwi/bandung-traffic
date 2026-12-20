# Bandung Traffic Atlas

Bandung Traffic Atlas watches the public traffic CCTV cameras of Bandung Raya, Indonesia, counts the vehicles that cross a line in each view, and shows the result on a live city map. Everything runs on one ordinary computer with CPU-only inference. No cloud AI service, account or map API key is needed.

<!-- Add a screenshot here: docs/screenshot.png -->

## What it does

- **Covers the whole directory in turns.** 523 cameras are listed, and the 506 with a direct HLS stream are screened in a fixed ring. Each turn analyses at least 12 seconds of video, so every reachable camera gets a fresh reading once per pass. The camera you select is watched continuously.
- **Counts vehicles by class.** A YOLO11n detector finds two-wheelers, cars, trucks and buses. A tracker counts each vehicle once when its path crosses the camera's counting line, in either direction.
- **Learns a counting line per camera.** For most views the line is fitted automatically from tracked motion and saved, so it survives restarts. You can also draw one by hand.
- **Estimates congestion.** It reads moving, slow, heavy or stopped from how far tracked vehicles move relative to their size near the line. This is not a measured speed.
- **Builds a daily report.** It estimates the day's vehicle crossings and ranks roads from the worst traffic to the best.
- **Draws it on a map.** Camera dots, coloured road links, a connected road network between cameras, and simulated vehicles moving at the measured flow and speed.

How well it counts is measured in [ACCURACY.md](ACCURACY.md). Two-wheelers include motorcycles and bicycles. Small or occluded motorcycles are still often missed, especially at low frame rates.

## Install

Python 3.12 or newer, on macOS or Linux. The ONNX models are included in the repo.

```sh
git clone https://github.com/valeriandwi/bandung-traffic.git
cd bandung-traffic
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest
```

On a server without a display, use `requirements-vps.txt` instead, which installs the headless OpenCV build. Training, benchmark refits and model builds need the extra packages in `requirements-dev.txt`.

## Run it

```sh
.venv/bin/python traffic.py --open
```

The dashboard opens at http://127.0.0.1:8765/. On macOS you can also double-click **Start Bandung.command**, which sets up the environment on first use. History and counting lines are kept in `counts.sqlite`. Closing the browser leaves the service running, and Control-C stops it.

| Flag | What it does |
| --- | --- |
| `--detector fast` / `original` | 512 × 384 detector (default, about twice as fast) or the original 640 × 640 |
| `--workers N` | Background camera slots. Default is planned from free CPU and memory. `0` watches only the selected camera |
| `--dense` | Analyse background cameras at 12 frames a second, as the selected one is. Catches more motorcycles, costs about 3 times the CPU per slot |
| `--small-streams` | Pick the smallest listed stream that still fills the detector input. Saves decoding work |
| `--hw-decode` | Decode on the GPU when OpenCV supports it, otherwise fall back to the CPU |
| `--while-open` | Pause about 25 seconds after the last dashboard stops checking in |
| `--camera N` | Camera index to select at start |
| `--database PATH` | SQLite file for history and counting lines |
| `--fleet-dir PATH` | Shared folder for counting across several machines, see `fleet.py` |

### On a VPS with pm2

For a 2 vCPU, 2 GB server, start with one background worker, the fast detector and small streams. The 5 fps background worker automatically loads `rotation-model.json`. The selected camera, dense mode, line calibration and Antapani's dedicated counter keep their existing settings.

```sh
sudo apt-get install -y python3-venv libgomp1
python3 -m venv .venv
.venv/bin/python -m pip install --no-cache-dir -r requirements-vps.txt
pm2 start traffic.py --name atlas --interpreter .venv/bin/python -- --workers 1 --detector fast --small-streams
pm2 save
```

To update, run `git pull && pm2 restart atlas`.

If you serve a copy of `site/dist` from another address and want it to talk to a local service, list that address in `ATLAS_ORIGINS`, for example `ATLAS_ORIGINS='https://example.org' .venv/bin/python traffic.py`. A systemd setup is in [VPS.md](VPS.md), and multi-machine Docker monitoring is in [SERVER.md](SERVER.md).

The service listens on 127.0.0.1 only and the dashboard has no login. View it through an SSH tunnel (`ssh -N -L 8765:127.0.0.1:8765 USER@HOST`). Don't open port 8765 to the internet. If you put a reverse proxy in front to share the map, check for yourself what viewers can reach.

## Sample clips

The repo doesn't include camera footage. Four tests, the benchmarks and the dashboard's saved Antapani replay need two short clips from the Fly Over Antapani 01 camera (camera 68). Without them those tests are skipped and the replay is hidden.

| File | What it is |
| --- | --- |
| `site/dist/antapani.mp4` | 60 s at 12 fps, used to train and tune the Antapani two-wheeler classifier and as the dashboard replay |
| `antapani-test.mp4` | 40 s at 12 fps, the held-out test clip whose crossings are listed in `crossings.csv` |

To use your own, record from a camera you're allowed to use, convert to 12 fps (for example `ffmpeg -i in.ts -r 12 -an antapani-test.mp4`) and put the files at those paths. `crossings.csv` only matches the original clips, so with other footage the benchmark numbers won't be comparable. Both paths are in `.gitignore`. `slot_bench.py --video` takes any local clip.

### Rotation model

The lightweight model scores short two-wheeler tracks and checks uncertain truck and bus labels. It shares the existing detector. Keep `rotation_model.py` and `rotation-model.json` beside `traffic.py`. Without the weights the app uses the previous counter. No additional runtime dependencies are needed.

For local training, install `requirements-dev.txt` and use the original training clip, matching `crossings.csv`, `training-features.npz` and `rotation-reviewed.npz`. The first command replaces the weights. The second compares against the previous counter using the separate test clip.

```sh
.venv/bin/python train_rotation.py --fit
.venv/bin/python train_rotation.py
```

See [rotation measurements and limitations](ACCURACY.md#rotation-at-5-fps) for the results.

## How it works

```
camera directory ──> live.py ring scheduler ──> traffic.py segments() ──> detector (ONNX)
                                                    │                         │
                                             HLS .ts segments          tracker + counting line
                                                                              │
             dashboard (site/dist) <── HTTP on 127.0.0.1:8765 <── SQLite history, congestion.py, daily.py
```

| File | Role |
| --- | --- |
| `traffic.py` | The service: reads HLS segments, runs detection and tracking, counts crossings, serves the dashboard and JSON |
| `live.py` | Plans slots from CPU and memory, and rotates background cameras in a fixed ring with back-off for offline feeds |
| `calibrate.py` | Fits a counting line across the main flow of tracked motion |
| `congestion.py` | Estimates moving, slow, heavy or stopped near the line, leaving parked vehicles out |
| `daily.py` | Builds the day's estimate hour by hour and ranks roads |
| `regional.py` | Resolves streams from the regional providers |
| `riders.py`, `twowheel.py` | Extra classifiers that confirm weak two-wheeler detections |
| `accuracy_check.py` | Saves clips with the Atlas count so you can compare with hand counts |
| `monitor.py`, `fleet.py`, `cluster.py` | Unattended and multi-machine monitoring |
| `survey.py`, `collect.py`, `extract.py`, `train.py`, `report.py` | Directory survey and classifier training (these contact the camera providers) |
| `benchmark.py`, `speed_check.py`, `slot_bench.py` | Accuracy and cost measurements on bundled or local footage |
| `site/dist/` | The browser dashboard: MapLibre map, camera panel, daily dialog and network simulation |

The full reference for every screen, setting and measurement is in [docs/DETAILS.md](docs/DETAILS.md).

## Limits

- **Motorcycles are under-counted.** The tracker pairs riders with their bikes and accepts slow bikes after repeated detections. A moving rider alone can still be confused with a pedestrian. See [ACCURACY.md](ACCURACY.md).
- **Coverage is sampled.** Each camera is seen for about 12 seconds per pass, so daily figures are estimates built from short samples, not continuous counts.
- **Counts are crossings at camera points, not distinct vehicles.** One vehicle that passes several cameras is counted at each one.
- **The detector has no angkot class.** The tracker compares independent detections and nearby car sizes to reduce false bus and truck labels on minibuses. Some pickups and covered trucks still count as cars.
- **Congestion is estimated from motion,** not measured speed or travel time. A red light can look like a queue.
- **Feeds come and go.** Streams are often delayed, offline or moved, and a camera that pans needs its line refitted.
- **Little night testing.** All hand counts so far are from daylight.

## Data sources and terms

- **Cameras.** The directory lists public streams from [Pelindung](https://pelindung.bandung.go.id/) (Kota Bandung), [Dishub Kabupaten Bandung](https://dishub.bandungkab.go.id/cctv/), [ATCS Bandung Barat](https://atcs.bandungbaratkab.go.id/) and [Cimahi](https://smartcity.cimahikota.go.id/cctv), gathered via [Isola Bandung](https://isolabandung.or.id/cctv). These providers don't publish terms of use for automated analysis. Use the feeds only where you're allowed to, keep the load low, and respect the providers' wishes if they ask you to stop. The service stores aggregate counts only, with no face or plate recognition, and temporary video segments are discarded.
- **Footage.** The repo ships no camera footage. See [Sample clips](#sample-clips) to run the benchmarks with your own.
- **Map data.** Roads are © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) under ODbL 1.0, served via [OpenFreeMap](https://openfreemap.org/) and [OpenMapTiles](https://openmaptiles.org/).

## License

This project is licensed under the [GNU Affero General Public License v3.0](LICENSE). The bundled detector is [Ultralytics YOLO11n](https://github.com/ultralytics/ultralytics), exported to ONNX, which Ultralytics publishes under AGPL-3.0. That is why the project as a whole is AGPL-3.0: if you run a modified version as a network service, you must offer its source to the people who use it.

Third-party browser libraries keep their own licenses, included in `site/dist/`: MapLibre GL JS (BSD-3-Clause), Leaflet (BSD-2-Clause), Leaflet.markercluster (MIT) and the Manrope font (SIL Open Font License 1.1).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).
