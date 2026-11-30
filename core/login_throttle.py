"""In-process brute-force protection for logins, tracked per account key.

Failures are bucketed by a *key* (the normalized username being attacked), so:

* guessing against one account never locks out other accounts (an anonymous
  visitor can no longer lock everybody out with a few bad attempts);
* a successful login only clears that account's own bucket (a low-privilege user
  can no longer reset the counter to keep guessing an administrator's password);
* ``begin``/``end`` reserve an attempt slot *before* the slow password hash runs,
  so many concurrent sessions cannot all slip past the limit while the first
  failures are still being computed.

After ``max_failures`` failures inside ``window`` seconds, that key is locked for
``lockout`` seconds. Trade-off kept on purpose: someone who knows a username can
lock *that one* account for the lockout period, which is preferable to unlimited
guessing. State is per process and is lost on restart.
"""
from __future__ import annotations

import math
import os
import threading
import time
from typing import Callable

DEFAULT_MAX_FAILURES = 5
DEFAULT_WINDOW_SECONDS = 900.0
DEFAULT_LOCKOUT_SECONDS = 300.0
MAX_TRACKED_KEYS = 5000  # bounds memory when an attacker sprays random usernames


def _env_number(name: str, default: float, minimum: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value >= minimum else default


class _Bucket:
    __slots__ = ("failures", "locked_until", "in_flight")

    def __init__(self) -> None:
        self.failures: list[float] = []
        self.locked_until = 0.0
        self.in_flight = 0


class LoginThrottle:
    def __init__(
        self,
        max_failures: int = DEFAULT_MAX_FAILURES,
        window: float = DEFAULT_WINDOW_SECONDS,
        lockout: float = DEFAULT_LOCKOUT_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_failures < 1:
            raise ValueError("max_failures must be at least 1")
        self.max_failures = max_failures
        self.window = window
        self.lockout = lockout
        self._clock = clock
        self._lock = threading.Lock()
        self._buckets: dict[str, _Bucket] = {}

    # ---- internals (caller holds the lock) ----
    def _bucket(self, key: str) -> _Bucket:
        bucket = self._buckets.get(key)
        if bucket is None:
            if len(self._buckets) >= MAX_TRACKED_KEYS:
                self._purge()
            bucket = self._buckets[key] = _Bucket()
        return bucket

    def _purge(self) -> None:
        now = self._clock()
        for key in [k for k, b in self._buckets.items()
                    if b.in_flight == 0 and b.locked_until <= now
                    and all(now - t >= self.window for t in b.failures)]:
            del self._buckets[key]
        while len(self._buckets) >= MAX_TRACKED_KEYS:  # still full: drop the oldest idle ones
            idle = next((k for k, b in self._buckets.items() if b.in_flight == 0), None)
            if idle is None:
                break
            del self._buckets[idle]

    def _remaining(self, bucket: _Bucket) -> int:
        remaining = bucket.locked_until - self._clock()
        return math.ceil(remaining) if remaining > 0 else 0

    def _register_failure(self, bucket: _Bucket) -> None:
        now = self._clock()
        bucket.failures = [t for t in bucket.failures if now - t < self.window]
        bucket.failures.append(now)
        if len(bucket.failures) >= self.max_failures:
            bucket.locked_until = now + self.lockout
            bucket.failures.clear()

    # ---- public API ----
    def retry_after(self, key: str = "") -> int:
        """Seconds until another attempt on ``key`` is allowed; 0 when open."""
        with self._lock:
            bucket = self._buckets.get(key)
            return self._remaining(bucket) if bucket else 0

    def begin(self, key: str = "") -> int:
        """Reserve an attempt slot. Returns 0 if granted, else seconds to wait.

        Counts recent failures *plus attempts still being verified*, so concurrent
        requests cannot exceed ``max_failures`` guesses per window.
        """
        with self._lock:
            bucket = self._bucket(key)
            remaining = self._remaining(bucket)
            if remaining:
                return remaining
            now = self._clock()
            recent = sum(1 for t in bucket.failures if now - t < self.window)
            if recent + bucket.in_flight >= self.max_failures:
                return 1
            bucket.in_flight += 1
            return 0

    def end(self, key: str = "", success: bool = False) -> None:
        """Release a slot taken by ``begin`` and record the outcome."""
        with self._lock:
            bucket = self._bucket(key)
            bucket.in_flight = max(0, bucket.in_flight - 1)
            if success:
                bucket.failures.clear()
                bucket.locked_until = 0.0
            else:
                self._register_failure(bucket)

    def record_failure(self, key: str = "") -> None:
        with self._lock:
            self._register_failure(self._bucket(key))

    def record_success(self, key: str = "") -> None:
        with self._lock:
            bucket = self._bucket(key)
            bucket.failures.clear()
            bucket.locked_until = 0.0

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


def from_env() -> LoginThrottle:
    return LoginThrottle(
        max_failures=int(_env_number("AICOS_AUTH_MAX_FAILURES", DEFAULT_MAX_FAILURES, 1)),
        window=_env_number("AICOS_AUTH_FAILURE_WINDOW_SECONDS", DEFAULT_WINDOW_SECONDS, 1),
        lockout=_env_number("AICOS_AUTH_LOCKOUT_SECONDS", DEFAULT_LOCKOUT_SECONDS, 1),
    )
