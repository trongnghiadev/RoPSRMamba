"""E16 (bản cục bộ): tìm ca tương tự (đề tài §6.15.4, §7). Chưa có Atlas Vector Search; phần dùng vector để tìm ảnh trùng đã đo ở E2.

labels   10 ảnh lân cận có cùng nhãn ROP với ảnh hỏi hơn mức ngẫu nhiên không. Tìm như API (cùng đơn vị, ảnh dùng được, khác bệnh nhân), bỏ thêm ảnh
         cùng nhóm trùng. Mỗi vị trí
         được so với hai mức nền: lấy ngẫu nhiên trong ảnh có nhãn của bệnh nhân khác, và lấy ngẫu nhiên trong các ảnh đó nhưng cùng thiết bị với
         ảnh lân cận (Ostrava có ba máy, tỉ lệ ROP mỗi máy khác nhau; hai đơn vị kia không ghi máy nên không có mức nền này). Trung bình theo bệnh nhân
         trước. Khoảng 95 %: bỏ lần lượt từng nhóm trong 20 nhóm bệnh nhân khỏi cả ảnh hỏi lẫn kho ảnh (jackknife), trung bình 10 cách chia nhóm. Chỉ lấy
         mẫu lại bệnh nhân hỏi thì khoảng quá hẹp, vì các ảnh hỏi dùng chung ảnh lân cận. `p` là phép xáo nhãn giữa bệnh nhân. `coverage` kiểm khoảng
         95 % khi không có liên hệ nào; nó không nói gì về độ rộng khi có liên hệ.
approx   Tìm gần đúng (FAISS HNSW, IVF) so với tính chính xác: recall@10 của danh sách cuối cùng mà API trả, tức sau khi bỏ ảnh cùng bệnh nhân.
         HNSW dùng M = 16, efConstruction = 100 và số ứng viên như pipeline() gửi Atlas. Đây là phép thử thay thế, không phải kết quả của Atlas.
latency  Thời gian một lượt tìm: đường đang dùng (đọc vector từ MongoDB rồi tính), ma trận nằm sẵn trong bộ nhớ, FAISS; ở 1× và 10×.

Luật quyết định, đặt trước khi đo:
- Nhãn của ảnh lân cận đáng để tham khảo nếu ở cả ba đơn vị có nhãn và mã bệnh nhân, cả ảnh có và không có ROP đều hơn hai mức nền ít nhất 10 điểm
  phần trăm (đơn vị không ghi máy thì một mức nền) và cận dưới của khoảng 95 % trên 0.
- Tìm gần đúng chỉ đáng dùng nếu recall@10 ≥ 0,95 ở mọi đơn vị (đề tài §7) và cách chính xác không đạt p95 < 1 s (O16).
    python -m experiments.e16_similar labels|coverage|approx|latency        (cần MongoDB đã có image_vectors; approx, latency cần faiss-cpu)
"""
import argparse
import os
import sys
import time

import numpy as np

OUT = "work/stats/e16"
K, SLACK = 10, 50                                                  # SLACK như services/api/app/similar.py
ORGS = ("org_ostrava", "org_shenzhen", "org_rop_vl")               # FARFUM không có nhãn ROP, HVDROPDB không có mã bệnh nhân


