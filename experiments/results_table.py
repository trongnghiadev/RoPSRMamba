"""Bảng kết quả §7.4: đọc thẳng kết quả từ tệp số đo của từng thí nghiệm, không gõ kết quả nào bằng tay.

    python -m experiments.results_table                  -> work/stats/results/ket_qua.csv, ket_qua.md
    python -m experiments.results_table bench            đọc các đợt E3, E10, E19 đã chọn từ MongoDB (chỉ đọc) ra work/stats/bench/<đợt>.csv

Thiếu tệp thì ghi "chưa có số đo", không ghi 0. Thiếu cột, hoặc số dòng của một thí nghiệm khác `ROWS`, thì dừng: thà không có bảng còn hơn bảng thiếu số mà không ai biết.
Không kiểm tên từng dòng và số lần chạy; cột mẫu cho biết đã gộp bao nhiêu.
Số trong bảng là bản đo gần nhất đã rà soát; cách đo và giới hạn của từng số ở `experiments/README.md`.
"""
import csv
import glob
import json
import math
import os
import statistics
import sys
from decimal import ROUND_HALF_UP, Decimal

OUT = "work/stats/results"
MIN_RUNS = 5                                                       # số đo hiệu năng phải lặp ít nhất năm lần (đề tài §7.4)
BENCH = {"E3 1×": "E3-20261221T182040-9f7e0e", "E3 10×": "E3-20261221T182055-dc8447", "E10 1×": "E10-20261221T182313-a32d4a",
         "E10 10×": "E10-20261221T182341-475f9c", "E19 1×": "E19-20261221T181627-36a226"}      # đợt chạy mà README phân tích
TITLES = {"E1": "Thu nhận ảnh", "E2": "Khử trùng lặp", "E3": "Engine xử lý", "E4": "Định dạng huấn luyện", "E5": "Cách lưu bảng", "E6": "Tái lập dữ liệu",
          "E7": "Suy luận trên Lambda", "E8": "Tiêm lỗi", "E9": "Chi phí thật", "E10": "Truy vấn MongoDB bằng PySpark", "E11": "Sửa dữ liệu và chỉ số mô hình",
          "E12": "Cache Redis", "E13": "Phát lại thời gian thực", "E14": "Drift trực tuyến", "E15": "Thẻ sức khỏe, rò rỉ khi chia theo ảnh",
          "E16": "Tìm ca tương tự", "E17": "Thống kê có bảo vệ riêng tư", "E18": "Khóa phân tán", "E19": "Có và không có pipeline", "Mô hình": "Đánh giá trên tập test"}
FIELDS = ("exp", "what", "value", "low", "high", "span", "unit", "sample", "runs", "place", "source")
LOCAL, AWS, COLAB = "máy", "AWS", "Colab"
CI = "CI 95%"


