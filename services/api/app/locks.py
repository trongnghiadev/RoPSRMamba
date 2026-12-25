"""Khóa phân tán trên một Redis + fencing token ở MongoDB (đề tài §6.14.1).

Khóa chỉ để tránh làm trùng; tính đúng do MongoDB giữ: mọi lần ghi được bảo vệ mang `fence`
và chỉ được nhận khi lớn hơn `last_fence` đã ghi. Không dùng Redlock.
"""
import secrets

# SET NX PX rồi INCR fence trong một lượt gọi; không lấy được thì trả nil.
# ARGV[3] là fence lớn nhất MongoDB đã nhận: Redis mất dữ liệu thì đếm tiếp từ đó, không đếm lại từ 1
ACQUIRE = """
if redis.call('SET', KEYS[1], ARGV[1], 'NX', 'PX', ARGV[2]) then
  local f = redis.call('INCR', KEYS[2])
  if f <= tonumber(ARGV[3]) then
    f = tonumber(ARGV[3]) + 1
    redis.call('SET', KEYS[2], f)
  end
  return f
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

    def acquire(self, last_fence=0):
        """`last_fence`: giá trị đang ghi ở document được bảo vệ. Không truyền thì sau khi Redis mất dữ liệu, mọi lần ghi bị từ chối
        cho tới khi bộ đếm vượt lại số cũ. Chỉ giúp chạy tiếp được: số cấp trước đó mà chưa ghi có thể lớn hơn số mới, nên khi ghi phải
        truyền `read_fence`."""
        token = secrets.token_hex(16)
        f = self.r.eval(ACQUIRE, 2, self.key, self.fence_key, token, self.ttl_ms, int(last_fence or 0))
        if f is None:
            return None
        self.token, self.fence = token, int(f)
        return self.fence

    def release(self):
        return bool(self.token) and self.r.eval(RELEASE, 1, self.key, self.token) == 1

    def extend(self, ttl_ms=None):
        return bool(self.token) and self.r.eval(EXTEND, 1, self.key, self.token, int(ttl_ms or self.ttl_ms)) == 1


def fenced_update(coll, _id, fence, fields, read_fence=None):
    """Ghi có điều kiện fence; trả False khi một tiến trình giữ khóa mới hơn đã ghi trước (mình đã mất khóa).

    `read_fence`: `last_fence` đã đọc sau khi lấy khóa, trước khi làm (0 nếu chưa có). Nên luôn truyền. Chỉ so lớn hơn thì người giữ khóa cũ
    vẫn ghi được khi người mới đã đọc mà chưa ghi, và cả hai lần ghi đều được nhận."""
    unset = {"last_fence": {"$exists": False}}
    if read_fence is None:
        cond = {"$or": [{"last_fence": {"$lt": fence}}, unset]}
    elif fence <= read_fence:
        return False
    else:
        cond = {"last_fence": read_fence} if read_fence else {"$or": [{"last_fence": 0}, unset]}
    return coll.update_one({"_id": _id, **cond}, {"$set": dict(fields, last_fence=fence)}).modified_count == 1
