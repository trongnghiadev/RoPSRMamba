"""E13: phát lại lượt khám qua đúng luồng trên AWS (S3 → SQS → nạp ảnh → MongoDB → SQS → suy luận), đo độ trễ, hàng đợi và chi phí (đề tài §6.15.1, §7.1).

    python -m experiments.e13_replay plan                                       # số ảnh, tốc độ gửi và chi phí dự kiến; không chạm gì
    python -m experiments.e13_replay run --local --speed 5000 --minutes 1       # chạy thử trên máy, S3 và SQS là bản thay thế
    python -m experiments.e13_replay run --bucket <bucket> --speed 1000 --minutes 10
    python -m experiments.e13_replay collect --bucket <bucket> --run <mã lần chạy>   # tính lại từ tệp raw nếu lần chạy hỏng ở bước cuối
    python -m experiments.e13_replay check --bucket <bucket>                    # hàm đang ghi vào đâu, hàng đợi còn tin không
    python -m experiments.e13_replay report
    python -m experiments.e13_replay clean --bucket <bucket> --run <mã lần chạy> [--delete]

Dữ liệu vào database `rop_replay`, không vào `rop_ops`; script dừng ngay nếu một trong hai hàm Lambda còn trỏ sang database khác hoặc đang theo dõi drift.
Bộ đếm trực tiếp trong Redis thì dùng chung với trang web, tự hết hạn sau 2 giờ. Mỗi ảnh được thêm một
chú thích chứa mã lần chạy, nên mã ảnh (SHA-256) khác mọi ảnh thật và mọi lần chạy khác; pixel không đổi.
Ảnh chép sẵn lên `tmp/` rồi đúng giờ mới sao sang `landing/` ngay trong S3, để tốc độ mạng của máy đo không thành nút thắt.
Với từng ảnh, ba đoạn cộng lại bằng độ trễ cả luồng (các phân vị thì không cộng được): `ingest` từ lúc gửi tới lúc máy đo thấy ảnh trong MongoDB (hỏi khoảng mỗi giây, nên dài hơn thật ít nhất nửa giây);
`submit` là yêu cầu /predict; `infer` từ lúc /predict trả lời tới lúc dự đoán được ghi. API chạy trong tiến trình này (`create_app`), nên `submit` gồm cả
đường mạng từ máy đo tới Atlas và SQS. Giờ của máy đo được chỉnh theo giờ MongoDB báo về.
"""
import argparse
import glob
import hashlib
import json
import os
import re
import statistics
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from experiments.e1_ingest import peak, quantile
from experiments.e7_lambda import USD_GB_S, USD_REQUEST, parse_report

OUT, DB, LOCAL_DB, REAL_DB = "work/e13", "rop_replay", "rop_e13", "rop_ops"
SOURCES = ("ostrava", "shenzhen", "farfum", "hvdropdb", "rop_vl")
FUNCTIONS = {"ingest": "rop-ingest", "infer": "rop-inference"}             # hàm và hàng đợi trùng tên
LIMITS = {"ingest": 5, "infer": 3}                                        # số hàm chạy cùng lúc tối đa mỗi hàng đợi, infra/rop_infra
QUIET_S = 60
KEEP = "KHÔNG trả hai hàm về rop_ops, không gửi lại tin trong DLQ, cho tới khi `check` báo rỗng."
RUN = re.compile(r"e13-[a-z0-9]+-\d{8}t\d{6}")
COUNTS = re.compile(r'\{"counts": \{[^{}]*\}')
USD_PUT, USD_GET, USD_SQS = 0.005 / 1000, 0.0004 / 1000, 0.40 / 10**6     # ap-south-1, giá niêm yết 26/12/2026
GB_S = {"ingest": 0.182 * 1.0, "infer": 1.75}                             # mỗi ảnh, đo ở E1 và E7; chỉ dùng cho `plan`


# ---------- phần thuần Python

