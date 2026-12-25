"""Số liệu vận hành cho trang quản trị: tình trạng từng phần, job suy luận, dữ liệu và pipeline. Không trả mã ca, mã ảnh hay mã bệnh nhân."""
import logging
import time
from datetime import timedelta

from services.api.app.access import acting, names_in, record, transact, ts
from services.api.app.registry import Refused, current

log = logging.getLogger("api")
ZONE = "+07:00"                  # ngày của biểu đồ theo giờ Việt Nam
SHOWN = 100
OPEN, RETRY = ("queued", "running"), ("failed", "cancelled")
IS_REAL = {"$ne": ["$simulated", True]}
SENT = {"$ifNull": ["$queued_at", "$created_at"]}          # job chạy lại thì tính từ lần gửi sau


def timed(fn):
    t = time.perf_counter()
    out = fn()
    return out, round((time.perf_counter() - t) * 1000, 1)


# ---------- hạ tầng

def _redis(cache):
    if cache.r is None:
        return {"id": "redis", "state": "off"}
    got, ms = timed(lambda: cache._do(lambda r: (r.dbsize(), r.info("memory"), r.info("server"))))
    if got is None:
        return {"id": "redis", "state": "down"}
    keys, memory, server = got
    return {"id": "redis", "state": "ok", "ms": ms, "version": server.get("redis_version"), "keys": keys, "bytes": memory.get("used_memory"), "max_bytes": memory.get("maxmemory") or None}


def _queue(queue):
    if queue is None:
        return {"id": "queue", "state": "off"}
    try:
        return {"id": "queue", "state": "ok", **queue.stats()}
    except Exception:
        log.exception("không đọc được số tin của hàng đợi")
        return {"id": "queue", "state": "down"}


def _model(db):
    m = current(db)[0]
    if m is None:
        return {"id": "model", "state": "off"}
    return {"id": "model", "state": "limited" if m.get("simulated", True) or not m.get("onnx_file") else "ok", "name": m["_id"]}


def _locks(cache):
    def read(r):
        out = []
        for k in r.scan_iter("lock:*", count=500):
            left = r.pttl(k)
            if left > 0:
                out.append({"name": k[len("lock:"):], "ttl_s": round(left / 1000)})
        return sorted(out, key=lambda x: x["name"])[:SHOWN]
    return cache._do(read)


def _collection(db, name):
    s = next(db[name].aggregate([{"$collStats": {"storageStats": {}}}]))["storageStats"]
    return {"name": name, "docs": s["count"], "bytes": s["size"], "stored": s["storageSize"], "indexes": s["totalIndexSize"]}


def system(db, cache, queue, storage, rate_limit, started):
    _, ms = timed(lambda: db.command("ping"))
    tables = sorted((_collection(db, n) for n in db.list_collection_names() if not n.startswith("system.")), key=lambda x: -(x["stored"] + x["indexes"]))
    return {
        "parts": [
            {"id": "mongo", "state": "ok", "ms": ms, "version": db.client.server_info()["version"], "bytes": sum(t["stored"] + t["indexes"] for t in tables)},
            _redis(cache), _queue(queue),
            {"id": "storage", "state": "off" if storage is None else "set", "kind": "s3" if type(storage).__name__ == "S3Storage" else "local"},
            _model(db),
        ],
        "collections": tables, "locks": _locks(cache), "rate_limit": rate_limit, "started": started, "cache_errors": cache.errors,
    }


# ---------- job

