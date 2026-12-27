"""Night rotation regressions. No network, model download or real-time waits."""
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

import live
import traffic as t
from quality import FrameQuality, NightZero


class NightVision(unittest.TestCase):
    def test_luts_only_affect_resized_pixels(self):
        for lut in [t.GLARE_LUT,t.DARK_LUT]:
            self.assertTrue((np.diff(lut.astype(int))>=0).all())
            self.assertLess(lut[255],240)
            self.assertGreater(lut[40],40)
        self.assertLess(t.DARK_LUT[250],t.GLARE_LUT[250])
        frame=np.full((64,96,3),30,np.uint8)
        frame[:,20:24]=250
        self.assertEqual(t.night_settings(frame,14*3600),(True,t.DARK))
        self.assertEqual(t.night_settings(frame,3*3600),(False,False))
        original=frame.copy()
        buf=np.full((80,96,3),114,np.uint8)
        blob=np.empty((1,3,80,96),np.float32)
        t.letterbox(frame,buf,blob,96,64,t.DARK)
        self.assertTrue(np.array_equal(frame,original))
        self.assertTrue(np.all(buf[64:]==114))
        self.assertEqual(buf[1,21,0],t.DARK_LUT[250])

    def test_adaptive_brightness_keeps_the_existing_pass_budget(self):
        frame=np.full((64,96,3),70,np.uint8)
        frame[:,40:44]=250
        self.assertEqual(t.night_settings(frame,14*3600),(True,t.LIFT))
        frame[:,:10]=24
        self.assertEqual(t.night_settings(frame,14*3600),(True,t.GLARE))
        frame[:,:36]=24
        self.assertEqual(t.night_settings(frame,14*3600),(True,t.DARK))

    def test_dark_crop_maps_back_to_source_and_keeps_model_size(self):
        from test_detector import LineLookTests
        model=LineLookTests.detector((128,96,32,24,2,.8))
        frame=np.zeros((768,1024,3),np.uint8)
        for level,expected_width in [(t.LIFT,32/512),(t.DARK,32/640)]:
            hits=model.near_line(frame,(.5,.5),[],t.ROTATION_MODEL,lift=level)
            self.assertEqual(model.line_session.shape,(1,3,192,256))
            self.assertAlmostEqual(hits[0][0],.5,places=2)
            self.assertAlmostEqual(hits[0][1],.5,places=2)
            self.assertAlmostEqual(hits[0][2],expected_width,places=3)

    def test_one_missed_pass_requires_motorcycle_evidence_and_same_lane(self):
        def crossing(night=True,confirmed=True,shift=0,gap=.8):
            counter=t.Counter([.5,.1,.5,.9],rotation=t.ROTATION_MODEL)
            counter.night=night
            for tm,x,y in [(0,.43,.50),(.2,.47,.50),(.4,None,0),(.2+gap,.566,.50+shift)]:
                hits=t.Detections()
                if x:
                    hits.append((x,y,.045,.1,0,.85))
                    if tm<=.2 or confirmed:hits.bikes.add(0)
                counter.step(tm,hits)
            return sum(counter.counts)
        self.assertEqual(crossing(),1)
        self.assertEqual(crossing(night=False),0)
        self.assertEqual(crossing(confirmed=False),0)
        self.assertEqual(crossing(shift=.12),0)
        self.assertEqual(crossing(gap=1),0)

    def test_only_repeated_movement_near_gate_vetoes_zero(self):
        gate=NightZero([.5,.3,.5,.7])
        frame=np.full((90,160),80,np.uint8)
        gate.observe(frame,85)
        for value in [40,110,40]:
            frame[:,:20]=value
            gate.observe(frame,85)
        self.assertIsNone(gate.reason())
        frame[35:55,78:83]=170
        gate.observe(frame,85)
        self.assertIsNone(gate.reason())
        frame[35:55,78:83]=80
        gate.observe(frame,85)
        self.assertEqual(gate.reason(),'motion')

    def test_one_hz_budget_and_local_glare(self):
        q=FrameQuality()
        frame=np.random.default_rng(1).integers(40,180,(90,160,3),dtype=np.uint8)
        frame[30:60,76:85]=255
        guard=NightZero([.5,.3,.5,.7])
        for i in range(20):
            q.sample(frame,i/5,guard)
        self.assertEqual(guard.samples,4)
        self.assertEqual(guard.reason(),'quality')


class RotationValidation(unittest.TestCase):
    def replay(self,night,dark,positive=False):
        # A single real rotation turn with synthetic frames and a deterministic detector.
        now=(14 if night else 3)*3600
        sample=np.random.default_rng(7).integers(30,210,(90,160,3),dtype=np.uint8)
        if dark:sample//=8
        class Video:
            index=0
            def get(self,key):return 5 if key==cv2.CAP_PROP_FPS else 62
            def grab(self):
                self.index+=1
                return self.index<=62
            def retrieve(self):
                frame=sample.copy()
                frame[0,0,0]=self.index
                return True,frame
            def release(self):pass
        video=Video()
        class Model:
            profile='fast'
            raw=[]
            def __call__(self,frame,**kwargs):
                return [(.36+video.index*.022,.5,.1,.12,1,.9)] if positive and video.index<13 else []
        clock=types.SimpleNamespace(time=lambda:now,sleep=lambda _:None,monotonic=lambda:1.)
        with tempfile.TemporaryDirectory() as temp, patch.multiple(t,
                time=clock,history=Path(temp)/'run.sqlite',state={},SPOTS={},pool=None,
                ROTATION_MODEL=None,verifier=None,collector=None,rotating=True,
                profile_for=lambda i:('auto',[.5,.1,.5,.9]),latest=lambda i:(1,'clip'),
                fetch=lambda *_:b'sample',open_video=lambda _:video):
            with t.db() as con:
                con.execute('CREATE TABLE counts(stamp,camera,mode,seconds,gate,a,b,c,d,e,f,g,h)')
                con.execute('CREATE TABLE roads(stamp,camera,level,seconds,stopped,queued)')
            turn=t.segments(1,'parallel',Model(),lambda:True)
            next(turn)
            turn.close()
            row=t.state[1]
            self.assertGreaterEqual(row['windowSeconds'],live.TURN_SECONDS)
            row['status']='recent'
            result=t.public_status(live.clean(t.state,now),now)['states'][1]
            with t.db() as con:
                records=con.execute('SELECT count(*) FROM counts').fetchone()[0]
            return result,records,row

    def test_poor_night_zero_is_unknown_in_status_and_not_saved(self):
        r,n,raw=self.replay(True,True)
        self.assertIsNone(r['counts'])
        self.assertEqual((n,r['zeroReason']),(0,'quality'))
        self.assertFalse(t.keepable(raw,raw['sourceTime']))
        self.assertEqual(live.clean({1:raw},raw['sourceTime']+80)[1]['zeroReason'],'quality')
        self.assertEqual(live.clean({1:raw},raw['sourceTime']+901)[1]['status'],'queued')

    def test_clear_quiet_night_and_daytime_zeros_remain_valid(self):
        for args in [(True,False),(False,True)]:
            r,n,_=self.replay(*args)
            self.assertNotIn('zeroReason',r)
            self.assertEqual((n,r['counts']),(1,[0]*8))

    def test_positive_count_is_not_vetoed_by_darkness(self):
        r,n,_=self.replay(True,True,True)
        self.assertEqual(n,1)
        self.assertGreater(sum(r['counts']),0)
        self.assertNotIn('zeroReason',r)
