"""Bandung VPS. One decoder, one detector, one fair persistent work queue."""
import os
for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[key]='1'
import argparse, datetime, gzip, hashlib, json, signal, threading, time
from pathlib import Path
from collections import deque
import traffic as t
import live

STOP=threading.Event()
IDS=t.direct_ids
PORT=8788
DAY=86400
DELAYS={'rotation':1,'priority':1,'economy':30}

class Repeat(Exception):pass

class Planner:
    def __init__(self,mode,priority=()):
        if mode=='priority' and not priority:raise ValueError('Specify priority camera indices')
        if any(i not in IDS for i in priority):raise ValueError('Expected a direct camera index')
        self.mode=mode
        self.priority=list(dict.fromkeys(priority))
        self.delay=DELAYS[mode]
        self.last={}
        self.next={}
        self.failures={}
        self.samples={}
        self.digests={}
        self.costs=deque(maxlen=100)
        self.completed=0
        self.since=time.time()
        self.bytes=0
        self.current=None
        self.progress=time.monotonic()
        self.request=None
        self.next_cleanup=0
    def load(self):
        with t.db() as con:
            con.execute('CREATE INDEX IF NOT EXISTS count_time ON counts(processed_wib)')
            con.execute('CREATE TABLE IF NOT EXISTS visits(i INTEGER PRIMARY KEY, attempted REAL, retry REAL, failures INTEGER, digest TEXT, sample TEXT, note TEXT)')
            for i,at,retry,fails,digest,sample,note in con.execute('SELECT * FROM visits'):
                if i not in IDS:continue
                self.last[i]=at
                self.next[i]=retry
                self.failures[i]=fails
                self.digests[i]=digest
                if sample:self.samples[i]=json.loads(sample)
                if note:t.state[i]=dict(status='unavailable',message=note)
                elif sample:t.state[i]=self.samples[i]
        self.prune()
    def prune(self):
        now=time.time()
        if now<self.next_cleanup:return
        cutoff=datetime.datetime.fromtimestamp(now-7*DAY,t.WIB).isoformat(timespec='seconds')
        with t.db() as con:
            con.execute('DELETE FROM counts WHERE processed_wib < ?',(cutoff,))
            con.execute('UPDATE visits SET sample=NULL WHERE sample IS NOT NULL AND attempted<?',(now-DAY,))
        with t.LOCK:
            self.samples={i:r for i,r in self.samples.items() if now-r['sourceTime']<DAY}
        self.next_cleanup=now+3600
    def pick(self,now):
        eligible=[i for i in IDS if self.next.get(i,0)<=now]
        if not eligible:return None
        # Only every fourth turn can override the oldest eligible camera.
        if self.completed%4==3:
            if self.request in eligible:
                i=self.request
                self.request=None
                return i
            if self.mode=='priority':
                high=[i for i in self.priority if i in eligible]
                if high:eligible=high
        return min(eligible,key=lambda i:(self.last.get(i,0),i))
    def begin(self,i):
        # Checkpoint before decoding. A failed decoder cannot monopolize restarts.
        now=time.time()
        with t.LOCK:self.last[i]=now
        with t.db() as con:
            con.execute('INSERT INTO visits(i,attempted,retry,failures) VALUES (?,?,?,0) ON CONFLICT(i) DO UPDATE SET attempted=excluded.attempted,retry=excluded.retry',(i,now,now+90))
        with t.LOCK:
            self.current=i
            t.images.clear()
            t.state[i]=dict(status='loading',mode='vps')
    def finish(self,i,job,note,elapsed):
        now=time.time()
        with t.LOCK:
            row=t.state[i].copy()
            valid=not note and live.fresh(row,now) and row.get('counts') is not None and job.record is not None
            if valid:
                row['status']='recent'
                self.samples[i]=row
                self.digests[i]=job.digest
            elif note:
                row=dict(status='unavailable',message=note,mode='vps')
            else:
                row=dict(status='queued',mode='vps')
            t.state[i]=row
            self.current=None
            self.completed+=1
            self.bytes+=job.size
            self.costs.append(elapsed+self.delay)
            self.failures[i]=min(7,self.failures.get(i,0)+1) if note else 0
            self.next[i]=now+(min(21600,180*2**(self.failures[i]-1)) if note else 15)
            sample=self.samples.get(i)
        with t.db() as con:
            if valid:con.execute('INSERT INTO counts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',job.record)
            con.execute('UPDATE visits SET retry=?, failures=?, digest=?, sample=?, note=? WHERE i=?',
                (self.next[i],self.failures[i],self.digests.get(i),json.dumps(sample) if sample else None,note,i))
        self.prune()
    def report(self,now):
        multiplier=4/3 if self.mode=='priority' else 1
        estimate=round(sum(self.costs)/len(self.costs)*len(IDS)*multiplier/60) if len(self.costs)>=10 else None
        return dict(mode=self.mode,attempted=sum(at>now-DAY for at in self.last.values()),
                    measured=sum(now-r['sourceTime']<=DAY for r in self.samples.values()),
                    visits=self.completed,passMinutes=estimate,active=self.current,
                    mediaMB=round(self.bytes/1e6,1),uptime=round(now-self.since))

