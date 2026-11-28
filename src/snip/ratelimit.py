import threading
import time
from collections import defaultdict
from typing import Callable, Dict


class RateLimiter:
    """Token bucket per key (an IP address here).

    Each key gets ``per_minute`` tokens that refill continuously. In memory, so limits reset
    on restart and aren't shared between processes, which is fine for a single instance.
    """

    def __init__(self, per_minute: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.capacity = float(per_minute)
        self.rate = per_minute / 60.0
        self.clock = clock
        self._buckets: Dict[str, list] = defaultdict(lambda: [self.capacity, self.clock()])
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        with self._lock:
            bucket = self._buckets[key]
            now = self.clock()
            bucket[0] = min(self.capacity, bucket[0] + (now - bucket[1]) * self.rate)
            bucket[1] = now
            if bucket[0] >= 1:
                bucket[0] -= 1
                return True
            return False
