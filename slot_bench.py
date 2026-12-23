"""Measure what one background camera slot costs on this computer.

Runs the rotation pipeline on a local video with no network and no real-time waits, then
reports CPU cores and memory per slot. Compare `--hw-decode` against the default on the Mac.

    python3 slot_bench.py
    python3 slot_bench.py --hw-decode --slots 8
"""
import argparse, os, sys, tempfile, threading, time, types
from pathlib import Path
import cv2
import psutil
import traffic as t

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--video',type=Path,default=t.WEB/'antapani.mp4',help='Local video treated as one live segment')
    ap.add_argument('--repeat',type=int,default=3,help='Times each slot analyses the video')
    ap.add_argument('--slots',type=int,default=1,help='Slots running at once')
    ap.add_argument('--camera',type=int,default=1,help='Camera whose counting line is used')
    ap.add_argument('--detector',choices=t.DETECTORS,default='fast')
    ap.add_argument('--hw-decode',action='store_true')
    ap.add_argument('--baseline',action='store_true',help='Disable the rotation classifiers for a comparison')
    ap.add_argument('--collect',action='store_true',help='Benchmark feature collection in a temporary directory')
    opts=ap.parse_args()
    if opts.repeat<1:ap.error('--repeat must be positive')
    if opts.baseline:t.ROTATION_MODEL=None
    if not opts.video.exists():ap.error(f'{opts.video} not found. Pass --video with any local clip, or see "Sample clips" in README.md')

    real=t.time
    clock=types.SimpleNamespace(**{k:getattr(real,k) for k in dir(real) if not k.startswith('_')})
    clock.sleep=lambda s:None
    t.time=clock
    payload=opts.video.read_bytes()
    turns={}
    lock=threading.Lock()
    def latest(i):
        with lock:turns[i]=turns.get(i,-1)+1;return turns[i],str(opts.video)
    def fetch(url,limit):
        t.source_clock.end=real.time()
        return payload
    t.latest,t.fetch=latest,fetch
    t.history=Path(tempfile.mkdtemp())/'bench.sqlite'
    t.init()
    t.rotating,t.slots,t.HW_DECODE=True,max(2,opts.slots+1),opts.hw_decode
    cv2.setNumThreads(1)

    probe=t.open_video(str(opts.video))
    fps=probe.get(cv2.CAP_PROP_FPS) or 25
    seconds=probe.get(cv2.CAP_PROP_FRAME_COUNT)/fps
    accel=probe.get(cv2.CAP_PROP_HW_ACCELERATION) if hasattr(cv2,'CAP_PROP_HW_ACCELERATION') else 0
    probe.release()

    base=t.Detector(threads=1,profile=opts.detector)
    calls={}
    class Counted:
        profile=base.profile
        def __init__(s,i):s.i,s.model=i,t.Detector(base)
        def __call__(s,frame,**kwargs):
            calls[s.i]=calls.get(s.i,0)+1
            return s.model(frame,**kwargs)
        def near_line(s,*args,**kwargs):return s.model.near_line(*args,**kwargs)
        @property
        def raw(s):return s.model.raw

    if opts.collect:
        import adaptive
        t.collector=adaptive.Collector(t.history.parent/'atlas-learning',(t.ROTATION_MODEL,t.verifier))
        t.collector.thread.start()
    proc=psutil.Process()
    start_rss=proc.memory_info().rss
    peak=[start_rss]
    stop=threading.Event()
    def watch():
        while not stop.is_set():
            peak.append(proc.memory_info().rss);real.sleep(.05)
    threading.Thread(target=watch,daemon=True).start()
    # Extra slots use other cameras that already have a counting line, so every slot does the same work.
    kind=t.profile_for(opts.camera)[0]
    cams=[opts.camera]+[c for c in t.direct_ids if c!=opts.camera and t.profile_for(c)[0]==kind][:opts.slots-1]
    def run(i):
        # Stop after the last completed segment. Checking the sequence number
        # inside wanted() used to cancel the final turn before decoding it.
        for _ in t.segments(i,'parallel',Counted(i),lambda:True):
            if turns[i]+1>=opts.repeat:break
    cpu=real.process_time();wall=real.time()
    workers=[threading.Thread(target=run,args=(i,)) for i in cams]
    for w in workers:w.start()
    for w in workers:w.join()
    cpu=real.process_time()-cpu;wall=real.time()-wall
    stop.set()
    if opts.collect:
        t.collector.stop.set()
        print('Collection test database:',t.collector.folder)
    video=seconds*opts.repeat*len(cams)
    counts=t.state[opts.camera]['counts'] or []
    print(f'decoder: {"GPU" if accel else "CPU"}  slots: {len(cams)}  video: {video:.0f} s in {wall:.1f} s')
    print(f'CPU per slot: {cpu/video:.3f} core')
    print(f'Memory per slot: {(max(peak)-start_rss)/len(cams)/2**20:.0f} MB')
    print(f'Detector passes: {calls.get(opts.camera,0)}  counted on camera {opts.camera}: {sum(counts)} {counts}')

if __name__=='__main__':main()
