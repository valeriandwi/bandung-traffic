"""Refresh the camera survey. Keeps temporary videos only for the duration of the run."""
import argparse,sys,time,json
from pathlib import Path
from tempfile import TemporaryDirectory
import collect,extract,calibrate,train,report,traffic

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--refresh',action='store_true',help='Resurvey direct HLS sources and overwrite model and baseline files')
    a=p.parse_args()
    if not a.refresh:p.print_help();return
    import sklearn
    with TemporaryDirectory(prefix='bandung-survey-') as temp:
        folders=[]
        ids=None
        for j,rounds in enumerate([3,2,2]):
            folder=Path(temp)/str(j)
            folders.append(folder)
            collect.collect(folder,ids=ids)
            extract.extract(folder,rounds)
            calibrate.analyze(folder)
            if j==0:
                ids=[]
                for i in range(len(traffic.CAM)):
                    status=json.loads((folder/f'{i}.json').read_text())['status']
                    if status not in ['HTTP 404','Provider player only','Skipped']:ids.append(i)
            if j==1:
                retry=[]
                for i in ids:
                    rows=[];aspect=.75
                    for k,path in enumerate(folders):
                        for file in path.glob(f'{i}-*.flow'):
                            d=json.loads(file.read_text())
                            aspect=d['aspect']
                            rows.extend([*r[:4],str(k)+'/'+r[4]] for r in d['rows'])
                    status=json.loads((folder/f'{i}.json').read_text())['status']
                    usable=any(list(f.glob(f'{i}-*.flow')) for f in folders)
                    if i!=68 and not calibrate.fit(rows,aspect) and (usable or status in ('ConnectTimeout','ReadTimeout','ConnectionError')):
                        retry.append(i)
                ids=retry
                if not ids:break
        train.train(folders)
        report.publish(folders)
if __name__=='__main__':main()
