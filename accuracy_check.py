"""Compare the Atlas counts with hand counts.

collect  Saves about 12 seconds of video from each chosen camera, runs it through the same
         counting as the rotation, and writes the Atlas count per class to a sheet. Each clip
         gets a copy with the counting line drawn on it, to count by hand.
score    Reads the sheet once the hand_ columns are filled in and prints accuracy per class.

    python3 accuracy_check.py collect --cameras 315 196 68 --clips 2
    python3 accuracy_check.py score

Count every vehicle whose centre crosses the yellow line, in both directions. Two-wheelers
include bicycles. Angkots count as cars. Run collect once in daylight and once at night.
The service's counting lines and history are read from a copy of the database, so running this
changes nothing in the Atlas.
"""
import argparse, csv, datetime as dt, shutil, sys, tempfile, time, types
from pathlib import Path
import cv2

CLASSES = ['2w', 'car', 'truck', 'bus']
FIELDS = ['clip', 'camera', 'name', 'start_wib', 'period', 'seconds', 'gate'] + \
         [f'atlas_{c}' for c in CLASSES] + [f'hand_{c}' for c in CLASSES]
CLIP_SECONDS = 12

def sheet_path(folder):
    return Path(folder) / 'accuracy.csv'

def read_sheet(path):
    if not path.exists():return []
    with path.open(newline='') as f:return list(csv.DictReader(f))

def write_sheet(path, rows):
    with path.open('w', newline='') as f:
        writer = csv.DictWriter(f, FIELDS)
        writer.writeheader()
        writer.writerows(rows)

def period(hour):
    return 'day' if 6 <= hour < 18 else 'night'

def draw_line(src, dest, gates):
    """Write a copy of the clip with the counting lines on every frame and no detection boxes."""
    cap = cv2.VideoCapture(str(src))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    out = None
    while True:
        ok, frame = cap.read()
        if not ok:break
        h, w = frame.shape[:2]
        if out is None:out = cv2.VideoWriter(str(dest), cv2.VideoWriter_fourcc(*'mp4v'), fps, (w, h))
        for gate in gates:
            a = (round(gate[0] * w), round(gate[1] * h))
            b = (round(gate[2] * w), round(gate[3] * h))
            cv2.line(frame, a, b, (0, 0, 0), 5, cv2.LINE_AA)
            cv2.line(frame, a, b, (56, 234, 255), 2, cv2.LINE_AA)
        out.write(frame)
    cap.release()
    if out is not None:out.release()

def clip_seconds(path):
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
    cap.release()
    return frames / fps if fps > 0 else 0

def record(t, i, path, seconds=CLIP_SECONDS, tries=40):
    """Append consecutive live segments of camera i into one MPEG-TS file of at least `seconds`."""
    data, last, total = bytearray(), None, 0.
    for _ in range(tries):
        seq, url = t.latest(i)
        if seq == last:
            time.sleep(1)
            continue
        if last is not None and seq != last + 1:data, total = bytearray(), 0.
        last = seq
        part = t.fetch(url, 32 * 1024 * 1024)
        path.write_bytes(part)
        length = clip_seconds(path)
        if length <= 0:continue
        data.extend(part)
        total += length
        if total >= seconds:
            path.write_bytes(data)
            return total
    path.unlink(missing_ok=True)
    raise ValueError('Not enough consecutive video')

def analyse(t, i, path, model):
    """Count one saved clip the way a rotation turn would, with the camera's current line."""
    real = t.time
    clock = types.SimpleNamespace(**{k: getattr(real, k) for k in dir(real) if not k.startswith('_')})
    clock.sleep = lambda s: None
    payload = path.read_bytes()
    state = {'served': False, 'done': False}
    def latest(_):
        state['served'] = True
        return 1, str(path)
    def fetch(url, limit):
        t.source_clock.end = real.time()
        return payload
    saved = t.latest, t.fetch, t.time
    t.latest, t.fetch, t.time = latest, fetch, clock
    try:
        t.state.pop(i, None)
        for _ in t.segments(i, 'parallel', model, lambda: not state['done']):
            if state['served']:state['done'] = True
    finally:
        t.latest, t.fetch, t.time = saved
    counts = (t.state.get(i) or {}).get('counts') or [0] * 8
    return [counts[k] + counts[k + 4] for k in range(4)]

