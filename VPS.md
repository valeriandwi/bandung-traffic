# Bandung Traffic Atlas on a small Linux VPS

The service runs `traffic.py --workers 1 --detector fast`. One worker rotates through all direct feeds. Selecting a camera streams video to that visitor without reserving a worker. Set `WORKERS=0` for live viewing with detection disabled. On 2 GB RAM and 2 vCPUs, check CPU, memory, network transfer and source delays. See [the indicator guide](docs/DETAILS.md).

The systemd unit keeps its existing name and database location, `/var/lib/bandung-vps/vps.sqlite`, to retain saved counts and counting lines on upgrades. Stop the previous service and back up the database before replacing program files. The new monitor uses its own rotation order. Earlier completed measurements remain in SQLite. Old sampler scheduling options are unused. History grows with each completed segment, so monitor free disk space.

The default fast detector automatically uses the trained rotation model at 5 fps on background cameras with a counting line. Keep `rotation-model.json` and `rotation_model.py` in the application directory with the updated `traffic.py` and `live.py`. The model adds no Python packages to the service. Training and test clips stay off the server. Restart the service after updating these files so it loads the new weights. See [the rotation test](ACCURACY.md#rotation-at-5-fps) for measured resource use and limitations.

## Install

These commands assume a fresh Ubuntu 24.04 server and a shell account with sudo access. Copy the extracted project files to `/opt/bandung-vps` without your Mac's environment, caches or SQLite files. The service account needs read access to the code and models.

```sh
sudo apt-get update
sudo apt-get install -y python3-venv libgomp1 curl
cd /opt/bandung-vps
sudo python3 -m venv .venv
sudo .venv/bin/python -m pip install --no-cache-dir -r requirements-vps.txt
```

## Enable automatic startup

```sh
cd /opt/bandung-vps
sudo install -m 644 bandung-vps.conf.example /etc/bandung-vps.conf
sudo install -m 644 bandung-vps.service /etc/systemd/system/bandung-vps.service
sudo systemctl daemon-reload
sudo systemctl enable --now bandung-vps
sudo systemctl status bandung-vps --no-pager
```

Edit `/etc/bandung-vps.conf` to change the number of background slots or set `DETECTOR=original`. Run `sudo systemctl restart bandung-vps` after changing settings. To stop persistently, run `sudo systemctl disable --now bandung-vps`.

## View the dashboard

Keep the dashboard on loopback. It has no login. From the Mac, open an SSH tunnel using your server account and hostname.

```sh
ssh -N -L 127.0.0.1:8765:127.0.0.1:8765 USER@HOST
```

Open [the dashboard](http://127.0.0.1:8765/). If a local monitor already occupies that port, stop it before opening the tunnel. Closing the tunnel leaves the server running.

## Check the service on the server

```sh
curl -fsS http://127.0.0.1:8765/status | python3 -c 'import json,sys; print(sum(bool(r.get("counts")) for r in json.load(sys.stdin)["states"].values()), "cameras with readings")'
sudo journalctl -u bandung-vps -n 25 --no-pager
sudo systemctl show bandung-vps -p MemoryCurrent -p NRestarts
```

## Public dashboard with an HTTPS reverse proxy

Keep Python bound to loopback. Forward the entire site, including `/live/`, `/daily`, `/export.csv` and `/status`, to the same service. For example, replace the domain below with your hostname and set `ATLAS_ORIGINS=https://traffic.example.com` in `/etc/bandung-vps.conf`. Restart the service after changing the environment. A Caddy site can use this configuration.

```caddyfile
traffic.example.com {
    reverse_proxy 127.0.0.1:8765 {
        header_up Host 127.0.0.1:8765
    }
}
```

The public page has no login. Visitors can [submit incident reports for review](INCIDENTS.md). Keep the report database writable and rate-limit POST requests at the reverse proxy. Video uses the provider's live segments. Each active viewer uses outbound bandwidth. The relay limits concurrent upstream fetches to four and caches up to 32 MiB of recent chunks. Test viewer load before sharing widely and set appropriate connection and bandwidth limits at the proxy.

## Automatic learning on a small VPS

The supplied service sets `ATLAS_LEARNING=1`. For an existing installation, install the updated Python files, `training-features.npz` and `rotation-reviewed.npz` in the application directory, set `ATLAS_LEARNING=1` in `/etc/bandung-vps.conf` and restart the service once. If starting manually, use the same database path and options as usual with `--auto-learn`. Keep `WORKERS=1` and `DETECTOR=fast` on a 2 GB server. Dense mode, playback-only, original-detector mode and fleet hubs skip learning. No extra pip dependencies are required with requirements-vps.txt.

* At most every 15 seconds, a calibrated fast rotation slot offers one already-decoded frame and its raw YOLO proposals to a single-entry queue. Busy workers drop samples. There is no extra download or YOLO pass. The dedicated Antapani pipeline and camera line calibration are unchanged.
* A low-priority thread extracts 576-number appearance features from high-confidence motorcycle, car, truck and bus proposals. Each camera contributes at most one per class every ten minutes. Only features, hashes and metadata are stored. The private `atlas-learning/` directory beside the main database contains a separate SQLite file capped at 8,192 pages (normally 32 MiB), with at most 1,536 examples per class and 30 days of retention. Cleanup runs every 15 minutes. Collection skips writes below 256 MiB free disk. Keep this directory private.
* The first attempt requires 256 samples. Later attempts need seven days and 256 new samples. Every 15 minutes the service checks for at least 384 MiB of available host RAM, 192 MiB of service memory headroom when cgroup v2 exposes it, 256 MiB of free disk and one-minute load at most 1.2. When busy it defers. Training runs in a single-threaded numerical subprocess under Linux idle scheduling with a 512 MiB virtual address limit, 30 CPU seconds soft limit and 240 seconds wall timeout. The collector checks pressure again every two seconds and stops the child if needed. Rotation never waits for a training job.
* Two small classifiers update independently. One verifies weak two-wheeler candidates and one checks ambiguous heavy vehicles. Training starts at the shipped weights and excludes validation cameras. Each class needs at least 32 training and 12 validation examples, with day and night represented. A release needs at least 0.5 percentage points of balanced recall improvement over the current classifier, no lower class recall, no additional wrong decisions and no overall loss for either lighting group. Historical feature sets provide extra regression checks. The detector, crossing logic and camera lines stay fixed. Accepted weights load between camera turns. Counts already stored are unaffected.
* Labels come from the detector itself and can be wrong. The report measures agreement with these labels, not real crossing accuracy. Hard cases, particularly rare buses and nighttime motorcycles, may never collect enough examples. A skipped or rejected fit leaves the currently active models in place. Use independent, human-reviewed footage to establish accuracy.

For the standard service layout, check progress with

```sh
sudo journalctl -u bandung-vps -n 40 --no-pager
sudo python3 - <<'PY'
import json,sqlite3
from pathlib import Path
folder=Path('/var/lib/bandung-vps/atlas-learning')
with sqlite3.connect((folder/'samples.sqlite').as_uri()+'?mode=ro',uri=True) as db:
    for kind,night,n in db.execute('SELECT kind,night,count(*) FROM samples GROUP BY kind,night'):
        print({3:'motorcycle',2:'car',7:'truck',5:'bus'}[kind], 'night' if night else 'day', n)
report=folder/'report.json'
print(json.loads(report.read_text()) if report.exists() else 'Waiting for first fit')
print('Using an update' if (folder/'active.json').exists() else 'Shipped classifiers')
PY
```

To revert to shipped models, set `ATLAS_LEARNING=0` in `/etc/bandung-vps.conf` and restart the service. To roll back just the latest promotion, copy `previous.json` to a temporary file owned by the service in that same directory, then rename it to `active.json`. The collector checks for updates every 15 seconds. The service never overwrites the original models. Use `slot_bench.py --video /path/to/local.ts --repeat 3` with and without `--collect` to compare rotation costs on the same host.
