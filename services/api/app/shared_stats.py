"""Thống kê chung giữa các đơn vị có bảo vệ riêng tư (đề tài §6.15.3). Minh họa kỹ thuật, không phải tuyên bố đạt chuẩn pháp lý.

- Đơn vị được bảo vệ là **một bệnh nhân**: mỗi bệnh nhân góp vào nhiều nhất một ô của mỗi bảng, nên thêm hay bớt một người chỉ đổi một
  số đếm đi 1. Bệnh nhân không có mã thì không giới hạn được phần góp, nên không được tính.
- Danh sách ô cố định trong mã, không lấy từ dữ liệu: ô không có ai cũng có nhiễu và cũng nằm trong kết quả.
- Nhiễu Laplace trên số nguyên của OpenDP. Ô nhỏ bị ẩn theo **số đã có nhiễu**: ẩn theo số thật thì chính việc ẩn hay hiện làm lộ dữ liệu.
  Ngưỡng ẩn đặt cao hơn `K_MIN` để ô thật sự dưới `K_MIN` bệnh nhân chỉ lọt ra với xác suất tối đa `LEAK`.
- Mỗi bảng chỉ sinh nhiễu **một lần mỗi tháng** và dùng chung cho mọi người (`privacy_releases`), ε do hệ thống đặt. Hỏi lại, hay nhiều người
  gộp kết quả, đều nhận cùng một bản nên không lấy trung bình để khử nhiễu được.
- Ngân sách trừ trước khi tính, bằng một lệnh cập nhật có điều kiện trên `privacy_ledger`; khóa Redis chỉ để khỏi làm trùng.
"""
import hashlib
import math
from datetime import datetime, timezone

from pymongo.errors import DuplicateKeyError

from services.api.app.registry import Refused

VERSION = "ss-0.1"                # đổi cách tính thì tăng: bản cũ và bản mới là hai lần công bố, tốn ε của cả hai
BUDGET = 2.0                      # ε mỗi người mỗi tháng
K_MIN, LEAK = 5, 0.01
MIN_ORGS = 3                      # số đơn vị đồng ý; không bảo đảm ô nào cũng có người của nhiều đơn vị (xem README)
YEARS = range(2000, 2101)
UNKNOWN = "không rõ"

GA = ((28, "<28"), (32, "28–31"), (37, "32–36"), (math.inf, "≥37"))
BW = ((1000, "<1000"), (1500, "1000–1499"), (2500, "1500–2499"), (math.inf, "≥2500"))
DEVICES = ("Clarity RetCam 3", "Phoenix ICON", "Natus RetCam Envision", "Forus 3nethra Neo", "RetCam", UNKNOWN)
STAGES = ("không ROP", "1", "2", "3", "4", "5", "ROP, không rõ giai đoạn")


def group(edges, x):
    return UNKNOWN if x is None or x != x else next(name for top, name in edges if x < top)


def names(edges):
    return [n for _, n in edges] + [UNKNOWN]


# mẫu → ε, các chiều của ô, các số đếm trong một ô. ε chọn theo E17 (experiments/README.md)
TEMPLATES = {
    "rop_rate_by_ga_bw": {"epsilon": 0.5, "dims": {"ga_weeks": names(GA), "birth_weight_g": names(BW)}, "parts": ("rop", "no_rop"), "year": False,
                          "title": "Tỉ lệ bệnh nhân từng có ROP theo tuổi thai và cân nặng lúc sinh"},
    "stage_by_device": {"epsilon": 0.3, "dims": {"device": list(DEVICES), "stage": list(STAGES)}, "parts": ("patients",), "year": False,
                        "title": "Số bệnh nhân theo giai đoạn nặng nhất và máy chụp ảnh đó"},
    "cases_by_month": {"epsilon": 0.5, "dims": {"month": [str(m) for m in range(1, 13)]}, "parts": ("patients",), "year": True,
                       "note": "Ngày khám của Ostrava, Shenzhen và FARFUM là giả lập; chỉ ROP-VL có ngày thật.",
                       "title": "Số bệnh nhân đến khám trong năm, theo tháng của lượt khám đầu tiên trong năm đó"},
}


