"""Hàng đợi trong bộ nhớ thay SQS: giao theo lô, trả lại tin lỗi, quá số lần giao thì vào DLQ."""
import json
import logging
import threading
import time
from collections import deque

log = logging.getLogger("ropctl")


class LocalQueue:
    """`handler(event)` nhận sự kiện SQS và trả `batchItemFailures` như hàm Lambda; ném lỗi là hỏng cả lô. `workers` là số hàm chạy cùng lúc."""

    def __init__(self, handler, workers, batch=5, max_receive=3):
        self.handler, self.batch, self.max_receive = handler, batch, max_receive
        self.items, self.cond, self.closed = deque(), threading.Condition(), False
        self.active = self.sent = self.peak = 0
        self.dead = []
        self.threads = [threading.Thread(target=self._work, daemon=True) for _ in range(workers)]
        for t in self.threads:
            t.start()

    def send(self, messages):
        with self.cond:
            for m in messages:
                self.sent += 1
                self.items.append((f"m{self.sent}", json.dumps(m), 1))
            self.peak = max(self.peak, len(self.items))
            self.cond.notify_all()

    def stats(self):
        with self.cond:
            return {"kind": "local", "waiting": len(self.items), "running": self.active, "dead": len(self.dead)}

    def _work(self):
        while True:
            with self.cond:
                self.cond.wait_for(lambda: self.items or self.closed)
                if self.closed:
                    return
                got = [self.items.popleft() for _ in range(min(self.batch, len(self.items)))]
                self.active += len(got)
            event = {"Records": [{"messageId": i, "body": b, "attributes": {"ApproximateReceiveCount": str(n)}} for i, b, n in got]}
            try:
                failed = {f["itemIdentifier"] for f in self.handler(event)["batchItemFailures"]}
            except Exception:
                log.exception("hàm lỗi, trả lại cả lô")
                failed = {i for i, _, _ in got}
            with self.cond:
                for i, b, n in got:
                    if i in failed:
                        (self.dead if n >= self.max_receive else self.items).append((i, b, n + 1))
                self.active -= len(got)
                self.cond.notify_all()

    def wait_idle(self, timeout):
        """True khi hết tin chờ và tin đang chạy."""
        with self.cond:
            return self.cond.wait_for(lambda: not self.items and not self.active, timeout)

    def close(self):
        """Bỏ tin còn lại, chờ các lô đang chạy xong."""
        with self.cond:
            self.closed = True
            self.cond.notify_all()
        end = time.monotonic() + 60
        for t in self.threads:
            t.join(max(0, end - time.monotonic()))
