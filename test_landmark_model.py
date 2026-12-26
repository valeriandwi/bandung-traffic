"""The detailed 3D landmark models: limits read from the real GLB files, when a model shows, what happens when
it is missing, and how the new files are served. The map itself is checked in a browser, not here."""
import hashlib, http.client, json, re, shutil, struct, subprocess, threading, unittest, zlib
from pathlib import Path

import traffic

DIST = Path(__file__).resolve().parent / 'site' / 'dist'
KB = 1000
LIMITS = dict(bytes=400 * KB, triangles=40000, texture=1024, textures=1, three_gzip=200 * KB)


def glb(path):
    """The JSON part and the binary part of a .glb."""
    data = Path(path).read_bytes()
    magic, version, length = struct.unpack('<4sII', data[:12])
    assert magic == b'glTF' and length == len(data)
    (n, kind), pos, out = struct.unpack('<I4s', data[12:20]), 20, {}
    while True:
        out[kind] = data[pos:pos + n]
        pos += n
        if pos >= len(data):
            break
        n, kind = struct.unpack('<I4s', data[pos:pos + 8]); pos += 8
    return json.loads(out[b'JSON']), out.get(b'BIN\0', b'')


def webp_size(blob):
    """Width and height from the header of a WebP file, whichever of its three layouts it uses."""
    assert blob[:4] == b'RIFF' and blob[8:12] == b'WEBP'
    kind = blob[12:16]
    if kind == b'VP8X':
        return 1 + int.from_bytes(blob[24:27], 'little'), 1 + int.from_bytes(blob[27:30], 'little')
    if kind == b'VP8L':
        bits = int.from_bytes(blob[21:25], 'little')
        return 1 + (bits & 0x3FFF), 1 + (bits >> 14 & 0x3FFF)
    assert kind == b'VP8 '
    w, h = struct.unpack('<HH', blob[26:30])
    return w & 0x3FFF, h & 0x3FFF


def models():
    out = subprocess.run(['node', '-e', """
        const {places} = require('./landmarks.js');
        console.log(JSON.stringify(places.filter(p => p.model)));
    """], cwd=DIST, capture_output=True, text=True, check=True).stdout
    return json.loads(out)


class ModelFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.places = models()
        cls.names = [p['model'] for p in cls.places]

    def test_every_landmark_model_exists_and_its_name_carries_its_hash(self):
        self.assertCountEqual(self.names, [p.name for p in DIST.glob('*.glb')])
        for name in self.names:
            with self.subTest(name=name):
                path = DIST / name
                self.assertTrue(path.is_file(), 'a landmark points at a model that is not in site/dist')
                self.assertEqual(re.fullmatch(r'[a-z0-9-]+\.([0-9a-f]{8})\.glb', name).group(1),
                                 hashlib.sha256(path.read_bytes()).hexdigest()[:8])

    def test_every_model_is_within_the_limits(self):
        for name in self.names:
            with self.subTest(name=name):
                size = (DIST / name).stat().st_size
                self.assertLessEqual(size, LIMITS['bytes'])
                doc, binary = glb(DIST / name)
                triangles = 0
                for mesh in doc['meshes']:
                    for prim in mesh['primitives']:
                        self.assertIn(prim.get('mode', 4), (4,), 'only triangle lists')
                        triangles += doc['accessors'][prim['indices']]['count'] // 3
                self.assertLessEqual(triangles, LIMITS['triangles'])
                self.assertEqual(len(doc['images']), LIMITS['textures'])
                source = lambda t: t.get('source', t.get('extensions', {}).get('EXT_texture_webp', {}).get('source'))
                self.assertEqual({source(t) for t in doc['textures']}, {0}, 'every texture is the one image')
                image = doc['images'][0]
                self.assertEqual(image['mimeType'], 'image/webp')
                view = doc['bufferViews'][image['bufferView']]
                blob = binary[view['byteOffset']:view['byteOffset'] + view['byteLength']]
                self.assertEqual(webp_size(blob), (LIMITS['texture'],) * 2)

    def test_meshopt_only_no_draco_and_no_ktx2(self):
        for name in self.names:
            with self.subTest(name=name):
                doc, _ = glb(DIST / name)
                used = set(doc.get('extensionsUsed', []))
                self.assertIn('EXT_meshopt_compression', used)
                self.assertFalse({e for e in used if 'draco' in e.lower() or 'ktx' in e.lower()})

    def test_detailed_landmarks_match_the_city_height_scale(self):
        self.assertTrue({'sate', 'merdeka', 'mosque', 'flame', 'monju', 'cathedral', 'pasupati', 'trans-studio', 'gbla'} <= {p['key'] for p in self.places})
        for place in self.places:
            self.assertEqual(place['modelHeight'], 1.45, place['name'])


