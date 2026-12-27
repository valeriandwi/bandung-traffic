"""Lightweight checks on already decoded CCTV images. Scores are heuristics."""
import cv2
import numpy as np


class FrameQuality:
    """Keep a single thumbnail and a smoothed score for the continuous video turn."""
    def __init__(self):
        self.previous = None
        self.last = -2
        self.unchanged = 0
        self.value = None
        self.result = None

    def sample(self, frame, seconds, guard=None):
        if seconds - self.last < .99:
            return self.result
        self.last = seconds
        small = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        # Exact matches only. Stopped traffic and dark roads can have very little
        # motion, but normally retain sensor noise or an advancing time overlay.
        if self.previous is None or not np.array_equal(gray, self.previous):
            self.unchanged = seconds
        self.previous = gray
        if seconds - self.unchanged >= 6:
            self.result = dict(score=0, reason='frozen')
            return self.result

        area = gray[12:84, 8:-8]
        light, contrast = cv2.meanStdDev(area)
        light, contrast = float(light[0, 0]), float(contrast[0, 0])
        edges = cv2.mean(cv2.convertScaleAbs(cv2.Laplacian(area, cv2.CV_16S)))[0]
        # Area averaging suppresses aliasing. A bright overlay or headlights
        # can lift the mean even when much of the scene is in shadow.
        shadows = cv2.countNonZero(cv2.inRange(area, 0, 35)) / area.size
        highlights = cv2.countNonZero(cv2.inRange(area, 226, 255)) / area.size
        penalties = {
            'dark': min(55, max(0, 90-light)*.8 + 45*shadows),
            'glare': min(55, max(0, light-170) + 45*highlights),
            'contrast': min(35, max(0, (43-contrast)*1.1)),
            'soft': min(44, max(0, (35-edges)*1.45)),
        }
        score = max(0, 100-sum(penalties.values()))
        self.value = score if self.value is None else .6*self.value + .4*score
        issue = max(penalties, key=penalties.get)
        self.result = dict(score=round(self.value), reason=issue if penalties[issue] >= 12 else 'clear')
        if guard is not None:
            guard.observe(gray, self.result['score'])
        return self.result


class NightZero:
    """Validate a zero using the existing one-Hz thumbnails, never count light blobs."""
    def __init__(self, gate):
        x1, y1, x2, y2 = gate
        self.roi = (slice(max(8, int(min(y1, y2)*90)-4), min(84, int(max(y1, y2)*90)+5)),
                    slice(max(4, int(min(x1, x2)*160)-6), min(156, int(max(x1, x2)*160)+7)))
        self.previous = None
        self.samples = self.poor = self.moving = 0

    def observe(self, gray, score):
        area = gray[self.roi]
        if not area.size:
            return
        self.samples += 1
        # A small patch of clipped headlights can be missed by a whole-frame score.
        self.poor += score < 45 or cv2.countNonZero(cv2.inRange(area, 235, 255)) > area.size*.12
        if self.previous is not None:
            diff = cv2.absdiff(area, self.previous)
            self.moving += cv2.countNonZero(cv2.inRange(diff, 26, 255)) >= max(12, area.size*.04)
        self.previous = area.copy()

    def reason(self):
        if not self.samples or self.poor*2 >= self.samples:
            return 'quality'
        if self.moving >= 2:
            return 'motion'
        return None
