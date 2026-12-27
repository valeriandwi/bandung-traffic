"""Daily vehicle estimate and road ranking from the saved history.

Each camera is only analysed in short turns, so a day is estimated hour by hour:

1. For every camera and hour of the day, the crossing rate is the vehicles counted in that hour
   divided by the video seconds analysed in that hour. An hour needs MIN_SECONDS of video.
2. If the camera had no turn in an hour when the city was being screened, its rate for that hour is
   its own average rate that day times the citywide shape for that hour: the median ratio, over
   cameras sampled in that hour, of their rate in that hour to their own average rate.
3. A camera's daily estimate is the sum of its hourly rates times 3600 over the screened hours.
   Hours when nothing was screened (service stopped) are left out and reported as gaps.

The city total adds the estimates of all measured cameras, so a vehicle that passes several
cameras is counted at each of them. A road's figure is the average per camera on that road.
Roads are ranked by congestion readings, scored moving 0, slow 1, heavy 2 and stopped 3, then by
vehicles per day. Roads with fewer than MIN_READINGS that day follow without a rank, because one or two
readings say little about a day, then roads without any, ordered by vehicles per day.
"""
import csv, io, re, statistics
from collections import Counter, defaultdict

MIN_SECONDS = 12
MIN_READINGS = 10
SCORE = {'moving': 0, 'slow': 1, 'heavy': 2, 'stopped': 3}
LEVELS = ['moving', 'slow', 'heavy', 'stopped']
CLASSES = ['twoWheelers', 'cars', 'trucks', 'buses']

def road_name(index, cam, links, places=None):
    """The street a camera watches: its entry in places.json, else the matched OpenStreetMap name, else the part of its title after a dash."""
    if places and str(index) in places: return places[str(index)]['street']
    link = links.get(str(index))
    if link and link.get('name'): return link['name']
    title = re.sub(r'^\s*CCTV\s+', '', cam.get('cctv_name', ''), flags=re.I).strip()
    if ' - ' in title: title = title.split(' - ', 1)[1]
    return title.title() or f'Camera {index}'

def known(cams, camera):
    """A saved row counts only for a camera that is still listed and not marked skip (its saved rows stay in the database)."""
    return 0 <= camera < len(cams) and not cams[camera].get('skip')

def init(con):
    """Index the local date as stored, without converting a WIB timestamp to UTC."""
    con.execute("CREATE INDEX IF NOT EXISTS counts_day ON counts(substr(processed_wib,1,10))")
    con.execute("CREATE INDEX IF NOT EXISTS roads_day ON roads(substr(processed_wib,1,10))")


# Jump to the next distinct date in each index instead of walking every saved
# segment. This part is only needed when populating the date picker.
def _dates(table):
    return f"""
    {table}_days(day) AS (
        SELECT min(substr(processed_wib,1,10)) FROM {table}
        UNION ALL
        SELECT (SELECT min(substr(processed_wib,1,10)) FROM {table}
                WHERE substr(processed_wib,1,10) > d.day)
        FROM {table}_days AS d WHERE d.day IS NOT NULL
    )"""


_DATES = f"""WITH RECURSIVE {_dates('counts')}, {_dates('roads')},
    available(day) AS (
        SELECT day FROM counts_days WHERE day IS NOT NULL
        UNION SELECT day FROM roads_days WHERE day IS NOT NULL
    )"""


def days(con):
    """Days with saved counts or congestion readings, newest first."""
    return [r[0] for r in con.execute(_DATES + ' SELECT day FROM available ORDER BY day DESC')]


# One statement for a selected date. Keep the two aggregates independent so
# multiple congestion readings cannot multiply the vehicle counts.
_AGGREGATES = """
    SELECT 'counts', substr(processed_wib,12,2), camera, sum(seconds),
           sum(coalesce(a2w,0)+coalesce(b2w,0)), sum(coalesce(acar,0)+coalesce(bcar,0)),
           sum(coalesce(atruck,0)+coalesce(btruck,0)), sum(coalesce(abus,0)+coalesce(bbus,0))
    FROM counts WHERE substr(processed_wib,1,10) = {selected} AND seconds > 0
    GROUP BY camera, substr(processed_wib,12,2)
    UNION ALL
    SELECT 'roads', level, camera, count(*), NULL, NULL, NULL, NULL
    FROM roads WHERE substr(processed_wib,1,10) = {selected}
    GROUP BY camera, level
"""

