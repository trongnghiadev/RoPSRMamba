"""Phát hiện drift trên luồng suy luận (đề tài §6.15.1): đếm histogram QC theo đơn vị trong Redis, so PSI với ảnh huấn luyện.

Cùng cách tính với spark/drift/online.py (`Detector`), nhưng nhiều hàm chạy song song và SQS có thể giao trùng, nên cả bước
"đã đếm ảnh này chưa → cộng → đủ cửa sổ thì tính PSI" nằm trong một script Lua, Redis chạy trọn vẹn từng lần.

- Mỗi ảnh đếm một lần trong SEEN_TTL dù giao lại hay chạy lại bằng mô hình khác; QC không phụ thuộc mô hình.
- Trạng thái báo giữ tới khi cửa sổ kế tiếp đóng. Mỗi mốc có key riêng: đổi mốc thì đếm lại từ đầu, và hai phiên bản hàm chạy
  xen nhau lúc deploy không xóa số đếm của nhau.
- Mỗi cửa sổ đóng xong ghi thêm một dòng lịch sử cho trang Drift (live.drift đọc), giữ HISTORY dòng gần nhất.
- Đổi trạng thái báo thì ghi log và gọi `publish` một lần: chỉ ảnh đóng cửa sổ mới thấy thay đổi. Gửi lỗi thì chỉ ghi log, không gửi lại.
- Redis lỗi hoặc đơn vị chưa có mốc: trả None. Lỗi khác thì ném ra, worker.py ghi log và dự đoán vẫn chạy.
"""
import hashlib
import json
import logging
import time

from services.inference import live
from spark.drift.online import RESOLUTION, bin_of, resolution
from spark.qc.measure import QC_VERSION

log = logging.getLogger("inference")
SEEN_TTL = 7 * 86400
STATE_TTL = 30 * 86400           # đơn vị ngừng gửi ảnh lâu thì bỏ cửa sổ dở và lịch sử
HISTORY = 60
NAMES = {"brightness": "độ sáng", "blur_lapvar": "độ nét", RESOLUTION: "cỡ ảnh"}

# KEYS: trạng thái, đánh dấu ảnh, lịch sử cửa sổ, key trạng thái đang dùng của đơn vị.
# ARGV: mốc (JSON), ô của ảnh {đặc trưng: ô} (JSON), SEEN_TTL, STATE_TTL, giờ (giây), HISTORY
LUA = """
local cfg, bins = cjson.decode(ARGV[1]), cjson.decode(ARGV[2])
local function alert() return cjson.decode(redis.call('HGET', KEYS[1], 'alert') or '{}') end
if not redis.call('SET', KEYS[2], '1', 'NX', 'EX', ARGV[3]) then
  return cjson.encode({counted = false, closed = false, alert = alert()})
end
for f, b in pairs(bins) do redis.call('HINCRBY', KEYS[1], 'c:' .. f .. ':' .. b, 1) end
local n = redis.call('HINCRBY', KEYS[1], 'n', 1)
if n == 1 then redis.call('HSET', KEYS[1], 'from', ARGV[5], 'cfg', ARGV[1]) end
redis.call('HSET', KEYS[1], 'last', ARGV[5])
redis.call('EXPIRE', KEYS[1], ARGV[4])
redis.call('EXPIRE', KEYS[3], ARGV[4])
redis.call('SET', KEYS[4], KEYS[1], 'EX', ARGV[4])
if n < cfg.window then
  return cjson.encode({counted = true, closed = false, alert = alert()})
end
local psi, on, counts = {}, {}, {}
for f, x in pairs(cfg.features) do
  local k, cur, total, ref = #x.counts, {}, 0, 0
  for i = 1, k do
    local key = 'c:' .. f .. ':' .. (i - 1)
    cur[i] = tonumber(redis.call('HGET', KEYS[1], key) or '0')
    redis.call('HDEL', KEYS[1], key)
    total, ref = total + cur[i], ref + x.counts[i]
  end
  counts[f] = cur
  local streak = 0
  if 2 * total >= cfg.window then
    local s = 0
    for i = 1, k do
      local a, b = (x.counts[i] + 0.5) / (ref + 0.5 * k), (cur[i] + 0.5) / (total + 0.5 * k)
      s = s + (b - a) * math.log(b / a)
    end
    psi[f] = s
    if s > x.threshold then streak = tonumber(redis.call('HGET', KEYS[1], 's:' .. f) or '0') + 1 end
  end
  redis.call('HSET', KEYS[1], 's:' .. f, streak)
  if streak >= cfg.consecutive then on[f] = true end
end
local before = alert()
redis.call('HSET', KEYS[1], 'n', 0, 'alert', cjson.encode(on), 'psi', cjson.encode(psi))
redis.call('HINCRBY', KEYS[1], 'windows', 1)
redis.call('LPUSH', KEYS[3], cjson.encode({from = tonumber(redis.call('HGET', KEYS[1], 'from')), to = tonumber(ARGV[5]), psi = psi, alert = on, counts = counts}))
redis.call('LTRIM', KEYS[3], 0, ARGV[6] - 1)
redis.call('EXPIRE', KEYS[3], ARGV[4])
return cjson.encode({counted = true, closed = true, alert = on, before = before, psi = psi})
"""


