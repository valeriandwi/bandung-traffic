"""Checks for the low-resource inference path."""
import unittest

import cv2
import numpy as np

import live
from traffic import Detector, WEB, Counter, Antapani, decode

class DetectionTests(unittest.TestCase):
    def test_night_gate_uses_bandung_time_and_luminance(self):
        from traffic import night_settings,SHADOW_LUT
        road=np.full((64,96,3),52,np.uint8)
        road[:,10:16]=248
        self.assertEqual(night_settings(road,11*3600),(True,True))  # 18:00 WIB
        self.assertEqual(night_settings(road,23*3600),(False,False)) # 06:00 WIB
        self.assertEqual(night_settings(road,22*3600),(True,True))
        road[:,16:]=88
        self.assertEqual(night_settings(road,13*3600),(True,False))
        road[:,16:]=153
        self.assertEqual(night_settings(road,13*3600),(False,False))
        self.assertEqual(night_settings(road*0,13*3600),(False,False))
        self.assertTrue(np.all(np.diff(SHADOW_LUT.astype(int))>=0))
        self.assertGreater(SHADOW_LUT[52],52)
        self.assertEqual((SHADOW_LUT[0],SHADOW_LUT[255]),(0,255))

    def test_night_stride_only_on_active_feeds_with_cpu_headroom(self):
        frame=np.zeros((96,128,3),np.uint8)
        for night,cost,active,expected in [(False,.05,True,3),(True,.05,True,2),
                                           (True,.05,False,3),(True,1,True,5)]:
            flow=live.Interframe()
            flow.stride=3
            flow.cost=cost
            flow.step(lambda f:[(.5,.5,.1,.1,1,.7)] if active else [],None,
                      frame,5,False,night=night)
            self.assertEqual(flow.stride,expected)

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

