"""Daily estimate and road ranking."""
import csv, io, sqlite3, unittest
import daily

CAMS=[{'cctv_name':'CCTV ALUN-ALUN 01 - BANCEUY'},{'cctv_name':'CCTV A - Jalan Merdeka'},{'cctv_name':'CCTV B - Jalan Merdeka'},{'cctv_name':'CCTV DAGO 01'}]
LINKS={'0':{'name':'Jalan Banceuy'}}

def row(hour,camera,seconds,cars,minute=0):
    return (f'2026-12-18T{hour:02d}:{minute:02d}:00+07:00',camera,seconds,0,cars,0,0,0,0,0,0)

class Daily(unittest.TestCase):
    def test_names(self):
        self.assertEqual(daily.road_name(0,CAMS[0],LINKS),'Jalan Banceuy')
        self.assertEqual(daily.road_name(1,CAMS[1],LINKS),'Jalan Merdeka')
        self.assertEqual(daily.road_name(3,CAMS[3],LINKS),'Dago 01')

    def test_places_regroup_roads_without_changing_totals(self):
        counts=[row(8,0,60,40),row(8,1,60,20),row(8,2,60,10),row(9,3,60,30)]
        roads=[('2026-12-18T08:00',c,'slow') for c in (0,1,2,3)]
        places={'1':{'street':'Jalan Merdeka','landmark':'Aceh'},'2':{'street':'Jalan Merdeka','landmark':'Aceh'},'3':{'street':'Jalan Dago','landmark':'Dago'}}
        before=daily.estimate(counts,roads,CAMS,LINKS)
        after=daily.estimate(counts,roads,CAMS,LINKS,places)
        self.assertEqual([r['road'] for r in after['roads']],['Jalan Banceuy','Jalan Dago','Jalan Merdeka'])
        self.assertEqual(after['roads'][2]['cameras'],[1,2])
        for key in ('vehicles','byType','cameras','hours','gaps','congestionReadings'):self.assertEqual(before[key],after[key])
        self.assertEqual(daily.road_name(3,CAMS[3],LINKS,places),'Jalan Dago')

    def test_skipped_camera_is_left_out(self):
        cams=[*CAMS,{'cctv_name':'TAMAN MUSIK','skip':True}]
        counts=[row(8,0,60,30),row(8,4,60,30)]
        out=daily.estimate(counts,[(None,4,'heavy'),(None,0,'slow')],cams,LINKS)
        self.assertEqual(out['vehicles'],1800)
        self.assertEqual([r['road'] for r in out['roads']],['Jalan Banceuy'])
        con=sqlite3.connect(':memory:')
        con.execute('CREATE TABLE counts (processed_wib TEXT, camera INTEGER, mode TEXT, seconds REAL, gate TEXT, a2w INT, acar INT, atruck INT, abus INT, b2w INT, bcar INT, btruck INT, bbus INT)')
        con.execute('CREATE TABLE roads (processed_wib TEXT, camera INTEGER, level TEXT, seconds REAL, stopped INT, queued INT)')
        daily.init(con)
        for c in (0,4):con.execute("INSERT INTO counts VALUES ('2026-12-18T08:00:00+07:00',?,'server',60,'',0,30,0,0,0,0,0,0)",(c,))
        self.assertEqual(daily.report(con,'2026-12-18',cams,LINKS)['vehicles'],1800)

    def test_observed_hours(self):
        # 60 cars in 60 s at 08:00 and 30 in 60 s at 09:00: 3,600 + 1,800 over two screened hours.
        out=daily.estimate([row(8,0,30,30),row(8,0,30,30,30),row(9,0,60,30)],[],CAMS,LINKS)
        self.assertEqual(out['vehicles'],5400)
        self.assertEqual(out['byType']['cars'],5400)
        self.assertEqual(out['hours'],[8,9])
        self.assertEqual(len(out['gaps']),22)

    def test_missed_hour_uses_city_shape(self):
        # Camera 0 is twice as busy at 08:00 as on average; camera 3 was only seen at 09:00.
        counts=[row(8,0,60,40),row(9,0,60,20),row(9,3,60,10)]
        out=daily.estimate(counts,[],CAMS,LINKS)
        # Camera 0 averages 0.5/s: shape 08:00 = .667/.5, 09:00 = .333/.5.
        # Camera 3 at 08:00 = 1/6 * 1.333 per s; at 09:00 = 1/6 per s.
        self.assertAlmostEqual(out['vehicles'],(40+20)*60+round(3600/6*(4/3)+600),delta=1)
        self.assertEqual(out['cameras'],2)

    def test_short_samples_ignored(self):
        out=daily.estimate([row(8,0,5,10)],[],CAMS,LINKS)
        self.assertEqual(out['vehicles'],0)
        self.assertEqual(out['hours'],[])

    def test_ranking(self):
        counts=[row(8,0,60,10),row(8,1,60,60),row(8,2,60,20),row(8,3,60,5)]
        roads=[('2026-12-18T08:00',0,'moving'),('2026-12-18T08:01',0,'slow'),
               ('2026-12-18T08:00',1,'heavy'),('2026-12-18T08:05',2,'stopped'),('2026-12-18T08:06',1,'bogus')]
        out=daily.estimate(counts,roads,CAMS,LINKS)
        names=[r['road'] for r in out['roads']]
        self.assertEqual(names,['Jalan Merdeka','Jalan Banceuy','Dago 01'])
        merdeka=out['roads'][0]
        # Two readings are shown but say too little for a rank.
        self.assertEqual((merdeka['rank'],merdeka['level'],merdeka['readings'],merdeka['cameras']),(None,'stopped',2,[1,2]))
        self.assertEqual(merdeka['share'],{'moving':0,'slow':0,'heavy':50,'stopped':50})
        # Average per camera on the road, not the sum.
        self.assertEqual(merdeka['vehicles'],(60+20)*60//2)
        self.assertEqual(out['roads'][1]['level'],'slow')
        self.assertIsNone(out['roads'][2]['score'])
        self.assertEqual(out['congestionReadings'],4)

    def test_few_readings_do_not_top_the_ranking(self):
        slow=[('2026-12-18T08:00',0,'slow')]*daily.MIN_READINGS
        out=daily.estimate([],slow+[('2026-12-18T08:00',3,'stopped')]*(daily.MIN_READINGS-1),CAMS,LINKS)
        self.assertEqual([(r['road'],r['rank']) for r in out['roads']],[('Jalan Banceuy',1),('Dago 01',None)])
        out=daily.estimate([],slow+[('2026-12-18T08:00',3,'stopped')]*daily.MIN_READINGS,CAMS,LINKS)
        self.assertEqual([(r['road'],r['rank']) for r in out['roads']],[('Dago 01',1),('Jalan Banceuy',2)])

    def database(self):
        con=sqlite3.connect(':memory:')
        con.execute('CREATE TABLE counts (processed_wib TEXT, camera INTEGER, mode TEXT, seconds REAL, gate TEXT, a2w INT, acar INT, atruck INT, abus INT, b2w INT, bcar INT, btruck INT, bbus INT)')
        con.execute('CREATE TABLE roads (processed_wib TEXT, camera INTEGER, level TEXT, seconds REAL, stopped INT, queued INT)')
        self.addCleanup(con.close)
        return con

    def test_database(self):
        con=self.database()
        con.execute("INSERT INTO counts VALUES ('2026-12-17T07:00:00+07:00',0,'parallel',30,'[]',2,3,0,0,1,1,0,0)")
        con.execute("INSERT INTO counts VALUES ('2026-12-18T07:00:00+07:00',0,'parallel',30,'[]',2,3,0,0,1,1,0,0)")
        con.execute("INSERT INTO roads VALUES ('2026-12-18T07:00:05+07:00',0,'heavy',13,50,40)")
        self.assertEqual(daily.days(con),['2026-12-18','2026-12-17'])
        out=daily.report(con,'2026-12-18',CAMS,LINKS)
        self.assertEqual(out['vehicles'],7*120)
        self.assertEqual(out['byType'],{'twoWheelers':360,'cars':480,'trucks':0,'buses':0})
        self.assertEqual(out['roads'][0]['level'],'heavy')

    def test_initial_lookup_and_fallback(self):
        con=self.database()
        daily.init(con)
        today='2026-12-21'
        empty=daily.report(con,None,CAMS,LINKS,today=today)
        self.assertEqual((empty['day'],empty['days'],empty['vehicles']),(today,[],0))
        con.execute("INSERT INTO counts VALUES ('2026-12-17T23:59:59+07:00',0,'parallel',30,'[]',0,2,0,0,0,1,0,0)")
        con.execute("INSERT INTO roads VALUES ('2026-12-19T00:00:00+07:00',0,'slow',13,50,40)")
        trace=[]
        con.set_trace_callback(trace.append)
        out=daily.report(con,'missing',CAMS,LINKS,today=today)
        self.assertEqual(len(trace),1)
        self.assertEqual(out['days'],['2026-12-19','2026-12-17'])
        self.assertEqual((out['day'],out['vehicles'],out['congestionReadings']),('2026-12-19',0,1))
        explicit=daily.report(con,'2026-12-17',CAMS,LINKS,today=today)
        self.assertEqual((explicit['day'],explicit['vehicles'],explicit['congestionReadings']),('2026-12-17',360,0))

    def test_selected_day_uses_one_indexed_statement(self):
        con=self.database()
        counts=[row(0,0,6,2),row(0,0,6,3),row(0,0,0,500),row(23,1,60,10)]
        roads=[('2026-12-18T00:00:00+07:00',0,'moving')]*3+[
            ('2026-12-18T23:59:59+07:00',0,'heavy'),('2026-12-18T01:00:00+07:00',1,'unknown')]
        con.executemany("INSERT INTO counts VALUES (?,?,'parallel',?,'[]',?,?,?,?,?,?,?,?)",counts)
        con.executemany("INSERT INTO roads VALUES (?,?,?,13,0,0)",roads+[
            ('2026-12-17T23:59:59+07:00',0,'heavy'),('2026-12-19T00:00:00+07:00',0,'slow')])
        daily.init(con)
        daily.init(con)
        trace=[]
        con.set_trace_callback(trace.append)
        result=daily.report(con,'2026-12-18',CAMS,LINKS)
        self.assertEqual(len(trace),1)
        self.assertNotIn('available',trace[0])
        self.assertEqual(result,dict(day='2026-12-18',**daily.estimate(counts,roads,CAMS,LINKS)))
        plan=' '.join(r[-1] for r in con.execute('EXPLAIN QUERY PLAN '+trace[0]))
        for name in ('counts_day','roads_day'):
            self.assertIn(name,plan)

class Export(unittest.TestCase):
    """The one-day CSV: one row per camera and hour, the same hourly rule as the report."""
    CAMS=[{'cctv_name':'=HYPERLINK("http://x")','lat':'-6.9','lng':'107.6'},{'cctv_name':'CCTV B','lat':'-6.8','lng':'107.5'},
          {'cctv_name':'CCTV C','lat':'-6.7','lng':'107.4'},{'cctv_name':'TAMAN','lat':'-6.6','lng':'107.3','skip':True}]
    PLACES={'0':{'street':'-Jalan Ä','landmark':'@Alun'},'1':{'street':'Jalan Merdeka','landmark':'+Aceh, "Gedung"'},'2':{'street':'Jalan C','landmark':''}}

    def database(self,counts,roads):
        con=sqlite3.connect(':memory:')
        con.execute('CREATE TABLE counts (processed_wib TEXT, camera INTEGER, mode TEXT, seconds REAL, gate TEXT, a2w INT, acar INT, atruck INT, abus INT, b2w INT, bcar INT, btruck INT, bbus INT)')
        con.execute('CREATE TABLE roads (processed_wib TEXT, camera INTEGER, level TEXT, seconds REAL, stopped INT, queued INT)')
        con.executemany("INSERT INTO counts VALUES (?,?,'server',?,'',?,?,?,?,?,?,?,?)",counts)
        con.executemany("INSERT INTO roads VALUES (?,?,?,13,0,0)",roads)
        daily.init(con);self.addCleanup(con.close)
        return con

    def table(self,con,day='2026-12-18'):
        data=daily.export(con,day,self.CAMS,LINKS,self.PLACES)
        self.assertTrue(data.startswith(b'\xef\xbb\xbf'))
        rows=list(csv.reader(io.StringIO(data.decode('utf-8-sig'),newline='')))
        return rows[0],[dict(zip(rows[0],r)) for r in rows[1:]]

    def test_rows_and_columns(self):
        counts=[('2026-12-18T08:05:00+07:00',0,30,4,20,1,0,2,10,0,0),('2026-12-18T08:35:00+07:00',0,30,0,6,0,1,0,0,0,0),
                ('2026-12-18T08:10:00+07:00',1,5,0,3,0,0,0,0,0,0),
                ('2026-12-18T09:00:00+07:00',0,60,0,0,0,0,0,0,0,0),
                ('2026-12-18T08:00:00+07:00',3,60,0,9,0,0,0,0,0,0),   # skipped camera
                ('2026-12-17T08:00:00+07:00',0,60,0,9,0,0,0,0,0,0)]   # another day
        roads=[('2026-12-18T08:01:00+07:00',0,'slow'),('2026-12-18T08:02:00+07:00',0,'slow'),('2026-12-18T08:03:00+07:00',0,'heavy'),
               ('2026-12-18T08:04:00+07:00',1,'slow'),('2026-12-18T08:05:00+07:00',1,'heavy'),   # tie: the worse status
               ('2026-12-18T10:00:00+07:00',2,'moving'),('2026-12-18T08:06:00+07:00',0,'bogus'),('2026-12-18T08:00:00+07:00',3,'heavy')]
        header,rows=self.table(self.database(counts,roads))
        self.assertEqual(header,['date','hour_wib','camera','camera_label','street','landmark','latitude','longitude','minutes_sampled',
            'counted_vehicles','counted_two_wheelers','counted_cars','counted_trucks','counted_buses','estimated_vehicles_per_hour','most_common_status','status_readings'])
        self.assertEqual([(r['hour_wib'],r['camera']) for r in rows],[('8','0'),('8','1'),('9','0'),('10','2')])
        a,b,c,d=rows
        # Camera 0 at 08:00: 60 s, 2W 4+2+1... counted by hand: a2w 4+0, cars 20+6, trucks 1+0, buses 0+1, b2w 2+0, bcar 10+0.
        self.assertEqual((a['minutes_sampled'],a['counted_two_wheelers'],a['counted_cars'],a['counted_trucks'],a['counted_buses'],a['counted_vehicles']),
                         ('1.0','6','36','1','1','44'))
        self.assertEqual((a['estimated_vehicles_per_hour'],a['most_common_status'],a['status_readings']),('2640.0','slow','3'))
        self.assertEqual((a['date'],a['latitude'],a['longitude']),('2026-12-18','-6.9','107.6'))
        # 5 s is under the report's 12-second minimum: counted, but no estimate.
        self.assertEqual((b['counted_vehicles'],b['estimated_vehicles_per_hour'],b['most_common_status']),('3','','heavy'))
        self.assertEqual((c['counted_vehicles'],c['estimated_vehicles_per_hour'],c['most_common_status'],c['status_readings']),('0','0.0','','0'))
        self.assertEqual((d['minutes_sampled'],d['counted_vehicles'],d['estimated_vehicles_per_hour'],d['most_common_status']),('0.0','0','','moving'))

    def test_agrees_with_the_report(self):
        counts=[(f'2026-12-18T{h:02d}:00:00+07:00',c,60,0,n,0,0,0,0,0,0) for h,c,n in ((8,0,40),(9,0,20),(8,1,10),(9,1,30))]
        con=self.database(counts,[])
        _,rows=self.table(con)
        self.assertEqual(len(rows),4)
        self.assertEqual(round(sum(float(r['estimated_vehicles_per_hour']) for r in rows)),daily.report(con,'2026-12-18',self.CAMS,LINKS,self.PLACES)['vehicles'])

    def test_text_cannot_run_as_a_formula(self):
        con=self.database([('2026-12-18T08:00:00+07:00',0,60,0,1,0,0,0,0,0,0),('2026-12-18T08:00:00+07:00',1,60,0,1,0,0,0,0,0,0)],[])
        _,rows=self.table(con)
        self.assertEqual((rows[0]['camera_label'],rows[0]['street'],rows[0]['landmark']),("'=HYPERLINK(\"http://x\")","'-Jalan Ä","'@Alun"))
        self.assertEqual(rows[1]['landmark'],"'+Aceh, \"Gedung\"")
        self.assertEqual(float(rows[0]['latitude']),-6.9)

    def test_nothing_saved_for_the_day(self):
        con=self.database([('2026-12-17T08:00:00+07:00',0,60,0,1,0,0,0,0,0,0),('2026-12-18T08:00:00+07:00',3,60,0,1,0,0,0,0,0,0)],[])
        self.assertIsNone(daily.export(con,'2026-12-18',self.CAMS,LINKS,self.PLACES))
        self.assertIsNone(daily.export(con,'2026-12-19',self.CAMS,LINKS,self.PLACES))

if __name__=='__main__':unittest.main()