def jobs(db, now, days, org=None, status=None):
    since = now - timedelta(days=days)
    match = {"created_at": {"$gte": since}, **({"org_id": org} if org else {})}
    took = {"$cond": [{"$and": [{"$in": ["$status", ["succeeded", "failed"]]}, {"$ne": [{"$ifNull": ["$finished_at", None]}, None]}]},
                      {"$divide": [{"$subtract": ["$finished_at", SENT]}, 1000]}, None]}
    count = {"n": {"$sum": 1}}
    quant = {"q": {"$percentile": {"input": took, "p": [0.5, 0.95], "method": "approximate"}}}
    got = next(db.jobs.aggregate([{"$match": match}, {"$facet": {
        "status": [{"$group": {"_id": "$status", **count}}],
        "days": [{"$group": {"_id": {"day": {"$dateToString": {"date": "$created_at", "format": "%Y-%m-%d", "timezone": ZONE}}, "status": "$status"}, **count}}],
        "all": [{"$group": {"_id": None, **count, **quant, "images": {"$sum": {"$size": "$image_ids"}}, "simulated": {"$sum": {"$cond": [IS_REAL, 0, 1]}}}}],
        "orgs": [{"$group": {"_id": "$org_id", **count, **quant, "images": {"$sum": {"$size": "$image_ids"}}, "failed": {"$sum": {"$cond": [{"$eq": ["$status", "failed"]}, 1, 0]}}}},
                 {"$sort": {"n": -1, "_id": 1}}],
        "errors": [{"$match": {"status": "failed"}}, {"$group": {"_id": "$error", **count}}, {"$sort": {"n": -1, "_id": 1}}, {"$limit": 10}],
    }}]))
    whole = got["all"][0] if got["all"] else {"n": 0, "images": 0, "simulated": 0, "q": [None, None]}
    by_day = {}
    for r in got["days"]:
        by_day.setdefault(r["_id"]["day"], {})[r["_id"]["status"]] = r["n"]
    local = timedelta(hours=int(ZONE[:3]))
    first, last = (since + local).date(), (now + local).date()
    rows = list(db.jobs.aggregate([
        {"$match": {**match, **({"status": status} if status else {})}}, {"$sort": {"created_at": -1, "_id": 1}}, {"$limit": SHOWN},
        {"$project": {"org_id": 1, "user_id": 1, "task": 1, "status": 1, "model_version": 1, "progress": 1, "error": 1, "simulated": 1, "created_at": 1, "finished_at": 1, "queued_at": 1,
                      "images": {"$size": "$image_ids"}, "reasons": {"$setDifference": [{"$ifNull": ["$results.error", []]}, [None]]}}}]))
    return {
        "days": days, "total": whole["n"], "images": whole["images"], "simulated": whole["simulated"], "p50_s": whole["q"][0], "p95_s": whole["q"][1],
        "by_status": {r["_id"]: r["n"] for r in got["status"]},
        "per_day": [{"day": d.isoformat(), **{s: by_day.get(d.isoformat(), {}).get(s, 0) for s in ("succeeded", "failed", "cancelled", *OPEN)}}
                    for d in (first + timedelta(days=i) for i in range((last - first).days + 1))],
        "orgs": [{"org": r["_id"], "jobs": r["n"], "images": r["images"], "failed": r["failed"], "p50_s": r["q"][0], "p95_s": r["q"][1]} for r in got["orgs"]],
        "errors": [{"error": r["_id"], "jobs": r["n"]} for r in got["errors"]],
        "places": sorted(o for o in db.jobs.distinct("org_id") if o),
        "names": names_in(db, [j["user_id"] for j in rows]),
        "recent": [{"id": j["_id"], "org": j.get("org_id"), "user": j["user_id"], "task": j.get("task") or "predict", "status": j["status"], "images": j["images"],
                    "model_version": j["model_version"], "progress": j["progress"], "error": j.get("error"), "reasons": sorted(map(str, j["reasons"])), "simulated": j.get("simulated", False),
                    "created": ts(j["created_at"]), "took_s": (j["finished_at"] - (j.get("queued_at") or j["created_at"])).total_seconds() if j.get("finished_at") else None,
                    "can": None if j.get("simulated") else "cancel" if j["status"] in OPEN else "retry" if j["status"] in RETRY else None} for j in rows],
    }


def _job(db, s, job_id, allowed):
    j = db.jobs.find_one({"_id": job_id}, session=s)
    if j is None:
        raise Refused(404, "not_found")
    if j.get("simulated"):
        raise Refused(409, "simulated_job")
    if j["status"] not in allowed:
        raise Refused(409, "job_changed")
    return j


def cancel(db, actor, job_id, now):
    """Bên suy luận bỏ qua tin của job đã hủy. Ảnh đã có dự đoán vẫn giữ dự đoán đó. → (job, số ảnh bị bỏ)."""
    def tx(s):
        acting(db, s, actor)
        j = _job(db, s, job_id, OPEN)
        db.jobs.update_one({"_id": job_id}, {"$set": {"status": "cancelled", "finished_at": now, "updated_at": now}}, session=s)
        record(db, s, actor, j.get("org_id"), "job.cancel", job_id, now, {"status": j["status"]}, {"status": "cancelled"})
        return j, len(j["image_ids"]) - len(j.get("results") or [])
    return transact(db, tx)


