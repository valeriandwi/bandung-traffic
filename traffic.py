"""Bandung live traffic. Local, CPU-only inference with OpenCV and YOLO11n.
Run python3 traffic.py --open. See README.md for operating limits.
"""
import argparse, csv, datetime as dt, email.utils, io, json, math, os, re
import signal, sqlite3, tempfile, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, urljoin, parse_qs
import mimetypes
import riders, regional, calibrate, twowheel, congestion, live, daily
import cv2
import numpy as np
import requests
from scipy.optimize import linear_sum_assignment

ROOT = Path(__file__).resolve().parent
WEB = ROOT / 'site' / 'dist'
CAM = json.loads((WEB/'cameras.json').read_text())
ROAD_LINKS = json.loads((WEB/'road-links.json').read_text())
PORT = 8765
LOCAL = f'http://127.0.0.1:{PORT}'
# Extra browser origins allowed to call the local API, e.g. a hosted copy of site/dist:
# ATLAS_ORIGINS='https://example.org https://other.example'
ORIGINS = {LOCAL, f'http://localhost:{PORT}', *os.environ.get('ATLAS_ORIGINS', '').split()}
WIB = dt.timezone(dt.timedelta(hours=7))
DEFAULT = [.24,.20,.72,.87]
LABEL = ['2W','Car','Truck','Bus']
COCO = {1:0, 3:0, 2:1, 7:2, 5:3}
cv2.setNumThreads(3)
LOCK = threading.RLock()
state = {}
selected, rotating, heartbeat = 68, True, 0
continuous,paused=False,False
slots=1
pool=None
fleet_mode=False
direct_ids=live.direct(CAM)
source_clock=threading.local()
custom, images, assignments = {}, {}, {}
# Frames per second analysed by the selected camera and by a background slot.
FOCUS_RATE, BACKGROUND_RATE = 12, 5
# --dense analyses background slots like the selected camera. It finds about three times as
# many motorcycles on the Antapani test clip and costs about three times the CPU per slot.
DENSE_RATE, DENSE_STRIDE, DENSE_CPU = 12, 2, 3
# Learning progress per feed and failure counts per feed. Both survive a restart, see save().
evidence, backoff = {}, {}
history = ROOT/'counts.sqlite'
baseline=json.loads((ROOT/'calibration.json').read_text()) if (ROOT/'calibration.json').exists() else {}
automatic={int(k):v for k,v in baseline.items() if v.get('gate') and CAM[int(k)]['id']==v['id']}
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
        saved={key:json.loads(v) for key,v in con.execute('SELECT * FROM learned')}
        for i,c in enumerate(CAM):
            if c['id'] in saved and i!=68:
                value=saved[c['id']]
                if value.get('gate'):automatic[i]=value
                else:automatic.pop(i,None)
        custom.update({i:json.loads(p) for i,p in con.execute('SELECT * FROM lines')})
        for row in con.execute('SELECT * FROM counts WHERE rowid IN (SELECT max(rowid) FROM counts GROUP BY camera)'):
            stamp,i,mode,seconds,line,*tally=row
            state[i]=dict(status='sampled',stamp=stamp,seconds=seconds,counts=tally,mode=mode,gate=json.loads(line))
        index={c['id']:i for i,c in enumerate(CAM)}
        evidence.update({index[k]:json.loads(v) for k,v in con.execute('SELECT * FROM evidence') if k in index})
        backoff.update({index[k]:n for k,n in con.execute('SELECT * FROM backoff') if k in index})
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
# frame to frame. A bus or truck whose car score is at least ANGKOT_SHARE of its own score is counted
# as a car, unless it is clearly bigger than a car at the same distance from the camera.
ANGKOT_SHARE=.35
# Bicycles and motorcycles are small and score low, so they are kept from this confidence.
TWO_WHEEL_SCORE=.19
# The detector often finds the rider but not the motorcycle under them, so person boxes are
# two-wheeler candidates. A two-wheeler crossing counts only above RIDER_SPEED box heights per
# second, faster than walking pace, so pedestrians at the line are left out.
RIDERS=True
RIDER_SPEED=1.0
BIG_VEHICLE=2.2
def angkots_as_cars(hits,car_scores):
    """Relabel minivan-like bus and truck detections as cars. car_scores holds each hit's car score."""
    cars=[(y,w*h) for (x,y,w,h,k,p) in hits if k==1]
    out=[]
    for (x,y,w,h,k,p),car in zip(hits,car_scores):
        if k in (2,3) and car>=ANGKOT_SHARE*p:
            near=[area for cy,area in cars if abs(cy-y)<=max(.08,h/2)]
            if not near or w*h<BIG_VEHICLE*max(near):k=1
        out.append((x,y,w,h,k,p))
    return out

