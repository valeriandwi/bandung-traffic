"""Read-only, per-camera summaries of the existing WIB traffic records."""
import datetime as dt
import functools
import sqlite3
import threading
import time
from collections import defaultdict
from contextlib import closing

from daily import LEVELS, MIN_SECONDS, SCORE

WIB = dt.timezone(dt.timedelta(hours=7))
# One low-priority read at a time, separate from the detector and its lock.
_reader = threading.Lock()


def init(con):
    # Both queries constrain the camera and an ISO timestamp range. The history
    # query can read severity directly from the index without fetching rows.
    con.execute('CREATE INDEX IF NOT EXISTS counts_camera_time ON counts(camera, processed_wib)')
    con.execute('CREATE INDEX IF NOT EXISTS roads_camera_time ON roads(camera, processed_wib, level)')


RECENT = """
SELECT processed_wib, seconds, a2w+acar+atruck+abus+b2w+bcar+btruck+bbus, NULL
FROM counts WHERE camera=:camera AND processed_wib>=:start AND processed_wib<:end AND seconds>0
UNION ALL
SELECT processed_wib, NULL, NULL, level FROM roads
WHERE camera=:camera AND processed_wib>=:start AND processed_wib<:end
"""
HOURS = """
SELECT substr(processed_wib,1,10), substr(processed_wib,12,2), level, count(*)
FROM roads WHERE camera=:camera AND processed_wib>=:start AND processed_wib<:end
GROUP BY 1,2,3
"""


def level(score):
    return LEVELS[int(score + .5)]


def trend(con, camera, end):
    """Six ten-minute windows ending at the last complete minute, including gaps."""
    start = end - dt.timedelta(hours=1)
    bins = [dict(seconds=0, vehicles=0, score=0, samples=0) for _ in range(6)]
    args = dict(camera=camera, start=start.isoformat(), end=end.isoformat())
    for stamp, seconds, vehicles, road in con.execute(RECENT, args):
        # Stored times are local WIB. Ignore the suffix as in the daily report.
        when = dt.datetime.fromisoformat(stamp[:19]).replace(tzinfo=WIB)
        b = bins[int((when-start).total_seconds()) // 600]
        if road in SCORE:
            b['score'] += SCORE[road]
            b['samples'] += 1
        elif seconds:
            b['seconds'] += seconds
            b['vehicles'] += vehicles
    out = []
    for i, b in enumerate(bins):
        seconds, n = b['seconds'], b['samples']
        out.append(dict(time=(start+dt.timedelta(minutes=i*10)).strftime('%H:%M'),
                        rate=round(60*b['vehicles']/seconds, 1) if seconds >= MIN_SECONDS else None,
                        seconds=round(seconds, 1), samples=n,
                        level=level(b['score']/n) if n else None))
    return out


def patterns(con, camera, today):
    """Previous 28 complete local days. Each date has the same weight."""
    start = today-dt.timedelta(days=28)
    days = defaultdict(lambda: [0, 0])
    for day, hour, road, n in con.execute(HOURS, dict(camera=camera, start=str(start), end=str(today))):
        if road in SCORE:
            values = days[day, int(hour)]
            values[0] += SCORE[road]*n
            values[1] += n
    groups = defaultdict(list)
    for (day, hour), (score, n) in days.items():
        groups[dt.date.fromisoformat(day).weekday(), hour].append(score/n)
    return [dict(day=d, hour=h, days=len(values), level=level(sum(values)/len(values)))
            for (d, h), values in sorted(groups.items()) if len(values) >= 2]


def _read(path, query, camera, at):
    with closing(sqlite3.connect(path, timeout=.15)) as con:
        con.execute('PRAGMA query_only=ON')
        con.execute('PRAGMA cache_size=-512')
        deadline = time.monotonic()+.5
        con.set_progress_handler(lambda: int(time.monotonic()>deadline), 5000)
        return query(con, camera, at)


@functools.lru_cache(maxsize=64)
def _patterns(path, camera, date):
    return _read(path, patterns, camera, date)


@functools.lru_cache(maxsize=96)
def _summary(path, camera, end):
    return dict(camera=camera, end=end.strftime('%H:%M'), weekday=end.weekday(),
                trend=_read(path, trend, camera, end),
                patterns=_patterns(path, camera, end.date()))


def summary(path, camera):
    if not _reader.acquire(timeout=.25):
        raise sqlite3.OperationalError('History is busy')
    try:
        return _summary(path, camera, dt.datetime.now(WIB).replace(second=0, microsecond=0))
    finally:
        _reader.release()
