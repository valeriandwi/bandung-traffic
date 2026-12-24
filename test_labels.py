"""Checks for the map label placement in site/dist/labels.js, run in Node."""
import json, shutil, subprocess, unittest
from pathlib import Path

SCRIPT = r'''
const L=require(process.argv[1]);
const cam=(i,x,y,level,more={})=>({i,x,y,w:150,h:26,priority:L.priority(level,0),observed:0,...more});
const ids=(items,panels=[])=>L.place(items,panels,1000,800).map(p=>p.i);
const hit=(a,b,pad)=>a.l-pad<b.r&&a.r+pad>b.l&&a.t-pad<b.b&&a.b+pad>b.t;
const out={};
out.same=ids([cam('slow',400,400,'slow'),cam('stopped',400,400,'stopped')]);
out.order=L.place(['none','moving','slow','heavy','stopped'].map((level,k)=>cam(level,500,100+k*120,level))
 .concat(cam('flow',200,100,'volume',{priority:L.priority('volume',12)}),cam('picked',200,300,'none',{focus:1}),cam('hovered',200,500,'none',{focus:2})),[],1000,800).map(p=>p.i);
out.fresh=ids([cam('old',400,400,'heavy',{observed:10}),cam('new',400,400,'heavy',{observed:20})]);
// Block one side after another: above, right, below, left, then nothing fits.
const sides=[{l:380,r:420,t:360,b:380},{l:420,r:440,t:396,b:404},{l:380,r:420,t:420,b:440},{l:360,r:380,t:396,b:404}];
out.sides=[0,1,2,3,4].map(n=>L.place([cam('a',400,400,'slow')],sides.slice(0,n),1000,800).map(p=>[p.l,p.t])[0]||null);
// A crowded map: 400 cameras, four panels.
const panels=[{l:20,r:370,t:20,b:130},{l:20,r:350,t:640,b:780},{l:600,r:980,t:20,b:60},{l:0,r:1000,t:-70,b:0}];
const many=[];for(let k=0;k<400;k++)many.push(cam(k,(k*137)%1000,(k*211)%800,['moving','slow','heavy','stopped'][k%4],{observed:k}));
const crowd=L.place(many,panels,1000,800);
out.crowd=crowd.length;
out.onPanel=crowd.filter(a=>panels.some(p=>hit(a,p,6))).length;
out.onLabel=crowd.filter((a,k)=>crowd.some((b,j)=>j!==k&&hit(a,b,6))).length;
// Hovering a label under a panel edge: the taller card still covers the label it came from.
const pill=L.place([cam('a',400,100,'slow')],[{l:300,r:500,t:0,b:56}],1000,800)[0];
const card=L.place([cam('a',400,100,'slow',{w:220,h:52,focus:2,from:{l:pill.l-400,t:pill.t-100,w:150,h:26}})],[{l:300,r:500,t:0,b:56}],1000,800)[0];
out.grow=[card.l<=pill.l,card.t<=pill.t,card.r>=pill.r,card.b>=pill.b];
const cams=['moving','slow','heavy','stopped','volume',undefined],show=active=>cams.filter(l=>L.passes(active,l)).length;
const one=L.toggle([],'moving'),two=L.toggle(one,'heavy');
out.filter=[[],one,two,L.toggle(two,'moving'),L.toggle(one,'moving')].map(a=>[a,show(a)]);
console.log(JSON.stringify(out));
'''

@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class Labels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parent/'site'/'dist'/'labels.js'
        cls.r = json.loads(subprocess.run(['node','-e',SCRIPT,str(path)],capture_output=True,text=True,check=True).stdout)

    def test_same_spot_shows_only_the_higher_priority_camera(self):
        self.assertEqual(self.r['same'], ['stopped'])
        self.assertEqual(self.r['fresh'], ['new'])

    def test_priority_order(self):
        self.assertEqual(self.r['order'], ['hovered','picked','stopped','heavy','slow','moving','flow','none'])

    def test_tries_four_sides_then_hides(self):
        self.assertEqual(self.r['sides'], [[325,362],[412,387],[325,412],[238,387],None])

    def test_labels_never_overlap_panels_or_each_other(self):
        self.assertGreater(self.r['crowd'], 10)
        self.assertEqual(self.r['onPanel'], 0)
        self.assertEqual(self.r['onLabel'], 0)

    def test_hover_card_stays_under_the_pointer(self):
        self.assertEqual(self.r['grow'], [True]*4)

    def test_congestion_filter(self):
        self.assertEqual(self.r['filter'], [
            [[],6],                      # none active shows all, with or without a reading
            [['moving'],1],
            [['moving','heavy'],2],
            [['heavy'],1],
            [[],6]])                     # switching off the last one shows all

if __name__ == '__main__':
    unittest.main()