def collect(opts):
    import traffic as t
    folder = Path(opts.folder);folder.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp())
    if Path(opts.database).exists():shutil.copy(opts.database, work / 'counts.sqlite')
    t.history = work / 'counts.sqlite'
    t.init()
    t.rotating, t.slots = True, 16
    cv2.setNumThreads(1)
    model = t.Detector(threads=1, profile=opts.detector)
    path = sheet_path(folder)
    rows = read_sheet(path)
    for i in opts.cameras:
        if not 0 <= i < len(t.CAM) or t.CAM[i].get('external'):
            print(f'Camera {i}: not a direct feed, skipped');continue
        profile, gate = t.profile_for(i)
        if profile == 'learning':
            print(f'Camera {i}: still learning its counting line, skipped');continue
        lines = [[x / 640, y / 480, u / 640, v / 480] for x, y, u, v in t.riders.LINES] if profile == 'antapani-v2' else [gate]
        for n in range(opts.clips):
            start = dt.datetime.now(t.WIB)
            name = f'cam{i}-{start:%Y%m%d-%H%M%S}'
            raw = folder / f'{name}.ts'
            try:seconds = record(t, i, raw)
            except Exception as ex:
                print(f'Camera {i}: {ex}');break
            counts = analyse(t, i, raw, model)
            draw_line(raw, folder / f'{name}-line.mp4', lines)
            rows.append(dict(clip=name, camera=i, name=t.CAM[i]['cctv_name'], start_wib=start.isoformat(timespec='seconds'),
                             period=period(start.hour), seconds=round(seconds, 1), gate=' | '.join(' '.join(f'{v:.3f}' for v in g) for g in lines),
                             **{f'atlas_{c}': v for c, v in zip(CLASSES, counts)}, **{f'hand_{c}': '' for c in CLASSES}))
            write_sheet(path, rows)
            print(f'{name}: {seconds:.1f} s, Atlas counted ' + ', '.join(f'{v} {c}' for c, v in zip(CLASSES, counts)))
    print(f'Fill in the hand_ columns in {path}, then run: python3 accuracy_check.py score')

def summarise(rows):
    """Per-class totals and errors over the clips that have every hand count filled in."""
    done = [r for r in rows if all(str(r.get(f'hand_{c}', '')).strip() != '' for c in CLASSES)]
    report = {'clips': len(done), 'classes': {}}
    for groups in (('all',), ('day', 'night')):
        for g in groups:
            subset = done if g == 'all' else [r for r in done if r.get('period') == g]
            if g != 'all' and not subset:continue
            out = {}
            for c in CLASSES + ['total']:
                pick = (lambda r, p: sum(int(r[f'{p}_{k}']) for k in CLASSES)) if c == 'total' else (lambda r, p, c=c: int(r[f'{p}_{c}']))
                hand = sum(pick(r, 'hand') for r in subset)
                atlas = sum(pick(r, 'atlas') for r in subset)
                missed = sum(abs(pick(r, 'atlas') - pick(r, 'hand')) for r in subset)
                out[c] = dict(hand=hand, atlas=atlas,
                              difference=round((atlas - hand) / hand * 100) if hand else None,
                              clipError=round(missed / hand * 100) if hand else None)
            report['classes'][g] = dict(clips=len(subset), **out)
    return report

def score(opts):
    rows = read_sheet(sheet_path(opts.folder))
    report = summarise(rows)
    if not report['clips']:
        print('No clip has all four hand_ columns filled in yet.');return 1
    print(f"{report['clips']} clip{'s' if report['clips'] != 1 else ''} checked. Difference: Atlas total against your total. "
          "Clip error: the gaps clip by clip, added up, as a share of your total.")
    for group, data in report['classes'].items():
        print(f"\n{group} · {data['clips']} clip{'s' if data['clips'] != 1 else ''}")
        print(f"{'class':<7}{'hand':>7}{'atlas':>7}{'difference':>12}{'clip error':>12}")
        for c in CLASSES + ['total']:
            v = data[c]
            diff = f"{v['difference']:+d}%" if v['difference'] is not None else f"{v['atlas']:+d} extra" if v['atlas'] else '—'
            err = '—' if v['clipError'] is None else f"{v['clipError']}%"
            print(f"{c:<7}{v['hand']:>7}{v['atlas']:>7}{diff:>12}{err:>12}")
    return 0

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--folder', default='accuracy', help='Where clips and the sheet are kept')
    sub = ap.add_subparsers(dest='command', required=True)
    c = sub.add_parser('collect', help='Save clips and the Atlas counts')
    c.add_argument('--cameras', type=int, nargs='+', default=[315, 196, 68], help='Camera indices (default: Tegalega_01, Moh Toha-Depan Hubdam 01, Antapani)')
    c.add_argument('--clips', type=int, default=2, help='Clips per camera')
    c.add_argument('--database', default='counts.sqlite', help="The service's database, copied before use")
    c.add_argument('--detector', choices=['fast', 'original'], default='fast')
    sub.add_parser('score', help='Print accuracy from the filled-in sheet')
    opts = ap.parse_args(argv)
    return collect(opts) if opts.command == 'collect' else score(opts)

if __name__ == '__main__':sys.exit(main() or 0)
