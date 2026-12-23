"""Nightly copy of the SQLite history."""
import datetime as dt, sqlite3, tempfile, threading, unittest
from pathlib import Path
from unittest import mock
import traffic

def at(day,hour=3):return dt.datetime(2026,12,day,hour,0,tzinfo=traffic.WIB)

class Backup(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        old=traffic.history
        self.addCleanup(lambda:setattr(traffic,'history',old))
        traffic.history=self.root/'counts.sqlite'
        traffic.init()
        with traffic.db() as con:con.execute("INSERT INTO counts VALUES ('2026-12-18T08:00:00+07:00',1,'server',60,'',0,3,0,0,0,0,0,0)")
        self.folder=self.root/'backups'

    def names(self):return sorted(p.name for p in self.folder.iterdir())

    def test_copy_while_another_connection_writes(self):
        stop=threading.Event()
        def write():
            while not stop.is_set():
                with traffic.db() as con:con.execute("INSERT INTO roads VALUES ('2026-12-18T08:00:00+07:00',1,'slow',13,0,0)")
        thread=threading.Thread(target=write);thread.start()
        try:traffic.backup(at(23))
        finally:stop.set();thread.join()
        con=sqlite3.connect(self.folder/'counts-2026-12-23.sqlite')
        self.assertEqual(con.execute('PRAGMA integrity_check').fetchall(),[('ok',)])
        self.assertEqual(con.execute('SELECT count(*) FROM counts').fetchone(),(1,))
        con.close()

    def test_one_copy_per_day_and_not_before_three(self):
        traffic.backup(at(23,2))
        self.assertFalse(self.folder.exists())
        traffic.backup(at(23,3))
        with traffic.db() as con:con.execute("DELETE FROM counts")
        traffic.backup(at(23,20))
        self.assertEqual(self.names(),['counts-2026-12-23.sqlite'])
        # The second call did not overwrite the first copy.
        self.assertEqual(sqlite3.connect(self.folder/self.names()[0]).execute('SELECT count(*) FROM counts').fetchone(),(1,))

    def test_catches_up_after_a_missed_night(self):
        traffic.backup(at(22))
        traffic.backup(at(24,15))
        self.assertEqual(self.names(),['counts-2026-12-22.sqlite','counts-2026-12-24.sqlite'])

    def test_keeps_seven_and_leaves_other_files(self):
        self.folder.mkdir()
        others=['notes.txt','counts-2026-12-01.sqlite.partial.keep','counts-2026-12-01.sqlite.bak','counts-2026-12-1.sqlite','other-2026-12-01.sqlite','counts-2026-12-01.sqlite-journal']
        for n in others:(self.folder/n).write_text('x')
        (self.folder/'counts-2026-12-09.sqlite.partial').write_text('crash')
        for day in range(1,11):traffic.backup(at(day))
        self.assertEqual(self.names(),sorted(others+[f'counts-2026-12-{d:02d}.sqlite' for d in range(4,11)]))

    def test_failure_keeps_old_copies_and_does_not_raise_into_the_service(self):
        traffic.backup(at(22))
        with mock.patch('shutil.disk_usage',return_value=mock.Mock(free=10)),self.assertRaises(OSError):
            traffic.backup(at(23))
        with mock.patch('pathlib.Path.rename',side_effect=OSError('disk full')),self.assertRaises(OSError):
            traffic.backup(at(23))
        self.assertEqual(self.names(),['counts-2026-12-22.sqlite'])
        # The loop logs the failure once and carries on, then logs again after a success.
        calls=iter([OSError('low'),OSError('low'),None,OSError('low')])
        def run():
            r=next(calls)
            if r:raise r
        sleeps=[]
        def sleep(s):
            sleeps.append(s)
            if len(sleeps)==4:raise SystemExit
        with mock.patch.object(traffic,'backup',run),mock.patch('time.sleep',sleep),mock.patch('builtins.print') as out,self.assertRaises(SystemExit):
            traffic.backuper()
        self.assertEqual(out.call_count,2)
        self.assertEqual(sleeps,[3600,3600,300,3600])

    def test_not_served_over_http(self):
        self.assertNotIn('backups',' '.join(traffic.PUBLIC_FILES))
        self.assertFalse(any(n.endswith('.sqlite') for n in traffic.PUBLIC_FILES))

if __name__=='__main__':unittest.main()
