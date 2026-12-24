"""Phát hiện drift theo cửa sổ: đúng lúc báo, không báo khi phân bố giữ nguyên, độ phân giải là hạng mục."""
import json

import numpy as np
import pytest

from spark.drift.metrics import psi
from spark.drift.online import OTHER, Detector, bin_of, build_reference, psi_counts

R = np.random.default_rng(0)
REF = build_reference({"brightness": R.normal(100, 10, 5000), "blur_lapvar": R.gamma(2, 30, 5000), "resolution": ["640x480"] * 4990 + ["1x1"] * 10})
LIMITS = {"brightness": 0.3, "blur_lapvar": 0.3, "resolution": 0.3}


def feed(det, n, bright=100, size="640x480", seed=1):
    r = np.random.default_rng(seed)
    out = [det.add({"brightness": r.normal(bright, 10), "blur_lapvar": r.gamma(2, 30), "resolution": size}) for _ in range(n)]
    return [x for x in out if x]


def test_alert_only_after_two_windows_in_a_row():
    d = Detector(REF, LIMITS)
    assert [x["alert"] for x in feed(d, 300)] == [[], [], []]
    assert [x["alert"] for x in feed(d, 100, bright=60)] == [[]]                # một cửa sổ lệch thì chưa báo
    assert [x["alert"] for x in feed(d, 100)] == [[]]                           # về bình thường: đếm lại từ đầu
    assert [x["alert"] for x in feed(d, 300, bright=60)] == [[], ["brightness"], ["brightness"]]


def test_new_resolution_is_seen_even_when_reference_has_one_size():
    assert psi([640.0] * 100, [2040.0] * 100) == 0                               # vì sao không dùng metrics.psi cho cỡ ảnh
    assert REF["resolution"]["names"] == ["640x480", OTHER] and bin_of(REF, "resolution", "2040x2040") == 1
    assert feed(Detector(REF, LIMITS), 200, size="2040x2040")[-1]["alert"] == ["resolution"]


def test_partial_window_and_missing_values():
    d = Detector(REF, LIMITS)
    assert feed(d, 99) == []
    r = d.add({"brightness": None, "blur_lapvar": float("nan")})
    assert set(r["psi"]) == set(LIMITS) and r["alert"] == []
    empty = [d.add({}) for _ in range(200)][-1]
    assert empty["psi"] == dict.fromkeys(LIMITS) and empty["alert"] == []


def test_counts_and_reference_survive_json():
    ref = json.loads(json.dumps(REF))
    assert ref == REF and sum(ref["brightness"]["counts"]) == 5000
    assert psi_counts([10, 10], [10, 10]) == pytest.approx(0)
    many = psi_counts([10, 30], [[10, 30], [30, 10]])
    assert many.shape == (2,) and many[0] < 1e-9 < many[1]


def test_value_on_an_edge_goes_to_the_upper_bin():
    e = REF["brightness"]["edges"]
    assert bin_of(REF, "brightness", e[0]) == 1 and bin_of(REF, "brightness", -1) == 0 and bin_of(REF, "brightness", 1e9) == len(e)


def test_few_measurements_give_no_verdict():
    r = np.random.default_rng(3)
    d = Detector(REF, LIMITS)
    row = lambda: {"brightness": r.normal(100, 10), "blur_lapvar": r.gamma(2, 30), "resolution": "640x480"}   # noqa: E731
    out = [d.add(row() if i % 10 == 0 else {}) for i in range(300)]
    assert [x["psi"] for x in out if x] == [dict.fromkeys(LIMITS)] * 3
    half = [d.add(row() if i % 2 == 0 else {}) for i in range(100)][-1]
    assert None not in half["psi"].values()


def test_reference_drops_missing_and_groups_rare_sizes():
    ref = build_reference({"brightness": [1.0, None, 2.0], "blur_lapvar": [1.0, float("nan")], "resolution": ["a"] * 198 + ["b", None, "c"]})
    assert sum(ref["brightness"]["counts"]) == 2 and ref["resolution"] == {"names": ["a", OTHER], "counts": [198, 2]}
    with pytest.raises(ValueError):
        build_reference({"brightness": [None], "blur_lapvar": [1.0], "resolution": ["a"]})