_SUMMARY = _AGGREGATES.format(selected=':day')

# The initial response includes the date options and falls back to the newest
# saved day if the previous selection has disappeared.
_WITH_DATES = _DATES + """,
    chosen(day) AS (
        SELECT coalesce((SELECT day FROM available WHERE day=:day),
                        (SELECT max(day) FROM available), :today)
    )
    SELECT 'day', day, NULL, NULL, NULL, NULL, NULL, NULL FROM available
    UNION ALL
    SELECT 'selected', day, NULL, NULL, NULL, NULL, NULL, NULL FROM chosen
    UNION ALL
""" + _AGGREGATES.format(selected='(SELECT day FROM chosen)')


def report(con, day, cams, links, places=None, *, today=None):
    """Read one snapshot. Supply today on first load to also populate the picker."""
    query = _WITH_DATES if today is not None else _SUMMARY
    available = []
    seconds, tally, readings = {}, {}, defaultdict(Counter)
    for kind, value, camera, amount, *counts in con.execute(query, {'day':day, 'today':today}):
        if kind == 'day':
            available.append(value)
        elif kind == 'selected':
            day = value
        elif known(cams, camera):
            if kind == 'counts':
                key = camera, int(value)
                seconds[key] = amount
                tally[key] = counts
            elif value in SCORE:
                readings[camera][value] = amount
    out = _estimate(seconds, tally, readings, cams, links, places)
    if today is not None:
        out['days'] = sorted(available, reverse=True)
    return dict(day=day, **out)


def estimate(counts, roads, cams, links, places=None):
    """Build the day's report from count rows (stamp, camera, seconds, 8 class counts) and road rows (stamp, camera, level)."""
    seconds = defaultdict(float)
    tally = defaultdict(lambda: [0] * 4)
    for stamp, camera, secs, *values in counts:
        if not secs or secs <= 0 or not known(cams, camera): continue
        hour = int(stamp[11:13])
        seconds[camera, hour] += secs
        for k in range(4): tally[camera, hour][k] += (values[k] or 0) + (values[k + 4] or 0)
    readings = defaultdict(Counter)
    for _, camera, level in roads:
        if level in SCORE and known(cams, camera): readings[camera][level] += 1
    return _estimate(seconds, tally, readings, cams, links, places)


def _estimate(seconds, tally, readings, cams, links, places):
    rate = {key: [v / seconds[key] for v in tally[key]] for key in seconds if seconds[key] >= MIN_SECONDS}
    screened = sorted({hour for _, hour in rate})
    hours = defaultdict(dict)
    for (camera, hour), r in rate.items(): hours[camera][hour] = r
    average = {c: [sum(r[k] for r in h.values()) / len(h) for k in range(4)] for c, h in hours.items()}
    shape = {}
    for hour in screened:
        ratios = [sum(h[hour]) / sum(average[c]) for c, h in hours.items() if hour in h and len(h) > 1 and sum(average[c]) > 0]
        shape[hour] = statistics.median(ratios) if ratios else 1.
    per_camera = {}
    for camera, h in hours.items():
        daily = [0.] * 4
        for hour in screened:
            r = h.get(hour) or [v * shape[hour] for v in average[camera]]
            for k in range(4): daily[k] += r[k] * 3600
        per_camera[camera] = daily

    grouped = defaultdict(lambda: dict(cameras=[], volumes=[], levels=Counter()))
    for camera in set(per_camera) | set(readings):
        road = grouped[road_name(camera, cams[camera], links, places)]
        road['cameras'].append(camera)
        if camera in per_camera: road['volumes'].append(per_camera[camera])
        road['levels'].update(readings.get(camera, {}))
    ranking = []
    for name, road in grouped.items():
        levels = road['levels']
        n = sum(levels.values())
        volume = [sum(v[k] for v in road['volumes']) / len(road['volumes']) for k in range(4)] if road['volumes'] else None
        ranking.append(dict(
            road=name,
            cameras=sorted(road['cameras']),
            vehicles=round(sum(volume)) if volume else None,
            score=round(sum(SCORE[l]*count for l,count in levels.items()) / n, 2) if levels else None,
            readings=n,
            share={l: round(levels[l] / n * 100) for l in LEVELS} if levels else None,
        ))
    ranking.sort(key=lambda r: (r['readings'] < MIN_READINGS, r['score'] is None, -(r['score'] or 0), -(r['vehicles'] or 0), r['road']))
    for place, road in enumerate(ranking, 1):
        road['rank'] = place if road['readings'] >= MIN_READINGS else None
        road['level'] = LEVELS[min(3, int(road['score'] + .5))] if road['score'] is not None else None
    total = [sum(v[k] for v in per_camera.values()) for k in range(4)]
    return dict(
        vehicles=round(sum(total)),
        byType={CLASSES[k]: round(total[k]) for k in range(4)},
        # Reuse the existing indexed aggregate, including short samples that
        # cannot be extrapolated. Count crossings, not distinct vehicles.
        observed=sum(sum(row) for row in tally.values()),
        sampledSeconds=round(sum(seconds.values()),1),
        sampledCameras=len({camera for camera,hour in seconds}),
        eligibleCameras=sum(not cam.get('skip') and not cam.get('external') for cam in cams),
        measuredCameraHours=len(rate),
        cameras=len(per_camera),
        hours=screened,
        gaps=[h for h in range(24) if h not in screened],
        congestionReadings=sum(sum(v.values()) for v in readings.values()),
        roads=ranking,
    )


