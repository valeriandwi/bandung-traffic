"""Checks for the camera network and its moving vehicles in site/dist/vehicles.js, run in Node."""
import json, shutil, subprocess, unittest
from pathlib import Path

SCRIPT = r'''
const V=require(process.argv[1]);
const out={};
// A 3 km street with a gap of 10 m at a tile seam, split into two lines, and a side street.
const main1=[[107.600,-6.900],[107.605,-6.900],[107.610,-6.900]];
const main2=[[107.61009,-6.900],[107.615,-6.900],[107.620,-6.900],[107.627,-6.900]];
const side=[[107.605,-6.900],[107.605,-6.910],[107.605,-6.920]];
const far=[[107.70,-6.80],[107.71,-6.80]];
const cams=[{key:'A',at:[107.6001,-6.9003]},{key:'A2',at:[107.6002,-6.9005]},{key:'B',at:[107.6150,-6.9002]},{key:'C',at:[107.6050,-6.9200]},
 {key:'D',at:[107.6270,-6.9000]},{key:'X',at:[107.7000,-6.8000]},{key:'Lost',at:[107.50,-7.00]}];
const links=V.network([main1,main2,side,far],cams);
out.pairs=links.map(l=>l.a+l.b).sort();
const ab=links.find(l=>l.a==='A'&&l.b==='B'),s=V.shape(ab.coords);
out.ab={group:ab.as,length:s.length,split:ab.split,start:ab.coords[0],end:ab.coords[ab.coords.length-1]};
const [h1,h2]=V.cut(s,ab.split);out.halves=[V.shape(h1).length,V.shape(h2).length];
// Readings: A moving, B heavy, both 24 vehicles per 12 s.
const ea=V.sample([12,0,0,0,12,0,0,0],12,'moving'),eb=V.sample([6,4,2,0,6,4,2,0],12,'heavy');
out.ea=ea;out.eb=eb;out.short=V.sample([3,0,0,0,0,0,0,0],8,'moving');
const p=V.plan(s,ab.split,ea,eb);out.plan=p;
const t=100,pos=V.positions(7,s,p,t);
out.count=pos.length;
out.inA=pos.filter(v=>v.end===0).length;out.inB=pos.filter(v=>v.end===1).length;
out.same=JSON.stringify(V.positions(7,s,p,t))===JSON.stringify(pos);
const later=V.positions(7,s,p,t+1);out.moved=pos.filter((v,k)=>v.lng!==later[k].lng).length;
out.back=pos.filter(v=>v.bearing>135&&v.bearing<315).length;
out.kinds=[...new Set(pos.map(v=>v.kind))].sort();
out.travel=[V.travel(10,100,5,1),V.travel(30,100,5,1)];
out.thin=[V.thin([{n:10},{n:5}],100),V.thin([{n:10},{n:15}],25)];
out.thinned=V.positions(7,s,p,t,.25).length;
const levels=['moving','slow','heavy','stopped'];
out.spacing=levels.map(level=>{
 const e=V.average([V.sample([6,6,0,0],12,level)]);
 return V.plan(s,ab.split,e,e).n
});
const gridlock=V.sample([0,0,0,0],12,'stopped'),empty=V.sample([0,0,0,0],12,'moving');
out.queue=V.plan(s,ab.split,gridlock,gridlock).n;out.empty=V.plan(s,ab.split,empty,empty);
const jam=V.sample([500,0,0,0],12,'stopped');
out.jam=V.plan(s,ab.split,jam,jam).n;
const place=V.laneSpace(1),identity=[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1];
out.lanes=[place(0,.35,1,0,1),place(.5,.35,1,0,1),place(0,-.35,-1,0,1),place(2,.35,1,0,1)];
out.visible=[V.inView(identity,.4,.7),V.inView(identity,-2,0),V.inView(identity,0,1.1)];
out.mesh=['car','moto','bus'].map(kind=>['flat','small','full'].map(detail=>{
 const m=V.vehicleMesh(kind,detail);
 if(m.length%18||!m.every(Number.isFinite))throw Error('Invalid mesh');
 return [m.length/18,new Set(m.filter((_,i)=>i%6===2)).size]
}));
// City scale: a 120 x 120 street grid (about 13 km across) with 500 cameras.
const grid=[];
for(let k=0;k<120;k++){const a=[],b=[];for(let j=0;j<120;j++){a.push([107.5+j*.001,-6.95+k*.001]);b.push([107.5+k*.001,-6.95+j*.001])}grid.push(a,b)}
const many=[];for(let k=0;k<500;k++)many.push({key:k,at:[107.5+(k%25)*.0047+.0002,-6.95+Math.floor(k/25)*.0059+.0001]});
const t0=Date.now(),big=V.network(grid,many);out.big={links:big.length,ms:Date.now()-t0,linked:new Set(big.flatMap(l=>[l.a,l.b])).size};
console.log(JSON.stringify(out));
'''

