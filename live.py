"""Persistent, independently scheduled camera channels and live-only coverage stats."""
from collections import deque
import asyncio
import concurrent.futures
import os
import random
import threading
import time

FRESH=45

def direct(cams):
    return [i for i,c in enumerate(cams) if not c.get('external')]

def capacity(count,workers=None):
    if count==0:return 0
    if workers is not None:return max(1,min(count,1+workers))
    cores=os.cpu_count() or 2
    try:
        import psutil
        mem=psutil.virtual_memory()
        limit=max(2,min(mem.total//(1024**3),mem.available//(210*1024**2)))
    except (ImportError,RuntimeError,OSError):
        limit=max(2,cores//2)
    return min(count,max(2,min(cores//2,limit)))

def fresh(row,now):
    ts=row.get('sourceTime')
    if ts is None:return False
    return -10<=now-ts<=FRESH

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
        elif not fresh(v,now) and v.get('status') in ('recent','sampled'):
            v={'status':'queued','mode':r.get('mode')}
        elif not fresh(v,now):
            v={'status':'delayed','mode':r.get('mode'),'stamp':r.get('stamp'),'message':'No recent video'}
        if 'windowSeconds' in v:
            v['seconds']=v.pop('windowSeconds')
            v['counts']=v.pop('windowCounts',None)
        if v.get('road') and not -10<=now-v['road'].get('observed',0)<=FRESH:v.pop('road',None)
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
        freshCounts=sum(r.get('counts') is not None for r in rows),
        freshRoads=sum(bool(r.get('road')) for r in rows),ttl=FRESH,now=time.time())

class CameraPool:
    """One coroutine per feed. Decode permits are fair, held only for one segment.
    A sufficiently provisioned pool leaves all reachable cameras running in parallel.
    """
    def __init__(self,env,slots):
        self.env=env
        self.slots=slots
        self.ids=direct(env['CAM'])
        self.workers=concurrent.futures.ThreadPoolExecutor(max_workers=slots,thread_name_prefix='video')
        self.storage=threading.local()
        self.model=None
        self.jobs={}
        self.stop=threading.Event()
    def __call__(self,frame):
        if not hasattr(self.storage,'detector'):
            cls=self.env['Detector']
            self.storage.detector=cls(self.model) if self.model.session is not None else cls()
        return self.storage.detector(frame)
    @property
    def raw(self):
        return self.storage.detector.raw
    def enabled(self,i):
        e=self.env
        return not self.stop.is_set() and e['active']() and e['rotating'] and i!=e['selected']
    def step(self,i,context):
        e=self.env
        if not self.enabled(i):return 0,None
        with e['LOCK']:
            if i in e['assignments'] or not self.enabled(i):return .25,None
            e['assignments'][i]='parallel'
            old=e['state'].get(i,{})
            if not fresh(old,time.time()):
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
                e['state'][i]=dict(status='delayed' if note in ('Decode falling behind','Delayed segment','Stale source') else 'unavailable',message=note,stamp=e['stamp'](),mode='parallel')
            raise
        finally:
            with e['LOCK']:
                e['assignments'].pop(i,None)
                row=e['state'].get(i,{})
                if row.get('status')=='sampling':row['status']='recent'
                elif row.get('status')=='loading':row['status']='queued'

    async def channel(self,i):
        errors=0
        ctx=None
        loop=asyncio.get_running_loop()
        while not self.stop.is_set():
            if not self.enabled(i):
                ctx=None
                await asyncio.sleep(.75)
                continue
            async with self.permits:
                if not self.enabled(i):continue
                try:
                    delay,ctx=await loop.run_in_executor(self.workers,self.step,i,ctx)
                    errors=0
                except Exception:
                    ctx=None
                    errors=min(5,errors+1)
                    delay=min(300,10*2**errors)+random.uniform(0,6)
            await asyncio.sleep(max(.01,delay))

    async def run(self):
        self.permits=asyncio.Semaphore(self.slots)
        order=self.ids.copy()
        # Start with calibrated views distributed across the map.
        random.Random(6807).shuffle(order)
        order.sort(key=lambda i:(i not in self.env['automatic'] and i not in self.env['custom'] and i!=68,
                                 self.env['baseline'].get(str(i),{}).get('status')=='unavailable'))
        self.jobs={i:asyncio.create_task(self.channel(i),name=f'camera-{i}') for i in order}
        await asyncio.gather(*self.jobs.values())
    def start(self):
        self.model=self.env['Detector'](threads=1)
        asyncio.run(self.run())

class Interframe:
    """Follow detected boxes over a few real frames using forward/backward optical flow."""
    def __init__(self):
        self.last=None
        self.hits=[]
        self.remaining=0
        self.cost=.35
        self.stride=1
    @staticmethod
    def follow(prev,frame,hits):
        import cv2
        import numpy as np
        H,W=frame.shape
        points=[];labels=[]
        for i,(x,y,w,h,cls,score) in enumerate(hits):
            if score<.12:continue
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
        out=[]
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
    def step(self,model,verifier,frame,rate,focused):
        import cv2, math
        small=cv2.cvtColor(cv2.resize(frame,(384,288)),cv2.COLOR_BGR2GRAY)
        if self.remaining<=0:
            start=time.monotonic()
            self.hits=model(frame)
            if verifier is not None:verifier.add(frame,model.raw,self.hits)
            self.cost=.6*self.cost+.4*(time.monotonic()-start)
            self.stride=max(2 if focused else 3,min(5,math.ceil(self.cost*rate*1.5)))
            self.remaining=self.stride-1
        else:
            self.hits=self.follow(self.last,small,self.hits)
            self.remaining-=1
        self.last=small
        return self.hits
