"""Build deployment gates and a directory-wide CSV audit from processed camera windows."""
import csv,json,sys,hashlib
from pathlib import Path
from collections import Counter
import numpy as np
from traffic import CAM,ROOT,WEB
from calibrate import fit,analyze

def crosses(gate,track):
    a,b=np.array(gate).reshape(2,2)
    u,v=np.array(track[:4]).reshape(2,2)
    axis=b-a
    norm=np.array([axis[1],-axis[0]])/np.linalg.norm(axis)
    lo,hi=(u-a)@norm,(v-a)@norm
    if lo*hi>=0 or min(abs(lo),abs(hi))<.006:return False
    return bool(0<(u+(v-u)*lo/(lo-hi)-a)@axis<axis@axis)

def publish(folders):
    for p in folders:analyze(p)
    info={};counts=Counter();allrows=[]
    evidence_file=ROOT/'track-evidence.json'
    evidence={} if folders else json.loads(evidence_file.read_text())
    for i,cam in enumerate(CAM):
        if cam.get('skip'):continue
        seen=set();samples=0;positives=0;windows=0;tracks=[];moving=0;levels=[]
        statuses=[];aspect=1.;timestamps=[]
        previous=None
        for j,root in enumerate(folders):
            p=root/f'{i}.json'
            if not p.exists():continue
            m=json.loads(p.read_text())
            if m['id']!=cam['id']:raise ValueError('Directory mismatch')
            status=m['status'];movie=root/f'{i}.ts'
            if m==previous:continue
            previous=m
            statuses.append(status)
            if status!='downloaded':continue
            key=hashlib.sha256(movie.read_bytes()).digest()
            if key in seen:continue
            seen.add(key)
            timestamps.append(m['time'])
            batch=[]
            for flow in sorted(root.glob(f'{i}-*.flow')):
                data=json.loads(flow.read_text());windows+=1
                train=flow.with_suffix('.samples')
                if train.exists():
                    labels=json.loads(train.read_text())
                    samples+=len(labels);positives+=sum(k[0] for k in labels)
                moving+=int(data['motion'])
                aspect=data['aspect']
                for r in data['rows']:
                    batch.append([*r[:4],str(j)+'/'+r[4]])
            levels.append(batch)
            tracks+=batch
        if folders:
            evidence[str(i)]=[cam['id'],samples,positives,windows,moving,levels,statuses,aspect,timestamps]
        else:
            key,samples,positives,windows,moving,levels,statuses,aspect,timestamps=evidence[str(i)]
            if key!=cam['id']:raise ValueError("Camera ID changed")
            tracks=[r for batch in levels for r in batch]
        proof=0;result=None;test=False
        if len(levels)>=2:
            pre=fit(levels[0],aspect)
            if pre:
                test=True
                proof=sum(crosses(pre['gate'],r) for r in levels[1])
                if proof:result=pre
        if not result:result=fit(tracks,aspect)
        if i==68:kind='special'
        elif cam.get('external'):kind='external'
        elif not windows:kind='unavailable'
        elif result:kind='auto'
        else:kind='learning'
        counts[kind]+=1
        detail=dict(id=cam['id'],status=kind,tracks=len(tracks))
        g=['']*4
        if kind=='auto':
            detail.update(gate=result['gate'],support=result['support'],repeat=proof)
            g=detail['gate']
        info[str(i)]=detail
        counts['decoded']+=bool(windows);counts['training']+=bool(samples);counts['positive']+=bool(positives)
        counts['windows']+=windows;counts['two_clips']+=len(levels)>1
        counts['testable']+=test and i!=68;counts['confirmed']+=bool(proof) and i!=68
        counts['tracks']+=len(tracks)
        allrows.append([i,cam['cctv_name'],cam['region'],kind,windows,samples,positives,len(tracks),moving,
            detail.get('support',''),proof if test and i!=68 else '',*g,' | '.join(statuses),' | '.join(timestamps)])
    if folders:
        if not counts['training']:raise ValueError("Run extract.py and train.py first")
        evidence_file.write_text(json.dumps(evidence,separators=(',',':')))
    with (ROOT/'camera-report.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        w=csv.writer(stream)
        w.writerow(['index','camera','region','baseline_profile','decoded_windows','training_examples','positive_pseudo_labels','moving_tracks','unstable_windows','fit_crossings','second_sample_crossings','x1','y1','x2','y2','collection_results','retrieved_WIB'])
        w.writerows(allrows)
    (ROOT/'calibration.json').write_text(json.dumps(info,separators=(',',':')))
    (WEB/'lines.json').write_text(json.dumps({k:[d['status'],d.get('repeat',0)] for k,d in info.items()},separators=(',',':')))
    print(dict(counts))
if __name__=='__main__':publish([Path(x) for x in sys.argv[1:]])
