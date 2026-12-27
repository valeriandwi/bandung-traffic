"""Offline regression cases for V1.1 recovery, playback and coverage."""
import asyncio
import json
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import Mock, patch

import daily
import live
import traffic as t


class Recovery(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.ring = live.Rotation(range(40),lambda: self.now)
        self.ready = lambda i: True

    def test_retry_while_ring_is_still_in_first_pass(self):
        ring = self.ring
        self.assertEqual(ring.take(self.ready),0)
        ring.done(0,False)
        self.now = 59
        self.assertIsNone(ring.next_check(self.ready))
        self.now = 60
        self.assertEqual(ring.next_check(self.ready),0)
        self.assertIsNone(ring.next_check(lambda i:False))
        ring.checked(0,60,False)
        self.assertIsNone(ring.next_check(self.ready))
        self.now = 180
        self.assertEqual(ring.next_check(self.ready),0)
        ring.checked(0,180,True)
        self.assertTrue(ring.resting(0))
        self.assertEqual(ring.take(self.ready),0)
        self.assertIsNone(ring.next_check(self.ready))
        ring.done(0,True)
        self.assertFalse(ring.resting(0))
        self.assertEqual(ring.passes,0)
        self.assertFalse(ring.checks or ring.recoveries or ring.failures)

    def test_checks_back_off_without_waiting_for_a_full_ring(self):
        ring=self.ring
        ring.restore({1:1})
        for delay in (120,240,480,900,900):
            self.now=ring.checks[1]
            ring.checked(1,self.now,False)
            self.assertEqual(ring.checks[1]-self.now,delay)
        self.assertEqual(ring.failures[1],1)

    def test_recoveries_are_bounded_and_late_responses_ignored(self):
        ring = self.ring
        ring.restore({30:1,31:1,32:1})
        self.now = 60
        for i in (30,31,32):
            ring.checked(i,60,True)
        visits=[]
        for _ in range(17):
            i=ring.take(self.ready)
            visits.append(i)
            ring.done(i,True)
        self.assertEqual(visits[::8],[30,31,32])
        self.assertEqual([i for i in visits if i<30],list(range(14)))
        ring.checked(31,60,True)
        self.assertFalse(ring.recoveries)

    def test_priority_visit_not_duplicated_later_in_same_pass(self):
        ring=self.ring
        ring.restore({2:1})
        self.now=60
        ring.checked(2,60,True)
        visits=[]
        for _ in range(4):
            i=ring.take(self.ready)
            ring.done(i,True)
            visits.append(i)
        self.assertEqual(visits,[2,0,1,3])

    def test_expired_trackers_released_without_waiting_for_a_full_pass(self):
        pool=live.CameraPool({**vars(t),'backoff':{}},1)
        self.addCleanup(pool.workers.shutdown)
        stale,recent=Mock(),Mock()
        pool.contexts={4:stale,5:recent}
        pool.ended={4:20,5:96}
        with patch.object(live.time,'monotonic',return_value=100):
            self.assertIsNone(pool.context(3))
            self.assertIs(pool.context(5),recent)
        stale.close.assert_called_once()
        recent.close.assert_not_called()
        self.assertFalse(pool.contexts)

    def test_only_the_playlist_is_fetched(self):
        manifest=b'#EXTM3U\n#EXT-X-MEDIA-SEQUENCE:11\n#EXTINF:10,\n11.ts\n'
        with patch.object(t,'fetch',return_value=manifest) as get:
            self.assertEqual(t.probe_playlist(0)[0],11)
            get.assert_called_once_with(t.CAM[0]['stream_cctv'],100000,timeout=(2,3))

    def test_successful_playlist_does_not_mark_feed_available(self):
        env={**vars(t),'rotating':True,'active':lambda:True,'assignments':{},
             'state':{1:dict(status='unavailable')},'backoff':{}}
        pool=live.CameraPool(env,1)
        self.addCleanup(pool.workers.shutdown)
        pool.rotation=self.ring
        pool.rotation.restore({1:3})
        self.now=250
        env['probe_playlist']=lambda i:(5,'ok')
        async def run():
            task=asyncio.create_task(pool.check_failed())
            try:
                for _ in range(100):
                    if pool.rotation.recoveries:break
                    await asyncio.sleep(.01)
                self.assertIn(1,pool.rotation.recoveries)
                self.assertEqual(env['state'][1]['status'],'unavailable')
                self.assertFalse(env['assignments'])
            finally:
                task.cancel()
                await asyncio.gather(task,return_exceptions=True)
        asyncio.run(run())

    def test_relay_proof_expires_independently_of_counts(self):
        row={0:dict(status='unavailable')}
        with patch.object(t.relay,'video_seen',{0:100}):
            result=t.public_status(row,103)['states'][0]
            self.assertEqual(result,dict(status='unavailable',videoAvailable=True))
            self.assertEqual(t.public_status(row,146)['states'][0],row[0])
        self.assertEqual(row[0],dict(status='unavailable'))


class Coverage(unittest.TestCase):
    def test_raw_crossings_include_short_samples_without_extrapolating_them(self):
        cameras=[{}, {}, {'external':True}, {'skip':True}]
        def sample(i,s,n):
            return ('2026-12-24T09:05:10+07:00',i,s,n,0,0,0,0,0,0,0)
        report=daily.estimate([sample(0,12,4),sample(1,4,2),sample(3,60,5)],[],cameras,{})
        self.assertEqual((report['observed'],report['sampledSeconds']),(6,16))
        self.assertEqual((report['sampledCameras'],report['eligibleCameras']),(2,2))
        self.assertEqual((report['measuredCameraHours'],report['vehicles']),(1,1200))


@unittest.skipUnless(shutil.which('node'),'Requires Node')
class Search(unittest.TestCase):
    def test_aliases_and_typos(self):
        source=(Path(__file__).parent/'site/dist/app.js').read_text()
        helpers=source[source.index('const normalizeStreet='):source.index('function list()')]
        result=subprocess.check_output(['node','-e',helpers+"""
        const names=['Jl. Ir. H. Juanda','Jalan Ir. H. Djuanda','Jln Ir H Djuanda'];
        console.log(JSON.stringify([new Set(names.map(normalizeStreet)).size,
          nearWord('pasetur','pasteur'),nearWord('pasteurr','pasteur'),
          nearWord('pastur','pasteur'),nearWord('pastexr','pasteur'),
          nearWord('dago','daga'),nearWord('pasar','pasteur')]));
        """],text=True)
        self.assertEqual(json.loads(result),[1,True,True,True,True,False,False])