# Điều phải đọc kèm số, nếu không sẽ hiểu sai. Lấy từ phần giới hạn trong experiments/README.md.
NOTES = {
    "E1": "Ảnh đã có bản ghi trong MongoDB từ trước nên đây là cập nhật, không phải chèn mới. Độ trễ chưa gồm bước ghi ảnh và ghi MongoDB cuối cùng.",
    "E2": "22 cặp trùng giữa hai nguồn được khảo sát tìm ra cũng bằng một phép đo mạch máu, nên 1 và 1 của J4 chỉ cho thấy sự nhất quán, chưa phải kiểm chứng độc lập. "
          "Mẫu gán tay lấy phân tầng từ các cặp đã qua lọc ứng viên, nên là số trên mẫu, không phải trên toàn bộ dữ liệu.",
    "E4": "Một phiên Colab, đọc từ đĩa máy ảo, không đọc từ S3.",
    "E5": "\"Phải đọc\" là số tính từ kích thước các cột và tệp cần thiết; số byte Spark đọc thật có thể khác, tùy lần dựng bảng. Chưa chạy trên Athena.",
    "E7": "Gọi thẳng hàm, không qua hàng đợi và MongoDB. Chi phí theo giá niêm yết, chỉ gồm Lambda.",
    "E8": "Kết quả sai là mất, trùng hoặc khác khi so với lần chạy không lỗi. Bộ đếm trực tiếp được tính riêng vì nó chỉ để theo dõi.",
    "E10": "Các cách cho cùng kết quả trên cùng dữ liệu; cột mẫu là số document phải kéo về Spark. Dữ liệu nhân bản 10 lần chỉ dùng để đo tốc độ.",
    "E11": "Đặc trưng cố định từ mạng huấn luyện sẵn, chưa phải CNN tinh chỉnh.",
    "E14": "Mô phỏng, lượt khám xếp ngẫu nhiên, mốc so sánh lấy từ chính nguồn đó; ngưỡng 0,2 là ngưỡng quy ước, ngưỡng hiệu chỉnh tính từ ảnh train của nguồn. Thứ tự thật có thể khác nhiều: ROP-VL theo đúng ngày khám thì mốc cùng kiểu báo nhầm ở mọi cửa sổ, "
           "nên không đưa ROP-VL vào bảng. Ngày khám của Ostrava là giả lập nên chưa kiểm được điều này ở Ostrava.",
    "E12": "API, MongoDB và Redis cùng một máy, chưa có độ trễ mạng tới Atlas và Upstash.",
    "E16": "Recall đo với FAISS trên máy; thời gian một lượt tìm là của cách đang dùng (MongoDB). Chưa đo Atlas Vector Search.",
    "E17": "Sai số chỉ tính trên các ô được hiện; ô nhỏ bị ẩn không có sai số. Đọc cùng dòng \"bệnh nhân nằm trong ô được hiện\".",
    "E18": "Kịch bản treo ép đúng thứ tự xấu nhất: cho biết có chặn được không, không phải xác suất xảy ra.",
    "Mô hình": "Shenzhen là bộ dữ liệu ngoài nhưng cùng bệnh viện với ROP-VL, nên chưa phải bệnh viện hoàn toàn mới. Độ nhạy và độ đặc hiệu ở ngưỡng 0,5. Không dùng để chẩn đoán.",
}


class Missing(Exception):
    pass


class Reader:
    """Nhớ những tệp đã đọc, để bảng chỉ ra được nguồn của từng thí nghiệm."""

    def __init__(self, root="."):
        self.root, self.used = root, []

    def _find(self, pattern):
        hit = sorted(glob.glob(os.path.join(self.root, pattern)))
        if not hit:
            raise Missing(pattern)
        return hit

    def json(self, pattern):
        return self._load(self._find(pattern)[-1])

    def all(self, pattern):
        return [self._load(p) for p in self._find(pattern)]

    def best(self, pattern, size):
        """Tệp đo nhiều nhất theo `size`, bằng nhau thì tệp mới nhất: một lần chạy thử nhỏ về sau không được thay kết quả chính."""
        path = max(self._find(pattern), key=lambda p: (size(self._load(p, note=False)), p))
        return self._load(path)

    def _load(self, path, note=True):
        if note:
            self.used.append(os.path.relpath(path, self.root).replace(os.sep, "/"))
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def csv(self, path):
        path = self._find(path)[-1]
        self.used.append(os.path.relpath(path, self.root).replace(os.sep, "/"))
        with open(path, encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))


def one(rows, **where):
    """Đúng một dòng khớp; không có hoặc nhiều hơn một là tệp đã đổi cấu trúc."""
    hit = [r for r in rows if all(r[k] == v for k, v in where.items())]
    if len(hit) != 1:
        raise ValueError(f"cần đúng một dòng {where}, thấy {len(hit)}")
    return hit[0]


def some(rows, what):
    if not rows:
        raise ValueError(f"không có dòng nào: {what}")
    return rows


def med(rows, key):
    v = [float(r[key]) for r in some(rows, key)]
    if not all(map(math.isfinite, v)):                             # NaN đứng giữa thì trung vị vẫn ra một số, nhưng là số sai
        raise ValueError(f"có giá trị hỏng: {key}")
    return {"value": statistics.median(v), "low": min(v), "high": max(v), "span": "thấp – cao nhất", "runs": len(v)}