@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class Vehicles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parent/'site'/'dist'/'vehicles.js'
        cls.r = json.loads(subprocess.run(['node','-e',SCRIPT,str(path)],capture_output=True,text=True,check=True).stdout)

    def test_cameras_link_to_road_neighbours(self):
        r = self.r
        # A–B along the street (across the tile seam), A–C down the side street, B–D further along.
        self.assertEqual(r['pairs'], ['AB', 'AC', 'BD'])
        # Two cameras at the same junction share that end.
        self.assertEqual(sorted(r['ab']['group']), ['A', 'A2'])

    def test_link_follows_road_and_splits_halfway(self):
        ab = self.r['ab']
        self.assertAlmostEqual(ab['length'], 1700, delta=60)  # 1.65 km of street plus the snaps
        self.assertAlmostEqual(ab['split'], ab['length']/2, delta=60)
        self.assertEqual(ab['start'], [107.6001, -6.9003])
        self.assertEqual(ab['end'], [107.615, -6.9002])
        self.assertAlmostEqual(sum(self.r['halves']), ab['length'], delta=1)

    def test_sample_reads_counts_and_congestion(self):
        r = self.r
        self.assertAlmostEqual(r['ea']['flow'], 2)
        self.assertEqual(r['ea']['speed'], 9)
        self.assertEqual(r['eb']['speed'], 2)
        self.assertAlmostEqual(r['eb']['moto'], .5)
        self.assertAlmostEqual(r['eb']['heavy'], 2/12)
        self.assertIsNone(r['short'])

    def test_vehicles_queue_in_the_slow_half(self):
        r = self.r
        self.assertEqual(r['count'], 2*r['plan']['n'])
        # Same flow, B at 2 m/s and A at 9 m/s: the B half holds about 4.5 times as many.
        self.assertGreater(r['inB'], 3*r['inA'])
        self.assertTrue(r['same'])
        self.assertGreater(r['moved'], .9*r['count'])
        self.assertAlmostEqual(r['back'], r['count']/2, delta=r['count']*.1)
        self.assertTrue(set(r['kinds']) <= {'car','moto','bus'})
        self.assertEqual(r['travel'], [50, 110])

    def test_density_is_capped_and_budget_thins_evenly(self):
        r = self.r
        self.assertEqual(r['jam'], int(r['ab']['length']//9))
        self.assertEqual(r['thin'], [1, .5])
        self.assertLess(r['thinned'], r['count']*.4)

    def test_clear_roads_are_sparse_and_congested_roads_queue(self):
        counts = self.r['spacing']
        self.assertTrue(all(a < b for a, b in zip(counts, counts[1:])))
        self.assertIsNone(self.r['empty'])
        self.assertGreater(self.r['queue'], 0)

    def test_shared_links_and_viewport(self):
        self.assertEqual(self.r['lanes'], [True, False, True, True])
        self.assertEqual(self.r['visible'], [True, False, False])

    def test_vehicle_mesh_detail_and_height(self):
        for flat, small, full in self.r['mesh']:
            self.assertEqual(flat, [2, 1])
            self.assertGreater(small[1], 1)
            self.assertGreater(full[1], 3)
            self.assertGreater(full[0], small[0])

    def test_city_scale_is_fast(self):
        big = self.r['big']
        self.assertGreater(big['linked'], 450)
        self.assertGreater(big['links'], 900)
        self.assertLess(big['ms'], 1500)

if __name__ == '__main__':
    unittest.main()
