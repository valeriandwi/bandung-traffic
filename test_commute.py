"""The commute page's rules in site/dist/jams.js, run in Node: jammed list, places with several cameras, search."""
import json, shutil, subprocess, unittest
from pathlib import Path

SCRIPT = r'''
const J=require(process.argv[1]);
const now=10000,row=(level,age)=>({road:{level,observed:now-age}});
const table={1:{street:'Jalan Braga',landmark:'Braga'},2:{street:'Jalan Braga',landmark:'Braga'},3:{street:'Jalan Braga',landmark:'Naripan'},
 4:{street:'Jalan Asia Afrika',landmark:'Alun-alun'},5:{street:'Jalan Cikutra Barat',landmark:'Borma Cikutra'},6:{street:'Jalan Dago',landmark:'Simpang Dago'}};
const list=J.places(table),names=r=>r.rows.map(x=>x.place.street+'/'+x.place.landmark+':'+x.level);
const out={};
out.places=list.map(p=>[p.street,p.landmark,p.cams]);
// Jammed: stopped first, then heavy, newest first; slow, moving and old readings stay out.
out.order=names(J.jammed(list,{1:row('heavy',300),4:row('heavy',60),5:row('stopped',500),6:row('slow',10)},now));
out.limit=[899,900,901].map(age=>J.jammed(list,{4:row('stopped',age)},now).count);
// One row per street: Braga has two places, the worse one stands for the street.
const braga=J.jammed(list,{1:row('heavy',30),3:row('stopped',800)},now);
out.street=[names(braga),braga.count];
// More than ten streets: ten rows, and the count says how many there are.
const many={};for(let k=0;k<14;k++)many[100+k]={street:'Jalan '+k,landmark:'L'+k};
const states={};for(let k=0;k<14;k++)states[100+k]=row(k<2?'stopped':'heavy',k*10);
const cut=J.jammed(J.places(many),states,now);
out.cut=[cut.rows.length,cut.count,cut.rows.map(r=>r.level).join(',').slice(0,15)];
// Board states.
const ok=(states,at=now)=>({version:2,now:at,states});
out.board=[null,{},{version:1,now,states:{}},{version:2,now},{version:2,now:'x',states:{}}].map(s=>J.board(s,list).kind);
out.empty=J.board(ok({4:row('moving',100),5:row('slow',200)}),list);
out.stale=J.board(ok({4:row('heavy',2000)}),list);
out.nothing=J.board(ok({}),list);
out.jams=J.board(ok({4:row('heavy',100),5:row('moving',40)}),list);
// Places: the worst current reading among several cameras.
const braga12=list.find(p=>p.landmark==='Braga');
out.worst=[
 J.worst(braga12,{1:row('slow',20),2:row('heavy',200)},now),
 J.worst(braga12,{1:row('heavy',200),2:row('heavy',20)},now),
 J.worst(braga12,{1:row('stopped',2000),2:row('slow',50)},now),
 J.worst(braga12,{1:row('stopped',2000),2:row('heavy',901)},now),
 J.worst(braga12,{},now),
 J.worst(braga12,{1:{road:{level:'broken',observed:now}},2:{status:'queued'}},now)];
// Search.
const labels={1:'CCTV BRAGA 01',2:'CCTV BRAGA 02',3:'CCTV NARIPAN 01',4:'CCTV ALUN-ALUN 02 - ASIA AFRIKA',5:'CCTV CIKUTRA',6:'CCTV DAGO 01'};
const find=q=>{const f=J.find(list,i=>labels[i],q);return f&&f.map(p=>p.landmark).sort()};
out.find=['braga','BRAGA','jl. braga','Jalan  Braga!','naripan','asia afrika','alun alun','Borma','cctv dago 01','dago simpang','xyz','jalan','','  '].map(find);
const res=J.results(list,{1:row('slow',20),3:row('moving',900),2:row('heavy',2000)},now,i=>labels[i],'braga');
out.results=[res.count,res.rows.map(r=>r.place.landmark+':'+r.level)];
// Only old readings: the place is found, but grey. More matches than the limit: the count says so.
const grey=J.results(list,{6:row('stopped',901)},now,i=>labels[i],'dago');
out.grey=[grey.count,grey.rows.map(r=>r.level||null)];
const some=J.results(list,{},now,i=>labels[i],'a',2);
out.some=[some.rows.length,some.count];
out.repeat=[{street:'Jalan Braga',landmark:'Braga'},{street:'Batas Kota',landmark:'Batas Kota'},{street:'Jalan Braga',landmark:'Naripan'},{street:'Jalan Asia Afrika',landmark:'Alun-alun'}].map(J.repeats);
// Vehicles per minute.
const win=(counts,seconds,age)=>({counts,seconds,sourceTime:now-age});
out.rate=[win([6,3,1,0,2,0,0,0],20,30),win([6,3,1,0,2,0,0,0],20,901),win([6,3,1,0,2,0,0,0],10,30),win([0,0,0,0,0,0,0,0],20,30),undefined,win([1,0,0,0,0,0,0,0],600,30)].map(r=>J.rate(r,now));
console.log(JSON.stringify(out));
'''

