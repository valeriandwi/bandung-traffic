"""Collect one bounded public HLS segment per compatible camera for local calibration."""
from concurrent.futures import ThreadPoolExecutor
import os,sys,time,json,random,threading
from pathlib import Path
import traffic as t
lock=threading.Lock()
last=0.0
def collect(folder,retry=False,ids=None):
    folder=Path(folder)
    folder.mkdir(exist_ok=True,parents=True)
    def one(i):
        global last
        c=t.CAM[i]
        meta=folder/f'{i}.json'
        video=folder/f'{i}.ts'
        if meta.exists() and (video.exists() or not retry):return
        status={'index':i,'id':c['id'],'time':t.stamp()}
        if c.get('external') or c.get('skip'):
            status['status']='Skipped' if c.get('skip') else 'Provider player only'
        else:
            with lock:
                time.sleep(max(0,.36-(time.monotonic()-last)))
                last=time.monotonic()
            try:
                seq,url=t.latest(i)
                data=t.fetch(url,24*1024**2)
                if len(data)<1000:raise ValueError('Missing video')
                video.write_bytes(data)
                status.update(status='downloaded',size=len(data),sequence=seq)
            except Exception as e:
                status['status']=str(e)[:65] if type(e) is ValueError else type(e).__name__
        meta.write_text(json.dumps(status))
        print(i,status['status'],flush=True)
    if ids is None:ids=list(range(len(t.CAM)))
    random.Random(12).shuffle(ids)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(one,ids))
if __name__=='__main__':
    collect(sys.argv[1],'--retry' in sys.argv)
