"""Sinh colab/train_lodo.ipynb. Mã nằm ở colab/lodo.py, colab/oof.py và colab/train_cnn.py; sửa xong chạy lại:
    python colab/make_lodo_nb.py
"""
import os

import nbformat as nbf

import make_train_nb as base

HERE = os.path.dirname(os.path.abspath(__file__))

INTRO = """# Huấn luyện bỏ một nguồn (Colab T4)

Mỗi lần bỏ hẳn một bộ dữ liệu khỏi train và val, huấn luyện trên các bộ còn lại, rồi chấm chính bộ bị bỏ. Kết quả cho biết mô hình
còn dùng được đến đâu ở nơi chưa từng góp dữ liệu.

- Lần lượt bỏ ROP-VL, Ostrava, HVDROPDB; mỗi lần cả bốn mô hình. Cùng cấu hình với `train_cnn.ipynb`. **Không đọc test và test ngoài.**
- Ước lượng khoảng 3 giờ T4 (tối đa khoảng 4 giờ nếu không lần nào dừng sớm): ROP-VL 70 phút, Ostrava 25 phút, HVDROPDB 90 phút (tính từ thời gian mỗi ảnh của `train_oof.ipynb`). Mất phiên
  thì mở lại và Run all: phần đã xong được bỏ qua, phần đang dở chạy tiếp từ checkpoint gần nhất (lưu khoảng 10 phút một lần).
- Muốn dừng sớm thì dừng sau khi xong một nguồn; mỗi nguồn dùng được riêng.
- Kết quả ở `landing/_colab/kind=lodo/dv={DV}/model={tên}/run={mã}/`: `held={nguồn}.csv` và `held={nguồn}.json`.

Kết quả nghiên cứu, không dùng để chẩn đoán.
"""

LODO_CFG = '''HELD = ["rop_vl", "ostrava", "hvdropdb"]      # thứ tự chạy; số trong checkpoint theo TAGS nên đổi thứ tự không sao
TAGS = {"rop_vl": 1, "ostrava": 2, "hvdropdb": 3}
SAVE_EVERY = 600                      # giây giữa hai lần lưu checkpoint lên Drive
KIND = "lodo_smoke" if SMOKE else "lodo"
import io
import oof, lodo
'''

TRAIN = '''cfg = {**tcnn.DEFAULTS, **CONFIG}
assert set(cfg) == set(tcnn.DEFAULTS), set(cfg) - set(tcnn.DEFAULTS)
for source in HELD:
    a, b, c = lodo.split(data["train"], data["val"], source)
    print(f"bỏ {source}: train {len(a)}, val {len(b)}, chấm {len(c)} ảnh (dương {sum(m['rop_binary'] for _, m in c)})")

def read_held(out, source):
    """Thông tin của nguồn đã xong, hoặc None. Tệp json ghi sau cùng và giữ SHA256 của csv, nên bản chép dở không được nhận."""
    try:
        info = json.loads(get_bytes(f"{out}held={source}.json") or "null")
    except ValueError:
        return None
    b = get_bytes(f"{out}held={source}.csv")
    return info if info and b and hashlib.sha256(b).hexdigest() == info["csv_sha256"] else None

results = {}
for source in HELD:
    for name in MODELS:
        run = tcnn.run_id(name, {**cfg, "lodo": lodo.VERSION}, manifest["checksum"])
        out = f"landing/_colab/kind={KIND}/dv={DV}/model={name}/run={run}/"
        info = read_held(out, source)
        if info:
            print("bỏ", source, name, run, "đã xong, bỏ qua")
        else:
            print("bỏ", source, name, run)
            torch.manual_seed(cfg["seed"])
            model = timm.create_model(name, pretrained=PRETRAINED, num_classes=1, drop_rate=cfg["drop_rate"])
            pre = timm.data.resolve_data_config({}, model=model)
            norm = (pre["mean"], pre["std"])
            ckpt = oof.Checkpoint(lambda: get_bytes(out + "last.pt"), lambda b: put_bytes(b, out + "last.pt"), TAGS[source], SAVE_EVERY)
            info, preds = lodo.run(model, data["train"], data["val"], source, TAGS[source], cfg, norm, ckpt, WORKERS)
            buf = io.StringIO()
            w = csv.DictWriter(buf, preds[0].keys())
            w.writeheader()
            w.writerows(preds)
            b = buf.getvalue().encode()
            info.update({"kind": KIND, "model": name, "run": run, "task": "rop_binary", "data_version": DV, "data_checksum": manifest["checksum"],
                         "config": cfg, "lodo_version": lodo.VERSION, "mean": list(norm[0]), "std": list(norm[1]), "pretrained": PRETRAINED,
                         "csv_sha256": hashlib.sha256(b).hexdigest(), "train_code_sha256": sha256(tcnn.__file__), "oof_code_sha256": sha256(oof.__file__),
                         "lodo_code_sha256": sha256(lodo.__file__), "torch": torch.__version__, "timm": timm.__version__, "gpu": GPU,
                         "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
            put_bytes(b, f"{out}held={source}.csv")
            put_bytes(json.dumps(info, indent=2, ensure_ascii=False).encode(), f"{out}held={source}.json")      # ghi sau cùng
            del model, ckpt
            gc.collect()
            torch.cuda.empty_cache()
        results[source, name] = info
'''

SHOW = '''def fmt(v): return "-" if v is None else f"{v:.3f}"
for (source, name), i in results.items():
    print(f"bỏ {source:9} {name:30} n={i['n']:4} dương={i['pos']:4} AUC {fmt(i['auc'])} (CI 95 % {' đến '.join(map(fmt, i['auc_ci95'] or [None, None]))}); "
          f"AUC val các nguồn còn lại {fmt(i['best_val_auc'])}, epoch {i['best_epoch']}/{i['epochs_run']}")
print("đủ", len(results), "lần huấn luyện")
if SOURCE == "drive":
    drive.flush_and_unmount()         # đợi Drive nhận đủ tệp trước khi tắt máy ảo
'''


def main():
    md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell
    files = []
    for name in ("train_cnn.py", "oof.py", "lodo.py"):
        with open(os.path.join(HERE, name), encoding="utf-8") as f:
            files.append(code(f"%%writefile {name}\n" + f.read()))
    nb = nbf.v4.new_notebook()
    nb.metadata.update({"accelerator": "GPU", "colab": {"provenance": [], "gpuType": "T4"},
                        "kernelspec": {"name": "python3", "display_name": "Python 3"}})
    nb.cells = [md(INTRO), code(base.CFG), code(base.INSTALL), *files, code(base.SETUP), code(LODO_CFG), md("## Lấy shard, kiểm SHA256"),
                code(base.FETCH), md("## Huấn luyện bỏ từng nguồn"), code(TRAIN), md("## Kết quả"), code(SHOW)]
    for k, c in enumerate(nb.cells):
        c["id"] = f"c{k:02d}"
    path = os.path.join(HERE, "train_lodo.ipynb")
    nbf.write(nb, path)
    print(path)


if __name__ == "__main__":
    main()
