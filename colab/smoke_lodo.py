"""Chạy thử colab/train_lodo.ipynb trên CPU: mô hình nhẹ (hoặc MODEL), trọng số ngẫu nhiên, ảnh 64 px, 2 epoch, 48 ảnh mỗi nguồn ở train và 24 ở
val; ngắt giữa chừng rồi chạy lại, và làm hỏng một tệp. Chỉ kiểm mã chạy hết; AUC không có ý nghĩa. Ghi vào kind=lodo_smoke.
    python colab/smoke_lodo.py [LAKE_DIR [MODEL]]
"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def few(rows, n):
    """n ảnh đầu mỗi nguồn, một nửa dương."""
    out = []
    for s in ("rop_vl", "ostrava", "hvdropdb"):
        for y in (0, 1):
            out += [r for r in rows if (r[1]["source"], r[1]["rop_binary"]) == (s, y)][:n // 2]
    return out


def main():
    sys.path.insert(0, HERE)
    lake = sys.argv[1] if len(sys.argv) > 1 else "work/lake"
    name = sys.argv[2] if len(sys.argv) > 2 else "mobilenetv3_small_050"
    with open(os.path.join(HERE, "train_lodo.ipynb"), encoding="utf-8") as f:
        cells = ["".join(c["source"]) for c in json.load(f)["cells"] if c["cell_type"] == "code"]
    cfg, setup, lodo_cfg, fetch, train, show = [c for c in cells if not c.startswith("%")]
    with tempfile.TemporaryDirectory() as tmp:
        ns = {}
        exec(cfg, ns)
        assert len(sys.argv) < 3 or name in ns["MODELS"], ns["MODELS"]
        ns.update(SOURCE="local", LAKE_DIR=lake, WORK=tmp, MODELS=[name], PRETRAINED=False, WORKERS=0, CONFIG={"size": 64, "batch": 16, "epochs": 2})
        for c in (setup, lodo_cfg, fetch):
            exec(c, ns)
        assert ns["KIND"] == "lodo_smoke"
        shutil.rmtree(f"{lake}/landing/_colab/kind=lodo_smoke/dv={ns['DV']}/model={name}", ignore_errors=True)
        ns["data"] = {"train": few(ns["data"]["train"], 48), "val": few(ns["data"]["val"], 24)}
        ns["SAVE_EVERY"] = 0                                # lưu mỗi epoch, để có checkpoint khi ngắt
        real, calls = ns["put_bytes"], []

        def cut(b, key):
            real(b, key)
            calls.append(key)
            if len(calls) == 5:                             # nguồn 1: 2 checkpoint, csv, json; nguồn 2: checkpoint epoch 1 rồi mất phiên
                raise KeyboardInterrupt
        ns["put_bytes"] = cut
        try:
            exec(train, ns)
            raise AssertionError("không bị ngắt")
        except KeyboardInterrupt:
            pass
        ns["put_bytes"] = real
        out = f"{lake}/{ns['out']}"
        assert sorted(os.listdir(out)) == ["held=rop_vl.csv", "held=rop_vl.json", "last.pt"]
        logs, ns["print"] = [], lambda *a: logs.append(" ".join(map(str, a)))
        fit = ns["tcnn"].fit
        ns["tcnn"].fit = lambda *a, **k: fit(*a[:8], ns["print"], **k)      # bắt dòng "chạy tiếp"
        exec(train, ns)
        ns["tcnn"].fit = fit
        del ns["print"]
        assert [s for s in logs if s.startswith("chạy tiếp")] and "chạy tiếp sau epoch 1" in "\n".join(logs), logs
        exec(show, ns)
        first = ns["results"]
        assert {s for s, _ in first} == {"rop_vl", "ostrava", "hvdropdb"} and all(i["epochs_run"] == 2 and i["n"] in (70, 72) for i in first.values()), first
        with open(f"{out}held=ostrava.csv", "a") as f:
            f.write("x")                                    # chép dở: chỉ nguồn này phải chạy lại, cho cùng kết quả
        exec(train, ns)
        again = ns["results"]
        assert {s for (s, _), i in again.items() if i["created_at"] != first[s, name]["created_at"]} == {"ostrava"}
        assert again["ostrava", name]["csv_sha256"] == first["ostrava", name]["csv_sha256"]
    print("OK")


if __name__ == "__main__":
    main()