def reopen(db, actor, job_id, now):
    """Đưa job lỗi hoặc đã hủy về hàng chờ, giữ các ảnh đã xong. → (job, các ảnh phải gửi lại)."""
    def tx(s):
        acting(db, s, actor)
        j = _job(db, s, job_id, RETRY)
        m = db.models.find_one({"_id": j["model_version"]}, {"simulated": 1, "onnx_file": 1}, session=s)
        if m is None or m.get("simulated", True) or not m.get("onnx_file"):
            raise Refused(409, "model_not_servable")
        good = [r for r in j.get("results") or [] if r["error"] is None]
        left = [i for i in j["image_ids"] if i not in {r["image_id"] for r in good}]
        if not left:
            raise Refused(409, "job_changed")
        db.jobs.update_one({"_id": job_id}, {"$set": {"status": "queued", "results": good, "progress": len(good) / len(j["image_ids"]), "error": None,
                                                      "finished_at": None, "queued_at": now, "updated_at": now}}, session=s)
        record(db, s, actor, j.get("org_id"), "job.retry", job_id, now, {"status": j["status"]}, {"status": "queued", "images": len(left)})
        return j, left
    return transact(db, tx)


# ---------- dữ liệu và pipeline

def data(db):
    images = {}
    for r in db.images.aggregate([{"$group": {"_id": {"source": "$source", "status": "$status"}, "n": {"$sum": 1}, "last": {"$max": "$ingested_at"}}}]):
        row = images.setdefault(r["_id"]["source"], {"by_status": {}, "last": None})
        row["by_status"][r["_id"]["status"]] = r["n"]
        row["last"] = max(filter(None, (row["last"], ts(r["last"]))), default=None)
    known = {d["name"]: d for d in db.datasets.find({}, {"name": 1, "title": 1, "license": 1, "num_images": 1, "num_patients": 1})}
    bench = db.pipeline_runs.aggregate([          # chỉ lấy đợt đo mới nhất của mỗi cách
        {"$match": {"kind": "bench", "experiment": {"$ne": "smoke"}}},
        {"$group": {"_id": {"experiment": "$experiment", "scale": "$scale", "config": "$config", "batch": "$batch"}, "runs": {"$sum": 1}, "last": {"$max": "$at"}, "rss_mb": {"$max": "$peak_rss_mb"}, "wrong": {"$max": "$wrong"},
                    "median_s": {"$median": {"input": "$seconds", "method": "approximate"}}}},
        {"$sort": {"last": -1}},
        {"$group": {"_id": {"experiment": "$_id.experiment", "scale": "$_id.scale", "config": "$_id.config"}, "b": {"$first": "$$ROOT"}}},
        {"$replaceWith": {"$mergeObjects": ["$b", {"_id": "$_id"}]}},
        {"$sort": {"_id.experiment": 1, "_id.scale": 1, "median_s": 1}}])
    shared = db.images.aggregate([          # nhóm ảnh gần như trùng, gộp theo những nguồn có mặt trong nhóm; khác nhãn là kết luận của lần ghi `dup_summary` gần nhất
        {"$match": {"dup_group": {"$ne": None}, "status": {"$in": ["ingested", "excluded"]}}},
        {"$group": {"_id": "$dup_group", "sources": {"$addToSet": "$source"}, "n": {"$sum": 1}, "conflict": {"$max": "$dup_summary.label_conflict"}}},
        {"$match": {"n": {"$gte": 2}}}, {"$set": {"sources": {"$sortArray": {"input": "$sources", "sortBy": 1}}}},
        {"$group": {"_id": "$sources", "groups": {"$sum": 1}, "images": {"$sum": "$n"}, "conflicts": {"$sum": {"$cond": ["$conflict", 1, 0]}},
                    "unchecked": {"$sum": {"$cond": [{"$eq": [{"$type": "$conflict"}, "bool"]}, 0, 1]}}}},
        {"$sort": {"groups": -1, "_id": 1}}])
    return {
        "sources": [{"source": s, "title": known.get(s, {}).get("title"), "license": known.get(s, {}).get("license"), "declared": known.get(s, {}).get("num_images"),
                     "images": sum(images.get(s, {"by_status": {}})["by_status"].values()), **images.get(s, {"by_status": {}, "last": None})} for s in sorted({*images, *known})],
        "duplicates": [{"sources": r["_id"], "groups": r["groups"], "images": r["images"], "conflicts": None if r["unchecked"] else r["conflicts"]} for r in shared],
        "version_count": db.data_versions.count_documents({}),
        "versions": [{"id": v["_id"], "created": ts(v["created_at"]), "counts": v["counts"], "commit": v.get("code_commit"), "preprocess": v.get("preprocess_version"),
                      "split": v.get("split_version"), "external": v.get("external_source"), "checksum": v.get("checksum")}
                     for v in db.data_versions.find().sort("created_at", -1).limit(20)],
        "sync": [{"collection": s["_id"], "watermark": ts(s.get("watermark")), "run": s.get("last_run_id"), "read": s.get("last_read"), "updated": ts(s.get("updated_at"))}
                 for s in db.sync_state.find().sort("_id", 1)],
        "bench": [{**b["_id"], "runs": b["runs"], "median_s": b["median_s"], "rss_mb": b["rss_mb"], "wrong": b["wrong"], "last": ts(b["last"])} for b in bench],
    }


