"""Fit a local appearance classifier to detector pseudo-labels. Uses no cloud APIs."""
from pathlib import Path
from collections import Counter
import sys,json
import numpy as np
import cv2
from twowheel import features,proposals,overlaps,FILE

def collect(folder):
    for f in sorted(folder.glob('*-*.npz')):
        dest=f.with_suffix('.samples')
        if dest.exists():continue
        with np.load(f) as data:raw=data['raw']
        frame=cv2.imread(str(f.with_suffix('.jpg')))
        boxes=list(proposals(raw))
        samples=[]
        for box in boxes:
            k,p=box[4:]
            if p<(.44 if k in (1,3) else .53):continue
            if k==0 and any(b[4] in (1,3) and overlaps(b,box) for b in boxes):continue
            samples.append((int(k in (1,3)),features(frame,box).tolist(),k))
        # Background negatives outside detector proposals, including quiet cameras.
        rng=np.random.default_rng(int(f.stem.split('-')[0])+int(f.stem.split('-')[1])*1000)
        for _ in range(12):
            x,y=rng.uniform(.12,.88,2)
            b=(x,y,.08,.18)
            if any(overlaps(box,b) for box in boxes):continue
            samples.append((0,features(frame,b).tolist(),-1))
            break
        dest.write_text(json.dumps(samples))

def train(folders):
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score
    from sklearn.model_selection import GroupShuffleSplit
    from threadpoolctl import threadpool_limits
    datafile=FILE.with_name("training-features.npz")
    if folders:
        rows=[]
        for folder in folders:
            collect(folder)
            for f in sorted(folder.glob('*.samples')):
                i=int(f.stem.split('-')[0])
                rows.extend([(i,*v) for v in json.loads(f.read_text())])
        X=np.array([r[2] for r in rows],dtype=np.float32)
        y=np.array([r[1] for r in rows])
        ids=np.array([r[0] for r in rows])
        category=np.array([r[3] for r in rows])
        if len(set(ids))<4 or len(set(y))<2:raise SystemExit("Too little training data")
        np.savez_compressed(datafile,X=X,y=y,ids=ids,category=category)
    else:
        with np.load(datafile,allow_pickle=False) as data:
            X,y,ids,category=[data[k] for k in ('X','y','ids','category')]
    X=X.astype(float)
    dev,test=next(GroupShuffleSplit(n_splits=1,test_size=.25,random_state=61).split(X,y,ids))
    def fit(idx):
        with threadpool_limits(limits=1):
            return LogisticRegression(C=1.8,class_weight='balanced',max_iter=500).fit(X[idx],y[idx])
    scores=fit(dev).predict_proba(X[test])[:,1]
    threshold=.88
    labels=y[test]
    pred=scores>=threshold
    metrics=dict(cameras=len(set(ids)),positive_cameras=len(set(ids[y==1])),objects=len(y),positives=int(y.sum()),
        classes=dict(Counter(map(str,category))),heldout_cameras=len(set(ids[test])),heldout_samples=len(test),
        heldout_positive=int(labels.sum()),accepted=int(pred.sum()),true_positive=int(labels[pred].sum()),
        area_roc=round(float(roc_auc_score(labels,scores)),4))
    final=fit(np.arange(len(y)))
    print(metrics)
    out=dict(metrics=metrics,threshold=threshold,coef=final.coef_[0].tolist(),bias=float(final.intercept_[0]))
    FILE.with_suffix('.tmp').write_text(json.dumps(out))
    FILE.with_suffix('.tmp').replace(FILE)

if __name__=='__main__':train([Path(x) for x in sys.argv[1:]])
