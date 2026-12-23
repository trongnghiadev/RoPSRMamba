"""Sinh colab/train_oof.ipynb. Mã nằm ở colab/oof.py và colab/train_cnn.py; sửa xong chạy lại:
    python colab/make_oof_nb.py
"""
import os

import nbformat as nbf

import make_train_nb as base

HERE = os.path.dirname(os.path.abspath(__file__))

INTRO = """# Xác suất out-of-fold cho ảnh train (Colab T4)

Chia ảnh train thành 5 phần theo nhóm bệnh nhân. Mỗi mô hình huấn luyện 5 lần, mỗi lần trên 4 phần, rồi chấm phần còn lại. Ảnh nào cũng
được chấm bởi mô hình chưa từng thấy bệnh nhân đó. Kết quả dùng để tìm nhãn nghi sai.

- Cùng cấu hình với `train_cnn.ipynb`. Epoch chọn theo AUC val. **Không đọc test và test ngoài.**
- Cả bốn mô hình ước lượng khoảng 6 giờ T4, tối đa khoảng 9 giờ nếu không phần nào dừng sớm. Mất phiên thì mở lại và Run all: phần đã xong được bỏ qua, phần đang dở chạy tiếp từ
  checkpoint gần nhất (lưu khoảng 10 phút một lần).
- Kết quả ở `landing/_colab/kind=oof/dv={DV}/model={tên}/run={mã}/`: `fold=0..4.csv`, `fold=0..4.json`, và `oof_probs.parquet` khi
  đủ 5 phần.

Kết quả nghiên cứu, không dùng để chẩn đoán.
"""

OOF_CFG = '''FOLDS = 5
FOLD_SEED = 0
SAVE_EVERY = 600                      # giây giữa hai lần lưu checkpoint lên Drive
KIND = "oof_smoke" if SMOKE else "oof"
import io
import pyarrow as pa, pyarrow.parquet as pq
import oof
'''

TRAIN = '''cfg = {**tcnn.DEFAULTS, **CONFIG}
assert set(cfg) == set(tcnn.DEFAULTS), set(cfg) - set(tcnn.DEFAULTS)
rows = data["train"]
fold = oof.assign(rows, FOLDS, FOLD_SEED)
for f in range(FOLDS):
    y = [m["rop_binary"] for (_, m), k in zip(rows, fold) if k == f]
    print("phần", f, len(y), "ảnh, dương", sum(y))

def read_fold(out, f):
    """(thông tin, dòng) của phần đã xong, hoặc None. Tệp json ghi sau cùng và giữ SHA256 của csv, nên bản chép dở không được nhận."""
    try:
        info = json.loads(get_bytes(f"{out}fold={f}.json") or "null")
    except ValueError:
        return None
    b = get_bytes(f"{out}fold={f}.csv")
    if not info or not b or hashlib.sha256(b).hexdigest() != info["csv_sha256"]:
        return None
    part = list(csv.DictReader(io.StringIO(b.decode())))
    for r in part:
        r.update(fold=int(r["fold"]), rop_binary=int(r["rop_binary"]), logit=float(r["logit"]), device=r["device"] or None)
    return info, part

results = {}
for name in MODELS:
    run = tcnn.run_id(name, {**cfg, "folds": FOLDS, "fold_seed": FOLD_SEED, "split": oof.SPLIT_VERSION}, manifest["checksum"])
    out = f"landing/_colab/kind={KIND}/dv={DV}/model={name}/run={run}/"
    infos, preds = [], []
    for f in range(FOLDS):
        done = read_fold(out, f)
        if done:
            print(name, run, "phần", f, "đã xong, bỏ qua")
        else:
            print(name, run, "phần", f)
            torch.manual_seed(cfg["seed"])
            model = timm.create_model(name, pretrained=PRETRAINED, num_classes=1, drop_rate=cfg["drop_rate"])
            pre = timm.data.resolve_data_config({}, model=model)
            norm = (pre["mean"], pre["std"])
            ckpt = oof.Checkpoint(lambda: get_bytes(out + "last.pt"), lambda b: put_bytes(b, out + "last.pt"), f, SAVE_EVERY)
            st, info, part = oof.run_fold(model, rows, data["val"], fold, f, cfg, norm, ckpt, WORKERS)
            buf = io.StringIO()
            w = csv.DictWriter(buf, part[0].keys())
            w.writeheader()
            w.writerows(part)
            b = buf.getvalue().encode()
            info.update({"kind": KIND, "model": name, "run": run, "task": "rop_binary", "data_version": DV, "data_checksum": manifest["checksum"],
                         "config": cfg, "folds": FOLDS, "fold_seed": FOLD_SEED, "fold_version": oof.SPLIT_VERSION, "mean": list(norm[0]), "std": list(norm[1]), "pretrained": PRETRAINED,
                         "csv_sha256": hashlib.sha256(b).hexdigest(), "train_code_sha256": sha256(tcnn.__file__), "oof_code_sha256": sha256(oof.__file__),
                         "torch": torch.__version__, "timm": timm.__version__, "gpu": GPU,
                         "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
            put_bytes(b, f"{out}fold={f}.csv")
            put_bytes(json.dumps(info, indent=2, ensure_ascii=False).encode(), f"{out}fold={f}.json")      # ghi sau cùng
            done = info, part
            del model, st, ckpt
            gc.collect()
            torch.cuda.empty_cache()
        infos.append(done[0])
        preds += done[1]
    oof.check_complete(rows, preds)
    preds.sort(key=lambda r: r["image_id"])
    table = pa.Table.from_pylist([{"model": name, "run": run, **r} for r in preds]).replace_schema_metadata(
        {"data_version": DV, "data_checksum": manifest["checksum"], "pretrained": str(PRETRAINED).lower()})
    pq.write_table(table, f"{WORK}/oof_probs.parquet")
    put(f"{WORK}/oof_probs.parquet", out + "oof_probs.parquet")
    results[name] = infos, preds
'''

