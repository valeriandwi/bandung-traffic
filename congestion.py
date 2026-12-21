"""Estimated congestion around a calibrated counting line. No physical speeds or IDs."""
from collections import deque
import math
import cv2

# A vehicle that stays still this many seconds while traffic moves past it is treated as parked
# and left out of the reading. Shorter stops, such as a queue at a light, still count.
PARKED_SECONDS=20
STILL=.16
SLOW=.45
FAST_WINDOW=3.2
FIRST_READING=2.4
SCORE_INTERVAL=.4
HISTORY=18

class Movement:
    def __init__(self,night=False):
        self.night=night
        self.recent=deque()
        self.seq=0
        self.prev=None
        self.last_change=None
        self.last_score=-1
        self.estimate=None
        self.reset_at=-1
        # Start of each stationary stretch, indexed by the local track number.
        self.still={}

    def step(self,now,counter,frame):
        thumb=cv2.resize(cv2.cvtColor(cv2.resize(frame,(128,80)),cv2.COLOR_BGR2GRAY),(64,40))
        if self.prev is None or cv2.absdiff(thumb,self.prev).mean()>.30:
            self.last_change=now
        self.prev=thumb
        frozen=now-self.last_change>2.0
        if frozen or (self.recent and now-self.recent[-1][0]>.7):
            self.recent.clear()
            self.estimate=None
            self.still.clear()
            self.reset_at=now
            if frozen:return None
        speeds=[]
        for a in counter.tracks:
            if a['time']!=now:continue
            if '_motion' not in a:
                self.seq+=1
                a['_motion']=(self.seq,deque())
            uid,trace=a['_motion']
            if trace and (now-trace[-1][0]>.46 or trace[-1][0]<self.reset_at):
                trace.clear()
                self.still.pop(uid,None)
            trace.append((now,a['p'],a['w'],a['h']))
            while len(trace)>1 and now-trace[1][0]>=.7:trace.popleft()
            then,p,w,h=trace[0]
            if now-then<.32 or len(trace)<3:continue
            confidence=a['votes'].sum()/a['n']
            if confidence<(.13 if self.night else .24):continue
            # Scalar arithmetic avoids per-track NumPy temporaries on the VPS.
            x=a['p'][0]-counter.start[0]
            y=a['p'][1]-counter.start[1]
            lateral=(x*counter.axis[0]+y*counter.axis[1])/counter.length
            if not -.04<=lateral<=counter.length+.04:continue
            if abs(x*counter.normal[0]+y*counter.normal[1])>.18:continue
            # At 5 fps a short track can last only three sampled frames.
            # Accept obvious motion early, but wait longer to infer a stop.
            dx=(a['p'][0]-p[0])/max(.024,(w+a['w'])/2)
            dy=(a['p'][1]-p[1])/max(.03,(h+a['h'])/2)
            speed=math.hypot(dx,dy)/(now-then)
            if self.night:
                # Average the two endpoints at each end of the trace to reduce
                # bounding-box jitter from changing exposure and wet reflections.
                if len(trace)>=4:
                    first,second,last,end=trace[0],trace[1],trace[-2],trace[-1]
                    duration=(end[0]-first[0])+(last[0]-second[0])
                    dx=(end[1][0]-first[1][0]+last[1][0]-second[1][0])/max(.024,(w+a['w'])/2)
                    dy=(end[1][1]-first[1][1]+last[1][1]-second[1][1])/max(.03,(h+a['h'])/2)
                    speed=math.hypot(dx,dy)/duration
                # Never turn a stationary person, a single flash or boxes
                # propagated only by optical flow into a queue.
                if speed<SLOW:
                    if confidence<.24 or sum(a['support'])<2:continue
                    if a['k']==0 and not a['bike']:continue
                elif confidence<.24 and (sum(a['support'])<2 or
                        (a['k']==0 and not a['bike'])):continue
            if now-then<.48 and speed<SLOW:continue
            if speed<6:
                speeds.append((uid,speed))
                if speed>=STILL:self.still.pop(uid,None)
                else:self.still.setdefault(uid,then)
        self.recent.append((now,speeds))
        while now-self.recent[0][0]>HISTORY:self.recent.popleft()
        if now-self.last_score>=SCORE_INTERVAL-1e-6:
            self.last_score=now
            self.estimate=self.score()
        return self.estimate

    def score(self):
        if not self.recent:return
        now=self.recent[-1][0]
        span=now-self.recent[0][0]
        if span<FIRST_READING-1e-6:return
        frames=[v for _,v in self.recent]
        # Prune on scoring ticks only. Parking decisions always use the full history.
        if self.still:
            seen={uid for row in frames for uid,_ in row}
            for uid in self.still.keys()-seen:del self.still[uid]
        parked=self.parked(frames)
        if parked:frames=[[item for item in row if item[0] not in parked] for row in frames]
        start=len(frames)-1
        while start and now-self.recent[start-1][0]<=FAST_WINDOW+1e-6:start-=1
        recent=frames[start:]
        # Recognise clear conditions from recent motion. Sparse lanes can use
        # more of the turn to accumulate enough independent tracks.
        result=self._classify(recent,now-self.recent[start][0],len(parked),fast=True)
        if result:return result
        if start:
            return self._classify(frames,span,len(parked),fast=span<7.5)

    @staticmethod
    def _classify(frames,span,parked,fast):
        if not any(frames[-3:] if fast else frames[-10:]):return
        ids=set()
        observations=stops=slows=queues=occupied=multiple=0
        for row in frames:
            if not row:continue
            occupied+=1
            multiple+=len(row)>=2
            stationary=0
            for uid,speed in row:
                ids.add(uid)
                observations+=1
                stationary+=speed<STILL
                slows+=speed<SLOW
            queues+=stationary>=2
            stops+=stationary
        if len(ids)<3 or observations<(10 if fast else 16):return
        stopped=stops/observations
        slow=slows/observations
        queue=queues/len(frames)
        if fast:
            # Demand sustained evidence before overriding a longer estimate.
            if occupied<len(frames)*.5:return
            if queue>=.60 and stopped>=.72:level='stopped'
            elif queue>=.55 and stopped>=.40:level='heavy'
            elif slow>=.60 and multiple>=len(frames)*.4 and stopped<.4:level='slow'
            elif slow<=.30 and queue<.20:level='moving'
            else:return
        elif queue>=.60 and stopped>=.72:level='stopped'
        elif queue>=.28 and stopped>=.40:level='heavy'
        elif slow>=.50 and multiple>=len(frames)*.18:level='slow'
        elif slow<.50 and occupied>=len(frames)*.30:level='moving'
        else:return
        return dict(level=level,seconds=round(span,1),tracks=len(ids),
                    stopped=round(stopped*100),queued=round(queue*100),parked=parked)

    def parked(self,frames):
        """Tracks that stood still for PARKED_SECONDS while other vehicles moved past."""
        end=self.recent[-1][0]
        candidates={uid for uid,since in self.still.items() if end-since>=PARKED_SECONDS}
        if not candidates:return set()
        for row in frames:
            for uid,speed in row:
                if speed>=STILL:candidates.discard(uid)
        moving=sum(speed>=SLOW for row in frames for uid,speed in row if uid not in candidates)
        return candidates if moving>=3 else set()
