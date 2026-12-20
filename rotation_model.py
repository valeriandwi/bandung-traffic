"""Lightweight classifiers for short, sparsely sampled traffic tracks."""
import json
import math
from pathlib import Path

import numpy as np

FILE = Path(__file__).with_name('rotation-model.json')


def motion(track, normal):
    """Use relative motion and shape so the model does not need a camera ID or gate location."""
    dt = track['time'] - track['start_time']
    h = track['h']
    shift = track['p'] - track['origin']
    length = math.hypot(*shift)
    return [
        track['peak'][0], track['bike'] > 0, track['support'][0] > 1,
        min(4, track['w'] / h), min(4, length / h),
        min(8, length / (dt * h)), abs(shift @ normal) / length,
    ]


class Appearance:
    def __init__(self, appearance):
        self.appearance = np.array(appearance['weights'])
        self.intercept = np.array(appearance['bias'])

    def refine(self, frame, hits):
        """Check ambiguous heavy labels only. Preserve strong detections and large boxes."""
        from twowheel import features
        for i, box in enumerate(hits):
            x,y,w,h,kind,score = box
            if kind not in (2,3) or score >= .70 or i in hits.large or min(w,h) < .025:
                continue
            kind, supported = self.heavy_vote(features(frame,box),kind)
            hits[i] = (x,y,w,h,kind,score)
            if supported:
                hits.confirmed.add(i)

    def heavy_vote(self, features, kind):
        logits = self.appearance @ features + self.intercept
        prob = np.exp(logits - logits.max())
        car, truck, bus = prob / prob.sum()
        if car > .88:
            return 1, False
        if truck > .4 and truck > 2*bus:
            return 2, True
        if bus > .4 and bus > 2*truck:
            return 3, True
        return kind, False


class RotationModel(Appearance):
    def __init__(self, data, appearance):
        super().__init__(appearance)
        self.weights = np.array(data['weights'])
        self.bias = data['bias']
        self.threshold = data['threshold']

    def accepts(self, track, normal):
        features = motion(track, normal)
        return self.weights @ features + self.bias >= self.threshold


def load(path=FILE):
    if not path.exists():
        return None
    data = json.loads(path.read_text())
    return RotationModel(data['motion'], data['appearance'])