class Job:
    def __init__(self,plan):
        self.plan=plan
        self.digest=None
        self.size=0
        self.record=None
        self.preview_at=0
        self.seconds=32 if plan.mode=='priority' and plan.current in plan.priority else 16
    def duplicate(self,i,payload):
        self.size=len(payload)
        self.digest=hashlib.sha256(payload).hexdigest()
        if self.plan.digests.get(i)==self.digest:raise Repeat()
        return False
    def preview(self,i):
        return i==t.selected and time.monotonic()-t.heartbeat<12 and time.monotonic()-self.preview_at>.65
    def image(self,i,data):
        self.preview_at=time.monotonic()
        with t.LOCK:
            if i==t.selected:t.images[i]=data
    def commit(self,i,gate,seconds,values,gap,decoded):
        self.record=(t.stamp(),i,'vps',seconds,json.dumps(gate),*values)

def visit(plan,i,model):
    start=time.monotonic()
    plan.begin(i)
    job=Job(plan)
    note=''
    try:
        t.process(i,'vps',model,lambda: not STOP.is_set() and not t.paused,sink=job)
    except Repeat:
        note='Repeated segment'
    except Exception as error:
        t.regional.cache.pop(t.CAM[i]['id'],None)
        note=str(error)[:64] if type(error)==ValueError else type(error).__name__
    plan.finish(i,job,note,time.monotonic()-start)
    return job

def initialize(path):
    path.mkdir(parents=True,exist_ok=True)
    t.history=path/'vps.sqlite'
    fresh=not t.history.exists()
    t.continuous=True
    t.cv2.setNumThreads(1)
    t.init()
    if fresh:
        with t.db() as con:
            for key,r in json.loads((t.ROOT/'server-lines.json').read_text()).items():
                i=int(key)
                if t.CAM[i]['id']!=r['id']:continue
                if r['manual']:con.execute('INSERT OR IGNORE INTO lines VALUES (?,?)',(i,json.dumps(r['manual'])))
                if r['learned']:con.execute('INSERT OR IGNORE INTO learned VALUES (?,?)',(r['id'],json.dumps(r['learned'])))
        t.init()
    t.state.clear()

def status(plan,history=False):
    with t.LOCK:
        now=time.time()
        rows=live.clean(t.state,now) if not t.paused else {}
        for i in IDS:rows.setdefault(i,dict(status='queued'))
        # Desktop can hold older measurements. This view puts them in explicit history.
        rows={i:r for i,r in rows.items() if r.get('status')!='held'}
        for r in rows.values():
            if (r.get('road') or {}).get('held'):r.pop('road')
        if plan.current==t.selected and rows[t.selected].get('status')=='sampling' and t.selected in t.images:
            rows[t.selected].update(status='tracking',mode='focus')
        report=live.coverage(rows,len(IDS),1,'paused' if t.paused else 'all',0 if t.paused else len(IDS))
        report.update(limit=1,continuous=True,vps=plan.report(now))
        if history:
            rows={i:dict(r,archived=True,status='sampled') for i,r in plan.samples.items() if -10<=now-r['sourceTime']<=DAY}
        else:
            rows={i:r for i,r in rows.items() if r['status']!='queued'}
        return dict(version=2,selected=t.selected,rotate=True,paused=t.paused,coverage=report,
                    states=rows,lines=t.custom.copy(),auto={i:[r['support'],r.get('repeat',0)] for i,r in t.automatic.items()},
                    verifier=True,relearn=True,history=history)

