import vps as v
from unittest.mock import patch
import unittest,tempfile,time,resource,sys
from pathlib import Path
t=v.t

class Tests(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        isolation=patch.multiple(t,history=Path(directory.name)/'vps.sqlite',state={},custom={},images={},
                                 evidence={},backoff={},automatic=t.automatic.copy(),continuous=False,paused=False)
        isolation.start()
        self.addCleanup(isolation.stop)
        self.addCleanup(t.cv2.setNumThreads,t.cv2.getNumThreads())
        v.initialize(Path(directory.name))
        self.plan=v.Planner('rotation')
        self.plan.load()
    def test_all_schedules(self):
        for mode in v.DELAYS:
            p=v.Planner(mode,[24,25])
            for n in range(680):
                i=p.pick(10000+n)
                self.assertIn(i,v.IDS)
                p.last[i]=n+1
                p.completed+=1
            self.assertEqual(set(p.last),set(v.IDS))
        with self.assertRaises(ValueError):v.Planner('priority')
        with self.assertRaises(ValueError):v.Planner('priority',[next(i for i,c in enumerate(t.CAM) if c.get('external'))])
    def test_priority_is_bounded(self):
        p=v.Planner('priority',[24,25])
        turns=[]
        for n in range(12):
            i=p.pick(1000+n*30)
            p.last[i]=1000+n*30
            p.completed+=1
            turns.append(i)
        self.assertEqual(turns[3::4],[24,25,24])
        self.assertEqual(len(set(turns)-{24,25}),9)
        p.current=24
        self.assertEqual(v.Job(p).seconds,32)
        p.current=0
        self.assertEqual(v.Job(p).seconds,16)
    def test_recovery(self):
        p=self.plan
        i=p.pick(time.time())
        p.begin(i)
        replacement=v.Planner('rotation')
        replacement.load()
        self.assertNotEqual(i,replacement.pick(time.time()))
        p.finish(i,v.Job(p),'HTTP 404',2)
        self.assertGreater(p.next[i],time.time()+170)
        self.assertEqual(v.status(p)['coverage']['offline'],1)
        with t.db() as con:
            con.execute("INSERT INTO counts(processed_wib) VALUES ('2000-01-01')")
        p.next_cleanup=0
        p.prune()
        with t.db() as con:self.assertFalse(con.execute('SELECT * FROM counts').fetchall())
    def test_old_reading(self):
        p=self.plan
        row=dict(status='recent',sourceTime=time.time()-46,counts=[0]*8,seconds=12,road={'observed':time.time()-46})
        p.samples[3]=row
        t.state[3]=row
        self.assertNotIn(3,v.status(p)['states'])
        self.assertTrue(v.status(p,True)['states'][3]['archived'])
        row['sourceTime']-=86400
        self.assertFalse(v.status(p,True)['states'])
    def test_real_clip(self):
        # Exercise the general counting pipeline, using a test line and no network.
        clip=(t.WEB/'antapani.mp4').read_bytes()
        p=self.plan
        model=t.Detector(threads=1)
        with patch.object(t,'latest',lambda i:(1,'recording')), patch.object(t,'fetch',lambda *_:clip):
            start=time.monotonic()
            job=v.visit(p,24,model)
            elapsed=time.monotonic()-start
            peak=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/(1048576 if sys.platform=='darwin' else 1024)
            print(f'Clip {job.record[3] if job.record else 0}s • wall {elapsed:.2f}s • process peak {peak:.1f} MiB • {t.state[24].get("message","ok")}',flush=True)
            self.assertIsNotNone(job.record)
            self.assertTrue(15<=job.record[3]<=16)
            self.assertTrue(sum(job.record[5:])>0)
            self.assertIn(24,v.status(p)['states'])
            restored=v.Planner('rotation')
            restored.load()
            self.assertIn(24,restored.samples)
            self.assertIsNone(v.visit(restored,24,model).record)
            with t.db() as con:self.assertEqual(con.execute('SELECT COUNT(*) FROM counts').fetchone()[0],1)
if __name__=='__main__':unittest.main()
