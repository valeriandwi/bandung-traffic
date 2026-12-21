"""Export dated aggregate traffic samples for offline review. No video or connection data."""
from pathlib import Path
import sqlite3,json,datetime as dt,sys,collections
import traffic as t

def archive(paths):
    t.init()
    samples={}
    for path in paths:
        with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True) as db:
            batches={}
            for stamp,i,mode,duration,line,*counts in db.execute('SELECT * FROM counts ORDER BY rowid'):
                profile,gate=t.profile_for(i)
                if i==68 or not gate or gate!=json.loads(line) or duration<=0:continue
                when=dt.datetime.fromisoformat(stamp)
                a=batches.get(i)
                if not a or not 0<(when-a['end']).total_seconds()<=45 or a['seconds']>=90:
                    a=batches[i]=dict(counts=[0]*8,seconds=0)
                a.update(end=when,seconds=a['seconds']+duration,counts=[x+y for x,y in zip(counts,a['counts'])])
                if a['seconds']<12:continue
                prev=samples.get(i)
                if not prev or stamp>prev['stamp']:
                    samples[i]=dict(status='sampled',stamp=stamp,seconds=round(a['seconds'],2),
                        counts=a['counts'],gate=gate,profile=profile,archived=True)
    return samples

if __name__=='__main__':
    rows=archive([t.history]+[Path(p) for p in sys.argv[1:]])
    if not rows:raise SystemExit('No calibrated segments of 12 seconds or more')
    p=t.ROOT/'data'/'traffic-samples.json'
    p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps(rows,separators=(',',':')))
    def classify(v):
        a,b=sum(v['counts'][:4]),sum(v['counts'][4:])
        return 'two' if min(a,b)>=3 else 'one' if v['seconds']>=30 and max(a,b)>=10 and min(a,b)==0 else 'uncertain'
    print(len(rows),collections.Counter(map(classify,rows.values())))
    print([(i,t.CAM[i]['cctv_name'],v['seconds'],v['counts']) for i,v in rows.items() if classify(v)=='one'])
