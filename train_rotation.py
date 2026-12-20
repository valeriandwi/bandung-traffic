"""Train on Bandung vehicle features and reviewed crossings. Evaluate on a separate clip."""
import argparse
import json

import cv2
import numpy as np

import benchmark
import live
import riders
import rotation_model as rm
from traffic import Counter, Detector, ROOT, WEB, verifier


def video(split, detector, appearance=None):
    path = WEB/'antapani.mp4' if split == 'train' else ROOT/'antapani-test.mp4'
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened() or cap.get(cv2.CAP_PROP_FPS) != 12:
            raise ValueError(f'Expected 12 fps sample at {path}. See README.md.')
        for i in range(720 if split == 'train' else 480):
            ok, frame = cap.read()
            if not ok:
                raise ValueError('Short sample clip')
            hits = detector(frame, rotation=appearance)
            if verifier is not None:
                verifier.add(frame, detector.raw, hits)
            yield cv2.cvtColor(cv2.resize(frame, (384, 288)), cv2.COLOR_BGR2GRAY), hits
    finally:
        cap.release()


def gates(model):
    return [Counter(np.array(g)/[640,480,640,480], rotation=model) for g in riders.LINES]


def samples(frames, offset, model):
    # Fixed 5 fps schedule. Reuse detector results across start offsets to remove
    # timing variations due to machine load. Reset at each simulated rotation turn.
    lines = gates(None)
    for j, (small, detections) in enumerate(frames[offset:]):
        if j and j*5//12 == (j-1)*5//12:
            continue
        if j % (live.TURN_SECONDS*12) == 0:
            flow = live.Interframe(rotation=model)
            flow.cost = 0
        # Precomputed detections and grey images can use the same flow and
        # gate recheck logic as live monitoring.
        hits = flow.step(lambda _, **kw: detections, None, small, 5, False, lines[0].near_gate, gray=small)
        yield (j+offset)/12, hits, j % (live.TURN_SECONDS*12) == 0


def replay(frames, model=None, collect=False):
    results = []
    for offset in range(8):
        events = []
        class Recorder:
            def __init__(self, far):
                self.far = far
            def accepts(self, track, normal):
                events.append((self.far, track['pending'][1], rm.motion(track,normal)))
                return True
        lines = gates(model)
        for i, line in enumerate(lines):
            if collect:
                line.rotation = Recorder(i == 0)
            else:
                line.record = lambda k, t, far=i==0: events.append((far,t)) if k in (0,4) else None
        for t, hits, reset in samples(frames, offset, model):
            for gate in lines:
                if reset:
                    gate.clear()
                gate.step(t, hits)
        results.append(events)
    return results


def fit_motion(frames, appearance):
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    truth = benchmark.labels('train')
    runs = replay(frames, appearance, collect=True)
    x = np.array([row[2] for events in runs for row in events])
    y = np.concatenate([benchmark.assign(events,truth) for events in runs])
    scaler = StandardScaler().fit(x)
    clf = LogisticRegression(C=.2,class_weight='balanced',max_iter=500).fit(scaler.transform(x),y)
    weights = clf.coef_[0]/scaler.scale_
    print('Training candidates across offsets',len(y),'matched',int(y.sum()))
    return dict(weights=weights.tolist(),bias=float(clf.intercept_[0]-weights@scaler.mean_),
                threshold=0.0)


def report(runs, split):
    truth = benchmark.labels(split)
    matched = [int(benchmark.assign(events,truth).sum()) for events in runs]
    tp = sum(matched)
    count = sum(map(len,runs))
    n = len(truth)*len(runs)
    print(split,dict(matched=matched,extra=count-tp,precision=round(tp/max(count,1),3),
                     recall=round(tp/n,3),F1=round(2*tp/(n+count),3)),flush=True)


def fit_appearance():
    from sklearn.linear_model import LogisticRegression
    # Use high-confidence vehicle crops from the Bandung survey, then upweight
    # reviewed examples of angkots and other hard negatives. No raw images needed.
    with np.load(ROOT/'training-features.npz') as survey:
        cat = survey['category']
        mask = np.isin(cat, (2,7,5))
        x = survey['X'][mask]
        y = np.where(cat[mask]==7, 1, np.where(cat[mask]==5, 2, 0))
        ids = survey['ids'][mask]
    with np.load(ROOT/'rotation-reviewed.npz') as reviewed:
        x = np.vstack([x,reviewed['x']]).astype(float)
        weights = np.r_[np.ones(len(y)), np.full(len(reviewed['y']),6.)]
        y = np.r_[y,reviewed['y']]
        ids = np.r_[ids,reviewed['ids']]
    print('Appearance training crops by class',np.bincount(y),'cameras',len(set(ids)))
    clf = LogisticRegression(C=.5, max_iter=600).fit(x,y,sample_weight=weights)
    return dict(weights=clf.coef_.round(7).tolist(),bias=clf.intercept_.tolist())


def train(detector):
    appearance = fit_appearance()
    verifier = rm.Appearance(appearance)
    motion = fit_motion(list(video('train',detector,verifier)), verifier)
    return dict(appearance=appearance, motion=motion)


def evaluate(detector, model):
    for label, classifier in [('Before',None), ('Rotation',model)]:
        frames = list(video('test',detector,classifier))
        print(label,flush=True)
        report(replay(frames,classifier),'test')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fit',action='store_true',help='Fit and save the model using training data only')
    args = parser.parse_args()
    cv2.setNumThreads(1)
    detector = Detector(threads=1,profile='fast')
    if args.fit:
        data = train(detector)
        rm.FILE.write_text(json.dumps(data,indent=2)+'\n')
    else:
        model = rm.load()
        if model is None:
            parser.error('Run --fit first')
        evaluate(detector,model)