DETECTORS={'original':('yolo11n.onnx',640,640),'fast':('rect512.onnx',512,384)}

class Detector:
    def __init__(self,shared=None,provider='CPUExecutionProvider',threads=3,profile='original'):
        self.buffer=None
        self.profile=shared.profile if shared is not None else profile
        if shared is not None:
            self.session,self.key=shared.session,shared.key
            self.width,self.height=shared.width,shared.height
            return
        filename,self.width,self.height=DETECTORS[self.profile]
        model=str(ROOT/filename)
        self.session=None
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
        except ImportError:
            self.net=cv2.dnn.readNetFromONNX(model)
    def __call__(self,frame):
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
        cv2.resize(frame,(dw,dh),dst=self.buffer[:dh,:dw])
        blob=self.blob
        np.multiply(self.buffer[:,:,::-1].transpose(2,0,1),np.float32(1/255.),out=blob[0])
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
        cat=rows[:,4:].argmax(axis=1)
        rows=rows[(confidence>.19)|(np.isin(cat,(1,3))&(confidence>TWO_WHEEL_SCORE))]
        if not len(rows):return []
        cat=rows[:,4:].argmax(axis=1)
        scores=rows[:,4:].max(axis=1)
        boxes=rows[:,:4].copy()
        boxes[:,:2]-=boxes[:,2:]/2
        hits,car=[],[]
        for i in np.array(cv2.dnn.NMSBoxes(boxes.tolist(),scores.tolist(),min(.19,TWO_WHEEL_SCORE),.48)).flatten():
            k=COCO.get(cat[i])
            x,y,bw,bh=rows[i,:4]/[dw,dh,dw,dh]
            # The detector often finds the rider but not the motorcycle, so a person is a
            # two-wheeler candidate. Counter only counts it if it moves faster than walking.
            if k is None and cat[i]==0 and RIDERS:k=0
            if k is None:continue
            if 0<x<1 and 0<y<1:
                hits.append((x,y,bw,bh,k,float(scores[i])))
                car.append(float(rows[i,4+2]))
        return angkots_as_cars(hits,car)

class Counter:
    """Match short vehicle tracks by predicted center and size.
    A is the positive normal of the drawn line. A track can cross once.
    """
    def __init__(self,gate):
        self.start=np.array(gate[:2])
        self.axis=np.array(gate[2:])-self.start
        self.length=np.linalg.norm(self.axis)
        self.normal=np.array([self.axis[1],-self.axis[0]])/self.length
        self.tracks=[]
        self.learn=False
        self.evidence=[]
        self.window0=0
        self.counts=[0]*8
    def near_gate(self,box):
        x,y,w,h=box[:4]
        dx,dy=x-self.start[0],y-self.start[1]
        distance=abs(dx*self.normal[0]+dy*self.normal[1])
        along=(dx*self.axis[0]+dy*self.axis[1])/self.length
        return distance<=max(.035,.5*max(w,h)) and -.02<=along<=self.length+.02
    def step(self,now,hits):
        tracks=self.tracks=[a for a in self.tracks if now-a['time']<.7]
        score=np.zeros((len(tracks),len(hits)))
        for i,a in enumerate(tracks):
            delta=now-a['time']
            px,py=a['p']+delta*a['v']
            for j,(x,y,w,h,k,p) in enumerate(hits):
                size=abs(math.log(w/a['w']))+abs(math.log(h/a['h']))
                score[i,j]=math.hypot(px-x,py-y)/(.024+delta*.21+.12*w)+size*.26+.42*((k==0)!=(a['k']==0))
        matched={j:tracks[i] for i,j in zip(*linear_sum_assignment(np.minimum(score,1.32))) if score[i,j]<1.32}
        for j,(x,y,w,h,k,p) in enumerate(hits):
            pos=np.array([x,y])
            d=np.dot(pos-self.start,self.normal)
            side=1 if d>.006 else -1 if d<-.006 else 0
            if j not in matched:
                votes=np.zeros(4);votes[k]=p
                tracks.append(dict(p=pos,v=np.zeros(2),w=w,h=h,k=k,time=now,side=side,anchor=pos,anchor_time=now,pending=None,votes=votes,n=1,origin=pos,done=False,path=[pos],start_time=now))
                continue
            a=matched[j]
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
                    a['pending']=(side,when)
            a.update(side=side,anchor=pos,anchor_time=now)
            if a['pending'] and a['n']>=3 and np.linalg.norm(pos-a['origin'])>.022:
                crossed,when=a['pending']
                kind=int(a['votes'].argmax())
                if kind==0 and RIDERS and np.linalg.norm(a['v'])<RIDER_SPEED*a['h']:continue
                index=(0 if crossed>0 else 4)+kind
                self.counts[index]+=1
                if hasattr(self,'record'):self.record(index,when)
                a['done']=True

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
        for gate in self.gates:gate.tracks.clear()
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

