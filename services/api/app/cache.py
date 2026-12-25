"""Redis chỉ là cache (đề tài §6.14): mọi lỗi kết nối coi như cache trượt, API đọc thẳng MongoDB."""
import json
import time
from contextlib import contextmanager

import redis

from services.api.app.locks import Lock


class Cache:
    """`down_for_s`: sau một lỗi Redis, bỏ qua Redis trong khoảng này (ngắt mạch) để mỗi request
    không phải chờ hết thời gian kết nối khi Redis chết."""

    def __init__(self, url, timeout=0.2, down_for_s=5.0):
        self.r = (redis.Redis.from_url(url, socket_connect_timeout=timeout, socket_timeout=timeout, decode_responses=True)
                  if url else None)
        self.errors, self.down_for_s, self.down_until = 0, down_for_s, 0.0
        self.pending = set()                       # key phải xóa mà Redis đang lỗi: xóa trước lần đọc kế tiếp

    @property
    def usable(self):
        return self.r is not None and time.monotonic() >= self.down_until

    def _failed(self, took=0.0):
        # lỗi chậm (vd. tra DNS của host đã tắt mất vài giây, timeout kết nối không tính phần này) → nghỉ lâu hơn
        self.errors += 1
        self.down_until = time.monotonic() + max(self.down_for_s, 3 * took)

    def _do(self, fn, default=None):
        if not self.usable:
            return default
        t = time.monotonic()
        try:
            if self.pending:
                late = tuple(self.pending)
                self.r.delete(*late)
                self.pending.difference_update(late)
            return fn(self.r)
        except redis.RedisError:
            self._failed(time.monotonic() - t)
            return default

    def get_json(self, key):
        v = self._do(lambda r: r.get(key))
        return json.loads(v) if v else None

    def set_json(self, key, value, ttl):
        self._do(lambda r: r.set(key, json.dumps(value), ex=ttl))

    def delete(self, *keys):
        """Redis đang lỗi thì ghi nhớ để xóa sau, nên tiến trình này không đọc lại giá trị cũ. Tiến trình khác vẫn có thể đọc tới khi key hết hạn."""
        if self.r is not None and self._do(lambda r: r.delete(*keys)) is None:
            self.pending.update(keys)

    def version(self, key):
        return int(self._do(lambda r: r.get(key)) or 0)

    def bump(self, key):
        self._do(lambda r: r.incr(key))

    def script(self, lua, keys, args):
        """Chạy một script Lua (trọn vẹn, không xen lệnh khác). None khi Redis lỗi hoặc không có; script hỏng thì ném lỗi, không ngắt
        mạch, vì các lệnh khác vẫn chạy được."""
        def f(r):
            try:
                return r.register_script(lua)(keys=keys, args=args), None
            except redis.ResponseError as e:
                return None, e
        out, err = self._do(f, (None, None))
        if err:
            raise err
        return out

    def allow(self, user_id, route, limit):
        """Rate limit INCR + EXPIRE theo người dùng, route, phút. Redis lỗi → cho qua (không chặn người dùng thật)."""
        key = f"rl:{user_id}:{route}:{int(time.time() // 60)}"

        def f(r):
            p = r.pipeline(transaction=False)      # một lượt gửi, không cần MULTI/EXEC: hai lệnh thay vì bốn
            p.incr(key)
            p.expire(key, 60)
            return p.execute()[0]
        n = self._do(f)
        return n is None or n <= limit

    @contextmanager
    def lock(self, name, ttl_ms):
        """Trả False khi tiến trình khác đang giữ khóa. Redis lỗi thì cho qua: việc được bảo vệ phải tự đúng nhờ MongoDB."""
        lk = Lock(self.r, name, ttl_ms) if self.usable else None
        got = self._do(lambda r: lk.acquire() is not None) if lk else None
        try:
            yield got is not False
        finally:
            if got:
                self._do(lambda r: lk.release())

    def get_or_fill(self, key, ttl, fill, lock_ttl_ms=30000, wait_s=2.0):
        """Cache-aside có single-flight: khi trượt chỉ một tiến trình giữ `lock:fill:{key}` nạp lại,
        các tiến trình khác đợi ngắn; đợi quá `wait_s` thì tự tính (chấp nhận làm trùng, không trả sai)."""
        v = self.get_json(key)
        if v is not None:
            return v, "hit"
        lock = Lock(self.r, f"fill:{key}", lock_ttl_ms) if self.usable else None
        try:
            got = lock.acquire() if lock else None
        except redis.RedisError:
            self._failed()
            lock, got = None, None
        if lock is None:
            return json.loads(json.dumps(fill(), default=str)), "no_cache"
        if got is not None:
            try:
                v = self.get_json(key)                 # người trước vừa nạp xong rồi nhả khóa, sau lần đọc trượt ở trên
                if v is not None:
                    return v, "waited"
                val = json.loads(json.dumps(fill(), default=str))
                self.set_json(key, val, ttl)
                return val, "fill"
            finally:
                try:
                    lock.release()
                except redis.RedisError:
                    self._failed()
        end = time.monotonic() + wait_s
        while time.monotonic() < end:
            time.sleep(0.05)
            v = self.get_json(key)
            if v is not None:
                return v, "waited"
        return json.loads(json.dumps(fill(), default=str)), "timeout"
