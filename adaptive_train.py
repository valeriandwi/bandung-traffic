"""Fit conservative linear updates on CPU. Invoked by the collector, never by a request."""
import os
import sys
import time
from pathlib import Path

if __name__ == '__main__':
    # Apply limits before importing numerical libraries.
    for key in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','VECLIB_MAXIMUM_THREADS'):
        os.environ[key] = '1'
    if sys.platform == 'linux':
        import resource
        resource.setrlimit(resource.RLIMIT_CPU, (30, 35))
        resource.setrlimit(resource.RLIMIT_AS, (512*1024**2, 512*1024**2))
        os.sched_setscheduler(0, os.SCHED_IDLE, os.sched_param(0))

import hashlib
import json
import sqlite3
import numpy as np
from adaptive import ACTIVE, CLASSES, DB, RETENTION, ROOT, atomic, base_id, coefficients


def shipped():
    bike = json.loads((ROOT/'twowheel.json').read_text())
    return dict(base=base_id(), bike=dict(weights=[bike['coef']], bias=[bike['bias']]),
                heavy=json.loads((ROOT/'rotation-model.json').read_text())['appearance'])


def held_out(camera):
    # Every view of a camera, including night views, stays on one side.
    return hashlib.sha256(camera.encode()).digest()[0] < 64


def load(folder):
    with sqlite3.connect((folder/DB).as_uri()+'?mode=ro', uri=True, timeout=1) as db:
        rows = db.execute('SELECT id,camera,night,kind,features FROM samples WHERE stamp>=? ORDER BY id',
                          (int(time.time())-RETENTION,)).fetchall()
    if not rows:
        raise ValueError('empty training set')
    x = np.stack([np.frombuffer(v, '<f2') for *_,v in rows]).astype('f')
    if x.shape != (len(rows),576) or not np.isfinite(x).all():
        raise ValueError('bad training features')
    return (x, np.array([CLASSES.index(k) for _,_,_,k,_ in rows]),
            np.array([cam for _,cam,*_ in rows]), np.array([bool(n) for _,_,n,*_ in rows]), rows[-1][0])


def score(model, x):
    z = x @ np.asarray(model['weights'], dtype='f').T + np.asarray(model['bias'], dtype='f')
    if z.shape[1] == 1:
        z = np.column_stack((np.zeros(len(x), dtype='f'), z[:,0]))
    z -= z.max(axis=1, keepdims=True)
    np.exp(z, out=z)
    return z / z.sum(axis=1, keepdims=True)


def fit(base, x, y):
    # Always start at the factory weights to avoid accumulating pseudo-label drift.
    w = np.asarray(base['weights'], dtype='f')
    b = np.asarray(base['bias'], dtype='f')
    candidate = dict(weights=w.copy(), bias=b.copy())
    rng = np.random.default_rng(74)
    weight = np.sqrt(len(y)/(np.bincount(y)*len(np.unique(y)))).clip(.7, 2).astype('f')
    for _ in range(3):
        order = rng.permutation(len(x))
        for start in range(0,len(x),64):
            ids = order[start:start+64]
            features, labels = x[ids], y[ids]
            error = score(candidate, features)
            error[np.arange(len(ids)),labels] -= 1
            error = error[:,-len(w):] * weight[labels,None]
            candidate['weights'] -= .025*(error.T @ features / len(ids) + .1*(candidate['weights']-w))
            candidate['bias'] -= .025*error.mean(axis=0)
    # Limit how far the unreviewed local examples can move the decision boundary.
    return dict(weights=(w + .25*(candidate['weights']-w)).tolist(),
                bias=(b + .25*(candidate['bias']-b)).tolist())


def decisions(p, threshold):
    if p.shape[1] == 2:
        return (p[:,1] >= threshold).astype(int)
    # Same accept/relabel tests as rotation_model.Appearance.heavy_vote.
    car,truck,bus = p.T
    return np.select([car>.88,(truck>.4)&(truck>2*bus),(bus>.4)&(bus>2*truck)], [0,1,2], -1)


