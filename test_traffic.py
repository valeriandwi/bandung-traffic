"""Offline checks for counting logic and bundled neural network."""
import unittest
import cv2
from traffic import Counter,Detector,WEB,CAM

class Checks(unittest.TestCase):
    def test_directory(self):
        self.assertEqual(len(CAM),523)
        self.assertEqual(sum(bool(c['lat'] and c['lng']) for c in CAM),500)

        self.assertEqual(sum(bool(c.get('external')) for c in CAM),17)
        self.assertEqual(len(set(c['id'] for c in CAM)),523)
        self.assertIn('ANTAPANI 01',CAM[68]['cctv_name'])

    def test_variant(self):
        import regional
        cam={'id':'test','stream_cctv':'https://atcs-dishubkbb.urbanaccess.net/memfs/test.m3u8'}
        def fixture(url,size):
            if 'variant' in url:return b'#EXTM3U\n#EXT-X-MEDIA-SEQUENCE:17\n#EXTINF:2,\na.ts?session=unit\n'
            return b'#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=450000\nvariant.m3u8?session=unit\n'
        seq,url=regional.latest(cam,fixture)
        self.assertEqual(seq,17)
        self.assertTrue(url.endswith('/a.ts?session=unit'))
        self.assertFalse(regional.permitted('https://example.org/video/no.ts'))

    def test_angkots_as_cars(self):
        from traffic import angkots_as_cars
        car=(.2,.5,.1,.1,1,.8)
        angkot=(.5,.5,.12,.11,3,.6)
        bus=(.8,.52,.3,.22,3,.7)
        truck=(.5,.2,.05,.05,2,.5)
        out=angkots_as_cars([car,angkot,bus,truck],[.8,.3,.3,.02])
        # A bus with a close car score becomes a car; a much bigger one at the same distance stays a bus.
        self.assertEqual([h[4] for h in out],[1,1,3,2])
        # With no car in view, the car score alone decides.
        self.assertEqual(angkots_as_cars([bus],[.3])[0][4],1)
        self.assertEqual(angkots_as_cars([bus],[.1])[0][4],3)
        self.assertEqual(out[1][:4]+(out[1][5],),angkot[:4]+(angkot[5],))

    def test_rider_speed(self):
        # A two-wheeler crossing at walking pace (a pedestrian boxed as a rider) is not counted.
        for step,expected in [(.002,0),(.03,1)]:
            c=Counter([.5,.05,.5,.95])
            for j in range(40):
                c.step(j*.1,[(.4+j*step,.5,.05,.12,0,.8)])
            self.assertEqual(sum(c.counts),expected,step)

    def test_atlas(self):
        from traffic import Antapani
        import numpy as np
        t=Antapani()
        t.step(0,[],np.empty((0,12)))
        t.clear()
        self.assertEqual(sum(t.counts),0)

    def test_crossings(self):
        c=Counter([.5,.05,.5,.95])
        for j in range(24):
            c.step(j*.15,[(.2+j*.025,.35,.09,.14,0,.86),(.8-j*.025,.65,.17,.23,1,.81)])
        self.assertEqual(c.counts,[1,0,0,0,0,1,0,0])

    def test_no_crossing(self):
        c=Counter([.5,.05,.5,.95])
        for j in range(24):
            c.step(j*.15,[(.2,.35,.09,.14,0,.86)])
        self.assertEqual(sum(c.counts),0)

    def test_real_video(self):
        c=Counter([.24,.2,.72,.87])
        model=Detector()
        cap=cv2.VideoCapture(str(WEB/'antapani.mp4'))
        self.assertTrue(cap.isOpened())
        n=0
        for j in range(120):
            self.assertTrue(cap.grab())
            if j%2==0:
                hits=model(cap.retrieve()[1])
                n+=len(hits)
                c.step(j/12,hits)
        cap.release()
        print('Sample network detections over 60 frames',n,'Estimated crossings',c.counts)
        self.assertGreater(n,0)
        self.assertGreater(sum(c.counts),0)
    def test_restart_keeps_learning(self):
        import tempfile,time,traffic,live
        from pathlib import Path
        from unittest import mock
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        names=['history','state','custom','automatic','evidence','backoff','pool']
        old={k:getattr(traffic,k) for k in names}
        self.addCleanup(lambda:[setattr(traffic,k,v) for k,v in old.items()])
        traffic.history=Path(folder.name)/'counts.sqlite'
        for k in names[1:-1]:setattr(traffic,k,{})
        traffic.pool=None
        traffic.init()
        now=time.time()
        rows=[[.1,.2,.1,.8,0],[.2,.2,.2,.8,1],[.3,.2,.3,.8,1]]
        traffic.keep(5,rows)
        traffic.state[7]=dict(status='sampling',sourceTime=now-100,windowSeconds=12,windowCounts=[1,2,0,0,0,1,0,0],road=dict(level="slow",observed=now-100))
        traffic.state[8]=dict(status='unavailable',message='Video unavailable')
        traffic.pool=mock.Mock()
        traffic.pool.rotation=live.Rotation([7,9])
        traffic.pool.rotation.done(9,False);traffic.pool.rotation.done(9,False)
        traffic.save(now)
        # A new process starts with empty memory and reads it all back.
        for k in names[1:-1]:setattr(traffic,k,{})
        traffic.pool=None
        traffic.init()
        self.assertEqual(traffic.evidence[5],rows)
        tracker=traffic.learner(5)
        self.assertEqual(tracker.evidence,rows)
        self.assertEqual(tracker.window0,2)
        self.assertEqual(traffic.state[7]['windowCounts'],[1,2,0,0,0,1,0,0])
        self.assertEqual(live.clean(traffic.state,now)[7]['status'],'held')
        self.assertNotIn(8,traffic.state)
        rotation=live.Rotation([7,9])
        rotation.restore(traffic.backoff)
        self.assertEqual(rotation.failures,{9:2})
        self.assertTrue(rotation.resting(9))
        traffic.forget(5)
        traffic.evidence.clear();traffic.init()
        self.assertNotIn(5,traffic.evidence)

if __name__=='__main__':unittest.main()
