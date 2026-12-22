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

def _cell_weights(length):
    # One pair of overlapping 8px cells per 16px block, with a Gaussian window.
    x=np.arange(16,dtype=np.float32)
    window=np.exp(-((x-8)**2)/32)
    cell=np.maximum(0,1-np.abs((x+.5)/8-np.array([[.5],[1.5]],np.float32)))
    weights=np.zeros((2*(length//8-1),length),np.float32)
    for n,start in enumerate(range(0,length-15,8)):
        weights[2*n:2*n+2,start:start+16]=cell*window
    return weights

_X_WEIGHTS=_cell_weights(32)
_Y_WEIGHTS=_cell_weights(48)
_PIXELS=np.arange(32*48)

def _portable_hog(gray):
    """Fixed 32x48 HOG for OpenCV builds without the objdetect module."""
    image=gray.astype(np.float32)
    dx=np.zeros_like(image)
    dy=np.zeros_like(image)
    dx[:,1:-1]=image[:,2:]-image[:,:-2]
    dy[1:-1,:]=image[2:,:]-image[:-2,:]
    magnitude,angle=cv2.cartToPolar(dx,dy)
    position=angle.ravel()*(9/np.pi)-.5
    left=np.floor(position)
    fraction=position-left
    index=left.astype(np.int32)%9
    votes=np.zeros((32*48,9),np.float32)
    votes[_PIXELS,index]=magnitude.ravel()*(1-fraction)
    votes[_PIXELS,(index+1)%9]=magnitude.ravel()*fraction

    # Separable spatial interpolation. Both blocks and cells use column-major order.
    vertical=_Y_WEIGHTS @ votes.reshape(48,32*9)
    cells=_X_WEIGHTS @ vertical.reshape(10,32,9)
    blocks=cells.reshape(5,2,3,2,9).transpose(2,0,3,1,4).reshape(15,36)
    # OpenCV L2-Hys uses 0.1 per bin before clipping and 0.001 afterwards.
    blocks/=np.linalg.norm(blocks,axis=1,keepdims=True)+.1*blocks.shape[1]
    np.minimum(blocks,.2,out=blocks)
    blocks/=np.linalg.norm(blocks,axis=1,keepdims=True)+.001
    return blocks.ravel()

def _hog(gray):
    native=getattr(cv2,'HOGDescriptor',None)
    if native is None:
        return _portable_hog(gray)
    return native((32,48),(16,16),(8,8),(8,8),9).compute(gray).ravel()

def features(frame,box):
    patch=crop(frame,box)
    h,w=patch.shape[:2]
    gray=cv2.cvtColor(cv2.resize(patch,(32,48)),cv2.COLOR_BGR2GRAY)
    hog=_hog(gray)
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