def ci(d, name):
    return {"value": d[name], "low": d[f"{name}_ci"][0], "high": d[f"{name}_ci"][1], "span": CI}


# ---------- mỗi hàm trả các dòng của một thí nghiệm

def e1(r):
    d = r.best("work/e1/*.json", lambda x: x["images_per_min"]["runs"])
    big = [x for x in d["runs"] if x["images"] >= d["min_images"]]
    if len(big) != d["images_per_min"]["runs"]:
        raise ValueError("E1: số đợt không khớp phần tóm tắt")
    n = sorted({x["images"] for x in big})
    each = " – ".join(number(x) for x in dict.fromkeys((n[0], n[-1]))) + " ảnh mỗi đợt"
    yield "thông lượng nạp ảnh", {**med(big, "images_per_min"), "unit": "ảnh/phút", "sample": each, "place": AWS}
    for q in ("p50", "p95"):
        yield f"độ trễ S3 → MongoDB, {q}", {**med([x["latency_s"] for x in big], q), "unit": "giây", "sample": "ảnh Ostrava của mỗi đợt", "place": AWS}
    yield "tin lỗi", {"value": sum(x["failed_messages"] + x["crashed"] for x in d["runs"]), "unit": "tin", "sample": f"{number(sum(x['images'] for x in d['runs']))} ảnh", "place": AWS}


def e2(r):
    rows = r.csv("work/stats/e2/e2_cross_source.csv")
    for m, name in (("sha256", "SHA256"), ("dhash≤10", "dHash ≤ 10"), ("j4", "cách của đề tài (J4)")):
        x = one(rows, method=m)
        for k in ("precision", "recall"):
            yield f"{name}: {k}, trùng giữa Shenzhen và ROP-VL", {"value": "" if x[k] == "nan" else float(x[k]), "sample": f"{number(int(x['pairs_total']))} cặp, {int(x['tp']) + int(x['fn'])} cặp trùng"}
    n = len(r.csv("ref/e2_labels.csv"))
    x = one(r.csv("work/stats/e2/e2_embedding.csv"), part="hand_200", score="vessel_corr≥0.8 (J4)")
    for k in ("precision", "recall"):
        yield f"cách của đề tài (J4): {k}, mẫu gán tay", {"value": float(x[k]), "sample": f"{n} cặp"}


def bench(r, exp, scale):
    batch = BENCH[f"{exp} {scale}"]
    rows = r.csv(f"work/stats/bench/{batch}.csv")
    if {x["batch"] for x in rows} != {batch}:
        raise ValueError(f"tệp {batch}.csv chứa đợt chạy khác")
    by = {}
    for x in rows:
        by.setdefault(x["config"], []).append(x)
    return by


def e3(r):
    for scale in ("1×", "10×"):
        for k, rows in bench(r, "E3", scale).items():
            yield f"QC tổng hợp + Q2, {k}, {scale}", {**med(rows, "seconds"), "unit": "giây"}


def e4(r):
    base = "work/lake/landing/_colab/kind=bench_e4/dv=dv-20261222-3"
    load, size = r.csv(f"{base}/loader.csv"), r.csv(f"{base}/sizes.csv")
    for c in ("png", "jpeg"):
        for lay in ("files", "tar", "parquet"):
            rows = [x for x in load if (x["codec"], x["layout"]) == (c, lay)]
            yield f"nạp ảnh, {c} {lay}", {**med(rows, "img_s"), "unit": "ảnh/giây", "sample": f"{rows[0]['images']} ảnh mỗi lần", "place": COLAB}
    for lay in ("files", "tar"):
        yield f"request S3 cho một lượt đọc, png {lay} (tính)", {"value": int(one(size, codec="png", layout=lay)["s3_requests"]), "unit": "request", "place": COLAB}


