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
if __name__=='__main__':unittest.main()