class ThreeBundle(unittest.TestCase):
    def test_one_minified_file_within_the_size_target_with_its_licence(self):
        files = [p for p in DIST.iterdir() if re.fullmatch(r'three\.min\.[0-9a-f]{8}\.js', p.name)]
        self.assertEqual(len(files), 1, 'exactly one three.js build is kept')
        data = files[0].read_bytes()
        self.assertEqual(re.fullmatch(r'three\.min\.([0-9a-f]{8})\.js', files[0].name).group(1),
                         hashlib.sha256(data).hexdigest()[:8])
        self.assertLessEqual(len(zlib.compress(data, 9)), LIMITS['three_gzip'])
        self.assertIn('MIT', (DIST / 'three-license.txt').read_text())

    def test_the_loader_imports_the_file_that_exists_and_nothing_loads_it_up_front(self):
        loader = (DIST / 'landmark3d.js').read_text()
        named = re.search(r"THREE='(three\.min\.[0-9a-f]{8}\.js)'", loader).group(1)
        self.assertTrue((DIST / named).is_file())
        self.assertNotRegex(loader, r'^\s*import\b', 'a static import would load three.js with the page')
        html = (DIST / 'atlas.html').read_text()
        self.assertNotRegex(html, r'three\.min|\.glb')
        self.assertLess(html.index('landmarks.js'), html.index('landmark3d.js'))
        self.assertLess(html.index('landmark3d.js'), html.index('atlas.js'))
        self.assertLess(len(loader.encode()), 12 * KB, 'the loader is the only part of this on the first page')