def e5(r):
    names = {"csv": "CSV", "csv_gz": "CSV nén gzip", "parquet": "Parquet", "iceberg_nguon": "Iceberg chia theo nguồn"}
    d = r.json("work/e5/100x.json")
    q = next(k for k in d["queries"]["csv"] if k.startswith("mọi cột"))
    for k, name in names.items():
        yield f"dữ liệu phải đọc (tính), {q}, {name}, 100×", {"value": d["queries"][k][q]["needed"] / 1e6, "unit": "MB"}
    d = r.json("work/e5/1x.json")
    q = next(k for k in d["queries"]["csv"] if k.startswith("đếm"))
    for k, name in (("iceberg_vun", "sau 100 lần nối nhỏ"), ("iceberg_gop", "sau khi gộp tệp")):
        x = d["queries"][k][q]
        yield f"{q}, {name}, 1×", {"value": x["median_s"], "low": x["min_s"], "high": x["max_s"], "span": "thấp – cao nhất", "unit": "giây", "runs": d["repeats"], "sample": f"{d['sizes'][k]['files']} tệp"}


def e6(r):
    full = r.all("work/lake/shards/dv-20261222-*/manifest.json")                            # ba lần dựng đủ từ đầu; bản 24/12 chỉ chạy lại một phần
    yield "checksum khác nhau trong các lần dựng", {"value": len({x["checksum"] for x in full}), "unit": "checksum", "runs": len(full), "perf": False,
                                                    "sample": f"{number(sum(full[0]['counts'].values()))} ảnh"}


def e7(r):
    cold = r.best("work/e7/cold-*.json", lambda x: len(x["rows"]))["rows"]
    yield "khởi động nguội, khởi động + chạy", {**med([{"s": (x["ms"] + x["init_ms"]) / 1000} for x in cold], "s"), "unit": "giây", "place": AWS}
    warm = r.best("work/e7/warm-*.json", lambda x: sum(v["n"] for v in x["summary"].values()))["summary"]
    for k in warm:
        for q in ("p50", "p95"):
            yield f"{k}, đã khởi động sẵn, {q}", {"value": warm[k][f"{q}_ms"], "unit": "ms", "sample": f"{warm[k]['n']} ảnh", "place": AWS}
    d = r.best("work/e7/load-*.json", lambda x: sum(v["n"] for v in x["summary"].values()))["summary"]
    (name, x), = d.items()
    yield "thông lượng, 3 lời gọi cùng lúc", {"value": x["images_per_min"], "unit": "ảnh/phút", "sample": name, "runs": 1, "place": AWS}
    yield "chi phí Lambda cho 1.000 ảnh", {"value": x["usd_per_1000"], "unit": "USD", "sample": name, "place": AWS}


def e8(r):
    d = r.json("work/e8/lambda.json")
    for k, name in (("ingest", "nạp ảnh"), ("predict", "dự đoán"), ("gradcam", "Grad-CAM")):
        yield f"hàm {name} chết giữa chừng rồi chạy lại: kết quả sai", {"value": len(d[k]["wrong"]), "unit": "lần", "sample": f"{d[k]['trials']} lần thử"}
    yield "hàm dự đoán chết giữa chừng rồi chạy lại: bộ đếm trực tiếp đếm thiếu", {"value": len(d["predict"]["counter_off"]), "unit": "lần", "sample": f"{d['predict']['trials']} lần thử"}
    d = r.json("work/e8/spark.json")
    for w in sorted({x["writer"] for x in d["rows"]}):
        rows = [x for x in d["rows"] if x["writer"] == w]
        yield f"Spark chết rồi chạy lại, {w}: lần có dòng trùng", {"value": sum(x["dup_after_rerun"] > 0 for x in rows), "unit": "lần", "sample": f"{len(rows)} lần thử"}
    d = r.json("work/e8/colab.json")
    yield "phiên huấn luyện bị ngắt cho kết quả giống chạy liền", {"value": d["same_as_uninterrupted"], "unit": "phiên", "sample": f"{d['sessions']} phiên, ngắt {d['kills']} lần"}


