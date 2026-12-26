"""Offline checks for the local camera scheduler, freshness, limits and pause."""
import asyncio,threading,unittest,time
import live,traffic as t

class AllFeeds(unittest.TestCase):
    def test_views_without_a_road_are_never_scheduled(self):
        parks=[i for i,c in enumerate(t.CAM) if c.get('skip')]
        # 4 and 5 show a driveway and building steps, 39 a market alley, 92 and 151 parking lots, and a leaf covers 247. The rest are parks.
        self.assertEqual(parks,[4,5,39,92,151,247,303,*range(369,398),*range(413,436)])
        self.assertFalse(set(parks)&set(live.direct(t.CAM)))
        self.assertFalse(set(parks)&set(t.direct_ids))
        # Jalan Tamansari, Taman Pramuka and Taman Sumbersari show roads: their cameras stay (303 is a dead feed).
        self.assertTrue(set(range(301,303))|set(range(304,313))<=set(live.direct(t.CAM)))
        self.assertEqual(live.direct([{},{'skip':True},{'external':True},{}]),[0,3])

    def test_saved_park_readings_do_not_return(self):
        import json,tempfile
        from pathlib import Path
        old,saved=t.history,dict(t.state)
        with tempfile.TemporaryDirectory() as d:
            t.history=Path(d)/'x.sqlite'
            t.init()
            park,street=369,304
            with t.db() as con:
                for i in (park,street):
                    con.execute("INSERT INTO counts VALUES ('2026-12-18T08:00:00+07:00',?,'server',60,'null',0,1,0,0,0,0,0,0)",(i,))
                con.execute('INSERT INTO latest VALUES (?,?)',(t.CAM[park]['id'],json.dumps(dict(status='recent',sourceTime=time.time(),windowCounts=[1]*8))))
            t.state.clear()
            try:
                t.init()
                self.assertNotIn(park,t.state)
                self.assertIn(street,t.state)
            finally:
                t.history=old;t.state.clear();t.state.update(saved)

    def test_default_coverage(self):
        self.assertEqual(len(live.direct(t.CAM)),447)
        self.assertGreater(live.capacity(506),1)
        self.assertEqual(live.capacity(506,0),0)
        self.assertEqual(live.capacity(506,505),505)
        # Slots follow measured CPU cost per real-time feed, within memory and the download cap.
        self.assertEqual(live.capacity(506,cores=4,available=16*1024**3),13)
        self.assertEqual(live.capacity(506,cores=8,available=16*1024**3),live.MAX_SLOTS)
        self.assertEqual(live.capacity(506,cores=8,available=600*1024**2),6)
        self.assertEqual(live.capacity(506,cores=1,available=0),2)
        self.assertEqual(live.capacity(3,cores=8,available=16*1024**3),3)
    def test_age_and_counts(self):
        data={
            0:dict(status='tracking',sourceTime=105,counts=[0]*8,road={'observed':104}),
            1:dict(status='sampled',counts=[4]*8),
            2:dict(status='sampling',sourceTime=125,counts=None,profile='learning'),
            3:dict(status='recent',sourceTime=112,counts=[2]*8),
            4:dict(status='sampling',sourceTime=92,counts=[4]*8),
            5:dict(status='unavailable',counts=[2]*8)}
        out=live.clean(data,150)
        self.assertTrue(out[0]['road']['held'] and 1 not in out and 'counts' not in out[5])
        self.assertEqual(out[4]['status'],'delayed')
        held=live.clean(data,200)[3]
        self.assertEqual((held['status'],held['age'],held['counts']),('held',88,[2]*8))
        self.assertEqual(live.clean(data,112+live.HOLD+1)[3]['status'],'queued')
        info=live.coverage(out,506,4)
        self.assertEqual((info['counting'],info['freshCounts'],info['learning'],info['offline']),(1,2,1,1))
        self.assertEqual(live.coverage(live.clean(data,200),506,4)['freshCounts'],0)
    def test_interframe(self):
        import numpy as np
        frame=np.zeros((288,384),np.uint8)
        frame[110:178,148:236]=np.random.default_rng(42).integers(0,256,(68,88),dtype=np.uint8)
        hits=[(.5,.5,.25,.25,0,.8)]
        moved=live.Interframe.follow(frame,np.roll(frame,3,axis=1),hits)
        self.assertEqual(len(moved),1)
        self.assertAlmostEqual(moved[0][0],.5+3/384,places=4)
        self.assertEqual(moved[0][4],0)
        self.assertEqual(live.Interframe.follow(frame,np.zeros_like(frame),hits),[])
        tracker=live.Interframe()
        calls=[]
        def model(image):
            calls.append(1)
            return hits
        for _ in range(11):
            tracker.step(model,None,np.repeat(frame[:,:,None],3,axis=2),5,False)
            self.assertTrue(3<=tracker.stride<=5)
        self.assertTrue(3<=len(calls)<=4)
    def test_rolling(self):
        w=live.Window()
        for i in range(80):
            seconds,v=w.sample(500+i,[i+1]+[0]*7,1)
        self.assertEqual((seconds,v[0]),(45,45))
        self.assertEqual(w.sample(660,[80]+[0]*7,1),(1,[0]*8))
    def test_all_feeds_scheduled(self):
        active=set();seen=set();held=[];peak=[]
        lock=threading.Lock()
        def frames(i,mode,model,wanted):
            with lock:
                if i in active:held.append(i)
                active.add(i);seen.add(i)
                peak.append(len(active))
            time.sleep(.002)
            with lock:active.remove(i)
            yield 3
        env={**vars(t),'rotating':True,'active':lambda:True,'segments':frames,'state':{},'assignments':{}}
        pool=live.CameraPool(env,4)
        pool.turn_seconds=0
        async def scenario():
            top=asyncio.create_task(pool.run())
            for n in range(200):
                await asyncio.sleep(.01)
                if len(seen)==len(t.direct_ids):break
            self.assertEqual(len(pool.jobs),4)
            self.assertEqual(seen,set(t.direct_ids))
            self.assertEqual(max(peak),4)
            self.assertFalse(held)
            pool.stop.set()
            top.cancel()
            await asyncio.gather(top,return_exceptions=True)
        try:asyncio.run(scenario())
        finally:pool.workers.shutdown()
    def test_ring_visits_every_feed_once_per_pass(self):
        visits={};turn={};lock=threading.Lock();offline={3,17,250}
        def frames(i,mode,model,wanted):
            # The pool resumes the same stream on the next pass.
            while wanted():
                with lock:visits.setdefault(turn[i],[]).append(i)
                if i in offline:raise ValueError('Offline test stream')
                yield .001
        env={**vars(t),'rotating':True,'active':lambda:True,'segments':frames,'state':{},'assignments':{}}
        pool=live.CameraPool(env,4)
        pool.turn_seconds=0
        # Tag the assignment before the four workers can start out of order.
        take=pool.rotation.take
        def record(ready):
            i=take(ready)
            if i is not None:turn[i]=pool.rotation.passes
            return i
        pool.rotation.take=record
        async def scenario():
            top=asyncio.create_task(pool.run())
            for n in range(600):
                await asyncio.sleep(.01)
                if pool.rotation.passes>=3:break
            pool.stop.set()
            top.cancel()
            await asyncio.gather(top,return_exceptions=True)
        try:asyncio.run(scenario())
        finally:pool.workers.shutdown()
        self.assertGreaterEqual(pool.rotation.passes,3)
        # The first failure earns a retry in pass two. Pass three drains any pending visits.
        for p in range(2):
            self.assertCountEqual(visits[p],t.direct_ids)
    def test_offline_feeds_rest_by_passes(self):
        clock=[0.]
        r=live.Rotation(range(6),clock=lambda:clock[0])
        down={2}
        log={i:[] for i in range(6)}
        for _ in range(40):
            start=r.passes
            while r.passes==start:
                i=r.take(lambda i:True)
                if i is None:break
                log[i].append(r.passes)
                clock[0]+=1
                r.done(i,i not in down)
            if r.passes==20:down.clear()
        for i in (0,1,3,4,5):self.assertEqual(log[i],list(range(len(log[i]))))
        tries=log[2]
        gaps=[b-a for a,b in zip(tries,tries[1:])]
        self.assertEqual(gaps[:4],[1,2,4,8])
        self.assertTrue(all(g<=live.Rotation.PROBE for g in gaps))
        self.assertEqual(tries[-3:],[37,38,39])
        info=r.report()
        self.assertEqual((info['ring'],info['resting'],info['unvisited']),(6,0,0))
        self.assertEqual(info['lastPassSeconds'],6)
    def test_rotation_waits_for_busy_and_delayed_feeds(self):
        clock=[0.]
        r=live.Rotation([0,1,2],clock=lambda:clock[0])
        self.assertEqual(r.take(lambda i:i!=0),1)
        self.assertEqual(r.take(lambda i:True),2)
        self.assertEqual((r.take(lambda i:True),r.passes),(0,1))
        self.assertIsNone(r.take(lambda i:True))
        r.done(0,True,5)
        self.assertIsNone(r.take(lambda i:True))
        clock[0]=6
        self.assertEqual(r.take(lambda i:True),0)
    def visits(self,jams,n=400,size=40,step=20):
        """Run one slot on a fake clock. jams maps a camera to its level; returns (camera, time, pass, extra) per turn."""
        clock=[0.]
        r=live.Rotation(range(size),clock=lambda:clock[0]);log=[]
        for _ in range(n):
            i=r.take(lambda i:True)
            log.append((i,clock[0],r.passes,i in r.extra))
            clock[0]+=step
            r.done(i,True,0,jams.get(i,0))
        return r,log
    def test_congested_roads_come_back_sooner(self):
        r,log=self.visits({5:1,20:2})
        gap=lambda i:max(b-a for a,b in zip(*(lambda t:(t[2:],t[3:]))([t for k,t,*_ in log if k==i])))
        self.assertLess(gap(20),gap(7)/2)
        self.assertLess(gap(5),gap(7)/2)
        self.assertGreaterEqual(min(b-a for a,b in zip(*(lambda t:(t,t[1:]))([t for k,t,*_ in log if k==20]))),live.Rotation.AGAIN)
        self.assertEqual(r.report()['congested'],2)
        # Without congestion the ring is unchanged.
        self.assertEqual([k for k,*_ in self.visits({})[1][:80]],list(range(40))*2)
    def test_congestion_never_starves_quiet_roads(self):
        for jams in ({i:2 for i in range(8)},{i:1+i%2 for i in range(30)},{i:2 for i in range(40)}):
            r,log=self.visits(jams)
            for p in range(1,r.passes):
                turn=[k for k,_,q,_ in log if q==p]
                self.assertEqual(set(turn),set(range(40)))
                self.assertLessEqual(len(turn),40*4/3+1)
                # Only one visit per pass goes to the daily ranking.
                self.assertEqual(sorted(k for k,_,q,extra in log if q==p and not extra),list(range(40)))
    def test_cleared_or_failed_road_loses_its_extra_turns(self):
        clock=[0.]
        r=live.Rotation(range(3),clock=lambda:clock[0])
        for ok,jam in ((True,0),(False,2)):
            r.done(1,True,0,2);self.assertEqual(r.jams,{1:2})
            r.done(1,ok,0,jam);self.assertEqual(r.jams,{})
    def test_only_a_recent_congested_level_earns_extra_turns(self):
        road=lambda level,age:dict(road=dict(level=level,observed=1000-age))
        self.assertEqual([live.jam(road(l,10),1000) for l in ('moving','slow','heavy','stopped')],[0,1,2,2])
        self.assertEqual(live.jam(road('stopped',live.Rotation.JAM_AGE+1),1000),0)
        self.assertEqual([live.jam(x,1000) for x in (None,{},{'road':None})],[0,0,0])
    def test_held_reading_until_next_turn(self):
        data={
            0:dict(status='recent',sourceTime=100,windowSeconds=14,windowCounts=[3]*8,road={'observed':100}),
            1:dict(status='recent',sourceTime=100,windowSeconds=14,windowCounts=None,profile='learning'),
            2:dict(status='unavailable',message='HTTP 404')}
        out=live.clean(data,700)
        self.assertEqual(out[0],dict(status='held',sourceTime=100,age=600,seconds=14,counts=[3]*8,road={'observed':100,'held':True,'age':600}))
        self.assertEqual(out[1]['status'],'queued')
        self.assertEqual(out[2]['status'],'unavailable')
        info=live.coverage(out,506,4)
        self.assertEqual((info['held'],info['freshCounts'],info['measured'],info['offline']),(1,0,1,1))
        # A new turn leaves the held reading in place until its own video arrives.
        env={**vars(t),'rotating':True,'active':lambda:True,'segments':None,'state':{0:dict(data[0],sourceTime=time.time()-600)},'assignments':{}}
        seen=[]
        def frames(i,mode,model,wanted):
            seen.append(env['state'][i]['status'])
            yield .001
        env['segments']=frames
        pool=live.CameraPool(env,1)
        pool.step(0,None)
        self.assertEqual(seen,['recent'])
        pool.workers.shutdown()
    def test_congestion_held_between_turns(self):
        jam={'level':'heavy','observed':100,'seconds':12,'tracks':5}
        self.assertEqual(live.carry_road({'status':'recent','road':jam},700),jam)
        self.assertIsNone(live.carry_road({'status':'recent','road':jam},100+live.HOLD+1))
        self.assertIsNone(live.carry_road({'status':'unavailable','road':jam},700))
        self.assertIsNone(live.carry_road(None,700))
        # A fresh count with the last turn's congestion keeps the estimate, marked with its age.
        out=live.clean({0:dict(status='sampling',sourceTime=695,windowSeconds=4,windowCounts=[1]*8,road=jam)},700)
        self.assertEqual(out[0]['road'],{**jam,'held':True,'age':600})
        out=live.clean({0:dict(status='sampling',sourceTime=699,windowSeconds=9,windowCounts=[1]*8,road={**jam,'observed':698})},700)
        self.assertNotIn('held',out[0]['road'])
        info=live.coverage(live.clean({0:dict(status='recent',sourceTime=100,windowSeconds=14,windowCounts=[1]*8,road=jam)},700),506,4)
        self.assertEqual((info['freshRoads'],info['heldRoads']),(0,1))
        self.assertIsNone(live.clean({0:dict(status='recent',sourceTime=100,windowSeconds=14,windowCounts=[1]*8,road=jam)},100+live.HOLD+1)[0].get('road'))
    def test_turn_gathers_enough_video_for_a_rate(self):
        segments=[]
        env={**vars(t),'rotating':True,'active':lambda:True,'state':{},'assignments':{}}
        def frames(i,mode,model,wanted):
            seconds=0
            while True:
                seconds+=4
                segments.append(i)
                env['state'][i]=dict(status='sampling',sourceTime=time.time(),windowSeconds=seconds,windowCounts=[1]*8)
                yield .001
        env['segments']=frames
        pool=live.CameraPool(env,1)
        pool.rotation=live.Rotation([5,6])
        async def scenario():
            top=asyncio.create_task(pool.run())
            for n in range(200):
                await asyncio.sleep(.01)
                if pool.rotation.passes>=1 and len(segments)>=6:break
            pool.stop.set()
            top.cancel()
            await asyncio.gather(top,return_exceptions=True)
        try:asyncio.run(scenario())
        finally:pool.workers.shutdown()
        self.assertEqual(segments[:6],[5,5,5,6,6,6])
        self.assertEqual(env['state'][5]['status'],'recent')
    def test_offline_marker_during_retry(self):
        state={0:dict(status='unavailable')}
        def retry(i,*args):
            self.assertEqual(state[i]['status'],'unavailable')
            raise ValueError('Stale source')
        env={**vars(t),'rotating':True,'active':lambda:True,'segments':retry,'state':state,'assignments':{}}
        pool=live.CameraPool(env,1)
        self.addCleanup(pool.workers.shutdown)
        with self.assertRaises(ValueError):pool.step(0,None)
        self.assertEqual(state[0]['status'],'unavailable')
        def recovered(i,*args):
            self.assertEqual(state[i]['status'],'unavailable')
            state[i]=dict(status='sampling',sourceTime=time.time(),counts=[0]*8)
            yield 0
        env['segments']=recovered
        pool.step(0,None)
        self.assertEqual(state[0]['status'],'recent')

    def test_error_isolation(self):
        def fail(*args):raise ValueError('Offline test stream')
        env={**vars(t),'rotating':True,'active':lambda:True,'segments':fail,'state':{},'assignments':{}}
        pool=live.CameraPool(env,2)
        with self.assertRaises(ValueError):pool.step(0,None)
        self.assertFalse(env['assignments'])
        self.assertEqual(env['state'][0]['status'],'unavailable')
        self.assertTrue(pool.enabled(68))
        env['rotating']=False
        self.assertEqual(pool.step(0,None),(0,None))
        pool.workers.shutdown()
if __name__=='__main__':unittest.main()
