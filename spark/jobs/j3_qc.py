"""J3: chỉ số chất lượng ảnh `<catalog>.silver.image_qc` cho mọi ảnh trong `<catalog>.bronze.images`.

Đọc bytes và tính chỉ số trong executor bằng mapInPandas (spark/qc/measure.py); ảnh không giải mã được
vẫn có một dòng, chỉ số null và cờ `decode_failed`. Prototype đọc tệp gốc ở LANDING_DIR (vai trò landing/,
mặc định data/raw/<nguồn>/extracted); trên AWS đọc object bronze theo sha256 (pixel như bản gốc).
    spark-submit spark/jobs/j3_qc.py
"""
import os
import sys

import pandas as pd
from pyspark.sql import SparkSession, types as T

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from spark.qc.measure import measure  # noqa: E402

CATALOG = os.environ.get("ROP_CATALOG", "local")
RAW = os.environ.get("RAW_DIR", "data/raw")
OUT = T.StructType([
    T.StructField("_id", T.StringType()), T.StructField("source", T.StringType()),
    T.StructField("width", T.IntegerType()), T.StructField("height", T.IntegerType()),
    T.StructField("brightness", T.DoubleType()), T.StructField("contrast", T.DoubleType()),
    T.StructField("blur_lapvar", T.DoubleType()), T.StructField("fov_ratio", T.DoubleType()),
    T.StructField("flags", T.ArrayType(T.StringType())), T.StructField("qc_version", T.StringType()),
])


def local_path(raw, source, source_path):
    """Đường dẫn tệp trên máy ứng với key ở landing/source=<nguồn>/.
    Bản giải nén Ostrava lồng thư mục images_stack_without_captions hai lần."""
    base = os.path.join(raw, source, "extracted")
    if source == "ostrava" and source_path.startswith("images_stack_without_captions/"):
        source_path = "images_stack_without_captions/" + source_path
    return os.path.join(base, source_path)


def _measure_batches(raw):
    def run(it):
        for pdf in it:
            rows = []
            for i, src, sp in zip(pdf["_id"], pdf["source"], pdf["source_path"]):
                try:
                    with open(local_path(raw, src, sp), "rb") as f:
                        data = f.read()
                except OSError:
                    data = b""                                   # thiếu tệp: coi như không giải mã được
                rows.append({"_id": i, "source": src, **measure(data)})
            yield pd.DataFrame(rows, columns=OUT.fieldNames())
    return run


def build(spark, images, raw=RAW, partitions=16):
    src = images.select("_id", "source", "source_path").repartition(partitions, "_id")
    return src.mapInPandas(_measure_batches(raw), OUT)


def main():
    spark = SparkSession.builder.appName("j3-qc").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    out = build(spark, spark.table(f"{CATALOG}.bronze.images"))
    spark.sql(f"CREATE NAMESPACE IF NOT EXISTS {CATALOG}.silver")
    out.writeTo(f"{CATALOG}.silver.image_qc").createOrReplace()
    t = spark.table(f"{CATALOG}.silver.image_qc")
    print("silver.image_qc:", t.count(), "dòng; không giải mã được:", t.where("array_contains(flags, 'decode_failed')").count())
    spark.stop()


if __name__ == "__main__":
    main()