def e10(r):
    q = {"e10a": "ảnh dùng được của hai nguồn, đếm theo nguồn", "e10b": "ảnh dùng được theo nguồn × nhãn", "e10c": "trung vị độ nét theo thiết bị"}
    how = {"pushdown": "đẩy lọc xuống MongoDB", "spark_filter": "lọc trong Spark", "parquet": "Parquet đã đồng bộ"}
    for k, rows in bench(r, "E10", "10×").items():
        a, b = k.split(":")
        yield f"{q[a]}, {how[b]}, 10×", {**med(rows, "seconds"), "unit": "giây", "sample": f"kéo về {number(int(rows[0]['mongo_docs']))} document"}


def e11(r):
    d = r.json("work/e11/results.json")
    n = {k: f"{number(v['images'])} ảnh" for k, v in d["arms"].items()}
    for m, v in d["models"].items():
        for arm, name in (("a", "gộp thô, chia theo ảnh"), ("b", "khử trùng, chia theo bệnh nhân"), ("c", "đã sửa đủ")):
            yield f"AUC, {m}, {name}", {**v[arm]["auc"], "span": CI, "sample": n[arm]}
        yield f"AUC bị thổi phồng (thô − đã sửa), {m}", {**v["minus"]["a - c"]["auc"], "span": CI}


def e12(r):
    rows = r.json("work/e12/latency.json")
    for route in dict.fromkeys(x["route"] for x in rows):
        for c in ("có cache", "không cache"):
            x = one(rows, route=route, config=c, clients=1)
            yield f"{route}, {c}, p50", {"value": x["p50_ms"], "unit": "ms", "sample": f"{x['n']} request"}
    x = one(r.json("work/e12/revoke.json"), config="có cache")
    yield "request lọt qua sau khi đã thu hồi quyền", {"value": x["let_in_after_done"], "unit": "request", "sample": f"{number(x['asked_after_done'])} request"}


def e13(r):
    d = [x for x in r.all("work/e13/e13-*[0-9].json") if x["where"] == "aws"]              # chạy thử trên máy không phải số đo
    if not d:
        raise Missing("lần chạy trên AWS")
    for v in sorted({x["speed"] for x in d}):
        s = [x["summary"] for x in d if x["speed"] == v]
        for q in ("p50", "p95"):
            yield f"độ trễ cả luồng, {v:g}×, {q}", {**med([x["latency_s"]["end_to_end"] for x in s], q), "unit": "giây", "sample": f"{s[0]['images']} ảnh mỗi lần", "place": AWS}
        yield f"ảnh xong trong phút dày nhất, {v:g}×", {**med(s, "predicted_peak_per_min"), "unit": "ảnh/phút", "place": AWS}
        yield f"dự đoán thiếu, {v:g}×", {"value": sum(x["missing"] for x in s), "unit": "ảnh", "place": AWS}


def e14(r):
    rows, sample = r.csv("work/e14/delay.csv"), "Ostrava RetCam 3, cửa sổ 100 ảnh"
    for what in ("đổi sang Phoenix ICON", "đổi sang Forus Neo", "tối 50 %", "tối 20 %", "mờ sigma 2", "mờ sigma 0,5"):
        x = one(rows, **{"cửa sổ": "100", "sự cố": what, "đặc trưng": "đủ ba đặc trưng"})
        yield f"tỉ lệ lần báo được trong 1.000 ảnh, {what}", {"value": float(x["phát hiện trong 1.000 ảnh"]), "sample": sample}
        if x["độ trễ trung vị"] != "inf":                          # quá nửa số lần không báo thì không có trung vị
            yield f"số ảnh tới lúc báo, trung vị, {what}", {"value": float(x["độ trễ trung vị"]), "unit": "ảnh", "sample": sample}
    rows = r.csv("work/e14/false_alarm.csv")
    for src in ("Ostrava RetCam 3", "Ostrava Phoenix ICON", "Ostrava cả ba máy"):
        x = one(rows, **{"nguồn": src, "cửa sổ": "100"})
        for col, name in (("riêng, 0,2", "ngưỡng 0,2"), ("riêng, hiệu chỉnh", "ngưỡng hiệu chỉnh")):
            v, rest = x[col].split(" (")
            lo, hi = rest.rstrip(")").split("–")
            yield f"tỉ lệ lần phát lại 1.000 ảnh bị báo nhầm, {src}, {name}", {"value": float(v), "low": float(lo), "high": float(hi), "span": "thấp – cao nhất của 10 seed",
                                                                                "sample": "cửa sổ 100 ảnh"}


