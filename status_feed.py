"""Bounded shared dashboard snapshots. No per-client state or database reads."""
from collections import deque
import json
import threading
import time


class StatusFeed:
    def __init__(self):
        self.lock = threading.Lock()
        self.history = deque(maxlen=8)
        self.responses = {}
        self.next_update = 0

    def response(self, since, build):
        with self.lock:
            now = time.monotonic()
            if not self.history or now >= self.next_update:
                data = build()
                # All clients using the delta protocol calculate ages from the
                # video timestamps. Never mutate road objects owned by trackers.
                for row in data['states'].values():
                    row.pop('age', None)
                    if 'age' in (row.get('road') or {}):
                        row['road'] = dict(row['road'])
                        del row['road']['age']
                data['revision'] = str(time.time_ns())
                self.history.append(data)
                self.next_update = now + 1
                self.responses.clear()
            current = self.history[-1]
            previous = next((s for s in self.history if s['revision'] == since), None)
            # Unknown or expired revisions, including after a restart, share
            # one full response. Untrusted revision strings never grow the cache.
            key = previous['revision'] if previous else None
            if key not in self.responses:
                result = current
                if previous:
                    old, states = previous['states'], current['states']
                    changed = {i:r for i,r in states.items() if r != old.get(i)}
                    result = dict(current, base=key, states=changed, removed=sorted(old.keys()-states.keys()))
                    if current['queued'] == previous['queued']:
                        del result['queued']
                self.responses[key] = json.dumps(result, separators=(',', ':')).encode()
            return self.responses[key]