def fetch(url,maxbytes):
    parts=urlsplit(url)
    if not regional.permitted(url):
        raise ValueError('Unsupported source')
    with requests.get(url,stream=True,timeout=(5,9),allow_redirects=False) as r:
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

def segments(i,mode,model,external=None,sink=None):
    profile,gate=profile_for(i)
    def wanted():
        if (profile,gate)!=profile_for(i):return False
        if external is not None:return external()
        return active() and ((i==selected) if mode=='focus' else (rotating and i!=selected))
    calibrated=profile=='antapani-v2'
    learning=profile=='learning'
    tracker=Antapani(getattr(model,'profile','original')) if calibrated else learner(i,gate) if learning else Counter(gate or DEFAULT)
    motion=congestion.Movement()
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
                tracker=Antapani(getattr(model,'profile','original')) if calibrated else learner(i,gate) if learning else Counter(gate or DEFAULT)
                elapsed=0.
                last_fit=0
            window=live.Window(tracker.counts)
            motion=congestion.Movement()
            if calibrated:tracker.clear()
            else:tracker.tracks.clear()
        changed=time.monotonic()
        last=seq
        before=tracker.counts.copy()
        prev=elapsed
        measured=None
        with tempfile.NamedTemporaryFile(suffix='.ts') as f:
            source_clock.end=time.time()
            payload=fetch(url,32*1024*1024)
            previous_end=source_clock.end
            if time.time()-previous_end>live.FRESH:raise ValueError('Delayed segment')
            if not wanted():return
            if sink and sink.duplicate(i,payload):
                if calibrated:tracker.clear()
                else:tracker.tracks.clear()
                continue
            f.write(payload);f.flush()
            del payload
            cap=open_video(f.name)
            fps=cap.get(cv2.CAP_PROP_FPS)
            if not 1<=fps<=100:fps=25.
            duration=cap.get(cv2.CAP_PROP_FRAME_COUNT)/fps
            if not 0<duration<120:duration=0.
            rate=6 if calibrated else FOCUS_RATE if mode=='focus' else BACKGROUND_RATE
            n=decoded=last_sample=0
            fast_mode=mode in ('focus','parallel') and rotating and slots>1
            fast=live.Interframe() if not calibrated and fast_mode else None
            started=time.monotonic()
            try:
                while wanted() and cap.grab():
                    n+=1
                    elapsed=prev+n/fps
                    if n>1 and int((n-1)*rate/fps)==int((n-2)*rate/fps):continue
                    ok,frame=cap.retrieve()
                    if not ok:continue
                    if mode in ('focus','parallel'):
                        time.sleep(max(0,started+(n-1)/fps-time.monotonic()))
                    source_time=previous_end-max(0,duration-n/fps)
                    if time.time()-previous_end>live.FRESH:raise ValueError('Decode falling behind')
                    decoded+=1
                    hits=fast.step(model,verifier,frame,rate,mode=='focus',None if learning else tracker.near_gate) if fast else model(frame)
                    if calibrated:tracker.step(elapsed,hits,model.raw)
                    else:
                        if fast is None and verifier is not None:verifier.add(frame,model.raw,hits)
                        tracker.step(elapsed,hits)
                        if learning and elapsed-last_fit>=1:
                            last_fit=elapsed
                            candidate=calibrate.fit(tracker.evidence[-80:],frame.shape[0]/frame.shape[1])
                            if candidate:break
                    road=None
                    if not learning:
                        road=motion.step(elapsed,tracker.gates[0] if calibrated else tracker,frame)
                        if road:road=measured={**road,'observed':round(source_time,2)}
                        # Until this turn has enough tracks, keep the camera's last congestion estimate.
                        else:road=live.carry_road(state.get(i),time.time())
                    if mode=='focus' or (sink and sink.preview(i)):
                        frame=cv2.resize(frame,(720,round(720*frame.shape[0]/frame.shape[1])))
                        h,w=frame.shape[:2]
                        for x,y,bw,bh,k,conf in hits:
                            l,t=int((x-bw/2)*w),int((y-bh/2)*h)
                            cv2.rectangle(frame,(l,t),(int((x+bw/2)*w),int((y+bh/2)*h)),(63,236,255),1)
                            cv2.putText(frame,LABEL[k],(l,max(t-4,13)),0,.45,(60,245,255),1,cv2.LINE_AA)
                        if calibrated:
                            for _,x,y in tracker.flash:
                                cv2.circle(frame,(round(x*w/640),round(y*h/480)),11,(30,255,105),3)
                        jpg=cv2.imencode('.jpg',frame,[cv2.IMWRITE_JPEG_QUALITY,77])[1].tobytes()
                        if sink:sink.image(i,jpg)
                        else:
                            with LOCK:images.clear();images[i]=jpg
                    window_seconds,window_counts=window.sample(source_time,tracker.counts,(n-last_sample)/fps)
                    last_sample=n
                    with LOCK:
                        state[i]=dict(detectorStride=fast.stride if fast else 1,windowSeconds=window_seconds,windowCounts=None if learning else window_counts,road=road,sourceTime=round(source_time,2),status='tracking' if mode in ('focus','server') else 'sampling',stamp=stamp(),seconds=round(elapsed,1),counts=None if learning else tracker.counts.copy(),mode=mode,gate=gate,profile=profile,tracks=len(tracker.evidence) if learning else 0)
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
                tracker.tracks.clear()
                tracker.evidence=tracker.evidence[-50:]
            keep(i,tracker.evidence)
            if mode=='rotation':break
            if mode=='parallel':yield .2
            continue
        if sink:
            if elapsed>prev and wanted():
                actual=[[x/640,y/480,u/640,v/480] for x,y,u,v in riders.LINES] if calibrated else gate
                sink.commit(i,actual,round(elapsed-prev,3),[v-u for v,u in zip(tracker.counts,before)],gap,decoded)
            continue
        if elapsed>prev:
            with db() as con:
                con.execute('INSERT INTO counts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (stamp(),i,mode,round(elapsed-prev,3),json.dumps([[x/640,y/480,u/640,v/480] for x,y,u,v in riders.LINES] if calibrated else gate),*[v-u for v,u in zip(tracker.counts,before)]))
                if measured:
                    con.execute('INSERT INTO roads VALUES (?,?,?,?,?,?)',(stamp(),i,measured['level'],measured['seconds'],measured['stopped'],measured['queued']))
        if mode=='rotation':break
        if mode=='parallel':yield .2

def worker(mode,model):
    while True:
        if not active():
            time.sleep(.5);continue
        i=selected
        if i in assignments:
            time.sleep(.2);continue
        with LOCK:
            if i in assignments:continue
            assignments[i]=mode
            state[i]=dict(status='loading',mode=mode,stamp=stamp())
        try:
            process(i,mode,model)
        except Exception as exc:
            regional.cache.pop(CAM[i]['id'],None)
            note=str(exc)[:48] if type(exc)==ValueError else type(exc).__name__
            with LOCK:state[i]=dict(status='delayed' if note in ('Decode falling behind','Delayed segment','Stale source') else 'unavailable',message=note,stamp=stamp(),mode=mode)
            print(i,note,flush=True)
        finally:
            with LOCK:
                assignments.pop(i,None)
                if state[i]['status'] not in ('unavailable','delayed'):
                    state[i]['status']='recent' if state[i].get('seconds') else 'waiting'
        if state[i]['status'] in ('unavailable','delayed'):
            for _ in range(60):
                if selected!=i or not active():break
                time.sleep(.5)

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def allowed(self):
        return self.headers.get('Host') in ('127.0.0.1:8765','localhost:8765') and self.headers.get('Origin',LOCAL) in ORIGINS
    def static(self,path):
        """A page file that any origin may load, such as the font a public proxy's page requests."""
        name=path.lstrip('/') or 'index.html'
        return self.command=='GET' and '/' not in name and (WEB/name).is_file()
    def host_allowed(self):
        return self.headers.get('Host') in ('127.0.0.1:8765','localhost:8765')
    def send(self,obj=b'',mime='application/json',code=200):
        if not isinstance(obj,bytes):obj=json.dumps(obj).encode()
        self.send_response(code)
        if self.headers.get('Origin') in ORIGINS:
            self.send_header('Access-Control-Allow-Origin',self.headers['Origin'])
            self.send_header('Access-Control-Allow-Methods','GET,POST,OPTIONS')
            self.send_header('Access-Control-Allow-Headers','Content-Type')
            self.send_header('Access-Control-Allow-Private-Network','true')
        self.send_header('Content-Type',mime)
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(obj)))
        self.end_headers()
        try:self.wfile.write(obj)
        except (BrokenPipeError,ConnectionResetError):pass
    def do_OPTIONS(self):
        self.send(code=204 if self.allowed() else 403)
    def do_POST(self):
        global selected,rotating,heartbeat,paused
        if not self.allowed() or self.path!='/control' or self.headers.get('Content-Type')!='application/json':return self.send(code=403)
        try:
            data=json.loads(self.rfile.read(min(int(self.headers.get('Content-Length','0')),1024)))
            i=int(data['id'])
            if not 0<=i<len(CAM):raise ValueError
            if CAM[i].get('external'):raise ValueError
            if data.get('relearn'):
                if i==68 or i in custom:raise ValueError
                with db() as con:
                    con.execute('REPLACE INTO learned VALUES (?,?)',(CAM[i]['id'],'{}'))
                with LOCK:automatic.pop(i,None)
                forget(i)
            elif data.get('reset'):
                with db() as con:con.execute('DELETE FROM lines WHERE id=?',(i,))
                custom.pop(i,None)
            elif 'gate' in data:
                pts=list(map(float,data['gate']))
                if len(pts)!=4 or not all(0<=v<=1 for v in pts) or math.dist(pts[:2],pts[2:])<.1:raise ValueError
                with db() as con:con.execute('REPLACE INTO lines VALUES (?,?)',(i,json.dumps(pts)))
                custom[i]=pts
            if i!=selected:
                with LOCK:images.clear()
            selected=i
            if data.get('paused'):images.clear()
            if 'paused' in data:paused=bool(data['paused'])
            rotating=slots>1 and bool(data.get('rotate',rotating))
            heartbeat=time.monotonic()
            self.send({'ok':True})
        except (ValueError,KeyError,TypeError):self.send(code=400)
    def do_GET(self):
        global heartbeat
        path=urlsplit(self.path).path
        # Browsers send Origin with font requests, so page files only need a local Host.
        if not self.allowed() and not (self.static(path) and self.host_allowed()):return self.send(code=403)
        if path=='/status':
            if self.headers.get('Sec-Fetch-Dest','empty')=='empty':heartbeat=time.monotonic()
            with LOCK:
                now=time.time()
                rows=live.clean(state,now)
                scope='paused' if not active() else 'all' if rotating or fleet_mode else 'focus'
                n=len(direct_ids) if scope=='all' else int(scope=='focus')
                if scope!='all':rows={i:v for i,v in rows.items() if scope=='focus' and i==selected}
                for i in direct_ids if scope=='all' else ([selected] if n else []):
                    rows.setdefault(i,dict(status='queued',mode='parallel'))
                report=live.coverage(rows,len(direct_ids),min(n,slots+sum(v.get('mode')=='fleet' for v in rows.values())),scope,n)
                report.update(detector=self.server.detector,continuous=continuous,tasks=len(pool.jobs) if pool else 0,limit=slots,rotation=pool.rotation.report() if pool else None)
                out=json.dumps(dict(selected=selected,rotate=rotating,paused=paused,states=rows,lines=custom,
                    auto={k:[v["support"],v.get("repeat",0)] for k,v in automatic.items()},
                    coverage=report,verifier=verifier is not None,relearn=True,version=2,directory=len(CAM))).encode()
            return self.send(out)
        if path==f'/frame/{selected}':
            img=images.get(selected) if active() and live.fresh(state.get(selected,{}),time.time()) else None
            return self.send(img or b'','image/jpeg',200 if img else 404)
        if path=='/daily':
            with db() as con:
                available=daily.days(con)
                day=parse_qs(urlsplit(self.path).query).get('day',[None])[0]
                if day not in available:day=available[0] if available else dt.datetime.now(WIB).date().isoformat()
                out=daily.report(con,day,CAM,ROAD_LINKS)
            return self.send(json.dumps(dict(out,days=available)).encode())
        if path=='/counts.csv':
            buffer=io.StringIO()
            writer=csv.writer(buffer)
            with db() as con:
                cursor=con.execute('SELECT * FROM counts ORDER BY rowid')
                writer.writerow([a[0] for a in cursor.description]+['camera_name'])
                for r in cursor:writer.writerow([*r,CAM[r[1]]['cctv_name']])
            return self.send(buffer.getvalue().encode(),'text/csv')
        name=path.lstrip('/') or 'index.html'
        if '/' not in name and (WEB/name).is_file():
            return self.send((WEB/name).read_bytes(),mimetypes.guess_type(name)[0] or 'application/octet-stream')
        self.send(code=404)

