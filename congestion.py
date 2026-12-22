"""Estimated congestion around a calibrated counting line. No physical speeds or IDs."""
from collections import deque
import math
import cv2

# A vehicle that stays still this many seconds while traffic moves past it is treated as parked
# and left out of the reading. Shorter stops, such as a queue at a light, still count.
PARKED_SECONDS=20
# A turn is only about 12 s, so PARKED_SECONDS alone never triggers there. A box that stood still for
# REMEMBER_SECONDS beside moving traffic is remembered per camera. Only one found at the same spot on
# CONFIRM visits is left out on later visits, because a queue at a light looks the same once.
REMEMBER_SECONDS=10
CONFIRM=2
MAX_SPOTS=8
# On an empty road nothing moves past, so parked cars and a road sign read as a "truck" never confirm that way.
# A box found at the same spot on QUIET_CONFIRM visits, about 25 minutes, is left out without traffic too.
# Fewer visits would also catch the front car of a queue that happens to stop on the same spot at every red light.
QUIET_CONFIRM=4
# The detector can miss a parked car for a whole visit. A confirmed spot is kept through this many visits in a row
# without its vehicle, and one still being confirmed through one, unless another vehicle drives over it, which shows
# that it is a lane if this visit does not find the vehicle.
MISSES=2
# Enough to follow a vehicle that stands still. Reading it as traffic needs more.
STAY_CONFIDENCE=.13
# Same spot: centre within this share of the box size, width and height within 0.8 to 1.25 times.
# Carts on camera 316 moved at most .06 between visits; queued cars on 120 and 218 came no closer than .18.
SAME=.1
# The detector places a box only to within about 4 of its 512 pixels, which is more than SAME for a small vehicle.
PRECISION=.008
# A detector box shakes, so one fast frame is not movement. A track starts a spot below JITTER speed and
# gives it up only when its centre leaves the median box by more than LEAVE of the box size.
JITTER=.3
LEAVE=.25
STILL=.16
SLOW=.45
FAST_WINDOW=3.2
FIRST_READING=2.4
# From this many seconds the reading covers the whole visit. Before that, FAST_WINDOW gives an early one.
WHOLE_VISIT=8
# Over a whole visit each vehicle counts once: "waiting" when its median speed is below SLOW, "passing" when it
# travelled this many of its own lengths. Shorter tracks are mostly flicker and count as neither.
PASSED=1.5
# Motorbikes filter past a jam, so one that passes says less about the road than a car does.
MOTORBIKE=.25
# Slow needs at least one vehicle waiting for every PASSING_PER_WAITING that pass.
PASSING_PER_WAITING=2
# A slow road counts as heavy when at least this many vehicles wait, and as many for each one that passes.
QUEUE=4
SCORE_INTERVAL=.4
HISTORY=18

