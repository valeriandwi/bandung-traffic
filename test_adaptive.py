"""Offline tests: no provider, camera credentials or production database required."""
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import numpy as np
import adaptive as a
import adaptive_train as train


class AdaptiveChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.db = a.open_samples(self.folder)
        self.addCleanup(self.db.close)
        self.raw = np.array([[320,240,120,96,3,.91],[60,60,50,50,0,.94],
                             [210,60,45,45,2,.6],[135,150,45,45,7,.85]],float)
        self.frame = np.random.default_rng(123).integers(0,255,(480,640,3),dtype='u1')
        self.now = int(time.time())

    def test_queue_is_bounded_and_drops_instead_of_waiting(self):
        worker = a.Collector(self.folder, None)
        worker.offer('A',False,self.frame,self.raw)
        worker.next_capture = 0
        worker.offer('B',True,self.frame,self.raw)
        self.assertEqual(worker.inbox.qsize(),1)
        self.assertEqual(worker.inbox.get_nowait()[0],'A')
        worker.offer('C',True,self.frame,self.raw)
        self.assertTrue(worker.inbox.empty())

    def test_only_features_confident_vehicles_and_deduplication(self):
        def save(dt,frame):
            return a.collect(self.db,'A',self.now+dt,True,frame,self.raw)
        self.assertEqual(save(0,self.frame),2)
        self.assertEqual(save(1,255-self.frame),0)
        self.assertEqual(save(601,self.frame),0)
        with patch.object(a,'PER_CLASS',1):
            self.assertEqual(save(602,255-self.frame),2)
        self.assertEqual(sorted(self.db.execute('SELECT kind,night,length(features) FROM samples')),
                         [(3,1,1152),(7,1,1152)])

    def test_idle_guard(self):
        with patch('adaptive.shutil.disk_usage') as usage:
            usage.return_value.free = 10*a.MIB
            self.assertFalse(a.headroom(self.folder))
            usage.return_value.free = 1000*a.MIB
            with patch('os.getloadavg',return_value=(2,2,2)):
                self.assertFalse(a.headroom(self.folder))

    def test_cadence_expiry_and_missing_classes(self):
        rows = [('a',self.now,0,3,np.zeros(576,'<f2').tobytes())]*256
        self.db.executemany('INSERT INTO samples(camera,stamp,night,kind,features) VALUES (?,?,?,?,?)',rows)
        self.db.commit()
        self.assertTrue(a.due(self.folder,self.db,self.now))
        report = train.run(self.folder)
        self.assertIn('insufficient',report['bike']['result'])
        self.assertFalse((self.folder/a.ACTIVE).exists())
        self.assertFalse(a.due(self.folder,self.db,self.now+2*a.INTERVAL))
        self.db.executemany('INSERT INTO samples(camera,stamp,night,kind,features) VALUES (?,?,?,?,?)',rows)
        self.db.commit()
        self.assertFalse(a.due(self.folder,self.db,self.now+86400))
        self.assertTrue(a.due(self.folder,self.db,self.now+2*a.INTERVAL))
        self.db.execute('UPDATE samples SET stamp=0')
        self.db.commit()
        with self.assertRaises(ValueError):train.load(self.folder)

    def test_promotion_and_rejection(self):
        # Synthetic separable data, held out by camera, with day and night in both classes.
        cameras = np.repeat([str(i) for i in range(80)],8)
        kinds = np.arange(len(cameras))%4
        nights = np.arange(len(cameras))%8 >= 4
        x = np.zeros((len(kinds),576),dtype='f')
        x[:,0] = np.where(kinds==0,8,-8)
        base = dict(weights=[[0.]*576], bias=[0.])
        args = ('bike',base,base,x,kinds,cameras,nights,.5)
        with patch.object(train,'anchor',return_value=(x,(kinds==0).astype(int))):
            model, result = train.evaluate(*args)
            self.assertEqual(result['result'],'promoted')
            self.assertIsNotNone(model)
            self.assertEqual(train.evaluate('bike',base,model,*args[3:])[0],None)
        with patch.object(train,'anchor',return_value=(x,(kinds!=0).astype(int))):
            self.assertIn('regression',train.evaluate(*args)[1]['result'])
        split = np.array([train.held_out(c) for c in cameras])
        self.assertFalse(set(cameras[split]) & set(cameras[~split]))

    def test_reload_validates_before_switching_and_rolls_back(self):
        initial = object()
        worker = a.Collector(self.folder,initial)
        path = self.folder/a.ACTIVE
        d = train.shipped()
        a.atomic(path,d)
        worker.reload()
        self.assertEqual(worker.current[0].appearance.shape,(3,576))
        self.assertEqual(worker.current[1].coef.shape,(576,))
        path.unlink()
        worker.reload()
        self.assertIs(worker.current,initial)
        d['heavy']['bias']=[0,1]
        a.atomic(path,d)
        with self.assertRaises(ValueError):worker.reload()
        self.assertIs(worker.current,initial)
        with self.assertRaises(ValueError):a.coefficients({'base':'another model'})

    def test_publish_one_model_keeps_other_and_backup(self):
        def outcome(name, base, *args):
            if name=='heavy':return None,{'result':'rejected'}
            return dict(base,bias=[base['bias'][0]+.01]),{'result':'promoted'}
        with patch.object(train,'evaluate',side_effect=outcome), patch.object(train,'load',return_value=(
            np.zeros((1,576)),np.zeros(1),np.zeros(1),np.zeros(1),1)):
            train.run(self.folder)
        previous = json.loads((self.folder/'previous.json').read_text())
        active = json.loads((self.folder/a.ACTIVE).read_text())
        self.assertEqual(previous, train.shipped())
        self.assertEqual(previous['heavy'],active['heavy'])
        self.assertNotEqual(previous['bike'],active['bike'])
