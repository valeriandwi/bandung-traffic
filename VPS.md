# Bandung Traffic Atlas on a 2 GB, 2 vCPU VPS

Start with **rotation** for equal coverage. One worker downloads a public video segment, counts visible vehicles using the bundled ONNX model and moves to another camera. The service can run around the clock with the Mac off. There are gaps between samples for every location. Do not sum them into a continuous traffic total.

## Choose a schedule

| Mode | How the worker spends its time | When to use it |
| --- | --- | --- |
| rotation | Oldest eligible feed first, with a 1 second pause after each visit | Broad coverage across the 506 direct feeds |
| priority | Every fourth visit favors the oldest eligible priority feed. Other turns cover the full directory. | Frequent checks on a few junctions while the full directory continues |
| economy | Oldest eligible feed first, with a 30 second pause after each visit | Reduce CPU use and data transfer when bandwidth is metered |

A selection in the recent view can use the next fourth visit, even in rotation or economy. Requests replace older pending selections. No second stream is started. Repeated failures delay the next eligible attempt from 3 minutes up to 6 hours. A busy queue adds more waiting time. The 17 additional Cimahi listings have external players only. Check your VPS transfer allowance and each provider's terms for sustained access.

Each visit considers one latest completed segment, up to 16 seconds of analysis, or up to 32 seconds for a priority feed in priority mode. Shorter clips remain short. The worker uses the original 640 pixel model with optical flow between detections on general views. The special Antapani model retains its own detection cadence. Small motorcycles, night scenes, occlusion and dense queues can cause errors. Learning a line may require multiple visits. Volume needs at least 12 seconds. A one-way label needs at least 30 seconds with at least ten crossings and no reverse crossings. Standard visits cannot produce that label. Two-way needs three detections of crossings in each direction. Observed movement does not establish legal road restrictions.

**Recent only** clears measurements after 45 seconds of estimated video age. Upstream delays can be longer. **Latest samples** shows the last successful measurements within 24 hours at different times, including cameras that subsequently went offline. Click a camera for its timestamp. An empty result means no usable reading. Gray roads can also indicate too little motion evidence or no matching road. The history CSV contains roughly seven days of completed samples in WIB. Temporary segments are discarded during normal operation. Persistent state includes counts, calibration evidence, camera retry times and the queue position.

## Install and measure

These commands target a fresh Ubuntu 24.04 VPS with systemd and Python 3.12. They assume a new installation under /opt/bandung-vps. Retain an existing installation and database if you have one. Use a shell account with sudo access. Replace USER and HOST with your SSH username and VPS address. From the Mac, run the following in the folder containing the downloaded ZIP.

```sh
scp Bandung-VPS.zip USER@HOST:~/
ssh USER@HOST
```

On the VPS, install the dependencies and run a short pilot as your ordinary account.

```sh
sudo apt-get update
sudo apt-get install -y python3-venv unzip libgomp1 curl
unzip Bandung-VPS.zip
sudo mkdir /opt/bandung-vps
sudo cp -R Bandung-VPS/. /opt/bandung-vps/
sudo chmod -R a+rX /opt/bandung-vps
cd /opt/bandung-vps
sudo python3 -m venv .venv
sudo .venv/bin/python -m pip install --no-cache-dir -r requirements-vps.txt
.venv/bin/python vps.py --pilot 10 --data "$HOME/bandung-pilot"
```

The pilot stops after ten attempts. It uses a separate database and the same port as the service. Run it before enabling the service. Read the final line for peak process memory in MiB, visits, cameras with measurements, estimated pass time in minutes and downloaded segment MB. Media transfer excludes playlists, failed downloads, HTTP overhead and dashboard use. Restarting resets cumulative session metrics. A ten-camera run gives an initial estimate only. Check again after a full pass. A fast pass with mostly unavailable cameras is poor coverage.

## Enable automatic startup

```sh
cd /opt/bandung-vps
.venv/bin/python vps.py --list
sudo install -m 644 bandung-vps.conf.example /etc/bandung-vps.conf
sudo install -m 644 bandung-vps.service /etc/systemd/system/bandung-vps.service
sudo systemctl daemon-reload
sudo systemctl enable --now bandung-vps
sudo systemctl status bandung-vps --no-pager
```

The default is rotation. To switch, run `sudoedit /etc/bandung-vps.conf` and set `MODE=priority` or `MODE=economy`. For priority mode, set `PRIORITY=24,25` for the two example Cicadas cameras or use comma-separated indices from the list. Then run `sudo systemctl restart bandung-vps`. The service stores its SQLite database under /var/lib/bandung-vps. Its Linux limits are 160% CPU, a 1050 MiB memory pressure threshold and a 1350 MiB memory maximum. This leaves some capacity for the OS. Check competing services on shared machines.

## Open the dashboard privately

Leave port 8788 on loopback. The dashboard has no login. From the Mac, start an SSH tunnel and open [the VPS dashboard](http://127.0.0.1:8788/).

```sh
ssh -N -L 127.0.0.1:8788:127.0.0.1:8788 USER@HOST
```

Closing the tunnel stops viewing. The VPS continues counting. The dashboard Pause control lasts until resumed or the process restarts. To stop persistently, run `sudo systemctl disable --now bandung-vps` on the VPS.

## Check operation

```sh
curl -fsS http://127.0.0.1:8788/health
sudo journalctl -u bandung-vps -n 25 --no-pager
sudo systemctl show bandung-vps -p MemoryCurrent -p NRestarts
df -h /var/lib
```

A healthy worker may still have offline cameras. Compare measured and attempted cameras over the last 24 hours. The dashboard estimates pass time after ten visits using the last 100 or fewer visits. It includes configured pauses and adds a priority allowance. Camera outages, long timeouts and manual requests affect the estimate. A stalled worker exits after about 100 seconds without progress. Systemd restarts it and the queue resumes. Check logs if restarts repeat.

The model runs locally without an AI token. Public video comes from [Pelindung](https://pelindung.bandung.go.id/) and providers in the [Isola directory](https://isolabandung.or.id/cctv). The package includes the Python source and license. See README.md for the model, data and map credits.
