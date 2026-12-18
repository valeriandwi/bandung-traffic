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
vehicles per day. Roads without a congestion reading follow, ordered by vehicles per day.
"""
import json, re, statistics
from collections import defaultdict

MIN_SECONDS = 12
SCORE = {'moving': 0, 'slow': 1, 'heavy': 2, 'stopped': 3}
LEVELS = ['moving', 'slow', 'heavy', 'stopped']
CLASSES = ['twoWheelers', 'cars', 'trucks', 'buses']

def road_name(index, cam, links):
    """The street a camera watches: the matched OpenStreetMap name, else the part of its title after a dash."""
    link = links.get(str(index))
    if link and link.get('name'): return link['name']
    title = re.sub(r'^\s*CCTV\s+', '', cam.get('cctv_name', ''), flags=re.I).strip()
    if ' - ' in title: title = title.split(' - ', 1)[1]
    return title.title() or f'Camera {index}'

def days(con):
    """Days with saved counts or congestion readings, newest first."""
    rows = con.execute("SELECT DISTINCT substr(processed_wib,1,10) FROM counts UNION SELECT DISTINCT substr(processed_wib,1,10) FROM roads").fetchall()
    return sorted((r[0] for r in rows if r[0]), reverse=True)

def load(con, day):
    counts = con.execute('SELECT processed_wib,camera,seconds,a2w,acar,atruck,abus,b2w,bcar,btruck,bbus FROM counts WHERE processed_wib LIKE ?', (day + '%',)).fetchall()
    roads = con.execute('SELECT processed_wib,camera,level FROM roads WHERE processed_wib LIKE ?', (day + '%',)).fetchall()
    return counts, roads

def estimate(counts, roads, cams, links):
    """Build the day's report from count rows (stamp, camera, seconds, 8 class counts) and road rows (stamp, camera, level)."""
    seconds = defaultdict(float)
    tally = defaultdict(lambda: [0] * 4)
    for stamp, camera, secs, *values in counts:
        if not secs or secs <= 0 or not 0 <= camera < len(cams): continue
        hour = int(stamp[11:13])
        seconds[camera, hour] += secs
        for k in range(4): tally[camera, hour][k] += (values[k] or 0) + (values[k + 4] or 0)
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

    readings = defaultdict(list)
    for _, camera, level in roads:
        if level in SCORE and 0 <= camera < len(cams): readings[camera].append(level)
    grouped = defaultdict(lambda: dict(cameras=[], volumes=[], levels=[]))
    for camera in set(per_camera) | set(readings):
        road = grouped[road_name(camera, cams[camera], links)]
        road['cameras'].append(camera)
        if camera in per_camera: road['volumes'].append(per_camera[camera])
        road['levels'] += readings.get(camera, [])
    ranking = []
    for name, road in grouped.items():
        levels = road['levels']
        volume = [sum(v[k] for v in road['volumes']) / len(road['volumes']) for k in range(4)] if road['volumes'] else None
        ranking.append(dict(
            road=name,
            cameras=sorted(road['cameras']),
            vehicles=round(sum(volume)) if volume else None,
            score=round(sum(SCORE[l] for l in levels) / len(levels), 2) if levels else None,
            readings=len(levels),
            share={l: round(levels.count(l) / len(levels) * 100) for l in LEVELS} if levels else None,
        ))
    ranking.sort(key=lambda r: (r['score'] is None, -(r['score'] or 0), -(r['vehicles'] or 0), r['road']))
    for place, road in enumerate(ranking, 1):
        road['rank'] = place
        road['level'] = LEVELS[min(3, int(road['score'] + .5))] if road['score'] is not None else None
    total = [sum(v[k] for v in per_camera.values()) for k in range(4)]
    return dict(
        vehicles=round(sum(total)),
        byType={CLASSES[k]: round(total[k]) for k in range(4)},
        cameras=len(per_camera),
        hours=screened,
        gaps=[h for h in range(24) if h not in screened],
        congestionReadings=sum(len(v) for v in readings.values()),
        roads=ranking,
    )

def report(con, day, cams, links):
    counts, roads = load(con, day)
    return dict(day=day, **estimate(counts, roads, cams, links))
