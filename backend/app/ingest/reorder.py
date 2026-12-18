"""Reorder buffer: VLM workers finish out of order, the tracker must see frames in strict `seq` order."""
from __future__ import annotations
import logging
import time
from typing import Any, Callable, Optional

log = logging.getLogger("reorder")


class ReorderBuffer:
    def __init__(self, timeout_s: float = 10.0, clock: Callable[[], float] = time.monotonic) -> None:
        self.timeout_s, self.clock = timeout_s, clock
        self.next_seq = 0
        self.total: Optional[int] = None
        self.skipped = 0
        self._buf: dict[int, Any] = {}
        self._waiting_since = clock()

    def add(self, msg: Any) -> bool:
        """Store a result by seq. Duplicates and already-processed seqs are ignored (idempotent redelivery)."""
        if msg.seq < self.next_seq or msg.seq in self._buf:
            return False
        self._buf[msg.seq] = msg
        return True

    def set_total(self, total: int) -> None:
        self.total = total

    @property
    def done(self) -> bool:
        return self.total is not None and self.next_seq >= self.total

    def _advance(self, to: int) -> None:
        self.next_seq, self._waiting_since = to, self.clock()

    def pop_ready(self) -> list[Any]:
        """Everything now deliverable in order. If `next_seq` has been missing longer than the timeout, skip the gap."""
        out: list[Any] = []
        while True:
            if self.next_seq in self._buf:
                out.append(self._buf.pop(self.next_seq))
                self._advance(self.next_seq + 1)
                continue
            timed_out = self.clock() - self._waiting_since >= self.timeout_s
            if timed_out and self._buf:                      # a later result is waiting behind a seq that never arrived
                nxt = min(self._buf)
                log.warning("reorder: seq %d..%d never arrived within %.1fs, skipping", self.next_seq, nxt - 1, self.timeout_s)
                self.skipped += nxt - self.next_seq
                self._advance(nxt)
                continue
            if timed_out and self.total is not None and self.next_seq < self.total:   # tail frames never arrived
                log.warning("reorder: tail seq %d..%d never arrived, skipping", self.next_seq, self.total - 1)
                self.skipped += self.total - self.next_seq
                self._advance(self.total)
            return out

    def time_until_timeout(self) -> float:
        return max(0.0, self.timeout_s - (self.clock() - self._waiting_since))
