"""Phần của E5 không cần Spark: giá, so kết quả, cách gom số đo."""
from types import SimpleNamespace

import pytest

from experiments import e5_layouts as e


def test_cost_has_a_minimum_per_query():
    assert e.cost(0) == e.cost(e.MIN_BYTES) == pytest.approx(50)   # 10 MB × 5 USD/TB × một triệu truy vấn
    assert e.cost(10**9) == pytest.approx(5000)


def test_signature_ignores_order_but_not_duplicates():
    assert e.signature([(1, "a"), (2, None)]) == e.signature([(2, None), (1, "a")])
    assert e.signature([(1,)]) != e.signature([(1,), (1,)])


def fake(monkeypatch, answers=lambda layout, q: [(q,)], cost_of=lambda layout, q: 100):
    """Spark giả: mỗi truy vấn cộng số byte đã định vào bộ đếm; ghi lại thứ tự cách lưu."""
    state = SimpleNamespace(layout=None, total=0, order=[])

    def table(name):
        def view(_):
            state.layout = name
            state.order.append(name)
        return lambda: SimpleNamespace(createOrReplaceTempView=view)

    def sql(q):
        def collect():
            state.total += cost_of(state.layout, q)
            return answers(state.layout, q)
        return SimpleNamespace(collect=collect)
    monkeypatch.setattr(e, "bytes_read", lambda spark: state.total)
    return state, SimpleNamespace(sql=sql), {k: table(k) for k in e.LAYOUTS}


def test_measure_counts_bytes_per_query_and_skips_warmup(monkeypatch):
    seen = {}

    def cost_of(layout, q):
        seen[layout, q] = seen.get((layout, q), 0) + 1
        return 10**9 if seen[layout, q] <= e.WARMUP else 1000 * (e.LAYOUTS.index(layout) + 1) + (q == "B") + 500 * (seen[layout, q] == e.WARMUP + 2)     # các vòng khởi động đọc nhiều, phải bị bỏ
    state, spark, opens = fake(monkeypatch, cost_of=cost_of)
    out = e.measure(spark, opens, {"a": ("A", None, None), "b": ("B", None, None)})
    assert out["csv"]["a"]["bytes"] == 1000 and out["iceberg_gop"]["b"]["bytes"] == 1000 * len(e.LAYOUTS) + 1
    assert out["csv"]["a"]["bytes_spread"] == 500                  # một lần đọc nhiều hơn không kéo trung vị lên
    assert out["csv"]["a"]["min_s"] <= out["csv"]["a"]["median_s"] <= out["csv"]["a"]["max_s"]
    assert set(seen.values()) == {e.WARMUP + e.REPEATS}
    first = state.order[0::2 * len(e.LAYOUTS)]
    assert set(first) == {e.LAYOUTS[0], e.LAYOUTS[-1]}             # đổi chiều mỗi vòng


def test_measure_stops_when_a_layout_disagrees(monkeypatch):
    _, spark, opens = fake(monkeypatch, answers=lambda layout, q: [(1 if layout == "iceberg_gop" else 2,)])
    with pytest.raises(SystemExit, match="kết quả khác"):
        e.measure(spark, opens, {"a": ("A", None, None)})


def test_measure_stops_on_an_empty_answer(monkeypatch):
    _, spark, opens = fake(monkeypatch, answers=lambda layout, q: [])
    with pytest.raises(SystemExit, match="không ra dòng nào"):
        e.measure(spark, opens, {"a": ("A", None, None)})


def test_needed_reads_only_wanted_columns_and_row_groups(tmp_path):
    pa = pytest.importorskip("pyarrow")
    import pyarrow.parquet as pq
    paths = []
    for i, src in enumerate(("a", "b")):
        t = pa.table({"source": [src] * 200, "id": [f"{i}{k:04}" for k in range(200)], "x": [float(k) for k in range(200)]})
        paths.append(str(tmp_path / f"{src}.parquet"))
        pq.write_table(t, paths[-1], row_group_size=100)
    m = [pq.ParquetFile(p).metadata for p in paths]
    foot = [x.serialized_size for x in m]
    col = lambda f, g, c: m[f].row_group(g).column(c).total_compressed_size        # noqa: E731
    every = [sum(col(f, g, c) for g in (0, 1) for c in range(3)) for f in (0, 1)]
    assert e.needed(paths, None, None, True) == e.needed(paths, None, None, False) == sum(every) + sum(foot)
    assert e.needed(paths, {"x"}, None, True) == sum(col(f, g, 2) for f in (0, 1) for g in (0, 1)) + sum(foot)
    assert e.needed(paths, None, ("source", "b"), False) == every[1] + foot[1]      # Iceberg không mở tệp bị loại
    assert e.needed(paths, None, ("source", "b"), True) == every[1] + sum(foot)
    assert e.needed(paths, {"id"}, ("id", "10150"), False) == col(1, 1, 1) + foot[1]
