"""Estimate one perpendicular screen-space gate for the dominant stream of traffic."""
import json,sys,math
from pathlib import Path
import numpy as np
import cv2

def segment(points,window):
    path=np.array(points)
    if len(path)<4:return
    dist=np.linalg.norm(path[-1]-path[0])
    length=np.linalg.norm(np.diff(path,axis=0),axis=1).sum()
    if dist<.05 or dist<.82*length:return
    return [*path[0].tolist(),*path[-1].tolist(),window]

def paths(gray,hits,window):
    # Track a group of corners inside each detection in both time directions.
    k=min(10,len(gray)-1)
    if k<3:return [],False
    H,W=gray.shape[1:]
    dims=np.array([W,H])
    mid=gray[k]
    pts=cv2.goodFeaturesToTrack(mid,120,.02,10)
    if pts is None or len(pts)<18:return [],False
    for dest in [gray[0],gray[-1]]:
        q,ok,err=cv2.calcOpticalFlowPyrLK(mid,dest,pts,None)
        kept=(ok.ravel()>0)&(err.ravel()<23)
        if kept.sum()<14 or np.median(np.linalg.norm((pts-q)[kept],axis=2))>4:return [],True
    seeds=[];centers=[];labels=[]
    for x,y,w,h,cls,conf in hits:
        if conf<.28 or not .04<y<.96 or min(w*W,h*H)<8:continue
        a,b=np.maximum(0,((np.array([x,y])-.43*np.array([w,h]))*dims).astype(int))
        u,v=np.minimum(dims,((np.array([x,y])+.43*np.array([w,h]))*dims).astype(int))
        pts=cv2.goodFeaturesToTrack(mid[b:v,a:u],16,.018,2)
        if pts is None or len(pts)<3:continue
        labels.extend([len(centers)]*len(pts))
        centers.append(np.array([x,y]))
        seeds.extend(pts[:,0]+[a,b])
    if not seeds:return [],False
    tracks=[[p] for p in centers]
    for step in [-1,1]:
        p=np.float32(seeds)
        idx=np.array(labels)
        for j in range(k+step,len(gray) if step==1 else -1,step):
            q,ok,err=cv2.calcOpticalFlowPyrLK(gray[j-step],gray[j],p,None,winSize=(15,15),maxLevel=3)
            d=q-p
            good=(ok.ravel()>0)&(err.ravel()<26)&(np.linalg.norm(d,axis=1)<64)
            mask=np.zeros(len(idx),bool)
            for z in np.unique(idx[good]):
                ids=np.flatnonzero(good&(idx==z))
                if len(ids)<3:continue
                med=np.median(d[ids],axis=0)
                ids=ids[np.linalg.norm(d[ids]-med,axis=1)<max(2,.23*np.linalg.norm(med))]
                if len(ids)<3:continue
                point=tracks[z][0 if step<0 else -1]+np.median(d[ids],axis=0)/dims
                if np.any((point<.01)|(point>.99)):continue
                mask[ids]=True
                if step<0:tracks[z].insert(0,point)
                else:tracks[z].append(point)
            if not mask.any():break
            p,idx=q[mask],idx[mask]
    return [s for track in tracks if (s:=segment(track,window))],False

def fit(rows,aspect):
    """Rows are normalized start, end and time-window ID. Require repeated crossings."""
    if len(rows)<3:return
    scale=np.array([1,aspect])
    p,q=(np.array([r[j:j+2] for r in rows])*scale for j in (0,2))
    d=q-p
    d/=np.linalg.norm(d,axis=1)[:,None]
    votes=np.abs(d@d.T)>.87
    use=votes[np.argmax(votes.sum(1))]
    if use.sum()<max(3,.52*len(rows)):return
    normal=np.linalg.eigh(d[use].T@d[use])[1][:,-1]
    if normal[np.argmax(abs(normal))]<0:normal=-normal
    axis=np.array([-normal[1],normal[0]])
    lo=np.minimum(p@normal,q@normal);hi=np.maximum(p@normal,q@normal)
    mid=np.median((p[use]+q[use])/2,axis=0)
    best=None
    for offset in np.linspace(lo[use].min(),hi[use].max(),81):
        through=use&(lo+.009<offset)&(hi-.009>offset)
        ids=np.flatnonzero(through)
        if len(ids)<3 or len({rows[i][4] for i in ids})<2:continue
        a,b=p[ids],q[ids]
        t=(offset-a@normal)/((b-a)@normal)
        z=(a+(b-a)*t[:,None])@axis
        center=normal*offset+axis*np.median(z)
        if np.any((center/scale<.10)|(center/scale>.90)):continue
        radius=min(scale)*.17
        low=min(z.min()-.07,np.median(z)-radius)
        high=max(z.max()+.07,np.median(z)+radius)
        for n in range(2):
            if abs(axis[n])<1e-6:continue
            x,y=sorted((np.array([.025,.975])*scale[n]-normal[n]*offset)/axis[n])
            low=max(x,low);high=min(y,high)
        if high-low<.16 or low>=z.min() or high<=z.max():continue
        pts=[*((normal*offset+low*axis)/scale),*((normal*offset+high*axis)/scale)]
        rank=(len(ids),-abs(offset-mid@normal))
        if best is None or rank>best[0]:
            best=rank,dict(gate=np.round(pts,5).tolist(),support=len(ids),tracks=len(rows))
    if best:return best[1]

def analyze(folder):
    cv2.setNumThreads(1)
    for f in sorted(folder.glob('*-*.npz')):
        dest=f.with_suffix('.flow')
        if dest.exists():continue
        with np.load(f) as x:
            rows,moving=paths(x['gray'],x['hits'],f.stem)
            h,w=x['size']
            dest.write_text(json.dumps(dict(rows=rows,aspect=h/w,motion=moving,frames=len(x['t']))))
if __name__=='__main__':analyze(Path(sys.argv[1]))