def rows(items, run, seconds):
    """Lịch của ropctl trong `seconds` giây đầu → các dòng cần gửi. Key nằm trong thư mục riêng của lần chạy."""
    from services.ingest.handler import ONLY_UNDER
    out = []
    for k, x in enumerate(i for i in items if i.at < seconds):
        src = x.org.removeprefix("org_")
        ext = os.path.splitext(x.path)[1].lower()
        out.append({"k": k, "at": x.at, "org": x.org, "case_id": x.case_id, "source": x.source, "path": x.path, "infer": x.infer,
                    "key": f"landing/source={src}/{ONLY_UNDER.get(src, '')}replay-{run}/{k:05d}{ext}", "staged": f"tmp/e13/{run}/{k:05d}{ext}"})
    return out


def objects(run, manifest):
    """Mọi object lần chạy này tạo ra. Dừng nếu có key không thuộc lần chạy."""
    from services.ingest.imaging import EXT
    if not RUN.fullmatch(run):
        raise ValueError(f"mã lần chạy không hợp lệ: {run!r}")
    out = []
    for r in manifest:
        if f"/replay-{run}/" not in r["key"] or not r["staged"].startswith(f"tmp/e13/{run}/") or not re.fullmatch("[0-9a-f]{64}", r.get("image_id", "0" * 64)):
            raise ValueError(f"dòng {r['k']} không thuộc {run}")
        if "image_id" not in r:                                    # hỏng lúc đang chép sẵn: chưa gửi ảnh nào
            out.append(r["staged"])
            continue
        out += [r["staged"], r["key"], f"objects/bronze/{r['image_id']}.{EXT[r['format']]}", f"objects/thumbs/{r['image_id']}.webp"]
    return out


def busiest(times, span=60.0):
    """Nhiều nhất bao nhiêu mốc nằm trong một khoảng `span` giây."""
    times, lo, top = sorted(times), 0, 0
    for hi, t in enumerate(times):
        while t - times[lo] >= span:
            lo += 1
        top = max(top, hi - lo + 1)
    return top


def spread(v):
    return {"n": len(v), "p50": round(quantile(v, .5), 2), "p95": round(quantile(v, .95), 2), "max": round(max(v), 2)} if v else None


def usage(events):
    """Nhật ký CloudWatch của một hàm → [từng lần gọi], số tin theo kết quả."""
    out, counts = [], {}
    for e in events:
        if e["message"].startswith("REPORT "):
            r = parse_report(e["message"])
            end = e["timestamp"] / 1000
            out.append({"start": end - r["ms"] / 1000, "end": end, **r})
        elif m := COUNTS.search(e["message"]):
            for k, n in json.loads(m[0] + "}")["counts"].items():
                counts[k] = counts.get(k, 0) + n
    return out, counts


def lambda_summary(calls, limit):
    if not calls:
        return None
    gb_s = sum(c["billed_ms"] / 1000 * c["memory_mb"] / 1024 for c in calls)
    sec = max(c["end"] for c in calls) - min(c["start"] for c in calls)
    return {"invocations": len(calls), "peak_concurrency": peak(calls), "limit": limit, "mean_concurrency": round(sum(c["ms"] for c in calls) / 1000 / sec, 2) if sec else None,
            "cold_starts": sum(c["init_ms"] is not None for c in calls), "gb_s": round(gb_s, 1), "usd": gb_s * USD_GB_S + len(calls) * USD_REQUEST}


def request_cost(images, inferred, calls):
    """USD cho request S3 và SQS: chép vào landing, ghi bronze và ảnh nhỏ; đọc landing và bronze; gửi, nhận, xóa tin. Không gồm long polling lúc rảnh."""
    return images * (3 * USD_PUT + USD_GET) + inferred * USD_GET + (images + inferred + 2 * calls) * USD_SQS


