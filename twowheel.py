"""Portable linear verifier for weak YOLO two-wheeler proposals."""
import math,json
from pathlib import Path
import numpy as np
import cv2
FILE=Path(__file__).with_name('twowheel.json')

def proposals(raw,minimum=.07):
    if not len(raw):return
    boxes=raw[:,:4].copy()
    boxes[:,:2]-=boxes[:,2:]/2
    for i in np.array(cv2.dnn.NMSBoxes(boxes.tolist(),raw[:,5].tolist(),minimum,.45)).flatten():
        x,y,w,h,k,p=raw[i,:6]
        if k not in (0,1,2,3,5,7) or min(w,h)<11 or not 0<x<640 or not 0<y<480:continue
        yield (x/640,y/480,w/640,h/480,int(k),float(p))

def crop(frame,box):
    H,W=frame.shape[:2]
    x,y,w,h=box[:4]
    l,r=max(0,int((x-.55*w)*W)),min(W,int((x+.55*w)*W))
    a,b=max(0,int((y-.55*h)*H)),min(H,int((y+.55*h)*H))
    return frame[a:b,l:r]

def features(frame,box):
    patch=crop(frame,box)
    h,w=patch.shape[:2]
    gray=cv2.cvtColor(cv2.resize(patch,(32,48)),cv2.COLOR_BGR2GRAY)
    hog=cv2.HOGDescriptor((32,48),(16,16),(8,8),(8,8),9).compute(gray).ravel()
    intensity=cv2.resize(gray,(5,7),interpolation=cv2.INTER_AREA).astype(float).ravel()
    intensity=(intensity-intensity.mean())/(intensity.std()+10)
    return np.r_[hog,intensity*.23,math.log(w/h)]

def overlaps(a,b):
    w,h=[max(0,min(a[j]+a[j+2]/2,b[j]+b[j+2]/2)-max(a[j]-a[j+2]/2,b[j]-b[j+2]/2)) for j in (0,1)]
    return w*h>.40*min(a[2]*a[3],b[2]*b[3])

class Verifier:
    def __init__(self,obj=None):
        m=obj if obj is not None else json.loads(FILE.read_text())
        self.coef=np.array(m['coef'])
        self.bias=m['bias']
        self.threshold=m['threshold']
    def score(self,frame,box):
        z=self.coef@features(frame,box)+self.bias
        return float(1/(1+np.exp(-z)))
    def add(self,frame,raw,hits):
        for box in proposals(raw,.085):
            if box[4] not in (1,3) or box[5]>.19:continue
            if any(overlaps(box,b) for b in hits):continue
            if self.score(frame,box)>=self.threshold:
                hits.append((*box[:4],0,box[5]))
