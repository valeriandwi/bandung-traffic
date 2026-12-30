# Crash and flood reports

Select a camera or street to see reports above the video. Reports expire one hour after their timestamp. A lack of reports gives no assurance that the street is clear. Traffic speed, queues and vehicle counts never create a crash or flood report.

- [PetaBencana community flood reports](https://docs.petabencana.id/routes/laporan-urun-daya) appear as **nearby** when a confirmed point is within 150 m of the camera. Proximity cannot establish the exact street. The server queries the [GeoJSON feed](https://data.petabencana.id/reports?disaster=flood&geoformat=geojson) on demand at most once every five minutes per process. An outage is shown separately. A source link opens the current feed, which changes over time.
- Visitors select a crash or flood and can add a short private note. Only a reviewer can publish it. Independently check the camera view or a reliable source before approval. The published entry contains the category, camera, submission time and reviewed label. The note stays private and is cleared on approval or rejection.
- Operators can publish a recent public notice directly with its HTTPS source. Publication time is the report timestamp. Only publish current incidents and remove them when resolved. There is no automatic crash feed.

## Setup

Deploy the site files, traffic.py and incidents.py together and restart your existing process. The server creates incidents.sqlite alongside the traffic database on first submission. For the hub or a custom location set ATLAS_INCIDENT_DB to an absolute writable file path outside the public directory. Keep the database private. Run the moderation commands as the service user with the same database path. The default CLI path is the project directory.

For the systemd example use the existing state directory and adjust the Python path if necessary. For PM2 change DB to point at incidents.sqlite next to the database passed to traffic.py.

```sh
DB=/var/lib/bandung-vps/incidents.sqlite
.venv/bin/python incidents.py --db "$DB" list
```

Use the report ID from the list, for example 17. Approve after verification. Use remove to reject a pending report or withdraw a published one.

```sh
.venv/bin/python incidents.py --db "$DB" approve 17
.venv/bin/python incidents.py --db "$DB" remove 17
```

To publish a public notice, supply the camera index from the dashboard share link, the type (crash or flood) and the actual source URL. This example requires a source URL in SOURCE_URL.

```sh
.venv/bin/python incidents.py --db "$DB" publish 48 flood "${SOURCE_URL:?Set SOURCE_URL to a verified public notice first}"
```

Open camera panels refresh about once a minute. Expired rows are excluded immediately and cleaned up on subsequent database use. The incident database is separate from traffic history. Serve over HTTPS and forward GET and POST /incidents on the same origin, preserving Origin, Sec-Fetch-Site and X-Atlas-Report. The public form accepts at most 160 characters, limits submissions to one per camera and type every five minutes, and caps pending reports at 200. Use per-client request limits at the reverse proxy as well. There is no browser admin endpoint.
