import unittest,json
import numpy as np
import calibrate as c
import traffic as t
from report import crosses
from twowheel import overlaps,Verifier,features

class TestCalibration(unittest.TestCase):
    def test_two_directions(self):
        rows=[[.1,.40,.76,.40,1],[.80,.52,.16,.52,2],[.1,.48,.8,.49,1],[.3,.1,.31,.27,2]]
        r=c.fit(rows,.75)
        self.assertEqual(r['support'],3)
        self.assertTrue(all(crosses(r['gate'],a) for a in rows[:3]))
        self.assertFalse(crosses(r['gate'],rows[3]))
    def test_reject(self):
        self.assertIsNone(c.segment([[.1,.1]]*15,'a'))
        self.assertIsNone(c.fit([[.15,.2,.6,.24,1]]*5,.75))
        self.assertIsNone(c.fit([],1))
        self.assertIsNone(c.fit([[.1,.3,.3,.3,1],[.6,.3,.8,.3,2],[.4,.3,.5,.3,3]],1))
    def test_manual_priority(self):
        i=next(iter(t.automatic))
        default=t.profile_for(i)
        self.assertEqual(default[0],'auto')
        try:
            t.custom[i]=[.1,.2,.8,.6]
            self.assertEqual(t.profile_for(i),('manual',t.custom[i]))
        finally:t.custom.pop(i)
        self.assertEqual(t.profile_for(i),default)
        self.assertEqual(t.profile_for(68)[0],'antapani-v2')
    def test_catalog(self):
        self.assertEqual(len(t.baseline),len(t.CAM))
        for i,d in t.automatic.items():
            self.assertEqual(d['id'],t.CAM[i]['id'])
            self.assertTrue(all(0<=a<=1 for a in d['gate']))
            self.assertGreaterEqual(d['support'],3)
            self.assertGreaterEqual(np.linalg.norm(np.diff(np.reshape(d['gate'],(2,2)),axis=0)),.1)
    def test_appearance(self):
        box=(.5,.5,.2,.2,0,.5)
        self.assertTrue(overlaps(box,box))
        self.assertFalse(overlaps(box,(.12,.1,.07,.2)))
        m=Verifier()
        self.assertEqual(len(m.coef),len(features(np.zeros((160,320,3),np.uint8),box)))
        hits=[box]
        m.threshold=0
        m.add(np.zeros((160,320,3),np.uint8),np.array([[320.,240,128,96,3,.13]]),hits)
        self.assertEqual(len(hits),1)
if __name__=='__main__':unittest.main()