RUNS = 50


def _run(r, versions):
    """Một lần chạy pipeline. Phiên bản là của lần này khi nó được tạo trong lúc J8 chạy và trỏ đúng snapshot mà J6 gần nhất trước đó ghi ra.
    Cùng một mã lần chạy có thể chạy tiếp nhiều đợt nên có thể có nhiều J8. J8 lỗi vẫn tính: nó có thể lỗi sau khi đã tạo phiên bản."""
    steps, made, split = r["steps"], [], None
    for s in steps:
        if s["step"] == "j6" and s["status"] == "succeeded":
            split = s["output_snapshot"]
        elif s["step"] == "j8":
            made += [v["_id"] for v in versions if s["started_at"] <= v["created_at"] <= s["ended_at"] and split in (None, v["manifest_snapshot"])]
    hours = [s["vcpu_hours"] for s in steps]
    return {
        "id": r["_id"], "engines": list(dict.fromkeys(s["engine"] for s in steps)), "started": ts(steps[0]["started_at"]), "ended": ts(max(s["ended_at"] for s in steps)),
        "commits": list(dict.fromkeys(s["code_commit"] for s in steps if s.get("code_commit"))), "vcpu_hours": None if None in hours else sum(hours),
        "versions": made,
        "steps": [{"step": s["step"], "attempt": s["attempt"], "status": s["status"], "error": s.get("error"), "started": ts(s["started_at"]), "seconds": s["seconds"],
                   "table": s["output_table"], "rows": s["output_rows"]} for s in steps],
    }


def pipeline(db):
    """Các lần chạy pipeline đã chép từ kho phân tích sang, mới nhất đứng trước. Số tổng tính trên mọi lần, không chỉ những lần được trả."""
    step = {"$match": {"kind": "step"}}
    whole = next(db.pipeline_runs.aggregate([step, {"$group": {"_id": None, "runs": {"$addToSet": "$run_id"}, "steps": {"$sum": 1}, "first": {"$min": "$started_at"}, "copied": {"$max": "$copied_at"},
                                                               "bad": {"$sum": {"$cond": [{"$eq": ["$status", "succeeded"]}, 0, 1]}}}}]), None)
    if whole is None:
        return {"total": 0, "steps": 0, "bad": 0, "first": None, "copied": None, "versions": db.data_versions.count_documents({}), "older_versions": 0, "runs": []}
    versions = list(db.data_versions.find({}, {"created_at": 1, "manifest_snapshot": 1}))
    runs = db.pipeline_runs.aggregate([step, {"$sort": {"started_at": 1}}, {"$group": {"_id": "$run_id", "steps": {"$push": "$$ROOT"}, "at": {"$min": "$started_at"}}}, {"$sort": {"at": -1, "_id": 1}}, {"$limit": RUNS}])
    return {"total": len(whole["runs"]), "steps": whole["steps"], "bad": whole["bad"], "first": ts(whole["first"]), "copied": ts(whole["copied"]),
            "versions": len(versions), "older_versions": sum(v["created_at"] < whole["first"] for v in versions), "runs": [_run(r, versions) for r in runs]}
