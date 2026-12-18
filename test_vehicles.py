"""Checks for the map's moving vehicles in site/dist/vehicles.js, run in Node."""
import json, shutil, subprocess, unittest
from pathlib import Path

SCRIPT = r'''
const V=require(process.argv[1]);
const road=V.shape([[107.6000,-6.9000],[107.6000,-6.8991],[107.6009,-6.8991]]);
const out={length:road.length};
// 30 vehicles a minute one way, nothing the other way, 12 s window.
out.moving=V.plan([3,0,0,0,0,0,0,0],12,'moving',road.length);
out.heavy=V.plan([3,0,0,0,0,0,0,0],12,'heavy',road.length);
out.flood=V.plan([400,400,0,0,0,0,0,0],12,'stopped',road.length);
out.mix=V.plan([6,2,1,1,0,2,0,0],12,'slow',road.length);
out.short=V.plan([3,0,0,0,0,0,0,0],8,'moving',road.length);
out.start=V.along(road,0);out.corner=V.along(road,.5);out.end=V.along(road,1);
const p=V.plan([2,6,0,0,4,0,0,0],12,'moving',road.length);
const a=V.positions(5,road,p,10),b=V.positions(5,road,p,10.5);
out.count=a.length;out.kinds=[...new Set(a.map(v=>v.kind))].sort();
out.moved=a.every((v,k)=>v.lng!==b[k].lng||v.lat!==b[k].lat);
out.back=a.filter(v=>v.bearing>=135&&v.bearing<=315).length;
out.same=JSON.stringify(V.positions(5,road,p,10))===JSON.stringify(a);
console.log(JSON.stringify(out));
'''

@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class Vehicles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parent/'site'/'dist'/'vehicles.js'
        cls.r = json.loads(subprocess.run(['node','-e',SCRIPT,str(path)],capture_output=True,text=True,check=True).stdout)

    def test_density_follows_flow_and_congestion(self):
        r = self.r
        self.assertAlmostEqual(r['length'], 200, delta=4)
        # 0.25 vehicles/s over 200 m at 9 m/s is about 6 on the road; at 2 m/s about 25, capped at 20.
        self.assertEqual(r['moving']['sides'][0]['n'], 6)
        self.assertEqual(r['heavy']['sides'][0]['n'], 20)
        self.assertEqual(r['moving']['sides'][1]['n'], 0)
        self.assertLess(r['heavy']['speed'], r['moving']['speed'])
        self.assertEqual(r['flood']['sides'][0]['n'], 20)
        self.assertIsNone(r['short'])

    def test_mix_follows_counted_classes(self):
        side = self.r['mix']['sides'][0]
        self.assertAlmostEqual(side['moto'], .6)
        self.assertAlmostEqual(side['heavy'], .2)
        self.assertEqual(self.r['mix']['sides'][1]['moto'], 0)

    def test_positions_follow_the_road(self):
        r = self.r
        self.assertAlmostEqual(r['start']['bearing'], 0, delta=1)
        self.assertAlmostEqual(r['end']['bearing'], 90, delta=1)
        self.assertAlmostEqual(r['corner']['lat'], -6.8991, places=4)
        self.assertGreater(r['count'], 2)
        self.assertTrue(r['moved'])
        self.assertTrue(r['same'])
        self.assertGreater(r['back'], 0)
        self.assertTrue(set(r['kinds']) <= {'car','moto','bus'})

if __name__ == '__main__':
    unittest.main()
