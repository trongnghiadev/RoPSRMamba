"""Chạy thử colab/train_oof.ipynb trên CPU: mô hình nhẹ (hoặc MODEL), trọng số ngẫu nhiên, 64 ảnh mỗi split, ảnh 64 px, 2 epoch; ngắt giữa chừng rồi
chạy lại, và làm hỏng một tệp. Chỉ kiểm mã chạy hết; AUC không có ý nghĩa. Ghi vào kind=oof_smoke.
    python colab/smoke_oof.py [LAKE_DIR [MODEL]]
"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    sys.path.insert(0, HERE)
    lake = sys.argv[1] if len(sys.argv) > 1 else "work/lake"
    name = sys.argv[2] if len(sys.argv) > 2 else "mobilenetv3_small_050"
    with open(os.path.join(HERE, "train_oof.ipynb"), encoding="utf-8") as f:
        cells = ["".join(c["source"]) for c in json.load(f)["cells"] if c["cell_type"] == "code"]
    cfg, setup, oof_cfg, fetch, train, show = [c for c in cells if not c.startswith("%")]
    with tempfile.TemporaryDirectory() as tmp:
        ns = {}
        exec(cfg, ns)
        assert len(sys.argv) < 3 or name in ns["MODELS"], ns["MODELS"]
        ns.update(SOURCE="local", LAKE_DIR=lake, WORK=tmp, MODELS=[name], PRETRAINED=False, LIMIT=64, WORKERS=0,
                  CONFIG={"size": 64, "batch": 16, "epochs": 2})
        shutil.rmtree(f"{lake}/landing/_colab/kind=oof_smoke/dv={ns['DV']}/model={name}", ignore_errors=True)
        for c in (setup, oof_cfg, fetch):
            exec(c, ns)
        ns["SAVE_EVERY"] = 0                                # lưu mỗi epoch, để có checkpoint khi ngắt
        real, calls = ns["put_bytes"], []

        def cut(b, key):
            real(b, key)
            calls.append(key)
            if len(calls) == 5:                             # phần 0: 2 checkpoint, csv, json; phần 1: checkpoint epoch 1 rồi mất phiên
                raise KeyboardInterrupt
        ns["put_bytes"] = cut
        try:
            exec(train, ns)
            raise AssertionError("không bị ngắt")
        except KeyboardInterrupt:
            pass
        ns["put_bytes"] = real
        out = f"{lake}/{ns['out']}"
        assert sorted(os.listdir(out)) == ["fold=0.csv", "fold=0.json", "last.pt"]
        exec(train, ns)
        exec(show, ns)
        infos, preds = ns["results"][name]
        assert len(preds) == 64 and [i["epochs_run"] for i in infos] == [2] * 5
        with open(f"{out}fold=3.csv", "a") as f:
            f.write("x")                                    # chép dở: chỉ phần 3 phải chạy lại, cho cùng kết quả
        exec(train, ns)
        again_infos, again = ns["results"][name]
        assert again == preds and [i["created_at"] for k, i in enumerate(again_infos) if k != 3] == [i["created_at"] for k, i in enumerate(infos) if k != 3]
        table = ns["pq"].read_table(f"{out}oof_probs.parquet", partitioning=None)
        assert table.num_rows == 64 and [r["logit"] for r in table.to_pylist()] == [r["logit"] for r in preds]
    print("OK")


if __name__ == "__main__":
    main()
