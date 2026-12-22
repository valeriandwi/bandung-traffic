"""Offline checks on real video. All state is isolated from the installed dashboard."""
import datetime as dt
import tempfile,time,unittest,threading
from unittest.mock import patch
from pathlib import Path
import monitor as m
import traffic as t

class Check(unittest.TestCase):
    def test_plan(self):
        for width in [1,4,8,16,64]:
            ids=sum((m.group(j,width) for j in range((len(m.DIRECT)+width-1)//width)),[])
            self.assertEqual(ids,m.DIRECT)
            self.assertEqual(len(set(ids)),449)
    def test_hourly_columns(self):
        import csv, json
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            row=[dt.datetime.now(t.WIB).isoformat(),m.DIRECT[0],"Camera","line",12,0,*range(8)]
            (folder/'hours-0.json').write_text(json.dumps(dict(directory=m.DIGEST,rows=[row,row+["legacy"]])))
            header,current,old=csv.reader(m.Hub(folder,8).history().decode().splitlines())
            self.assertEqual(header[6:],m.COLUMNS)
            self.assertEqual(current,old)
            self.assertEqual(len(current),len(header))
    @unittest.skipUnless((t.ROOT/'antapani-test.mp4').exists(),'Needs the Antapani sample clip, see README')
    def test_parallel_no_dashboard(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)
            with patch.multiple(t,history=path/'data.sqlite',state={},custom={},automatic={},heartbeat=0):
                t.init()
                ids=m.group(12,2)
                for i in ids:t.custom[i]=[.24,.2,.72,.87]
                sink=m.Sink(path,12,ids)
                hub=m.Hub(path,2)
                model=t.Detector(threads=2,profile='fast')
                lock=threading.Barrier(2)
                clip=(t.ROOT/'antapani-test.mp4').read_bytes()
                errors=[]
                class Finished(Exception):pass
                def run(i):
                    lock.wait(timeout=20)
                    try:t.process(i,'server',t.Detector(model),lambda:True,sink)
                    except Finished:pass
                    except Exception as e:errors.append(e)
                def read(i):
                    if i in sink.keys:raise Finished()
                    return (1,'offline')
                with patch.object(t,'latest',read),patch.object(t,'fetch',lambda *_:clip):
                    pool=[threading.Thread(target=run,args=(i,)) for i in ids]
                    for th in pool:th.start()
                    for th in pool:th.join()
                self.assertFalse(errors,errors)
                self.assertFalse(t.active())
                sink.snapshot()
                v=hub.status()
                self.assertEqual(v['counting'],2)
                for i in ids:
                    r=v['states'][str(i)]
                    self.assertGreaterEqual(r['seconds'],39)
                    self.assertGreater(sum(r['counts']),0)
                    self.assertTrue(sink.duplicate(i,clip))
                    print('Fixture',i,r['seconds'],r['counts'])
                self.assertEqual(len(hub.history().splitlines()),3)
                self.assertEqual(m.Sink(path,12,ids).duplicate(ids[0],clip),True)
                hub.control(dict(id=ids[0],gate=[.2,.4,.8,.6]))
                sink.sync()
                self.assertEqual(t.custom[ids[0]],[.2,.4,.8,.6])
                hub.control(dict(id=ids[0],reset=True))
                sink.sync()
                self.assertNotIn(ids[0],t.custom)
                with patch.object(m.time,'time',return_value=time.time()+31):
                    self.assertEqual(hub.status()['workers'],0)
if __name__=='__main__':unittest.main()
