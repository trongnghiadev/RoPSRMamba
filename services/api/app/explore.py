"""Tra cứu ảnh của một đơn vị: lọc theo nhãn, chất lượng, tập chia, máy chụp, và xem các nhóm ảnh trùng (đề tài §6.14).

Chỉ đọc ảnh của đơn vị người gọi. Nhóm trùng có ảnh ở đơn vị khác thì chỉ đếm phần của đơn vị mình; còn một ảnh thì coi như không trùng,
vì nói "có ảnh giống ở nơi khác" là để lộ bệnh nhân đó cũng khám ở đơn vị khác. Ảnh đã loại vẫn xem được ở đây, kèm lý do, nhưng không mở
được trang chi tiết."""

from dataclasses import dataclass

PAGE, GROUPS = 24, 10
U = "labels.unified."
LABELS = {"rop": {U + "rop_binary": 1}, "no_rop": {U + "rop_binary": 0}, "unknown": {U + "rop_binary": None},
          **{f"stage_{s}": {U + "rop_stage": s} for s in range(1, 6)},
          "aggressive": {U + "aggressive_rop": True}, "pre_plus": {U + "plus_status": "pre-plus"}, "plus": {U + "plus_status": "plus"}, "treated": {U + "treated": True}}
SPLITS = ("train", "val", "test", "test_external")
FIELDS = {"source": 1, "device": 1, "eye": 1, "width": 1, "height": 1, "case_id": 1, "patient_key": 1, "labels.unified": 1, "qc.flags": 1,
          "status": 1, "exclude_reason": 1, "split": 1, "dup_group": 1, "also_seen_at.org_id": 1, "also_seen_at.source": 1}
# cờ nói về một ảnh giống nó: chỉ hiện khi ảnh giống đó ở trong đơn vị
ABOUT_TWIN = ("label_conflict_near_duplicate", "label_conflict_exact_duplicate", "cross_patient_duplicate")
SHOWN = ("rop_binary", "rop_stage", "aggressive_rop", "plus_status", "treated")


def scope(org):
    return {"org_id": org, "status": {"$in": ["ingested", "excluded"]}}


def copies(d, org):
    """Số bản sao y hệt mà đơn vị này biết: của bộ dữ liệu (không ghi đơn vị) hoặc do chính đơn vị tải lên."""
    return sum(x.get("org_id") in (None, org) for x in d.get("also_seen_at") or [])


def flags_of(d, twin):
    """`twin`: đơn vị có ảnh khác giống ảnh này không."""
    return [x for x in (d.get("qc") or {}).get("flags") or [] if twin or x not in ABOUT_TWIN]


def flags_of_one(db, org, d):
    group = d.get("dup_group")
    near = group is not None and db.images.count_documents({**scope(org), "dup_group": group}, limit=2) > 1
    return flags_of(d, near or copies(d, org) > 0)


@dataclass
class Own:
    """Những gì một đơn vị được biết về ảnh trùng."""
    org: str
    groups: dict        # {dup_group: số ảnh} của các nhóm có từ hai ảnh trong đơn vị
    sources: list       # các bộ dữ liệu của đơn vị

    def copy(self):
        """Điều kiện của một bản sao y hệt thuộc đơn vị: do chính họ tải lên, hoặc nằm trong bộ dữ liệu của họ."""
        return {"$or": [{"org_id": self.org}, {"org_id": None, "source": {"$in": self.sources}}]}


def own_of(db, org):
    groups = {g["_id"]: g["n"] for g in db.images.aggregate([
        {"$match": {**scope(org), "dup_group": {"$ne": None}}}, {"$group": {"_id": "$dup_group", "n": {"$sum": 1}}}, {"$match": {"n": {"$gte": 2}}}])}
    return Own(org, groups, [x for x in db.images.distinct("source", {"org_id": org}) if x is not None and x != "upload"])