def connect():
    from pymongo import MongoClient
    return MongoClient(os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27017/?directConnection=true"))[os.environ.get("MONGO_DB", "rop_ops")]


def load(db):
    """→ {vec, org, patient, device, dup, y, id}, chỉ ảnh dùng được; `y` là 0, 1 hoặc -1 (không có nhãn)."""
    from spark.common.vector_search import matrix
    f = {"org_id": 1, "patient_key": 1, "device": 1, "dup_group": 1, "labels.unified.rop_binary": 1}
    meta = {d["_id"]: d for d in db.images.find({"status": "ingested"}, f)}
    docs = [d for d in db.image_vectors.find({"status": "ingested", "simulated": False}, {"vec": 1}).sort("_id", 1) if d["_id"] in meta]
    rows = [meta[d["_id"]] for d in docs]
    label = [((r.get("labels") or {}).get("unified") or {}).get("rop_binary") for r in rows]
    text = lambda k: np.array([r.get(k) or "" for r in rows])
    return {"id": np.array([d["_id"] for d in docs]), "vec": matrix([d["vec"] for d in docs]).copy(), "org": text("org_id"), "patient": text("patient_key"),
            "device": text("device"), "dup": text("dup_group"), "y": np.array([-1 if v is None else int(v) for v in label])}


def only(d, keep):
    return {k: v[keep] for k, v in d.items()}


def ranking(d, m=80):
    """→ (n × m) chỉ số ảnh gần nhất theo thứ tự, khác bệnh nhân, khác nhóm trùng; thiếu thì -1. Lấy dư để bỏ bớt bệnh nhân mà không phải tìm lại."""
    out = np.full((len(d["y"]), m), -1)
    for i in range(len(out)):
        s = d["vec"] @ d["vec"][i]
        s[(d["patient"] == d["patient"][i]) | (np.arange(len(s)) == i) | ((d["dup"] == d["dup"][i]) & (d["dup"] != ""))] = -np.inf
        top = np.argsort(-s, kind="stable")[:m]
        top = top[np.isfinite(s[top])]
        out[i, :len(top)] = top
    return out


def agreement(d, order, y=None, keep=None, k=K):
    """→ {có ROP (1/0): [cùng nhãn, nền, nền cùng máy, hơn nền, hơn nền cùng máy, cùng máy, nền của cùng máy, số ảnh hỏi]}, trung bình của trung bình từng bệnh nhân.
    `keep`: bệnh nhân còn giữ, áp cho cả ảnh hỏi lẫn kho ảnh."""
    y = d["y"] if y is None else y
    who, pat = np.unique(d["patient"], return_inverse=True)
    names, dev = np.unique(d["device"], return_inverse=True)
    live = np.ones(len(y), bool) if keep is None else keep[pat]
    count = np.zeros((len(who), 3, len(names)))                    # bệnh nhân × nhãn (2 là không có nhãn) × máy
    np.add.at(count, (pat[live], np.where(y[live] < 0, 2, y[live]), dev[live]), 1)
    pool = count.sum(0) - count                                    # kho ảnh của từng bệnh nhân hỏi: mọi bệnh nhân khác
    q = np.flatnonzero(live & (y >= 0))
    near = order[q]
    ok = (near >= 0) & live[near]
    shown = ok & (np.cumsum(ok, 1) <= k)
    seen = shown & (y[near] >= 0)
    n = seen.sum(1)
    q, near, shown, seen, n = q[n > 0], near[n > 0], shown[n > 0], seen[n > 0], n[n > 0]
    pq, yq, labelled = pat[q], y[q], pool[:, :2].sum(1)
    mean = lambda x, m: (x * m).sum(1) / m.sum(1)
    share = mean(y[near] == yq[:, None], seen)
    base = pool[pq, yq].sum(1) / labelled[pq].sum(1)
    with np.errstate(invalid="ignore", divide="ignore"):
        rate = np.nan_to_num(pool[pq, yq] / labelled[pq])          # ảnh hỏi × máy
    by_device = mean(np.take_along_axis(rate, dev[near], 1), seen)
    every = pool[pq].sum(1)
    x = np.stack([share, base, by_device, share - base, share - by_device, mean(dev[near] == dev[q][:, None], shown),
                  every[np.arange(len(q)), dev[q]] / every.sum(1)])
    out = {}
    for c in (1, 0):
        z = yq == c
        w = np.bincount(pq[z], minlength=len(who))
        v = np.array([np.bincount(pq[z], weights=v, minlength=len(who))[w > 0] / w[w > 0] for v in x[:, z]]).mean(1) if z.any() else np.full(len(x), np.nan)
        out[c] = np.r_[v, z.sum()]
    return out


def interval(d, order, y=None, groups=20, splits=10, seed=0):
    """→ (ước lượng, nửa bề rộng khoảng 95 %) cho từng nhãn. Một cách chia nhóm cho khoảng dao động nhiều khi ít bệnh nhân, nên lấy trung bình phương sai
    của `splits` cách. 2,09 là phân vị t với 19 bậc tự do."""
    rng, n = np.random.default_rng(seed), len(np.unique(d["patient"]))
    full, var = agreement(d, order, y), {c: [] for c in (1, 0)}
    for _ in range(splits):
        g = rng.permutation(n) % groups
        parts = [agreement(d, order, y, g != k) for k in range(groups)]
        for c in var:
            x = np.array([p[c] for p in parts])
            x = x[np.isfinite(x[:, 0])]                            # nhóm chứa hết bệnh nhân của một nhãn
            var[c].append((len(x) - 1) / len(x) * ((x - x.mean(0)) ** 2).sum(0))
    return full, {c: 2.09 * np.sqrt(np.mean(v, 0)) for c, v in var.items()}


def shuffled(o, rng):
    """Nhãn của bệnh nhân này gán cho bệnh nhân khác, giữ việc ảnh cùng bệnh nhân thường cùng nhãn."""
    who, inv = np.unique(o["patient"], return_inverse=True)
    mine, y = [np.flatnonzero(inv == k) for k in range(len(who))], np.empty_like(o["y"])
    for k, other in enumerate(rng.permutation(len(who))):
        y[mine[k]] = o["y"][rng.choice(mine[other], len(mine[k]))]
    return y


def rows_of(args):
    org, o, reps = args
    order, rng, rows = ranking(o), np.random.default_rng(0), []
    full, half = interval(o, order)
    null = [agreement(o, order, shuffled(o, rng)) for _ in range(reps)]
    known = (o["device"] != "").any()
    for c in (1, 0):
        v, h = full[c], half[c]
        row = {"đơn vị": org, "ảnh hỏi": "có ROP" if c else "không ROP", "ảnh": int(v[7]), "bệnh nhân": len(np.unique(o["patient"][o["y"] == c])),
               "cùng nhãn": v[0], "nền": v[1], "hơn nền": v[3], "±": h[3], "p": (1 + sum(x[c][3] >= v[3] for x in null)) / (1 + reps)}
        if known:
            row |= {"nền cùng máy": v[2], "hơn nền cùng máy": v[4], "± cùng máy": h[4], "p cùng máy": (1 + sum(x[c][4] >= v[4] for x in null)) / (1 + reps),
                    "lân cận cùng máy": v[5], "nền của cùng máy": v[6]}
        rows.append(row)
    return rows


def units(d):
    return [(org, only(d, d["org"] == org)) for org in ORGS]


def labels(reps=999):
    from concurrent.futures import ProcessPoolExecutor

    import pandas as pd
    with ProcessPoolExecutor(3) as ex:
        save(pd.DataFrame([x for rows in ex.map(rows_of, [(org, o, reps) for org, o in units(load(connect()))]) for x in rows]), "labels")


def null_intervals(args):
    org, o, seeds = args
    order = ranking(o)
    return org, [interval(o, order, shuffled(o, np.random.default_rng(1000 + k)), splits=2, seed=k) for k in seeds]


def coverage(reps=120):
    from concurrent.futures import ProcessPoolExecutor

    import pandas as pd
    got = {org: [] for org in ORGS}
    with ProcessPoolExecutor(6) as ex:
        for org, x in ex.map(null_intervals, [(org, o, range(k, reps, 4)) for org, o in units(load(connect())) for k in range(4)]):
            got[org] += x
    rows = []
    for org, x in got.items():
        for c in (1, 0):
            m, h = np.array([f[c][3] for f, _ in x]), np.array([w[c][3] for _, w in x])
            rows.append({"đơn vị": org, "ảnh hỏi": "có ROP" if c else "không ROP", "lần xáo": len(m), "trung bình": m.mean(), "độ lệch chuẩn": m.std(),
                         "khoảng chứa 0": (np.abs(m) <= h).mean(), "khoảng nằm trên 0": (m > h).mean()})
    save(pd.DataFrame(rows), "coverage")


def save(t, name):
    os.makedirs(OUT, exist_ok=True)
    t.to_csv(f"{OUT}/{name}.csv", index=False)
    import pandas as pd
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 40)
    print(t.round(3).to_string(index=False))


