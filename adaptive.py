"""Optional feature collection and low-priority, isolated classifier updates."""
import hashlib
import json
import os
from pathlib import Path
import queue
import shutil
import sqlite3
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parent
CLASSES = (3, 2, 7, 5)  # YOLO motorcycle, car, truck, bus
PER_CLASS = 1536
RETENTION = 30 * 86400
INTERVAL = 7 * 86400
DB = 'samples.sqlite'
ACTIVE = 'active.json'
SIZES = {'bike': 1, 'heavy': 3}
MIB = 1024 * 1024


def base_id():
    h = hashlib.sha256()
    for name in ('twowheel.json', 'rotation-model.json'):
        h.update((ROOT / name).read_bytes())
    return h.hexdigest()


def atomic(path, obj):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(obj, allow_nan=False, separators=(',', ':')))
    temp.replace(path)


def coefficients(obj):
    import numpy as np
    if obj['base'] != base_id():
        raise ValueError('different base model')
    for name, n in SIZES.items():
        w, b = (np.asarray(obj[name][k], dtype=float) for k in ('weights', 'bias'))
        if w.shape != (n, 576) or b.shape != (n,) or not np.isfinite(w).all() or not np.isfinite(b).all():
            raise ValueError('invalid classifier')
    return obj


def models(folder):
    """Keep the shipped motion classifier and two-wheeler threshold unchanged."""
    import rotation_model
    import twowheel
    d = coefficients(json.loads((folder / ACTIVE).read_text()))
    rotation = rotation_model.RotationModel(json.loads(rotation_model.FILE.read_text())['motion'], d['heavy'])
    bike = json.loads(twowheel.FILE.read_text())
    bike.update(coef=d['bike']['weights'][0], bias=d['bike']['bias'][0])
    return rotation, twowheel.Verifier(bike)


def open_samples(folder):
    con = sqlite3.connect(folder / DB, timeout=.2)
    con.execute('PRAGMA max_page_count=8192')
    con.execute('''CREATE TABLE IF NOT EXISTS samples (
        id INTEGER PRIMARY KEY AUTOINCREMENT, camera TEXT, stamp INTEGER, night INTEGER,
        kind INTEGER, confidence REAL, fingerprint BLOB UNIQUE, features BLOB)''')
    con.execute('CREATE INDEX IF NOT EXISTS by_kind ON samples(kind,id)')
    con.execute('CREATE INDEX IF NOT EXISTS by_camera ON samples(camera,kind,stamp)')
    return con


def collect(con, camera, stamp, night, frame, raw):
    """Extract features from original YOLO proposals, never classifier or flow output."""
    import numpy as np
    import twowheel
    # Limit common classes to one example per camera per ten minutes.
    seen = {k for k, in con.execute('SELECT DISTINCT kind FROM samples WHERE camera=? AND stamp>?',
                                    (camera, stamp-600))}
    saved = 0
    for box in twowheel.proposals(raw, .74):
        kind, confidence = box[4:]
        if kind not in CLASSES or kind in seen or min(box[2:4]) < .035:
            continue
        vector = np.asarray(twowheel.features(frame, box), dtype='<f2')
        if vector.shape != (576,) or not np.isfinite(vector).all():
            continue
        blob = vector.tobytes()
        fingerprint = hashlib.blake2s(blob, digest_size=16).digest()
        cur = con.execute('INSERT OR IGNORE INTO samples(camera,stamp,night,kind,confidence,fingerprint,features) VALUES(?,?,?,?,?,?,?)',
                          (camera, stamp, int(night), kind, confidence, fingerprint, blob))
        seen.add(kind)
        if cur.rowcount:
            con.execute('''DELETE FROM samples WHERE id IN
                (SELECT id FROM samples WHERE kind=? ORDER BY id DESC LIMIT -1 OFFSET ?)''', (kind, PER_CLASS))
            saved += 1
    return saved


