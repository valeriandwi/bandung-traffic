"""Bandung live traffic. Local, CPU-only inference with OpenCV and YOLO11n.
Run python3 traffic.py --open. See README.md for operating limits.
"""
import argparse, contextlib, datetime as dt, email.utils, json, math, os, re
import signal, sqlite3, tempfile, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
import mimetypes
import playback, rotation_model, insights, incidents
from quality import FrameQuality, NightZero
from status_feed import StatusFeed
import riders, regional, calibrate, twowheel, congestion, live, daily
import cv2
import numpy as np
import requests
from scipy.optimize import linear_sum_assignment

ROOT = Path(__file__).resolve().parent
WEB = ROOT / 'site' / 'dist'
CAM = json.loads((WEB/'cameras.json').read_text())
ROAD_LINKS = json.loads((WEB/'road-links.json').read_text())
PLACES = json.loads((WEB/'places.json').read_text())
PORT = 8765
LOCAL = f'http://127.0.0.1:{PORT}'
# Browser origins allowed to call the API through a local reverse proxy.
# ATLAS_ORIGINS='https://example.org https://other.example'
ORIGINS = {LOCAL, f'http://localhost:{PORT}', *os.environ.get('ATLAS_ORIGINS', '').split()}
WIB = dt.timezone(dt.timedelta(hours=7))
DEFAULT = [.24,.20,.72,.87]
COCO = {1:0, 3:0, 2:1, 7:2, 5:3}
cv2.setNumThreads(3)
LOCK = threading.RLock()
EXPORTS = threading.BoundedSemaphore(2)
state = {}
rotating, heartbeat = True, 0
continuous,paused=False,False
slots=1
pool=None
fleet_mode=False
direct_ids=live.direct(CAM)
source_clock=threading.local()
custom, assignments = {}, {}
# Playback never consumes a detector slot.
BACKGROUND_RATE = 5
DENSE_RATE, DENSE_STRIDE, DENSE_CPU = 12, 2, 3
# Learning progress per feed and failure counts per feed. Both survive a restart, see save().
evidence, backoff = {}, {}
history = ROOT/'counts.sqlite'
baseline=json.loads((ROOT/'calibration.json').read_text()) if (ROOT/'calibration.json').exists() else {}
automatic={int(k):v for k,v in baseline.items() if v.get('gate') and CAM[int(k)]['id']==v['id']}
collector=None
ROTATION_MODEL=rotation_model.load()
verifier=twowheel.Verifier() if twowheel.FILE.exists() else None

def profile_for(i):
    if i in custom:return 'manual',custom[i]
    if i==68:return 'antapani-v2',DEFAULT
    if i in automatic:return 'auto',automatic[i]['gate']
    return 'learning',None

def db():
    return sqlite3.connect(history,timeout=8)

def init():
    with db() as con:
        con.execute('CREATE TABLE IF NOT EXISTS lines (id INTEGER PRIMARY KEY, pts TEXT)')
        con.execute('CREATE TABLE IF NOT EXISTS counts (processed_wib TEXT, camera INTEGER, mode TEXT, seconds REAL, gate TEXT, a2w INT, acar INT, atruck INT, abus INT, b2w INT, bcar INT, btruck INT, bbus INT)')
        con.execute('CREATE TABLE IF NOT EXISTS learned (camera_id TEXT PRIMARY KEY, details TEXT)')
        con.execute('CREATE TABLE IF NOT EXISTS evidence (camera_id TEXT PRIMARY KEY, rows TEXT)')
        con.execute('CREATE TABLE IF NOT EXISTS latest (camera_id TEXT PRIMARY KEY, row TEXT)')
        con.execute('CREATE TABLE IF NOT EXISTS backoff (camera_id TEXT PRIMARY KEY, failures INT)')
        # One congestion estimate per analysed segment, for the daily road ranking.
        con.execute('CREATE TABLE IF NOT EXISTS roads (processed_wib TEXT, camera INTEGER, level TEXT, seconds REAL, stopped INT, queued INT)')
        daily.init(con)
        insights.init(con)
        saved={key:json.loads(v) for key,v in con.execute('SELECT * FROM learned')}
        for i,c in enumerate(CAM):
            if c['id'] in saved and i!=68:
                value=saved[c['id']]
                if value.get('gate'):automatic[i]=value
                else:automatic.pop(i,None)
        custom.update({i:json.loads(p) for i,p in con.execute('SELECT * FROM lines')})
        for row in con.execute('SELECT * FROM counts WHERE rowid IN (SELECT max(rowid) FROM counts GROUP BY camera)'):
            stamp,i,mode,seconds,line,*tally=row
            if i<len(CAM) and CAM[i].get('skip'):continue
            state[i]=dict(status='sampled',stamp=stamp,seconds=seconds,counts=tally,mode=mode,gate=json.loads(line))
        index={c['id']:i for i,c in enumerate(CAM) if not c.get('skip')}
        evidence.update({index[k]:json.loads(v) for k,v in con.execute('SELECT * FROM evidence') if k in index})
        backoff.update({index[k]:n for k,n in con.execute('SELECT * FROM backoff') if k in index})
        for i,n in backoff.items():
            if n>0:state[i]=dict(status='unavailable')
        now=time.time()
        for k,v in con.execute('SELECT * FROM latest'):
            row=json.loads(v)
            if k in index and live.holdable(row,now):state[index[k]]=row

def keepable(row,now):
    return row.get('status') in ('tracking','sampling','recent','held') and row.get('sourceTime') is not None \
        and row.get('windowCounts',row.get('counts')) is not None and -10<=now-row['sourceTime']<=live.HOLD

def save(now=None):
    """Write the last reading of each feed and the offline back-off. One transaction, so a crash keeps the previous copy."""
    now=time.time() if now is None else now
    with LOCK:rows=[(CAM[i]['id'],json.dumps({**r,'status':'recent'},default=float)) for i,r in state.items() if keepable(r,now)]
    failures=dict(pool.rotation.failures) if pool else dict(backoff)
    with db() as con:
        con.execute('DELETE FROM latest')
        con.executemany('INSERT INTO latest VALUES (?,?)',rows)
        con.execute('DELETE FROM backoff')
        con.executemany('INSERT INTO backoff VALUES (?,?)',[(CAM[i]['id'],n) for i,n in failures.items()])

def keep(i,rows):
    """Save a feed's partial learning, so a new turn or a restart continues from it."""
    rows=[list(r) for r in rows[-160:]]
    if rows==evidence.get(i):return
    with db() as con:con.execute('REPLACE INTO evidence VALUES (?,?)',(CAM[i]['id'],json.dumps(rows)))
    with LOCK:evidence[i]=rows