def indexes(faiss, vec):
    """Các index cần so. IVF: 2·căn(n) cụm (faiss khuyên ít nhất 39 vector mỗi cụm). Cỡ thật dựng bằng một luồng để lặp lại được; bản nhân cỡ chỉ đo thời gian nên dựng nhiều luồng."""
    faiss.omp_set_num_threads(1 if len(vec) < 20000 else 6)
    dim, nlist = vec.shape[1], int(2 * np.sqrt(len(vec)))
    flat = faiss.IndexFlatIP(dim)
    hnsw = faiss.IndexHNSWFlat(dim, 16, faiss.METRIC_INNER_PRODUCT)
    hnsw.hnsw.efConstruction = 100
    coarse = faiss.IndexFlatIP(dim)
    ivf = faiss.IndexIVFFlat(coarse, dim, nlist, faiss.METRIC_INNER_PRODUCT)
    ivf.train(vec)
    for x in (flat, hnsw, ivf):
        x.add(vec)
    faiss.omp_set_num_threads(1)                                   # tìm bằng một luồng
    return flat, hnsw, ivf


def want(d, i):
    """Số kết quả API xin index: k, cộng số ảnh cùng bệnh nhân, cộng SLACK, cộng chính ảnh hỏi."""
    return K + int(((d["org"] == d["org"][i]) & (d["patient"] == d["patient"][i]) & (d["patient"][i] != "")).sum()) + SLACK + 1


