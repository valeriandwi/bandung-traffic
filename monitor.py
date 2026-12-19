"""Unattended monitoring. One worker process per fixed, disjoint group of cameras."""
import argparse, csv, datetime as dt, fcntl, hashlib, io, json, math, os, random, signal, sqlite3
import sys, threading, time
from pathlib import Path
from urllib.parse import urlsplit
import traffic as t
import live
from fleet import fingerprint,load,save
DIRECT=[i for i,c in enumerate(t.CAM) if not c.get('external')]
DIGEST=fingerprint(t.CAM)
STOP=threading.Event()
COLUMNS='a2w acar atruck abus b2w bcar btruck bbus'.split()
SUMS=','.join('sum('+x+')' for x in COLUMNS)

def group(number,width):
    return DIRECT[number*width:(number+1)*width]

def atomic(path,blob):
    tmp=path.with_name('.'+path.name+'.'+str(os.getpid())+'-'+str(threading.get_ident()))
    tmp.write_bytes(blob)
    tmp.replace(path)

class Sink:
    def __init__(self,folder,number,ids):
        self.folder=folder
        self.number=number
        self.ids=ids
        self.preview_id=-1
        self.last_image=0
        self.keys={}
        self.history_dirty=True
        self.last_export=0
        self.last_cleanup=0
        self.last_updates={}
        with t.db() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE IF NOT EXISTS segment (camera INTEGER, digest TEXT, finished INTEGER, gate TEXT, seconds REAL, missed INTEGER, frames INTEGER, '+','.join(x+' INTEGER' for x in COLUMNS)+',PRIMARY KEY(camera,digest))')
            db.execute('CREATE INDEX IF NOT EXISTS segment_time ON segment(finished)')
            db.execute('CREATE TABLE IF NOT EXISTS applied(camera INTEGER PRIMARY KEY, revision TEXT)')
        self.sync()
    def duplicate(self,i,payload):
        key=hashlib.sha256(payload).hexdigest()
        self.keys[i]=key
        with t.db() as db:
            return bool(db.execute('SELECT 1 FROM segment WHERE camera=? AND digest=?',(i,key)).fetchone())
    def commit(self,i,gate,seconds,counts,missed,frames):
        with t.db() as db:
            db.execute('INSERT OR IGNORE INTO segment VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (i,self.keys[i],int(time.time()),json.dumps(gate),seconds,missed,frames,*counts))
        self.history_dirty=True
    def preview(self,i):
        return i==self.preview_id and time.time()-self.last_image>.5
    def image(self,i,jpg):
        atomic(self.folder/f'frame-{self.number}.bin',i.to_bytes(4,'big')+jpg)
        self.last_image=time.time()
    def sync(self):
        preview=load(self.folder/'preview.json')
        self.preview_id=preview.get('id',-1) if time.time()-preview.get('time',0)<10 else -1
        pic=self.folder/f'frame-{self.number}.bin'
        if pic.exists() and time.time()-pic.stat().st_mtime>12:pic.unlink(missing_ok=True)
        cmd=load(self.folder/'commands.json')
        for i in self.ids:
            row=cmd.get(str(i))
            if not row or self.last_updates.get(i)==row['revision']:continue
            with t.db() as db:
                applied=db.execute('SELECT revision FROM applied WHERE camera=?',(i,)).fetchone()
                if not applied or applied[0]!=row['revision']:
                    gate=row.get('gate')
                    if gate:
                        db.execute('REPLACE INTO lines VALUES (?,?)',(i,json.dumps(gate)))
                        t.custom[i]=gate
                    else:
                        db.execute('DELETE FROM lines WHERE id=?',(i,))
                        t.custom.pop(i,None)
                        if row.get('relearn') and i!=68:
                            db.execute('REPLACE INTO learned VALUES (?,?)',(t.CAM[i]['id'],'{}'))
                            t.automatic.pop(i,None)
                    db.execute('REPLACE INTO applied VALUES (?,?)',(i,row['revision']))
            self.last_updates[i]=row['revision']
    def snapshot(self):
        self.sync()
        now=time.time()
        with t.LOCK:states={i:dict(t.state.get(i,{})) for i in self.ids}
        with t.db() as db:
            query='SELECT camera,gate,sum(seconds),sum(missed),max(finished),'+SUMS+' FROM segment WHERE finished>? GROUP BY camera,gate'
            recent={(i,gate):(seconds,missed,finished,values) for i,gate,seconds,missed,finished,*values in db.execute(query,(int(now)-900,))}
            if now-self.last_cleanup>3600:
                db.execute('DELETE FROM segment WHERE finished<?',(int(now)-3*86400,))
                self.last_cleanup=now
            if now-self.last_export>=60 and (self.history_dirty or now-self.last_export>600):
                self.history_dirty=False
                today=dt.datetime.now(t.WIB).replace(hour=0,minute=0,second=0,microsecond=0)
                hourly='SELECT camera,finished/3600,gate,sum(seconds),sum(missed),'+SUMS+' FROM segment WHERE finished>=? GROUP BY camera,finished/3600,gate'
                rows=[]
                for i,h,gate,seconds,gaps,*counts in db.execute(hourly,(int(today.timestamp())-86400,)):
                    hour=dt.datetime.fromtimestamp(h*3600,t.WIB).isoformat()
                    rows.append([hour,i,t.CAM[i]['cctv_name'],gate,round(seconds,2),gaps,*counts])
                save(self.folder/f'hours-{self.number}.json',dict(directory=DIGEST,rows=rows))
                self.last_export=now
        for i,r in states.items():
            r.pop('counts',None)
            r['mode']='server'
            if not r.get('stamp'):continue
            age=now-dt.datetime.fromisoformat(r['stamp']).timestamp()
            if age>60 and r.get('status')!='unavailable':
                r.update(status='unavailable',message='Worker stalled')
            if r.get('status')!='tracking' or r.get('profile')=='learning':continue
            gate=r.get('gate')
            if r.get('profile')=='antapani-v2':gate=[[x/640,y/480,u/640,v/480] for x,y,u,v in t.riders.LINES]
            total=recent.get((i,json.dumps(gate)))
            if total:
                seconds,missed,finished,values=total
                r.update(seconds=round(seconds,1),counts=values,gaps=missed,completed=finished)
            else:r['seconds']=0
        save(self.folder/f'status-{self.number}.json',dict(directory=DIGEST,time=now,ids=self.ids,states=states,
            lines={i:t.custom[i] for i in self.ids if i in t.custom},auto={i:[t.automatic[i]['support'],t.automatic[i].get('repeat',0)] for i in self.ids if i in t.automatic}))
    def channel(self,i,shared):
        model=t.Detector(shared)
        failures=0
        STOP.wait(random.uniform(0,8))
        while not STOP.is_set():
            with t.LOCK:t.state[i]=dict(status='loading',stamp=t.stamp())
            try:
                t.process(i,'server',model,external=lambda:not STOP.is_set(),sink=self)
                failures=0
            except Exception as e:
                t.regional.cache.pop(t.CAM[i]['id'],None)
                reason=str(e)[:55] if type(e)==ValueError else type(e).__name__
                with t.LOCK:t.state[i]=dict(status='unavailable',stamp=t.stamp(),message=reason)
                failures=min(6,failures+1)
                print('retry',i,reason,flush=True)
                STOP.wait(min(300,6*2**failures)+random.random()*6)

def worker(args):
    ids=group(args.group,args.width)
    if not ids:raise SystemExit('Invalid group')
    args.local.mkdir(parents=True,exist_ok=True)
    lock=(args.shared/f'lock-{args.group}').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    t.history=args.local/f'worker-{args.group}.sqlite'
    t.init()
    if args.seed and args.seed.is_file():
        for key,v in load(args.seed).items():
            i=int(key)
            if i not in ids or t.CAM[i]['id']!=v['id']:continue
            with t.db() as db:
                if db.execute('SELECT 1 FROM applied WHERE camera=?',(i,)).fetchone():continue
                if v.get('manual') and i not in t.custom:
                    db.execute('REPLACE INTO lines VALUES (?,?)',(i,json.dumps(v['manual'])))
                if v.get('learned'):db.execute('INSERT OR IGNORE INTO learned VALUES (?,?)',(v['id'],json.dumps(v['learned'])))
        t.init()
    sink=Sink(args.shared,args.group,ids)
    t.cv2.setNumThreads(1)
    if args.gpu:
        import onnxruntime as ort
        ort.preload_dlls(directory="")
    shared=t.Detector(provider='CUDAExecutionProvider' if args.gpu else 'CPUExecutionProvider',threads=args.threads,profile=args.detector)
    print('Worker',args.group,ids,shared.session.get_providers(),flush=True)
    pool=[threading.Thread(target=sink.channel,args=(i,shared),daemon=True) for i in ids]
    for thread in pool:thread.start()
    while not STOP.is_set():
        if not all(th.is_alive() for th in pool):raise RuntimeError('Camera thread stopped')
        sink.snapshot()
        STOP.wait(2)
    for thread in pool:thread.join(timeout=15)
    sink.last_export=0
    sink.snapshot()

class Hub:
    def __init__(self,folder,width):
        self.folder=folder
        self.width=width
        self.groups=range(math.ceil(len(DIRECT)/width))
        self.lock=threading.Lock()
    def status(self):
        out=dict(version=2,server=True,selected=68,rotate=False,directory=len(t.CAM),eligible=len(DIRECT),
            states={},lines={},auto={str(i):[v['support'],v.get('repeat',0)] for i,v in t.automatic.items()},
            workers=0,expected=len(self.groups),verifier=True,relearn=True)
        for n in self.groups:
            v=load(self.folder/f'status-{n}.json')
            if v.get('directory')!=DIGEST or abs(time.time()-v.get('time',0))>15 or v.get('ids')!=group(n,self.width):continue
            out['workers']+=1
            for i in v['ids']:out['auto'].pop(str(i),None)
            for k in ['states','lines','auto']:out[k].update(v[k])
        out['states']=live.clean(out['states'])
        out['coverage']=live.coverage(out['states'],len(DIRECT),len(out['states']))
        out['coverage']['continuous']=True
        out['receiving']=out['coverage']['receiving']
        out['counting']=out['coverage']['counting']
        out['gaps']=sum(r.get('gaps',0) for r in out['states'].values())
        return out
    def control(self,data):
        i=int(data['id'])
        if i not in DIRECT:raise ValueError
        if not any(data.get(k) for k in ['relearn','reset','gate']):return
        row={'revision':str(time.time_ns())}
        if data.get('relearn'):
            if i==68:raise ValueError
            row['relearn']=True
        elif not data.get('reset'):
            pts=list(map(float,data['gate']))
            if len(pts)!=4 or not all(0<=v<=1 for v in pts) or math.dist(pts[:2],pts[2:])<.1:raise ValueError
            row['gate']=pts
        with self.lock:
            p=self.folder/'commands.json'
            rows=load(p);rows[str(i)]=row;save(p,rows)
    def preview(self,i):
        if i not in DIRECT:return
        with self.lock:save(self.folder/'preview.json',dict(id=i,time=time.time()))
        p=self.folder/f'frame-{DIRECT.index(i)//self.width}.bin'
        try:
            if time.time()-p.stat().st_mtime>10:return
            img=p.read_bytes()
            if img[:4]==i.to_bytes(4,'big'):return img[4:]
        except FileNotFoundError:pass
    def history(self):
        stream=io.StringIO()
        writer=csv.writer(stream)
        writer.writerow(['processed_hour_WIB','camera','name','line','video_seconds','skipped_sequences',*COLUMNS])
        since=dt.datetime.now(t.WIB).date()-dt.timedelta(days=1)
        for n in self.groups:
            data=load(self.folder/f'hours-{n}.json')
            if data.get('directory')==DIGEST:
                for row in data['rows']:
                    if row[0][:10]>=str(since) and row[1] in group(n,self.width):writer.writerow(row[:6+len(COLUMNS)])
        return stream.getvalue().encode()

class Handler(t.Handler):
    def allowed(self):
        return self.headers.get('Host') in self.server.hosts and self.headers.get('Origin','') in self.server.origins
    def host_allowed(self):
        return self.headers.get('Host') in self.server.hosts
    def do_POST(self):
        if not self.allowed() or self.path!='/control' or self.headers.get('Content-Type')!='application/json':return self.send(code=403)
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=1024:raise ValueError
            data=json.loads(self.rfile.read(length))
            self.server.hub.control(data)
            self.send(dict(ok=True))
        except (TypeError,ValueError,KeyError,AttributeError):self.send(code=400)
    def do_GET(self):
        path=urlsplit(self.path).path
        # Browsers send Origin with font requests, so page files only need an allowed Host.
        if not self.allowed() and not (self.static(path) and self.host_allowed()):return self.send(code=403)
        hub=self.server.hub
        if path in ['/status','/health']:
            v=hub.status()
            if path=='/health':
                ok=v['expected']==v['workers']
                return self.send({k:v[k] for k in ['eligible','workers','expected','receiving','counting','gaps']},code=200 if ok else 503)
            return self.send(v)
        if path=='/counts.csv':return self.send(hub.history(),'text/csv')
        if path.startswith('/frame/'):
            try:img=hub.preview(int(path[7:]))
            except ValueError:return self.send(code=400)
            return self.send(img or b'','image/jpeg',200 if img else 404)
        if path in ('/','/index.html'):
            html=(t.WEB/'index.html').read_text().replace('<html lang=', '<html data-server lang=')
            html=html.replace('Connect Python','Connect server').replace('Without Python, the map uses the 18 Dec 2026 directory and the reviewed Antapani recording.','The server continues processing with this tab closed.')
            return self.send(html.encode(),'text/html; charset=utf-8')
        if path.startswith('/') and '/' not in path[1:] and (t.WEB/path[1:]).is_file():
            return self.send((t.WEB/path[1:]).read_bytes(),t.mimetypes.guess_type(path)[0] or 'application/octet-stream')
        return self.send(code=404)

def serve(args):
    hub=Hub(args.shared,args.width)
    server=t.ThreadingHTTPServer((args.bind,args.port),Handler)
    server.hub=hub
    server.hosts={f'127.0.0.1:{args.port}',f'localhost:{args.port}'}
    server.origins={'',*(f'http://{h}' for h in server.hosts)}
    if args.origin:
        u=urlsplit(args.origin)
        if u.scheme!='https' or not u.netloc or u.path:raise ValueError('Expected an HTTPS origin without a trailing slash')
        server.hosts.add(u.netloc);server.origins.add(args.origin)
    print('Hub',args.bind,args.port,flush=True)
    server.serve_forever()

def main():
    p=argparse.ArgumentParser()
    p.add_argument('role',choices=['hub','worker','plan'])
    p.add_argument('--width',type=int,default=8,choices=range(1,65))
    p.add_argument('--group',type=int,default=0)
    p.add_argument('--shared',type=Path,default=Path('exchange'))
    p.add_argument('--local',type=Path,default=Path('persistent'))
    p.add_argument('--seed',type=Path)
    p.add_argument('--bind',default='127.0.0.1')
    p.add_argument('--port',type=int,default=8787)
    p.add_argument('--origin')
    p.add_argument('--detector',choices=t.DETECTORS,default='fast')
    p.add_argument('--gpu',action='store_true')
    p.add_argument('--threads',type=int,default=2,choices=range(1,65))
    a=p.parse_args()
    if a.role=='plan':
        groups=[group(n,a.width) for n in range(math.ceil(len(DIRECT)/a.width))]
        print(json.dumps(dict(cameras=len(DIRECT),workers=len(groups),groups=groups)));return
    a.shared.mkdir(parents=True,exist_ok=True)
    if a.role=='worker':
        signal.signal(signal.SIGTERM,lambda *_:STOP.set())
        worker(a)
    else:serve(a)
if __name__=='__main__':main()