def e15(r):
    rows = [x for x in r.csv("work/stats/health/health.csv") if x["group"] == "ro_ri"]
    grade = {x["source"]: x["grade"] for x in r.csv("work/stats/health/grades.csv") if x["group"] == "ro_ri"}
    for s in dict.fromkeys(x["source"] for x in rows):
        g = {x["metric"]: x["value"] for x in rows if x["source"] == s}
        what = f"tỉ lệ ảnh test bị rò rỉ, {s}"
        if grade[s] == "chưa đánh giá được":                       # HVDROPDB: tệp ghi 0 nhưng đó chỉ là cận dưới
            yield what, {"value": "", "sample": "bộ không có mã bệnh nhân"}
            continue
        yield what, {"value": float(g["ảnh test có nhóm trong train, trung vị 100 lần chia theo ảnh"]), "low": float(g["khoảng 95% các lần chia: dưới"]),
                     "high": float(g["khoảng 95% các lần chia: trên"]), "span": "95% các lần chia", "sample": "100 lần chia ngẫu nhiên"}


def e16(r):
    rows = r.csv("work/stats/e16/approx.csv")
    for k in ("FAISS HNSW, ứng viên như pipeline", "FAISS IVF, dò 8 cụm"):
        mine = some([x for x in rows if x["cách"] == k], k)
        if len(mine) != 5:                                         # mất một đơn vị thì giá trị thấp nhất có thể cao lên
            raise ValueError(f"E16: phải có 5 đơn vị, đọc được {len(mine)}")
        v, asked = [float(x["recall@10"]) for x in mine], sum(int(x["lượt hỏi"]) for x in mine)
        yield f"recall@10 so với tính chính xác, {k}, đơn vị thấp nhất", {"value": min(v), "sample": f"{len(v)} đơn vị, {number(asked)} lượt hỏi"}
    x = one(r.csv("work/stats/e16/latency.csv"), **{"cỡ": "1×", "phần đo": "cả lượt", "cách": "đang dùng: đọc vector từ MongoDB rồi tính"})
    for q in ("p50", "p95"):
        yield f"một lượt tìm trong ảnh của Ostrava, cách đang dùng, {q}", {"value": float(x[f"{q} ms"]), "unit": "ms", "sample": f"{x['lượt']} lượt"}


def e17(r):
    d = r.json("work/e17/e17.json")
    for t in dict.fromkeys(x["template"] for x in d["accuracy"]):
        for e in (0.3, 0.5, 1.0):
            x, how = one(d["accuracy"], template=t, epsilon=e, k=5), f"{t}, ε = {e:g}".replace(".", ",")
            n = f"{number(d['runs'])} lần mô phỏng"
            yield f"sai số tương đối trung vị của các ô được hiện, {how}", {"value": "" if x["rel_err_median"] is None else x["rel_err_median"], "sample": n}
            yield f"tỉ lệ bệnh nhân nằm trong ô được hiện, {how}", {"value": x["patients_in_shown"], "sample": n}


