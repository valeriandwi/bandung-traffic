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

Keep Python bound to loopback. Forward the entire site, including `/live/`, `/daily` and `/status`, to the same service. For example, replace the domain below with your hostname and set `ATLAS_ORIGINS=https://traffic.example.com` in `/etc/bandung-vps.conf`. Restart the service after changing the environment. A Caddy site can use this configuration.

```caddyfile
traffic.example.com {
    reverse_proxy 127.0.0.1:8765 {
        header_up Host 127.0.0.1:8765
    }
}
```

The public page has no login. The service only serves listed assets and read-only data. Video uses the provider's live segments. Each active viewer uses outbound bandwidth. The relay limits concurrent upstream fetches to four and caches up to 32 MiB of recent chunks. Test viewer load before sharing widely and set appropriate connection and bandwidth limits at the proxy.
