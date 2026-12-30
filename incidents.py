"""Short-lived, camera-scoped reports. Moderation is local to the server."""
import argparse
import datetime as dt
import json
import math
import os
from pathlib import Path
import sqlite3
import threading
import time
import unicodedata
from contextlib import closing
from urllib.parse import urlsplit

import requests

FEED = 'https://data.petabencana.id/reports?disaster=flood&geoformat=geojson'
KINDS = ('crash', 'flood')
TTL = 3600
ROOT = Path(__file__).resolve().parent


def database(history):
    return Path(os.environ.get('ATLAS_INCIDENT_DB') or Path(history).with_name('incidents.sqlite'))


def connect(path):
    db = sqlite3.connect(path, timeout=1)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT, camera TEXT NOT NULL, kind TEXT NOT NULL,
        stamp INTEGER NOT NULL, note TEXT NOT NULL, source TEXT NOT NULL, state TEXT NOT NULL)""")
    return db


def valid_note(note):
    return isinstance(note, str) and len(note) <= 160 and all(
        not unicodedata.category(c).startswith('C') for c in note)


def submit(path, cameras, data, now):
    if not isinstance(data, dict) or set(data) != {'camera','kind','note'}:
        return 400
    camera, kind, note = data['camera'], data['kind'], data['note']
    if (kind not in KINDS or not valid_note(note) or
            not any(c['id']==camera and not c.get('skip') for c in cameras)):
        return 400
    with closing(connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('DELETE FROM reports WHERE stamp<=?', (now-TTL,))
        # Keep a rejected entry for the cooldown, without its submitted text.
        if db.execute("""SELECT 1 FROM reports WHERE camera=? AND kind=? AND stamp>?
                         AND state!='manual'""",(camera,kind,now-300)).fetchone():
            return 429
        if db.execute("SELECT count(*) FROM reports WHERE state='pending'").fetchone()[0]>=200:
            return 429
        db.execute("INSERT INTO reports VALUES(NULL,?,?,?,?,'','pending')",
                   (camera,kind,now,note.strip()))
    return 202


def active(path, now):
    if not path.exists():
        return []
    with closing(connect(path)) as db, db:
        if db.execute('SELECT 1 FROM reports WHERE stamp<=? LIMIT 1',(now-TTL,)).fetchone():
            db.execute('DELETE FROM reports WHERE stamp<=?',(now-TTL,))
        return [dict(row) for row in db.execute("""SELECT camera,kind,stamp,source,state FROM reports
            WHERE state IN ('approved','manual') AND stamp>? AND stamp<=? ORDER BY stamp DESC""",
            (now-TTL,now))]


def flood_points(body):
    collection = body['result']
    if collection['type']!='FeatureCollection' or not isinstance(collection['features'],list):
        raise ValueError('Unexpected flood response')
    points = []
    for item in collection['features']:
        try:
            p, geo = item['properties'],item['geometry']
            if p['status']!='confirmed' or p['disaster_type']!='flood' or geo['type']!='Point':
                continue
            x,y = map(float,geo['coordinates'])
            stamp = dt.datetime.fromisoformat(p['created_at'].replace('Z','+00:00'))
            if 106.8<x<108.5 and -7.7<y<-6.3 and stamp.tzinfo:
                points.append((x,y,int(stamp.timestamp())))
        except (KeyError,TypeError,ValueError,AttributeError,OverflowError):
            continue
    return points


def match_floods(points,cameras,now):
    rows = []
    for c in cameras:
        if c.get('skip') or not c.get('lat') or not c.get('lng'):
            continue
        lat,lon = float(c['lat']),float(c['lng'])
        for x,y,stamp in points:
            distance = 111195*math.hypot((lon-x)*math.cos(math.radians(lat)),lat-y)
            if distance<=150 and now-TTL<stamp<=now:
                rows.append(dict(camera=c['id'],kind='flood',stamp=stamp,meters=round(distance),
                                 state='nearby',source=FEED))
    return rows


_lock = threading.Lock()
_next = 0
_cached = None


def floods(cameras):
    """One shared lookup at most every five minutes, outside the rotation worker."""
    global _next, _cached
    if time.monotonic()<_next or not _lock.acquire(False):
        return _cached
    try:
        if time.monotonic()<_next:
            return _cached
        try:
            with requests.get(FEED,headers={'User-Agent':'BandungTrafficAtlas/1.6'},
                              timeout=(1.5,3),stream=True) as response:
                response.raise_for_status()
                buf = bytearray()
                for chunk in response.iter_content(32768):
                    buf.extend(chunk)
                    if len(buf)>2_000_000:
                        raise ValueError('Feed too large')
            _cached = match_floods(flood_points(json.loads(buf)),cameras,time.time())
        except (requests.RequestException,ValueError,KeyError,TypeError):
            _cached = None
        _next = time.monotonic()+300
        return _cached
    finally:
        _lock.release()


def snapshot(path,cameras):
    nearby = floods(cameras)
    now = int(time.time())
    rows = active(path,now)
    rows.extend(r for r in nearby or [] if r['stamp']>now-TTL)
    return dict(now=now,ttl=TTL,feed=nearby is not None,items=rows)


def moderate(db, action, number, source, now, kind=None):
    db.execute('DELETE FROM reports WHERE stamp<=?',(now-TTL,))
    if action=='list':
        cams=json.loads((ROOT/'site/dist/cameras.json').read_text())
        names={c['id']:(i,c['cctv_name']) for i,c in enumerate(cams)}
        for row in db.execute("SELECT * FROM reports WHERE state!='removed' ORDER BY stamp DESC"):
            index,name=names.get(row['camera'],(None,'Unknown camera'))
            print(json.dumps(dict(row, camera_index=index, name=name,
                                  minutes_left=(row['stamp']+TTL-now+59)//60),ensure_ascii=False))
        return
    if action=='publish':
        cams=json.loads((ROOT/'site/dist/cameras.json').read_text())
        if number is None or not 0<=number<len(cams) or cams[number].get('skip'):
            raise ValueError('Supply a valid camera index')
        url=urlsplit(source)
        if url.scheme!='https' or not url.hostname or url.username or not valid_note(source):
            raise ValueError('Supply a public HTTPS source link (up to 160 characters)')
        db.execute("INSERT INTO reports VALUES(NULL,?,?,?,'',?,'manual')",
                   (cams[number]['id'],kind,now,source))
    elif action=='approve':
        if not db.execute("UPDATE reports SET state='approved', note='' WHERE id=? AND state='pending'",(number,)).rowcount:
            raise ValueError('Pending report missing or expired')
    elif not db.execute("UPDATE reports SET state='removed',note='' WHERE id=?",(number,)).rowcount:
        raise ValueError('Unknown report')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db',type=Path,default=database(ROOT/'counts.sqlite'))
    commands=parser.add_subparsers(dest='action',required=True)
    commands.add_parser('list')
    for name in ('approve','remove'):
        commands.add_parser(name).add_argument('number',type=int,help='Report ID')
    publish=commands.add_parser('publish')
    publish.add_argument('number',type=int,help='Camera index from the shared URL')
    publish.add_argument('kind',choices=KINDS)
    publish.add_argument('source')
    args=parser.parse_args()
    try:
        with closing(connect(args.db)) as db, db:
            moderate(db,args.action,getattr(args,'number',None),getattr(args,'source',''),int(time.time()),getattr(args,'kind',None))
    except (ValueError,sqlite3.Error) as error:
        parser.error(str(error))