class Movement:
    def __init__(self,night=False,spots=None):
        self.night=night
        # [x,y,w,h,visits beside traffic,visits found,visits missed in a row] of vehicles that stood still on earlier visits, kept by the caller per camera.
        # On the first frame each spot is marked as missed once more until it is found again, and dropped after too many misses.
        # shortcut: continuous modes (monitor, fleet) never start a new Movement, so a gone cart lingers until the next gap; upgrade if that shows.
        self.spots=[] if spots is None else spots
        self.known=None
        self.recent=deque()
        self.seq=0
        self.prev=None
        self.last_change=None
        self.last_score=-1
        self.estimate=None
        self.reset_at=-1
        # Start of each stationary stretch, indexed by the local track number.
        self.still={}
        self.motorbikes=set()
        # [since, recent boxes, median box, last time] of each track that has not left its place.
        self.boxes={}

    def step(self,now,counter,frame):
        if self.known is None:
            self.known=[list(s) for s in self.spots]
            self.spots[:]=[[*s[:6],s[6]+1] for s in self.known if s[6]<(MISSES if self.confirmed(s) else 1)]
        thumb=cv2.resize(cv2.cvtColor(cv2.resize(frame,(128,80)),cv2.COLOR_BGR2GRAY),(64,40))
        if self.prev is None or cv2.absdiff(thumb,self.prev).mean()>.30:
            self.last_change=now
        self.prev=thumb
        frozen=now-self.last_change>2.0
        if frozen or (self.recent and now-self.recent[-1][0]>.7):
            self.recent.clear()
            self.estimate=None
            self.still.clear()
            self.boxes.clear()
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
            if confidence<STAY_CONFIDENCE:continue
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
            if speed<6:
                self.place(uid,now,then,speed,(a['p'][0],a['p'][1],a['w'],a['h']))
                if speed>=SLOW and uid not in self.boxes:self.drive_over(trace[-2],trace[-1])
            if confidence<(.13 if self.night else .24):continue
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
                (self.motorbikes.add if a['k']==0 else self.motorbikes.discard)(uid)
                if speed>=STILL:self.still.pop(uid,None)
                else:self.still.setdefault(uid,then)
        self.recent.append((now,speeds))
        while now-self.recent[0][0]>HISTORY:self.recent.popleft()
        if now-self.last_score>=SCORE_INTERVAL-1e-6:
            self.last_score=now
            self.estimate=self.score()
        return self.estimate

    @staticmethod
    def confirmed(s):return s[4]>=CONFIRM or s[5]>=QUIET_CONFIRM

    def drive_over(self,before,after):
        """Use up a spot's misses when a vehicle of its size drives across its centre, so the next visit drops it.
        Traffic also passes in front of parked cars, so finding the vehicle later this visit still resets the misses."""
        (_,p,_,_),(_,q,w,h)=before,after
        def crossed(s):
            if not s[6] or not (.8*s[2]<=w<=1.25*s[2] and .8*s[3]<=h<=1.25*s[3]):return False
            # Closest point of this step to the centre, in box sizes, so a fast vehicle cannot jump over it.
            ax,ay=(p[0]-s[0])/s[2],(p[1]-s[1])/s[3]
            dx,dy=(q[0]-p[0])/s[2],(q[1]-p[1])/s[3]
            k=min(1,max(0,-(ax*dx+ay*dy)/((dx*dx+dy*dy) or 1)))
            return abs(ax+k*dx)<=LEAVE and abs(ay+k*dy)<=LEAVE
        for s in self.spots:
            if crossed(s):s[6]=MISSES

    def place(self,uid,now,since,speed,box):
        stay=self.boxes.get(uid)
        if stay:
            x,y,w,h=stay[2]
            if abs(box[0]-x)>LEAVE*w or abs(box[1]-y)>LEAVE*h:
                del self.boxes[uid]
                stay=None
        if not stay:
            if speed>=JITTER:return
            stay=self.boxes[uid]=[since,deque(maxlen=50),None,now]
        stay[1].append(box)
        stay[3]=now
        stay[2]=[sorted(v)[len(v)//2] for v in zip(*stay[1])]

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
        for uid in [u for u,b in self.boxes.items() if now-b[3]>HISTORY]:del self.boxes[uid]
        parked=self.parked(frames)
        if parked:frames=[[item for item in row if item[0] not in parked] for row in frames]
        # One label for the visit, so its last seconds do not decide it.
        if span>=WHOLE_VISIT:return self.by_vehicle(self._classify(frames,span,len(parked),fast=False),parked)
        start=len(frames)-1
        while start and now-self.recent[start-1][0]<=FAST_WINDOW+1e-6:start-=1
        recent=frames[start:]
        # Recognise clear conditions from recent motion. Sparse lanes can use
        # more of the turn to accumulate enough independent tracks.
        result=self._classify(recent,now-self.recent[start][0],len(parked),fast=True)
        if result:return result
        if start:
            return self._classify(frames,span,len(parked),fast=True)

    def by_vehicle(self,result,parked):
        """Correct a whole-visit level by counting each vehicle once.
        Frames favour whatever stays in view, so two parked cars outweigh twenty that drive past."""
        if not result:return
        tracks={}
        for now,row in self.recent:
            for uid,speed in row:tracks.setdefault(uid,[]).append((now,speed))
        self.motorbikes&=tracks.keys()
        passing=waiting=0
        places=[]
        for uid,seen in tracks.items():
            if uid in parked:continue
            speed=sorted(v for _,v in seen)[len(seen)//2]
            if speed>=SLOW:
                # The first speed of a track already covers about half a second of travel.
                if speed*(seen[-1][0]-seen[0][0]+.5)>=PASSED:passing+=MOTORBIKE if uid in self.motorbikes else 1
                continue
            if uid in self.boxes:
                # The detector can lose a standing vehicle and find it again as a new track.
                x,y,w,h=self.boxes[uid][2]
                if any(abs(x-a)<=LEAVE*max(w,c) and abs(y-b)<=LEAVE*max(h,d) for a,b,c,d in places):continue
                places.append((x,y,w,h))
            waiting+=1
        level=result['level']
        if level in ('heavy','stopped'):
            # One level at most: a short queue at a red light beside a moving lane looks the same as parked cars.
            if passing>waiting:level='slow'
        elif level=='slow':
            if passing>PASSING_PER_WAITING*waiting:level='moving'
            elif result['stopped']>=40 and waiting>=QUEUE*max(1,passing):level='heavy'
        return {**result,'level':level}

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
        """Tracks that stood still for PARKED_SECONDS, or sit on a confirmed spot, while other vehicles moved past.
        A spot found on QUIET_CONFIRM visits needs no other traffic."""
        end=self.recent[-1][0]
        parked={uid for uid,since in self.still.items() if end-since>=PARKED_SECONDS}
        # Also tracks no longer in view: a flickering cart leaves its earlier stretch in the history.
        spots={uid:b[2] for uid,b in self.boxes.items()}
        before={uid:self.near(self.known or (),box) for uid,box in spots.items()}
        lasting={uid for uid,s in before.items() if s and s[5]>=QUIET_CONFIRM}
        known=lasting|{uid for uid,s in before.items() if s and s[4]>=CONFIRM}
        for row in frames:
            for uid,speed in row:
                if speed>=STILL:parked.discard(uid)
        # A confirmed vehicle that is still there stays remembered, also through a jam.
        for uid in known:
            spot=self.near(self.spots,spots[uid])
            if spot:spot[6]=0
            else:self.spots.append([*before[uid][:6],0])
        # A shaking box can read as fast, so a vehicle that has not left its place is not traffic.
        moving=sum(speed>=SLOW for row in frames for uid,speed in row if uid not in spots)
        # A confirmed spot needs only some movement. The 20 s rule, and a visit beside traffic, need more.
        beside=moving>=3
        for uid,box in spots.items():
            # The detector can lose a cart and find it again, so take every track that stood here together.
            stays=[self.boxes[u] for u in spots if self.near([spots[u]],box)]
            if max(b[3] for b in stays)-min(b[0] for b in stays)<REMEMBER_SECONDS:continue
            # Keep the first box, so every later visit must match it and not a chain of neighbours.
            s=before[uid]
            traffic,visits=s[4:6] if s else (0,0)
            spot=self.near(self.spots,box)
            if not spot:
                spot=(s[:4] if s else list(box))+[traffic,visits,0]
                self.spots.append(spot)
            spot[6]=0
            # Traffic can start after the spot was noted, so raise the counts, at most by one per visit.
            spot[4]=max(spot[4],min(CONFIRM,traffic+beside))
            spot[5]=max(spot[5],min(QUIET_CONFIRM,visits+1))
        # Over the cap, unconfirmed spots go first.
        self.spots.sort(key=lambda s:(self.confirmed(s),s[4],s[5]))
        del self.spots[:-MAX_SPOTS]
        if beside:return parked|known
        return known if moving else lasting

    @staticmethod
    def near(spots,box):
        x,y,w,h=box
        return next((s for s in spots if abs(x-s[0])<=max(PRECISION,SAME*s[2]) and abs(y-s[1])<=max(PRECISION,SAME*s[3])
                     and .8*s[2]<=w+PRECISION and w-PRECISION<=1.25*s[2]
                     and .8*s[3]<=h+PRECISION and h-PRECISION<=1.25*s[3]),None)
