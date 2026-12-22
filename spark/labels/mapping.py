"""Ánh xạ nhãn gốc → nhãn thống nhất theo label_map.yaml (thuần Python, dùng chung cho job J2 và test)."""
import os

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))


def load(path=os.path.join(HERE, "label_map.yaml")):
    with open(path, encoding="utf-8") as f:
        m = yaml.safe_load(f)
    for src, s in m["sources"].items():               # khóa trong yaml có thể là số hoặc chuỗi: so như chuỗi
        s["labels"] = {str(k): v for k, v in s["labels"].items()}
        unknown = {k for v in s["labels"].values() for k in v} - set(m["fields"])
        if unknown:
            raise ValueError(f"{src}: trường lạ {sorted(unknown)}")
    return m


def unify(m, source, label_raw, plus_raw=None):
    """Trả về (dict nhãn thống nhất, mapped). Nhãn không có trong bảng → mọi trường None, mapped=False.
    plus_raw lạ (không có trong plus_from) cũng tính là chưa ánh xạ."""
    if source not in m["sources"]:
        raise KeyError(f"nguồn {source!r} chưa có trong label_map {m['mapping_version']}")
    s = m["sources"][source]
    entry = s["labels"].get(None if label_raw is None else str(label_raw))
    out = {f: None for f in m["fields"]}
    if entry is None:
        return {**out, "mapping_version": m["mapping_version"]}, False
    out.update(entry)
    if "plus_from" in s:
        if plus_raw not in s["plus_from"]:
            return {**{f: None for f in m["fields"]}, "mapping_version": m["mapping_version"]}, False
        out["plus_status"] = s["plus_from"][plus_raw]
    return {**out, "mapping_version": m["mapping_version"]}, True


def allowed_unmapped(m, source):
    return set(m["sources"][source].get("allow_unmapped", []))