@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class Commute(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parent/'site'/'dist'/'jams.js'
        cls.r = json.loads(subprocess.run(['node','-e',SCRIPT,str(path)],capture_output=True,text=True,check=True).stdout)

    def test_cameras_with_one_street_and_landmark_are_one_place(self):
        self.assertEqual(self.r['places'], [['Jalan Braga','Braga',[1,2]],['Jalan Braga','Naripan',[3]],['Jalan Asia Afrika','Alun-alun',[4]],
                                            ['Jalan Cikutra Barat','Borma Cikutra',[5]],['Jalan Dago','Simpang Dago',[6]]])

    def test_jammed_list_order(self):
        self.assertEqual(self.r['order'], ['Jalan Cikutra Barat/Borma Cikutra:stopped','Jalan Asia Afrika/Alun-alun:heavy','Jalan Braga/Braga:heavy'])

    def test_fifteen_minute_limit(self):
        self.assertEqual(self.r['limit'], [1, 1, 0])

    def test_one_row_per_street(self):
        self.assertEqual(self.r['street'], [['Jalan Braga/Naripan:stopped'], 1])

    def test_ten_rows_and_the_real_count(self):
        self.assertEqual(self.r['cut'], [10, 14, 'stopped,stopped'])

    def test_empty_and_error_are_different(self):
        self.assertEqual(self.r['board'], ['error'] * 5)
        self.assertEqual(self.r['empty'], {'kind': 'empty', 'seen': 9900})
        # Only old jams, or nothing at all, is not "no jams": the data is not current.
        self.assertEqual(self.r['stale'], {'kind': 'stale', 'seen': 8000})
        self.assertEqual(self.r['nothing'], {'kind': 'stale', 'seen': None})
        self.assertEqual((self.r['jams']['kind'], self.r['jams']['count'], self.r['jams']['seen']), ('jams', 1, 9960))

    def test_place_shows_its_worst_current_reading(self):
        w = self.r['worst']
        self.assertEqual([(x['level'], x['cam']) if x else None for x in w], [('heavy', 2), ('heavy', 2), ('slow', 2), None, None, None])

    def test_search_matches_street_landmark_and_label(self):
        f = self.r['find']
        self.assertEqual(f[0], ['Braga', 'Naripan'])
        self.assertEqual(f[:4], [f[0]] * 4)           # case, "jl." and punctuation do not matter
        self.assertEqual(f[4], ['Naripan'])           # landmark and camera label
        self.assertEqual(f[5:7], [['Alun-alun']] * 2) # street words, the hyphen in the label
        self.assertEqual(f[7], ['Borma Cikutra'])
        self.assertEqual(f[8:10], [['Simpang Dago']] * 2)
        self.assertEqual(f[10], [])                   # nothing found
        self.assertEqual(f[11:], [None] * 3)          # only "jalan" or blanks is no search

    def test_results_one_row_per_place_old_readings_grey_and_a_limit(self):
        # Braga has two cameras: slow now beats the heavy one from 33 minutes ago.
        self.assertEqual(self.r['results'], [2, ['Braga:slow', 'Naripan:moving']])
        self.assertEqual(self.r['grey'], [1, [None]])
        self.assertEqual(self.r['some'], [2, 5])

    def test_landmark_that_repeats_the_street_is_left_out(self):
        self.assertEqual(self.r['repeat'], [True, True, False, False])

    def test_vehicles_per_minute_only_from_a_current_window(self):
        self.assertEqual(self.r['rate'], [36, None, None, None, None, 1])

if __name__ == '__main__':
    unittest.main()
