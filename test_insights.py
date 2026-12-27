"""Offline coverage of camera-only reports and the public HTTP route."""
import datetime as dt
import http.client
import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import insights
import traffic


class Reports(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/'history.sqlite'
        self.con = sqlite3.connect(self.path)
        self.addCleanup(self.con.close)
        self.con.executescript("""
            CREATE TABLE counts (processed_wib TEXT,camera INTEGER,seconds REAL,
                a2w INT,acar INT,atruck INT,abus INT,b2w INT,bcar INT,btruck INT,bbus INT);
            CREATE TABLE roads (processed_wib TEXT,camera INTEGER,level TEXT);
        """)
        insights.init(self.con)
        self.end = dt.datetime(2026, 12, 28, 0, 15, tzinfo=insights.WIB)

    def test_rollover_gaps_and_zero(self):
        for minutes, camera, seconds, count in [
            (61, 1, 50, 1), (60, 1, 12, 0), (59, 2, 15, 50), (50, 1, 11, 8),
            (20, 1, 7, 2), (15, 1, 8, 3), (1, 1, 12, 6), (0, 1, 12, 100)
        ]:
            stamp = (self.end-dt.timedelta(minutes=minutes)).isoformat()
            self.con.execute('INSERT INTO counts VALUES (?,?,?,0,?,0,0,0,0,0,0)', (stamp,camera,seconds,count))
        self.con.execute("INSERT INTO roads VALUES ('2026-12-28T00:09:00+07:00',1,'heavy')")
        bins = insights.trend(self.con, 1, self.end)
        self.assertEqual([b['rate'] for b in bins], [0, None, None, None, 20, 30])
        self.assertEqual(bins[4]['time'], '23:55')
        self.assertIsNone(bins[4]['level'])
        self.assertEqual(bins[5]['level'], 'heavy')
        self.assertEqual(bins[5]['samples'], 1)

    def test_weekday_uses_distinct_dates_and_excludes_today(self):
        for age, hour, count, level in [(28,8,10,'moving'),(7,8,1,'heavy'),(0,8,7,'stopped'),
                                       (35,8,6,'stopped'),(8,8,4,'stopped'),(7,9,5,'slow')]:
            day = self.end.date()-dt.timedelta(days=age)
            for _ in range(count):
                self.con.execute('INSERT INTO roads VALUES (?,1,?)',(f'{day}T{hour:02}:20:00+07:00',level))
        self.assertEqual(insights.patterns(self.con,1,self.end.date()),[dict(day=0,hour=8,days=2,level='slow')])
        self.assertEqual(insights.patterns(self.con,2,self.end.date()),[])

    def test_query_plan_and_cache(self):
        args = dict(camera=1,start='2026-01-01',end='2026-01-02')
        for sql in (insights.RECENT, insights.HOURS):
            plan = ' '.join(r[3] for r in self.con.execute('EXPLAIN QUERY PLAN '+sql,args))
            self.assertNotIn('SCAN counts', plan)
            self.assertNotIn('SCAN roads', plan)
            self.assertIn('roads_camera_time', plan)
            if sql == insights.RECENT:
                self.assertIn('counts_camera_time', plan)
        with patch.object(insights, '_read', wraps=insights._read) as read:
            for minute in [0,0,1,1]:
                insights._summary(self.path,1,self.end+dt.timedelta(minutes=minute))
            self.assertEqual(read.call_count,3)  # two trend queries and one historical query

    def test_routes(self):
        server=traffic.ThreadingHTTPServer(('127.0.0.1',0),traffic.Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        def get(path):
            with closing(http.client.HTTPConnection(*server.server_address,timeout=3)) as c:
                c.request('GET', path, headers={'Host':'127.0.0.1:8765'})
                response=c.getresponse()
                return response.status,response.read()
        with patch.object(traffic,'history',self.path):
            self.assertEqual(get('/insights.js')[0],200)
            for q in ('','?camera=-1','?camera=1&camera=2','?camera=abc','?camera='):
                self.assertEqual(get('/insights'+q)[0],400)
            self.assertEqual(get('/insights?camera=9900')[0],404)
            i=traffic.direct_ids[0]
            code,body=get(f'/insights?camera={i}')
            self.assertEqual(code,200)
            result=json.loads(body)
            self.assertEqual(result['patterns'],[])
            self.assertEqual(len(result['trend']),6)
            with patch.object(insights,'summary',side_effect=sqlite3.OperationalError()):
                self.assertEqual(get(f'/insights?camera={i}')[0],503)
