import datetime as dt
import http.client
import json
import threading
import unittest
from contextlib import closing
from unittest.mock import patch

import incidents as inc
import traffic


class Reports(unittest.TestCase):
    def test_geography(self):
        point=dict(properties=dict(status='confirmed',disaster_type='flood',created_at='2026-12-29T12:02:52.103Z'),
                   geometry=dict(type='Point',coordinates=[107.601,-6.92]))
        points=inc.flood_points(dict(result=dict(type='FeatureCollection',features=[point,None])))
        now=int(dt.datetime(2026,12,29,12,3,tzinfo=dt.timezone.utc).timestamp())
        cameras=[dict(id='a',lng=107.6,lat=-6.92),dict(id='b',lng=107.61,lat=-6.92)]
        report,=inc.match_floods(points,cameras,now)
        self.assertEqual(report['camera'],'a')
        self.assertTrue(108<=report['meters']<=113)
        self.assertFalse(inc.match_floods(points,cameras,now+3600))

    def test_auto_refresh(self):
        feed=inc.FloodFeed()
        ready=threading.Event()
        def fetch(cameras):
            ready.set()
            return []
        with patch.object(inc,'fetch',side_effect=fetch) as lookup:
            stop=feed.start([])
            try:self.assertTrue(ready.wait(2))
            finally:stop.set()
            lookup.assert_called_once_with([])

    def test_empty_expired_and_offline(self):
        feed=inc.FloodFeed()
        with patch.object(inc.time,'time',return_value=5000):
            feed.latest=([dict(stamp=1400),dict(stamp=4999)],4990)
            self.assertEqual(feed.snapshot()['items'],[dict(stamp=4999)])
            feed.latest=([],4990)
            self.assertTrue(feed.snapshot()['feed'])
            feed.latest=([],4399)
            self.assertFalse(feed.snapshot()['feed'])
            with patch.object(inc,'fetch',side_effect=inc.requests.Timeout):
                feed.refresh([])
                self.assertFalse(feed.snapshot()['feed'])

    def test_read_only(self):
        with traffic.ThreadingHTTPServer(('127.0.0.1',0),traffic.Handler) as server:
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                with patch.object(inc,'fetch') as lookup:
                    for method in ('GET','POST'):
                        with closing(http.client.HTTPConnection(*server.server_address,timeout=4)) as client:
                            client.request(method,'/incidents',headers={'Host':'127.0.0.1:8765'})
                            r=client.getresponse()
                            self.assertEqual(r.status,200 if method=='GET' else 405)
                            if method=='GET':self.assertEqual(json.loads(r.read())['items'],[])
                    lookup.assert_not_called()
            finally:server.shutdown()