class LineLookTests(unittest.TestCase):
    """The quick detections around the counting line between two full ones."""
    @staticmethod
    def detector(*boxes):
        """A fast detector whose line model reports these (x,y,w,h,class,score) boxes in its own pixels."""
        model=Detector(threads=1,profile='fast')
        rows=np.zeros((max(1,len(boxes)),84),np.float32)
        for row,(x,y,w,h,k,p) in zip(rows,boxes):row[:4]=x,y,w,h;row[4+k]=p
        class Session:
            def run(self,_,feed):
                self.shape=next(iter(feed.values())).shape
                return [rows.T[None]]
        model.line_session=Session()
        return model

    def test_shipped_line_model_matches_its_size(self):
        model=Detector(threads=1,profile='fast')
        if model.session is None:self.skipTest('Needs onnxruntime')
        self.assertEqual(model.line_session.get_inputs()[0].shape,[1,3,192,256])
        self.assertEqual(list(model.near_line(np.zeros((480,640,3),np.uint8),(.5,.5),[])),[])

    def test_boxes_map_back_to_the_whole_picture(self):
        # The window covers x .25-.75 and y .25-.75 of a 640x480 picture.
        model=self.detector((128,96,40,30,2,.8),(5,96,30,30,2,.8))
        followed=live.FlowHits([(.5,.5,.08,.08,1,.5),(.1,.1,.05,.05,1,.5)])
        hits=model.near_line(np.zeros((480,640,3),np.uint8),(.5,.5),followed)
        # The box cut off by the window is dropped, and the fresh box replaces the followed copy.
        self.assertEqual(len(hits),2)
        for got,want in zip(hits[0],(.5,.5,40/512,30/384,1,.8)):self.assertAlmostEqual(got,want,places=2)
        self.assertEqual(hits[1],followed[1])
        self.assertEqual(list(hits.followed),[1])
        track=dict(classes=[0.]*4,support=[0]*4,peak=[0.]*4,bike=0,large=0,confirmed=[0]*4)
        Counter.observe(track,hits,1)
        self.assertEqual(track['support'],[0]*4)
        Counter.observe(track,hits,0)
        self.assertEqual(track['support'],[0,1,0,0])

    def test_window_stays_inside_the_picture(self):
        model=self.detector((20,20,30,30,2,.8))
        for center,x,y in [((0,0),20/512,20/384),((1,1),276/512,212/384)]:
            hits=model.near_line(np.zeros((480,640,3),np.uint8),center,[])
            self.assertAlmostEqual(hits[0][0],x,places=2)
            self.assertAlmostEqual(hits[0][1],y,places=2)

    def test_looks_only_between_full_detections_with_cpu_headroom(self):
        class Model:
            def __init__(s,hits):s.hits,s.full,s.looks=hits,0,0
            def __call__(s,frame,**kwargs):s.full+=1;return s.hits
            def near_line(s,frame,center,followed,rotation,**kwargs):s.looks+=1;return followed
        car=[(.5,.5,.1,.1,1,.7)]
        for hits,cost,line,looks in [(car,.01,(.5,.5),4),(car,.01,None,0),(car,1,(.5,.5),0),([],.01,(.5,.5),0)]:
            model=Model(hits);flow=live.Interframe();flow.cost=cost
            for _ in range(6):flow.step(model,None,np.zeros((96,128,3),np.uint8),5,False,line=line)
            self.assertEqual(model.looks,looks)

    def test_rider_and_bike_tracks_count_once_in_rotation(self):
        class Rotation:
            def accepts(self,*_):return True
        for rotation,gap,expected in [(Rotation(),.3,1),(Rotation(),.6,2),(None,.3,2)]:
            c=Counter([.5,.1,.5,.9],rotation=rotation)
            first=[(.40+.05*k,k*.1) for k in range(6)]
            events=sorted([(t,x,.50) for x,t in first]+[(t+gap,x,.52) for x,t in first])
            for when in sorted({round(t,2) for t,_,_ in events}):
                c.step(when,[(x,y,.05,.08,0,.6) for t,x,y in events if round(t,2)==when])
            self.assertEqual(sum(c.counts),expected,(rotation,gap))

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

    def test_night_glare_duplicate_and_adjacent_vehicles(self):
        for offset,expected in [(.025,1),(.06,2)]:
            gate=Counter([.5,.05,.5,.95])
            gate.night=True
            for i,x in enumerate([.44,.48,.52,.56]):
                gate.step(i*.2,[(x,y,.035,.1,0,.8) for y in (.48,.48+offset)])
            self.assertEqual(sum(gate.counts),expected)

    def test_glare_fragment_does_not_hide_opposite_or_confirmed_rider(self):
        gate=Counter([.5,.05,.5,.95])
        gate.night=True
        gate.recent_bikes=[(2,1,2,.32,.02)]
        self.assertTrue(gate.repeated_bike(1,2.22,.34,.02,.07))
        self.assertFalse(gate.repeated_bike(-1,2.22,.34,.02,.07))
        self.assertFalse(gate.repeated_bike(1,2.22,.34,.02,.75))
        self.assertFalse(gate.repeated_bike(1,2.50,.34,.02,.07))

    def test_night_mixed_votes_preserve_confirmed_car(self):
        for kinds,expected in [([0,0,1],0),([1,1,0],1)]:
            gate=Counter([.5,.05,.5,.95])
            gate.night=True
            for i,k in enumerate(kinds):
                gate.step(i*.2,[(.43+.05*i,.5,.034,.1,k,.10 if k==0 else .28)])
            self.assertEqual(gate.counts[expected]+gate.counts[expected+4],1)

    def test_suppress_only_nearby_repeat_crossings(self):
        for y,expected in [(.485,1),(.65,2)]:
            gate=Counter([.5,.05,.5,.95])
            for turn in (1,2):
                for i,x in enumerate([.46,.48,.52,.54]):
                    gate.step(i*.1,[(x,v,.08,.12,0,.8) for v in (.48,y)])
                self.assertEqual(sum(gate.counts),turn*expected)
                gate.clear()

if __name__=='__main__':unittest.main()
