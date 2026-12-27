"""Regression checks for the small VPS scheduler and dashboard."""
import datetime as dt
import http.client
import threading
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

import cv2
import numpy as np

import traffic
import insights
import live
from quality import FrameQuality
from status_feed import StatusFeed


class Video(unittest.TestCase):
    def test_quality_is_sampled_and_degrades(self):
        frame = np.random.default_rng(2).integers(15, 235, (90,160,3), np.uint8)
        q = FrameQuality()
        sharp = q.sample(frame, 0)
        dark = np.zeros_like(frame)
        self.assertIs(q.sample(dark,.5), sharp)
        self.assertGreater(sharp['score'], 80)
        self.assertLess(FrameQuality().sample(dark,0)['score'], 25)
        self.assertEqual(FrameQuality().sample(dark+255,0)['reason'], 'glare')
        blur = cv2.GaussianBlur(frame, (29,29), 6)
        self.assertLess(FrameQuality().sample(blur,0)['score'], sharp['score']-30)

    def test_freeze_requires_sustained_exact_match(self):
        frame = np.full((90,160,3), 80, np.uint8)
        q = FrameQuality()
        for i in range(9):
            if i==4: frame[50,50] += 3
            self.assertNotEqual(q.sample(frame,i)['reason'], 'frozen')
        self.assertEqual(q.sample(frame,10), dict(score=0,reason='frozen'))

    def test_anomalies_require_motion_quality_and_context(self):
        road = dict(level='heavy', tracks=6, seconds=12)
        def read(normal=('moving',3), score=80, **overrides):
            return insights.measured_road({**road, **overrides}, 500, dict(score=score), normal)
        self.assertEqual(read()['usual'], 'moving')
        for bad in (read(None),read(score=35),read(tracks=2),read(seconds=5),read(level='slow'),read(('slow',2))):
            self.assertNotIn('usual',bad)
        self.assertEqual(live.jam(dict(road=read()),505),3)
        self.assertEqual(live.jam(dict(road=read(score=25)),505),0)
        self.assertEqual(live.jam(dict(road=read()),1500),0)

    def test_hourly_baseline_is_local_and_agrees_with_chart(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'test.sqlite'
            con=sqlite3.connect(path)
            con.executescript('''CREATE TABLE roads(processed_wib TEXT,camera INTEGER,level TEXT);
              CREATE TABLE counts(processed_wib TEXT,camera INTEGER);''')
            insights.init(con)
            start=dt.datetime(2026,12,28,0,tzinfo=insights.WIB)
            for week,level,n in [(0,'moving',3),(1,'slow',11),(4,'stopped',1),(5,'moving',1)]:
                date=start-dt.timedelta(weeks=week)
                con.executemany('INSERT INTO roads VALUES (?,?,?)',[(date.isoformat(),3,level)]*n)
                con.execute('INSERT INTO roads VALUES (?,3,"moving")',((date+dt.timedelta(hours=1)).isoformat(),))
            con.execute('INSERT INTO roads VALUES (?,4,"heavy")',((start-dt.timedelta(weeks=1)).isoformat(),))
            con.commit()
            chart=insights.patterns(con,3,start.date())
            con.close()
            self.assertEqual(chart[0]['level'],'heavy')
            self.assertEqual(insights.hourly_normals(path,list(range(50)),int(start.timestamp()/3600)),
                             {3:('heavy',2)})


class Schedule(unittest.TestCase):
    def test_small_hosts_and_explicit_override(self):
        with patch('live.os.sysconf', side_effect=[4096, 8*1024**3//4096]), patch.object(
                Path,'read_text',side_effect=['2147483648',FileNotFoundError()]):
            self.assertTrue(live.small_memory())
        with patch('live.os.sysconf', side_effect=[4096, 2*1024**3//4096]), patch.object(
                Path,'read_text',side_effect=['max',FileNotFoundError()]):
            self.assertTrue(live.small_memory())
        self.assertEqual(live.capacity(447, cores=2, small=True),1)
        self.assertEqual(live.capacity(447, 0, small=True),0)
        self.assertEqual(live.capacity(447, 2, small=True),2)


    def test_historical_peak_uses_only_existing_budget(self):
        clock=[0]
        ring=live.Rotation(range(60),lambda:clock[0])
        hour=int(time.time()//3600)
        ring.normals=(hour,{58:('heavy',2),59:('stopped',4)})
        self.assertIsNone(ring.normal(58,(hour+1)*3600))
        turns=[]
        while not ring.passes:
            i=ring.take(lambda _:True)
            if not ring.passes: turns.append(i)
            clock[0]+=14
            ring.done(i,True)
        self.assertEqual(turns[:4],[0,1,2,58])
        self.assertEqual(set(turns),set(range(60)))
        self.assertLessEqual(len(turns),80)
        self.assertEqual([i for i in turns if i<58],list(range(58)))

    def test_anomaly_priority_expires_and_respects_delay(self):
        clock=[0]
        ring=live.Rotation(range(10),lambda:clock[0])
        for weight in (1,3,2):
            i=ring.take(lambda _:True)
            ring.done(i,True,jam=weight,age=400)
        self.assertIsNone(ring.priority(lambda _:True,100))
        self.assertEqual(ring.priority(lambda _:True,200),1)
        self.assertEqual(ring.priority(lambda i:i!=1,200),2)
        self.assertIsNone(ring.priority(lambda _:True,510))


class Updates(unittest.TestCase):
    def test_status_endpoint_compatibility(self):
        data = {0:dict(status='recent',sourceTime=time.time(),seconds=15,counts=[1]*8,
                       quality=dict(score=90,reason='clear'),message='debug')}
        with traffic.ThreadingHTTPServer(('127.0.0.1',0),traffic.Handler) as server, \
                patch.object(traffic,'state',data), patch.object(traffic,'feed',StatusFeed()):
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            def fetch(query):
                conn=http.client.HTTPConnection(*server.server_address,timeout=3)
                try:
                    conn.request('GET','/status'+query,headers={'Host':'127.0.0.1:8765'})
                    res=conn.getresponse()
                    self.assertEqual(res.status,200)
                    return json.loads(res.read())
                finally:
                    conn.close()
            try:
                self.assertNotIn('revision',fetch(''))
                first=fetch('?since=0')
                self.assertNotIn('message',first['states']['0'])
                self.assertEqual(first['states']['0']['quality']['score'],90)
                second=fetch('?since='+first['revision'])
                self.assertEqual(second['base'],first['revision'])
                self.assertEqual(second['states'],{})
            finally:
                server.shutdown()
                thread.join()

    def test_deltas_reconnect_and_bound_memory(self):
        cache=StatusFeed()
        original={'age':150,'observed':14,'level':'heavy'}
        def build():
            return dict(version=2,now=164,queued=[1],states={
                1:dict(road=original,age=150,status='held'),2:dict(status='recent')})
        first=json.loads(cache.response('0',build))
        self.assertIn('age',original)
        self.assertNotIn('age',first['states']['1']['road'])
        token=first['revision']
        self.assertEqual(json.loads(cache.response('unknown',lambda:None)),first)
        cache.next_update=0
        second=json.loads(cache.response(token,lambda:dict(version=2,now=167,queued=[1],
              states={1:dict(road={**original,'age':153},age=153,status='held'),3:dict(status='unavailable')})))
        self.assertEqual(second['base'],token)
        self.assertEqual(set(second['states']),{'3'})
        self.assertEqual(second['removed'],[2])
        self.assertNotIn('queued',second)
        for i in range(12):
            cache.next_update=0
            cache.response(str(i),build)
        self.assertEqual(len(cache.history),8)
        for i in range(90):
            self.assertNotIn('base',json.loads(cache.response(str(i),build)))
        self.assertNotIn('base',json.loads(cache.response(token,build)))
        self.assertEqual(len(cache.responses),1)