def summary(manifest, t, offset, images, preds, depth, calls, dead, left):
    """t: {"sent" | "seen" | "posted": {image_id: giờ máy đo}}: gửi, thấy ảnh trong MongoDB, /predict trả lời. images, preds: {image_id: giờ (giây) trong MongoDB};
    depth: [(giờ máy đo, {hàng đợi: số tin})]; calls: {hàm: lần gọi}; dead, left: tin trong DLQ và tin còn chờ, đếm sau khi đọc xong nhật ký."""
    sent, seen, posted = t["sent"], t["seen"], t["posted"]
    at = {i: x + offset for i, x in sent.items()}
    want = [r["image_id"] for r in manifest if r["infer"]]
    done = [i for i in want if i in preds]
    first, last = min(at.values()), max(at.values())
    fn = {k: lambda_summary(v, LIMITS[k]) for k, v in calls.items()}
    cases = len({r["case_id"] for r in manifest})
    n_calls = sum(len(v) for v in calls.values())
    usd = sum(f["usd"] for f in fn.values() if f) + request_cost(len(sent), len(want), n_calls) if all(fn.values()) else None
    late = [max(0.0, sent[r["image_id"]] - min(sent.values()) - (r["at"] - manifest[0]["at"])) for r in manifest if r["image_id"] in sent]
    return {"images": len(manifest), "sent": len(sent), "cases": cases, "asked": len(want), "predicted": len(done),
            "not_ingested": sum(r["image_id"] not in images for r in manifest), "missing": len(want) - len(done), "dead": dead, "left": left,
            "send_s": round(last - first, 1), "send_late_max_s": round(max(late), 2), "drain_s": round(max((preds[i] for i in done), default=last) - last, 1),
            "sent_peak_per_min": busiest(list(at.values())), "ingested_peak_per_min": busiest(list(images.values())),
            "predicted_peak_per_min": busiest([preds[i] for i in done]),
            "latency_s": {"end_to_end": spread([preds[i] - at[i] for i in done if i in at]), "ingest": spread([seen[i] - sent[i] for i in seen]),
                          "submit": spread([posted[i] - seen[i] for i in posted]), "infer": spread([preds[i] - posted[i] - offset for i in done if i in posted])},
            "queue_max": {k: max((d[k] for _, d in depth), default=0) for k in LIMITS}, "functions": fn,
            "usd": usd, "usd_per_1000_cases": 1000 * usd / cases if usd is not None else None}


def expected(n, sample=1.0):
    """USD dự kiến cho n ảnh theo giá niêm yết, chưa trừ hạn mức miễn phí; gồm cả lượt chép sẵn lên tmp/."""
    asked = n * sample
    calls = n / 2 + asked / 2                                          # lô nhỏ khi ảnh tới thưa: giả định hai ảnh mỗi lần gọi
    return (n * GB_S["ingest"] + asked * GB_S["infer"]) * USD_GB_S + calls * USD_REQUEST + request_cost(n, asked, calls) + n * USD_PUT


# ---------- nơi chạy

