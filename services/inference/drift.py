"""Phát hiện drift trên luồng suy luận (đề tài §6.15.1): đếm histogram QC theo đơn vị trong Redis, so PSI với ảnh huấn luyện.

Cùng cách tính với spark/drift/online.py (`Detector`), nhưng nhiều hàm chạy song song và SQS có thể giao trùng, nên cả bước
"đã đếm ảnh này chưa → cộng → đủ cửa sổ thì tính PSI" nằm trong một script Lua, Redis chạy trọn vẹn từng lần.

- Mỗi ảnh đếm một lần trong SEEN_TTL dù giao lại hay chạy lại bằng mô hình khác; QC không phụ thuộc mô hình.
- Trạng thái báo giữ tới khi cửa sổ kế tiếp đóng. Mỗi mốc có key riêng: đổi mốc thì đếm lại từ đầu, và hai phiên bản hàm chạy
  xen nhau lúc deploy không xóa số đếm của nhau.
- Mỗi cửa sổ đóng xong ghi thêm một dòng lịch sử cho trang Drift (live.drift đọc), giữ HISTORY dòng gần nhất.
- Trạng thái báo khác lần báo gần nhất (`told`) thì ghi log và gọi `publish`. Một hàm giành quyền gửi trong RETRY giây và ghi `trying`; gửi xong mới
  ghi `told`, xóa `trying`. Còn `trying` là chưa chắc người nhận biết gì, nên luôn gửi lại trạng thái hiện tại: Redis trả lời chậm, hàm chết giữa
  chừng hay SNS lỗi thì ảnh đến sau RETRY giây gửi lại. Đổi lại, có thể có thông báo trùng, hoặc báo hết cho một lần báo chưa từng tới.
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
RETRY = 300
NAMES = {"brightness": "độ sáng", "blur_lapvar": "độ nét", RESOLUTION: "cỡ ảnh"}

# KEYS: trạng thái, đánh dấu ảnh, lịch sử cửa sổ, key trạng thái đang dùng của đơn vị.
# ARGV: mốc (JSON), ô của ảnh {đặc trưng: ô} (JSON), SEEN_TTL, STATE_TTL, giờ (giây), HISTORY, RETRY
LUA = """
local cfg, bins = cjson.decode(ARGV[1]), cjson.decode(ARGV[2])
local function alert() return cjson.decode(redis.call('HGET', KEYS[1], 'alert') or '{}') end
local function same(a, b)
  for f in pairs(a) do if not b[f] then return false end end
  for f in pairs(b) do if not a[f] then return false end end
  return true
end
local function reply()
  local on, told = alert(), cjson.decode(redis.call('HGET', KEYS[1], 'told') or '{}')
  local trying = redis.call('HGET', KEYS[1], 'trying')
  local tell = (trying or not same(on, told)) and tonumber(ARGV[5]) >= tonumber(redis.call('HGET', KEYS[1], 'hold') or '0')
  if tell then
    if trying and not same(on, cjson.decode(trying)) then told = cjson.decode(trying) end
    redis.call('HSET', KEYS[1], 'hold', ARGV[5] + ARGV[7], 'trying', cjson.encode(on))
  end
  return cjson.encode({alert = on, told = told, tell = tell and true or false, psi = cjson.decode(redis.call('HGET', KEYS[1], 'psi') or '{}')})
end
if not redis.call('SET', KEYS[2], '1', 'NX', 'EX', ARGV[3]) then return reply() end
for f, b in pairs(bins) do redis.call('HINCRBY', KEYS[1], 'c:' .. f .. ':' .. b, 1) end
local n = redis.call('HINCRBY', KEYS[1], 'n', 1)
if n == 1 then redis.call('HSET', KEYS[1], 'from', ARGV[5], 'cfg', ARGV[1]) end
redis.call('HSET', KEYS[1], 'last', ARGV[5])
redis.call('EXPIRE', KEYS[1], ARGV[4])
redis.call('EXPIRE', KEYS[3], ARGV[4])
redis.call('SET', KEYS[4], KEYS[1], 'EX', ARGV[4])
if n < cfg.window then return reply() end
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
if not same(on, alert()) then redis.call('HDEL', KEYS[1], 'hold') end
redis.call('HSET', KEYS[1], 'n', 0, 'alert', cjson.encode(on), 'psi', cjson.encode(psi))
redis.call('HINCRBY', KEYS[1], 'windows', 1)
redis.call('LPUSH', KEYS[3], cjson.encode({from = tonumber(redis.call('HGET', KEYS[1], 'from')), to = tonumber(ARGV[5]), psi = psi, alert = on, counts = counts}))
redis.call('LTRIM', KEYS[3], 0, ARGV[6] - 1)
redis.call('EXPIRE', KEYS[3], ARGV[4])
return reply()
"""
# trạng thái đã hết hạn thì không tạo lại key: key mới sẽ không có hạn
TOLD = "if redis.call('EXISTS', KEYS[1]) == 1 then redis.call('HSET', KEYS[1], 'told', ARGV[1]) redis.call('HDEL', KEYS[1], 'trying') end return 1"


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
                                [cfg, json.dumps(bins), SEEN_TTL, STATE_TTL, int(time.time()), HISTORY, RETRY])
        if out is None:
            return None
        out = json.loads(out)
        if out["tell"]:
            log.warning(json.dumps({"drift": "alert" if out["alert"] else "clear", "org_id": org, "features": sorted(out["alert"]), "psi": out["psi"]}))
            try:                                                   # ảnh đã được đếm: ném lỗi ra thì dự đoán này mất cờ
                if self.publish:
                    self.publish(*notice(org, json.loads(cfg), out))
                if self.cache.script(TOLD, [key], [json.dumps(out["alert"])]) is None:
                    log.warning("Redis chưa ghi được là đã báo drift của %s, có thể gửi trùng sau %d giây", org, RETRY)
            except Exception:
                log.exception("không gửi được thông báo drift của %s, sẽ thử lại sau %d giây", org, RETRY)
        return sorted(out["alert"])


def notice(org, cfg, out):
    """→ (tiêu đề, nội dung). Chỉ có đơn vị, đặc trưng và PSI; không có mã ảnh hay thông tin bệnh nhân. Tiêu đề của SNS phải là ASCII."""
    on, told, psi, limit = set(out["alert"]), set(out["told"]), out["psi"], {f: x["threshold"] for f, x in cfg["features"].items()}
    told = set() if told == on else told                           # gửi lại vì lần trước không chắc đã tới
    show = lambda fs: [f"- {NAMES[f]}: PSI {psi[f]:.2f}, ngưỡng {limit[f]:.2f}" for f in sorted(fs)]
    ended = [f"Đã hết báo: {', '.join(NAMES[f] for f in sorted(told - on))}."] if told - on else []
    if on:
        text = [f"Ảnh từ {org} khác ảnh huấn luyện ở ít nhất {cfg['consecutive']} cửa sổ {cfg['window']} ảnh liên tiếp:", *show(on), *ended,
                "Dự đoán mới của đơn vị này được gắn cờ drift. Kiểm tra máy chụp và cách chụp, xem chi tiết ở trang Drift."]
    else:
        text = [*ended, f"Dự đoán mới của {org} không còn cờ drift."]
        over = [f for f, v in psi.items() if v > limit[f]]
        if over:
            text += ["Cửa sổ gần nhất vẫn có đặc trưng khác vượt ngưỡng; nếu cửa sổ sau cũng vượt thì sẽ báo lại:", *show(over)]
    return f"[ROP] Drift {'changed' if on and told else 'alert' if on else 'cleared'}: {org}", "\n".join(text)