def test_experiment_counts_like_the_detector():
    pd = pytest.importorskip("pandas")
    pytest.importorskip("cv2")
    e14 = pytest.importorskip("experiments.e14_online_drift")
    r, seen = np.random.default_rng(5), 0
    for _ in range(20):
        n = 1050
        d = pd.DataFrame({"brightness": r.normal(100 + 12 * (np.arange(n) // 150 % 2), 10), "blur_lapvar": r.gamma(2, 30, n),
                          "resolution": np.where(np.arange(n) // 210 % 2, "2x2", "640x480")})
        hit = e14.alerts(e14.windows(REF, e14.binned(REF, d), np.arange(n), 100), LIMITS)
        det = Detector(REF, LIMITS)
        out = [x for x in (det.add(x) for x in d.to_dict("records")) if x]
        assert hit.tolist() == [bool(x["alert"]) for x in out]
        seen += hit.sum()
    assert 0 < seen < 200


# ---------- mốc theo ngày khám (experiments/e14_by_date.py): mốc không được nhìn thấy ảnh của luồng. Số liệu bịa.

@pytest.fixture
def by_date():
    pytest.importorskip("pandas")
    pytest.importorskip("cv2")
    from experiments import e14_by_date, e14_online_drift
    e14_by_date.e14 = e14_online_drift
    return e14_by_date


def dated_images(n=900, seed=0):
    pd = pytest.importorskip("pandas")
    """Mỗi ngày một lượt khám ba ảnh từ 2014-07-01; bệnh nhân thứ k quay lại sau 100 lượt. Dòng bị xáo để không dựa vào thứ tự sẵn có."""
    r, visit = np.random.default_rng(seed), np.arange(n) // 3
    day = pd.Timestamp("2014-07-01") + pd.to_timedelta(visit * 5, unit="D")
    d = pd.DataFrame({"image_id": np.arange(n), "case_id": [f"c{v:04d}" for v in visit], "patient_key": visit % 100 + 1000 * (visit // 200),
                      "source_path": [f"{i:04d}.jpg" for i in range(n)], "exam_date": day.strftime("%Y-%m-%d"),
                      "brightness": r.normal(100, 10, n), "blur_lapvar": r.gamma(2, 30, n), "resolution": "a"})
    d["split"] = np.where(d.patient_key % 4 == 0, "val", np.where(d.patient_key % 4 == 1, None, "train"))
    return d.sample(frac=1, random_state=seed)


def test_reference_only_uses_the_past(by_date):
    d = dated_images()
    cut = d.exam_date.sort_values().iloc[450]                                                        # đúng một ngày có lượt khám
    ref, live = by_date.before_after(d, cut, by_date.ROP_VL_SINCE)
    assert set(ref.split) == {"train"} and ref.exam_date.min() >= by_date.ROP_VL_SINCE and ref.exam_date.max() < cut <= live.exam_date.min()
    assert not set(ref.patient_key) & set(live.patient_key) and len(live) > 100
    assert live.image_id.is_monotonic_increasing and {"train", "val"} <= set(live.split.dropna())       # luồng đúng thứ tự, gồm mọi tập
    last = by_date.before_after(d, cut, by_date.ROP_VL_SINCE, 30)[0]
    assert len(last) == 30 and set(last.image_id) == set(ref.image_id.nlargest(30))


def test_exported_reference_is_checked_on_images_outside_train(by_date):
    ref, live = by_date.before_after(dated_images(), by_date.EXPORTED, by_date.ROP_VL_SINCE, 50)
    assert len(ref) == 50 and set(ref.split) == {"train"} and "train" not in set(live.split) and live.split.isna().any()
    assert live.exam_date.min() >= by_date.ROP_VL_SINCE and not set(ref.patient_key) & set(live.patient_key)


def test_calibration_only_uses_the_watched_features(by_date):
    e14, d = by_date.e14, dated_images(1500)
    args = dict(w=100, n=300, reps=20, splits=10)
    runs = {f: e14.calibrate(np.random.default_rng(0), d, **args, features=f) for f in (e14.NUMERIC, e14.FEATURES)}
    assert [set(t) for t in runs.values()] == [set(e14.NUMERIC), set(e14.FEATURES)]
    noisy = d.assign(resolution=np.where(d.image_id % 3 == 0, d.image_id.astype(str), "a"))           # cỡ ảnh nhiễu không đổi ngưỡng hai đặc trưng kia
    assert e14.calibrate(np.random.default_rng(0), noisy, **args, features=e14.NUMERIC) == runs[e14.NUMERIC]


def test_false_alarm_target_covers_all_watched_features(by_date, monkeypatch):
    e14, d = by_date.e14, dated_images(1500)
    monkeypatch.setattr(e14, "FLOOR", 0)
    args = dict(w=100, n=400, reps=400, splits=20)
    both = e14.calibrate(np.random.default_rng(0), d, **args, features=e14.NUMERIC)
    for f in e14.NUMERIC:                                                    # 5 % cho cả bộ nên mỗi ngưỡng phải cao hơn khi theo dõi riêng nó
        assert both[f] > e14.calibrate(np.random.default_rng(0), d, **args, features=(f,))[f]


def test_thresholds_are_calibrated_on_the_reference_only(by_date, monkeypatch):
    d, seen = dated_images(), []
    monkeypatch.setattr(by_date, "load", lambda: (d, None, None))
    monkeypatch.setattr(by_date, "with_dates", lambda x: x)
    monkeypatch.setattr(by_date, "calibrate", lambda rng, train, *a, **k: seen.append(train) or dict.fromkeys(k["features"], 0.0))
    cut = "2016-06-01"
    row, _ = by_date.cell((cut, "từ 2015, hai đặc trưng", 1))
    assert set(seen[0].image_id) == set(by_date.before_after(d, cut, by_date.ROP_VL_SINCE)[0].image_id) and seen[0].exam_date.max() < cut
    assert row["cửa sổ bị báo"] == 1.0                                       # ngưỡng 0: mọi cửa sổ có thể báo đều báo


def test_export_uses_the_latest_training_images(by_date, tmp_path, monkeypatch):
    import pandas as pd
    e14, d = by_date.e14, dated_images()
    qc = pd.concat([d.drop(columns=["exam_date", "source_path"]).assign(source="rop_vl", device=None),
                    d.drop(columns=["exam_date", "source_path"]).assign(image_id=lambda x: x.image_id + 10_000, source="ostrava", device="Clarity RetCam 3")])
    qc.assign(width=640, height=480).drop(columns="resolution").to_parquet(tmp_path / "qc.parquet")
    monkeypatch.setattr(e14, "OUT", str(tmp_path))
    with pytest.raises(SystemExit, match="e14_by_date prepare"):
        e14.export()
    d[["image_id", "exam_date", "source_path"]].to_parquet(tmp_path / "rop_vl_dates.parquet")
    e14.export()
    orgs = json.loads((tmp_path / "baseline.json").read_text(encoding="utf-8"))["orgs"]
    vl, last = orgs["org_rop_vl"], d[(d.split == "train") & (d.exam_date >= "2015-01-01")].nlargest(300, "image_id")
    assert set(orgs["org_ostrava"]["thresholds"]) == set(e14.FEATURES) and set(vl["thresholds"]) == set(e14.NUMERIC)
    assert vl["reference"] == {f: x for f, x in build_reference(last).items() if f in e14.NUMERIC}
    det = Detector(vl["reference"], vl["thresholds"])
    out = [det.add({"brightness": 200.0, "blur_lapvar": 60.0, "resolution": f"{i}x{i}"}) for i in range(200)]
    assert "brightness" in out[-1]["alert"] and "resolution" not in out[-1]["psi"]


# --- độ tin cậy dự đoán (experiments/e14_confidence.py) ---

@pytest.fixture
def confidence():
    pytest.importorskip("cv2")
    from experiments import e14_confidence
    return e14_confidence


def test_confidence_psi_matches_detector_definition(confidence):
    rng = np.random.default_rng(0)
    old, new = rng.gamma(3, 2, 500), rng.gamma(3, 3, 250)
    ref = confidence.reference(old)
    assert ref["counts"].sum() == 500 and len(ref["counts"]) == 10
    got = confidence.psi_of(ref, new, np.arange(250), 100)                     # 50 ảnh cuối chưa đủ cửa sổ
    want = [psi_counts(ref["counts"], np.histogram(new[i:i + 100], [-np.inf, *ref["edges"], np.inf])[0]) for i in (0, 100)]
    assert np.allclose(got, want)


def test_losing_colour_is_invisible_to_quality_features(confidence):
    import cv2
    img = np.random.default_rng(0).integers(0, 256, (64, 64, 3), np.uint8)
    grey = confidence.damage(img, "gray")
    assert (grey[..., 0] == grey[..., 2]).all() and not (img == grey).all()
    a, b = (cv2.cvtColor(x, cv2.COLOR_BGR2GRAY) for x in (img, grey))
    assert np.abs(a.astype(int) - b).max() <= 1
    assert confidence.damage(img, "dark50").mean() < 0.55 * img.mean()


def scored(n=60):
    """Bảng như `table`: RetCam 3 Ostrava (train, val, test) và các nguồn thay thế."""
    import pandas as pd
    rows = [("ostrava", "Clarity RetCam 3", s) for s in ("train", "val", "test")]
    rows += [("ostrava", "Phoenix ICON", s) for s in ("train", "test")] + [("hvdropdb", "Forus 3nethra Neo", s) for s in ("train", None)]
    out = []
    for source, device, split in rows:
        for k in range(n):
            out.append({"image_id": f"{source}-{device}-{split}-{k}", "source": source, "device": device, "split": split, "case_id": f"{device}-{split}-{k // 3}",
                        "patient_key": f"{device}-{split}-{k // 6}", "conf": np.nan if split == "train" else 1.0 + k, "rop": float(k < 9) if split == "test" else np.nan})
    return pd.DataFrame(out)


def test_incidents_never_use_training_images(confidence, tmp_path, monkeypatch):
    import pandas as pd
    monkeypatch.setattr(confidence, "OUT", str(tmp_path))
    every = scored()
    base = every[(every.device == "Clarity RetCam 3") & (every.split == "test")]
    z = pd.DataFrame([{"image_id": i, "kind": k, "z": 7.0} for i in base.image_id for k in confidence.KINDS])
    pd.DataFrame([{"image_id": i, "kind": k, "brightness": 1.0, "blur_lapvar": 2.0} for i in base.image_id for k in confidence.KINDS if k != "gray"]).to_parquet(tmp_path / "damaged.parquet")
    got = confidence.incidents("RetCam 3", every, z, base.assign(brightness=50.0, blur_lapvar=30.0))
    assert not any((g.split == "train").any() or g.conf.isna().any() for g in got.values())
    assert len(got["đổi sang Forus Neo"]) == 60 and set(got["đổi sang Phoenix ICON"].split) == {"test"}
    assert (got["tối 50 %"].conf == 7).all() and (got["tối 50 %"].brightness == 1).all()
    assert (got["mất màu"].conf == 7).all() and (got["mất màu"].brightness == 50).all()
    sick, well = (got[f"chỉ còn lượt khám {k} (không phải lỗi ảnh)"] for k in ("có ROP", "không ROP"))
    assert len(sick) == 9 and len(well) == 51 and not set(sick.case_id) & set(well.case_id)


def test_harm_reads_signed_logits(confidence, tmp_path, monkeypatch):
    monkeypatch.setattr(confidence, "OUT", str(tmp_path))
    every = scored(20)
    ids = every[(every.device == "Clarity RetCam 3") & (every.split == "test")].image_id.tolist()     # 9 ảnh đầu có ROP
    lines = [f"{i},none,{1 if k < 9 else -1}" for k, i in enumerate(ids)]
    lines += [f"{i},{kind},{0 if kind == 'gray' else (-1 if k < 9 else 1)}" for kind in confidence.KINDS for k, i in enumerate(ids)]
    (tmp_path / "logits_x.csv").write_text("\n".join(lines), encoding="utf-8")
    h = confidence.harm(every).set_index("ảnh")
    assert h.loc["none", ["AUC", "đổi kết luận", "độ nhạy", "độ đặc hiệu"]].tolist() == [1, 0, 1, 1]
    assert h.loc["blur2", ["AUC", "đổi kết luận", "độ nhạy", "độ đặc hiệu"]].tolist() == [0, 1, 0, 0]
    assert h.loc["gray", "AUC"] == 0.5 and h.loc["gray", "đổi kết luận"] == 11 / 20    # bằng điểm tính một nửa; logit 0 là "có ROP"


def test_confidence_threshold_splits_by_patient_and_has_a_floor(confidence, monkeypatch):
    from experiments import e14_online_drift as e14
    d, seen, real = scored(120).query("device == 'Clarity RetCam 3' and split == 'val'"), [], e14.group
    monkeypatch.setattr(e14, "group", lambda x: seen.append(set(x.patient_key)) or real(x))
    refs = []
    monkeypatch.setattr(confidence, "reference", lambda v, f=confidence.reference: refs.append(set(v)) or f(v))
    t = confidence.threshold(np.random.default_rng(0), d, w=50, n=200, splits=3, reps=2)
    assert t >= e14.FLOOR and len(seen) == 3
    for live, ref in zip(seen, refs):
        assert not live & set(d.patient_key[d.conf.isin(ref)])
    monkeypatch.setattr(e14, "FLOOR", 99)
    assert confidence.threshold(np.random.default_rng(0), d, w=50, n=200, splits=1, reps=1) == 99
