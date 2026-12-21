"""Khóa phân tán trên một Redis + fencing token ở MongoDB (đề tài §6.14.1).

Khóa chỉ để tránh làm trùng; tính đúng do MongoDB giữ: mọi lần ghi được bảo vệ mang `fence`
và chỉ được nhận khi lớn hơn `last_fence` đã ghi. Không dùng Redlock.
"""
import secrets

# SET NX PX rồi INCR fence trong một lượt gọi; không lấy được thì trả nil
ACQUIRE = """
if redis.call('SET', KEYS[1], ARGV[1], 'NX', 'PX', ARGV[2]) then
  return redis.call('INCR', KEYS[2])
end
return false
"""
# Chỉ xóa / gia hạn khi khóa vẫn là của mình (so token)
RELEASE = "if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) end return 0"
EXTEND = "if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('PEXPIRE', KEYS[1], ARGV[2]) end return 0"


class Lock:
    def __init__(self, r, name, ttl_ms):
        self.r, self.name, self.ttl_ms = r, name, int(ttl_ms)
        self.key, self.fence_key = f"lock:{name}", f"fence:{name}"
        self.token, self.fence = None, None

    def acquire(self):
        token = secrets.token_hex(16)
        f = self.r.eval(ACQUIRE, 2, self.key, self.fence_key, token, self.ttl_ms)
        if f is None:
            return None
        self.token, self.fence = token, int(f)
        return self.fence

    def release(self):
        return bool(self.token) and self.r.eval(RELEASE, 1, self.key, self.token) == 1

    def extend(self, ttl_ms=None):
        return bool(self.token) and self.r.eval(EXTEND, 1, self.key, self.token, int(ttl_ms or self.ttl_ms)) == 1


def fenced_update(coll, _id, fence, fields):
    """Ghi có điều kiện fence; trả False khi một tiến trình giữ khóa mới hơn đã ghi trước (mình đã mất khóa)."""
    res = coll.update_one({"_id": _id, "$or": [{"last_fence": {"$lt": fence}}, {"last_fence": {"$exists": False}}]},
                          {"$set": dict(fields, last_fence=fence)})
    return res.modified_count == 1
