# How the system runs

This guide explains what happens from a camera's video to a colour on the map, and how to keep the service running. For every setting and formula, see [DETAILS.md](DETAILS.md).

## In short

One Python program, `traffic.py`, does everything on one computer:

1. It takes turns watching public traffic cameras, about 14 seconds each.
2. It finds and follows the vehicles in each video.
3. It counts vehicles that cross a line and judges how freely the road moves.
4. It saves the results in one SQLite file.
5. It serves the website, which asks for new readings every 3 seconds.

No cloud AI, account or map key is involved. Video is analysed and then thrown away. Only numbers are kept.

```mermaid
flowchart TD
    CAM["Public camera streams"] --> TURN["Camera turns<br/>live.py"]
    TURN --> DET["Find vehicles<br/>YOLO11n model"]
    DET --> TRACK["Follow vehicles<br/>traffic.py"]
    TRACK --> COUNT["Count line crossings<br/>traffic.py"]
    TRACK --> ROAD["Judge congestion<br/>congestion.py"]
    COUNT --> MEM["Latest readings<br/>in memory"]
    ROAD --> MEM
    COUNT --> DB[("SQLite file")]
    ROAD --> DB
    MEM --> WEB["Web server<br/>127.0.0.1:8765"]
    DB -- "daily report" --> WEB
    CAM -- "live video for viewers" --> WEB
    WEB --> PAGE["Map in the browser"]
```

## The cameras

`site/dist/cameras.json` holds 523 entries:

| Entries | Number | What happens to them |
|---|---:|---|
| Direct video stream | 447 | Analysed in turns |
| Cimahi, provider's player only | 17 | Listed on the site, not analysed |
| Marked `"skip": true` | 59 | Ignored: parks and views without a usable road |

The site therefore lists 464 cameras. Many streams are offline at any moment, so fewer are actually read.

A camera's number is its position in this file. Saved history uses that number, so never delete or reorder entries. Mark a camera `"skip": true` instead.

## How cameras take turns

The service has a fixed number of **slots**. A slot watches one camera at a time, at normal video speed, so more slots means fresher readings and more CPU and network use. `--workers N` sets the number. Without it, the service chooses from the CPU and free memory, up to 16.

- **Normal turns.** Slots work through all cameras in a fixed order. One full round is a **pass**. A turn ends after at least 12 seconds of analysed video, or after 60 seconds at most.
- **Extra turns for busy roads.** Every fourth turn goes to a road that last read slow, heavy or stopped. Heavy and stopped roads come first, and a road is not revisited within 3 minutes. Every working camera still gets a turn in each pass.
- **Offline cameras.** A failed camera is tried again after 1 pass, then 2, 4 and at most 8. It returns to normal turns as soon as it works.

On 23 December 2026 the live site read 289 cameras at about 26 turns a minute, so a pass took about 11 minutes. With the extra turns, simulations put it at 13 to 14 minutes. The slowest retry of an offline camera is 8 passes, which is close to two hours at that speed.

## What happens in one turn

1. **Get the video.** The service downloads the newest piece of the stream (a few seconds of HLS video).
2. **Sample it.** It analyses 5 frames per second, or 12 with `--dense`.
3. **Find vehicles.** The YOLO11n model marks two-wheelers, cars, trucks and buses. It runs on about every third analysed frame, and cheaper motion tracking fills the gaps. Dark night scenes are brightened first.
4. **Follow vehicles.** Boxes are joined into one path per vehicle.
5. **Count.** A vehicle counts once when its path crosses the camera's counting line, in either direction.
6. **Judge congestion.** See the next section.
7. **Save.** The new reading goes to memory for the map, and a row goes to the database after each piece of video.

### The counting line

Each camera needs a line across its main traffic flow. The project ships with 231 fitted lines. Other cameras start in **learning**: the service watches how vehicles move and fits a line by itself. Until it has one, the camera gives no counts and no congestion level. Learned lines are saved, so they survive a restart. If a camera is turned or zoomed, its line no longer fits.

### Moving, slow, heavy or stopped

The service compares how far each vehicle moves with its own size on screen. It does not measure km/h.

- After 8 seconds, the reading covers the whole turn, and each vehicle counts once as waiting or passing. More passing than waiting means the road is at worst slow.
- A passing motorbike counts as a quarter of a car, because motorbikes slip past a jam.
- Vehicles that stand still while others pass, or that sit on the same spot over several visits, are treated as parked and left out. This memory is lost on a restart and builds up again over the next visits.

