"""Offline checks for counting logic and bundled neural network."""
import unittest
import cv2
from traffic import Counter,Detector,WEB,CAM

class Checks(unittest.TestCase):
    def test_directory(self):
        self.assertEqual(len(CAM),523)
        self.assertEqual(sum(bool(c['lat'] and c['lng']) for c in CAM),500)

        self.assertEqual(sum(bool(c.get('external')) for c in CAM),17)
        self.assertEqual(sum(bool(c.get('skip')) for c in CAM),59)
        # Positions are identities: parks and views without a road are flagged, never deleted, so these keep their meaning.
        for i,key in {0:'6f1065bd',68:'a3b2f2de',196:'53cb171c',315:'61c71345',522:'cimahi-195'}.items():
            self.assertTrue(CAM[i]['id'].startswith(key))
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

    def test_small_streams(self):
        import regional
        raw=('#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=2500000,RESOLUTION=1280x720\nhd.m3u8\n'
             '#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=640x360\nsd.m3u8\n'
             '#EXT-X-STREAM-INF:BANDWIDTH=300000,RESOLUTION=426x240\nlow.m3u8\n'
             '#EXT-X-STREAM-INF:BANDWIDTH=1200000,RESOLUTION=640x360\nsd-high.m3u8\n')
        try:
            regional.SMALL_STREAMS=False
            self.assertEqual(regional.variant(raw),'sd-high.m3u8')
            regional.SMALL_STREAMS=True
            self.assertEqual(regional.variant(raw),'sd-high.m3u8')
            self.assertEqual(regional.variant(raw.replace('sd-high','hd2').replace('1200000,RESOLUTION=640x360','4000000,RESOLUTION=1920x1080')),'sd.m3u8')
            self.assertEqual(regional.variant('#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=300000,RESOLUTION=426x240\nlow.m3u8\n#EXT-X-STREAM-INF:BANDWIDTH=200000,RESOLUTION=320x180\ntiny.m3u8\n'),'low.m3u8')
            # Without resolutions the last listed stream is kept.
            self.assertEqual(regional.variant('#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\na.m3u8\n#EXT-X-STREAM-INF:BANDWIDTH=2\nb.m3u8\n'),'b.m3u8')
        finally:regional.SMALL_STREAMS=False

    @unittest.skipUnless((WEB/'antapani.mp4').exists(),'Needs the Antapani sample clip, see README')

    def test_hw_decode_fallback(self):
        import traffic
        try:
            for flag in (False,True):
                traffic.HW_DECODE=flag
                cap=traffic.open_video(str(WEB/'antapani.mp4'))
                n=0
                while n<30 and cap.grab():n+=1
                cap.release()
                self.assertEqual(n,30)
        finally:traffic.HW_DECODE=False

    def test_page_files_any_origin(self):
        # A public proxy's page sends its own Origin with font requests; page files still load,
        # but the API keeps requiring a local origin.
        import http.client,threading,traffic
        server=traffic.ThreadingHTTPServer(('127.0.0.1',0),traffic.Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        def get(path,host='127.0.0.1:8765',origin='https://atlas.example'):
            c=http.client.HTTPConnection('127.0.0.1',server.server_address[1],timeout=5)
            c.request('GET',path,headers={'Host':host,'Origin':origin})
            r=c.getresponse();r.read();c.close();return r.status
        try:
            self.assertEqual(get('/manrope.woff2'),200)
            self.assertEqual(get('/status'),403)
            self.assertEqual(get('/manrope.woff2',host='atlas.example'),403)
            self.assertIn(get('/traffic.py'),(403,404))
        finally:server.shutdown();server.server_close()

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

    @unittest.skipUnless((WEB/'antapani.mp4').exists(),'Needs the Antapani sample clip, see README')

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
        traffic.keep(6,rows)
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
        self.assertEqual(traffic.evidence[6],rows)
        tracker=traffic.learner(6)
        self.assertEqual(tracker.evidence,rows)
        self.assertEqual(tracker.window0,2)
        self.assertEqual(traffic.state[7]['windowCounts'],[1,2,0,0,0,1,0,0])
        self.assertEqual(live.clean(traffic.state,now)[7]['status'],'held')
        self.assertNotIn(8,traffic.state)
        self.assertEqual(traffic.state[9]['status'],'unavailable')
        rotation=live.Rotation([7,9])
        rotation.restore(traffic.backoff)
        self.assertEqual(rotation.failures,{9:2})
        self.assertTrue(rotation.resting(9))
        traffic.forget(6)
        traffic.evidence.clear();traffic.init()
        self.assertNotIn(6,traffic.evidence)
    def test_extra_visit_leaves_parked_memory_alone(self):
        import traffic,live
        from unittest import mock
        old=traffic.pool,traffic.SPOTS
        self.addCleanup(lambda:(setattr(traffic,'pool',old[0]),setattr(traffic,'SPOTS',old[1])))
        spot=[.5,.5,.1,.1,1,1,0]
        traffic.SPOTS={7:[spot]}
        traffic.pool=mock.Mock();traffic.pool.rotation=live.Rotation([7])
        self.assertIs(traffic.parked_spots(7,'parallel'),traffic.SPOTS[7])
        traffic.pool.rotation.extra.add(7)
        copy=traffic.parked_spots(7,'parallel')
        self.assertEqual(copy,[spot])
        copy[0][5]=9;copy.clear()
        self.assertEqual(traffic.SPOTS[7],[[.5,.5,.1,.1,1,1,0]])
        # The central server and playback-only mode have no pool turns.
        self.assertFalse(traffic.extra_visit(7,'server'))
        traffic.pool=None
        self.assertFalse(traffic.extra_visit(7,'parallel'))

if __name__=='__main__':unittest.main()
