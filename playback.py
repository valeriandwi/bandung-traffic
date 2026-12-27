"""Read-only live playback. Only directory cameras and listed HLS segments are accepted."""
from collections import OrderedDict
import hashlib
import re
import threading
import time
from urllib.parse import urljoin, urlsplit

import regional


class Relay:
    """Share short-lived public video chunks between viewers without decoding them."""
    def __init__(self, cameras, fetch, budget=32*1024*1024):
        self.cameras = cameras
        self.fetch = fetch
        self.budget = budget
        self.used = 0
        self.media = OrderedDict()
        self.media_lock = threading.Lock()
        self.locks = [threading.Lock() for _ in cameras]
        self.playlists = {}
        self.video_seen = {}
        self.segments = {}
        self.capacity = threading.BoundedSemaphore(4)

    def playlist(self, i):
        now = time.monotonic()
        cached = self.playlists.get(i)
        if cached and cached[0] > now:
            return cached[1]
        url = regional.resolve(self.cameras[i], self.fetch)
        origin = urlsplit(url).netloc
        for depth in range(2):
            if not regional.permitted(url) or urlsplit(url).netloc != origin:
                raise ValueError('Unknown source')
            raw = self.fetch(url, 100000).decode('utf-8-sig')
            if not raw.startswith('#EXTM3U'):
                raise ValueError('No playlist')
            if '#EXT-X-STREAM-INF:' not in raw:
                break
            variant = regional.variant(raw)
            if depth or not variant:
                raise ValueError('Unsupported playlist')
            url = urljoin(url, variant)
        if '#EXT-X-ENDLIST' in raw or '#EXT-X-KEY' in raw or '#EXT-X-BYTERANGE' in raw:
            raise ValueError('Unsupported stream')
        match = re.search(r'^#EXT-X-MEDIA-SEQUENCE:(\d+)', raw, re.M)
        if not match:
            raise ValueError('No live sequence')
        sequence = int(match[1])
        parts = {}
        output = []
        for line in map(str.strip, raw.splitlines()):
            if not line:
                continue
            if line.startswith('#'):
                # Only forward metadata with no embedded media URLs.
                if line in ('#EXTM3U', '#EXT-X-DISCONTINUITY') or line.startswith(
                        ('#EXTINF:', '#EXT-X-MEDIA-SEQUENCE:', '#EXT-X-TARGETDURATION:',
                         '#EXT-X-VERSION:', '#EXT-X-DISCONTINUITY-SEQUENCE:')):
                    output.append(line)
                continue
            target = urljoin(url, line)
            parsed = urlsplit(target)
            if (not regional.permitted(target) or parsed.netloc != origin or
                    not parsed.path.endswith('.ts') or len(parts) >= 100):
                raise ValueError('Invalid media segment')
            # Several cameras recycle the same filenames for successive segments.
            key = hashlib.sha256(f'{i}:{sequence}:{target}'.encode()).hexdigest()[:32]+'.ts'
            parts[key] = (time.monotonic()+90, target)
            output.append(key)
            sequence += 1
        if not parts:
            raise ValueError('Empty stream')
        previous = self.segments.get(i, ({}, {}))[0]
        self.segments[i] = (parts, previous)
        data = ('\n'.join(output)+'\n').encode()
        self.playlists[i] = (now+1, data)
        return data

    def segment(self, i, key):
        current, previous = self.segments.get(i, ({}, {}))
        entry = current.get(key) or previous.get(key)
        if not entry or entry[0] < time.monotonic():
            raise KeyError(key)
        _, target = entry
        with self.media_lock:
            cached = self.media.get(key)
            if cached and cached[0] > time.monotonic():
                return cached[1]
        data = self.fetch(target, 16*1024*1024)
        if not data or data[0] != 0x47:
            raise ValueError('Expected MPEG transport stream')
        with self.media_lock:
            self.video_seen[i] = time.time()
            old = self.media.pop(key, None)
            if old:
                self.used -= len(old[1])
            self.media[key] = (time.monotonic()+30, data)
            self.used += len(data)
            while self.used > self.budget:
                self.used -= len(self.media.popitem(last=False)[1][1])
        return data

    def serve(self, path, send):
        match = re.fullmatch(r'/live/([0-9]{1,4})/(index\.m3u8|[a-f0-9]{32}\.ts)', path)
        if not match:
            return send(code=404)
        i, name = int(match[1]), match[2]
        if i >= len(self.cameras) or self.cameras[i].get('external') or self.cameras[i].get('skip'):
            return send(code=404)
        if not self.capacity.acquire(blocking=False):
            return send(code=503)
        try:
            with self.locks[i]:
                if name == 'index.m3u8':
                    data, mime = self.playlist(i), 'application/vnd.apple.mpegurl'
                else:
                    data, mime = self.segment(i, name), 'video/mp2t'
            return send(data, mime)
        except KeyError:
            return send(code=404)
        except (OSError, ValueError):
            return send(code=502)
        finally:
            self.capacity.release()