def metrics(model, x, y, threshold):
    p = score(model,x)
    pred = decisions(p,threshold)
    recall = [float(np.mean(pred[y==k] == k)) for k in range(p.shape[1])]
    wrong = int(np.sum((pred >= 0) & (pred != y)))
    return dict(recall=recall, balanced=float(np.mean(recall)), wrong=wrong)


def anchor(name):
    # Historical regression guard only. Some of these features trained the original model.
    if name == 'heavy':
        with np.load(ROOT/'rotation-reviewed.npz', allow_pickle=False) as z:
            return z['x'].astype('f'), z['y']
    with np.load(ROOT/'training-features.npz', allow_pickle=False) as z:
        return z['X'], z['y']


def evaluate(name, base, incumbent, x, kinds, cameras, nights, threshold):
    keep = kinds > 0 if name == 'heavy' else np.ones(len(kinds),bool)
    y = kinds-1 if name == 'heavy' else (kinds==0).astype(int)
    test = keep & np.array([held_out(c) for c in cameras])
    train = keep & ~test
    classes = 3 if name == 'heavy' else 2
    info = dict(train=np.bincount(y[train], minlength=classes).tolist(),
                test=np.bincount(y[test], minlength=classes).tolist(),
                training_cameras=len(set(cameras[train])), test_cameras=len(set(cameras[test])))
    if (min(info['train']) < 32 or min(info['test']) < 12 or
            info['training_cameras'] < 8 or info['test_cameras'] < 4):
        return None, dict(info, result='insufficient camera or class coverage')
    candidate = fit(base,x[train],y[train])
    def check(model):
        return metrics(model,x[test],y[test],threshold)
    before, after = check(incumbent), check(candidate)
    info.update(before=before, candidate=after)
    if (after['balanced'] < before['balanced']+.005 or after['wrong']>before['wrong'] or
            any(a<b for a,b in zip(after['recall'],before['recall']))):
        return None, dict(info, result='no consistent held-out gain')
    # Reject a step backwards for either lighting group or previously checked examples.
    for period in (False,True):
        subset = test & (nights==period)
        if np.bincount(y[subset], minlength=classes).min() < 2:
            return None, dict(info, result='missing day or night examples')
        truth = y[subset]
        def correct(model):
            return decisions(score(model,x[subset]),threshold)==truth
        if correct(candidate).sum() < correct(incumbent).sum():
            return None, dict(info, result='lighting regression')
    ref, truth = anchor(name)
    new = decisions(score(candidate,ref),threshold)
    for model in (base,incumbent):
        old = decisions(score(model,ref),threshold)
        if name == 'heavy' and np.any((new != old) & (new != truth) & ((old == truth) | (new >= 0))):
            return None, dict(info, result='reviewed example regression')
        for k in range(classes):
            if np.sum((new == truth) & (truth == k)) < np.sum((old == truth) & (truth == k)):
                return None, dict(info, result='reference regression')
    return candidate, dict(info, result='promoted')


def run(folder):
    x, kinds, cameras, nights, through = load(folder)
    base = shipped()
    path = folder / ACTIVE
    active = coefficients(json.loads(path.read_text())) if path.exists() else base
    update = dict(active)
    threshold = json.loads((ROOT/'twowheel.json').read_text())['threshold']
    report = dict(time=int(time.time()), through=through, samples=len(x), night=int(nights.sum()),
                  validation='camera-disjoint detector pseudo-labels')
    changed = False
    for name in ('bike','heavy'):
        model, report[name] = evaluate(name,base[name],active[name],x,kinds,cameras,nights,threshold)
        if model is not None:
            update[name] = model
            changed = True
    if changed:
        coefficients(update)
        atomic(folder/'previous.json',active)
        atomic(path,update)
    atomic(folder/'report.json',report)
    print('Learning:',json.dumps(report),flush=True)
    return report


if __name__ == '__main__':
    run(Path(sys.argv[1]).resolve())
