"""Chạy thử colab/train_cnn.ipynb trên CPU: mô hình nhẹ (hoặc MODEL), trọng số ngẫu nhiên, 64 ảnh mỗi split, ảnh 128 px, 2 epoch, rồi chạy lại
để kiểm nhánh "đã xong" và nhánh thiếu best.pt. Chỉ kiểm mã chạy hết; AUC không có ý nghĩa. Ghi vào kind=checkpoint_smoke.
    python colab/smoke_train.py [LAKE_DIR [MODEL]]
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
    with open(os.path.join(HERE, "train_cnn.ipynb"), encoding="utf-8") as f:
        cells = ["".join(c["source"]) for c in json.load(f)["cells"] if c["cell_type"] == "code"]
    cells = [c for c in cells if not c.startswith("%")]
    name = sys.argv[2] if len(sys.argv) > 2 else "mobilenetv3_small_050"
    with tempfile.TemporaryDirectory() as tmp:
        ns = {}
        exec(cells[0], ns)
        assert len(sys.argv) < 3 or name in ns["MODELS"], ns["MODELS"]
        ns.update(SOURCE="local", LAKE_DIR=lake, WORK=tmp, MODELS=[name], PRETRAINED=False, LIMIT=64, WORKERS=0,
                  CONFIG={"size": 128, "batch": 16, "epochs": 2})
        shutil.rmtree(f"{lake}/landing/_colab/kind=checkpoint_smoke/dv={ns['DV']}/model={name}", ignore_errors=True)
        for c in cells[1:]:
            exec(c, ns)
        first = ns["results"][name]
        exec(cells[3], ns)                                  # ô huấn luyện lần hai: đọc metrics.json, không huấn luyện lại
        assert ns["results"][name] == first and first["epochs_run"] == 2 and first["kind"] == "checkpoint_smoke"
        best = f"{lake}/{ns['out']}best.pt"
        with open(f"{lake}/{ns['out']}metrics.json", "w") as f:
            f.write("{")                                    # chép dở
        os.remove(best)                                     # như khi Drive chưa kịp nhận best.pt: đánh giá lại, không huấn luyện lại
        exec(cells[3], ns)
        again = ns["results"][name]
        assert os.path.exists(best) and again["history"] == first["history"] and again["val"] == first["val"]
        files = sorted(os.listdir(f"{lake}/{ns['out']}"))
        assert files == ["best.pt", "last.pt", "metrics.json", "val_probs.csv"], files
    print("OK")


if __name__ == "__main__":
    main()
