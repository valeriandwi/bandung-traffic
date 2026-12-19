"""Estimated congestion around a calibrated counting line. No physical speeds or IDs."""
from collections import deque
import math
import numpy as np
import cv2

# A vehicle that stays still this many seconds while traffic moves past it is treated as parked
# and left out of the reading. Shorter stops, such as a queue at a light, still count.
PARKED_SECONDS=20
STILL=.16

class Movement:
    def __init__(self):
        self.recent=deque()
        self.seq=0
        self.prev=None
        self.last_change=None
        self.last_score=-1
        self.estimate=None
        # Seconds each track has been standing still, by track id.
        self.still={}

    def step(self,now,counter,frame):
        thumb=cv2.resize(cv2.cvtColor(cv2.resize(frame,(128,80)),cv2.COLOR_BGR2GRAY),(64,40))
        if self.prev is None or cv2.absdiff(thumb,self.prev).mean()>.30:
            self.last_change=now
        self.prev=thumb
        if now-self.last_change>2.0:
            self.recent.clear()
            self.estimate=None
            return None
        speeds=[]
        for a in counter.tracks:
            if a['time']!=now:continue
            if '_motion' not in a:
                self.seq+=1
                a['_motion']=(self.seq,deque())
            uid,trace=a['_motion']
            if trace and now-trace[-1][0]>.46:trace.clear()
            trace.append((now,a['p'],a['w'],a['h']))
            while len(trace)>1 and now-trace[1][0]>=.7:trace.popleft()
            then,p,w,h=trace[0]
            if now-then<.48 or len(trace)<3:continue
            if a['votes'].sum()/a['n']<.24:continue
            delta=a['p']-counter.start
            lateral=delta@counter.axis/counter.length
            # Only consider tracks in a band across the observed lanes.
            if not -.04<=lateral<=counter.length+.04 or abs(delta@counter.normal)>.18:continue
            size=np.maximum([.024,.03],[(w+a['w'])/2,(h+a['h'])/2])
            speed=float(np.linalg.norm((a['p']-p)/size)/(now-then))
            if speed<6:
                speeds.append((uid,speed))
                if speed>=STILL:self.still[uid]=now
                else:self.still.setdefault(uid,then)
        self.recent.append((now,speeds))
        while now-self.recent[0][0]>18:self.recent.popleft()
        seen={i for _,row in self.recent for i,_ in row}
        for uid in [u for u in self.still if u not in seen]:del self.still[uid]
        if now-self.last_score>=.8:
            self.last_score=now
            self.estimate=self.score()
        return self.estimate

    def score(self):
        if not self.recent:return
        span=self.recent[-1][0]-self.recent[0][0]
        if span<7.5:return
        frames=[v for _,v in self.recent]
        parked=self.parked(frames)
        if parked:frames=[[item for item in row if item[0] not in parked] for row in frames]
        data=[item for row in frames for item in row]
        distinct=len({i for i,_ in data})
        if distinct<3 or len(data)<16 or not any(frames[-10:]):return
        # Stop fraction and queue persistence are deliberately independent of throughput.
        speed=np.array([s for _,s in data])
        stopped=float((speed<.16).mean())
        slow=float((speed<.45).mean())
        queue=sum(sum(s<.16 for _,s in row)>=2 for row in frames)/len(frames)
        if queue>=.60 and stopped>=.72:level='stopped'
        elif queue>=.28 and stopped>=.40:level='heavy'
        elif slow>=.50 and sum(len(row)>=2 for row in frames)>=len(frames)*.18:level='slow'
        elif slow<.50 and sum(bool(row) for row in frames)>=len(frames)*.30:level='moving'
        else:return
        return dict(level=level,seconds=round(span,1),tracks=distinct,
                    stopped=round(stopped*100),queued=round(queue*100),parked=len(parked))

    def parked(self,frames):
        """Tracks that stood still for PARKED_SECONDS while other vehicles moved past."""
        end=self.recent[-1][0]
        candidates={uid for uid,since in self.still.items() if end-since>=PARKED_SECONDS}
        if not candidates:return set()
        for row in frames:
            for uid,speed in row:
                if speed>=STILL:candidates.discard(uid)
        moving=sum(speed>=.45 for row in frames for uid,speed in row if uid not in candidates)
        return candidates if moving>=3 else set()
