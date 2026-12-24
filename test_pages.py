"""The page routes and the shared ID/EN dictionary in site/dist/i18n.js, which Node runs here."""
import http.client, json, re, shutil, subprocess, threading, unittest
from pathlib import Path

import daily, traffic

WEB = Path(__file__).resolve().parent / 'site' / 'dist'
KEY = re.compile(r"""data-i(?:-html|-aria|-title|-ph)?="([^"]+)"|\btr\('([^']+)'""")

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

class Markup(unittest.TestCase):
    def test_no_fixed_language_in_the_map_page_labels(self):
        # A label written straight into atlas.html stays English; it has to be a data-i-* key.
        html = (WEB / 'atlas.html').read_text()
        self.assertEqual(re.findall(r' (?:aria-label|title|placeholder)="[^"]*"', html), [])

    def test_star_and_notice_announce_themselves(self):
        html = (WEB / 'atlas.html').read_text()
        self.assertRegex(html, r'<button id="save" aria-pressed=')
        self.assertIn('<div id="notice" role="status"', html)

class Routes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = traffic.ThreadingHTTPServer(('127.0.0.1', 0), traffic.Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close()

    def get(self, path):
        c = http.client.HTTPConnection('127.0.0.1', self.server.server_address[1], timeout=5)
        c.request('GET', path, headers={'Host': '127.0.0.1:8765'})
        r = c.getresponse(); body = r.read().decode('utf-8', 'replace'); c.close()
        return r.status, body

    def test_atlas_is_the_map_page(self):
        status, body = self.get('/atlas')
        self.assertEqual(status, 200)
        self.assertIn('maplibre-gl.js', body)
        self.assertIn('<script src="i18n.js">', body)
        self.assertIn('id="landmarkMenu"', body)
        self.assertLess(body.index('<script src="landmarks.js">'), body.index('<script src="atlas.js">'))

    def test_camera_link_opens_the_map(self):
        # Until the commute page exists, / and the old camera link still show the map.
        self.assertEqual(self.get('/atlas?camera=5'), self.get('/atlas'))
        self.assertEqual(self.get('/?camera=5'), self.get('/atlas'))

    def test_data_panel_explains_every_csv_column_and_has_its_openers(self):
        status, body = self.get('/atlas')
        self.assertIn('<dialog id="data"', body)
        for column in daily.COLUMNS:
            self.assertIn(f'<dt>{column}</dt><dd data-i="data.col.{column}">', body)
        self.assertEqual(body.count('class="dataOpen"'), 2)  # the help dialog and the daily report
        self.assertIn('id="dailyCsv"', body)

    def test_dictionary_is_served(self):
        self.assertEqual(self.get('/i18n.js')[0], 200)

if __name__ == '__main__':
    unittest.main()