def headroom(folder):
    import psutil
    if shutil.disk_usage(folder).free < 256*MIB or psutil.virtual_memory().available < 384*MIB:
        return False
    if os.getloadavg()[0] > 1.2:
        return False
    # Respect tighter systemd limits as well as available host memory.
    if sys.platform == 'linux':
        for line in Path('/proc/self/cgroup').read_text().splitlines():
            if not line.startswith('0::'):
                continue
            group = Path('/sys/fs/cgroup') / line[3:].lstrip('/')
            if not (group/'memory.current').is_file():
                continue
            current = int((group/'memory.current').read_text())
            for name in ('memory.high','memory.max'):
                limit = (group/name).read_text().strip()
                if limit != 'max' and int(limit)-current < 192*MIB:
                    return False
    return True


def due(folder, con, now):
    report = folder/'report.json'
    previous = json.loads(report.read_text()) if report.exists() else {}
    if now - previous.get('time', 0) < INTERVAL:
        return False
    fresh = con.execute('SELECT count(*) FROM samples WHERE id>?', (previous.get('through', 0),)).fetchone()[0]
    return fresh >= 256


class Collector:
    def __init__(self, folder, baseline):
        self.folder = folder
        self.current = self.baseline = baseline
        self.inbox = queue.Queue(maxsize=1)
        self.next_capture = 0
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, name='feature-writer', daemon=True)
        self.version = None

    def offer(self, camera, night, frame, raw):
        # OpenCV returns a new frame on retrieve. Both arrays are read-only from
        # here on. Never copy pixels, wait for storage or run inference here.
        now = time.monotonic()
        if now < self.next_capture or not len(raw):
            return
        self.next_capture = now + 15
        if frame.nbytes > 8*MIB or raw.nbytes > MIB:
            return
        try:
            self.inbox.put_nowait((camera, int(time.time()), night, frame, raw))
        except queue.Full:
            pass

    def reload(self):
        path = self.folder / ACTIVE
        version = path.stat().st_mtime_ns if path.exists() else None
        if version != self.version:
            self.current = models(self.folder) if version else self.baseline
            self.version = version
            print('Learning: loaded', 'validated update' if version else 'shipped models', flush=True)

    def train(self):
        # Inherit no BLAS thread pool from the detector process.
        env = dict(os.environ, OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1',
                   MKL_NUM_THREADS='1', VECLIB_MAXIMUM_THREADS='1')
        child = subprocess.Popen([sys.executable, str(ROOT/'adaptive_train.py'), str(self.folder)], env=env)
        deadline = time.monotonic() + 240
        try:
            while child.poll() is None:
                if self.stop.wait(2) or time.monotonic() > deadline or not headroom(self.folder):
                    print('Learning: yielding to monitor', flush=True)
                    return
        finally:
            if child.poll() is None:
                child.kill()
            status = child.wait()
            if status:
                print('Learning: trainer exited', status, flush=True)

    def run(self):
        try:
            if sys.platform == 'linux':
                os.nice(15)  # per-thread on Linux
            self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            con = open_samples(self.folder)
        except Exception as exc:
            print('Learning unavailable:', exc, flush=True)
            return
        next_check = 0
        while not self.stop.is_set():
            try:
                now = time.monotonic()
                if now >= next_check:
                    next_check = now + 900
                    with con:
                        con.execute('DELETE FROM samples WHERE stamp<?', (int(time.time())-RETENTION,))
                    if due(self.folder, con, time.time()) and headroom(self.folder):
                        self.train()
                try:
                    self.reload()
                except (ValueError, KeyError, TypeError, OSError) as exc:
                    self.current = self.baseline
                    self.version = None
                    print('Learning: invalid update, using shipped models:', exc, flush=True)
                try:
                    item = self.inbox.get(timeout=15)
                except queue.Empty:
                    continue
                try:
                    if shutil.disk_usage(self.folder).free > 256*MIB:
                        with con:
                            collect(con, *item)
                finally:
                    del item
            except Exception as exc:
                print('Learning paused:', exc, flush=True)
                self.stop.wait(60)
        con.close()
