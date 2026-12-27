"""Ring-scheduled background camera slots and live-only coverage stats."""
from collections import deque
import asyncio
import concurrent.futures
import os
import random
import threading
import time
from pathlib import Path

FRESH=45
# A background turn keeps a feed until this much video is analyzed, the minimum the map needs for a rate.
TURN_SECONDS=12
# Upper bound on one turn's wall time, so a slow feed cannot hold a slot.
TURN_LIMIT=60
# Between turns a feed keeps showing its last reading, marked as held, for up to this long.
HOLD=3600

def direct(cams):
    # "skip" marks a camera that does not show a street (parks, a parking lot, a driveway). Its position stays in cameras.json so every other index keeps its meaning.
    return [i for i,c in enumerate(cams) if not c.get('external') and not c.get('skip')]

# Each slot follows one feed in real time. Measured with slot_bench.py on 720p 25 fps H.264 with
# detection on every third sampled frame: 0.11 to 0.14 of a core and 45 to 75 MB per feed. The
# budget keeps some headroom. Half the cores are left for the rest of the computer, and MAX_SLOTS
# bounds how many feeds download at once.
SLOT_CPU=.15
CPU_SHARE=.5
SLOT_MEMORY=90*1024**2
MAX_SLOTS=16

def small_memory():
    """Account for both guest RAM and a smaller Linux container limit."""
    limits=[]
    try:
        limits.append(os.sysconf('SC_PAGE_SIZE')*os.sysconf('SC_PHYS_PAGES'))
    except (AttributeError,ValueError,OSError):
        pass
    for name in ('/sys/fs/cgroup/memory.max','/sys/fs/cgroup/memory/memory.limit_in_bytes'):
        try:
            limits.append(int(Path(name).read_text()))
        except (OSError,ValueError):
            pass
    return any(0<n<=2*1024**3 for n in limits)


