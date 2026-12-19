"""Checks for the low-resource inference path."""
import unittest

import cv2
import numpy as np

import live
from traffic import Detector, WEB, Counter, Antapani

class DetectionTests(unittest.TestCase):
    def test_idle_and_wakeup(self):
        calls=[]
        def detect(frame):
            calls.append(1)
            return []
        flow=live.Interframe()
        frame=np.zeros((288,384,3),np.uint8)
        for _ in range(8):flow.step(detect,None,frame,4,False)
        self.assertEqual(len(calls),1)
        frame[60:67,120:129]=200
        flow.step(detect,None,frame,4,False)
        self.assertEqual(len(calls),2)
        for _ in range(8):flow.step(detect,None,frame,4,False)
        self.assertEqual(len(calls),3)
        frame[90:98,120:129]=200
        flow.step(detect,None,frame,4,False)
        self.assertEqual(len(calls),3)
        for _ in range(2):flow.step(detect,None,frame,4,False)
        self.assertEqual(len(calls),4)

    def test_crossing_at_endpoint(self):
        def crossings(path):
            c=Counter([.5,.2,.5,.8])
            for k,(x,y) in enumerate(path):
                c.step(k*.2,[(x,y,.08,.12,0,.8)])
            return sum(c.counts)
        # Cross inside, then leave the line span before the third observation.
        self.assertEqual(crossings([(.47,.76),(.53,.78),(.57,.82)]),1)
        # Cross the infinite extension, then move into the gate span.
        self.assertEqual(crossings([(.47,.85),(.53,.82),(.57,.78)]),0)
        self.assertEqual(crossings([(.49,.5),(.51,.5),(.46,.5)]),0)
        self.assertEqual(crossings([(.45,.5),(.501,.5),(.55,.5),(.57,.5)]),1)

    def test_gate_recheck(self):
        calls=[]
        def detect(frame):
            calls.append(1)
            return [(.49,.48,.08,.12,0,.8)]
        flow=live.Interframe()
        gate=Counter([.5,.2,.5,.8])
        blank=np.zeros((288,384,3),np.uint8)
        # Textureless boxes cannot be tracked by optical flow.
        for _ in range(3):flow.step(detect,None,blank,4,False,gate.near_gate)
        self.assertEqual(len(calls),2)
        for _ in range(2):flow.step(detect,None,blank,4,False,gate.near_gate)
        self.assertEqual(len(calls),2)
        self.assertFalse(gate.near_gate((.49,.05,.08,.12)))

    def test_association_profile(self):
        fast=Antapani('fast')
        fast.clear()
        self.assertEqual(fast.riders.tracker.match_limit,1.75)
        self.assertEqual(Antapani().riders.tracker.match_limit,1.36)

    @unittest.skipUnless((WEB/'antapani.mp4').exists(),'Needs the Antapani sample clip, see README')

    def test_fast_model_and_workspace(self):
        model=Detector(threads=1,profile='fast')
        other=Detector(model)
        cap=cv2.VideoCapture(str(WEB/'antapani.mp4'))
        ok,frame=cap.read()
        cap.release()
        self.assertTrue(ok)
        hits=model(frame)
        self.assertTrue(hits)
        self.assertEqual(model.blob.shape,(1,3,384,512))
        self.assertTrue(all(0<x<1 and 0<y<1 for x,y,*_ in hits))
        blob=model.blob
        model(np.zeros((360,640,3),np.uint8))
        self.assertIs(model.blob,blob)
        self.assertTrue(np.all(model.buffer[288:]==114))
        if model.session is not None:
            self.assertIs(model.session,other.session)
            self.assertEqual(other(frame),hits)
            self.assertIsNot(other.blob,model.blob)
        self.assertEqual(model(frame),hits)

if __name__=='__main__':unittest.main()
