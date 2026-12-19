"""Compare the two input sizes offline with identical footage and one CPU thread."""
import time
from statistics import median
import cv2
from traffic import Detector,ROOT,WEB

def main():
    cv2.setNumThreads(1)
    models=[Detector(threads=1,profile=p) for p in ('original','fast')]
    samples={m.profile:[] for m in models}
    for video in (WEB/'antapani.mp4',ROOT/'antapani-test.mp4'):
        cap=cv2.VideoCapture(str(video),cv2.CAP_FFMPEG,[cv2.CAP_PROP_N_THREADS,1])
        try:
            if not cap.isOpened():raise RuntimeError(f'Cannot open {video}. See "Sample clips" in README.md')
            i=0
            while cap.grab():
                if i%12==0:
                    ok,frame=cap.retrieve()
                    if not ok:raise RuntimeError(f'Cannot decode frame {i}')
                    for model in (models if (i//12)%2 else models[::-1]):
                        before=time.process_time()
                        start=time.perf_counter()
                        model(frame)
                        wall=time.perf_counter()-start
                        cpu=time.process_time()-before
                        if i:samples[model.profile].append((cpu,wall))
                i+=1
        finally:cap.release()
    for name,values in samples.items():
        cpu,wall=zip(*values)
        print(f'{name}: {len(values)} frames, {sum(cpu):.3f} CPU s, {sum(wall):.3f} wall s, {median(wall)*1000:.1f} ms median')
    print('Detector only. Run benchmark.py --detector fast for reviewed crossing accuracy.')

if __name__=='__main__':main()
