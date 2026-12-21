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

    def timeline(self,rate,level='moving',pause=None):
        tracker=Counter([.04,.5,.96,.5])
        motion=Movement()
        frame=np.zeros((96,128,3),np.uint8)
        positions=[.14,.29,.44,.59]
        results=[]
        for j in range(rate*16):
            now=j/rate
            frame.fill(j%2*64)
            waiting=pause and pause[0]<=now<pause[1]
            for i in range(4):
                if waiting or level=='stopped' or (level=='heavy' and i<2):continue
                positions[i]+=(.009 if level=='slow' else .021)/rate
            tracker.step(now,[(x,.5,.035,.07,1,.95) for x in positions])
            r=motion.step(now,tracker,frame)
            if r:results.append((now,r['level']))
        return results

    def test_first_reading_on_clear_tracks(self):
        for rate in (5,6,12):
            for level in ('moving','slow','heavy','stopped'):
                with self.subTest(rate=rate,level=level):
                    results=self.timeline(rate,level)
                    self.assertLessEqual(results[0][0],3)
                    self.assertEqual({v for _,v in results},{level})

    def test_queue_and_release(self):
        for rate in (5,6,12):
            results=self.timeline(rate,pause=(5,11))
            self.assertTrue(any(5<t<=8 and v in ('heavy','stopped') for t,v in results))
            self.assertTrue(any(8<=t<11 and v=='stopped' for t,v in results))
            self.assertTrue(any(11<t<=14 and v=='moving' for t,v in results))
            self.assertEqual(results[-1][1],'moving')

    def test_one_second_pause_is_not_a_queue(self):
        results=self.timeline(5,pause=(5,6))
        self.assertEqual({v for _,v in results},{'moving'})

    def test_sparse_traffic_keeps_longer_window(self):
        m=Movement()
        for i in range(51):
            # One passing vehicle at a time. No three tracks share a short window.
            m.recent.append((i/5,[(i//16,.85)]))
        r=m.score()
        self.assertEqual((r['level'],r['seconds']),('moving',10))
        for i in range(51,65):m.recent.append((i/5,[]))
        self.assertIsNone(m.score())

    def test_night_queue_needs_real_vehicle_evidence(self):
        import live
        from traffic import Detections
        for kind,bike,propagated,expected in [(0,False,False,None),(0,True,False,'stopped'),
                                               (1,False,True,None),(1,False,False,'stopped')]:
            motion=Movement(night=True)
            gate=Counter([.05,.5,.95,.5])
            frame=np.zeros((96,128,3),np.uint8)
            for i in range(30):
                frame[:12]=255*(i%2)
                hits=Detections()
                hits.extend((x+(.004 if i%2 else -.004),.5,.06,.1,kind,.85) for x in (.3,.5,.7))
                if bike:hits.bikes.update(range(3))
                gate.step(i/5,live.FlowHits(hits) if propagated and i else hits)
                result=motion.step(i/5,gate,frame)
            self.assertEqual(result and result['level'],expected)

    def test_night_faint_motion_requires_confirmation(self):
        from traffic import Detections
        for moving,expected in [(False,None),(True,'moving')]:
            motion=Movement(night=True)
            gate=Counter([.05,.5,.95,.5])
            frame=np.zeros((96,128,3),np.uint8)
            for i in range(25):
                frame[:12]=255*(i%2)
                hits=Detections()
                hits.extend((x+(.01*i if moving else 0),.5,.05,.1,0,.17) for x in (.2,.4,.6))
                hits.bikes.update(range(3))
                gate.step(i/5,hits)
                result=motion.step(i/5,gate,frame)
            self.assertEqual(result and result['level'],expected)

    def test_gap_discards_previous_motion(self):
        tracker=Counter([.1,.5,.9,.5])
        motion=Movement()
        frame=np.zeros((96,128,3),np.uint8)
        for i in range(19):
            frame.fill(i%2*64)
            now=i/5 if i<18 else 6.
            tracker.step(now,[(x,.5,.08,.1,1,.9) for x in (.3,.45,.66)])
            result=motion.step(now,tracker,frame)
            if i==17:self.assertEqual(result['level'],'stopped')
        self.assertIsNone(result)
        self.assertEqual(len(motion.recent),1)

if __name__=='__main__':unittest.main()