def after(d, i, found, k=K):
    """Lọc như API sau khi index trả về: bỏ chính nó và ảnh cùng bệnh nhân (không biết bệnh nhân thì giữ)."""
    p = d["patient"][i]
    return [j for j in found if j >= 0 and j != i and not (p and d["patient"][j] == p)][:k]


def needs(d, qs):
    """Số kết quả phải xin cho từng ảnh hỏi, tính trước để không lẫn vào thời gian tìm (API đếm bằng một truy vấn có chỉ mục)."""
    return {int(i): want(d, i) for i in qs}


def candidates(n):
    """Số ứng viên mà pipeline() gửi Atlas khi xin n kết quả."""
    from spark.common.vector_search import pipeline
    return pipeline([1.0, 0.0], n, ["o"])[0]["$vectorSearch"]["numCandidates"]


def searches(faiss, d, idx, need):
    """→ {tên: hàm(i) trả danh sách cuối}. "Như pipeline" là số ứng viên của spark/common/vector_search.py."""
    flat, hnsw, ivf = idx
    allow = {o: faiss.IDSelectorBatch(np.flatnonzero(d["org"] == o).astype("int64")) for o in np.unique(d["org"])}

    def run(index, params):
        def f(i):
            n = need[int(i)]
            _, got = index.search(d["vec"][i:i + 1], n, params=params(allow[d["org"][i]], n))
            return after(d, i, got[0])
        return f
    H, I = faiss.SearchParametersHNSW, faiss.SearchParametersIVF
    many = {n: candidates(n) for n in set(need.values())}
    return {"FAISS Flat": run(flat, lambda s, n: faiss.SearchParameters(sel=s)),
            "FAISS HNSW, ứng viên như pipeline": run(hnsw, lambda s, n: H(sel=s, efSearch=many[n])),
            "FAISS HNSW, ứng viên = số kết quả": run(hnsw, lambda s, n: H(sel=s, efSearch=n)),
            "FAISS IVF, dò 8 cụm": run(ivf, lambda s, n: I(sel=s, nprobe=8)),
            "FAISS IVF, dò 32 cụm": run(ivf, lambda s, n: I(sel=s, nprobe=32))}


def exact(d, need):
    """Tính chính xác trên ma trận nằm sẵn trong bộ nhớ, tách theo đơn vị."""
    part = {o: np.flatnonzero(d["org"] == o) for o in np.unique(d["org"])}
    vec = {o: d["vec"][i] for o, i in part.items()}

    def f(i):
        o = d["org"][i]
        s = vec[o] @ d["vec"][i]
        return after(d, i, part[o][np.argsort(-s, kind="stable")[:need[int(i)]]])
    return f


def sample(d, per_org, seed=0):
    rng = np.random.default_rng(seed)
    return {o: rng.choice(np.flatnonzero(d["org"] == o), min(per_org, int((d["org"] == o).sum())), replace=False) for o in np.unique(d["org"])}


def approx(per_org=300):
    import faiss
    import pandas as pd
    from services.api.app.similar import search
    db, rows = connect(), []
    d = load(db)
    d["vec"] = np.ascontiguousarray(d["vec"], np.float32)
    asked = sample(d, per_org)
    need = needs(d, np.concatenate(list(asked.values())))
    ways, truth = searches(faiss, d, indexes(faiss, d["vec"]), need), exact(d, need)
    off = checked = 0                                              # chuẩn so sánh phải trùng đúng hàm API đang chạy
    for org, qs in asked.items():
        t = [truth(i) for i in qs]
        for i, a in list(zip(qs, t))[:20]:
            got = search(db, db.images.find_one({"_id": d["id"][i]}, {"org_id": 1, "patient_key": 1, "dup_group": 1}), K, False, False)
            off, checked = off + ([x["image_id"] for x in got] != d["id"][a].tolist()), checked + 1
        for name, f in ways.items():
            r = np.array([len(set(f(i)) & set(a)) / len(a) for i, a in zip(qs, t) if a])
            rows.append({"cách": name, "đơn vị": org, "ảnh của đơn vị": int((d["org"] == org).sum()), "lượt hỏi": len(r), "recall@10": r.mean(),
                         "lượt thiếu ảnh": (r < 1).mean(), "thấp nhất": r.min()})
    rows.append({"cách": "tính chính xác, so với hàm của API", "đơn vị": "mọi đơn vị", "lượt hỏi": checked, "lượt thiếu ảnh": off / checked})
    save(pd.DataFrame(rows), "approx")


