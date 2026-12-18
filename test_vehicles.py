"""Checks for the map's moving vehicles in site/dist/vehicles.js, run in Node."""
import json, shutil, subprocess, unittest
from pathlib import Path

SCRIPT = r'''
const V=require(process.argv[1]);
const road=V.shape([[107.6000,-6.9000],[107.6000,-6.8991],[107.6009,-6.8991]]);
const out={length:road.length};
// 3 motorcycles in a 12 s window: 0.25 vehicles a second.
const moving=V.sample([3,0,0,0,0,0,0,0],12,'moving'),heavy=V.sample([3,0,0,0,0,0,0,0],12,'heavy');
out.sample=moving;out.short=V.sample([3,0,0,0,0,0,0,0],8,'moving');
out.mix=V.sample([6,2,1,1,0,2,0,0],12,'slow');
out.volume=V.sample([1,1,0,0,0,0,0,0],12,undefined);
const cam=(lng,lat,s)=>({...s,at:[lng,lat],i:1,held:false});
const a=cam(107.6000,-6.9000,moving),b=cam(107.6100,-6.9000,V.sample([0,24,0,0,0,0,0,0],12,'slow'));
const city=V.average([a,b]);out.city=city;
out.at=V.blend([107.6000,-6.9000],[a,b],city);
out.between=V.blend([107.6050,-6.9000],[a,b],city);
out.far=V.blend([107.7000,-6.8000],[a,b],city);
out.none=V.blend([107.7000,-6.8000],[],null);
out.primary=V.plan(road,out.at,'primary',false);
out.oneway=V.plan(road,out.at,'primary',true);
out.minor=V.plan(road,out.at,'minor',false);
out.jam=V.plan(road,{...out.at,speed:V.SPEED.heavy},'primary',false);
out.flood=V.plan(road,{flow:50,speed:.6,moto:.5,heavy:0},'primary',false);
out.thinAll=V.thin([{n:10,dirs:2},{n:5,dirs:1}],100);
out.thinHalf=V.thin([{n:10,dirs:2},{n:5,dirs:2}],15);
out.start=V.along(road,0);out.corner=V.along(road,.5);out.end=V.along(road,1);
const p={n:6,dirs:2,speed:9,moto:.4,heavy:.1};
const x=V.positions(5,road,p,10),y=V.positions(5,road,p,10.5);
out.count=x.length;out.kinds=[...new Set(x.map(v=>v.kind))].sort();
out.moved=x.every((v,k)=>v.lng!==y[k].lng||v.lat!==y[k].lat);
out.back=x.filter(v=>v.bearing>=135&&v.bearing<=315).length;
out.same=JSON.stringify(V.positions(5,road,p,10))===JSON.stringify(x);
out.thinned=V.positions(5,road,{...p,n:40},10,.25).length;
console.log(JSON.stringify(out));
'''

@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class Vehicles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parent/'site'/'dist'/'vehicles.js'
        cls.r = json.loads(subprocess.run(['node','-e',SCRIPT,str(path)],capture_output=True,text=True,check=True).stdout)

    def test_sample_reads_counts_and_congestion(self):
        r = self.r
        self.assertAlmostEqual(r['sample']['flow'], .25)
        self.assertEqual(r['sample']['speed'], 9)
        self.assertIsNone(r['short'])
        self.assertAlmostEqual(r['mix']['moto'], .5)  # both directions: 6 of 12
        self.assertAlmostEqual(r['mix']['heavy'], 2/12)
        self.assertEqual(r['volume']['speed'], 7)

    def test_blend_uses_nearest_cameras_then_city(self):
        r = self.r
        self.assertEqual(r['at']['source'], 'camera')
        self.assertAlmostEqual(r['at']['flow'], .25, delta=.05)
        self.assertEqual(r['between']['source'], 'nearby')
        self.assertAlmostEqual(r['between']['flow'], r['city']['flow'], delta=.01)
        self.assertEqual(r['far']['source'], 'city')
        self.assertIsNone(r['far']['camera'])
        self.assertIsNone(r['none'])

    def test_density_follows_flow_class_and_congestion(self):
        r = self.r
        self.assertAlmostEqual(r['length'], 200, delta=4)
        self.assertEqual(r['primary']['dirs'], 2)
        self.assertEqual(r['oneway']['dirs'], 1)
        self.assertGreaterEqual(r['oneway']['n'], r['primary']['n'])
        self.assertLess(r['minor']['n'] if r['minor'] else 0, r['primary']['n'])
        self.assertGreater(r['jam']['n'], r['primary']['n'])
        self.assertEqual(r['flood']['n'], 40)

    def test_budget_thins_evenly(self):
        self.assertEqual(self.r['thinAll'], 1)
        self.assertAlmostEqual(self.r['thinHalf'], .5)
        self.assertLess(self.r['thinned'], 80*.5)

    def test_positions_follow_the_road(self):
        r = self.r
        self.assertAlmostEqual(r['start']['bearing'], 0, delta=1)
        self.assertAlmostEqual(r['end']['bearing'], 90, delta=1)
        self.assertAlmostEqual(r['corner']['lat'], -6.8991, places=4)
        self.assertEqual(r['count'], 12)
        self.assertTrue(r['moved'])
        self.assertTrue(r['same'])
        self.assertGreater(r['back'], 0)
        self.assertTrue(set(r['kinds']) <= {'car','moto','bus'})

if __name__ == '__main__':
    unittest.main()
