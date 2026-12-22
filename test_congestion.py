"""Checks for camera-relative movement and queue classification."""
import unittest
import numpy as np
from congestion import Movement,MAX_SPOTS,CONFIRM,QUIET_CONFIRM,MISSES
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
        # Cars that stand for less than PARKED_SECONDS beside moving traffic still count, but more cars pass than wait.
        r=self.drive([.3,.66],3,15)
        self.assertEqual(r['parked'],0)
        self.assertEqual(r['level'],'slow')

    def by_vehicle(self,level,waiting,cars=0,bikes=0,stopped=60,parked=0,same_place=False):
        """Correct a 12 s visit in which every waiting vehicle is in view throughout and each passing one for 2 s."""
        m=Movement()
        still=range(waiting+parked)
        for u in still:m.boxes[u]=[0,(),[.5 if same_place else .1+.1*u,.5,.08,.1],12]
        go=range(100,100+cars+bikes)
        m.motorbikes={u for u in go if u>=100+cars}
        for n in range(61):
            m.recent.append((n/5,[(u,.05) for u in still]+[(u,2.) for k,u in enumerate(go) if k%5==n//12]))
        return m.by_vehicle(dict(level=level,stopped=stopped),set(range(waiting,waiting+parked)))['level']
    def test_parked_cars_beside_flowing_traffic_are_not_a_queue(self):
        for level in ('heavy','stopped'):
            # A queue at a red light can look like this too, so it drops one level and never to moving.
            for waiting,cars in ((2,6),(3,5),(2,20)):self.assertEqual(self.by_vehicle(level,waiting,cars),'slow')
            self.assertEqual(self.by_vehicle(level,waiting=3,cars=3),level)
        self.assertEqual(self.by_vehicle('slow',waiting=1,cars=8),'moving')
        self.assertEqual(self.by_vehicle('slow',waiting=1,cars=2),'slow')
    def test_motorbikes_filtering_past_a_jam(self):
        # Camera 217: a full jam where two cars and three motorbikes got past four standing cars.
        self.assertEqual(self.by_vehicle('stopped',waiting=4,cars=2,bikes=3),'stopped')
        self.assertEqual(self.by_vehicle('heavy',waiting=4,cars=1,bikes=10),'heavy')
        self.assertEqual(self.by_vehicle('stopped',waiting=4,cars=5),'slow')
    def test_standing_row_counts_as_heavy(self):
        self.assertEqual(self.by_vehicle('slow',waiting=4),'heavy')
        self.assertEqual(self.by_vehicle('slow',waiting=3),'slow')
        self.assertEqual(self.by_vehicle('slow',waiting=4,cars=2),'slow')
        self.assertEqual(self.by_vehicle('slow',waiting=4,stopped=30),'slow')
        # Parked vehicles, and one vehicle found again as new tracks, do not make a row.
        self.assertEqual(self.by_vehicle('slow',waiting=1,parked=4),'slow')
        self.assertEqual(self.by_vehicle('slow',waiting=5,same_place=True),'slow')
    def test_motorbikes_are_told_apart_and_forgotten(self):
        m=Movement()
        tracker=Counter([.1,.5,.9,.5])
        frame=np.zeros((240,320,3),np.uint8)
        for j in range(60):
            frame[10:90]=255*(j%2)
            tracker.step(j/5,[(.3,.52,.08,.1,1,.9),(.5,.52,.05,.1,0,.9),(.7,.52,.08,.1,2,.9)])
            m.step(j/5,tracker,frame)
        self.assertEqual(m.motorbikes,{next(a['_motion'][0] for a in tracker.tracks if a['k']==0)})
        for j in range(60,160):
            frame[10:90]=255*(j%2)
            tracker.step(j/5,[(x,.52,.08,.1,1,.9) for x in (.2,.4,.8)])
            m.step(j/5,tracker,frame)
        self.assertEqual(m.motorbikes,set())

    def visit(self,still,moving,spots,seconds=12,shake=0,hidden=(),jumps=(),creep=0,lane=.47,sure=.9):
        """One 12 s camera turn. `still` holds (x,seconds) cars that stand at x for that long, then drive off."""
        tracker=Counter([.1,.5,.9,.5])
        m=Movement(spots=spots)
        frame=np.zeros((240,320,3),np.uint8)
        rows=[]
        for j in range(int(seconds*5)):
            frame[10:90]=255*(j%2)
            t=j/5
            cars=[(x+max(0,t-stay)*.1+creep*t+shake*(j%3==0)+.0198*(j in jumps),.52,.08,.1,1,sure) for x,stay in still if not (hidden and hidden[0]<=t<hidden[1])]
            cars+=[(.15+((t*.1+k*.25)%.7),lane,.08,.1,1,.9) for k in range(moving)]
            tracker.step(t,cars)
            r=m.step(t,tracker,frame)
            if r:rows.append(r)
        return rows
    carts=[(.3,99),(.66,99)]
    def remembered(self,cars=None):
        """Memory after the two visits it takes to confirm a spot."""
        spots=[]
        for _ in range(2):self.visit(cars or self.carts,3,spots)
        return spots
    def test_parked_cars_left_out_from_third_visit(self):
        spots=[]
        # One visit cannot tell a cart from a queue, so the first two still read the two cars as slow traffic.
        for _ in range(2):
            self.assertEqual(self.visit(self.carts,3,spots)[-1]['level'],'slow')
        for _ in range(2):
            later=self.visit(self.carts,3,spots)
            self.assertEqual({r['level'] for r in later},{'moving'})
            self.assertEqual((later[-1]['parked'],len(spots)),(2,2))
    def test_cart_box_jitter_on_remembered_spot(self):
        # A box that jumps every third frame reads as a speed above STILL; its median does not move.
        for shake in (.01,.012):
            with self.subTest(shake):
                later=self.visit(self.carts,3,self.remembered(),shake=shake)
                self.assertEqual({r['level'] for r in later},{'moving'})
                self.assertEqual(later[-1]['parked'],2)
    def test_cart_with_shaky_frames_stays_left_out(self):
        spots=self.remembered()
        # A frame or two where the box jumps a quarter of its width reads as fast, but the cart has not left.
        for jumps in ((30,),(20,45)):
            with self.subTest(jumps):
                later=self.visit(self.carts,3,spots,jumps=jumps)
                self.assertEqual({r['level'] for r in later},{'moving'})
                self.assertEqual((later[-1]['parked'],len(spots)),(2,2))
    def test_creeping_queue_is_not_remembered(self):
        spots=[]
        # Two queued cars roll forward a tenth of their width each second, slow enough to read as stopped.
        r=self.visit(self.carts,3,spots,creep=.008)[-1]
        self.assertEqual((r['level'],r['parked']),('slow',0))
        self.assertEqual(spots,[])
    def test_cart_the_detector_loses(self):
        # Lost for the end of a visit: what was seen of it earlier must not count either.
        later=self.visit(self.carts,3,self.remembered(),hidden=(8,12))
        self.assertEqual({r['level'] for r in later},{'moving'})
        # Lost in the middle, so it returns as a new track: it is still remembered.
        spots=[]
        self.visit(self.carts,3,spots,hidden=(5,7))
        self.assertEqual(len(spots),2)
        # Missed for two frames late in a visit, so the same track returns: what was seen before still counts.
        spots=[]
        self.visit(self.carts,3,spots,hidden=(9,9.4))
        self.assertEqual(len(spots),2)
    def test_cart_that_leaves_is_forgotten(self):
        spots=self.remembered()
        for _ in range(MISSES):
            self.visit([],3,spots)
            self.assertEqual(len(spots),2)
        self.visit([],3,spots)
        self.assertEqual(spots,[])
        # Two stopped cars on the old spots count again.
        r=self.visit(self.carts,3,spots)[-1]
        self.assertEqual((r['level'],r['parked']),('slow',0))
    def test_cart_the_detector_misses_for_whole_visits(self):
        spots=self.remembered()
        for _ in range(2):
            for _ in range(MISSES):self.visit([],3,spots)
            later=self.visit(self.carts,3,spots)
            self.assertEqual(({r['level'] for r in later},later[-1]['parked']),({'moving'},2))
        # One missed visit does not restart a spot that is still being confirmed.
        spots=[]
        for cars in (self.carts,[],self.carts):self.visit(cars,3,spots)
        self.assertEqual(self.visit(self.carts,3,spots)[-1]['parked'],2)
    def test_spot_that_vehicles_drive_over_is_a_lane(self):
        # The queue of two red lights is gone and traffic drives over the places where it stood.
        for speedup in (1,3):
            with self.subTest(speedup):
                spots=self.remembered()
                tracker=Counter([.1,.5,.9,.5])
                m=Movement(spots=spots)
                frame=np.zeros((240,320,3),np.uint8)
                for j in range(60):
                    frame[10:90]=255*(j%2)
                    tracker.step(j/5,[(.15+j/5*.1*speedup%.7,.52,.08,.1,1,.9)])
                    m.step(j/5,tracker,frame)
                self.visit([],0,spots)
                self.assertEqual(spots,[])
        # Traffic that passes in front of carts that are still there does not free their places.
        spots=self.remembered()
        for _ in range(3):self.visit(self.carts,3,spots,lane=.505)
        self.assertEqual([s[6] for s in spots],[0,0])
        # Traffic in the next lane says nothing about the cart's place.
        spots=self.remembered()
        self.visit([],3,spots,lane=.47)
        self.assertEqual(len(spots),2)
    def test_cart_the_detector_is_unsure_about(self):
        # Too faint to count as traffic, but it stands there all the same.
        spots=[]
        for _ in range(2):self.visit(self.carts,3,spots,sure=.2)
        self.assertEqual(len(spots),2)
        self.assertEqual(self.visit(self.carts,3,spots)[-1]['parked'],2)
    def test_small_box_matches_within_detector_precision(self):
        spot=[[.7,.3,.05,.05,2,2,0]]
        self.assertTrue(Movement.near(spot,(.7075,.3,.05,.05)))
        self.assertTrue(Movement.near(spot,(.7,.3,.066,.05)))
        self.assertFalse(Movement.near(spot,(.712,.3,.05,.05)))
        # A large box keeps the relative limit, which tells queued cars apart.
        self.assertFalse(Movement.near([[.5,.5,.2,.2,2,2,0]],(.523,.5,.2,.2)))
    def test_cart_is_remembered_through_a_jam(self):
        spots=self.remembered()
        r=self.visit([(.3,99),(.45,99),(.66,99)],0,spots)[-1]
        self.assertEqual((r['level'],r['parked']),('stopped',0))
        self.assertEqual(self.visit(self.carts,3,spots)[-1]['level'],'moving')
    def test_sparse_traffic_does_not_make_carts_a_queue(self):
        # One car goes by: too little to judge the road, but the two carts must not read as stopped.
        rows=self.visit(self.carts,1,self.remembered())
        self.assertFalse([r for r in rows if r['level'] in ('heavy','stopped')])
    def test_memory_survives_a_turn_without_video(self):
        spots=[[.3,.52,.08,.1,2,2,0]]
        Movement(spots=spots)
        self.assertEqual(len(spots),1)
    def test_memory_is_bounded(self):
        spots=self.remembered([(.12+n*.075,99) for n in range(10)])
        self.assertEqual(len(spots),MAX_SPOTS)
    def test_jam_in_two_visits(self):
        spots=[]
        for _ in range(2):
            r=self.visit([(.3,99),(.45,99),(.66,99)],0,spots)[-1]
            self.assertEqual((r['level'],r['parked']),('stopped',0))
        self.assertFalse([s for s in spots if s[4]>=CONFIRM or s[5]>=QUIET_CONFIRM])
    def test_still_objects_on_an_empty_road(self):
        # Parked cars and a road sign read as a truck, with nothing driving past to show they are not a queue.
        scene=[(.3,99),(.45,99),(.66,99)]
        spots=[]
        for _ in range(QUIET_CONFIRM):
            self.assertEqual(self.visit(scene,0,spots)[-1]['level'],'stopped')
        for _ in range(2):self.assertEqual(self.visit(scene,0,spots),[])
        # Real traffic beside them is still read, and so is a real queue.
        self.assertEqual(self.visit(scene,3,spots)[-1]['level'],'moving')
        queue=scene+[(.2,99),(.55,99),(.77,99)]
        r=self.visit(queue,0,spots)[-1]
        self.assertEqual((r['level'],r['parked']),('stopped',3))
    def test_queue_at_a_red_light_never_becomes_parked(self):
        # Every visit meets a red light with nothing moving, and other cars wait at other places.
        spots=[]
        for n in range(3*QUIET_CONFIRM):
            shift=(0,.02,-.02)[n%3]
            r=self.visit([(x+shift,99) for x in (.3,.45,.66)],0,spots)[-1]
            self.assertEqual((r['level'],r['parked']),('stopped',0))
    def test_quiet_count_restarts_after_two_visits_without_the_car(self):
        scene=[(.3,99),(.45,99),(.66,99)]
        spots=[]
        for _ in range(QUIET_CONFIRM-1):self.visit(scene,0,spots)
        for _ in range(2):self.visit([],3,spots)
        self.assertEqual(spots,[])
        for _ in range(QUIET_CONFIRM):self.assertEqual(self.visit(scene,0,spots)[-1]['level'],'stopped')
    def test_one_visit_counts_once(self):
        spots=[]
        self.visit(self.carts,3,spots,seconds=17)
        self.assertEqual([s[4:] for s in spots],[[1,1,0]]*2)
    def test_different_queue_at_the_same_light(self):
        # A red light longer than a visit beside a moving lane, with other cars waiting each time.
        first=[.3,.45,.66]
        for name,second,third in [('same positions',first,None),
                ('shifted .02',[.32,.47,.64],[.28,.43,.68]),
                ('shifted .035',[.335,.485,.625],[.265,.415,.695])]:
            with self.subTest(name):
                spots=[]
                for cars in (first,second,third):
                    if cars is None:continue
                    r=self.visit([(x,99) for x in cars],3,spots)[-1]
                    self.assertEqual((r['level'],r['parked']),('slow',0))
    def test_cart_with_real_queue_behind(self):
        spots=[]
        # The cart at .3 never moves. The queue at .5 and .66 clears after 6 s.
        scene=[(.3,99),(.5,6),(.66,6)]
        for _ in range(2):self.visit(scene,3,spots)
        self.assertEqual(len(spots),1)
        rows=self.visit(scene,3,spots)
        self.assertTrue(any(r['level']=='heavy' and r['parked']==1 for r in rows))
    def test_queue_front_car_on_remembered_spot(self):
        queue=[(.3,99),(.45,99),(.66,99)]
        pair=[(.5,99),(.66,99)]
        # One visit of a car at .66 is not enough to leave the next queue's front car out.
        spots=[]
        self.visit([(.66,99)],3,spots)
        r=self.visit(pair,3,spots)[-1]
        self.assertEqual((r['level'],r['parked']),('slow',0))
        # Two visits are: three cars still read slow without the front one.
        r=self.visit(queue,3,self.remembered([(.66,99)]))[-1]
        self.assertEqual((r['level'],r['parked']),('slow',1))
        # shortcut: two cars do not, and read moving. Needs the same spot and size three visits running.
        r=self.visit(pair,3,self.remembered([(.66,99)]))[-1]
        self.assertEqual((r['level'],r['parked']),('moving',1))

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
            self.assertTrue(any(5<t<8 and v in ('heavy','stopped') for t,v in results))
            self.assertTrue(all(v=='heavy' for t,v in results if 10<=t<=12))
            # Six stopped seconds of sixteen are not a jam.
            self.assertEqual(results[-1][1],'moving')

    def test_last_seconds_do_not_decide_the_visit(self):
        # The light turns red for the last 3 s of a turn that flowed until then, or green after a long queue.
        for rate in (5,6,12):
            self.assertEqual({v for t,v in self.timeline(rate,pause=(13,99)) if t>=8},{'moving'})
            self.assertIn(self.timeline(rate,pause=(0,13))[-1][1],('heavy','stopped'))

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
