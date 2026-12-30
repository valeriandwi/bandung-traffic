# PetaBencana flood reports

The dashboard automatically checks the [PetaBencana flood feed](https://data.petabencana.id/reports?disaster=flood&geoformat=geojson) on server startup and every five minutes thereafter. A single background thread runs in traffic.py or the monitor.py hub, independently of CCTV rotation. No API token, database or separate job is required.

Blue flood pins appear on the 3D and Lite maps without selecting a camera. Tap a pin for its source coordinates, time in WIB and a link to PetaBencana. A pin marks a reported location, not the extent of flooding. Pins remain visible when camera labels are disabled.

A selected camera shows confirmed flood points within 150 metres, with the approximate distance and report time in WIB. Reports expire one hour after the source timestamp. A nearby point can be on another street. No reports does not establish that a road is clear. A failed lookup or stale feed is shown as unavailable.

GET /incidents serves a shared in-memory snapshot. The points array holds report locations independently of camera coverage. The items array retains camera matches. A visible dashboard checks the snapshot about once a minute. The dashboard accepts no submissions and reads no local incident database. Deploy incidents.py together with the Python server and site/dist files and restart the server.
