"""E3 bản cục bộ (đề tài §7.1): cùng một job trên Pandas, DuckDB, Polars và Spark 1 nút, ở 1× và 10×.

Job = QC tổng hợp + Q2, trên ảnh dùng được (status = ingested):
  qc: theo nguồn × thiết bị: số ảnh, trung vị độ nét (blur_lapvar), trung bình và tối đa độ sáng
  q2: theo nguồn × thiết bị × rop_binary: số ảnh, số ảnh đã điều trị, số ảnh plus
Mọi engine đọc cùng tệp Parquet phẳng (tạo một lần, ngoài phần đo) và phải ra cùng kết quả (cột `check`).
Pandas chạy một luồng; DuckDB, Polars và Spark (local[*]) dùng mọi nhân của container.
SparkSession có sẵn suốt lần đo nên peak_rss_mb của mọi engine đều gồm JVM: không dùng cột này để so bộ nhớ.
Polars cảnh báo fork khi Spark khởi chạy tiến trình con; tiến trình con chạy exec ngay (fork_exec), không chạy
mã Polars nên không bị treo.
Cần chạy trước: python3 -m experiments.make_scaled 1 10

    python3 -m experiments.e3_engines [1 10]
"""
import glob
import os
import sys

import duckdb
import pandas as pd
import polars as pl
from pyspark.sql import functions as F

from experiments.bench import Bench, print_table
from spark.common.mongo import session

UNKNOWN = "(không rõ)"


def flat_path(s):
    return f"work/bench/flat_{s}x.parquet"


def make_flat(spark, s):
    p = flat_path(s)
    if not glob.glob(f"{p}/*.parquet"):
        (spark.read.parquet(f"work/bench/images_{s}x.parquet")
         .select("source", F.coalesce("device", F.lit(UNKNOWN)).alias("device"), "status",
                 F.col("labels.unified.rop_binary").alias("rop_binary"),
                 F.col("labels.unified.treated").alias("treated"),
                 (F.col("labels.unified.plus_status") == "plus").alias("plus"),
                 F.col("qc.blur_lapvar").alias("blur"), F.col("qc.brightness").alias("brightness"))
         .coalesce(1).write.mode("overwrite").parquet(p))
    return f"{p}/*.parquet"


def run_pandas(path):
    df = pd.read_parquet(glob.glob(path)[0])
    df = df[df.status == "ingested"]
    qc = (df.groupby(["source", "device"], dropna=False).agg(n=("blur", "size"), blur_med=("blur", "median"),
                                              bright_mean=("brightness", "mean"), bright_max=("brightness", "max"))
          .reset_index())
    d = df.assign(treated=df.treated.astype("boolean").fillna(False).astype(int),
                  plus=df.plus.astype("boolean").fillna(False).astype(int))
    q2 = (d.groupby(["source", "device", "rop_binary"], dropna=False)
          .agg(images=("plus", "size"), treated=("treated", "sum"), plus=("plus", "sum")).reset_index())
    return list(qc.itertuples(index=False)), list(q2.itertuples(index=False))


def run_duckdb(path):
    con = duckdb.connect()
    con.execute(f"create temp view t as select * from read_parquet('{path}') where status = 'ingested'")
    qc = con.execute("""select source, device, count(*), median(blur), avg(brightness), max(brightness)
                        from t group by all""").fetchall()
    q2 = con.execute("""select source, device, rop_binary, count(*), sum(coalesce(treated, false)::int),
                               sum(coalesce(plus, false)::int) from t group by all""").fetchall()
    con.close()
    return qc, q2


def run_polars(path):
    lf = pl.scan_parquet(path).filter(pl.col("status") == "ingested")
    qc = (lf.group_by("source", "device")
          .agg(pl.len(), pl.col("blur").median(), pl.col("brightness").mean().alias("bright_mean"), pl.col("brightness").max().alias("bright_max"))
          .collect().rows())
    q2 = (lf.group_by("source", "device", "rop_binary")
          .agg(pl.len(), pl.col("treated").fill_null(False).cast(pl.Int64).sum().alias("treated"),
               pl.col("plus").fill_null(False).cast(pl.Int64).sum())
          .collect().rows())
    return qc, q2


def run_spark(spark, path):
    df = spark.read.parquet(path).where(F.col("status") == "ingested")
    qc = (df.groupBy("source", "device")
          .agg(F.count("*"), F.expr("percentile(blur, 0.5)"), F.avg("brightness"), F.max("brightness")).collect())
    q2 = (df.groupBy("source", "device", "rop_binary")
          .agg(F.count("*"), F.sum(F.coalesce("treated", F.lit(False)).cast("int")),
               F.sum(F.coalesce("plus", F.lit(False)).cast("int"))).collect())
    return qc, q2


def signature(qc, q2):
    def norm(rows):
        out = []
        for r in rows:
            vals = []
            for v in r:
                v = v.item() if hasattr(v, "item") else v
                if isinstance(v, bool):
                    v = int(v)
                if isinstance(v, float):
                    # Pandas giữ cột số nguyên có giá trị rỗng ở dạng float (0.0); so theo giá trị
                    v = None if v != v else int(v) if v.is_integer() else round(v, 4)
                vals.append(v)
            out.append(repr(tuple(vals)))
        return sorted(out)
    return repr((norm(qc), norm(q2)))


def main(scales):
    spark = session("e3")
    spark.sparkContext.setLogLevel("ERROR")
    for s in scales:
        path = make_flat(spark, s)
        b = Bench("E3", f"{s}x", note="dữ liệu nhân bản chỉ dùng đo; cùng tệp Parquet phẳng cho mọi engine")
        sigs = {}
        engines = {"pandas": lambda: run_pandas(path), "duckdb": lambda: run_duckdb(path),
                   "polars": lambda: run_polars(path), "spark": lambda: run_spark(spark, path)}
        for name, fn in engines.items():
            def job(name=name, fn=fn):
                qc, q2 = fn()
                sigs[name] = signature(qc, q2)
                return {"rows_out": len(qc) + len(q2)}
            b.measure(name, job, threads=1 if name == "pandas" else os.cpu_count())
        ref = sigs["pandas"]
        for name in engines:
            b.tag(name, check="giống" if sigs[name] == ref else "KHÁC")
        print(f"\n== E3 {s}x")
        print_table(b.summary())
        bad = [k for k, v in sigs.items() if v != ref]
        if bad:
            print("khác pandas:", bad)
    spark.stop()


if __name__ == "__main__":
    main([int(x) for x in sys.argv[1:]] or [1, 10])
