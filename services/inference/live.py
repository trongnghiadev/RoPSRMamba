"""Bộ đếm trực tiếp theo đơn vị và phút trong Redis (đề tài §6.15.1), cho dashboard đọc mỗi vài giây mà không quét MongoDB.

API cộng `queued` khi gửi yêu cầu, hàm suy luận cộng phần còn lại khi ghi xong kết quả vào job; hủy job thì cộng `dropped`. Mỗi lần ghi hay đọc là một script,
tức một lượt gọi Redis. Chỉ để theo dõi: Redis lỗi thì mất số đếm, dự đoán vẫn chạy; số chính xác nằm ở MongoDB.
"""
import bisect
import json
import logging
import os
import time
from datetime import timezone

log = logging.getLogger("inference")
TTL = 7200
WINDOW = 60                       # số phút đọc lại để tính số ảnh đang chờ
EDGES = (0.5, 1, 2, 3, 5, 8, 13, 21, 34, 55, 90, 150, 300, 600)      # giây, cận trên của ô độ trễ; ô cuối là lâu hơn
USD_PER_GB_S = 0.0000166667       # Lambda x86, chưa trừ hạn mức miễn phí, chưa gồm phí mỗi request và thời gian khởi động
FIELDS = ("queued", "done", "failed", "rop", "low_confidence", "drift")

ADD = """
for i = 2, #ARGV, 2 do redis.call('HINCRBY', KEYS[1], ARGV[i], ARGV[i + 1]) end
redis.call('EXPIRE', KEYS[1], ARGV[1])
return 1
"""
READ = "local out = {} for i, k in ipairs(KEYS) do out[i] = redis.call('HGETALL', k) end return out"
# Hai key sau suy ra từ giá trị của KEYS[1], cùng hash tag {đơn vị}. Trả danh sách rỗng khi chưa có gì, để khác với Redis lỗi.
DRIFT = """
local k = redis.call('GET', KEYS[1])
if not k or redis.call('EXISTS', k) == 0 then return {} end
return {redis.call('HGETALL', k), redis.call('LRANGE', k .. ':windows', 0, -1)}
"""


def key(org, minute):
    return f"live:{{{org}}}:{minute}"


def add(cache, org, counts, now=None):
    """Không bao giờ ném lỗi: theo dõi hỏng không được chặn dự đoán."""
    try:
        cache.script(ADD, [key(org, int((now or time.time()) // 60))], [TTL, *(x for kv in counts.items() if kv[1] for x in kv)])
    except Exception:
        log.exception("không ghi được bộ đếm trực tiếp của %s", org)


def done(cache, org, error, pred=None, flags=(), created_at=None, busy_s=0.0, now=None, watched=False):
    """Một ảnh vừa có kết quả. `created_at`: lúc tạo job (UTC); `busy_s`: thời gian hàm xử lý ảnh này;
    `watched`: đơn vị này có được theo dõi drift không. Như `add`, không ném lỗi."""
    try:
        now = now or time.time()
        add(cache, org, _counts(error, pred, flags, created_at, busy_s, now, watched), now)
    except Exception:
        log.exception("không ghi được bộ đếm trực tiếp của %s", org)


def _counts(error, pred, flags, created_at, busy_s, now, watched):
    memory_mb = int(os.environ.get("AWS_LAMBDA_FUNCTION_MEMORY_SIZE", "3008"))
    counts = {"gb_ms": round(busy_s * 1000 * memory_mb / 1024)}
    if error:
        counts["failed"] = 1
    else:
        counts.update({"done": 1, "rop": int(pred == "rop"), "low_confidence": int(bool(flags)), "drift": int("drift" in flags), "watched": int(watched)})
        if created_at:
            counts[f"l{bisect.bisect_left(EDGES, now - created_at.replace(tzinfo=timezone.utc).timestamp())}"] = 1
    return counts


def quantile(hist, q):
    """Cận trên của ô chứa phân vị q; None khi chưa có ảnh hoặc rơi vào ô cuối."""
    left = q * sum(hist)
    for n, edge in zip(hist, EDGES):
        left -= n
        if n and left <= 0:
            return edge
    return None


def read(cache, org, minutes, now=None):
    """Số đếm `minutes` phút gần nhất, phút cũ trước. None khi Redis không đọc được."""
    last = int((now or time.time()) // 60)
    span = range(last - WINDOW + 1, last + 1)
    raw = cache.script(READ, [key(org, m) for m in span], [])
    if raw is None:
        return None
    rows = [{k: int(v) for k, v in zip(r[::2], r[1::2])} for r in raw]
    waiting = sum(r.get("queued", 0) - r.get("done", 0) - r.get("failed", 0) - r.get("dropped", 0) for r in rows)
    seen = [r for r in rows if r.get("done")]
    shown = rows[-minutes:]
    hist = [sum(r.get(f"l{i}", 0) for r in shown) for i in range(len(EDGES) + 1)]
    return {
        "minutes": [{"minute": m * 60, **{f: r.get(f, 0) for f in FIELDS}} for m, r in zip(span[-minutes:], shown)],
        "total": {f: sum(r.get(f, 0) for r in shown) for f in FIELDS},
        "waiting": max(waiting, 0),               # ước tính: job cũ hơn một giờ không còn trong bộ đếm
        "latency_s": {"p50": quantile(hist, 0.5), "p95": quantile(hist, 0.95), "over_max": hist[-1]},
        "drift_now": bool(seen and seen[-1].get("drift")),       # phút gần nhất có dự đoán
        "drift_watched": bool(seen and seen[-1].get("watched")),  # sai thì "không có cảnh báo" không có nghĩa là không lệch
        "cost_usd_estimate": round(sum(r.get("gb_ms", 0) for r in shown) / 1000 * USD_PER_GB_S, 6),
    }


def drift_key(org):
    """Key trỏ tới trạng thái drift đang dùng của đơn vị (mỗi mốc so sánh có trạng thái riêng, xem drift.py)."""
    return f"drift:{{{org}}}:current"


def drift(cache, org):
    """Trạng thái và các cửa sổ drift đã đóng, cũ trước. None khi Redis không đọc được; `watched` sai khi chưa có số liệu
    so sánh: đơn vị chưa có mốc, 30 ngày qua không có ảnh nào được so, hoặc Redis vừa mất dữ liệu."""
    raw = cache.script(DRIFT, [drift_key(org)], [])
    if raw is None:
        return None
    if not raw:
        return {"watched": False}
    state = dict(zip(raw[0][::2], raw[0][1::2]))
    cfg = json.loads(state["cfg"])
    n = int(state["n"])
    return {
        "watched": True, "window": cfg["window"], "consecutive": cfg["consecutive"],
        "images": n, "since": int(state["from"]) if n else None, "last": int(state["last"]),       # cửa sổ đang gom
        "closed": int(state.get("windows", 0)), "alert": sorted(json.loads(state.get("alert", "{}"))),
        "features": {f: {k: x[k] for k in ("counts", "threshold", "edges", "names") if k in x} for f, x in cfg["features"].items()},
        "windows": [{**w, "psi": {f: w["psi"].get(f) for f in cfg["features"]}, "alert": sorted(w["alert"])} for w in map(json.loads, reversed(raw[1]))],
    }
