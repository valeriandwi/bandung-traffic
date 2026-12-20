import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import numpy as np

import live
import rotation_model as rm
import traffic as t


class RotationChecks(unittest.TestCase):
    def test_artifact_and_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(rm.load(Path(folder)/'missing.json'))
        self.assertEqual(t.ROTATION_MODEL.weights.shape,(7,))
        self.assertEqual(t.ROTATION_MODEL.appearance.shape,(3,576))
        self.assertLess(rm.FILE.stat().st_size,64*1024)

    def test_only_recover_short_moving_two_wheeler(self):
        for model,kind,dx,expected in [(None,0,.08,0),(t.ROTATION_MODEL,0,.08,1),
                                      (t.ROTATION_MODEL,0,.016,0),(t.ROTATION_MODEL,3,.08,0)]:
            gate=t.Counter([.5,.1,.5,.9],rotation=model)
            gate.step(0,[(.5-dx/2,.5,.09,.1,kind,.6)])
            gate.step(.2,live.FlowHits([(.5+dx/2,.5,.09,.1,kind,.56)]))
            self.assertEqual(sum(gate.counts),expected)
            if expected:
                gate.step(.4,[(.59,.5,.09,.1,kind,.6)])
                self.assertEqual(sum(gate.counts),1)

    def test_lower_floor_only_applies_to_sparse_two_wheelers(self):
        rows=np.zeros((3,84),np.float32)
        for row,cls,x in zip(rows,(3,7,5),(200,400,600)):
            row[:4]=[x,300,70,100]
            row[4+cls]=.08
        self.assertFalse(t.decode(rows,1000,1000))
        hits=t.decode(rows,1000,1000,sparse=True)
        self.assertEqual([h[4] for h in hits],[0])

    def test_appearance_checks_only_ambiguous_heavy_boxes(self):
        image=np.zeros((240,320,3),np.uint8)
        for winner in (1,2,3):
            bias=[0.,0.,0.]
            bias[winner-1]=5.
            model=rm.Appearance(dict(weights=np.zeros((3,576)),bias=bias))
            hits=t.Detections()
            hits.extend([(.5,.5,.1,.1,k,p) for k,p in [(3,.4),(2,.9),(3,.4),(1,.4),(0,.4)]])
            hits.large.add(2)
            model.refine(image,hits)
            self.assertEqual([h[4] for h in hits],[winner,2,3,1,0])
            self.assertEqual(hits.confirmed,{0} if winner!=1 else set())

    def test_camera_pool_forwards_classifier_on_detector_frames_only(self):
        pool=object.__new__(live.CameraPool)
        pool.storage=Mock()
        pool.storage.detector.return_value=[]
        frame=np.zeros((288,384,3),np.uint8)
        flow=live.Interframe(rotation=t.ROTATION_MODEL)
        for _ in range(3):
            flow.step(pool,None,frame,5,False)
        pool.storage.detector.assert_called_once_with(frame,rotation=t.ROTATION_MODEL)

    def test_rejected_track_does_not_lose_normal_confirmation(self):
        model=Mock()
        model.accepts.return_value=False
        gate=t.Counter([.5,.1,.5,.9],rotation=model)
        for i,x in enumerate([.46,.52,.57]):
            gate.step(i*.2,[(x,.5,.09,.1,0,.6)])
        self.assertEqual(sum(gate.counts),1)
        model.accepts.assert_called_once()