def timed(ways, qs, rounds=3, warm=10):
    """→ {tên: mili giây từng lượt}. Xáo thứ tự các cách ở mỗi vòng để việc nóng máy không thiên vị cách nào."""
    rng, ms = np.random.default_rng(0), {name: [] for name in ways}
    for _ in range(rounds):
        for name in rng.permutation(list(ways)):
            for i in qs[:warm]:
                ways[name](i)
            for i in qs:
                t = time.perf_counter()
                ways[name](i)
                ms[name].append((time.perf_counter() - t) * 1000)
    return ms


def bigger(d, times, seed=0):
    """Bản nhân cỡ chỉ để đo thời gian: vector gốc cộng nhiễu nhỏ, chuẩn hóa lại; mỗi bản là bệnh nhân khác."""
    rng, out = np.random.default_rng(seed), {k: np.concatenate([v] * times) for k, v in d.items()}
    n = len(d["id"])
    copy = np.repeat(np.arange(times), n)
    out["patient"] = np.array([p and f"{p}#{c}" for p, c in zip(out["patient"], copy)])
    for c in range(1, times):
        v = out["vec"][c * n:(c + 1) * n]
        v += rng.normal(0, 0.01, v.shape).astype(np.float32)
        v /= np.linalg.norm(v, axis=1, keepdims=True)
    return out


def latency(queries=60, org="org_ostrava"):
    """Đơn vị lớn nhất. "Cả lượt" gồm mọi truy vấn MongoDB của API, "chỉ tìm" thì không."""
    import faiss
    import pandas as pd
    from services.api.app import similar as api
    db, rows = connect(), []
    d = load(db)
    d["vec"] = np.ascontiguousarray(d["vec"], np.float32)
    qs = sample(d, queries)[org]
    f = {"org_id": 1, "patient_key": 1, "dup_group": 1}
    img, place = {i: db.images.find_one({"_id": d["id"][i]}, f) for i in qs}, {v: k for k, v in enumerate(d["id"])}
    mine = np.flatnonzero(d["org"] == org)
    ready, from_db = d["vec"][mine], api.similar

    def in_memory(_, image_id, k, **__):
        i = place[image_id]
        s = ready @ d["vec"][i]
        return [{"_id": d["id"][j], "score": float(d["vec"][j] @ d["vec"][i])} for j in mine[np.argsort(-s, kind="stable")[:k + 1]] if j != i][:k]

    def whole(source):
        def run(i):
            api.similar = source
            return api.search(db, img[i], K, False, False)
        return run
    ways = {"đang dùng: đọc vector từ MongoDB rồi tính": whole(from_db), "vector nạp sẵn, tính chính xác": whole(in_memory)}
    a, b = ([[x["image_id"] for x in w(i)] for i in qs] for w in ways.values())
    if a != b:
        raise SystemExit("hai cách cho danh sách khác nhau")

    def add(size, part, ms):
        rows.extend({"cỡ": size, "phần đo": part, "cách": k, "lượt": len(v), "p50 ms": np.median(v), "p95 ms": np.quantile(v, 0.95), "lâu nhất ms": max(v)} for k, v in ms.items())
    add("1×", "cả lượt", timed(ways, qs, 2, 3))
    api.similar = from_db
    for times in (1, 10):
        x = bigger(d, times) if times > 1 else d
        t = time.perf_counter()
        idx = indexes(faiss, x["vec"])
        built = time.perf_counter() - t
        q = sample(x, queries)[org]
        need = needs(x, q)
        ways = {"ma trận nạp sẵn": exact(x, need), **searches(faiss, x, idx, need)}
        add(f"{times}×", "chỉ tìm", timed(ways, q))
        for name, index in zip(("Flat", "HNSW", "IVF"), idx):
            path = f"{OUT}/{name}_{times}.faiss"
            os.makedirs(OUT, exist_ok=True)
            faiss.write_index(index, path)
            t = time.perf_counter()
            faiss.read_index(path)
            print(f"{times}× {name}: tệp {os.path.getsize(path) / 2 ** 20:.0f} MB, nạp {1000 * (time.perf_counter() - t):.0f} ms")
            os.remove(path)
        print(f"{times}×: {len(x['id'])} vector, dựng ba index {built:.0f} giây, ứng viên HNSW như pipeline {np.median([candidates(n) for n in need.values()]):.0f} (trung vị)")
    save(pd.DataFrame(rows), "latency")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("step", choices=["labels", "coverage", "approx", "latency"])
    getattr(sys.modules[__name__], p.parse_args().step)()