def copies(d, own):
    """Số bản sao y hệt mà đơn vị này được biết. Phải khớp với `Own.copy`."""
    return sum(x.get("org_id") == own.org or (x.get("org_id") is None and x.get("source") in own.sources) for x in d.get("also_seen_at") or [])


def flags_of(d, twin):
    """`twin`: đơn vị có ảnh khác giống ảnh này không."""
    return [x for x in (d.get("qc") or {}).get("flags") or [] if twin or x not in ABOUT_TWIN]


def flags_of_one(db, org, d):
    if not set((d.get("qc") or {}).get("flags") or []) & set(ABOUT_TWIN):
        return flags_of(d, False)
    own = own_of(db, org)
    return flags_of(d, d.get("dup_group") in own.groups or copies(d, own) > 0)


def query_of(f, own):
    dup = {"near": {"dup_group": {"$in": list(own.groups)}}, "exact": {"also_seen_at": {"$elemMatch": own.copy()}}}
    twin = {"$or": list(dup.values())}
    flag = {"qc.flags": f["flag"], **(twin if f["flag"] in ABOUT_TWIN else {})}
    if f["flag"] == "none":
        flag = {"qc.flags": {"$not": {"$elemMatch": {"$nin": list(ABOUT_TWIN)}}}, "$nor": [{"qc.flags": {"$in": list(ABOUT_TWIN)}, **twin}]}
    parts = [LABELS.get(f["label"]), dup.get(f["dup"]), *({field: None if f[k] == "none" else f[k]} for k, field in (("split", "split"), ("device", "device"), ("source", "source")) if f[k]),
             f["flag"] and flag]
    return {"$and": [{**scope(own.org), "status": f["status"]}, *filter(None, parts)]}


def options_of(d, own):
    """Các lựa chọn của từng bộ lọc mà ảnh này thuộc về. Phải khớp với `query_of`."""
    label = (d.get("labels") or {}).get("unified") or {}
    has = lambda c: all(label.get(k.removeprefix(U)) == v for k, v in c.items())             # noqa: E731
    dup = ["near"] * (d.get("dup_group") in own.groups) + ["exact"] * bool(d["exact"])
    return {"status": [d["status"]], "label": [k for k, c in LABELS.items() if has(c)], "flag": flags_of(d, bool(dup)) or ["none"], "dup": dup,
            **{k: ["none" if d.get(k) is None else d[k]] for k in ("split", "device", "source")}}


def facets(db, f, own):
    """Số ảnh của mỗi lựa chọn nếu bấm vào nó mà giữ nguyên các bộ lọc khác. MongoDB gom ảnh giống nhau ở mọi bộ lọc thành một dòng, phần
    còn lại đếm ở đây: vài trăm dòng thay cho mỗi bộ lọc một lần đọc."""
    mine = {"$or": [{"$eq": ["$$x.org_id", own.org]}, {"$and": [{"$eq": [{"$ifNull": ["$$x.org_id", None]}, None]}, {"$in": ["$$x.source", own.sources]}]}]}
    kinds = db.images.aggregate([{"$match": scope(own.org)}, {"$group": {"_id": {
        "status": "$status", "split": "$split", "device": "$device", "source": "$source", "qc": {"flags": "$qc.flags"}, "dup_group": {"$cond": [{"$in": ["$dup_group", list(own.groups)]}, "$dup_group", None]},
        "exact": {"$gt": [{"$size": {"$filter": {"input": {"$ifNull": ["$also_seen_at", []]}, "as": "x", "cond": mine}}}, 0]}, "labels": {"unified": {k: "$" + U + k for k in SHOWN}}}, "n": {"$sum": 1}}}])
    out = {k: dict.fromkeys(LABELS, 0) if k == "label" else {"near": 0, "exact": 0} if k == "dup" else {} for k in f}
    for row in kinds:
        options = options_of(row["_id"], own)
        missed = [k for k, v in f.items() if v is not None and v not in options[k]]
        for k in f:
            if not missed or missed == [k]:
                for v in options[k]:
                    out[k][v] = out[k].get(v, 0) + row["n"]
    return out


