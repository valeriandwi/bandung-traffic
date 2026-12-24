"""Playback is independent of vehicle measurement and public viewing is read-only."""
import http.client
import json
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch

import playback
import traffic as t

BASE = 'https://pelindung.bandung.go.id/video/camera/'
LIST = b'#EXTM3U\n#EXT-X-TARGETDURATION:5\n#EXT-X-MEDIA-SEQUENCE:3\n#EXTINF:5,\n3.ts\n'
VIDEO = b'G' + bytes(187)


class LivePlayer(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.data = {BASE+'main.m3u8': LIST, BASE+'3.ts': VIDEO}
        def get(url, limit):
            self.calls.append(url)
            return self.data[url]
        cam = dict(stream_cctv=BASE+'main.m3u8')
        self.relay = playback.Relay([cam, cam, dict(external=True)], get, budget=188)

    def test_rewrite_and_share_segments(self):
        self.data[BASE+'main.m3u8'] = b'#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=200000\na.m3u8\n'
        self.data[BASE+'a.m3u8'] = LIST
        manifest = self.relay.playlist(0)
        self.assertEqual(manifest, self.relay.playlist(0))
        key = manifest.decode().splitlines()[-1]
        self.assertRegex(key, r'^[a-f0-9]{32}\.ts$')
        for _ in range(2):
            self.assertEqual(self.relay.segment(0, key), VIDEO)
        self.assertEqual(len(self.calls), 3)
        self.relay.playlist(1)
        with self.assertRaises(KeyError):
            self.relay.segment(1, key)
        self.relay.playlists.clear()
        self.data[BASE+'a.m3u8'] = LIST.replace(b'SEQUENCE:3', b'SEQUENCE:9')
        new_key = self.relay.playlist(0).decode().splitlines()[-1]
        self.assertNotEqual(new_key, key)
        self.relay.segment(0, new_key)
        self.assertLessEqual(self.relay.used, self.relay.budget)

    def test_old_segment_links_expire_even_if_the_filename_is_reused(self):
        key = self.relay.playlist(0).decode().splitlines()[-1]
        with patch('playback.time.monotonic', return_value=time.monotonic()+120):
            with self.assertRaises(KeyError):
                self.relay.segment(0, key)
        self.assertEqual(len(self.calls), 1)

    def test_only_listed_live_media(self):
        for raw in [LIST+b'#EXT-X-ENDLIST', LIST+b'#EXT-X-KEY:METHOD=AES-128',
                    LIST.replace(b'3.ts', b'https://cctv.bandungkab.go.id/3.ts'),
                    LIST.replace(b'3.ts', b'/other/3.ts'), LIST.replace(b'3.ts', b'3.mp4')]:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                self.data[BASE+'main.m3u8'] = raw
                self.relay.playlist(0)

    def test_dashboard_queue(self):
        rows = {i:dict(status=s) for i,s in enumerate(
            ['sampling','loading','unavailable','delayed','held','recent','queued'])}
        self.assertEqual(t.public_status(rows,0)['queued'], [])
        queue = set(t.public_status(rows,0,rotation=True)['queued'])
        self.assertEqual(queue, set(t.direct_ids)-{0,1,2,3})

    def test_public_endpoints(self):
        data = {0:dict(status='recent', sourceTime=time.time(), counts=[1]*8,
                       seconds=12, profile='private', gate=[0,1,2,3], message='debug')}
        with ThreadingHTTPServer(('127.0.0.1',0),t.Handler) as server, \
                patch.object(t,'relay',self.relay), patch.object(t,'state',data), \
                patch.object(t,'assignments', {1:'rotation'}), patch.object(t,'Detector') as model, \
                patch.object(t,'heartbeat',0):
            thread = threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            def request(path, code=200, method='GET'):
                conn = http.client.HTTPConnection(*server.server_address, timeout=3)
                try:
                    conn.request(method,path,headers={'Host':'127.0.0.1:8765'})
                    response = conn.getresponse()
                    self.assertEqual(response.status,code,path)
                    return response.read()
                finally:
                    conn.close()
            try:
                for path in ('/counts.csv','/sample.csv','/frame/68','/antapani.mp4','/poster.jpg',
                             '/replay-motion.json','/control','/live/0/3.ts','/live/2/index.m3u8',
                             '/live/99/index.m3u8','/live/0/../1/index.m3u8','/counts.sqlite'):
                    request(path,404)
                request('/control',405,'POST')
                key = request('/live/0/index.m3u8').decode().splitlines()[-1]
                self.assertEqual(request('/live/0/'+key),VIDEO)
                self.assertEqual(t.assignments,{1:'rotation'})
                model.assert_not_called()
                self.assertEqual(t.heartbeat,0)
                status = json.loads(request('/status'))
                self.assertEqual(set(status),{'now','states','version','queued'})
                self.assertEqual(set(status['states']['0']),{'sourceTime','status','counts','seconds'})
                for name in ('','hls.light.min.js','player.js','labels.js','landmarks.js','atlas.js','app.js','places.json'):
                    self.assertTrue(request('/'+name))
            finally:
                server.shutdown()
                thread.join()
