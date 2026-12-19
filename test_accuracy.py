"""Accuracy check sheet and clip recording."""
import io, contextlib, tempfile, unittest
from pathlib import Path
import cv2
import numpy as np
import accuracy_check as a

def row(name,period,atlas,hand):
    r=dict(clip=name,camera=1,name='x',start_wib='',period=period,seconds=12,gate='')
    r.update({f'atlas_{c}':v for c,v in zip(a.CLASSES,atlas)})
    r.update({f'hand_{c}':v for c,v in zip(a.CLASSES,hand)})
    return r

def clip(path,frames=30,fps=10):
    out=cv2.VideoWriter(str(path),cv2.VideoWriter_fourcc(*'mp4v'),fps,(64,48))
    for _ in range(frames):out.write(np.zeros((48,64,3),np.uint8))
    out.release()

class Accuracy(unittest.TestCase):
    def test_summary(self):
        rows=[row('a','day',[8,4,0,1],[10,4,1,0]),row('b','night',[3,2,0,0],[2,2,0,0]),row('c','day',[1,1,1,1],['','','',''])]
        out=a.summarise(rows)
        self.assertEqual(out['clips'],2)
        two=out['classes']['all']['2w']
        self.assertEqual((two['hand'],two['atlas'],two['difference'],two['clipError']),(12,11,-8,25))
        self.assertIsNone(out['classes']['all']['bus']['difference'])
        self.assertEqual(out['classes']['day']['total']['hand'],15)
        self.assertEqual(out['classes']['night']['clips'],1)

    def test_score_sheet(self):
        folder=Path(tempfile.mkdtemp())
        a.write_sheet(a.sheet_path(folder),[row('a','day',[8,4,0,1],[10,4,1,0])])
        buffer=io.StringIO()
        with contextlib.redirect_stdout(buffer):self.assertEqual(a.main(['--folder',str(folder),'score']),0)
        self.assertIn('-20%',buffer.getvalue());self.assertIn('+1 extra',buffer.getvalue())
        a.write_sheet(a.sheet_path(folder),[row('a','day',[8,4,0,1],['','','',''])])
        with contextlib.redirect_stdout(io.StringIO()):self.assertEqual(a.main(['--folder',str(folder),'score']),1)

    def test_record_joins_segments(self):
        folder=Path(tempfile.mkdtemp())
        clip(folder/'part.mp4')
        part=(folder/'part.mp4').read_bytes()
        calls={'n':0}
        def latest(i):
            calls['n']+=1
            return calls['n'],'part'
        fake=type('T',(),{'latest':staticmethod(latest),'fetch':staticmethod(lambda url,limit:part)})
        seconds=a.record(fake,1,folder/'clip.ts',seconds=7)
        self.assertGreaterEqual(seconds,7)
        self.assertEqual(calls['n'],3)

    def test_line_copy(self):
        folder=Path(tempfile.mkdtemp())
        clip(folder/'in.mp4',frames=5)
        a.draw_line(folder/'in.mp4',folder/'out.mp4',[[.1,.1,.9,.9]])
        cap=cv2.VideoCapture(str(folder/'out.mp4'))
        ok,frame=cap.read()
        self.assertTrue(ok)
        self.assertGreater(frame[24,32].sum(),100)

    def test_period(self):
        self.assertEqual([a.period(h) for h in (5,6,17,18)],['night','day','day','night'])

if __name__=='__main__':unittest.main()