def e18(r):
    def tally(rows, what):
        """Gộp theo (khóa, cách ghi). Tình huống không chấm đúng sai (nạp cache) và không có cách ghi (phiên phát lại) không vào bảng này."""
        g = {}
        for x in rows:
            if x["wrong_runs"] is not None and x["write"]:
                write = x["write"] + ("" if x["checks_seen"] else ", chỉ so fencing token")
                g.setdefault((x["lock"], write), []).append(x)
        for (lock, write), v in g.items():
            if {x["what"] for x in v} != {"job", "model", "eps"} and "token" not in write:
                raise ValueError(f"E18: thiếu tình huống ở {what}, {lock}, {write}")
            yield f"{what}, {lock}, {write}: lần sai", {"value": sum(x["wrong_runs"] for x in v), "unit": "lần", "sample": f"{sum(x['runs'] for x in v)} lần chạy"}
    yield from tally([{**x, "checks_seen": True} for x in r.json("work/e18/burst.json")], "gọi đồng thời")       # phần này không có biến thể chỉ so token
    stall = r.json("work/e18/stall.json")
    if {x["fault"] for x in stall} != {"treo quá TTL"}:
        raise ValueError("E18: stall.json có loại lỗi khác")
    yield from tally(stall, "giữ khóa bị treo quá hạn")


def e19(r):
    for k, rows in bench(r, "E19", "1×").items():
        name = {"A_khong_pipeline": "không pipeline", "B_pipeline": "có pipeline"}[k]
        wrong = {int(x["wrong"]) for x in rows}
        if len(wrong) != 1:
            raise ValueError("E19: số câu sai khác nhau giữa các lần chạy")
        yield f"câu trả lời sai, {name}", {"value": wrong.pop(), "unit": "câu", "sample": f"{int(rows[0]['rows_out'])} câu hỏi"}
        yield f"thời gian trả lời, {name}", {**med(rows, "seconds"), "unit": "giây"}


def model(r):
    d = r.json("work/stats/final_eval/final_eval.json")
    names = {"densenet121": "DenseNet-121 (đang dùng)", "legacy_xception": "Xception", "efficientnet_b0": "EfficientNet-B0", "mobilenetv3_large_100": "MobileNetV3-Large",
             "mean4": "trung bình bốn mô hình"}
    for split, where in (("test", "test"), ("test_external", "Shenzhen (ngoài)")):
        for k, name in names.items():
            yield f"AUC, {name}, {where}", {**ci(d[split]["methods"][k], "auc"), "sample": f"{number(d[split]['n'])} ảnh"}
    for q, name in (("sens", "độ nhạy"), ("spec", "độ đặc hiệu")):
        yield f"{name} ở ngưỡng 0,5, DenseNet-121, test", {**ci(d["test"]["methods"]["densenet121"], q), "sample": f"{number(d['test']['n'])} ảnh"}


def e9(r):
    raise Missing("Cost Explorer")


PARTS = {"E1": e1, "E2": e2, "E3": e3, "E4": e4, "E5": e5, "E6": e6, "E7": e7, "E8": e8, "E9": e9, "E10": e10, "E11": e11, "E12": e12, "E13": e13, "E14": e14, "E15": e15,
         "E16": e16, "E17": e17, "E18": e18, "E19": e19, "Mô hình": model}


# Số dòng mỗi thí nghiệm phải có: tệp mất một engine hay một nguồn thì dừng, không ra bảng ngắn hơn. E13 tùy số hệ số tua đã chạy.
ROWS = {"E1": 4, "E2": 8, "E3": 8, "E4": 8, "E5": 6, "E6": 1, "E7": 7, "E8": 7, "E10": 9, "E11": 8, "E12": 9, "E14": 17, "E15": 5, "E16": 4, "E17": 18, "E18": 12, "E19": 4, "Mô hình": 12}

# ---------- gộp và ghi

def collect(root="."):
    """(các dòng có số, {thí nghiệm: thứ còn thiếu})."""
    r, out, missing = Reader(root), [], {}
    for exp, f in PARTS.items():
        rows, r.used = [], []
        try:
            for what, d in f(r):
                rows.append({"low": "", "high": "", "span": "", "unit": "", "sample": "", "runs": "", "place": LOCAL, **d, "exp": exp, "what": what})
        except Missing as e:
            missing[exp] = str(e)
            continue                                               # thiếu một tệp thì bỏ cả thí nghiệm, không để bảng có nửa thí nghiệm
        if len(rows) != ROWS.get(exp, len(rows)):
            raise ValueError(f"{exp}: phải có {ROWS[exp]} dòng, đọc được {len(rows)}")
        out += [{**x, "source": "; ".join(dict.fromkeys(r.used))} for x in rows]
    return out, missing


