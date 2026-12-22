"""Compatibility checks for OpenCV packages without objdetect."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

import adaptive
import rotation_model
import traffic
import twowheel


class HogCompatibility(unittest.TestCase):
    @unittest.skipUnless(hasattr(cv2, 'HOGDescriptor'), 'Requires native HOG reference')
    def test_portable_descriptor_matches_opencv(self):
        native = cv2.HOGDescriptor((32,48),(16,16),(8,8),(8,8),9)
        rng = np.random.default_rng(42)
        images = [np.zeros((48,32),'u1'), np.indices((48,32))[0].astype('u1')]
        images.extend(rng.integers(0,256,(16,48,32),dtype='u1'))
        for gray in images:
            np.testing.assert_allclose(twowheel._portable_hog(gray), native.compute(gray).ravel(), atol=2e-5)

    def test_missing_descriptor_collects_and_classifies(self):
        frame = np.random.default_rng(55).integers(0,256,(240,320,3),dtype='u1')
        raw = np.array([[320,240,120,96,3,.91]],float)
        box = next(twowheel.proposals(raw))
        verifier = twowheel.Verifier()
        expected = verifier.score(frame,box)
        rotation = rotation_model.load()
        hits = traffic.Detections()
        hits.append((.5,.5,.15,.2,2,.4))
        with patch.object(cv2,'HOGDescriptor',None,create=True), tempfile.TemporaryDirectory() as tmp:
            self.assertAlmostEqual(verifier.score(frame,box), expected, places=4)
            rotation.refine(frame,hits)
            self.assertEqual(len(hits),1)
            db = adaptive.open_samples(Path(tmp))
            try:
                with db:
                    self.assertEqual(adaptive.collect(db,'camera',123,False,frame,raw),1)
                blob = db.execute('SELECT features FROM samples').fetchone()[0]
                vector = np.frombuffer(blob, '<f2')
                self.assertEqual(vector.shape, (576,))
                self.assertTrue(np.isfinite(vector).all())
            finally:
                db.close()
