"""Optional distributed deployment. A worker runs a small, explicit camera group.
Exchange only aggregate statistics through a private mounted directory.
"""
import argparse, hashlib, json, math, os, sys, threading, time
from pathlib import Path

def save(path,obj):
    tmp=path.with_name('.'+path.name+'.'+str(os.getpid()))
    tmp.write_text(json.dumps(obj,allow_nan=False))
    tmp.replace(path)

def load(path):
    try:return json.loads(path.read_text())
    except (ValueError,OSError):return {}

def fingerprint(cams):
    return hashlib.sha256(json.dumps(cams,sort_keys=True).encode()).hexdigest()

def receive(folder,env):
    folder.mkdir(parents=True,exist_ok=True)
    digest=fingerprint(env['CAM'])
    old={}
    while True:
        try:
            with env['LOCK']:gates=dict(env['custom'])
            if gates!=old or not (folder/'gates.json').exists():
                save(folder/'gates.json',gates)
                old=gates
            incoming={}
            for path in folder.glob('group-*.json'):
                obj=load(path)
                if obj.get('directory')!=digest or abs(time.time()-obj.get('time',0))>30:continue
                for k,v in obj.get('states',{}).items():
                    i=int(k)
                    if not 0<=i<len(env['CAM']):continue
                    counts=v.get('counts')
                    if counts is not None and (len(counts)!=8 or not all(type(n)==int and n>=0 for n in counts)):continue
                    incoming[i]=dict(v,mode='fleet')
            with env['LOCK']:
                for i,v in list(env['state'].items()):
                    if v.get('mode')=='fleet' and i not in incoming:env['state'].pop(i)
                for i,v in incoming.items():
                    if i!=env['selected'] and i not in env['assignments']:env['state'][i]=v
        except (OSError,TypeError,ValueError,AttributeError) as e:
            print('Fleet snapshot error',e,flush=True)
        time.sleep(3)

def main():
    import traffic as t
    p=argparse.ArgumentParser()
    p.add_argument('folder',type=Path)
    p.add_argument('--group',required=True,type=int,help='Zero-based group number')
    p.add_argument('--size',type=int,default=2,choices=range(1,9))
    p.add_argument('--plan',action='store_true',help='Print assignments without opening any streams')
    a=p.parse_args()
    channels=[i for i,cam in enumerate(t.CAM) if not cam.get("external")]
    if a.group<0 or a.group*a.size>=len(channels):p.error('Group outside camera directory')
    ids=channels[a.group*a.size:(a.group+1)*a.size]
    print('Total groups', math.ceil(len(channels)/a.size),flush=True)
    for i in ids:print(i,t.CAM[i]['cctv_name'],flush=True)
    if a.plan:return
    a.folder.mkdir(parents=True,exist_ok=True)
    t.history=t.ROOT/f'group-{a.group}.sqlite'
    t.init()
    path=a.folder/f'group-{a.group}.json'
    digest=fingerprint(t.CAM)
    stop=threading.Event()
    def channel(i):
        model=t.Detector()
        while not stop.is_set():
            with t.LOCK:t.state[i]=dict(status='loading',stamp=t.stamp())
            try:t.process(i,'fleet',model,external=lambda:not stop.is_set())
            except Exception as e:
                with t.LOCK:t.state[i]=dict(status='unavailable',stamp=t.stamp(),message=type(e).__name__)
                stop.wait(40)
    def update():
        gates=load(a.folder/'gates.json')
        for i in ids:
            v=gates.get(str(i))
            if isinstance(v,list) and len(v)==4 and all(type(x) in [float,int] and 0<=x<=1 for x in v) and math.dist(v[:2],v[2:])>=.1:
                t.custom[i]=v
            elif v is None:t.custom.pop(i,None)
    update()
    for i in ids:threading.Thread(target=channel,args=(i,),daemon=True).start()
    try:
        while True:
            update()
            with t.LOCK:data={i:t.state[i] for i in ids if i in t.state}
            save(path,dict(time=time.time(),directory=digest,states=data))
            time.sleep(3)
    except KeyboardInterrupt:stop.set()
if __name__=='__main__':main()
