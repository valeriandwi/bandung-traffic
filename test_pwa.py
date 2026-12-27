"""Check the install package through the public routes of the dashboard."""
import http.client
import json
import struct
import threading
import unittest
from contextlib import closing

import traffic


class InstallPackage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=traffic.ThreadingHTTPServer(('127.0.0.1',0),traffic.Handler)
        threading.Thread(target=cls.server.serve_forever,daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def fetch(self,path,mime):
        with closing(http.client.HTTPConnection(*self.server.server_address,timeout=5)) as c:
            c.request('GET',path,headers={'Host':'127.0.0.1:8765'})
            response=c.getresponse()
            self.assertEqual(response.status,200,path)
            self.assertEqual(response.getheader('Content-Type').split(';')[0],mime)
            self.assertEqual(response.getheader('Cache-Control'),'no-store')
            return response.read()

    def test_manifest_and_icons(self):
        manifest=json.loads(self.fetch('/manifest.webmanifest','application/manifest+json'))
        self.assertEqual(manifest['start_url'], '/')
        self.assertEqual(manifest['scope'], '/')
        self.assertEqual(manifest['display'],'standalone')
        self.assertEqual({(i['purpose'],i['sizes']) for i in manifest['icons']},
                         {('any','192x192'),('any','512x512'),('maskable','512x512')})
        for icon in manifest['icons']+[dict(src='/apple-touch-icon.png',sizes='180x180')]:
            png=self.fetch(icon['src'],'image/png')
            self.assertEqual(png[:8],b'\x89PNG\r\n\x1a\n')
            self.assertEqual(struct.unpack('>II',png[16:24]),tuple(map(int,icon['sizes'].split('x'))))

    def test_offline_assets(self):
        for script in ('sw','pwa','i18n'):
            self.fetch('/'+script+'.js','text/javascript')
        self.fetch('/pwa.css','text/css')
        self.fetch('/manrope.woff2','font/woff2')
        offline=self.fetch('/offline.html','text/html')
        self.assertIn(b'id="savedList"',offline)
        self.assertNotIn(b'src="app.js"',offline)
        for path in ('/','/atlas?camera=48'):
            doc=self.fetch(path,'text/html')
            self.assertIn(b'href="/manifest.webmanifest"',doc)
            self.assertIn(b'href="/apple-touch-icon.png"',doc)
