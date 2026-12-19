"""
In-memory observability data for the admin panel: recent log lines, recent proxy requests and counters.

Everything is bounded and lost on restart. Writers are the collector thread and proxy request threads,
readers are admin requests, so all access goes through one lock.
"""
import collections
import threading
import time
from typing import Dict, List, Optional

LOG_SIZE = 2000
REQUEST_SIZE = 300
RETENTION = 24 * 3600.0  # default age after which log and request entries are purged
VIEWER_WINDOW = 30.0  # seconds a client counts as watching after its last request for a stream


class Telemetry:
    def __init__(self):
        self._lock = threading.Lock()
        self.started = time.time()
        self._logs: collections.deque = collections.deque(maxlen=LOG_SIZE)
        self._requests: collections.deque = collections.deque(maxlen=REQUEST_SIZE)
        self.counters: Dict[str, int] = collections.Counter()
        self.bytes_served = 0
        self.retention = RETENTION
        self._viewers: Dict[str, Dict[str, float]] = {}  # stream key -> client address -> last request time

    def log(self, level: str, message: str):
        with self._lock:
            self._logs.append({"t": time.time(), "level": level, "msg": str(message)})

    def request(self, client: str, method: str, path: str, route: str, status: int, size: int, ms: float,
                key: Optional[str] = None):
        now = time.time()
        with self._lock:
            self._requests.append({"t": now, "client": client, "method": method, "path": path, "route": route,
                                   "status": status, "bytes": size, "ms": round(ms, 1)})
            self.counters[f"route.{route}"] += 1
            self.counters[f"status.{status // 100}xx"] += 1
            self.bytes_served += size
            if key and route in ("playlist", "segment") and status == 200:
                self._viewers.setdefault(key, {})[client] = now
            if len(self._viewers) > 64:  # not pruned by the admin panel alone
                self._prune_viewers(now)

    def count(self, name: str, n: int = 1):
        with self._lock:
            self.counters[name] += n

    def _prune_viewers(self, now: float) -> Dict[str, List[str]]:
        """Drop viewers idle for longer than the window and return the rest by stream key. Caller holds the lock."""
        out = {}
        for key in list(self._viewers):
            alive = {c: t for c, t in self._viewers[key].items() if t >= now - VIEWER_WINDOW}
            if alive:
                self._viewers[key] = alive
                out[key] = sorted(alive)
            else:
                del self._viewers[key]
        return out

    def viewers(self) -> Dict[str, List[str]]:
        """Clients that fetched a stream recently, by stream key."""
        with self._lock:
            return self._prune_viewers(time.time())

    def purge(self, now: Optional[float] = None) -> int:
        """Remove log and request entries older than the retention period. Returns how many were removed."""
        cutoff = (now or time.time()) - self.retention
        removed = 0
        with self._lock:
            for entries in (self._logs, self._requests):
                while entries and entries[0]["t"] < cutoff:
                    entries.popleft()
                    removed += 1
            self._prune_viewers(now or time.time())
        return removed

    def snapshot(self, log_limit: int = LOG_SIZE, request_limit: int = REQUEST_SIZE) -> dict:
        with self._lock:
            return {
                "uptime": time.time() - self.started,
                "counters": dict(self.counters),
                "bytes_served": self.bytes_served,
                "logs": list(self._logs)[-log_limit:],
                "requests": list(self._requests)[-request_limit:],
            }


TELEMETRY = Telemetry()
