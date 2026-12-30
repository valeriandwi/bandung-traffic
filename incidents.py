"""Read-only PetaBencana flood reports shared by all dashboard visitors."""
import datetime as dt
import json
import math
import threading
import time

import requests

FEED = 'https://data.petabencana.id/reports?disaster=flood&geoformat=geojson'
TTL = 3600
INTERVAL = 300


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
    return list(dict.fromkeys(points))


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


def fetch(cameras):
    with requests.get(FEED,headers={'User-Agent':'BandungTrafficAtlas/1.6'},
                      timeout=(3,6),stream=True) as response:
        response.raise_for_status()
        buf = bytearray()
        for chunk in response.iter_content(32768):
            buf.extend(chunk)
            if len(buf)>2_000_000:
                raise ValueError('Feed too large')
    # Keep the original coordinates even when no CCTV is within 150 m.
    now=time.time()
    points=[pt for pt in flood_points(json.loads(buf)) if now-TTL<pt[2]<=now]
    return dict(items=match_floods(points,cameras,now),
                points=[dict(lng=x,lat=y,stamp=stamp) for x,y,stamp in points])


class FloodFeed:
    def __init__(self):
        self.latest = (None,0)

    def refresh(self,cameras):
        try:
            rows=fetch(cameras)
        except (requests.RequestException,ValueError,KeyError,TypeError,RecursionError):
            rows=None
        self.latest=(rows,time.time())

    def start(self,cameras):
        stop=threading.Event()
        def poll():
            while not stop.is_set():
                self.refresh(cameras)
                stop.wait(INTERVAL)
        threading.Thread(target=poll,name='petabencana',daemon=True).start()
        return stop

    def snapshot(self):
        rows,checked=self.latest
        now=int(time.time())
        available=rows is not None and now-checked<2*INTERVAL
        def active(key):
            return [r for r in rows[key] if now-TTL<r['stamp']<=now] if available else []
        return dict(now=now,ttl=TTL,feed=available,checked=int(checked),
                    items=active('items'),points=active('points'))


feed=FloodFeed()
