"""The public /export.csv address: one saved day as a download, and clear errors for anything else."""
import csv, datetime as dt, http.client, io, json, tempfile, threading, unittest
from pathlib import Path
import daily, traffic

class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.old = traffic.history
        traffic.history = Path(cls.folder.name) / 'counts.sqlite'
        traffic.init()
        cls.today = dt.datetime.now(traffic.WIB).date().isoformat()
        with traffic.db() as con:
            con.execute("INSERT INTO counts VALUES ('2026-12-18T08:00:00+07:00',1,'server',60,'',0,30,0,0,0,0,0,0)")
            con.execute(f"INSERT INTO counts VALUES ('{cls.today}T00:00:00+07:00',1,'server',60,'',0,30,0,0,0,0,0,0)")
        cls.server = traffic.ThreadingHTTPServer(('127.0.0.1', 0), traffic.Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close()
        traffic.history = cls.old; cls.folder.cleanup()

    def get(self, path, host='127.0.0.1:8765'):
        c = http.client.HTTPConnection('127.0.0.1', self.server.server_address[1], timeout=5)
        c.request('GET', path, headers={'Host': host})
        r = c.getresponse(); body = r.read(); c.close()
        return r, body

    def test_a_saved_day_downloads(self):
        r, body = self.get('/export.csv?day=2026-12-18')
        self.assertEqual(r.status, 200)
        self.assertEqual(r.getheader('Content-Type'), 'text/csv; charset=utf-8')
        self.assertEqual(r.getheader('Content-Disposition'), 'attachment; filename="bandung-traffic-2026-12-18.csv"')
        rows = list(csv.reader(io.StringIO(body.decode('utf-8-sig'), newline='')))
        self.assertEqual((rows[0], len(rows)), (daily.COLUMNS, 2))
        self.assertEqual(dict(zip(rows[0], rows[1]))['counted_cars'], '30')

    def test_today_is_allowed_and_partial(self):
        self.assertEqual(self.get(f'/export.csv?day={self.today}')[0].status, 200)

    def test_bad_days_get_a_clear_status(self):
        for query, status in [('', 400), ('?day=', 400), ('?day=yesterday', 400), ('?day=2026-02-30', 400), ('?day=20261218', 400),
                              ('?day=2026-12-18&day=2026-12-19', 400), ('?day=2026-12-18%0d%0aX:1', 400), ('?day=%D9%A2%D9%A0%D9%A2%D9%A6-12-18', 400),
                              ('?day=2026-12-19', 404), ('?day=2999-01-01', 404), ('?' + '&'.join(f'a{i}=1' for i in range(30)) + '&day=2026-12-18', 400)]:
            with self.subTest(query=query):
                r, body = self.get('/export.csv' + query)
                self.assertEqual(r.status, status)
                self.assertEqual(r.getheader('Content-Type'), 'application/json')
                self.assertIn('error', json.loads(body))

    def test_a_crowd_is_turned_away_before_it_starves_counting(self):
        held = [traffic.EXPORTS.acquire() for _ in range(2)]
        try:
            r, body = self.get('/export.csv?day=2026-12-18')
            self.assertEqual((r.status, r.getheader('Retry-After')), (503, '5'))
        finally:
            for _ in held: traffic.EXPORTS.release()
        self.assertEqual(self.get('/export.csv?day=2026-12-18')[0].status, 200)

    def test_only_a_local_host_may_ask(self):
        self.assertEqual(self.get('/export.csv?day=2026-12-18', host='atlas.example')[0].status, 403)

if __name__ == '__main__':
    unittest.main()
