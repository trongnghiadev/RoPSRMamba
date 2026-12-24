"""Dòng thời gian của một bệnh nhân: mọi lượt khám, nhãn, dự đoán và các mốc (đề tài §6.15.5).

Nhãn của lượt khám gộp từ `images` đang dùng được, không lấy `cases.has_rop`, vì ảnh có thể bị loại sau khi tạo ca. Trục thời gian chỉ
dùng số liệu thật: PMA (Ostrava) hoặc ngày khám (ROP-VL). PMA giả lập không khớp thứ tự khám nên không dùng để sắp xếp."""

IMAGE = {"case_id": 1, "eye": 1, "labels.unified": 1}


def axis_of(cases):
    """"pma" hoặc "exam_date" nếu trường đó có và là số thật ở mọi lượt khám; None nếu cả hai đều giả lập."""
    for field, name in (("pma_weeks", "pma"), ("exam_date", "exam_date")):
        if all(c.get(field) is not None and field not in c.get("simulated_fields", []) for c in cases):
            return name
    return None


def order(cases, axis):
    first = (lambda c: c["pma_weeks"]) if axis == "pma" else (lambda c: 0)
    return sorted(cases, key=lambda c: (first(c), c["exam_date"], c["case_code"]))


def any_known(values):
    """True nếu có giá trị đúng; None nếu không giá trị nào biết được (khác với False)."""
    known = [v for v in values if v is not None]
    return any(known) if known else None


def by_eye(pairs):
    """[(mắt, giá trị)] → {mắt: [giá trị]}. Bộ không ghi mắt thì mọi ảnh vào chung khóa None, tức là so cả lượt khám."""
    out = {}
    for eye, value in pairs:
        out.setdefault(eye, []).append(value)
    return out


def visit_label(units):
    """Gộp nhãn các ảnh của một lượt khám. Thể hung hãn thường không có giai đoạn nên phải trả riêng."""
    plus = {u.get("plus_status") for u in units}
    return {"rop": any_known([None if u.get("rop_binary") is None else u["rop_binary"] == 1 for u in units]),
            "max_stage": max((u["rop_stage"] for u in units if u.get("rop_stage") is not None), default=None),
            "aggressive_rop": any_known([u.get("aggressive_rop") for u in units]),
            "plus_status": next((p for p in ("plus", "pre-plus", "normal") if p in plus), None),
            "treated": any_known([u.get("treated") for u in units])}


def events(visits):
    """Mốc theo nhãn, mỗi loại lấy lần đầu thấy: bệnh hay điều trị có thể xảy ra trước đó, giữa hai lượt khám.
    `first_no_rop_after_rop` chỉ có khi mọi mắt từng có ROP đều đã được gán "không ROP"; mắt không chụp lại thì coi như chưa rõ."""
    out, seen, last = [], set(), {}

    def add(kind, v):
        if kind not in seen:
            seen.add(kind)
            out.append({"type": kind, "case_id": v["case_id"]})
    for v in visits:
        had = any(last.values())
        for eye, vals in by_eye((i["eye"], i["rop_binary"]) for i in v["images"]).items():
            rop = any_known([None if x is None else x == 1 for x in vals])
            if rop is not None:
                last[eye] = rop
        if v["label"]["treated"]:
            add("first_treated", v)
        if v["label"]["rop"]:
            add("first_rop", v)
        if had and not any(last.values()):
            add("first_no_rop_after_rop", v)
    return out


def warnings(visits):
    """Dự đoán chuyển từ có ROP sang không ROP giữa hai lượt khám liền nhau, trên cùng mắt, khi mọi ảnh của mắt đó ở lượt sau đều đã có
    dự đoán và chưa lượt nào ghi điều trị. Để người đọc xem lại, không phải lỗi chắc chắn: ROP nhẹ có thể tự thoái triển.
    Mô hình chỉ trả có/không ROP nên chưa so được giai đoạn."""
    out = []
    for n, (a, b) in enumerate(zip(visits, visits[1:])):
        if any(v["label"]["treated"] for v in visits[:n + 2]):
            break
        before, after = (by_eye((i["eye"], i["pred"]) for i in v["images"]) for v in (a, b))
        eyes = [e for e, p in before.items() if "rop" in p]
        if eyes and all(set(after.get(e, [None])) == {"no_rop"} for e in eyes):
            out.append({"type": "prediction_rop_disappears", "from_case_id": a["case_id"], "to_case_id": b["case_id"],
                        "simulated": a["prediction"]["simulated"] or b["prediction"]["simulated"]})
    return out


def build(db, case, model_version):
    """case: lượt khám đã kiểm quyền. Bộ dữ liệu không có mã bệnh nhân thì chỉ trả lượt khám đó."""
    org, patient = case["org_id"], case.get("patient_key")
    cases = [case] if patient is None else list(db.cases.find({"patient_key": patient, "org_id": org}))
    axis = axis_of(cases)
    cases = order(cases, axis)
    images = {}
    for d in db.images.find({"case_id": {"$in": [c["_id"] for c in cases]}, "org_id": org, "status": "ingested"}, IMAGE).sort("_id", 1):
        images.setdefault(d["case_id"], []).append(d)
    preds = {}
    if model_version is not None:
        ids = [d["_id"] for v in images.values() for d in v]
        preds = {p["image_id"]: p for p in db.predictions.find({"image_id": {"$in": ids}, "model_version": model_version},
                                                              {"image_id": 1, "pred": 1, "confidence": 1, "low_confidence": 1, "simulated": 1})}
    visits = []
    for c in cases:
        own, sim = images.get(c["_id"], []), c.get("simulated_fields", [])
        units = {d["_id"]: (d.get("labels") or {}).get("unified") or {} for d in own}
        got = [preds[i] for i in units if i in preds]
        rop = sum(p["pred"] == "rop" for p in got)
        visits.append({
            "case_id": c["_id"], "case_code": c["case_code"], "device": c.get("device"),
            "exam_date": c["exam_date"], "exam_date_simulated": "exam_date" in sim,
            "pma_weeks": c.get("pma_weeks"), "pma_simulated": "pma_weeks" in sim,
            "label": visit_label(list(units.values())),
            "prediction": {"rop": rop > 0, "images": len(got), "images_rop": rop, "simulated": any(p.get("simulated", True) for p in got)} if got else None,
            "images": [{"image_id": d["_id"], "eye": d.get("eye"), **{k: units[d["_id"]].get(k) for k in ("rop_binary", "rop_stage", "aggressive_rop", "plus_status", "treated")},
                        **{k: preds.get(d["_id"], {}).get(k) for k in ("pred", "confidence", "low_confidence")}} for d in own]})
    return {"patient_known": patient is not None, "ga_weeks": case.get("ga_weeks"), "axis": axis,
            "eye_known": all(i["eye"] is not None for v in visits for i in v["images"]), "model_version": model_version,
            "visits": visits, "events": events(visits), "warnings": warnings(visits)}
