import datetime as dt
import http.client
import json
import os
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import incidents as inc
import traffic


class Reports(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path=Path(directory.name)/'reports.sqlite'
        self.report=dict(camera=traffic.CAM[1]['id'],kind='crash',note='private clue')

    def test_review_and_expiry(self):
        self.assertEqual(inc.submit(self.path,traffic.CAM,self.report,5000),202)
        self.assertEqual(inc.submit(self.path,traffic.CAM,self.report,5100),429)
        self.assertFalse(inc.active(self.path,5100))
        with closing(inc.connect(self.path)) as db, db:
            inc.moderate(db,'approve',1,'',5200)
        results=inc.active(self.path,5300)
        self.assertEqual(results[0]['kind'],'crash')
        self.assertNotIn('note',results[0])
        self.assertFalse(inc.active(self.path,8600))

    def test_manual_source_and_removal(self):
        with closing(inc.connect(self.path)) as db, db:
            with self.assertRaises(ValueError):
                inc.moderate(db,'publish',1,'javascript:bad',5000,'crash')
            inc.moderate(db,'publish',1,'https://example.org/report',5000,'flood')
        result,=inc.active(self.path,5010)
        self.assertEqual(result['source'],'https://example.org/report')
        self.assertEqual(result['camera'],self.report['camera'])
        with closing(inc.connect(self.path)) as db, db:
            inc.moderate(db,'remove',1,'',5300)
        self.assertFalse(inc.active(self.path,5301))

    def test_invalid(self):
        for extra in [dict(camera='unknown'),dict(note='X'*161),dict(kind='truck'),
                      dict(source='https://example.org'),dict(state='approved'),dict(note='\n')]:
            self.assertEqual(inc.submit(self.path,traffic.CAM,{**self.report,**extra},5000),400)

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

    def test_outage_cached(self):
        with patch.object(inc,'_cached',None),patch.object(inc,'_next',0),patch.object(
                inc.requests,'get',side_effect=inc.requests.Timeout) as get:
            for _ in range(2):
                self.assertFalse(inc.snapshot(self.path,traffic.CAM)['feed'])
            self.assertEqual(get.call_count,1)

    def test_http(self):
        with patch.dict(os.environ,ATLAS_INCIDENT_DB=str(self.path)),patch.object(inc,'floods',return_value=[]):
            with traffic.ThreadingHTTPServer(('127.0.0.1',0),traffic.Handler) as server:
                threading.Thread(target=server.serve_forever,daemon=True).start()
                def request(method,site='same-origin'):
                    with closing(http.client.HTTPConnection(*server.server_address,timeout=4)) as client:
                        headers={'Host':'127.0.0.1:8765','Origin':traffic.LOCAL,'X-Atlas-Report':'1',
                                 'Sec-Fetch-Site':site,'Content-Type':'application/json'}
                        client.request(method,'/incidents',json.dumps(self.report) if method=='POST' else None,headers)
                        r=client.getresponse()
                        return r.status,r.read()
                try:
                    self.assertEqual(request('POST','cross-site')[0],403)
                    self.assertEqual(request('POST')[0],202)
                    self.assertEqual(request('POST')[0],429)
                    code,body=request('GET')
                    self.assertEqual(code,200)
                    self.assertFalse(json.loads(body)['items'])
                    self.assertNotIn(b'private',body)
                finally:server.shutdown()