class Handler(t.Handler):
    timeout=10
    def allowed(self):
        host=self.headers.get('Host')
        return host in (f'127.0.0.1:{PORT}',f'localhost:{PORT}') and self.headers.get('Origin',f'http://{host}')==f'http://{host}'
    def do_GET(self):
        if not self.allowed():return self.send(code=403)
        if self.path=='/health':
            with t.LOCK:
                health=dict(ok=time.monotonic()-self.server.plan.progress<90,paused=t.paused,**self.server.plan.report(time.time()))
            return self.send(health,code=200 if health['ok'] else 503)
        if self.path in ('/status','/status?history=1'):
            t.heartbeat=time.monotonic()
            payload=json.dumps(status(self.server.plan,'?' in self.path),separators=(',',':')).encode()
            if 'gzip' not in self.headers.get('Accept-Encoding',''):return self.send(payload)
            data=gzip.compress(payload,compresslevel=1)
            self.send_response(200)
            self.send_header('Content-Type','application/json')
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Encoding','gzip')
            self.send_header('Content-Length',str(len(data)))
            self.end_headers()
            try:self.wfile.write(data)
            except (BrokenPipeError,ConnectionResetError):pass
            return
        super().do_GET()
    def do_POST(self):
        old=t.selected
        super().do_POST()
        if old!=t.selected:
            with t.LOCK:self.server.plan.request=t.selected

def supervise(plan):
    while not STOP.wait(3):
        if time.monotonic()-plan.progress>100:
            print('Decode or network stalled. Restarting via service manager.',flush=True)
            os._exit(2)

def serve(plan,pilot=0):
    model=t.Detector(threads=1)
    http=t.ThreadingHTTPServer(('127.0.0.1',PORT),Handler)
    http.plan=plan
    plan.progress=time.monotonic()
    for target,args in ((http.serve_forever,()),(supervise,(plan,))):
        threading.Thread(target=target,args=args,daemon=True).start()
    print(f'http://127.0.0.1:{PORT} • {plan.mode} • {len(IDS)} direct feeds • one worker',flush=True)
    try:
        while not STOP.is_set():
            plan.progress=time.monotonic()
            with t.LOCK:i=None if t.paused else plan.pick(time.time())
            if i is None:
                STOP.wait(1)
                continue
            visit(plan,i,model)
            plan.progress=time.monotonic()
            if pilot or plan.completed%50==0:
                with t.LOCK:info=plan.report(time.time())
                if pilot:
                    import resource,sys
                    info['peakMiB']=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/(1048576 if sys.platform=='darwin' else 1024),1)
                    info['camera']=i
                    info['result']=t.state[i].get('message',t.state[i]['status'])
                print(json.dumps(info),flush=True)
                if pilot and plan.completed>=pilot:break
            STOP.wait(plan.delay)
    finally:
        http.shutdown()
        http.server_close()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--mode',choices=DELAYS,default='rotation')
    parser.add_argument('--priority',default='',help='Comma-separated camera indices')
    parser.add_argument('--data',type=Path,default=Path(os.environ.get('STATE_DIRECTORY',str(t.ROOT/'data'))))
    parser.add_argument('--list',action='store_true')
    parser.add_argument('--pilot',type=int,default=0,metavar='N',help='Report memory and timing, then stop after N visits')
    args=parser.parse_args()
    if args.pilot<0:parser.error('Expected a positive pilot length')
    if args.list:
        for i in IDS:print(i,t.CAM[i]['cctv_name'])
        return
    try:plan=Planner(args.mode,[int(s) for s in args.priority.split(',') if s.strip()])
    except ValueError as exc:parser.error(str(exc))
    initialize(args.data)
    plan.load()
    for signum in (signal.SIGTERM,signal.SIGINT):
        signal.signal(signum,lambda *_:STOP.set())
    serve(plan,args.pilot)
if __name__=='__main__':main()