class Aws:
    def __init__(self, bucket):
        import boto3
        from botocore.config import Config

        from services.api.app.queue import SqsQueue
        many = Config(max_pool_connections=32)
        self.bucket, self.s3, self.sqs, self.fn, self.logs = bucket, boto3.client("s3", config=many), boto3.client("sqs"), boto3.client("lambda"), boto3.client("logs")
        self.url = {k: self.sqs.get_queue_url(QueueName=name)["QueueUrl"] for k, name in FUNCTIONS.items()}
        self.jobs = SqsQueue(self.url["infer"])

    def check(self, db_name):
        for name in FUNCTIONS.values():
            c = self.fn.get_function_configuration(FunctionName=name)
            now = c["Environment"]["Variables"].get("MONGO_DB")
            if now != db_name:
                raise SystemExit(f"{name} đang ghi vào {now}, không phải {db_name}: deploy với -c mongoDb={db_name} trước (infra/README.md)")
            if c["Environment"]["Variables"].get("DRIFT_BASELINE"):
                raise SystemExit(f"{name} đang theo dõi drift: phát lại sẽ gây báo động giả")
            if c.get("LastUpdateStatus") != "Successful":
                raise SystemExit(f"{name} đang cập nhật, chờ xong rồi chạy lại")
        self.empty()

    def empty(self, quiet=0):
        """Dừng nếu còn tin. `quiet`: phải rỗng liên tục bấy nhiêu giây, vì số tin SQS báo có thể trễ và thông báo của S3 có thể còn trên đường."""
        for k in range(quiet // 10 + 1):
            time.sleep(10 if k else 0)
            left = {**self.depth(), **{f"{q} (dlq)": n for q, n in self.dead().items()}}
            if any(left.values()):
                raise SystemExit(f"hàng đợi chưa rỗng: {left}")

    def stage(self, r, data):
        self.s3.put_object(Bucket=self.bucket, Key=r["staged"], Body=data)

    def send(self, r):
        self.s3.copy_object(Bucket=self.bucket, Key=r["key"], CopySource={"Bucket": self.bucket, "Key": r["staged"]}, MetadataDirective="REPLACE",
                            Metadata={"case-id": r["case_id"]})

    def _count(self, url):
        a = self.sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["ApproximateNumberOfMessages", "ApproximateNumberOfMessagesNotVisible"])["Attributes"]
        return sum(map(int, a.values()))

    def depth(self):
        return {k: self._count(u) for k, u in self.url.items()}

    def dead(self):
        return {k: self._count(f"{u}-dlq") for k, u in self.url.items()}

    def calls(self, start, end, n):
        """Đợi mỗi hàm báo đã xử lý xong ít nhất số tin của nó, rồi đọc thêm một lần cho dòng REPORT tới muộn. Trả (lần gọi, nhật ký có đủ không)."""
        enough = False
        for _ in range(12):
            got = {}
            for k, name in FUNCTIONS.items():
                pages = self.logs.get_paginator("filter_log_events").paginate(logGroupName=f"/aws/lambda/{name}", startTime=int(start * 1000), endTime=int(end * 1000),
                                                                             filterPattern="?REPORT ?counts")
                got[k] = usage([e for p in pages for e in p["events"]])
            if enough:
                break
            enough = all(sum(v for s, v in got[k][1].items() if s != "retry") >= n[k] for k in got)
            time.sleep(15 if enough else 10)
        if not enough:
            print("nhật ký chưa đủ sau hai phút: số lần gọi và chi phí có thể thiếu")
        return {k: v[0] for k, v in got.items()}, enough

    def close(self):
        pass


class Local:
    """S3 là thư mục, SQS là hàng đợi trong bộ nhớ, hai hàm chạy bằng luồng của máy này."""

    def __init__(self, root, db, infer):
        from services.api.app.cache import Cache
        from services.inference import worker
        from services.ingest import handler as ingest
        from services.ropctl.files import FolderS3
        from services.ropctl.queues import LocalQueue
        self.s3, self.log = FolderS3(root), {"ingest": [], "infer": []}
        cache = Cache("")
        self.uploads = LocalQueue(self._timed("ingest", lambda e: ingest.handle(e, self.s3, db.images)), LIMITS["ingest"], batch=10)
        self.jobs = LocalQueue(self._timed("infer", lambda e: worker.handle(e, db, cache, infer)), LIMITS["infer"])

    def _timed(self, name, handler):
        def run(event):
            t = time.time()
            try:
                return handler(event)
            finally:
                end = time.time()
                ms = 1000 * (end - t)
                self.log[name].append({"start": t, "end": end, "ms": ms, "billed_ms": ms, "memory_mb": {"ingest": 1024, "infer": 3008}[name], "init_ms": None})
        return run

    def check(self, db_name):
        pass

    def stage(self, r, data):
        self.s3.put_object("local", r["staged"], data)

    def send(self, r):
        from urllib.parse import quote_plus
        self.s3.put_object("local", r["key"], self.s3.get_object("local", r["staged"])["Body"].read(), Metadata={"case-id": r["case_id"]})
        self.uploads.send([{"Records": [{"eventName": "ObjectCreated:Copy", "s3": {"bucket": {"name": "local"}, "object": {"key": quote_plus(r["key"])}}}]}])

    def depth(self):
        s = {"ingest": self.uploads.stats(), "infer": self.jobs.stats()}
        return {k: v["waiting"] + v["running"] for k, v in s.items()}

    def dead(self):
        return {"ingest": self.uploads.stats()["dead"], "infer": self.jobs.stats()["dead"]}

    def calls(self, start, end, n):
        return self.log, True

    def close(self):
        self.uploads.close()
        self.jobs.close()


# ---------- một lần chạy

