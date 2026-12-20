"""Evaluate on the independent clip. --fit regenerates logistic weights using only training footage."""
import argparse,csv,json
import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment
from traffic import ROOT,WEB,Detector,Antapani,Counter,verifier
import live
import riders

def labels(split):
    with open(ROOT/'crossings.csv') as f:
        return [(r['side']=='far',float(r['elapsed_seconds'])) for r in csv.DictReader(f) if r['clip']==split]

def assign(events,truth):
    mask=np.zeros(len(events),dtype=int)
    if not events:return mask
    cost=np.array([[abs(t-u) if far==side else 100 for side,u in truth] for far,t,*_ in events])
    for i,j in zip(*linear_sum_assignment(np.where(cost<=.35,cost,100))):
        if cost[i,j]<=.35: mask[i]=1
    return mask

def frames(model,split,general=False):
    video=WEB/'antapani.mp4' if split=='train' else ROOT/'antapani-test.mp4'
    cap=cv2.VideoCapture(str(video))
    try:
        if not cap.isOpened() or cap.get(cv2.CAP_PROP_FPS)!=12:raise ValueError(f'Expected a 12 fps Antapani clip at {video}. See "Sample clips" in README.md')
        for j in range(720 if split=='train' else 480):
            ok,f=cap.read()
            if not ok:raise IOError('Short clip')
            if not general:
                if j%2==0:yield j/12,model(f),model.raw
                continue
            # Hold the focused-camera stride fixed for comparisons across machines.
            small=cv2.cvtColor(cv2.resize(f,(384,288)),cv2.COLOR_BGR2GRAY)
            if j%2==0:
                hits=model(f)
                if verifier is not None:verifier.add(f,model.raw,hits)
            elif hits:
                hits=live.Interframe.follow(previous,small,hits)
            previous=small
            yield j/12,hits,None
    finally:cap.release()

def train(model):
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    fast=model.profile=='fast'
    tracker=riders.Tracks(1.75 if fast else 1.36)
    ev=[]
    for t,_,raw in frames(model,'train'):ev.extend(tracker.step(t,riders.candidates(raw,False,.045)))
    x=np.array([r[3] for r in ev])
    y=assign(ev,labels('train'))
    scale=StandardScaler()
    clf=LogisticRegression(C=.2 if fast else .08,max_iter=500).fit(scale.fit_transform(x),y)
    w=clf.coef_[0]/scale.scale_
    data=dict(weights=w.tolist(),intercept=float(clf.intercept_[0]-w@scale.mean_),threshold=.45)
    if fast:data.update(threshold=.5,match_limit=1.75)
    filename='riders-fast.json' if fast else 'riders.json'
    (ROOT/filename).write_text(json.dumps(data,indent=2))
    print('Training candidates',len(y),'matched',int(y.sum()),flush=True)

def evaluate(model):
    old,new=[],[]
    tracker=Antapani(model.profile)
    visits=Antapani(model.profile)
    segmented=[]
    previous_visit=0
    for j,c in enumerate(tracker.gates):
        c.record=lambda k,t,j=j: old.append((j==0,t)) if k in (0,4) else None
    for t,hits,raw in frames(model,'test'):
        new.extend(tracker.step(t,hits,raw))
        if int(t//16)!=previous_visit:
            previous_visit=int(t//16)
            visits.clear()
        segmented.extend(visits.step(t,hits,raw))
    report([('baseline',old),('enhanced',new),('16s resets',segmented)])
    return old,new

def evaluate_general(model):
    events=[]
    gates=[Counter(np.array(line)/[640,480,640,480]) for line in riders.LINES]
    for j,gate in enumerate(gates):
        gate.record=lambda k,t,j=j: events.append((j==0,t)) if k in (0,4) else None
    for t,hits,_ in frames(model,'test',general=True):
        for gate in gates:gate.step(t,hits)
    report([('general',events)])

def report(results):
    truth=labels('test')
    for key,events in results:
        for side in [True,False,None]:
            filt=lambda a:[r for r in a if side is None or r[0]==side]
            ev,ref=filt(events),filt(truth)
            tp=int(assign(ev,ref).sum())
            print(key,['near','far','both'][2 if side is None else int(side)],dict(reviewed=len(ref),matched=tp,extra=len(ev)-tp,missed=len(ref)-tp,precision=round(tp/max(len(ev),1),3),recall=round(tp/len(ref),3),F1=round(2*tp/(len(ev)+len(ref)),3)))

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    mode=ap.add_mutually_exclusive_group()
    mode.add_argument('--fit',action='store_true')
    mode.add_argument('--general',action='store_true',help='Test general counting at 12 fps with detection every other frame')
    ap.add_argument('--detector',choices=('original','fast'),default='original')
    args=ap.parse_args()
    model=Detector(threads=1,profile=args.detector)
    if args.fit:train(model)
    if args.general:evaluate_general(model)
    else:evaluate(model)
