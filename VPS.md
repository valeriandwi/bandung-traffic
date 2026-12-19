# Bandung Traffic Atlas on a small Linux VPS

The service runs `traffic.py --workers 1 --detector fast`. One slot follows the selected camera and another rotates through the other direct feeds. This samples the directory, with gaps between visits. On 2 GB RAM and 2 vCPUs, check CPU, memory, network transfer, and source delays before leaving it running. Set `WORKERS=0` for the selected camera only. See [README.md](README.md) for the congestion and volume indicators.

The systemd unit keeps its existing name and database location, `/var/lib/bandung-vps/vps.sqlite`, to retain saved counts and counting lines on upgrades. Stop the previous service and back up the database before replacing program files. The new monitor uses its own rotation order. Earlier completed measurements remain in the history export. Old sampler scheduling options are unused. History grows with each completed segment, so monitor free disk space.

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
curl -fsS http://127.0.0.1:8765/status | python3 -c 'import json,sys; print(json.load(sys.stdin)["coverage"])'
sudo journalctl -u bandung-vps -n 25 --no-pager
sudo systemctl show bandung-vps -p MemoryCurrent -p NRestarts
```

## Automatic deploys from GitHub

`.github/workflows/ci-deploy.yml` runs the tests on every push and pull request. When `master` passes, it copies the program to `/opt/bandung-vps` over SSH, installs dependencies if `requirements-vps.txt` changed, updates the systemd unit, restarts the service and waits up to 60 seconds for `/status` to answer. The database in `/var/lib/bandung-vps` and your `/etc/bandung-vps.conf` are left as they are. A failed check marks the deploy red and prints the last 40 log lines.

### One-time setup on the VPS

```sh
sudo apt-get install -y python3-venv libgomp1 curl rsync
sudo adduser --disabled-password --gecos '' deploy
sudo install -d -o deploy -g deploy -m 755 /opt/bandung-vps
sudo tee /etc/sudoers.d/bandung-deploy >/dev/null <<'RULES'
deploy ALL=(root) NOPASSWD: /usr/bin/install -m 644 bandung-vps.service /etc/systemd/system/bandung-vps.service
deploy ALL=(root) NOPASSWD: /usr/bin/install -m 644 bandung-vps.conf.example /etc/bandung-vps.conf
deploy ALL=(root) NOPASSWD: /usr/bin/systemctl daemon-reload, /usr/bin/systemctl enable bandung-vps, /usr/bin/systemctl restart bandung-vps
deploy ALL=(root) NOPASSWD: /usr/bin/journalctl -u bandung-vps -n 40 --no-pager
RULES
sudo chmod 440 /etc/sudoers.d/bandung-deploy && sudo visudo -c
```

The `deploy` account can only copy the two files above, restart this one service and read its log. If `/opt/bandung-vps` already holds a manual install, run `sudo chown -R deploy:deploy /opt/bandung-vps` first.

### A key for GitHub

On your Mac, make a key used only for deploys and allow it on the VPS:

```sh
ssh-keygen -t ed25519 -N '' -C bandung-deploy -f ~/.ssh/bandung-deploy
ssh-copy-id -i ~/.ssh/bandung-deploy.pub deploy@HOST
ssh-keyscan -H HOST
```

### Secrets in GitHub

In the repository, open **Settings → Environments → New environment**, name it `production`, and add these secrets there. Keep them in GitHub and out of chats and files.

| Secret | Value |
| --- | --- |
| `VPS_HOST` | The VPS address or hostname |
| `VPS_USER` | `deploy` |
| `VPS_SSH_KEY` | The whole contents of `~/.ssh/bandung-deploy` (the private key) |
| `VPS_KNOWN_HOSTS` | The lines `ssh-keyscan -H HOST` printed, after checking the fingerprint with your provider |
| `VPS_PORT` | Optional, when SSH is not on port 22 |

Under the environment you can also require your approval before each deploy. Run a deploy by hand from **Actions → Test and deploy → Run workflow** on `master`.
