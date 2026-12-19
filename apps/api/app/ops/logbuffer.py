"""In-memory ring buffer of structured request logs.

Feeds the Operations and Log Analyzer screens without needing Loki/ELK for the demo.
In production you would query your log platform instead (see docs/sre/OBSERVABILITY.md).
"""

import threading
import time
from collections import deque
from dataclasses import asdict, dataclass, field


@dataclass
class LogRecord:
    ts: float
    level: str
    method: str
    route: str
    status: int
    ms: float
    request_id: str
    msg: str = "request"
    detail: str = ""
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["time"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.ts))
        return d


class LogBuffer:
    def __init__(self, maxlen: int = 5000) -> None:
        self._buf: deque[LogRecord] = deque(maxlen=maxlen)
        self._lock = threading.Lock()
        self.started_at = time.time()

    def append(self, rec: LogRecord) -> None:
        with self._lock:
            self._buf.append(rec)

    def since(self, seconds: float) -> list[LogRecord]:
        cutoff = time.time() - seconds
        with self._lock:
            return [r for r in self._buf if r.ts >= cutoff]

    def clear(self) -> None:
        with self._lock:
            self._buf.clear()


LOGS = LogBuffer()
