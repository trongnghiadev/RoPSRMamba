"""Lịch phát lại: ảnh nào của đơn vị nào được tải lên ở giây thứ mấy (đề tài §6.15.1). Thuần Python, cùng tham số thì cùng lịch.

- Thứ tự theo ngày khám trong dump (`simulated_fields` cho biết ngày nào là giả lập). Ngày khám của các bộ rải nhiều năm, phần lớn ngày
  không có ca, nên chỉ giữ thứ tự: ngày có ca thứ k của mỗi đơn vị là ngày thứ k của lịch, mọi đơn vị bắt đầu cùng lúc.
- Giờ trong ngày không có trong dữ liệu: ca được đặt vào giờ làm việc theo băm của mã ca, ảnh trong ca cách nhau 20 giây.
"""
import hashlib
import os
from dataclasses import dataclass, replace

DAY, WORK, STEP = 86400, 8 * 3600, 20
INCIDENTS = ("camera", "dark", "blur")


@dataclass(frozen=True)
class Item:
    at: float                     # giây kể từ lúc bắt đầu, đã chia hệ số tua
    org: str
    case_id: str
    source: str                   # nơi đọc tệp ảnh
    path: str
    infer: bool = True            # có gửi suy luận không (mẫu)
    incident: str | None = None
    copy: int = 0                 # số thứ tự ảnh sự cố, để hai lần dùng cùng một ảnh vẫn là hai ảnh khác nhau

    @property
    def key(self):
        """Key ở landing/ của đơn vị; ảnh sự cố nằm ở thư mục riêng, nhìn đường dẫn là biết."""
        from services.ingest.handler import ONLY_UNDER
        src = self.org.removeprefix("org_")
        path = f"{ONLY_UNDER.get(src, '')}replay-{self.incident}/{self.copy:05d}_{os.path.basename(self.path)}" if self.incident else self.path
        return f"landing/source={src}/{path}"


def unit(*parts):
    """Số trong [0, 1) theo băm, để không phụ thuộc thứ tự đọc."""
    return int.from_bytes(hashlib.sha256(":".join(map(str, parts)).encode()).digest()[:8], "big") / 2 ** 64


def schedule(cases, images, orgs, speed, sample=1.0, limit=None, device=None, seed=0, since=None):
    """cases, images: document của dump (`exam_date` đã là chuỗi so được). `limit`: số ảnh đầu của mỗi đơn vị.
    `device`: {đơn vị: tên máy} chỉ lấy ảnh của máy đó. `since`: {đơn vị: "YYYY-MM-DD"} bỏ ca khám trước ngày đó."""
    by_case = {}
    for i in images:
        if i["org_id"] in orgs and i["status"] == "ingested" and i["device"] == (device or {}).get(i["org_id"], i["device"]):
            by_case.setdefault(i["case_id"], []).append(i)
    out = []
    for org in orgs:
        mine = [c for c in cases if c["org_id"] == org and c["_id"] in by_case and c["exam_date"] >= (since or {}).get(org, "")]
        rank = {d: k for k, d in enumerate(sorted({c["exam_date"] for c in mine}))}
        rows = []
        for c in mine:
            start = rank[c["exam_date"]] * DAY + unit(seed, c["_id"]) * WORK
            for k, i in enumerate(sorted(by_case[c["_id"]], key=lambda i: i["source_path"])):
                rows.append(Item((start + k * STEP) / speed, org, c["_id"], i["source"], i["source_path"], unit(seed, i["_id"]) < sample))
        out += sorted(rows, key=lambda x: (x.at, x.path))[:limit]
    return sorted(out, key=lambda x: (x.at, x.org, x.path))


def with_incident(items, org, kind, after, pool=(), seed=0):
    """Từ ảnh thứ `after` của `org` trở đi: `camera` thay bằng ảnh máy khác trong `pool` [(nguồn, đường dẫn)], xáo trộn rồi lấy vòng lại
    khi hết; `dark`, `blur` làm hỏng chính ảnh đó lúc tải lên."""
    if kind not in INCIDENTS:
        raise ValueError(f"sự cố không hợp lệ: {kind}")
    n = sum(x.org == org for x in items)
    if not 0 <= after < n:
        raise ValueError(f"{org} chỉ có {n} ảnh trong lịch, không đặt sự cố ở ảnh thứ {after} được")
    pool = sorted(pool, key=lambda p: unit(seed, *p))
    if kind == "camera" and not pool:
        raise ValueError("không có ảnh của máy thay thế")
    out, seen = [], 0
    for x in items:
        if x.org == org:
            if seen >= after:
                k = seen - after
                src, path = pool[k % len(pool)] if kind == "camera" else (x.source, x.path)
                x = replace(x, source=src, path=path, incident=kind, copy=k)
            seen += 1
        out.append(x)
    return out
