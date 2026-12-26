"""E8, phần Spark: giết job đồng bộ J1 giữa chừng (đề tài §7.1, O3). Dữ liệu tổng hợp, database nháp `rop_e8s_*`, warehouse tạm trong container.

    docker compose -f docker/compose.yaml run --rm --no-deps spark python3 -m experiments.e8_spark

Mỗi lần thử: đồng bộ 3.000 document, sửa 600 và thêm 400, chạy lại rồi giết cả Python lẫn JVM (SIGKILL) ở một điểm (tệp dữ liệu đầu tiên xuất hiện; đang commit; trước khi ghi watermark), đọc bảng ngay sau đó, chạy lại job
và so với MongoDB. `J1` là mã của hệ thống (MERGE vào Iceberg, watermark ghi sau). `Parquet nối thêm` là bản không có ACID để đối chiếu: đọc cùng
khoảng, ghi thêm tệp vào thư mục, rồi ghi watermark. Cuối cùng thử bộ kiểm đầu ra Colab với thư mục ghi dở. Kết quả ghi vào `work/e8/spark.json`.
"""
import glob
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from pymongo import MongoClient, UpdateOne, monitoring

MONGO = os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")
OUT, WAREHOUSE, T0 = "work/e8", "/tmp/e8_warehouse", datetime(2026, 12, 1, tzinfo=timezone.utc)
N, CHANGED, ADDED, REPEATS = 3000, 600, 400, 3
WRITERS = {"iceberg": "J1", "parquet": "Parquet nối thêm"}
POINTS = {"file": "đang ghi tệp dữ liệu", "commit": "lúc commit", "watermark": "đã commit, chưa ghi watermark"}
TRIALS = [(w, p, r) for w, ps in (("iceberg", ("file", "commit", "watermark")), ("parquet", ("file", "commit", "watermark"))) for p in ps for r in range(REPEATS)]


# Tệp nào xuất hiện thì giết. Parquet: tác vụ ghi vào _temporary, tới lúc commit mới dời từng tệp ra thư mục bảng
WATCHED = {"iceberg": {"file": "data/**/*.parquet", "commit": "metadata/snap-*.avro"}, "parquet": {"file": "_temporary/**/*.parquet", "commit": "*.parquet"}}


def name(trial):
    return "{}_{}_{}".format(*trial)


def doc(i, version, at=T0):
    return {"_id": hashlib.sha256(str(i).encode()).hexdigest(), "source": ("a", "b", "c")[i % 3], "org_id": "o", "case_id": f"c{i // 4}", "width": 640, "height": 480,
            "bytes": 1000 + i, "format": "jpeg", "labels": {"raw": {"v": version}, "unified": {"rop_binary": i % 2, "mapping_version": "none"}},
            "qc": {"flags": []}, "also_seen_at": [], "status": f"v{version}", "source_path": f"{i}.jpg", "updated_at": at + timedelta(milliseconds=i)}