def patients(db, orgs):
    """Một dòng mỗi bệnh nhân của các đơn vị này. Kết luận ROP lấy từ nhãn của từng ảnh, không lấy `cases.has_rop`: cờ đó ghi `false` cả cho
    ca không có nhãn ROP (FARFUM, ca đã điều trị)."""
    out = {}
    for c in db.cases.find({"org_id": {"$in": orgs}, "patient_key": {"$ne": None}},
                           {"patient_key": 1, "ga_weeks": 1, "birth_weight_g": 1, "exam_date": 1}).sort("_id", 1):
        p = out.setdefault(c["patient_key"], {"ga": None, "bw": None, "exams": [], "rop": None, "worst": (-1, "")})
        p["ga"], p["bw"] = (v if v is not None else c.get(f) for v, f in ((p["ga"], "ga_weeks"), (p["bw"], "birth_weight_g")))
        if c.get("exam_date"):
            p["exams"].append(c["exam_date"])
    for i in db.images.find({"org_id": {"$in": orgs}, "status": "ingested", "patient_key": {"$in": list(out)}},
                            {"patient_key": 1, "device": 1, "labels.unified.rop_binary": 1, "labels.unified.rop_stage": 1}):
        p, u = out[i["patient_key"]], i["labels"]["unified"]
        if u.get("rop_binary") is None:
            continue
        p["rop"] = max(p["rop"] or 0, u["rop_binary"])
        # ảnh nặng nhất; hòa thì theo tên máy, để không phụ thuộc thứ tự đọc
        p["worst"] = max(p["worst"], ((u.get("rop_stage") or 0) + u["rop_binary"] * 0.5, i.get("device") or UNKNOWN))
    return list(out.values())


def cell_of(template, p, year=None):
    """(ô, phần) mà bệnh nhân này góp 1, hoặc None nếu không góp."""
    if template == "cases_by_month":
        mine = [d for d in p["exams"] if d.year == year]
        return ((str(min(mine).month),), "patients") if mine else None
    if p["rop"] is None:
        return None
    if template == "rop_rate_by_ga_bw":
        return (group(GA, p["ga"]), group(BW, p["bw"])), "rop" if p["rop"] else "no_rop"
    level, device = p["worst"]
    stage = STAGES[0] if not p["rop"] else str(int(level)) if level >= 1 else STAGES[-1]
    return (device if device in DEVICES else UNKNOWN, stage), "patients"


def domain(template):
    cells = [()]
    for values in TEMPLATES[template]["dims"].values():
        cells = [c + (v,) for c in cells for v in values]
    return cells


def count(template, rows, year=None):
    """Số đếm thật, theo thứ tự cố định của ô và phần. Không được trả ra ngoài hay ghi lại."""
    at = {(c, p): i for i, (c, p) in enumerate((c, p) for c in domain(template) for p in TEMPLATES[template]["parts"])}
    out = [0] * len(at)
    for r in rows:
        got = cell_of(template, r, year)
        if got:
            out[at[got]] += 1
    return out


def laplace(epsilon):
    """Cơ chế nhiễu cho cả bảng: một bệnh nhân đổi tổng các số đếm nhiều nhất 1. Trả (hàm, scale)."""
    import opendp.prelude as dp
    dp.enable_features("contrib")
    scale = 1 / epsilon
    while True:
        m = dp.m.make_laplace(dp.vector_domain(dp.atom_domain(T=int)), dp.l1_distance(T=int), scale=scale)
        if m.map(1) <= epsilon:                                   # OpenDP làm tròn lên, có thể nhỉnh hơn ε một chút
            return m, scale
        scale *= 1 + 1e-12


def noise_pmf(scale, parts=1):
    """Phân bố của tổng `parts` nhiễu độc lập: {giá trị: xác suất}."""
    import numpy as np
    a, n = math.exp(-1 / scale), math.ceil(40 * scale)
    one = (1 - a) / (1 + a) * a ** np.abs(np.arange(-n, n + 1))
    p = one
    for _ in range(parts - 1):
        p = np.convolve(p, one)
    return np.arange(len(p)) - len(p) // 2, p


def threshold(scale, parts, k=K_MIN, leak=LEAK):
    """Số đã có nhiễu phải từ mức này mới hiện: ô thật chỉ có k − 1 người lọt ra với xác suất ≤ leak."""
    z, p = noise_pmf(scale, parts)
    tail = p[::-1].cumsum()[::-1]
    return max(k, int(k - 1 + z[(tail <= leak).argmax()]))


def margin(scale, parts=1, level=0.95):
    """Nửa khoảng chứa `level` lượng nhiễu của tổng `parts` số đếm."""
    z, p = noise_pmf(scale, parts)
    return next(m for m in range(len(z)) if p[abs(z) <= m].sum() >= level)


