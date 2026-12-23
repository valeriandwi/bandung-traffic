"""The page routes and the shared ID/EN dictionary in site/dist/i18n.js, which Node runs here."""
import http.client, json, re, shutil, subprocess, threading, unittest
from pathlib import Path

import traffic

WEB = Path(__file__).resolve().parent / 'site' / 'dist'
KEY = re.compile(r"""data-i(?:-html|-aria|-title|-ph|-content)?="([^"]+)"|\btr\('([^']+)'""")

@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class Dictionary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        out = subprocess.run(['node', '-e', 'console.log(JSON.stringify(require(process.argv[1])))', str(WEB / 'i18n.js')],
                             capture_output=True, text=True, check=True).stdout
        cls.words = json.loads(out)

    def test_same_keys_in_both_languages(self):
        id_, en = self.words['id'], self.words['en']
        self.assertEqual({k: 'id only' for k in id_ if k not in en} | {k: 'en only' for k in en if k not in id_}, {})
        self.assertTrue(all(id_.values()) and all(en.values()))

    def test_same_values_in_both_languages(self):
        for key, text in self.words['id'].items():
            with self.subTest(key=key):
                self.assertEqual(sorted(re.findall(r'\{\w+\}', text)), sorted(re.findall(r'\{\w+\}', self.words['en'][key])))

    def test_every_key_a_page_asks_for_exists(self):
        asked = set()
        for path in WEB.glob('*.html'):
            asked |= {a or b for a, b in KEY.findall(path.read_text())}
        for path in WEB.glob('*.js'):
            if path.name in ('i18n.js',) or '.min.' in path.name or path.name.startswith(('maplibre', 'leaflet')): continue
            asked |= {a or b for a, b in KEY.findall(path.read_text())}
        self.assertEqual(sorted(asked - set(self.words['id'])), [])

    def test_status_words(self):
        self.assertEqual([self.words['id']['road.' + k] for k in ('moving', 'slow', 'heavy', 'stopped')], ['Lancar', 'Padat', 'Macet', 'Berhenti'])

class Routes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = traffic.ThreadingHTTPServer(('127.0.0.1', 0), traffic.Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close()

    def get(self, path, follow=False):
        c = http.client.HTTPConnection('127.0.0.1', self.server.server_address[1], timeout=5)
        c.request('GET', path, headers={'Host': '127.0.0.1:8765'})
        r = c.getresponse(); body = r.read().decode('utf-8', 'replace'); c.close()
        return r.status, body, r.getheader('Location')

    def test_atlas_is_the_map_page(self):
        status, body, _ = self.get('/atlas')
        self.assertEqual(status, 200)
        self.assertIn('maplibre-gl.js', body)
        self.assertIn('<script src="i18n.js">', body)

    def test_root_is_the_commute_page_without_the_map(self):
        status, body, _ = self.get('/')
        self.assertEqual(status, 200)
        for heavy in ('maplibre', 'leaflet', 'road-links', 'hls.light', 'atlas.js', 'cameras.json'):
            self.assertNotIn(heavy, body)
        self.assertNotIn('maplibre', (WEB / 'commute.js').read_text())
        self.assertNotIn('road-links', (WEB / 'commute.js').read_text())
        self.assertEqual(self.get('/atlas?camera=5')[:2], self.get('/atlas')[:2])

    def test_old_camera_links_go_to_the_map(self):
        for query in ('camera=5', 'camera=5&lang=en', 'lang=en&camera=0', 'camera='):
            with self.subTest(query=query):
                status, _, where = self.get('/?' + query)
                self.assertEqual((status, where), (302, '/atlas?' + query))
        self.assertEqual(self.get('/?lang=en')[0], 200)

    def test_dictionary_is_served(self):
        self.assertEqual([self.get('/' + f)[0] for f in ('i18n.js', 'jams.js', 'commute.js', 'commute.css')], [200] * 4)

if __name__ == '__main__':
    unittest.main()
