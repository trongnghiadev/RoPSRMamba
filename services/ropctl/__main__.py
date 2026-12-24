"""Công cụ dòng lệnh của hệ thống. Hiện có `replay`:

    python -m services.ropctl replay --speed 5000 --orgs ostrava rop_vl --images 200
    python -m services.ropctl replay --speed 20000 --orgs ostrava --device "ostrava=Clarity RetCam 3" --images 600 --sample 1 \\
        --incident camera --incident-at 300 --baseline work/e14/baseline.json

Cần MongoDB, Redis của prototype, data/raw, dump seed và mô hình đã đăng ký ở <lake>/models/.
"""
import argparse
import json
import logging
import os
import sys
import tempfile
import time
from datetime import date

SOURCES = ("ostrava", "shenzhen", "farfum", "hvdropdb", "rop_vl")
NEW_CAMERA = "Forus 3nethra Neo"


def read(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def positive(x):
    x = float(x)
    if not x > 0:
        raise argparse.ArgumentTypeError("phải lớn hơn 0")
    return x


def share(x):
    x = positive(x)
    if x > 1:
        raise argparse.ArgumentTypeError("phải trong khoảng (0, 1]")
    return x


def pair(x):
    k, eq, v = x.partition("=")
    if not eq or k not in SOURCES or not v:
        raise argparse.ArgumentTypeError("dạng <nguồn>=<tên máy>")
    return f"org_{k}", v


def day(x):
    try:
        org, v = pair(x)
        return org, date.fromisoformat(v).isoformat()
    except (ValueError, argparse.ArgumentTypeError):
        raise argparse.ArgumentTypeError("dạng <nguồn>=YYYY-MM-DD") from None


def main(argv=None):
    p = argparse.ArgumentParser(prog="ropctl", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    r = p.add_subparsers(dest="cmd", required=True).add_parser("replay", help="phát lại lượt khám theo thời gian")
    r.add_argument("--speed", type=positive, default=5000, help="hệ số tua; 1440 là một ngày thành một phút")
    r.add_argument("--orgs", nargs="+", choices=SOURCES, default=list(SOURCES))
    r.add_argument("--images", type=int, help="số ảnh đầu của mỗi đơn vị (mặc định: tất cả)")
    r.add_argument("--sample", type=share, default=0.2, help="tỉ lệ ảnh gửi suy luận")
    r.add_argument("--device", type=pair, action="append", default=[], help='chỉ lấy ảnh của một máy, ví dụ "ostrava=Clarity RetCam 3"')
    r.add_argument("--since", type=day, action="append", default=[], help='bỏ ca khám trước ngày này, ví dụ "rop_vl=2015-01-01"')
    r.add_argument("--incident", choices=("camera", "dark", "blur"), help=f"camera: đổi sang ảnh {NEW_CAMERA}; dark, blur: làm hỏng ảnh")
    r.add_argument("--incident-org", choices=SOURCES, default="ostrava")
    r.add_argument("--incident-at", type=int, default=300, help="sự cố bắt đầu ở ảnh thứ mấy của đơn vị")
    r.add_argument("--baseline", help="mốc drift do experiments.e14_online_drift export ghi; bỏ trống thì không theo dõi")
    r.add_argument("--model", default="densenet121.ra_in1k")
    r.add_argument("--workers", type=int, default=3, help="số hàm suy luận chạy cùng lúc")
    r.add_argument("--lake", default="work/lake")
    r.add_argument("--raw", default="data/raw")
    r.add_argument("--seed-dir", default="seed/rop_ops")
    r.add_argument("--out", default="work/replay")
    r.add_argument("--dry-run", action="store_true", help="chỉ in lịch")
    a = p.parse_args(argv)
    if a.workers < 1 or (a.images is not None and a.images < 1):
        p.error("--workers và --images phải từ 1")
    extra = {o.removeprefix("org_") for o, _ in a.since} - set(a.orgs)
    if extra:
        p.error(f"--since có đơn vị không nằm trong --orgs: {', '.join(sorted(extra))}")

    from services.ropctl.plan import schedule, with_incident
    images = read(f"{a.seed_dir}/images.ndjson")
    cases = [{**c, "exam_date": c["exam_date"]["$date"]} for c in read(f"{a.seed_dir}/cases.ndjson")]
    orgs = [f"org_{s}" for s in dict.fromkeys(a.orgs)]
    items = schedule(cases, images, orgs, a.speed, a.sample, a.images, dict(a.device), since=dict(a.since))
    if not items:
        p.error("không có ảnh nào khớp")
    if a.incident:
        pool = [(i["source"], i["source_path"]) for i in images if i["device"] == NEW_CAMERA and i["status"] == "ingested"]
        try:
            items = with_incident(items, f"org_{a.incident_org}", a.incident, a.incident_at, pool)
        except ValueError as e:
            p.error(str(e))
    for o in orgs:
        n = [x for x in items if x.org == o]
        print(f"{o}: {len(n)} ảnh, {sum(x.infer for x in n)} gửi suy luận, {sum(bool(x.incident) for x in n)} ảnh sự cố")
    print(f"lịch dài {items[-1].at:.0f} s ở hệ số {a.speed:g}")
    if a.dry_run:
        return

    from services.ropctl.replay import Replay, load_model, onnx
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    for name in ("ingest", "inference"):                          # hai hàm ghi INFO mỗi lô cho CloudWatch; ở đây chỉ cần cảnh báo
        logging.getLogger(name).setLevel(logging.WARNING)
    model = load_model(a.lake, a.model)
    baseline = json.load(open(a.baseline, encoding="utf-8")) if a.baseline else None
    os.makedirs(a.out, exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        infer = onnx(f"{tmp}/s3", a.lake, model, f"{tmp}/models")
        run = Replay(items, infer, model, f"{tmp}/s3", a.raw, os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true"),
                     os.environ.get("REDIS_URL", "redis://localhost:6379"), baseline, infer_workers=a.workers)
        out = {"args": vars(a), **run.run()}
    path = f"{a.out}/{time.strftime('%Y%m%d-%H%M%S')}.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in out.items() if k != "args"}, ensure_ascii=False, indent=1), "\n" + path)
    if not out["drained"] or out["missing"] or out["dlq"]["ingest"] or out["dlq"]["infer"]:
        sys.exit("phát lại chưa trọn vẹn: xem drained, missing, dlq")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
