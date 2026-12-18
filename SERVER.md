# Bandung Traffic Atlas on a Linux server

The server edition runs without an open browser. No Mac process is required once deployed. The hosted ChatGPT Site remains a separate private dashboard for local Python. For server data, use the dashboard served by the Linux hub. The package itself does not provision or pay for infrastructure.

## What runs

- The hub serves the map, controls and CSV. Each worker runs one concurrent stream loop per assigned direct camera with a shared ONNX inference session per process. Opening a feed requests a preview from that worker. It does not start a second copy of the detector.
- All 506 direct entries are assigned exactly once. The 17 external players stay in the directory only. A camera still needs a reachable source and usable footage. Confirm that the providers permit sustained use and that bandwidth is sufficient before enabling every group.
- The default width of eight is a partition size. It is not a measured capacity per machine or GPU. A 326-feed load at five analyzed frames per second requires about 1,630 inference frames per second plus decoding, processing and download overhead. The 506-feed upper bound is about 2,530 per second. Antapani uses one additional frame per second. Benchmark the actual hosts. Avoid projecting performance from the Mac.
- The survey checked availability at one time. The service retries failed streams with increasing delays up to about five minutes. It reads the latest completed segment and can miss footage if processing falls behind. It clears tracks on sequence gaps. 24/7 operation does not guarantee complete or gap-free counts.

## Two-camera pilot

Run from an extracted copy of the Bandung folder on a dedicated Linux host with Python 3, Docker Engine and Compose v2. Run as an ordinary user with Docker access. Keep the generated files in that folder. Set Docker to start on boot.

```sh
python3 cluster.py --pilot --shared pilot-exchange --local pilot-data > pilot.json
docker compose -f pilot.json config -q
docker compose -f pilot.json build dashboard
docker compose -f pilot.json up -d --no-build
docker compose -f pilot.json ps
curl -s http://127.0.0.1:8787/health
```

The pilot starts only Cicadas–Cikutra 02 and Cicadas–Gateway 01. The health endpoint intentionally reports incomplete coverage with HTTP 503 until every planned group is reporting. For the pilot look for one worker and up to two receiving feeds. The dashboard binds to the server's loopback interface. To view it from another device, forward the port through an authenticated SSH session on that device.

```sh
ssh -N -L 8787:127.0.0.1:8787 user@your-server
```

Open [the server dashboard](http://127.0.0.1:8787/) on the viewing device. Closing the tunnel affects viewing only. Do not expose the unauthenticated hub port to the public internet. For browser access from a phone, an administrator can configure an authenticated HTTPS reverse proxy on the hub host, preserve the Host header, and pass the exact public origin to cluster.py using `--origin https://traffic.example.org`. The origin option does not provide authentication.

Use `docker compose -f pilot.json down` before starting the full deployment. It leaves data directories intact.

## Production configuration

Use a separate private shared filesystem mounted at the same path on all machines. It must support atomic file replacement and advisory file locking. Keep the SQLite data local to each worker host on persistent storage. Synchronize the clocks. Use the same directory snapshot, width, host count and model package on every host. The first computer runs the dashboard. Assign each host a distinct zero-based index. Do not run two independent stacks for the same groups.

The following is an example distribution across four hosts. It makes no assumption that four hosts can keep up. Change the host count and group width based on pilot throughput. Run the command on each host with its own index. On worker-only hosts, build the first assigned worker instead of the dashboard, or use the build command below. For a single sufficiently provisioned host use `--hosts 1 --host 0` and a local exchange directory.

```sh
python3 cluster.py --hosts 4 --host 0 --width 8 --shared /mnt/atlas-exchange --local ./persistent > production.json
docker compose -f production.json config -q
docker build -t bandung-monitor:cpu --build-arg DEVICE=cpu .
docker compose -f production.json up -d --no-build
```

For NVIDIA hosts with compatible drivers and container runtime, add `--gpus 2` to the generator for two devices and build with `docker build -t bandung-monitor:gpu --build-arg DEVICE=gpu .`. Workers are assigned round-robin to visible device IDs. See [ONNX Runtime CUDA requirements](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html). Verify actual inference throughput and memory headroom before scaling. CPU and GPU images use different tags. The GPU path and container build require verification on the target host.

### Operations

- Compose uses `restart: unless-stopped`. For deployments beyond one machine, arrange mount readiness before Docker starts workers. Keep the group assignment stable across restarts. Migrating groups requires moving their local database files with the services stopped.
- Inspect `/health` for expected and connected groups, feeds receiving frames, feeds with counts and detected sequence gaps. A healthy worker count does not mean every source is online. Monitor missing workers, falling video seconds per wall-clock minute, disk usage, long stalls and gaps. A source can reset sequence numbers without exposing the full extent of a gap.
- The map uses up to 45 seconds of video per worker feed. Measurements expire 45 seconds after their estimated video time. A one-way observation needs 30 seconds or more of analyzed footage, ten or more crossings and zero reverse crossings. Two-way requires at least three crossings each way. These observations are specific to each visible counting line. A roadway's legal direction cannot be inferred from this alone.
- History CSV includes hourly counts by line for today and yesterday in WIB. Worker databases retain about three days of segment aggregates and deduplication keys. Export history routinely for longer retention. Skipped-sequence totals are lower bounds. A missing row means no available measurement. SQLite deduplication uses the segment bytes and camera index.
- Existing manual and learned lines from this installation are included in server-lines.json. These initialize fresh workers. Later edits persist locally and take priority. A recalibration pauses counting until enough motion exists. Use a single active preview per hub. A requested preview is stored temporarily in the private exchange folder and normally removed within seconds of viewing stopping. There is no full-video archive. Clean leftover preview files after an abrupt shutdown.
- Check logs with `docker compose -f production.json logs --tail 100`. Stop the stack with `docker compose -f production.json down`. Keep server data directories outside any public static hosting root.

### Verification

The Python service was tested with two simultaneous live Bandung feeds on the development machine and with two concurrent replays of a 40-second clip, without a browser heartbeat. Four-host Compose configurations were validated for consistent assignment across all 506 direct entries. No 506-stream load test or overnight reliability test has been conducted.
