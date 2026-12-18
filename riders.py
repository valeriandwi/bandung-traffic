"""Association and learned crossing validation for the Antapani 01 view."""
import math
import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment

# Far vertical, near horizontal. Coordinates in the 640 x 480 reference view.
LINES = [(250,195,250,333),(280,345,604,345)]

def candidates(raw,zoom,threshold=.04):
    if not len(raw):return []
    # Raw fields x,y,w,h,best class,score,person,bicycle,car,motorcycle,bus,truck
    raw=raw[np.isin(raw[:,4],[0,1,2,3,5,7])]
    b=raw[:,:4].copy()
    b[:,:2]-=b[:,2:]/2
    hits=[]
    for i in np.array(cv2.dnn.NMSBoxes(b.tolist(),raw[:,5].tolist(),threshold,.45)).flatten():
        x,y,w,h,k,p,person,cycle,car,moto,bus,truck=raw[i]
        if zoom:
            far=y<320
            r=(340 if far else 380)/640
            x=x*r+(80 if far else 240)
            y=(y-(0 if far else 320))*r+(180 if far else 250)
            w*=r;h*=r
        else:far=y+.41*x<427
        if w<7 or h<10:continue
        if k==0:y+=.22*h
        if k in [1,3]:y-=.10*h
        if far and not (115<x<395 and 204<y<364 and y+.41*x<435):continue
        if not far and not (215<x<612 and 260<y<435 and y+.41*x>414):continue
        if any(a[0]==far and abs(a[1]-x)<.31*(w+a[3]) and abs(a[2]-y)<.31*(h+a[4]) and (a[5] in [1,3,0])==(k in [1,3,0]) for a in hits):continue
        hits.append((far,x,y,w,h,k,p,person,max(cycle,moto),max(car,bus,truck)))
    return hits

def features(a,far):
    t,x,y,w,h,k,p,r,m,c=np.array(a).T
    dt=t[-1]-t[0]
    dx=(x[-1]-x[0])/dt
    dy=(y[-1]-y[0])/dt
    progress=dx if far else dy
    return [float(far),len(a),dt,progress,abs(dy+.33*dx) if far else abs(dx+.6*dy),
        w.mean(),h.mean(),np.mean(w/h),np.std(w/h),p.mean(),p.max(),r.max(),m.max(),c.max(),
        np.mean(k==0),np.mean((k==1)|(k==3)),np.mean(c),np.mean(m),np.mean(r),np.std(y if far else x)]
class Tracks:
    def __init__(self,match_limit=1.36):
        self.match_limit=match_limit
        self.tracks=[]
    def step(self,t,hits):
        result=[]
        for far in [True,False]:
            active=[a for a in self.tracks if a['far']==far and t-a['data'][-1][0]<.56]
            ds=[(t,*d[1:]) for d in hits if d[0]==far]
            cost=np.zeros((len(active),len(ds)))
            for i,track in enumerate(active):
                a=track['data']
                prev,x,y,w,h,k,*_=a[-1]
                dt=t-prev
                vx,vy=(162,-53) if far else (-79,124)
                if len(a)>1:
                    q,u,v,*_=a[max(0,len(a)-4)]
                    vx=.33*vx+.67*(x-u)/(prev-q)
                    vy=.33*vy+.67*(y-v)/(prev-q)
                for j,(_,X,Y,W,H,K,*_) in enumerate(ds):
                    cost[i,j]=(math.hypot(X-x-vx*dt,Y-y-vy*dt)/(12+dt*52+.12*w)
                      +.36*abs(math.log(W/w))+.3*abs(math.log(H/h))
                      +.4*((k in [0,1,3])!=(K in [0,1,3])))
            used=set()
            for i,j in zip(*linear_sum_assignment(np.minimum(cost,self.match_limit))):
                if cost[i,j]>=self.match_limit:continue
                used.add(j)
                track=active[i];a=track['data'];z=a[-1];d=ds[j];a.append(d)
                axis,line=(1,250) if far else (2,345)
                if z[axis]<line<=d[axis] and track['event'] is None:
                    ratio=(line-z[axis])/(d[axis]-z[axis])
                    cross=z[3-axis]+ratio*(d[3-axis]-z[3-axis])
                    if (195<cross<333 if far else 280<cross<604):
                        track['event']=(z[0]+ratio*(t-z[0]),cross)
                if not track['done'] and track['event'] and len(a)>=3 and d[axis]-a[0][axis]>24:
                    when,where=track['event']
                    result.append((far,when,where,features(a,far)))
                    track['done']=True
                if len(a)>10:a.pop(0)
            for j,d in enumerate(ds):
                if j not in used:self.tracks.append(dict(data=[d],event=None,done=False,far=far))
        self.tracks=[a for a in self.tracks if t-a['data'][-1][0]<.56]
        return result

class RiderModel:
    """Velocity and appearance classifier. Applies only at the two calibrated gates."""
    def __init__(self,params):
        self.params=params
        self.reset()
    def reset(self):
        self.tracker=Tracks(self.params.get('match_limit',1.36))
        self.recent=[]
    def step(self,t,raw):
        events=[]
        self.recent=[e for e in self.recent if t-e[1]<1.5]
        for far,when,cross,features in self.tracker.step(t,candidates(raw,False,.045)):
            z=np.dot(features,self.params['weights'])+self.params['intercept']
            p=1/(1+math.exp(-max(-50,min(50,z))))
            if p<self.params['threshold']:continue
            if any(g==far and abs(u-when)<.23 and abs(y-cross)<(15 if far else 26)
                   for g,u,y in self.recent):continue
            self.recent.append((far,when,cross))
            events.append((far,when,cross,p))
        return events
