"""Kiểm tra bộ đo: một job mẫu (đếm ảnh theo nguồn từ Parquet bằng Pandas), 5 lần."""
import pandas as pd

from experiments.bench import Bench, print_table


def job():
    df = pd.read_parquet("work/stats/r/images.parquet")
    return {"rows_out": len(df.groupby("source").size())}


if __name__ == "__main__":
    b = Bench("smoke", "1x", note="kiểm tra bộ đo")
    b.measure("pandas", job)
    print_table(b.summary())