def forget(i):
    with db() as con:con.execute('DELETE FROM evidence WHERE camera_id=?',(CAM[i]['id'],))
    with LOCK:evidence.pop(i,None)

def learner(i,gate=None):
    """A learning tracker that starts from the feed's saved evidence. Later turns get new time windows."""
    tracker=Counter(gate or DEFAULT)
    tracker.learn=True
    rows=evidence.get(i,[])
    tracker.evidence=[list(r) for r in rows]
    tracker.window0=1+max((r[4] for r in rows if isinstance(r[4],int)),default=-1)
    return tracker

# Angkots and other minivans have no COCO class, so the detector calls them car, bus or truck from
# frame to frame. Use similar-depth cars to interpret mixed scores before track voting.
ANGKOT_SHARE=.35
# Small two-wheelers are easily missed. A person box is a candidate rider only.
TWO_WHEEL_SCORE=.10
RIDER_SCORE=.09
RIDERS=True
RIDER_SPEED=1.0
REPEAT_SECONDS=.45
BIG_VEHICLE=2.2

class Detections(list):
    """Retain six-value hits for the drawing and tracking code, plus detector-only evidence."""
    def __init__(self):
        super().__init__()
        self.bikes=set()
        self.large=set()
        self.confirmed=set()

class LineHits(Detections):
    """Fresh detections around the counting line, plus boxes elsewhere that were only followed."""
    def __init__(self,found,followed):
        super().__init__()
        self.extend(found)
        self.bikes,self.large,self.confirmed=set(found.bikes),set(found.large),set(found.confirmed)
        self.extend(b for b in followed if not any(overlap(a,b)>.3 for a in found))
        self.followed=range(len(found),len(self))

def overlap(a,b):
    w=min(a[0]+a[2]/2,b[0]+b[2]/2)-max(a[0]-a[2]/2,b[0]-b[2]/2)
    h=min(a[1]+a[3]/2,b[1]+b[3]/2)-max(a[1]-a[3]/2,b[1]-b[3]/2)
    return 0. if w<=0 or h<=0 else w*h/(a[2]*a[3]+b[2]*b[3]-w*h)

def angkots_as_cars(hits,car_scores):
    """Compare heavy candidates with the median car footprint at similar road depth."""
    cars=[(y+h/2,w*h) for x,y,w,h,k,p in hits if k==1 and p>=.35]
    out=Detections()
    for (x,y,w,h,k,p),car in zip(hits,car_scores):
        if k in (2,3):
            near=[area for foot,area in cars if abs(foot-(y+h/2))<=max(.08,h*.45)]
            if near and w*h>=BIG_VEHICLE*float(np.median(near)):
                out.large.add(len(out))
            elif car>=ANGKOT_SHARE*p:
                k=1
        out.append((x,y,w,h,k,p))
    return out

def rider_pair(person,bike):
    """Only merge a person centred over a bike, not the next rider in the lane."""
    x,y,w,h=person[:4]
    u,v,bw,bh=bike[:4]
    return (abs(x-u)<.36*max(w,bw) and -.1*bh<v-y<.8*h and
            y+h/2>v-bh/2 and .35<w/bw<2.2)

def decode(rows,dw,dh,sparse=False):
    # Keep the detector's raw scores unchanged for the trained Antapani model.
    if not len(rows):return Detections()
    cat=rows[:,4:].argmax(axis=1)
    scores=rows[:,4:].max(axis=1)
    bike_min,person_min=(.05,.05) if sparse else (TWO_WHEEL_SCORE,RIDER_SCORE)
    keep=(scores>.19)|(((cat==1)|(cat==3))&(scores>bike_min))
    if RIDERS:keep|=(cat==0)&(scores>person_min)
    rows,cat,scores=rows[keep],cat[keep],scores[keep]
    if not len(rows):return Detections()
    boxes=rows[:,:4].copy()
    boxes[:,:2]-=boxes[:,2:]/2
    hits,car,people,bikes=[],[],[],set()
    for i in np.array(cv2.dnn.NMSBoxes(boxes.tolist(),scores.tolist(),min(.19,bike_min,person_min),.48)).flatten():
        k=COCO.get(cat[i])
        x,y,w,h=rows[i,:4]/[dw,dh,dw,dh]
        if not (0<x<1 and 0<y<1 and w>0 and h>0):continue
        p=float(scores[i])
        if cat[i]==0 and RIDERS:
            people.append((x,y,w,h,0,p))
            continue
        if k is None:continue
        if k==0:bikes.add(len(hits))
        hits.append((x,y,w,h,k,p))
        car.append(float(rows[i,6]))
    out=angkots_as_cars(hits,car)
    out.bikes=bikes
    for person in people:
        if any(rider_pair(person,hits[i]) for i in bikes):continue
        out.append(person)
    # Rider boxes sit above the seat, while a bare motorcycle box sits below.
    # Align their centres so swapping labels does not jump across the counting line.
    for i,(x,y,w,h,k,p) in enumerate(out):
        if k==0:
            out[i]=(x,min(.999,max(.001,y+(-.10 if i in bikes else .22)*h)),w,h,k,p)
    return out

DETECTORS={'original':('yolo11n.onnx',640,640),'fast':('rect512.onnx',512,384)}
# The fast model at the same scale on a quarter of the picture, for quick looks around the counting line.
LINE_MODEL=('line256.onnx',256,192)

def letterbox(image,buffer,blob,dw,dh,lift=False):
    cv2.resize(image,(dw,dh),dst=buffer[:dh,:dw])
    if lift:
        view=buffer[:dh,:dw]
        cv2.LUT(view,NIGHT_LUTS[lift],dst=view)
    np.multiply(buffer[:,:,::-1].transpose(2,0,1),np.float32(1/255.),out=blob[0])

# Concave shadow lift with a taper at the highlights. Black and white stay fixed.
def shadow_curve():
    x=np.arange(256)/255.
    return np.round(255*(x+.55*x*(1-x)**2)).astype(np.uint8)

SHADOW_LUT=shadow_curve()
# Compress the bright end and lift the road in the same 8-bit lookup.
# Only the resized detector input is changed, never the video or quality probe.
def night_curve():
    x=np.arange(256)/255.
    return np.round(255*(x+.67*x*(1-x)**2-.127*x**3)).astype(np.uint8)

LIFT,GLARE,DARK=1,2,3
DARK_LUT=night_curve()
# Well-lit streets keep their existing midtones. Roll off only intense lights.
GLARE_LUT=np.minimum(SHADOW_LUT, np.round(196+.65*(np.arange(256)-196)).astype(np.uint8))

NIGHT_LUTS={LIFT:SHADOW_LUT, GLARE:GLARE_LUT, DARK:DARK_LUT}

def night_hours(source_time):
    return not 6<=dt.datetime.fromtimestamp(source_time,WIB).hour<18