COLUMNS = ['date', 'hour_wib', 'camera', 'camera_label', 'street', 'landmark', 'latitude', 'longitude', 'minutes_sampled',
           'counted_vehicles', 'counted_two_wheelers', 'counted_cars', 'counted_trucks', 'counted_buses',
           'estimated_vehicles_per_hour', 'most_common_status', 'status_readings']

_HOURLY = """
    SELECT substr(processed_wib,12,2), camera, NULL, sum(seconds),
           sum(coalesce(a2w,0)+coalesce(b2w,0)), sum(coalesce(acar,0)+coalesce(bcar,0)),
           sum(coalesce(atruck,0)+coalesce(btruck,0)), sum(coalesce(abus,0)+coalesce(bbus,0))
    FROM counts WHERE substr(processed_wib,1,10) = :day AND seconds > 0 GROUP BY 1, 2
    UNION ALL
    SELECT substr(processed_wib,12,2), camera, level, count(*), 0, 0, 0, 0
    FROM roads WHERE substr(processed_wib,1,10) = :day GROUP BY 1, 2, 3
"""


def _text(value):
    """A cell a spreadsheet would read as a formula gets a leading apostrophe."""
    value = str(value or '')
    return "'" + value if value[:1] in ('=', '+', '-', '@', '\t', '\r') else value


def export(con, day, cams, links, places=None):
    """One day as CSV bytes (UTF-8 with a byte order mark for Excel), or None if nothing is saved for it.

    One row per camera and hour with a counted sample or a congestion reading. Skipped cameras are left out. The estimate
    is the hour's own rate, as in the report, and stays empty when the hour has under MIN_SECONDS of video. With equal
    readings, the more congested status is shown.
    """
    seconds, tally, readings = {}, {}, defaultdict(Counter)
    for hour, camera, level, amount, *counts in con.execute(_HOURLY, {'day': day}).fetchall():
        if not known(cams, camera): continue
        key = camera, int(hour)
        if level is None:
            seconds[key], tally[key] = amount, counts
        elif level in SCORE:
            readings[key][level] = amount
    keys = sorted(set(seconds) | set(readings), key=lambda k: (k[1], k[0]))
    if not keys: return None
    out = io.StringIO(newline='')
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    for key in keys:
        camera, hour = key
        cam, place = cams[camera], (places or {}).get(str(camera), {})
        secs, by_class, levels = seconds.get(key, 0), tally.get(key, [0] * 4), readings.get(key, Counter())
        writer.writerow([day, hour, camera, _text(cam.get('cctv_name')), _text(road_name(camera, cam, links, places)),
            _text(place.get('landmark')), cam.get('lat', ''), cam.get('lng', ''), round(secs / 60, 2), sum(by_class), *by_class,
            round(sum(by_class) / secs * 3600, 1) if secs >= MIN_SECONDS else '',
            max(levels, key=lambda l: (levels[l], SCORE[l])) if levels else '', sum(levels.values())])
    return b'\xef\xbb\xbf' + out.getvalue().encode()