def capacity(count,workers=None,cores=None,available=None,small=False):
    if count==0:return 0
    if workers is not None:return max(0,min(count,workers))
    if small:return 1
    cores=cores or os.cpu_count() or 2
    limit=MAX_SLOTS
    if available is None:
        try:
            import psutil
            available=psutil.virtual_memory().available
        except (ImportError,RuntimeError,OSError):pass
    if available is not None:limit=min(limit,available//SLOT_MEMORY)
    return min(count,max(2,min(int(cores*CPU_SHARE/SLOT_CPU),limit)))

def fresh(row,now):
    ts=row.get('sourceTime')
    if ts is None:return False
    return -10<=now-ts<=FRESH

def holdable(row,now):
    """A finished turn's reading that can stand in for the feed until its next turn."""
    ts=row.get('sourceTime')
    if ts is None or row.get('status') not in ('recent','sampling','held'):return False
    if row.get('windowCounts',row.get('counts')) is None:
        # Keep the reason for one map interval, without making this a measured volume.
        return row.get('zeroReason') in ('quality','motion') and -10<=now-ts<=900
    return -10<=now-ts<=HOLD

def jam(row,now):
    """Revisit strong motion evidence sooner. Volume alone never earns a priority turn."""
    road=(row or {}).get('road')
    if not road or not -10<=now-road.get('observed',-1e18)<=Rotation.JAM_AGE:return 0
    if road.get('quality',100)<45:return 0
    if road.get('usual') and road.get('level') in ('heavy','stopped'):return 3
    return {'slow':1,'heavy':2,'stopped':2}.get(road.get('level'),0)

def carry_road(old,now):
    """The previous congestion estimate, kept until this camera's video gives a new one."""
    road=(old or {}).get('road')
    if not road or old.get('status') in ('unavailable','delayed'):return None
    return road if -10<=now-road.get('observed',-1e18)<=HOLD else None

class Window:
    """Frame deltas by video time, independent of a channel's lifetime tally."""
    def __init__(self,before=None):
        self.before=list(before or [0]*8)
        self.points=deque()
        self.seconds=0.
        self.counts=[0]*8
        self.last=None
    def sample(self,at,counts,step):
        delta=[v-u for v,u in zip(counts,self.before)]
        self.before=list(counts)
        # Camera timestamps occasionally have 1s resolution or drift backwards slightly.
        if self.last is not None:
            at=max(at,self.last)
        self.last=at
        self.points.append((at,step,delta))
        self.seconds+=step
        self.counts=[a+b for a,b in zip(self.counts,delta)]
        while self.points and (at-self.points[0][0]>=FRESH or self.seconds>FRESH+.001):
            _,s,d=self.points.popleft()
            self.seconds-=s
            self.counts=[a-b for a,b in zip(self.counts,d)]
        return round(self.seconds,1),self.counts.copy()

def clean(states,now=None):
    """Never use a saved SQLite tally, a late decode or a stopped worker as a current result."""
    now=time.time() if now is None else now
    out={}
    for i,r in states.items():
        if r.get('status')=='sampled' and not r.get('sourceTime'):continue
        v=dict(r)
        if v.get('status') in ('unavailable','waiting','paused','loading','queued'):
            for key in ('road','counts','sourceTime','windowSeconds','windowCounts'):v.pop(key,None)
        elif not fresh(v,now) and v.get('status') in ('recent','held') and holdable(v,now):
            v['status']='held'
            v['age']=round(now-v['sourceTime'])
        elif not fresh(v,now) and v.get('status') in ('recent','sampled','held'):
            v={'status':'queued','mode':r.get('mode')}
        elif not fresh(v,now):
            v={'status':'delayed','mode':r.get('mode'),'stamp':r.get('stamp'),'message':'No recent video'}
        if 'windowSeconds' in v:
            v['seconds']=v.pop('windowSeconds')
            v['counts']=v.pop('windowCounts',None)
        if v.get('road'):
            age=now-v['road'].get('observed',0)
            if not -10<=age<=HOLD:v.pop('road',None)
            elif age>FRESH:v['road']={**v['road'],'held':True,'age':round(age)}
        out[i]=v
    return out

def coverage(states,eligible,capacity,scope='all',enabled=None):
    rows=list(states.values())
    active=[r for r in rows if r.get('status') in ('tracking','sampling')]
    running=sum(r.get('counts') is not None for r in active)
    status=lambda key:sum(r.get('status')==key for r in rows)
    waiting=status('loading')
    offline=status('unavailable')
    delayed=status('delayed')
    enabled=eligible if enabled is None else enabled
    return dict(scope=scope,eligible=eligible,enabled=enabled,capacity=capacity,
        receiving=len(active),counting=running,learning=sum(r.get('profile')=='learning' for r in active),
        opening=waiting,offline=offline,delayed=delayed,
        queued=max(0,enabled-len(active)-waiting-offline-delayed),
        freshCounts=sum(r.get('counts') is not None and r.get('status')!='held' for r in rows),
        held=status('held'),
        measured=sum(r.get('counts') is not None for r in rows),
        freshRoads=sum(bool(r.get('road')) and not r['road'].get('held') for r in rows),
        heldRoads=sum(bool(r.get('road')) and bool(r['road'].get('held')) for r in rows),ttl=FRESH,now=time.time())

class Rotation:
    """Ring schedule for the background slots. One pass visits every eligible camera once.

    The ring order is fixed at startup and a cursor walks it. Each free slot takes the next
    camera that is ready, so a reachable feed waits at most one pass for its next segment,
    however many feeds there are. A feed that fails sits out 0, 1, 3 and then at most
    PROBE-1 passes, so it is probed at least once every PROBE passes and comes back on
    its own, without taking slot time from live feeds while it is down.

    Every EXTRA-th turn can prioritize a measured slowdown or a road that
    usually jams in this hour. The ring skips sites already served this pass.
    At least five out of eight turns are reserved for the ring when healthy cameras are ready. Actual pass time depends on slot capacity.
    """
    # The normal ring remains the fallback. Check failed playlists separately
    # so a single decoder need not wait eight city-wide passes to see a recovery.
    PROBE=8
    CHECK_INTERVAL=4
    RECOVERY_EVERY=8
    EXTRA=4
    # Shortest wait before an extra visit, and the oldest level that still earns one (seconds).
    AGAIN=180
    JAM_AGE=900
    def __init__(self,order,clock=time.monotonic):
        self.order=list(order)
        self.clock=clock
        self.cursor=0
        self.passes=0
        self.started=clock()
        self.last_pass=None
        self.busy=set()
        self.failures={}
        self.rest={}
        self.later={}
        self.seen={}
        self.jams={}
        self.jam_until={}
        # Replaced atomically by the existing maintenance thread each hour.
        self.normals=(None,{})
        self.extra=set()
        self.turns=0
        self.checks={}
        self.check_delay={}
        self.recoveries={}
        self.last_recovery=-self.RECOVERY_EVERY
        self.revisited=set()

    def next_check(self,ready):
        now=self.clock()
        return min((i for i,due in self.checks.items()
                    if due<=now and i not in self.busy and i not in self.recoveries and ready(i)),
                   key=self.checks.get,default=None)

    def checked(self,i,deadline,available):
        # Ignore results overtaken by a normal rotation turn while HTTP was in flight.
        if i in self.busy or self.checks.get(i)!=deadline:return
        now=self.clock()
        if available:
            self.recoveries[i]=now
        else:
            self.check_delay[i]=min(900,self.check_delay[i]*2)
            self.checks[i]=now+self.check_delay[i]

    def failed(self,i,n):
        self.failures[i]=n
        self.rest[i]=self.passes+min(2**min(n-1,3),self.PROBE)
        self.check_delay[i]=min(900,60*2**min(n-1,4))
        self.checks[i]=self.clock()+self.check_delay[i]
        self.later.pop(i,None)

    def resting(self,i):
        return self.rest.get(i,0)>self.passes
    def wrap(self):
        now=self.clock()
        self.last_pass=now-self.started
        self.started=now
        self.revisited.clear()
        self.passes+=1
        self.cursor=0

    def normal(self, i, timestamp):
        hour,values=self.normals
        return values.get(i) if hour==int(timestamp//3600) else None

    def priority(self, free, now):
        # The quota is fixed. Live incidents outrank expected peaks. Remove
        # stale priority even when more cameras are due than we can revisit.
        for i in list(self.jams):
            if now>=self.jam_until[i]:
                del self.jams[i]
                del self.jam_until[i]
        due=[i for i in self.jams if now-self.seen.get(i,now)>=self.AGAIN and free(i)]
        if due:
            return max(due,key=lambda i:(now-self.seen[i])*self.jams[i])
        hour,values=self.normals
        if hour!=int(time.time()//3600):return None
        # Bring unvisited peak-hour roads forward, then revisit at most once
        # per ten minutes. All other slots keep advancing the normal ring.
        peak=(i for i,(level,_) in values.items() if level in ('heavy','stopped')
              and now-self.seen.get(i,-1e18)>=600 and free(i))
        return min(peak,key=lambda i:self.seen.get(i,-1e18),default=None)

    def take(self,ready):
        """Next camera that is free, not resting and ready(i): adaptive priority on every EXTRA-th turn, else ring order. None if none is."""
        now=self.clock()
        free=lambda i:i not in self.busy and not self.resting(i) and self.later.get(i,0)<=now and ready(i)
        i=None
        # At most one priority retry per eight turns. A valid manifest only
        # earns a normal decoder turn. It cannot clear an offline marker.
        if self.turns-self.last_recovery>=self.RECOVERY_EVERY:
            i=next((k for k in self.recoveries if k not in self.busy and ready(k)),None)
            if i is not None:
                self.last_recovery=self.turns
                self.revisited.add(i)
        if i is None and (self.turns+1)%self.EXTRA==0:
            i=self.priority(free,now)
            if i is not None:self.revisited.add(i)
        if i is None:i=self.next(free)
        if i is None:return None
        self.turns+=1
        self.recoveries.pop(i,None)
        self.busy.add(i)
        # A second visit in one pass, see traffic.extra_visit.
        (self.extra.add if self.seen.get(i,-1e18)>=self.started else self.extra.discard)(i)
        self.seen[i]=self.clock()
        return i
    def next(self,free):
        for _ in range(len(self.order)):
            if self.cursor>=len(self.order):self.wrap()
            i=self.order[self.cursor]
            self.cursor+=1
            if i in self.revisited or (i in self.jams and self.seen[i]>=self.started):continue
            if free(i):return i
        return None
    def restore(self,failures):
        """Failure counts saved before a restart. A feed that was down keeps sitting out."""
        for i,n in failures.items():
            if i in self.order and n>0:
                self.failed(i,n)
    def done(self,i,ok,delay=0,jam=0,age=0):
        self.busy.discard(i)
        self.jams.pop(i,None)
        self.jam_until.pop(i,None)
        if ok:
            self.checks.pop(i,None)
            self.check_delay.pop(i,None)
            self.failures.pop(i,None)
            self.rest.pop(i,None)
            self.later[i]=self.clock()+max(0,delay)
            if jam:
                self.jams[i]=jam
                self.jam_until[i]=self.clock()+self.JAM_AGE-max(0,age)
            return
        self.failed(i,self.failures.get(i,0)+1)
    def report(self):
        now=self.clock()
        waiting=[now-self.seen[i] for i in self.order if i in self.seen and not self.resting(i)]
        return dict(passes=self.passes,lastPassSeconds=None if self.last_pass is None else round(self.last_pass,1),
            passSeconds=round(now-self.started,1),position=self.cursor,ring=len(self.order),
            resting=sum(self.resting(i) for i in self.order),unvisited=sum(i not in self.seen for i in self.order),
            congested=len(self.jams),longestWait=round(max(waiting),1) if waiting else None,probeEvery=self.PROBE)

class CameraPool:
    """Background slots that work through every direct feed in ring order, returning sooner to congested roads.
    Each turn analyzes consecutive segments until TURN_SECONDS of video, so the map gets a rate. A sufficiently provisioned pool keeps every reachable
    feed running back to back with its tracker intact.
    """
    def __init__(self,env,slots):
        self.env=env
        self.slots=slots
        self.ids=direct(env['CAM'])
        self.workers=concurrent.futures.ThreadPoolExecutor(max_workers=slots,thread_name_prefix='video')
        self.storage=threading.local()
        self.model=None
        self.jobs={}
        self.contexts={}
        self.ended={}
        self.rotation=Rotation(self.order())
        self.rotation.restore(env.get('backoff') or {})
        self.turn_seconds=TURN_SECONDS
        self.stop=threading.Event()
    def __call__(self,frame,**kwargs):
        if not hasattr(self.storage,'detector'):
            cls=self.env['Detector']
            self.storage.detector=cls(self.model) if self.model.session is not None else cls(profile=self.model.profile)
        return self.storage.detector(frame,**kwargs)
    def near_line(self,*args,**kwargs):
        # Always follows a full detection in the same turn, so this thread has its detector.
        return self.storage.detector.near_line(*args,**kwargs)
    @property
    def profile(self):
        return self.model.profile
    @property
    def raw(self):
        return self.storage.detector.raw
    def order(self):
        order=self.ids.copy()
        # Calibrated views first, spread across the map, and the survey's offline feeds last.
        random.Random(6807).shuffle(order)
        order.sort(key=lambda i:(i not in self.env['automatic'] and i not in self.env['custom'] and i!=68,
                                 self.env['baseline'].get(str(i),{}).get('status')=='unavailable'))
        return order
    def enabled(self,i):
        e=self.env
        return not self.stop.is_set() and e['active']() and e['rotating']
    def ready(self,i):
        return self.enabled(i) and i not in self.env['assignments']
    def step(self,i,context):
        e=self.env
        if not self.enabled(i):return 0,None
        with e['LOCK']:
            if i in e['assignments'] or not self.enabled(i):return .25,None
            e['assignments'][i]='parallel'
            old=e['state'].get(i,{})
            now=time.time()
            # Keep the last reading on the map until this turn has new video.
            if old.get('status')!='unavailable' and not fresh(old,now) and not holdable(old,now):
                e['state'][i]=dict(status='loading',mode='parallel',stamp=e['stamp']())
        try:
            if context is None:
                context=e['segments'](i,'parallel',self,lambda:self.enabled(i))
            delay=next(context,None)
            if delay is None:return .1,None
            return delay,context
        except Exception as ex:
            e['regional'].cache.pop(e['CAM'][i]['id'],None)
            note=str(ex)[:48] if type(ex)==ValueError else type(ex).__name__
            with e['LOCK']:
                delayed=note in ('Decode falling behind','Delayed segment','Stale source')
                retry=e['state'].get(i,{}).get('status')=='unavailable'
                e['state'][i]=dict(status='delayed' if delayed and not retry else 'unavailable',message=note,stamp=e['stamp'](),mode='parallel')
                if note=='Frozen video':
                    e['state'][i]['quality']=dict(score=0,reason='frozen')
            raise
        finally:
            with e['LOCK']:
                e['assignments'].pop(i,None)
                row=e['state'].get(i,{})
                if row.get('status')=='sampling':row['status']='recent'
                elif row.get('status')=='loading':row['status']='queued'

    def context(self,i):
        """A tracker survives only between back-to-back turns. Older ones would reset anyway."""
        # A single-slot pass can take much longer than FRESH. Release expired
        # suspended generators now instead of keeping one tracker per camera.
        now=time.monotonic()
        for key in list(self.contexts):
            if now-self.ended.get(key,0)>FRESH:
                self.contexts.pop(key).close()
        return self.contexts.pop(i,None)
    async def slot(self):
        loop=asyncio.get_running_loop()
        while not self.stop.is_set():
            i=self.rotation.take(self.ready)
            if i is None:
                await asyncio.sleep(.25)
                continue
            ok,delay=False,0
            begun=time.monotonic()
            try:
                ctx=self.context(i)
                while True:
                    ok=False
                    delay,ctx=await loop.run_in_executor(self.workers,self.step,i,ctx)
                    ok=True
                    if ctx is None or self.stop.is_set() or not self.enabled(i):break
                    row=self.env['state'].get(i,{})
                    # Rejected samples still consume their share of a turn.
                    analyzed=row.get('seconds') or row.get('windowSeconds') or 0
                    if analyzed>=self.turn_seconds or time.monotonic()-begun>=TURN_LIMIT:break
                    await asyncio.sleep(max(.01,delay))
                if ctx is not None:self.contexts[i]=ctx
            except Exception:
                pass
            finally:
                self.ended[i]=time.monotonic()
                row=self.env['state'].get(i) or {}
                now=time.time()
                age=now-(row.get('road') or {}).get('observed',now)
                self.rotation.done(i,ok,delay,jam(row,now),age)
                # Passes advance quickly during a widespread outage. Limit real
                # decoder retries even when there is no healthy video to pace us.
                if not ok and self.rotation.failures[i]>=2:
                    self.rotation.later[i]=self.rotation.checks[i]
            await asyncio.sleep(.01)

    async def check_failed(self):
        # One serialized network call, no media, OpenCV, model or SQLite access.
        # The event loop alone updates the ring, even on multi-slot deployments.
        loop=asyncio.get_running_loop()
        while not self.stop.is_set():
            ring=self.rotation
            i=ring.next_check(self.ready)
            if i is not None:
                deadline=ring.checks[i]
                try:
                    await loop.run_in_executor(None,self.env['probe_playlist'],i)
                except Exception:
                    ok=False
                else:
                    ok=True
                ring.checked(i,deadline,ok)
            await asyncio.sleep(ring.CHECK_INTERVAL)

    async def run(self):
        self.jobs={n:asyncio.create_task(self.slot(),name=f'slot-{n}') for n in range(self.slots)}
        checker=asyncio.create_task(self.check_failed()) if self.env.get('probe_playlist') else None
        try:
            await asyncio.gather(*self.jobs.values())
        finally:
            if checker:
                checker.cancel()
                await asyncio.gather(checker,return_exceptions=True)
    def start(self):
        if self.model is None:self.model=self.env['Detector'](threads=1)
        asyncio.run(self.run())

# Fewest analysed frames between detector runs, for the selected camera and for background slots.
FOCUS_STRIDE, BACKGROUND_STRIDE = 2, 3

class FlowHits(list):
    """Positions propagated from a previous detection by optical flow."""

class Interframe:
    """Follow detected boxes over a few real frames using forward/backward optical flow."""
    def __init__(self,rotation=None):
        self.rotation=rotation
        self.last=None
        self.hits=[]
        self.remaining=0
        self.empty_reference=None
        self.since_detection=0
        self.recheck_wait=0
        self.cost=.35
        self.stride=1
    @staticmethod
    def follow(prev,frame,hits,minimum=.09):
        import cv2
        import numpy as np
        H,W=frame.shape
        points=[];labels=[]
        for i,(x,y,w,h,cls,score) in enumerate(hits):
            if score<minimum:continue
            x0=max(0,round(W*(x-.38*w)));x1=min(W,round(W*(x+.38*w)))
            y0=max(0,round(H*(y-.38*h)));y1=min(H,round(H*(y+.38*h)))
            if x1-x0<5 or y1-y0<5:continue
            f=cv2.goodFeaturesToTrack(prev[y0:y1,x0:x1],10,.025,3)
            if f is None or len(f)<3:continue
            points.extend(f[:,0]+[x0,y0]);labels.extend([i]*len(f))
        if not points:return []
        p=np.float32(points)
        cfg=dict(winSize=(15,15),maxLevel=3)
        q,ok,err=cv2.calcOpticalFlowPyrLK(prev,frame,p,None,**cfg)
        back,valid,_=cv2.calcOpticalFlowPyrLK(frame,prev,q,None,**cfg)
        use=(ok.ravel()>0)&(valid.ravel()>0)&(err.ravel()<24)&(np.linalg.norm(back-p,axis=1)<1.7)
        labels=np.array(labels)
        out=FlowHits()
        for i in np.unique(labels[use]):
            x,y,w,h,k,score=hits[i]
            d=(q-p)[use&(labels==i)]
            if len(d)<3:continue
            med=np.median(d,axis=0)
            stable=d[np.linalg.norm(d-med,axis=1)<max(1.8,.17*np.linalg.norm(med))]
            if len(stable)<max(3,len(d)*.55):continue
            dx,dy=np.median(stable,axis=0)
            if abs(dx)>.14*W or abs(dy)>.14*H:continue
            x+=float(dx)/W;y+=float(dy)/H
            if .012<x<.988 and .012<y<.988:out.append((x,y,w,h,k,score*.94))
        return out
    def step(self,model,verifier,frame,rate,focused,near_gate=None,*,gray=None,night=False,lift=False,line=None):
        import cv2, math
        small=gray if gray is not None else cv2.cvtColor(cv2.resize(frame,(384,288)),cv2.COLOR_BGR2GRAY)
        self.since_detection+=1
        self.recheck_wait=max(0,self.recheck_wait-1)
        # Only a genuine empty detection enables idle skipping. Lost optical
        # tracks cannot trigger it. Compare to the last inference, not the
        # previous frame, so small changes accumulate. Recheck every 2 s.
        if (self.empty_reference is not None and self.remaining<=0
                and self.since_detection<2*rate):
            delta=cv2.absdiff(self.empty_reference,small)
            if cv2.countNonZero(cv2.threshold(delta,12,255,cv2.THRESH_BINARY)[1])<8:
                self.last=small
                return []
        if self.remaining<=0:
            start=time.monotonic()
            options={'rotation':self.rotation} if self.rotation is not None else {}
            if lift:options['lift']=lift
            self.hits=model(frame,**options)
            if verifier is not None:verifier.add(frame,model.raw,self.hits)
            self.empty_reference=None if self.hits or focused else small
            self.since_detection=0
            # Seed a new night turn with the first real inference time. A fixed
            # warm-up guess can otherwise shift every subsequent sample by a frame.
            elapsed=time.monotonic()-start
            self.cost=elapsed if night and self.stride==1 else .6*self.cost+.4*elapsed
            # Headlights can obscure a rider between inferences. On active night
            # feeds shorten the 5 fps gap to 0.4 s, subject to the same CPU limit.
            stride=FOCUS_STRIDE if focused else BACKGROUND_STRIDE
            if night and rate==5 and self.hits:stride=min(stride,2)
            self.stride=max(stride,min(5,math.ceil(self.cost*rate*1.5)))
            self.remaining=self.stride-1
        else:
            previous=self.hits
            if previous:self.hits=self.follow(self.last,small,previous,.045 if self.rotation is not None else .09)
            self.remaining-=1
            # At 4 fps, waiting three frames can exceed the association timeout.
            # Bring the next detection forward if tracking fails at the gate.
            if (near_gate is not None and self.remaining and not self.recheck_wait
                    and len(self.hits)<len(previous) and any(map(near_gate,previous))):
                self.remaining=0
                self.recheck_wait=3*rate
            # Look again around the counting line, unless this computer is already falling behind.
            if line is not None and self.empty_reference is None and self.stride<=BACKGROUND_STRIDE:
                options={'lift':lift} if lift else {}
                self.hits=model.near_line(frame,line,self.hits,self.rotation,**options)
        self.last=small
        return self.hits