class Monitor:
    """baseline: {"qc_version", "window", "consecutive", "orgs": {đơn vị: {"reference", "thresholds"}}}, do
    `experiments.e14_online_drift export` ghi. `cache`: services.api.app.cache.Cache. `publish(tiêu đề, nội dung)`: nơi nhận thông báo."""

    def __init__(self, cache, baseline, publish=None):
        if baseline["qc_version"] != QC_VERSION:
            raise ValueError(f"mốc drift đo bằng {baseline['qc_version']}, hàm này đo bằng {QC_VERSION}")
        self.cache, self.publish, self.orgs = cache, publish, {}
        for org, o in baseline["orgs"].items():
            cfg = {"window": baseline["window"], "consecutive": baseline["consecutive"],
                   "features": {f: {**o["reference"][f], "threshold": t} for f, t in o["thresholds"].items()}}
            for f in o["thresholds"]:
                r = o["reference"][f]
                if len(r["counts"]) != (len(r["names"]) if "names" in r else len(r["edges"]) + 1):
                    raise ValueError(f"mốc drift {org}/{f}: số ô không khớp")
            key = hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()[:12]
            self.orgs[org] = o["reference"], list(o["thresholds"]), json.dumps(cfg), f"drift:{{{org}}}:{key}"

    def observe(self, org, image_id, qc):
        """Đếm một ảnh, trả danh sách đặc trưng đang báo của đơn vị (rỗng là bình thường), None là không theo dõi được."""
        if org not in self.orgs or not qc:
            return None
        ref, features, cfg, key = self.orgs[org]
        row = {**qc, RESOLUTION: resolution(qc["width"], qc["height"])}
        bins = {f: bin_of(ref, f, row[f]) for f in features}
        out = self.cache.script(LUA, [key, f"{key}:seen:{image_id}", f"{key}:windows", live.drift_key(org)],
                                [cfg, json.dumps(bins), SEEN_TTL, STATE_TTL, int(time.time()), HISTORY])
        if out is None:
            return None
        out = json.loads(out)
        if out["closed"] and set(out["alert"]) != set(out["before"]):
            log.warning(json.dumps({"drift": "alert" if out["alert"] else "clear", "org_id": org, "features": sorted(out["alert"]), "psi": out["psi"]}))
            self.notify(org, cfg, out)
        return sorted(out["alert"])

    def notify(self, org, cfg, out):
        """Chỉ có đơn vị, đặc trưng và PSI; không có mã ảnh hay thông tin bệnh nhân."""
        if self.publish is None:
            return
        cfg = json.loads(cfg)
        lines = [f"- {NAMES.get(f, f)}: PSI {out['psi'][f]:.2f}, ngưỡng {cfg['features'][f]['threshold']:.2f}" for f in sorted(out["alert"])]
        if lines:
            text = [f"Ảnh từ {org} khác ảnh huấn luyện ở {cfg['consecutive']} cửa sổ {cfg['window']} ảnh liên tiếp:", *lines,
                    "Dự đoán mới của đơn vị này được gắn cờ drift. Kiểm tra máy chụp và cách chụp, xem chi tiết ở trang Drift."]
        else:
            text = [f"Cửa sổ {cfg['window']} ảnh gần nhất của {org} không còn vượt ngưỡng ở nhiều cửa sổ liên tiếp. Dự đoán mới không còn cờ drift."]
        try:
            self.publish(f"[ROP] Drift {'alert' if lines else 'cleared'}: {org}", "\n".join(text))
        except Exception:                                          # ảnh đã được đếm: ném lỗi ra thì dự đoán này mất cờ
            log.exception("không gửi được thông báo drift của %s", org)
