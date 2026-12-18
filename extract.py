"""Extract local, short training windows. Run before train.py."""
import json,sys,time
from pathlib import Path
import cv2,numpy as np
import traffic as t

def extract(folder, rounds=3):
    model=t.Detector()
    cv2.setNumThreads(1)
    for r in range(rounds):
        for file in sorted(folder.glob('*.ts')):
            base=folder/(file.stem+'-'+str(r))
            if base.with_suffix('.npz').exists():continue
            c=cv2.VideoCapture(str(file),cv2.CAP_FFMPEG,[cv2.CAP_PROP_N_THREADS,1])
            fps=c.get(5)
            if not 1<=fps<=100:fps=25
            offset=round(fps*r*3)
            if offset and c.get(7)>0 and offset+fps>c.get(7):
                c.release()
                continue
            frames=[];times=[];key=None
            for n in range(offset+round(2.6*fps)):
                if not c.grab():break
                if n<offset or n-offset<round(len(frames)*fps/8):continue
                ok,b=c.retrieve()
                if not ok:break
                if len(frames)<=10:key=b
                frames.append(cv2.cvtColor(cv2.resize(b,(384,288)),cv2.COLOR_BGR2GRAY))
                times.append(n/fps)
            c.release()
            if key is None:
                print('no frames',base,flush=True);continue
            hits=model(key)
            cv2.imwrite(str(base)+'.jpg',key,[cv2.IMWRITE_JPEG_QUALITY,92])
            np.savez(str(base)+'.npz',gray=frames,t=times,raw=model.raw,hits=np.array(hits).reshape(-1,6),size=key.shape[:2])
            print(base,len(frames),len(hits),flush=True)
if __name__=='__main__':extract(Path(sys.argv[1]),int(sys.argv[2]) if len(sys.argv)>2 else 3)