@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class WhenItShows(unittest.TestCase):
    def run_node(self, body):
        done = subprocess.run(['node', '-e', "const assert=require('node:assert/strict');"
                               "const D=require('./landmark3d.js');" + body], cwd=DIST, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr[-1500:])

    def test_only_in_3d_from_zoom_16_when_near_on_a_capable_phone(self):
        self.run_node("""
            const ok = {view3: true, flat: false, zoom: 16, near: true, weak: false, saveData: false, failed: false};
            assert.equal(D.wanted(ok), true);
            assert.equal(D.wanted({...ok, zoom: 17.65}), true);
            // the map opens in 3D at 15.4: 3D being on is not enough
            assert.equal(D.wanted({...ok, zoom: 15.4}), false);
            assert.equal(D.wanted({...ok, zoom: 15.999}), false);
            assert.equal(D.wanted({...ok, view3: false}), false);
            assert.equal(D.wanted({...ok, flat: true}), false);
            assert.equal(D.wanted({...ok, near: false}), false);
            assert.equal(D.wanted({...ok, weak: true}), false);
            assert.equal(D.wanted({...ok, saveData: true}), false);
            assert.equal(D.wanted({...ok, failed: true}), false);
            assert.equal(D.MIN_ZOOM, 16);
        """)

    def test_of_the_wanted_ones_only_the_nearest_two_may_show(self):
        self.run_node("""
            const at = (id, d) => ({id, d});
            assert.deepEqual(D.nearest([at('a', 5)]), ['a']);
            assert.deepEqual(D.nearest([at('a', 5), at('b', 1), at('c', 3)]), ['b', 'c']);
            assert.equal(D.KEEP, 2);
        """)

    # A fake three.js and a map with four wanted landmarks, to drive the real layer without WebGL.
    FAKE = """
        const meshes = [];
        let loads = 0, freed = 0;
        const gate = {pending: []};                      // loads wait here when the test wants to finish them by hand
        class Scene { constructor() { this.children = []; } add(m) { this.children.push(m); }
                      remove(m) { this.children = this.children.filter(c => c !== m); } }
        const fake = async () => ({
            WebGLRenderer: class { constructor() { this.capabilities = {getMaxAnisotropy: () => 1}; }
                setPixelRatio() {} resetState() {} setViewport() {} render() {} dispose() {} },
            Scene, Camera: class {}, MeshoptDecoder: {},
            MeshBasicMaterial: class { constructor(o) { Object.assign(this, o); } dispose() {} },
            GLTFLoader: class { setMeshoptDecoder() { return this; }
                async loadAsync() {
                    loads++;
                    if (gate.hold) await new Promise(r => gate.pending.push(r));
                    const mesh = {isMesh: true, userData: {}, material: {name: '', map: {dispose() {}}, dispose() {}},
                        geometry: {dispose() { freed++; this.disposed = true; }}, matrixWorld: {clone() { return {}; }}};
                    meshes.push(mesh);
                    return {scene: {updateMatrixWorld() {}, traverse(f) { f(mesh); }}};
                } },
        });
        console.warn = (...a) => { console.error('WARN', ...a); };
        global.maplibregl = {MercatorCoordinate: {fromLngLat: ([x, y]) => ({x, y, meterInMercatorCoordinateUnits: () => 1e-8})}};
        global.matchMedia = () => ({matches: false});
        const names = ['merdeka', 'mosque', 'cathedral', 'sate'];
        // pixel position of each landmark on screen, moved by the test
        const px = {merdeka: [300, 300], mosque: [420, 300], cathedral: [380, 380], sate: [500, 300]};
        const places = names.map(k => ({key: k, at: [px[k][0], 0], angle: 0, model: k + '.00000000.glb', modelHeight: 1}));
        let move = [];
        const map = {getCanvas: () => ({clientWidth: 800, clientHeight: 600}), getZoom: () => 16.5,
            project: ([x]) => ({x, y: px[names.find(k => px[k][0] === x)][1]}),
            on: (n, f) => move.push(f), off() {}, triggerRepaint() {}};
        const layer = D.layer(places, () => true, fake);
        layer.onAdd(map, {});
        const pan = (to) => { names.forEach(k => { px[k] = to[k]; places[names.indexOf(k)].at = [to[k][0], 0]; }); move.forEach(f => f()); };
        const settle = (ms = 40) => new Promise(r => setTimeout(r, ms));
        const sceneOf = () => layer.scene ? layer.scene.children.length : null;
    """

    def test_four_wanted_landmarks_load_two_and_never_loop(self):
        self.run_node(self.FAKE + """
            (async () => {
                await settle();
                assert.equal(loads, 2, 'only the two nearest the centre (mosque, cathedral) may load');
                const first = loads;
                for (let i = 0; i < 20; i++) { move.forEach(f => f()); await settle(5); }
                assert.equal(loads, first, 'moving around with nothing changed must not load or free again');
                assert.equal(freed, 0);
                // pan so that the other two are nearer
                pan({merdeka: [400, 300], mosque: [900, 300], cathedral: [800, 300], sate: [405, 310]});
                await settle();
                assert.equal(loads, 4, 'the two new ones load and the two old ones are freed');
                assert.equal(freed, 2);
                for (let i = 0; i < 20; i++) { move.forEach(f => f()); await settle(5); }
                assert.equal(loads, 4, 'no endless load, decode and free loop');
            })().then(() => process.exit(0), e => { console.error(e); process.exit(1); });
        """)

    def test_a_freed_model_leaves_the_scene(self):
        self.run_node(self.FAKE + """
            let scene;
            const f2 = async () => { const t = await fake(); const S = t.Scene; t.Scene = class extends S { constructor() { super(); scene = this; } }; return t; };
            const l2 = D.layer(places, () => true, f2);
            l2.onAdd(map, {});
            (async () => {
                await settle();
                assert.equal(scene.children.length, 2);
                pan({merdeka: [400, 300], mosque: [900, 300], cathedral: [800, 300], sate: [405, 310]});
                await settle();
                assert.equal(scene.children.length, 2, 'the freed meshes must be taken out of the scene');
                assert.ok(scene.children.every(m => !m.geometry.disposed));
            })().then(() => process.exit(0), e => { console.error(e); process.exit(1); });
        """)

    def test_a_load_that_ends_after_its_landmark_left_the_nearest_is_dropped(self):
        self.run_node(self.FAKE + """
            gate.hold = true;
            (async () => {
                await settle();
                assert.equal(loads, 2);                  // two loads under way, none finished
                pan({merdeka: [400, 300], mosque: [900, 300], cathedral: [800, 300], sate: [405, 310]});
                await settle();
                assert.equal(loads, 2, 'a third load waits: at most two are held');
                gate.hold = false;
                gate.pending.splice(0).forEach(r => r());   // the two old loads finish
                await settle();
                assert.equal(freed, 2, 'models nobody may show are freed when they arrive');
                assert.equal(loads, 4, 'the waiting ones then load');
            })().then(() => process.exit(0), e => { console.error(e); process.exit(1); });
        """)

    def test_a_model_that_cannot_load_leaves_the_simple_one_and_is_not_retried(self):
        # In Node there is no WebGL, so loading fails at once: the same path as a missing or broken file.
        self.run_node("""
            let warned = 0, attached = [];
            console.warn = () => { warned++; };
            global.maplibregl = {MercatorCoordinate: {fromLngLat: ([x, y]) => ({x, y, meterInMercatorCoordinateUnits: () => 1e-8})}};
            global.matchMedia = () => ({matches: false});
            const places = require('./landmarks.js').places.filter(p => p.model);
            const canvas = {clientWidth: 800, clientHeight: 600};
            const map = {getCanvas: () => canvas, project: () => ({x: 400, y: 300}), getZoom: () => 17,
                         on: (n, f) => attached.push(f), off() {}, triggerRepaint() {}};
            const layer = D.layer(places, () => true);
            layer.onAdd(map, {});
            setTimeout(() => {
                for (const place of places) assert.equal(place.covered, null, place.name);
                assert.equal(warned, places.length);
                attached.forEach(f => f());              // the map moves again
                setTimeout(() => { assert.equal(warned, places.length, 'no retry on every move'); }, 50);
            }, 200);
        """)