SHOW = '''def fmt(v): return "-" if v is None else f"{v:.3f}"
def part_auc(part): return fmt(tcnn.auc([r["rop_binary"] for r in part], [r["logit"] for r in part]))
for name, (infos, preds) in results.items():
    print(f"{name}: {len(preds)} ảnh, AUC out-of-fold {part_auc(preds)}")
    for i in infos:
        print(f"    phần {i['fold']}: n={i['n']:4} dương={i['pos']:4} AUC {fmt(i['auc'])}; AUC val {fmt(i['best_val_auc'])}, epoch {i['best_epoch']}/{i['epochs_run']}")
    for s in sorted({r["source"] for r in preds}):
        print(f"    {s:24} AUC {part_auc([r for r in preds if r['source'] == s])}")
print("đủ", len(results), "mô hình")
if SOURCE == "drive":
    drive.flush_and_unmount()         # đợi Drive nhận đủ tệp trước khi tắt máy ảo
'''


def main():
    md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell
    files = []
    for name in ("train_cnn.py", "oof.py"):
        with open(os.path.join(HERE, name), encoding="utf-8") as f:
            files.append(code(f"%%writefile {name}\n" + f.read()))
    nb = nbf.v4.new_notebook()
    nb.metadata.update({"accelerator": "GPU", "colab": {"provenance": [], "gpuType": "T4"},
                        "kernelspec": {"name": "python3", "display_name": "Python 3"}})
    nb.cells = [md(INTRO), code(base.CFG), code(base.INSTALL), *files, code(base.SETUP), code(OOF_CFG), md("## Lấy shard, kiểm SHA256"),
                code(base.FETCH), md("## Huấn luyện 5 phần"), code(TRAIN), md("## Kết quả"), code(SHOW)]
    for k, c in enumerate(nb.cells):
        c["id"] = f"c{k:02d}"
    path = os.path.join(HERE, "train_oof.ipynb")
    nbf.write(nb, path)
    print(path)


if __name__ == "__main__":
    main()