def few(row):
    """Số đo hiệu năng lặp chưa đủ. `perf=False`: số lần không phải lần đo hiệu năng."""
    return row["runs"] != "" and row.get("perf", True) and row["runs"] < MIN_RUNS


def number(x):
    """Số kiểu Việt Nam. Ô trống là không tính được, không phải 0; số khác 0 và ±1 không bị làm tròn thành 0 và ±1."""
    if x == "":
        return "không tính được"
    x = Decimal(repr(x))
    if not x.is_finite():
        raise ValueError(f"không phải số: {x}")
    if x == x.to_integral_value():
        s = f"{int(x):,}"
    else:
        a = abs(x)
        places = 3 if a < 1 else 2 if a < 10 else 1 if a < 100 else 0
        while a <= 1 and a.quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP) in (0, 1):
            places += 1
        s = f"{x.quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP):,f}"
    return s.replace(",", " ").replace(".", ",").replace(" ", ".")


def markdown(rows, missing):
    out = []
    for exp in PARTS:
        out += [f"### {exp}: {TITLES[exp]}" if exp != TITLES[exp] else f"### {exp}", ""]
        if exp in missing:
            out += [f"Chưa có số đo (thiếu {missing[exp]}).", ""]
            continue
        mine = [x for x in rows if x["exp"] == exp]
        out += ["| Đo gì | Kết quả | Khoảng | Mẫu | Số lần đo | Nơi chạy |", "|---|---|---|---|---|---|"]
        for x in mine:
            span = "" if x["low"] == "" else f"{number(x['low'])} – {number(x['high'])} ({x['span']})"
            runs = "" if x["runs"] == "" else f"{x['runs']}{' (chưa đủ 5)' if few(x) else ''}"
            out.append(f"| {x['what']} | {number(x['value'])} {x['unit']}".rstrip() + f" | {span} | {x['sample']} | {runs} | {x['place']} |")
        if exp in NOTES:
            out += ["", NOTES[exp]]
        out += ["", "Nguồn: " + ", ".join(f"`{s}`" for s in mine[0]["source"].split("; ")) + ".", ""]
    return "\n".join(out)


def export_bench(uri):
    from pymongo import MongoClient
    runs = MongoClient(uri, serverSelectionTimeoutMS=5000).rop_ops.pipeline_runs
    for batch in BENCH.values():
        rows = list(runs.find({"batch": batch}, {"_id": 0, "host": 0, "note": 0}).sort([("config", 1), ("run", 1)]))
        if not rows:
            raise SystemExit(f"không thấy đợt {batch} trong pipeline_runs")
        os.makedirs("work/stats/bench", exist_ok=True)
        with open(f"work/stats/bench/{batch}.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, list(dict.fromkeys(k for x in rows for k in x)))
            w.writeheader()
            w.writerows(rows)
        print(batch, len(rows), "lần chạy")


def main(argv):
    if argv == ["bench"]:
        return export_bench(os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true"))
    if argv:
        raise SystemExit(__doc__)
    rows, missing = collect()
    text = markdown(rows, missing)                                 # dựng xong hết rồi mới ghi, để hai tệp không lệch nhau
    os.makedirs(OUT, exist_ok=True)
    with open(f"{OUT}/ket_qua.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
        w.writerows({"exp": k, "what": "chưa có số đo", "source": f"thiếu {v}"} for k, v in missing.items())
    with open(f"{OUT}/ket_qua.md", "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(f"{len(rows)} dòng của {len(PARTS) - len(missing)} phần -> {OUT}/ket_qua.md")
    for k, v in missing.items():
        print(f"{k}: chưa có số đo, thiếu {v}")
    for x in filter(few, rows):
        print(f"{x['exp']}: mới đo {x['runs']} lần: {x['what']}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