def spark_session():
    from spark.common import mongo
    spark = (mongo.SparkSession.builder.master("local[2]").config("spark.driver.memory", "1g").config("spark.sql.shuffle.partitions", "8")
             .config("spark.sql.catalog.local.warehouse", WAREHOUSE).config("spark.ui.enabled", "false")
             .config("spark.mongodb.read.connection.uri", MONGO).config("spark.mongodb.write.connection.uri", MONGO).getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def append_parquet(spark, client, db, path):
    """Đồng bộ không có ACID: cùng khoảng đọc và cùng thứ tự với J1, chỉ khác cách ghi."""
    from spark.common import mongo
    from spark.jobs import j1_sync
    pipe, hi = j1_sync.window(client[db].sync_state.find_one({"_id": "images"}), datetime.now(timezone.utc))
    src = mongo.read(spark, "images", pipe, j1_sync.SCHEMA, db=db).cache()
    if src.count():
        src.repartition(16).write.mode("append").parquet(path)
    client[db].sync_state.update_one({"_id": "images"}, {"$set": {"watermark": hi}}, upsert=True)


def place(writer, trial):
    return f"{WAREHOUSE}/e8/{name(trial)}" if writer == "iceberg" else f"/tmp/e8_parquet/{name(trial)}"


def write(spark, client, trial):
    from spark.jobs import j1_sync
    db = f"rop_e8s_{name(trial)}"
    if trial[0] == "iceberg":
        return j1_sync.sync(spark, client, db=db, table=f"local.e8.{name(trial)}")
    return append_parquet(spark, client, db, place("parquet", trial))


def rows(spark, trial):
    """[(ảnh, phiên bản)] mà người đọc bảng thấy lúc này."""
    if trial[0] == "iceberg":
        t = spark.table(f"local.e8.{name(trial)}")
    else:
        t = spark.read.parquet(place("parquet", trial))
    return [(r[0], r[1]) for r in t.select("_id", "status").collect()]


def orphans(spark, trial):
    """Tệp dữ liệu Iceberg nằm trên đĩa mà không snapshot nào dùng."""
    used = {r[0].rsplit("/", 1)[1] for r in spark.table(f"local.e8.{name(trial)}.all_files").select("file_path").collect()}
    return sum(os.path.basename(p) not in used for p in glob.glob(f"{place('iceberg', trial)}/data/**/*.parquet", recursive=True))


def judge(got, v1, v2, writer):
    """Người đọc thấy gì: "trước", "sau", hay lẫn lộn. Với Parquet nối thêm, bản cũ vẫn nằm đó nên lấy bản mới nhất của mỗi ảnh rồi mới so."""
    dup = len(got) - len(set(got)) if writer == "parquet" else len(got) - len({i for i, _ in got})
    latest = {}
    for i, v in got:
        latest[i] = max(v, latest.get(i, ""))
    view = "trước" if latest == v1 else "sau" if latest == v2 else "lẫn lộn"
    return view, dup


def j1_lag():
    from spark.jobs.j1_sync import LAG
    return LAG.total_seconds()


# ---------- job bị giết ----------

def die():
    os.killpg(os.getpgid(0), signal.SIGKILL)


class AtWatermark(monitoring.CommandListener):
    def started(self, e):
        if e.command_name == "update" and e.command.get("update") == "sync_state":
            die()

    def succeeded(self, e):
        pass

    failed = succeeded


def watch(folder, pattern):
    """Chết ngay khi có tệp mới khớp `pattern` trong bảng."""
    old = set(glob.glob(f"{folder}/{pattern}", recursive=True))

    def loop():
        while True:
            if set(glob.glob(f"{folder}/{pattern}", recursive=True)) - old:
                die()
            time.sleep(0.001)
    threading.Thread(target=loop, daemon=True).start()


def victim(writer, point, n):
    trial = (writer, point, int(n))
    spark = spark_session()
    client = MongoClient(MONGO, event_listeners=[AtWatermark()] if point == "watermark" else [])
    if point in WATCHED[writer]:
        watch(place(writer, trial), WATCHED[writer][point])
    write(spark, client, trial)
    sys.exit("job chạy xong mà không bị giết")


def kill_one(trial):
    p = subprocess.Popen([sys.executable, "-m", "experiments.e8_spark", "victim", *map(str, trial)], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    err = p.communicate()[1]
    if p.returncode != -signal.SIGKILL:
        raise RuntimeError(f"{name(trial)}: mã {p.returncode}\n{err[-2000:]}")


# ---------- đầu ra Colab ghi dở ----------

def colab_gate(base="/tmp/e8_colab"):
    """Các trạng thái mà một phiên Colab mất giữa chừng có thể để lại. Trả lý do từ chối; None nghĩa là được nhận."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    from spark.jobs.j1_colab import check, sha256_file

    def make(folder, seed, complete=True):
        d = f"{base}/{folder}/pv=pv-0.1/backbone=m"
        os.makedirs(d)
        ids = [hashlib.sha256(f"{seed}{i}".encode()).hexdigest() for i in range(200)]
        pq.write_table(pa.table({"image_id": ids, "backbone_version": ["m"] * 200, "preprocess_version": ["pv-0.1"] * 200, "dim": pa.array([4] * 200, pa.int32()),
                                 "vec": [[float(i), 0.0, 1.0, 2.0] for i in range(200)], "pretrained": [True] * 200}), f"{d}/part-000.parquet")
        with open(f"{d}/_manifest.json", "w", encoding="utf-8") as f:
            json.dump({"kind": "embedding", "complete": complete, "parquet_sha256": sha256_file(f"{d}/part-000.parquet"), "n": 200, "dim": 4, "backbone_version": "m",
                       "preprocess_version": "pv-0.1", "image_ids_sha256": hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest()}, f)
        return d
    shutil.rmtree(base, ignore_errors=True)
    out = {}
    for case in ("đủ", "chưa có manifest", "parquet chép dở", "parquet mới, manifest cũ", "chưa chạy đủ shard"):
        d = make(hashlib.sha256(case.encode()).hexdigest()[:8], 1, complete=case != "chưa chạy đủ shard")
        if case == "chưa có manifest":
            os.remove(f"{d}/_manifest.json")
        if case == "parquet chép dở":
            os.truncate(f"{d}/part-000.parquet", os.path.getsize(f"{d}/part-000.parquet") // 2)
        if case == "parquet mới, manifest cũ":
            shutil.copy(f"{make('moi', 2)}/part-000.parquet", f"{d}/part-000.parquet")
        m, why = check(d)
        out[case] = None if m else why
    shutil.rmtree(base, ignore_errors=True)
    return out


def main():
    cl = MongoClient(MONGO)
    v1 = [doc(i, 1) for i in range(N)]
    touched = [*range(CHANGED), *range(N, N + ADDED)]
    want1 = {d["_id"]: "v1" for d in v1}
    want2 = {**want1, **{doc(i, 2)["_id"]: "v2" for i in touched}}
    dbs = [f"rop_e8s_{name(t)}" for t in TRIALS]
    out, t0 = [], time.perf_counter()
    try:
        spark = spark_session()
        for t, db in zip(TRIALS, dbs):
            cl.drop_database(db)
            cl[db].images.insert_many(v1)
            write(spark, cl, t)
            v2 = [doc(i, 2, datetime.now(timezone.utc)) for i in touched]                 # sau watermark của lần đồng bộ đầu
            cl[db].images.bulk_write([UpdateOne({"_id": d["_id"]}, {"$set": {k: v for k, v in d.items() if k != "_id"}}, upsert=True) for d in v2])
        spark.stop()
        time.sleep(j1_lag() + 5)                                  # J1 chỉ đọc document cũ hơn LAG
        print(f"chuẩn bị {time.perf_counter() - t0:.0f} s", flush=True)
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(kill_one, TRIALS))
        print(f"giết xong {time.perf_counter() - t0:.0f} s", flush=True)
        spark = spark_session()
        for t in TRIALS:
            now = rows(spark, t)
            seen, dup1 = judge(now, want1, want2, t[0])
            left = len(glob.glob(f"{place('parquet', t)}/_temporary/**/*.parquet", recursive=True)) if t[0] == "parquet" else None
            write(spark, cl, t)
            end, dup2 = judge(rows(spark, t), want1, want2, t[0])
            out.append({"writer": WRITERS[t[0]], "point": POINTS[t[1]], "after_kill": seen, "new_rows_after_kill": sum(v == "v2" for _, v in now),
                        "temp_files_left": left, "dup_after_kill": dup1, "after_rerun": end, "dup_after_rerun": dup2,
                        "orphan_files": orphans(spark, t) if t[0] == "iceberg" else None})
        spark.stop()
    finally:
        for db in dbs:
            cl.drop_database(db)
    table = {}
    for r in out:
        table.setdefault((r["writer"], r["point"]), []).append(r)
    for (w, p), rs in table.items():
        print(f"{w} | {p} | {len(rs)} lần | ngay sau khi giết: {dict(Counter(r['after_kill'] for r in rs))}, "
              f"dòng mới {[r['new_rows_after_kill'] for r in rs]}, tệp tạm {[r['temp_files_left'] for r in rs]} | chạy lại: {dict(Counter(r['after_rerun'] for r in rs))}, "
              f"dòng trùng {[r['dup_after_rerun'] for r in rs]}, tệp mồ côi {[r['orphan_files'] for r in rs]}")
    gate = colab_gate()
    print(json.dumps(gate, ensure_ascii=False, indent=1))
    os.makedirs(OUT, exist_ok=True)
    with open(f"{OUT}/spark.json", "w", encoding="utf-8") as f:
        json.dump({"at": datetime.now(timezone.utc).isoformat(), "seconds": time.perf_counter() - t0, "documents": N, "changed": CHANGED, "added": ADDED,
                   "rows": out, "colab": gate}, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    if sys.argv[1:2] == ["victim"]:
        victim(*sys.argv[2:])
    else:
        main()