def night_settings(frame,source_time):
    """Probe once per segment, before letterboxing. Use Bandung time on any host."""
    if not night_hours(source_time):return False,False
    gray=cv2.cvtColor(cv2.resize(frame,(96,64)),cv2.COLOR_BGR2GRAY)
    median=np.median(gray)
    # A well-lit view needs no correction. Do not amplify a blank feed.
    if median>96 or gray.std()<6:return False,False
    if median>=80:return True,False
    shadows=cv2.countNonZero(cv2.inRange(gray,0,35))/gray.size
    if median<48 or shadows>.30:return True,DARK
    # Leave low-contrast street lighting alone unless the view also has bright lamps.
    glare=shadows>=.05 and cv2.countNonZero(cv2.inRange(gray,225,255))>=.01*gray.size
    return True,GLARE if glare else LIFT

class Detector:
    def __init__(self,shared=None,provider='CPUExecutionProvider',threads=3,profile='original'):
        self.buffer=self.line_buffer=None
        self.profile=shared.profile if shared is not None else profile
        if shared is not None:
            self.session,self.key,self.line_session=shared.session,shared.key,shared.line_session
            self.width,self.height=shared.width,shared.height
            return
        filename,self.width,self.height=DETECTORS[self.profile]
        model=str(ROOT/filename)
        self.session=self.line_session=None
        try:
            import onnxruntime as ort
            opts=ort.SessionOptions()
            opts.intra_op_num_threads=threads
            opts.add_session_config_entry('session.intra_op.allow_spinning','0')
            self.session=ort.InferenceSession(model,sess_options=opts,providers=[provider])
            if self.session.get_providers()[0]!=provider:raise RuntimeError('Requested inference provider unavailable')
            model_input=self.session.get_inputs()[0]
            if model_input.shape!=[1,3,self.height,self.width]:
                raise ValueError(f'Incorrect input size for {filename}')
            self.key=model_input.name
            if self.profile=='fast':
                self.line_session=ort.InferenceSession(str(ROOT/LINE_MODEL[0]),sess_options=opts,providers=[provider])
        except ImportError:
            self.net=cv2.dnn.readNetFromONNX(model)
    def __call__(self,frame,rotation=None,*,lift=False):
        h,w=frame.shape[:2]
        factor=min(self.width/w,self.height/h)
        dw,dh=max(1,round(w*factor)),max(1,round(h*factor))
        # Each detector owns its buffers even when threads share a session.
        if self.buffer is None:
            self.buffer=np.empty((self.height,self.width,3),np.uint8)
            self.blob=np.empty((1,3,self.height,self.width),np.float32)
            self.last_size=None
        if self.last_size!=(dw,dh):
            self.buffer.fill(114)
            self.last_size=(dw,dh)
        blob=self.blob
        letterbox(frame,self.buffer,blob,dw,dh,lift)
        if self.session:
            rows=self.session.run(None,{self.key:blob})[0][0].T
        else:
            self.net.setInput(blob)
            rows=self.net.forward()[0].T
        # Reject background anchors before gathering the class vectors.
        confidence=rows[:,4:].max(axis=1)
        proposals=rows[confidence>.04]
        self.raw=np.column_stack([proposals[:,:4],proposals[:,4:].argmax(axis=1),
            proposals[:,4:].max(axis=1),proposals[:,[4,5,6,7,9,11]]]).astype(float)
        self.raw[:,:4]*=[640/dw,480/dh,640/dw,480/dh]
        hits=decode(proposals,dw,dh,sparse=rotation is not None)
        if rotation is not None:rotation.refine(frame,hits)
        return hits
    def near_line(self,frame,center,followed,rotation=None,*,lift=False):
        """Detect again only around the counting line using the existing crop model.

        Costs about a quarter of a full detection. Boxes elsewhere keep their followed positions.
        """
        if self.line_session is None:return followed
        width,height=LINE_MODEL[1:]
        H,W=frame.shape[:2]
        factor=min(self.width/W,self.height/H)
        # Spend the same 256px input on a closer look at small, poorly lit riders.
        # Do not zoom low-resolution sources beyond their native resolution.
        if lift==DARK and rotation is not None and factor<1:
            factor=min(1.,factor*1.25)
        w,h=min(W,int(width/factor)),min(H,int(height/factor))
        left=int(min(max(0,center[0]*W-w/2),W-w))
        top=int(min(max(0,center[1]*H-h/2),H-h))
        if self.line_buffer is None:
            self.line_buffer=np.empty((height,width,3),np.uint8)
            self.line_blob=np.empty((1,3,height,width),np.float32)
        self.line_buffer.fill(114)
        dw,dh=min(width,round(w*factor)),min(height,round(h*factor))
        letterbox(frame[top:top+h,left:left+w],self.line_buffer,self.line_blob,dw,dh,lift)
        rows=self.line_session.run(None,{self.key:self.line_blob})[0][0].T
        rows=rows[rows[:,4:].max(axis=1)>.04]
        # A vehicle cut off by the window has a wrong centre. Leave it to the full detection.
        x,y,bw,bh=rows[:,:4].T
        rows=rows[((x-bw/2>2)|(left==0))&((x+bw/2<dw-2)|(left+w>=W))
                  &((y-bh/2>2)|(top==0))&((y+bh/2<dh-2)|(top+h>=H))]
        rows[:,:2]+=[left*factor,top*factor]
        found=decode(rows,max(1,round(W*factor)),max(1,round(H*factor)),sparse=rotation is not None)
        if rotation is not None:rotation.refine(frame,found)
        return LineHits(found,followed)