def card(d, own, thumb):
    """Một ảnh để hiện ra. Không có đường dẫn gốc, mã bệnh nhân hay cân nặng."""
    label = (d.get("labels") or {}).get("unified") or {}
    near, exact = max(0, own.groups.get(d.get("dup_group"), 1) - 1), copies(d, own)
    return {"image_id": d["_id"], **{k: d.get(k) for k in ("source", "device", "eye", "width", "height", "split", "status", "exclude_reason")},
            "label": {k: label.get(k) for k in SHOWN}, "qc_flags": flags_of(d, near + exact > 0), "near": near, "exact": exact,
            "thumb": thumb(d["_id"])}


def summary(db, own):
    row = next(db.images.aggregate([{"$match": scope(own.org)}, {"$group": {"_id": None, "used": {"$sum": {"$cond": [{"$eq": ["$status", "ingested"]}, 1, 0]}}, "all": {"$sum": 1},
               "unknown": {"$sum": {"$cond": [{"$and": [{"$eq": ["$status", "ingested"]}, {"$eq": [{"$ifNull": ["$labels.unified.rop_binary", None]}, None]}]}, 1, 0]}}}}]), {"used": 0, "all": 0, "unknown": 0})
    return {"used": row["used"], "excluded": row["all"] - row["used"], "unknown": row["unknown"], "groups": len(own.groups)}


def images(db, org, f, page, thumb):
    own = own_of(db, org)
    rows = db.images.find(query_of(f, own), FIELDS).sort("_id", 1).skip(page * PAGE).limit(PAGE)
    counts = facets(db, f, own)
    return {"summary": summary(db, own), "page": page, "page_size": PAGE, "total": counts["status"].get(f["status"], 0), "facets": counts,
            "rows": [card(d, own, thumb) for d in rows]}


def compare(docs):
    """(điều không khớp, điều không so được) giữa các ảnh của một nhóm. Chỉ so những giá trị đã biết: thiếu nhãn không phải là khác nhãn.
    Ảnh không thuộc tập nào thì không có gì để rò, nên tập chia lúc nào cũng so được."""
    unit = lambda d: (d.get("labels") or {}).get("unified") or {}            # noqa: E731
    parts = {"label": [[unit(d).get(k) for d in docs] for k in SHOWN], "split": [[d.get("split") for d in docs]],
             "eye": [[d.get("eye") for d in docs]], "patient": [[d.get("patient_key") for d in docs]]}
    known = {k: [[v for v in values if v is not None] for values in lists] for k, lists in parts.items()}
    return ([k for k in parts if any(len(set(v)) > 1 for v in known[k])],
            [k for k in parts if k != "split" and not any(len(v) > 1 for v in known[k])])


def duplicates(db, org, page, thumb):
    """Các nhóm ảnh gần như trùng, nhóm có điều không khớp đứng trước. Mỗi đơn vị chỉ có vài chục nhóm nên đọc hết rồi mới chia trang.
    Không trả `dup_group`: mã đó lấy từ mã băm của một ảnh trong nhóm, có thể là ảnh ở đơn vị khác."""
    own, members = own_of(db, org), {}
    for d in db.images.find({**scope(org), "dup_group": {"$in": list(own.groups)}}, FIELDS).sort("_id", 1):
        members.setdefault(d["dup_group"], []).append(d)
    found = [(docs, *compare(docs)) for docs in members.values()]
    found.sort(key=lambda x: (not x[1], x[0][0]["_id"]))
    kinds = ("label", "split", "eye", "patient")
    return {"page": page, "page_size": GROUPS, "total": len(found), "differ": {k: sum(k in bad for _, bad, _ in found) for k in kinds},
            "compared": {k: sum(k not in unknown for _, _, unknown in found) for k in kinds},
            "groups": [{"differ": bad, "unknown": unknown, "images": [card(d, own, thumb) for d in docs]}
                       for docs, bad, unknown in found[page * GROUPS:(page + 1) * GROUPS]]}
