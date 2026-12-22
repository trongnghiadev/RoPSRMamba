"""Sinh LICENSE_AND_CITATION.md cho từng bộ dữ liệu (đề tài §6.1) từ ref/datasets.json.

    python tools/license_cards.py <thư mục ra>            -> <thư mục ra>/<nguồn>/LICENSE_AND_CITATION.md

Tệp đi kèm dữ liệu ở landing/source=<nguồn>/. Phần "thay đổi" lấy từ spark/repair/rules.yaml, vì CC BY 4.0
yêu cầu ghi rõ dữ liệu dẫn xuất đã bị sửa những gì. Đưa lên bucket:

    aws s3 cp <thư mục ra>/<nguồn>/LICENSE_AND_CITATION.md s3://rop-lake-<account>/landing/source=<nguồn>/

(Lambda ingest bỏ qua tệp không phải ảnh nên tệp này không bị nạp nhầm.)
"""
import json
import os
import sys

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ALWAYS = [
    "Xóa EXIF/XMP và metadata khác khỏi tệp ảnh khi ghi sang `objects/bronze/` (pixel không đổi); bản gốc ở `landing/` giữ nguyên.",
    "Nhãn gốc được ánh xạ sang nhãn thống nhất (`rop_binary`, `rop_stage`, `aggressive_rop`, `plus_status`, `treated`, `other_pathology`); "
    "không quy đổi được thì để trống, nhãn gốc vẫn giữ trong `labels.raw`.",
]


# Quy tắc nào chạm tới bộ nào: theo điều kiện lọc trong spark/repair/rules.py và kết quả lần chạy rr-0.1
RULE_SOURCES = {
    "R01_label_conflict_exact_dup": ["ostrava", "shenzhen", "rop_vl", "hvdropdb"],
    "R02_cross_source_dup": ["shenzhen", "rop_vl"],
    "R03_undefined_label_dg13": ["ostrava"],
    "R04_png_named_jpg": ["shenzhen"],
    "R05_metadata_out_of_range": ["farfum", "shenzhen"],
    "R06_sex_mismatch": ["ostrava"],
    "R07_pma_from_table": ["ostrava"],
    "R08_caption_overlay": ["ostrava"],
    "R09_exif_identifiers": ["ostrava", "farfum"],
    "R10_neo_mask_not_binary": ["hvdropdb"],
    "R11_possible_twins": ["ostrava", "farfum"],
    "R12_no_patient_id": ["hvdropdb"],
}
ACTION = {"fix": "sửa", "flag": "gắn cờ", "quarantine": "cách ly"}


def load_rules():
    with open(os.path.join(ROOT, "spark", "repair", "rules.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


def rules_for(src, doc):
    ids = {r["id"] for r in doc["rules"]}
    assert ids == set(RULE_SOURCES), "rules.yaml và RULE_SOURCES lệch nhau"
    return [f"`{r['id']}` ({ACTION[r['action']]}, `{doc['repair_version']}`): {r['description']}"
            for r in doc["rules"] if src in RULE_SOURCES[r["id"]]]


def card(src, d, doc):
    cite = d["paper"] or f"{d['title']} ({d['version']})."
    lines = [
        f"# {d['title']}",
        "",
        f"- Nguồn: {d['url']} (phiên bản `{d['version']}`)",
        f"- Ngày tải: {d['downloaded_at']}",
        f"- Giấy phép: **{d['license']}**" + (f". {d['license_note']}" if d.get("license_note") else ""),
        f"- Trích dẫn: {cite} doi:{d['doi']}" + (f"; dữ liệu: doi:{d['data_doi']}" if d.get("data_doi") else ""),
        f"- Phạm vi nạp: {d['ingest']}",
        "",
        "Tệp trong thư mục này giữ nguyên như bản đã tải về (theo phạm vi nạp ở trên); dự án chỉ dùng cho nghiên cứu. "
        "Mọi dữ liệu dẫn xuất (ảnh đã xử lý, nhãn thống nhất, thống kê) phải kèm trích dẫn trên và cột `license` của nguồn.",
        "",
        "## Thay đổi trong dữ liệu dẫn xuất",
        "",
        *[f"- {x}" for x in ALWAYS],
        *[f"- {x}" for x in rules_for(src, doc)],
        "",
    ]
    return "\n".join(lines)


def main(out):
    with open(os.path.join(ROOT, "ref", "datasets.json"), encoding="utf-8") as f:
        ds = json.load(f)
    doc = load_rules()
    for src, d in ds.items():
        os.makedirs(os.path.join(out, src), exist_ok=True)
        with open(os.path.join(out, src, "LICENSE_AND_CITATION.md"), "w", encoding="utf-8", newline="\n") as f:
            f.write(card(src, d, doc))
    return sorted(ds)


if __name__ == "__main__":
    print(main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "work", "license_cards")))
