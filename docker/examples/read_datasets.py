"""Kiểm tra Spark đọc được MongoDB và ghi được bảng Iceberg.

Chạy:  docker compose -f docker/compose.yaml exec spark spark-submit docker/examples/read_datasets.py
"""
import os

from pyspark.sql import SparkSession

uri = os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")
spark = SparkSession.builder.appName("read-datasets").getOrCreate()

df = (spark.read.format("mongodb")
      .option("connection.uri", uri)
      .option("database", "rop_ops")
      .option("collection", "datasets")
      .load())
rows = df.select("_id", "name").orderBy("_id").collect()
for r in rows:
    print(r["_id"], r["name"])
print("datasets:", len(rows))

spark.sql("CREATE NAMESPACE IF NOT EXISTS local.smoke")
df.select("_id", "name").writeTo("local.smoke.datasets").createOrReplace()
print("iceberg rows:", spark.table("local.smoke.datasets").count())

# Tệp Parquet nhỏ cho bước kiểm tra R/Quarto (thư mục work/ không đưa lên git)
os.makedirs("work", exist_ok=True)
df.select("_id", "name").toPandas().to_parquet("work/hello.parquet", index=False)
print("wrote work/hello.parquet")
spark.stop()