class Counter:
    """Match short vehicle tracks by predicted center and size.
    A is the positive normal of the drawn line. A track can cross once.
    """
    def __init__(self,gate,rotation=None):
        self.rotation=rotation
        self.night=False
        self.start=np.array(gate[:2])
        self.axis=np.array(gate[2:])-self.start
        self.length=np.linalg.norm(self.axis)
        self.normal=np.array([self.axis[1],-self.axis[0]])/self.length
        self.tracks=[]
        self.learn=False
        self.evidence=[]
        self.window0=0
        self.counts=[0]*8
        self.current=[]
        self.recent_bikes=[]
    def clear(self):
        self.tracks.clear()
        self.current.clear()
        self.recent_bikes.clear()

    def near_gate(self,box):
        x,y,w,h=box[:4]
        dx,dy=x-self.start[0],y-self.start[1]
        distance=abs(dx*self.normal[0]+dy*self.normal[1])
        along=(dx*self.axis[0]+dy*self.axis[1])/self.length
        return distance<=max(.035,.5*max(w,h)) and -.02<=along<=self.length+.02
    @staticmethod
    def observe(track,hits,j):
        # A propagated box is useful for motion, but adds no new class evidence.
        if isinstance(hits,live.FlowHits) or isinstance(hits,LineHits) and j in hits.followed:return
        k,p=hits[j][4:]
        track['classes'][k]+=p
        track['support'][k]+=1
        track['peak'][k]=max(track['peak'][k],p)
        if isinstance(hits,Detections):
            track['bike']+=int(j in hits.bikes)
            track['large']+=int(j in hits.large)
            if j in hits.confirmed:track['confirmed'][k]+=1

    @staticmethod
    def classify(a):
        if not any(a['support']):return None
        kind=a['classes'].index(max(a['classes']))
        if kind==0:
            # With sparse inference, require a long trajectory for very weak boxes.
            if a['peak'][0]<.15 and a['support'][0]<3:
                if a['n']<3 or np.linalg.norm(a['p']-a['origin'])<1.25*a['h']:return None
            # Slow, repeatedly detected motorcycles may be crawling in a queue.
            if RIDERS and a['bike']<2 and np.linalg.norm(a['v'])<RIDER_SPEED*a['h']:return None
        elif kind in (2,3):
            # A weak heavy label often comes from a minivan. Wait for independent
            # observations and require either scale or strong, consistent scores.
            support=a['support'][kind]
            if support<2 and a['peak'][kind]<.7:
                return 1 if a['support'][1] else None
            # Mixed car/heavy tracks are common on angkots. Require a clear
            # margin over repeated car votes. Pickups may be car-sized.
            if a['support'][1]>=2 and a['classes'][kind]<1.5*a['classes'][1]:return 1
            minimum=.35 if kind==2 and a['support'][1]<=1 else .45
            if not a['large'] and not a['confirmed'][kind] and a['peak'][kind]<minimum:return 1
        return kind

    def repeated_bike(self,side,when,at,gap,peak):
        for _,direction,t,u,g in self.recent_bikes:
            if side!=direction:continue
            dt,dx=abs(when-t),abs(at-u)
            if dt<.16 and dx<min(gap,g):return True
            # Frequent looks at the line often give the rider and the bike a track each.
            if self.rotation is not None and dt<REPEAT_SECONDS and dx<2*max(gap,g):return True
            # In glare, a rider and the bike can have displaced centres. Only
            # merge simultaneous boxes or a weak trailing fragment of a track.
            if self.night and dx<1.9*min(gap,g):
                if dt<.06 or (peak<.10 and 0<when-t<.28):return True
        return False

    def step(self,now,hits):
        # At 5 fps a single missed detector pass can leave a 0.8 s gap.
        # Hold only confirmed motorcycles moving towards the line for that gap.
        tracks=self.tracks=[a for a in self.tracks if now-a['time']<.7 or (
            self.night and self.rotation is not None and now-a['time']<=.85
            and not a['done'] and a['k']==0 and a['bike'] and a['support'][0]>=2
            and not sum(a['support'][1:]) and a['side']*(a['v']@self.normal)<0
            and self.near_gate((*a['p'],a['w'],a['h'])))]
        score=np.zeros((len(tracks),len(hits)))
        for i,a in enumerate(tracks):
            delta=now-a['time']
            px,py=a['p']+delta*a['v']
            for j,(x,y,w,h,k,p) in enumerate(hits):
                # Never bridge glare to a different lane, a person-only fragment or a car.
                if delta>=.7 and (k!=0 or not isinstance(hits,Detections) or j not in hits.bikes
                        or math.hypot(px-x,py-y)>min(.055,.65*a['h'])
                        or not .6<h/a['h']<1.7):
                    score[i,j]=2
                    continue
                size=abs(math.log(w/a['w']))+abs(math.log(h/a['h']))
                score[i,j]=math.hypot(px-x,py-y)/(.024+delta*.21+.12*w)+size*.26+.42*((k==0)!=(a['k']==0))
        matched={j:tracks[i] for i,j in zip(*linear_sum_assignment(np.minimum(score,1.32))) if score[i,j]<1.32}
        # Keep the preview in the same order as the detector's boxes.
        self.current=[]
        for j,(x,y,w,h,k,p) in enumerate(hits):
            pos=np.array([x,y])
            d=np.dot(pos-self.start,self.normal)
            side=1 if d>.006 else -1 if d<-.006 else 0
            if j not in matched:
                votes=np.zeros(4);votes[k]=p
                tracks.append(dict(p=pos,v=np.zeros(2),w=w,h=h,k=k,time=now,side=side,anchor=pos,anchor_time=now,pending=None,votes=votes,n=1,origin=pos,done=False,path=[pos],start_time=now,
                                   classes=[0.]*4,support=[0]*4,peak=[0.]*4,bike=0,large=0,confirmed=[0]*4))
                self.current.append(tracks[-1])
                self.observe(tracks[-1],hits,j)
                continue
            a=matched[j]
            self.current.append(a)
            self.observe(a,hits,j)
            a['votes'][k]+=p
            a['n']+=1
            a.update(v=.4*a['v']+.6*(pos-a['p'])/max(.001,now-a['time']),p=pos,w=w,h=h,time=now,k=k)
            if self.learn and len(a['path'])<48:
                a['path'].append(pos)
                if a['n']>=5 and max(a['votes'])/a['n']>=.28:
                    row=calibrate.segment(a['path'],self.window0+int(a['start_time']//2))
                    if row:
                        if 'sample' in a:self.evidence[a['sample']]=row
                        else:
                            a['sample']=len(self.evidence)
                            self.evidence.append(row)
            if a['done'] or not side:continue
            # Intersect the trajectory with the finite gate. Confirmation may
            # occur after a vehicle has already passed one of its endpoints.
            if side*a['side']<0:
                prev=a['anchor']
                before=np.dot(prev-self.start,self.normal)
                fraction=before/(before-d)
                point=prev+fraction*(pos-prev)
                along=np.dot(point-self.start,self.axis)
                returned=a['pending'] is not None
                a['pending']=None
                if not returned and 0<along<self.length**2:
                    when=a['anchor_time']+fraction*(now-a['anchor_time'])
                    a['pending']=(side,when,along/self.length)
            a.update(side=side,anchor=pos,anchor_time=now)
            if a['pending']:
                crossed,when,at=a['pending']
                distance=np.linalg.norm(pos-a['origin'])
                kind=self.classify(a) if a['n']>=3 and distance>.022 else None
                # A fast rider can cross in just two samples during rotation.
                # Only recover pure two-wheeler tracks with sustained movement.
                if (kind is None and self.rotation is not None and k==0 and a['support'][0]
                        and not sum(a['support'][1:]) and distance>.012
                        and now-a['start_time']>=.14 and distance>(now-a['start_time'])*h
                        and self.rotation.accepts(a,self.normal)):
                    kind=0
                if kind is None:continue
                # A rider beside a headlight can briefly be classified as a car.
                # Only override that one weak vote on a narrow, fast track.
                if (self.night and kind==1 and a['support'][1]==1 and a['peak'][1]<.32
                        and (a['bike'] or a['support'][0]>=2 or a['peak'][0]>=.15) and w<.50*h
                        and distance>(now-a['start_time'])*h):
                    kind=0
                if kind==0:
                    # A rider and bike can fragment into two tracks. Suppress a repeated
                    # crossing only at the same place, time and direction.
                    gap=.46*min(w,h)
                    self.recent_bikes=[r for r in self.recent_bikes if now-r[0]<1.]
                    if self.repeated_bike(crossed,when,at,gap,a['peak'][0]):
                        a['done']=True
                        continue
                    self.recent_bikes.append((now,crossed,when,at,gap))
                index=(0 if crossed>0 else 4)+kind
                a['counted_kind']=kind
                self.counts[index]+=1
                if hasattr(self,'record'):self.record(index,when)
                a['done']=True

    def preview_kind(self,index):
        """Only label a tracked vehicle once it has enough evidence."""
        a=self.current[index]
        if a['done']:return a.get('counted_kind')
        if a['n']<2:return None
        return self.classify(a)

class Antapani:
    """The camera-specific model replaces two-wheeler counts only."""
    def __init__(self,detector='original'):
        filename='riders-fast.json' if detector=='fast' else 'riders.json'
        self.riders=riders.RiderModel(json.loads((ROOT/filename).read_text()))
        self.gates=[Counter(np.array(g)/[640,480,640,480]) for g in riders.LINES]
        self.counts=[0]*8
        self.flash=[]
    def clear(self):
        self.riders.reset()
        for gate in self.gates:gate.clear()
        self.flash.clear()
    def step(self,t,hits,raw):
        for j,g in enumerate(self.gates):
            g.step(t,hits)
            self.counts[j*4+1:j*4+4]=g.counts[j*4+1:j*4+4]
        self.flash=[e for e in self.flash if t-e[0]<.45]
        events=self.riders.step(t,raw)
        for far,when,cross,p in events:
            self.counts[0 if far else 4]+=1
            self.flash.append((t,250 if far else cross,cross if far else 345))
        return events

def fetch(url,maxbytes,*,timeout=(5,9)):
    parts=urlsplit(url)
    if not regional.permitted(url):
        raise ValueError('Unsupported source')
    with requests.get(url,stream=True,timeout=timeout,allow_redirects=False) as r:
        if r.status_code!=200:raise ValueError('HTTP '+str(r.status_code))
        if parts.path.endswith('.ts'):
            source_clock.end=time.time()
            if 'Last-Modified' in r.headers and 'Date' in r.headers:
                dates=[email.utils.parsedate_to_datetime(r.headers[v]) for v in ('Date','Last-Modified')]
                source_clock.end-=max(0,(dates[0]-dates[1]).total_seconds())
        data=bytearray()
        for chunk in r.iter_content(65536):
            data.extend(chunk)
            if len(data)>maxbytes:raise ValueError('Segment too large')
        if parts.path.endswith(('.ts','.m3u8')) and 'Last-Modified' in r.headers and 'Date' in r.headers:
            dates=[email.utils.parsedate_to_datetime(r.headers[v]) for v in ('Date','Last-Modified')]
            if (dates[0]-dates[1]).total_seconds()>150:raise ValueError('Stale source')
        return bytes(data)

def probe_playlist(i):
    """Resolve a failed directory feed without ever downloading its video."""
    def manifest(url,limit):
        if urlsplit(url).path.endswith('.ts'):raise ValueError('Expected playlist')
        return fetch(url,limit,timeout=(2,3))
    return regional.latest(CAM[i],manifest)

def latest(i):
    return regional.latest(CAM[i],fetch)

# Decode on the video chip when OpenCV's FFmpeg build supports it (--hw-decode).
HW_DECODE=False
def open_video(path):
    if HW_DECODE:
        cap=cv2.VideoCapture(path,cv2.CAP_FFMPEG,[cv2.CAP_PROP_N_THREADS,1,cv2.CAP_PROP_HW_ACCELERATION,cv2.VIDEO_ACCELERATION_ANY])
        if cap.isOpened():return cap
        cap.release()
    return cv2.VideoCapture(path,cv2.CAP_FFMPEG,[cv2.CAP_PROP_N_THREADS,1])

def active():
    return not paused and (continuous or (heartbeat>0 and time.monotonic()-heartbeat<25))
def stamp():
    return dt.datetime.now(WIB).isoformat(timespec='seconds')
def process(i,mode,model,external=None,sink=None):
    for wait in segments(i,mode,model,external,sink):
        if wait:time.sleep(wait)

# Where each camera showed vehicles standing still through a whole turn, kept between visits.
SPOTS={}

def extra_visit(i,mode):
    """True for a congested road's second visit in one pass. It updates the map, but leaves the daily ranking and the memory of
    parked vehicles alone: both count visits, and would take a long standstill for more jams or for parked cars."""
    return mode=='parallel' and pool is not None and i in pool.rotation.extra

def parked_spots(i,mode):
    spots=SPOTS.setdefault(i,[])
    return [list(s) for s in spots] if extra_visit(i,mode) else spots

def segments(i,mode,model,external=None,sink=None):
    profile,gate=profile_for(i)
    def wanted():
        if (profile,gate)!=profile_for(i):return False
        if external is not None:return external()
        return active() and rotating
    calibrated=profile=='antapani-v2'
    learning=profile=='learning'
    # One immutable pair per camera turn; never change weights mid-track.
    rotation_model_for_turn,check_bikes=collector.current if collector else (ROTATION_MODEL,verifier)
    rotation=rotation_model_for_turn if (not calibrated and not learning and mode in ('rotation','parallel','server')
        and BACKGROUND_RATE==5 and getattr(model,'profile',None)=='fast') else None
    if rotation is None:check_bikes=verifier
    tracker=Antapani(getattr(model,'profile','original')) if calibrated else learner(i,gate) if learning else Counter(gate or DEFAULT,rotation=rotation)
    motion=congestion.Movement(spots=parked_spots(i,mode))
    camera_quality=FrameQuality() if mode=='parallel' else None
    window=live.Window()
    candidate=None
    last_fit=0
    elapsed=0.
    last=None
    previous_end=0
    changed=time.monotonic()
    while wanted():
        seq,url=latest(i)
        if seq==last:
            if time.monotonic()-changed>50:raise ValueError('Stream stopped')
            yield 2
            continue
        gap=0 if last is None else max(0,seq-last-1)
        if last is not None and (seq!=last+1 or time.time()-previous_end>live.FRESH):
            if mode=='parallel':
                camera_quality=FrameQuality()
                tracker=Antapani(getattr(model,'profile','original')) if calibrated else learner(i,gate) if learning else Counter(gate or DEFAULT,rotation=rotation)
                elapsed=0.
                last_fit=0
            window=live.Window(tracker.counts)
            motion=congestion.Movement(spots=parked_spots(i,mode))
            tracker.clear()
        changed=time.monotonic()
        last=seq
        before=tracker.counts.copy()
        prev=elapsed
        measured=None
        guard=None
        with tempfile.NamedTemporaryFile(suffix='.ts') as f:
            source_clock.end=time.time()
            payload=fetch(url,32*1024*1024)
            previous_end=source_clock.end
            if time.time()-previous_end>live.FRESH:raise ValueError('Delayed segment')
            if not wanted():return
            if sink and sink.duplicate(i,payload):
                tracker.clear()
                continue
            f.write(payload);f.flush()
            del payload
            cap=open_video(f.name)
            fps=cap.get(cv2.CAP_PROP_FPS)
            if not 1<=fps<=100:fps=25.
            duration=cap.get(cv2.CAP_PROP_FRAME_COUNT)/fps
            if not 0<duration<120:duration=0.
            rate=6 if calibrated else BACKGROUND_RATE
            n=decoded=last_sample=0
            night=lift=False
            fast_mode=mode=='parallel' and rotating
            fast=live.Interframe(rotation=rotation) if not calibrated and fast_mode else None
            line_center=tracker.start+tracker.axis/2 if fast and rotation is not None else None
            started=time.monotonic()
            try:
                while wanted() and cap.grab():
                    n+=1
                    elapsed=prev+n/fps
                    if n>1 and int((n-1)*rate/fps)==int((n-2)*rate/fps):continue
                    ok,frame=cap.retrieve()
                    if not ok:continue
                    if mode=='parallel':
                        time.sleep(max(0,started+(n-1)/fps-time.monotonic()))
                    source_time=previous_end-max(0,duration-n/fps)
                    if time.time()-previous_end>live.FRESH:raise ValueError('Decode falling behind')
                    if not decoded:
                        night,lift=night_settings(frame,source_time)
                        # The dedicated counter and line fitter expect original detector scores.
                        if calibrated or learning:lift=False
                        motion.night=night
                        if not calibrated:tracker.night=night
                        if camera_quality and not learning and night_hours(source_time):
                            guard=NightZero(gate or DEFAULT)
                    quality=camera_quality.sample(frame,elapsed,guard) if camera_quality else None
                    if quality and quality['reason']=='frozen':
                        # Discard this segment before inserting its counts or level.
                        raise ValueError('Frozen video')
                    decoded+=1
                    if fast:
                        hits=fast.step(model,check_bikes,frame,rate,False,None if learning else tracker.near_gate,
                                       night=night and not learning,lift=lift,line=line_center)
                    else:
                        options={'rotation':rotation} if rotation is not None else {}
                        if lift:options['lift']=lift
                        hits=model(frame,**options)
                    if collector and rotation is not None and type(hits) is Detections:
                        collector.offer(CAM[i]['id'],night,frame,model.raw)
                    if calibrated:tracker.step(elapsed,hits,model.raw)
                    else:
                        if fast is None and check_bikes is not None:check_bikes.add(frame,model.raw,hits)
                        tracker.step(elapsed,hits)
                        if learning and elapsed-last_fit>=1:
                            last_fit=elapsed
                            candidate=calibrate.fit(tracker.evidence[-80:],frame.shape[0]/frame.shape[1])
                            if candidate:break
                    road=None
                    if not learning:
                        road=motion.step(elapsed,tracker.gates[0] if calibrated else tracker,frame)
                        if road and quality:
                            normal=pool.rotation.normal(i,source_time) if pool else None
                            road=measured=insights.measured_road(road,source_time,quality,normal)
                        elif road:road=measured={**road,'observed':round(source_time,2)}
                        # Until this turn has enough tracks, keep the camera's last congestion estimate.
                        else:road=live.carry_road(state.get(i),time.time())
                    window_seconds,window_counts=window.sample(source_time,tracker.counts,(n-last_sample)/fps)
                    last_sample=n
                    with LOCK:
                        state[i]=dict(detectorStride=fast.stride if fast else 1,windowSeconds=window_seconds,windowCounts=None if learning else window_counts,road=road,sourceTime=round(source_time,2),status='tracking' if mode=='server' else 'sampling',stamp=stamp(),seconds=round(elapsed,1),counts=None if learning else tracker.counts.copy(),mode=mode,gate=gate,profile=profile,tracks=len(tracker.evidence) if learning else 0)
                        if quality:state[i]['quality']=quality
                        if guard and tracker.counts==before:
                            # No provisional zero in the API, last readings or offline favorites.
                            state[i].update(windowCounts=None,zeroReason='checking')
            finally:
                cap.release()
                if decoded:del frame
                fast=None
        if not decoded and wanted():raise ValueError('Video unavailable')
        if learning:
            if candidate and wanted():
                candidate.update(id=CAM[i]['id'],repeat=0)
                with db() as con:
                    con.execute('REPLACE INTO learned VALUES (?,?)',(CAM[i]['id'],json.dumps(candidate)))
                with LOCK:automatic[i]=candidate
                forget(i)
                return
            if len(tracker.evidence)>160:
                tracker.clear()
                tracker.evidence=tracker.evidence[-50:]
            keep(i,tracker.evidence)
            if mode=='rotation':break
            if mode=='parallel':yield .2
            continue
        rejected=None
        if guard and decoded and tracker.counts==before:
            rejected=guard.reason()
            with LOCK:
                if rejected:
                    state[i]['zeroReason']=rejected
                    # Do not dilute a later rate with rejected seconds.
                    window=live.Window(tracker.counts)
                else:
                    state[i].pop('zeroReason',None)
                    state[i]['windowCounts']=window_counts
        if sink:
            if elapsed>prev and wanted():
                actual=[[x/640,y/480,u/640,v/480] for x,y,u,v in riders.LINES] if calibrated else gate
                sink.commit(i,actual,round(elapsed-prev,3),[v-u for v,u in zip(tracker.counts,before)],gap,decoded)
            continue
        if elapsed>prev and (not rejected or measured):
            with db() as con:
                if not rejected:
                    con.execute('INSERT INTO counts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                        (stamp(),i,mode,round(elapsed-prev,3),json.dumps([[x/640,y/480,u/640,v/480] for x,y,u,v in riders.LINES] if calibrated else gate),*[v-u for v,u in zip(tracker.counts,before)]))
                if measured and not extra_visit(i,mode):
                    con.execute('INSERT INTO roads VALUES (?,?,?,?,?,?)',(stamp(),i,measured['level'],measured['seconds'],measured['stopped'],measured['queued']))
        if mode=='rotation':break
        if mode=='parallel':yield .2

# The viewer can read current measurements but cannot alter the scheduler.
relay=playback.Relay(CAM,fetch)
PUBLIC_FILES=frozenset("""
    manifest.webmanifest sw.js pwa.js pwa.css offline.html
    icon-192.png icon-512.png icon-maskable.png apple-touch-icon.png
    atlas.html styles.css i18n.js app.js atlas.js view.js insights.js labels.js landmarks.js daily.js vehicles.js player.js
    cameras.json road-links.json places.json manrope.woff2 manrope-license.txt
    maplibre-gl.css maplibre-gl.js maplibre-license.txt leaflet.css leaflet.js
    leaflet-license.txt leaflet.markercluster.js MarkerCluster.css cluster-license.txt
    hls.light.min.js hls-license.txt landmark3d.js three-license.txt
""".split())
# Detailed landmark models and the three.js build carry a content hash in their name, so a new version is a new name.
# Their files are found in the site folder: a new model needs its file and nothing here.
HASHED=re.compile(r'^[a-z0-9-]+(?:\.min)?\.[0-9a-f]{8}\.(?:glb|js)$')
PUBLIC_FILES|={p.name for p in WEB.iterdir() if HASHED.match(p.name)}

# Both / and /atlas show the map.
PAGES={'/':'atlas.html','/atlas':'atlas.html'}


def public_status(rows, now, *, rotation=False):
    fields=('status','counts','seconds','road','stamp','sourceTime','age','quality','zeroReason')
    # Measured cameras can also be waiting for their next scheduled turn.
    queued=[i for i in direct_ids if rows.get(i,{}).get('status') in
            (None,'queued','held','recent','sampled')] if rotation else []
    result=dict(version=2,now=now,queued=queued,states={
        i:{key:row[key] for key in fields if key in row}
        for i,row in rows.items() if row.get('status')!='queued'
    })
    # Playback evidence is independent of decoder health. Never trigger a turn
    # from a viewer, or treat a cached playlist as proof of live video.
    for i,seen in relay.video_seen.copy().items():
        row=result['states'].get(i)
        if row and row['status']=='unavailable' and 0<=now-seen<=live.FRESH:
            row['videoAvailable']=True
    if rotation and pool and pool.rotation.last_pass is not None:
        result['passSeconds']=round(pool.rotation.last_pass)
    return result


feed=StatusFeed()

def dashboard_snapshot():
    with LOCK:
        now=time.time()
        rows=live.clean(state,now)
    return public_status(rows,now,rotation=rotating and active())


# The limit for sending a whole reply. It covers the whole send, so a slow reader gets longer than a quiet client does.
SEND_TIMEOUT=60

class Handler(BaseHTTPRequestHandler):
    # Without this, a client that stalls keeps its thread for ever, and enough of them leave none to answer anyone.
    timeout=10
    def log_message(self,*a):pass
    def allowed(self):
        return self.headers.get('Host') in ('127.0.0.1:8765','localhost:8765') and self.headers.get('Origin',LOCAL) in ORIGINS
    def static(self,path):
        """A page file that any origin may load, such as the font a public proxy's page requests."""
        name=PAGES.get(path) or path.lstrip('/')
        return self.command=='GET' and name in PUBLIC_FILES and (WEB/name).is_file()
    def host_allowed(self):
        return self.headers.get('Host') in ('127.0.0.1:8765','localhost:8765')
    def send(self,obj=b'',mime='application/json',code=200,extra=(),cache='no-store'):
        if not isinstance(obj,bytes):obj=json.dumps(obj).encode()
        self.send_response(code)
        if self.headers.get('Origin') in ORIGINS:
            self.send_header('Access-Control-Allow-Origin',self.headers['Origin'])
            self.send_header('Access-Control-Allow-Methods','GET,OPTIONS')
            self.send_header('Access-Control-Allow-Headers','Content-Type')
            self.send_header('Access-Control-Allow-Private-Network','true')
        self.send_header('Content-Type',mime)
        self.send_header('Cache-Control',cache)
        for name,value in extra:self.send_header(name,value)
        self.send_header('Content-Length',str(len(obj)))
        self.end_headers()
        try:
            self.connection.settimeout(SEND_TIMEOUT)
            self.wfile.write(obj)
        except OSError:pass
    def do_OPTIONS(self):
        self.send(code=204 if self.allowed() else 403)
    def do_POST(self):
        if self.path!='/incidents':
            return self.send(code=405)
        if (not self.host_allowed() or self.headers.get('Sec-Fetch-Site')!='same-origin'
                or not self.headers.get('Origin') or self.headers.get('X-Atlas-Report')!='1'):
            return self.send(code=403)
        if self.headers.get_content_type()!='application/json' or self.headers.get('Transfer-Encoding'):
            return self.send(code=400)
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=2048:return self.send(code=413)
            data=json.loads(self.rfile.read(size))
            code=incidents.submit(incidents.database(history),CAM,data,int(time.time()))
        except (ValueError,RecursionError):return self.send(code=400)
        except (sqlite3.Error,OSError):return self.send(code=503)
        self.send(code=code)
    def serve_public(self,path):
        if path=='/incidents':
            try:return self.send(incidents.snapshot(incidents.database(history),CAM))
            except (sqlite3.Error,OSError):return self.send(code=503)
        if path.startswith('/live/'):
            return relay.serve(path,self.send)
        if self.static(path):
            name=PAGES.get(path) or path.lstrip('/')
            if name=='manifest.webmanifest':mime='application/manifest+json'
            elif name.endswith('.js'):mime='text/javascript'
            elif name.endswith('.glb'):mime='model/gltf-binary'
            else:mime=mimetypes.guess_type(name)[0] or 'application/octet-stream'
            # Only a name with a content hash may be kept: it can never change. Everything else is fetched fresh.
            return self.send((WEB/name).read_bytes(),mime,cache='public, max-age=31536000, immutable' if HASHED.match(name) else 'no-store')
        self.send(code=404)
    def do_GET(self):
        global heartbeat
        path=urlsplit(self.path).path
        # Browsers send Origin with font requests, so page files only need a local Host.
        if not self.allowed() and not (self.static(path) and self.host_allowed()):return self.send(code=403)
        if path=='/status':
            if self.headers.get('Sec-Fetch-Dest','empty')=='empty':heartbeat=time.monotonic()
            since=parse_qs(urlsplit(self.path).query).get('since')
            if since:return self.send(feed.response(since[0],dashboard_snapshot))
            return self.send(dashboard_snapshot())
        if path=='/insights':
            query=parse_qs(urlsplit(self.path).query,keep_blank_values=True)
            cameras=query.get('camera',[])
            if len(cameras)!=1 or not re.fullmatch(r'[0-9]{1,5}',cameras[0]):
                return self.send(code=400)
            camera=int(cameras[0])
            if camera not in direct_ids:return self.send(code=404)
            try:
                data=insights.summary(history,camera)
            except sqlite3.OperationalError:
                return self.send(code=503,extra=[('Retry-After','5')])
            return self.send(data)
        if path=='/daily':
            query=parse_qs(urlsplit(self.path).query)
            day=query.get('day',[None])[0]
            today=dt.datetime.now(WIB).date().isoformat()
            with db() as con:
                out=daily.report(con,day,CAM,ROAD_LINKS,PLACES,
                    today=None if day and query.get('days')==['0'] else today)
            return self.send(dict(out,today=today))
        if path=='/export.csv':return self.export()
        return self.serve_public(path)
    def export(self):
        """One saved day as a CSV download. Anything but exactly one valid, saved day gets an error status."""
        try:days=parse_qs(urlsplit(self.path).query,max_num_fields=10).get('day',[])
        except ValueError:days=[]
        try:
            if len(days)!=1 or not re.fullmatch('[0-9]{4}-[0-9]{2}-[0-9]{2}',days[0]):raise ValueError
            dt.date.fromisoformat(days[0])
        except ValueError:return self.send(dict(error='Use exactly one day, as /export.csv?day=YYYY-MM-DD.'),code=400)
        # Two exports at a time, so a crowd of downloads cannot starve the counting.
        if not EXPORTS.acquire(blocking=False):return self.send(dict(error='Busy. Try again in a moment.'),code=503,extra=[('Retry-After','5')])
        try:
            with contextlib.closing(db()) as con:data=daily.export(con,days[0],CAM,ROAD_LINKS,PLACES)
        finally:EXPORTS.release()
        if data is None:return self.send(dict(error=f'No counts saved for {days[0]}.'),code=404)
        self.send(data,'text/csv; charset=utf-8',extra=[('Content-Disposition',f'attachment; filename="bandung-traffic-{days[0]}.csv"')])

def stopped(*_):raise KeyboardInterrupt

def saver():
    while True:
        # Bootstrap history on the existing maintenance thread. A failed read
        # leaves the regular ring running and is retried after the next save.
        hour=int(time.time()//3600)
        if pool and pool.rotation.normals[0]!=hour:
            try:
                values=insights.hourly_normals(history,direct_ids,hour)
                pool.rotation.normals=(hour,values)
            except sqlite3.Error as ex:
                print('Hourly history unavailable:',ex,flush=True)
        time.sleep(30)
        try:save()
        except Exception as ex:print('Could not save readings:',ex,flush=True)

def main():
    global rotating,continuous,slots,pool,fleet_mode,history,BACKGROUND_RATE,HW_DECODE,collector
    ap=argparse.ArgumentParser()
    ap.add_argument('--database',type=Path,default=history,help='SQLite history and calibration file (default: counts.sqlite in this folder)')
    ap.add_argument('--detector',choices=DETECTORS,default='fast',help='Image size for vehicle detection')
    ap.add_argument('--open',action='store_true')
    ap.add_argument('--workers',type=int,help='Background decoder slots. Default uses one slot on hosts with up to 2 GiB RAM, else CPU and memory capacity. Zero runs the live player without counting.')
    ap.add_argument('--while-open',action='store_true',help='Pause after 25 seconds without a connected dashboard')
    ap.add_argument('--fleet-dir',type=Path,help='Optional shared folder for multi-machine counts')
    ap.add_argument('--camera',type=int,help='Initial camera for --open only')
    ap.add_argument('--dense',action='store_true',help='Analyse background feeds at 12 frames per second for more motorcycles, with fewer slots')
    ap.add_argument('--hw-decode',action='store_true',help='Decode video on the GPU when OpenCV supports it, otherwise fall back to the CPU')
    ap.add_argument('--small-streams',action='store_true',help='Pick the smallest listed stream that still fills the detector input')
    ap.add_argument('--auto-learn',action=argparse.BooleanOptionalAction,
                    default=os.getenv('ATLAS_LEARNING')=='1',
                    help='Collect feature samples and train small classifiers alongside fast rotation')
    opts=ap.parse_args()
    HW_DECODE=opts.hw_decode
    small=live.small_memory()
    regional.SMALL_STREAMS=opts.small_streams or small
    if opts.dense:
        BACKGROUND_RATE=DENSE_RATE
        live.BACKGROUND_STRIDE=DENSE_STRIDE
        live.SLOT_CPU*=DENSE_CPU
    if opts.camera is not None and not 0<=opts.camera<len(CAM):ap.error('Invalid camera index')
    history=opts.database
    if opts.workers is not None and not 0<=opts.workers<=len(direct_ids):ap.error('Invalid background slot count')
    slots=live.capacity(len(direct_ids),opts.workers,small=small)
    fleet_mode=bool(opts.fleet_dir)
    if fleet_mode:slots=0
    rotating=slots>0
    continuous=not opts.while_open
    cv2.setNumThreads(1)
    model=Detector(threads=1,profile=opts.detector) if rotating else None
    init()
    server=ThreadingHTTPServer(('127.0.0.1',PORT),Handler)
    if opts.fleet_dir:
        from fleet import receive
        threading.Thread(target=receive,args=(opts.fleet_dir,globals()),daemon=True).start()
    print('Bandung Traffic',LOCAL,flush=True)
    if not rotating and not fleet_mode:print('Live playback only. Counting is disabled.',flush=True)
    elif rotating:print('Monitoring continues until stopped.' if continuous else 'Monitoring only with an open dashboard.',flush=True)
    if opts.auto_learn and rotating and opts.detector=='fast' and not opts.dense and ROTATION_MODEL and verifier:
        import adaptive
        collector=adaptive.Collector(history.resolve().parent/'atlas-learning',(ROTATION_MODEL,verifier))
        collector.thread.start()
        print('Background learning enabled:',collector.folder,flush=True)
    if rotating:
        pool=live.CameraPool(globals(),slots)
        pool.model=model
        threading.Thread(target=pool.start,name='camera-pool',daemon=True).start()
        print('Full directory mode',len(direct_ids),'eligible cameras,',slots,'rotation slot(s)',flush=True)
    threading.Thread(target=saver,name='saver',daemon=True).start()
    signal.signal(signal.SIGTERM,stopped)
    if opts.open:webbrowser.open(LOCAL+'/' + (f'?camera={opts.camera}' if opts.camera is not None else ''))
    try:server.serve_forever()
    except KeyboardInterrupt:
        if pool:pool.stop.set()
        if collector:collector.stop.set()
        server.server_close()
        save()
if __name__=='__main__':main()