def stopped(*_):raise KeyboardInterrupt

def saver():
    while True:
        time.sleep(30)
        try:save()
        except Exception as ex:print('Could not save readings:',ex,flush=True)

def main():
    global rotating,selected,continuous,slots,pool,fleet_mode,history,BACKGROUND_RATE,HW_DECODE
    ap=argparse.ArgumentParser()
    ap.add_argument('--database',type=Path,default=history,help='SQLite history and calibration file (default: counts.sqlite in this folder)')
    ap.add_argument('--detector',choices=DETECTORS,default='fast',help='Image size for vehicle detection')
    ap.add_argument('--open',action='store_true')
    ap.add_argument('--workers',type=int,help='Background decoder slots. Default uses CPU and memory capacity. Zero selects preview only.')
    ap.add_argument('--while-open',action='store_true',help='Pause after 25 seconds without a connected dashboard')
    ap.add_argument('--fleet-dir',type=Path,help='Optional shared folder for multi-machine counts')
    ap.add_argument('--camera',type=int,default=68,help='Initial camera index')
    ap.add_argument('--dense',action='store_true',help='Analyse background feeds at 12 frames per second for more motorcycles, with fewer slots')
    ap.add_argument('--hw-decode',action='store_true',help='Decode video on the GPU when OpenCV supports it, otherwise fall back to the CPU')
    ap.add_argument('--small-streams',action='store_true',help='Pick the smallest listed stream that still fills the detector input')
    opts=ap.parse_args()
    HW_DECODE=opts.hw_decode
    regional.SMALL_STREAMS=opts.small_streams
    if opts.dense:
        BACKGROUND_RATE=DENSE_RATE
        live.BACKGROUND_STRIDE=DENSE_STRIDE
        live.SLOT_CPU*=DENSE_CPU
    if not 0<=opts.camera<len(CAM) or CAM[opts.camera].get('external'):ap.error('Select a direct camera')
    history=opts.database
    selected=opts.camera
    if opts.workers is not None and not 0<=opts.workers<len(direct_ids):ap.error('Invalid background slot count')
    slots=live.capacity(len(direct_ids),opts.workers)
    fleet_mode=bool(opts.fleet_dir)
    if fleet_mode:slots=1
    rotating=slots>1
    continuous=not opts.while_open
    cv2.setNumThreads(1)
    model=Detector(threads=1 if rotating else 2,profile=opts.detector)
    init()
    server=ThreadingHTTPServer(('127.0.0.1',PORT),Handler)
    server.detector=model.profile
    if opts.fleet_dir:
        from fleet import receive
        threading.Thread(target=receive,args=(opts.fleet_dir,globals()),daemon=True).start()
    print('Bandung Traffic',LOCAL,flush=True)
    print('Monitoring continues until paused or stopped.' if continuous else 'Monitoring only with an open dashboard.',flush=True)
    threading.Thread(target=worker,args=('focus',model),daemon=True).start()
    if rotating:
        pool=live.CameraPool(globals(),slots-1)
        pool.model=model
        threading.Thread(target=pool.start,name='camera-pool',daemon=True).start()
        print('Full directory mode',len(direct_ids),'eligible cameras,',slots,'parallel slots',flush=True)
    threading.Thread(target=saver,name='saver',daemon=True).start()
    signal.signal(signal.SIGTERM,stopped)
    if opts.open:webbrowser.open(LOCAL)
    try:server.serve_forever()
    except KeyboardInterrupt:
        if pool:pool.stop.set()
        server.server_close()
        save()
if __name__=='__main__':main()