def release(template, counts, epsilon=None, k=K_MIN, noise=None):
    """Bảng đem công bố, chỉ tính từ số đã có nhiễu. `noise` để thí nghiệm dùng lại một cơ chế."""
    t = TEMPLATES[template]
    m, scale = noise or laplace(epsilon or t["epsilon"])
    noisy, parts = m(counts), t["parts"]
    low, cells = threshold(scale, len(parts), k), []
    each = margin(scale, level=math.sqrt(0.95))                   # cả hai số đếm rop, no_rop cùng nằm trong khoảng này ở 95 % số lần
    for i, c in enumerate(domain(template)):
        x = noisy[i * len(parts):(i + 1) * len(parts)]
        cell = dict(zip(t["dims"], c))
        if sum(x) < low:
            cells.append({**cell, "hidden": True})
            continue
        x = [max(0, v) for v in x]
        cell.update(hidden=False, patients=sum(x))
        if template == "rop_rate_by_ga_bw":
            cell.update(rop=x[0], rop_rate=round(x[0] / sum(x), 3), rate_margin_95=round(min(1.0, each / sum(x)), 3))
        cells.append(cell)
    return {"cells": cells, "k_min": k, "shown_from": low, "count_margin_95": margin(scale, len(parts))}


def month_of(now):
    return now.strftime("%Y-%m")


def remaining(db, user_id, now):
    d = db.privacy_ledger.find_one({"user_id": user_id, "month": month_of(now)}, {"epsilon_budget": 1, "epsilon_used": 1})
    return round(d["epsilon_budget"] - d["epsilon_used"], 6) if d else BUDGET


def charge(db, user, rid, query, now):
    """Trừ ε một lần cho mỗi bảng mỗi tháng. Trả True nếu vừa trừ, False nếu bảng này đã trả rồi."""
    who, eps = {"user_id": user.id, "month": month_of(now)}, query["epsilon"]
    try:
        db.privacy_ledger.update_one(who, {"$setOnInsert": {"_id": f"pl_{user.id}_{who['month']}", "org_id": user.org_id, "epsilon_budget": BUDGET,
                                                           "epsilon_used": 0.0, "queries": [], "simulated": False, "updated_at": now}}, upsert=True)
    except DuplicateKeyError:                                     # yêu cầu song song vừa tạo
        pass
    total = {"$round": [{"$add": ["$epsilon_used", eps]}, 6]}      # cộng số thực: 0,5 + 0,3 + 6 × 0,2 có thể nhỉnh hơn 2,0
    r = db.privacy_ledger.update_one({**who, "queries.release_id": {"$ne": rid}, "$expr": {"$lte": [total, "$epsilon_budget"]}},
                                     [{"$set": {"epsilon_used": total, "updated_at": now,
                                                "queries": {"$concatArrays": ["$queries", [{"$literal": {**query, "release_id": rid, "at": now}}]]}}}])
    if r.modified_count:
        return True
    if db.privacy_ledger.find_one({**who, "queries.release_id": rid}, {"_id": 1}):
        return False
    raise Refused(429, "privacy_budget_exhausted")


def request(db, user, template, year=None, now=None):
    """Bảng công bố của tháng này; tạo nếu chưa ai hỏi. Lỗi sau khi đã trừ ε thì gọi lại không mất thêm."""
    now = now or datetime.now(timezone.utc)
    t = TEMPLATES.get(template)
    if t is None:
        raise Refused(404, "not_found")
    if t["year"] != (year is not None) or (t["year"] and year not in YEARS):
        raise Refused(422, "year_required" if t["year"] else "year_not_allowed")
    orgs = sorted(o["_id"] for o in db.organizations.find({"share_aggregate": True, "status": "active"}, {"_id": 1}))
    if len(orgs) < MIN_ORGS:
        raise Refused(409, "not_enough_orgs")
    query = {"template": template, "epsilon": t["epsilon"], "orgs_included": orgs, "k_min": K_MIN, **({"year": year} if t["year"] else {})}
    rid = f"{template}:{year or 'all'}:{month_of(now)}:{hashlib.sha256('|'.join([VERSION, str(t['epsilon']), str(K_MIN), *orgs]).encode()).hexdigest()[:12]}"
    fresh = charge(db, user, rid, query, now)
    # ghi trước khi tính và ghi lại được: lỗi giữa chừng rồi gọi lại vẫn có đúng một dòng audit
    db.audit_logs.update_one({"_id": f"al_{user.id}_{rid}"}, {"$setOnInsert": {
        "org_id": user.org_id, "actor_id": user.id, "action": "stats.cross_org", "target": rid, "at": now,
        "after": {"epsilon": t["epsilon"], "orgs_included": orgs}}}, upsert=True)
    doc = db.privacy_releases.find_one({"_id": rid})
    if doc is None:
        table = release(template, count(template, patients(db, orgs), year))
        doc = {"_id": rid, "version": VERSION, "month": month_of(now), **query, **table, "created_at": now}
        try:
            db.privacy_releases.insert_one(doc)
        except DuplicateKeyError:                                 # người khác vừa công bố trước: bỏ bản của mình, không trả ra
            doc = db.privacy_releases.find_one({"_id": rid})
    return doc, fresh
