"""Checks for the low-resource inference path."""
import unittest

import cv2
import numpy as np

import live
from traffic import Detector, WEB, Counter, Antapani, decode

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

class ClassificationTests(unittest.TestCase):
    @staticmethod
    def detect(*boxes):
        rows=np.zeros((len(boxes),84),np.float32)
        for row,(x,y,w,h,coco,confidence) in zip(rows,boxes):
            row[:4]=np.array([x,y,w,h])*1000
            row[4+coco]=confidence
        return decode(rows,1000,1000)

    def test_pair_rider_without_merging_next_bike(self):
        hits=self.detect((.50,.43,.075,.16,0,.60),(.50,.49,.11,.12,3,.30),
                         (.64,.49,.11,.12,3,.13),(.80,.49,.11,.12,2,.13))
        self.assertEqual(len(hits),2)
        self.assertEqual(hits.bikes,{0,1})

    def test_slow_bike_and_walking_person(self):
        for coco,expected in [(3,1),(0,0)]:
            gate=Counter([.5,.05,.5,.95])
            for i in range(9):
                gate.step(i*.2,self.detect((.46+i*.01,.50,.08,.12,coco,.13)))
            self.assertEqual(sum(gate.counts),expected)

    def test_weak_candidate_needs_sustained_motion(self):
        gate=Counter([.5,.05,.5,.95])
        gate.step(0,[(.46,.5,.08,.08,0,.11)])
        for i,x in enumerate([.48,.52,.57],1):
            gate.step(i*.2,live.FlowHits([(x,.5,.08,.08,0,.10)]))
            self.assertEqual(sum(gate.counts),int(i==3))

    def test_flow_does_not_confirm_bus_or_truck(self):
        for kind in (2,3):
            gate=Counter([.5,.05,.5,.95])
            for i,x in enumerate([.46,.48,.52,.54]):
                hits=[(x,.5,.13,.14,kind,.6)]
                gate.step(i*.2,live.FlowHits(hits) if i else hits)
            self.assertEqual(sum(gate.counts),0)
            self.assertIsNone(gate.preview_kind(0))
            gate.step(.8,[(.56,.5,.13,.14,kind,.6)])
            self.assertEqual(gate.counts[kind]+gate.counts[4+kind],1)
            self.assertEqual(gate.preview_kind(0),kind)

    def test_angkot_and_pickup(self):
        for votes,expected in [([(3,.45),(1,.50),(3,.25),(1,.32),(3,.38)],1),
                               ([(2,.39)]*5,2)]:
            gate=Counter([.5,.05,.5,.95])
            for i,(kind,score) in enumerate(votes):
                gate.step(i*.2,[(.44+.02*i,.5,.1,.1,kind,score)])
            self.assertEqual(gate.counts[expected]+gate.counts[4+expected],1)
            self.assertEqual(gate.preview_kind(0),expected)

    def test_large_bus_at_similar_road_depth(self):
        hits=self.detect((.50,.40,.24,.30,5,.33),(.75,.49,.12,.12,2,.75))
        self.assertEqual(hits.large,{1})
        gate=Counter([.5,.05,.5,.95])
        for i,x in enumerate([.46,.48,.52]):
            gate.step(i*.2,self.detect((x,.40,.24,.30,5,.33),(.75,.49,.12,.12,2,.75)))
        self.assertEqual(gate.counts[3]+gate.counts[7],1)

    def test_suppress_only_nearby_repeat_crossings(self):
        for y,expected in [(.485,1),(.65,2)]:
            gate=Counter([.5,.05,.5,.95])
            for turn in (1,2):
                for i,x in enumerate([.46,.48,.52,.54]):
                    gate.step(i*.1,[(x,v,.08,.12,0,.8) for v in (.48,y)])
                self.assertEqual(sum(gate.counts),turn*expected)
                gate.clear()

if __name__=='__main__':unittest.main()
