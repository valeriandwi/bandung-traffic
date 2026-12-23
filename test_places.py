"""Every active camera has one clean street and landmark in site/dist/places.json."""
import json, math, re, unittest
from pathlib import Path

WEB = Path(__file__).parent / 'site' / 'dist'
CAMS = json.loads((WEB / 'cameras.json').read_text())
PLACES = json.loads((WEB / 'places.json').read_text())
ACTIVE = [i for i, c in enumerate(CAMS) if not c.get('skip')]

def spelling(name):
    """One key per street: case, spaces, punctuation, the Jalan prefix and old vowel spellings do not count."""
    s = re.sub(r'^jalan\s+', '', name.lower())
    s = re.sub(r'jendral|jend\b\.?', 'jenderal', s).replace('oe', 'u').replace('dj', 'j')
    return re.sub(r'[^a-z0-9]', '', s)

def stem(label):
    """The label without CCTV, an _OFF flag and the camera number: 'CCTV BRAGA 02' -> 'braga'."""
    s = re.sub(r'^\s*cctv\s+', '', label, flags=re.I)
    s = re.sub(r'_0?ff$', '', s, flags=re.I)
    return re.sub(r'[\s_-]*\d+$', '', s).strip().lower()

def metres(a, b):
    la, lb = float(a['lat']), float(b['lat'])
    return math.hypot((float(a['lng']) - float(b['lng'])) * 111320 * math.cos(math.radians(la)), (la - lb) * 111320)

class Places(unittest.TestCase):
    def test_exactly_the_active_cameras(self):
        self.assertEqual(sorted(map(int, PLACES)), ACTIVE)

    def test_clean_names(self):
        for i in ACTIVE:
            for field in ('street', 'landmark'):
                value = PLACES[str(i)][field]
                with self.subTest(camera=i, field=field):
                    self.assertTrue(value.strip() and value == ' '.join(value.split()))
                    self.assertNotRegex(value, r'(?i)cctv')
                    # A trailing number is a camera number, except in a school's name such as "SMA 8".
                    self.assertNotRegex(value, r'(?<!SMA)[\s_-]\d+$')

    def test_one_spelling_per_street(self):
        seen = {}
        for place in PLACES.values():
            seen.setdefault(spelling(place['street']), set()).add(place['street'])
        self.assertEqual({k: v for k, v in seen.items() if len(v) > 1}, {})

    def test_cameras_at_one_spot_share_their_name(self):
        first = {}
        for i in ACTIVE:
            c = CAMS[i]
            key = stem(c['cctv_name'])
            for j in first.get(key, []):
                if c.get('lat') and CAMS[j].get('lat') and metres(c, CAMS[j]) > 300: continue
                with self.subTest(a=j, b=i):
                    self.assertEqual(PLACES[str(j)], PLACES[str(i)])
            first.setdefault(key, []).append(i)

if __name__ == '__main__':
    unittest.main()