A red light can still look like a queue. [ACCURACY.md](../ACCURACY.md#congestion-labels) has the test results.

## What is stored

Everything is in one SQLite file: `counts.sqlite` by default, or the path given with `--database`.

| Table | Contents |
|---|---|
| `counts` | Vehicles by type and direction, for each analysed piece of video |
| `roads` | Congestion readings, used for the daily ranking |
| `learned`, `evidence` | Fitted counting lines, and learning in progress |
| `lines` | Counting lines set by hand |
| `latest` | Last reading of each camera, so the map is not empty after a restart |
| `backoff` | Which cameras were offline |

`latest` and `backoff` are written every 30 seconds and when the service stops. The others are written as results arrive. `counts` and `roads` keep growing, so watch free disk space.

### Backups and restore

The history runs in SQLite's WAL mode, so a long read never makes a writer wait. Beside the database you will see `-wal` and `-shm` files while the service runs. They are part of the database: never copy or delete the live file by hand, use a backup. An older database converts on the first start.

Once a day, from 03:00 WIB, the service saves a gzip of the database in `backups/` beside it, named like `counts-2026-12-23.sqlite.gz` (`vps-...` under systemd). If the service was down at 03:00, it makes that day's copy when it starts. It keeps the newest 7 and touches no other file. The copy is written under a temporary name, checked with `integrity_check`, compressed, read back to the end, and only then renamed. Older copies are deleted after that, so a failure never leaves a partial copy or removes older ones. A failure is logged once and retried after an hour. A backup is skipped when free disk space is under twice the database size. `backups/` is not served over HTTP and is ignored by git.

Space, measured on a synthetic 6-month database of about 36,000 rows a day (a floor taken from the live site's 15,687 congestion readings on 22 Dec, plus the counts rows): about 4 MB a day, 723 MiB at 6 months. Gzip (level 1) makes a copy 4.3 times smaller, 170 MiB, so 7 copies are about 1.2 GB. Without gzip they would be 5 GB. While a new copy is written, a plain temporary copy of the database and the new gzip are also on disk. Real rows may compress differently, so check `du -sh backups` after a week.

The copies are on the same server. They protect against a damaged or wrongly deleted database, not against losing the server. To keep one elsewhere, run this on your own computer (systemd path shown; for pm2 use the `backups/` folder beside the database and drop `sudo`):

```sh
ssh user@server sudo cat /var/lib/bandung-vps/backups/vps-YYYY-MM-DD.sqlite.gz > vps-YYYY-MM-DD.sqlite.gz
```

To restore, stop the service, unpack a copy over the database, delete the leftover `-journal`, `-wal` and `-shm` files next to it, then start the service.

```sh
# pm2 (database next to traffic.py unless --database is set)
pm2 stop atlas
gunzip -c backups/counts-YYYY-MM-DD.sqlite.gz > counts.sqlite && rm -f counts.sqlite-journal counts.sqlite-wal counts.sqlite-shm
pm2 start atlas

# systemd
sudo systemctl stop bandung-vps
sudo sh -c 'gunzip -c /var/lib/bandung-vps/backups/vps-YYYY-MM-DD.sqlite.gz > /var/lib/bandung-vps/vps.sqlite'
sudo rm -f /var/lib/bandung-vps/vps.sqlite-journal /var/lib/bandung-vps/vps.sqlite-wal /var/lib/bandung-vps/vps.sqlite-shm
sudo chown --reference=/var/lib/bandung-vps /var/lib/bandung-vps/vps.sqlite   # the service runs as a dynamic user
sudo systemctl start bandung-vps
```

After a restore from the same day, the service does not make a second copy for that day.

With `--auto-learn`, a separate `atlas-learning/` folder beside the database holds samples for small self-trained classifiers. [VPS.md](../VPS.md#automatic-learning-on-a-small-vps) explains it.

## What the website shows

The page is plain HTML and JavaScript from `site/dist`. It reads three things from the service:

| Address | Returns |
|---|---|
| `/status` | Latest reading of every camera, as JSON |
| `/daily` | The day's estimate and road ranking, as JSON. Add `?day=YYYY-MM-DD` for one date |
| `/live/<camera>/index.m3u8` | Live video, passed on from the camera provider |

**A reading ages in steps:**

| Age of the reading | On the map |
|---|---|
| Up to 45 seconds | Shown as current |
| 45 seconds to 15 minutes | Faded, with its age |
| 15 to 60 minutes | Gone from the map, still shown as the last reading in the camera panel |
| Over 60 minutes | Dropped |

A camera whose stream fails loses its reading at once and gets a crossed-out icon until video returns.

In **Congestion** mode a solid road shows a congestion level. A dashed road means there is no usable level, so the map shows vehicles per minute instead.

**Live video is separate from the analysis.** Opening a camera does not start a reading or change the turns. What you see live can differ from a reading taken minutes ago. The service fetches at most four pieces of live video at once, so with many viewers some may have to wait.

**The moving vehicles on the map are simulated** from the measured flow and congestion. They are not real vehicles.

**Daily** turns the short samples into an estimate for the hours that were watched. A vehicle passing three cameras counts three times. A road needs 10 congestion readings in a day to be ranked.

## Running it

### On your own computer

```sh
.venv/bin/python traffic.py --open
```

On macOS you can also double-click **Start Bandung.command**. Closing the browser does not stop the service. Control-C does.

### On a server

The service only listens on `127.0.0.1:8765`. A web server such as Caddy or a tunnel must pass public traffic to it, and two settings must be right:

- The proxy sends `Host: 127.0.0.1:8765`. With any other host, the whole site returns 403.
- `ATLAS_ORIGINS` contains the public address, for example `https://traffic.example.com`. Otherwise, requests for readings that carry that address as their origin get a 403.

There is no login, and visitors can only read. Keep port 8765 closed to the internet.

The project documents two ways to keep it running. Use the commands for the one on your server:

| Task | systemd ([VPS.md](../VPS.md)) | pm2 ([README](../README.md#on-a-vps-with-pm2)) |
|---|---|---|
| Is it running? | `sudo systemctl status bandung-vps` | `pm2 status atlas` |
| Read the log | `sudo journalctl -u bandung-vps -n 50` | `pm2 logs atlas` |
| Restart | `sudo systemctl restart bandung-vps` | `pm2 restart atlas` |
| Change slots | `WORKERS` in `/etc/bandung-vps.conf`, then restart | `--workers` in the start command |
| Database | `/var/lib/bandung-vps/vps.sqlite` | `counts.sqlite` in the project folder |

To put new code live, update the files and restart. Python code and models load only at startup. Changes to HTML, CSS or browser JavaScript show on the next page load. Run `pip install` again only when a `requirements` file changed.

For many machines at once, see [SERVER.md](../SERVER.md).

### After a restart

Counting lines, history and readings under an hour old come back at once. Two things need time: the list of busy roads, about one pass, and the memory of parked cars, a few passes. Until then some roads with parked cars can read slow.

## When something looks wrong

| What you see | Likely cause | What to do |
|---|---|---|
| The whole site returns 403 | The proxy sends the wrong `Host` | Set it to `127.0.0.1:8765` |
| The site returns 502 or does not open | Service or proxy stopped | Check the service, then the proxy |
| Page loads, but no readings arrive | `/status` is failing | Open `/status` in the browser. A 403 only for page requests points to `ATLAS_ORIGINS` |
| One camera is offline | The provider's stream is down | Nothing: it is retried automatically |
| Most cameras are offline | Provider or server network problem | Test the provider's site, then the service log |
| Readings are old everywhere | Too few slots for the number of cameras | Raise `--workers` if CPU and memory allow |
| A clear road reads slow or heavy | Parked cars, a red light, or a line in the wrong place | Compare with the live video over several visits |
| A camera stays without counts | Still learning its line, or little traffic | Wait for busier hours |
| A camera shows no road at all | Unusable view | Mark it `"skip": true` in `cameras.json` and restart |

## Which file does what

| File | Job |
|---|---|
| `traffic.py` | Main program: analysis, counting, storage and web server |
| `live.py` | Slots, camera turns and retries |
| `congestion.py` | Moving, slow, heavy or stopped |
| `calibrate.py` | Fits counting lines |
| `daily.py` | Daily estimate and ranking |
| `regional.py` | Finds the stream address for each provider |
| `playback.py` | Passes live video to viewers |
| `rotation_model.py`, `twowheel.py`, `riders.py` | Small extra models for motorbikes and vehicle types |
| `adaptive.py` | Optional self-training |
| `site/dist/` | The website |

Run the tests with `.venv/bin/python -m unittest`.