class Serving(unittest.TestCase):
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
        r = c.getresponse(); body = r.read(); headers = dict(r.getheaders()); c.close()
        return r.status, headers, body

    def hashed(self):
        return sorted(p.name for p in DIST.iterdir() if traffic.HASHED.match(p.name))

    def test_hashed_files_are_public_with_the_right_type_and_a_long_cache(self):
        names = self.hashed()
        self.assertTrue(any(n.endswith('.glb') for n in names) and any(n.startswith('three.min.') for n in names))
        for name in names:
            with self.subTest(name=name):
                self.assertIn(name, traffic.PUBLIC_FILES)
                status, headers, body = self.get('/' + name)
                self.assertEqual(status, 200)
                self.assertEqual(body, (DIST / name).read_bytes())
                self.assertEqual(headers['Cache-Control'], 'public, max-age=31536000, immutable')
                self.assertEqual(headers['Content-Type'], 'model/gltf-binary' if name.endswith('.glb') else 'text/javascript')

    def test_every_other_file_is_still_never_cached(self):
        others = sorted(n for n in traffic.PUBLIC_FILES if not traffic.HASHED.match(n) and (DIST / n).is_file())
        self.assertIn('landmark3d.js', others)
        for name in others + ['atlas']:
            with self.subTest(name=name):
                status, headers, _ = self.get('/' + name)
                self.assertEqual(status, 200)
                self.assertEqual(headers['Cache-Control'], 'no-store')
        self.assertEqual(self.get('/status')[1]['Cache-Control'], 'no-store')
        self.assertEqual(self.get('/nothing.html')[1]['Cache-Control'], 'no-store')

    def test_a_hashed_name_with_no_file_is_not_found_and_not_cached(self):
        for path in ('/gedung-sate.deadbeef.glb', '/three.min.deadbeef.js', '/../traffic.py', '/gedung-sate.glb'):
            with self.subTest(path=path):
                status, headers, _ = self.get(path)
                self.assertEqual(status, 404)
                self.assertEqual(headers['Cache-Control'], 'no-store')

    def test_hash_rule_matches_only_names_that_carry_a_hash(self):
        for name in ('gedung-sate.0fd4f62c.glb', 'three.min.55002b58.js', 'masjid-raya.abcdef12.glb'):
            self.assertTrue(traffic.HASHED.match(name), name)
        for name in ('atlas.js', 'landmark3d.js', 'hls.light.min.js', 'gedung-sate.glb', 'x.ABCDEF12.glb',
                     'x.0123456.glb', 'x.0123456789.glb', 'cameras.json', 'a.00000000.json'):
            self.assertFalse(traffic.HASHED.match(name), name)


if __name__ == '__main__':
    unittest.main()