def clock_offset(db, n=9):
    """Giờ MongoDB trừ giờ máy này, trung vị của n lần hỏi."""
    v = []
    for _ in range(n):
        a = time.time()
        server = db.command("hello")["localTime"].replace(tzinfo=timezone.utc).timestamp()
        v.append(server - (a + time.time()) / 2)
    return statistics.median(v)


def stage(manifest, be, raw, run):
    """Chép ảnh đã đánh dấu lên chỗ tạm, ghi mã ảnh vào từng dòng."""
    from services.ropctl.files import mark
    from spark.qc.paths import local_path

    def one(r):
        with open(local_path(raw, r["source"], r["path"]), "rb") as f:
            data = mark(f.read(), f"{run} {r['k']}")
        be.stage(r, data)
        r["image_id"], r["format"] = hashlib.sha256(data).hexdigest(), "png" if data[:4] == b"\x89PNG" else "jpeg"
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(one, manifest))


class Player:
    def __init__(self, manifest, be, db, post, every=5.0, poll=1.0):
        """`post(org, [image_id])` gửi yêu cầu dự đoán và trả về mã job."""
        self.rows, self.be, self.db, self.post, self.every, self.poll = manifest, be, db, post, every, poll
        self.sent, self.seen, self.posted, self.jobs, self.depth, self.errors = {}, {}, {}, {}, [], []
        self.stop, self.guard = threading.Event(), threading.Lock()

    def _send(self, r):
        t = time.time()
        self.be.send(r)
        with self.guard:
            self.sent[r["image_id"]] = t

    def _loop(self, step, every):
        while not self.stop.is_set():
            try:
                step()
            except Exception as e:                                  # không lặng lẽ đo tiếp khi một phần đã hỏng
                self.errors.append(e)
                return
            self.stop.wait(every)

    def _submit(self):
        """Ảnh đã nằm trong MongoDB thì gửi dự đoán, tối đa 20 ảnh một yêu cầu như trang web. Mỗi vòng một truy vấn, để việc đo không chiếm hạn mức của Atlas."""
        with self.guard:
            wait = {r["image_id"]: r for r in self.rows if r["image_id"] in self.sent and r["image_id"] not in self.seen}
        if not wait:
            return
        by = {}
        for d in self.db.images.find({"_id": {"$in": list(wait)}}, {"_id": 1}):
            self.seen[d["_id"]] = time.time()
            if wait[d["_id"]]["infer"]:
                by.setdefault(wait[d["_id"]]["org"], []).append(d["_id"])
        parts = [(org, ids[i:i + 20]) for org, ids in by.items() for i in range(0, len(ids), 20)]
        for (_, ids), (job, t) in zip(parts, self.pool.map(lambda p: (self.post(*p), time.time()), parts)):
            self.jobs.update({i: job for i in ids})
            self.posted.update({i: t for i in ids})

    def _sample(self):
        self.depth.append((time.time(), self.be.depth()))

    def finished(self):
        asked, ids = len(self.jobs), sorted(set(self.jobs.values()))         # đếm trước: luồng kia có thể vừa thêm job
        return len(self.seen) == len(self.rows) and asked == sum(r["infer"] for r in self.rows) and not self.db.jobs.count_documents({"_id": {"$in": ids}, "status": {"$in": ["queued", "running"]}})

    def run(self, drain):
        threads = [threading.Thread(target=self._loop, args=a, daemon=True) for a in ((self._submit, self.poll), (self._sample, self.every))]
        with ThreadPoolExecutor(16) as senders, ThreadPoolExecutor(8) as self.pool:
            try:
                for t in threads:
                    t.start()
                t0, futures = time.time() - self.rows[0]["at"], []
                for r in self.rows:
                    while (wait := t0 + r["at"] - time.time()) > 0 and not self.errors:
                        time.sleep(min(wait, 0.2))
                    if self.errors:
                        break
                    futures.append(senders.submit(self._send, r))
                for f in futures:
                    f.result()
                end = time.time() + drain
                while not self.errors and time.time() < end and not self.finished():
                    time.sleep(2 if drain > 60 else 0.2)
            finally:
                self.stop.set()
                for t in threads:
                    t.join()
        if self.errors:
            raise self.errors[0]


def secs(t):
    return t.replace(tzinfo=timezone.utc).timestamp()


