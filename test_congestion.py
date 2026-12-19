"""Checks for camera-relative movement and queue classification."""
import unittest
import numpy as np
from congestion import Movement
from traffic import Counter

class Conditions(unittest.TestCase):
    def simulate(self,velocities):
        m=Movement()
        for n in range(61):
            m.recent.append((n/5,list(enumerate(velocities))))
        return m.score()
    def test_colors(self):
        for speeds,level in [([.8,1,1.1],'moving'),([.25,.3,.5],'slow'),([0,.08,1.1,.8],'heavy'),([0,.01,.09,.14],'stopped')]:
            self.assertEqual(self.simulate(speeds)['level'],level)
    def test_too_little(self):
        self.assertIsNone(self.simulate([]))
        self.assertIsNone(self.simulate([.7]))
        m=Movement()
        m.recent.append((0,list(enumerate([.2,.2,.2]))))
        self.assertIsNone(m.score())
    def test_tracker_and_freeze(self):
        tracker=Counter([.1,.5,.9,.5])
        m=Movement()
        frame=np.zeros((240,320,3),np.uint8)
        for j in range(58):
            frame[10:90]=255*(j%2)
            tracker.step(j/5,[(x,.52,.08,.1,1,.9) for x in [.3,.45,.66]])
            r=m.step(j/5,tracker,frame)
        self.assertEqual(r['level'],'stopped')
        for j in range(58,80):
            tracker.step(j/5,[(x,.52,.08,.1,1,.9) for x in [.3,.45,.66]])
            r=m.step(j/5,tracker,frame)
        self.assertIsNone(r)
    def test_outside_lane(self):
        m=Movement()
        frame=np.zeros((180,320,3),np.uint8)
        c=Counter([.2,.2,.8,.2])
        for j in range(55):
            frame.fill((j*8)%256)
            c.step(j/5,[(x,.85,.1,.1,1,.85) for x in [.3,.5,.7]])
            r=m.step(j/5,c,frame)
        self.assertIsNone(r)
    def drive(self,stationary,moving,seconds):
        tracker=Counter([.1,.5,.9,.5])
        m=Movement()
        frame=np.zeros((240,320,3),np.uint8)
        r=None
        for j in range(int(seconds*5)):
            frame[10:90]=255*(j%2)
            t=j/5
            cars=[(x,.52,.08,.1,1,.9) for x in stationary]
            # Moving cars cross the band at about one car length per second, entering again from the left.
            cars+=[(.15+((t*.1+k*.25)%.7),.47,.08,.1,1,.9) for k in range(moving)]
            tracker.step(t,cars)
            r=m.step(t,tracker,frame) or r
        return r
    def test_parked_car_left_out(self):
        # Two parked cars beside moving traffic read as heavy without this rule.
        r=self.drive([.3,.66],3,40)
        self.assertEqual(r['level'],'moving')
        self.assertEqual(r['parked'],2)
    def test_jam_still_counts(self):
        # Every vehicle stands still, so none of them is treated as parked.
        r=self.drive([.3,.45,.66],0,40)
        self.assertEqual(r['level'],'stopped')
        self.assertEqual(r['parked'],0)
    def test_short_stop_counts(self):
        # A queue shorter than PARKED_SECONDS beside moving traffic is still read as stopped vehicles.
        r=self.drive([.3,.66],3,15)
        self.assertEqual(r['parked'],0)
        self.assertEqual(r['level'],'heavy')
if __name__=='__main__':unittest.main()
