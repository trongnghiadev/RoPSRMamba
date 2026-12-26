from experiments import e1_ingest as e1


def call(rid, end, ms, counts='{"updated": 2}', failed=0, init=None, log=True):
    tail = f"\tInit Duration: {init} ms" if init else ""
    out = [{"timestamp": int(end * 1000), "message": f"REPORT RequestId: {rid}\tDuration: {ms} ms\tBilled Duration: {ms} ms{tail}\t\n"}]
    if log:
        out.insert(0, {"timestamp": int(end * 1000), "message": f'[INFO]\t2026-12-26T01:00:00Z\t{rid}\t{{"counts": {counts}, "failed_messages": {failed}}}\n'})
    return out


def test_invocations_join_counts_and_report():
    x, = e1.invocations(call("a", 10, 2000, '{"updated": 3, "unchanged": 1}', init=180.5))
    assert (x["start"], x["end"], x["init_ms"]) == (8, 10, 180.5) and x["counts"] == {"updated": 3, "unchanged": 1} and not x["crashed"]


def test_invocation_without_result_is_a_crash():
    x, = e1.invocations(call("a", 10, 60000, log=False))
    assert x["crashed"] and x["counts"] == {} and e1.summary([x])["crashed"] == 1


def test_runs_split_on_idle_time_not_on_short_calls():
    ev = call("a", 60, 60000) + call("b", 5, 1000) + call("c", 62, 1000) + call("d", 80, 1000)      # b xong sớm, a còn chạy đến giây 60
    assert [len(r) for r in e1.runs(e1.invocations(ev))] == [3, 1]


def test_summary_throughput_and_peak():
    s = e1.summary(e1.invocations(call("a", 10, 10000) + call("b", 10, 5000) + call("c", 30, 1000, failed=1)), [1.0, 3.0])
    assert s["images"] == 6 and s["seconds"] == 30 and s["images_per_min"] == 12 and s["peak_concurrency"] == 2
    assert s["failed_messages"] == 1 and s["latency_s"] == {"n": 2, "p50": 2.0, "p95": 2.9, "max": 3.0}


def test_mean_concurrency_and_finish_time():
    inv = e1.invocations(call("a", 10, 10000) + call("b", 10, 5000) + call("c", 20, 5000, '{"updated": 16}'))
    s = e1.summary(inv)
    assert s["mean_concurrency"] == 1.0                                    # 20 giây chạy trong đợt dài 20 giây
    assert s["done_50_s"] == 20 and e1.finish(inv, .2) == 10               # 4 trong 20 ảnh xong ở giây 10


def test_latency_pairs_by_key_inside_the_run():
    wrote = {"landing/source=ostrava/x.jpg": 100.0, "landing/source=ostrava/y.jpg": 100.0, "landing/source=ostrava/z.jpg": 112.0}
    docs = [("landing/source=ostrava/x.jpg", 107.5), ("landing/source=ostrava/y.jpg", 300.0),        # y thuộc đợt khác
            ("landing/source=ostrava/z.jpg", 111.6), ("landing/source=farfum/x.jpg", 105.0)]          # farfum/x không có giờ ghi S3
    assert e1.latencies(docs, wrote, 101, 120) == ([7.5], 1)


def test_overall_is_median_and_iqr():
    assert e1.overall([{"images_per_min": v} for v in (10, 20, 30, 40, 50)]) == {"runs": 5, "median": 30, "q1": 20, "q3": 40}
    assert e1.overall([]) is None