def save(name, value):
    os.makedirs(OUT, exist_ok=True)
    with open(f"{OUT}/{name}.json", "w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=None if name.endswith(("manifest", "raw")) else 1)


def load(name):
    with open(f"{OUT}/{name}.json", encoding="utf-8") as f:
        return json.load(f)


def execute(manifest, run, be, db, api, raw, info, drain=900):
    """`api(org, ids)` → mã job. Gửi, chờ xong, lưu mốc giờ thô rồi mới tính: hỏng ở bước tính thì chạy lại bằng `collect`."""
    be.check(db.name)
    save(f"{run}.manifest", manifest)                               # ghi trước khi chép: hỏng giữa chừng vẫn dọn được
    print(f"{run}: chép sẵn {len(manifest)} ảnh")
    stage(manifest, be, raw, run)
    save(f"{run}.manifest", manifest)
    if db.client[REAL_DB].images.count_documents({"_id": {"$in": [r["image_id"] for r in manifest]}}, limit=1):
        raise SystemExit("có mã ảnh trùng ảnh thật")
    p, offset, start = Player(manifest, be, db, api), clock_offset(db), time.time()
    try:
        p.run(drain)
    except BaseException:
        print("Dừng giữa chừng, có thể còn tin trên đường:", KEEP)
        raise
    finally:
        rec = {**info, "run": run, "start": start, "end": time.time(), "offset": offset, "sent": p.sent, "seen": p.seen, "posted": p.posted, "depth": p.depth}
        save(f"{run}.raw", rec)
    return collect(manifest, rec, be, db)


def collect(manifest, rec, be, db):
    if not rec["sent"]:
        raise SystemExit("lần chạy này chưa gửi ảnh nào")
    ids, offset = [r["image_id"] for r in manifest], rec["offset"]
    images = {d["_id"]: secs(d["ingested_at"]) for d in db.images.find({"_id": {"$in": ids}}, {"ingested_at": 1})}
    preds = {d["image_id"]: secs(d["created_at"]) for d in db.predictions.find({"image_id": {"$in": ids}}, {"image_id": 1, "created_at": 1})}
    calls, enough = be.calls(rec["start"] + offset, rec["end"] + offset + 120, {"ingest": len(ids), "infer": len(rec["posted"])})
    return {**{k: rec[k] for k in ("run", "where", "speed", "minutes", "sample", "model")}, "at": datetime.fromtimestamp(rec["start"], timezone.utc).isoformat(),
            "clock_offset_s": round(offset, 3), "logs_complete": enough,
            "summary": summary(manifest, rec, offset, images, preds, rec["depth"], calls, be.dead(), be.depth()),
            "depth": [{"s": round(t - rec["start"], 1), **d} for t, d in rec["depth"]]}


def client(mongo_uri, db_name, queue, orgs):
    """Yêu cầu dự đoán đi qua mã API thật, mỗi đơn vị một người dùng giả lập."""
    os.environ.setdefault("ROP_API_AUTOSTART", "0")
    from fastapi.testclient import TestClient

    from services.api.app import auth
    from services.api.app.main import create_app
    app = create_app(mongo_uri, db_name, "", rate_limit=10 ** 9, queue=queue)
    head = {o: {"Authorization": "Bearer " + auth.mint(f"replay_{o}", 1, 86400)} for o in orgs}

    def post(org, ids):
        r = TestClient(app).post("/predict", headers=head[org], json={"image_ids": ids})
        if r.status_code != 202:
            raise RuntimeError(f"/predict trả {r.status_code}: {r.text}")
        return r.json()["job_id"]
    return post


def load_items(speed, sample, seed_dir):
    from services.ropctl.__main__ import read
    from services.ropctl.plan import schedule
    images = read(f"{seed_dir}/images.ndjson")
    cases = [{**c, "exam_date": c["exam_date"]["$date"]} for c in read(f"{seed_dir}/cases.ndjson")]
    return schedule(cases, images, [f"org_{s}" for s in SOURCES], speed, sample)


def run_id(speed):
    return f"e13-{speed:g}-{datetime.now(timezone.utc):%Y%m%dt%H%M%S}".replace("+", "").replace(".", "p")


def atlas():
    """Địa chỉ Atlas; không tự rơi về MongoDB trên máy, vì khi đó hàm Lambda ghi một nơi còn script đọc nơi khác."""
    uri = os.environ.get("MONGO_URI", "")
    if not uri.startswith("mongodb+srv://"):
        raise SystemExit("đặt MONGO_URI là địa chỉ cụm Atlas (mongodb+srv://…) trước")
    return uri


def cmd_run(a):
    from pymongo import MongoClient

    from services.ropctl.replay import load_model, onnx, seed
    run = run_id(a.speed)
    manifest = rows(load_items(a.speed, a.sample, a.seed_dir), run, a.minutes * 60)[:a.images]
    orgs = sorted({r["org"] for r in manifest})
    uri = os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true") if a.local else atlas()
    if not a.local and os.environ.get("AWS_SESSION_TOKEN"):
        raise SystemExit("khóa AWS trong biến môi trường hết hạn sau khoảng 15 phút, giữa lúc đo: dùng hồ sơ tự làm mới (experiments/README.md)")
    db = MongoClient(uri, serverSelectionTimeoutMS=8000)[LOCAL_DB if a.local else DB]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        model = load_model(a.lake, a.model)
        be = Local(f"{tmp}/s3", db, onnx(f"{tmp}/s3", a.lake, model, f"{tmp}/models")) if a.local else Aws(a.bucket)
        try:
            be.check(db.name)
            seed(db, orgs, model)
            info = {"where": "local" if a.local else "aws", "speed": a.speed, "minutes": a.minutes, "sample": a.sample, "model": model["_id"]}
            out = execute(manifest, run, be, db, client(uri, db.name, be.jobs, orgs), a.raw, info)
        finally:
            be.close()
    finish(out)


def finish(out):
    save(out["run"], out)
    s = out["summary"]
    print(json.dumps(s, ensure_ascii=False, indent=1), f"\n{OUT}/{out['run']}.json")
    if any(s["left"].values()) or any(s["dead"].values()):
        print("Hàng đợi còn tin của lần đo:", KEEP)
    if s["missing"] or s["not_ingested"] or any(s["dead"].values()) or any(s["left"].values()):
        sys.exit("lần chạy chưa trọn vẹn: xem missing, not_ingested, dead, left")


def cmd_collect(a):
    from pymongo import MongoClient
    rec = load(f"{a.run}.raw")
    if rec["where"] != "aws":
        raise SystemExit("lần chạy này ở trên máy, không có gì trên AWS để đọc")
    finish(collect(load(f"{a.run}.manifest"), rec, Aws(a.bucket), MongoClient(atlas(), serverSelectionTimeoutMS=8000)[DB]))


def cmd_check(a):
    be = Aws(a.bucket)
    for name in FUNCTIONS.values():
        print(name, "ghi vào", be.fn.get_function_configuration(FunctionName=name)["Environment"]["Variables"].get("MONGO_DB"))
    be.empty(QUIET_S)
    print(f"hàng đợi và DLQ rỗng suốt {QUIET_S} giây")


def cmd_plan(a):
    total = 0
    for speed, minutes, times in ((100, 15, 1), (1000, 10, 1), (5000, 5, 3), (20000, 2, 3)):
        r = rows(load_items(speed, a.sample, a.seed_dir), "x", minutes * 60)
        usd = expected(len(r), a.sample) * times
        total += usd
        print(f"{speed:>6}× {minutes:>3} phút × {times} lần: {len(r)} ảnh, {len({x['case_id'] for x in r})} ca mỗi lần, dày nhất {busiest([x['at'] for x in r])} ảnh/phút, "
              f"{sum(os.path.getsize(p) for p in _files(r, a.raw)) / 1e6 * times:.0f} MB, {usd:.3f} USD")
    print(f"tổng dự kiến {total:.2f} USD theo giá niêm yết, chưa trừ hạn mức miễn phí")


def _files(manifest, raw):
    from spark.qc.paths import local_path
    return [local_path(raw, r["source"], r["path"]) for r in manifest]


def cmd_report(a):
    for p in sorted(glob.glob(f"{OUT}/e13-*.json")):
        if p.endswith((".manifest.json", ".raw.json")):
            continue
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        s, e = d["summary"], d["summary"]["latency_s"]["end_to_end"] or {}
        usd = s["usd_per_1000_cases"]
        print(f"{d['where']} {d['speed']:g}×: {s['images']} ảnh, gửi dày nhất {s['sent_peak_per_min']}/phút, xong dày nhất {s['predicted_peak_per_min']}/phút, "
              f"trễ p50 {e.get('p50')} s, p95 {e.get('p95')} s, hàng đợi dài nhất {s['queue_max']}, xả {s['drain_s']} s, thiếu {s['missing']}, "
              f"{'—' if usd is None else f'{usd:.3f}'} USD/1.000 ca{'' if d.get('logs_complete', True) else ' (nhật ký thiếu, chi phí thấp hơn thật)'}")


def cmd_clean(a):
    """Chỉ xóa những gì manifest của lần chạy ghi lại, và chỉ khi hàng đợi đã rỗng. Không có --delete thì chỉ đếm."""
    import boto3
    from pymongo import MongoClient
    manifest = load(f"{a.run}.manifest")
    keys, ids = objects(a.run, manifest), [r["image_id"] for r in manifest if "image_id" in r]
    Aws(a.bucket).empty(QUIET_S)                                           # còn tin thì ảnh có thể được nạp lại sau khi đã xóa
    c = MongoClient(atlas(), serverSelectionTimeoutMS=8000)
    if c[REAL_DB].images.count_documents({"_id": {"$in": ids}}, limit=1):
        raise SystemExit(f"có mã ảnh nằm trong {REAL_DB}, không xóa gì")
    db, q = c[DB], {"image_ids": {"$in": ids}}
    print(f"{len(keys)} object trong S3; {DB}: {db.images.count_documents({'_id': {'$in': ids}})} ảnh, "
          f"{db.predictions.count_documents({'image_id': {'$in': ids}})} dự đoán, {db.jobs.count_documents(q)} job")
    if not a.delete:
        return print("chưa xóa gì; thêm --delete để xóa")
    s3 = boto3.client("s3")
    for i in range(0, len(keys), 1000):
        r = s3.delete_objects(Bucket=a.bucket, Delete={"Objects": [{"Key": k} for k in keys[i:i + 1000]], "Quiet": True})
        if r.get("Errors"):
            raise SystemExit(f"{len(r['Errors'])} object chưa xóa được")
    n = [db.images.delete_many({"_id": {"$in": ids}}), db.predictions.delete_many({"image_id": {"$in": ids}}), db.jobs.delete_many(q)]
    print("đã xóa", len(keys), "object và", [x.deleted_count for x in n], "ảnh, dự đoán, job")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "run", "collect", "check", "report", "clean"):
        s = sub.add_parser(name)
        s.add_argument("--raw", default="data/raw")
        s.add_argument("--seed-dir", default="seed/rop_ops")
        s.add_argument("--sample", type=float, default=1.0, help="tỉ lệ ảnh gửi dự đoán")
        s.add_argument("--bucket")
        if name == "run":
            s.add_argument("--local", action="store_true")
            s.add_argument("--speed", type=float, required=True)
            s.add_argument("--minutes", type=float, required=True, help="chỉ phát đoạn đầu của lịch")
            s.add_argument("--images", type=int, help="tối đa bao nhiêu ảnh")
            s.add_argument("--model", default="densenet121.ra_in1k")
            s.add_argument("--lake", default="work/lake")
        if name in ("clean", "collect"):
            s.add_argument("--run", required=True)
        if name == "clean":
            s.add_argument("--delete", action="store_true")
    a = p.parse_args(argv)
    if a.cmd == "run" and a.local == bool(a.bucket) or a.cmd in ("clean", "collect", "check") and not a.bucket:
        p.error("run cần đúng một trong --local và --bucket; collect, check, clean cần --bucket")
    {"plan": cmd_plan, "run": cmd_run, "collect": cmd_collect, "check": cmd_check, "report": cmd_report, "clean": cmd_clean}[a.cmd](a)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
