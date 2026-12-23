"""Sinh colab/train_cnn.ipynb (đề tài §6.7). Mã huấn luyện nằm ở colab/train_cnn.py; sửa xong chạy lại:
    python colab/make_train_nb.py
"""
import os

import nbformat as nbf

HERE = os.path.dirname(os.path.abspath(__file__))

INTRO = """# Huấn luyện CNN phân loại ROP (Colab T4)

DenseNet-121, EfficientNet-B0, MobileNetV3-Large và Xception, pretrained ImageNet, ảnh silver 512 px, nhãn `rop_binary`.

- Đọc shard train và val của `data_version`, kiểm SHA256. **Không đọc test và test ngoài**: hai tập đó chỉ dùng khi mô hình đã khóa.
- Checkpoint sau mỗi epoch. Mất phiên thì mở lại và Run all: notebook tự chạy tiếp, mô hình đã xong thì bỏ qua.
- Chọn epoch theo AUC val, dừng sớm sau `patience` epoch không tăng.
- Kết quả ở `landing/_colab/kind=checkpoint/dv={DV}/model={tên}/run={mã}/`: `last.pt`, `best.pt`, `val_probs.csv`,
  `metrics.json` (AUC val, CI bootstrap theo bệnh nhân, AUC theo nguồn và theo thiết bị).

AUC val hơi lạc quan vì val được dùng để chọn epoch. Kết quả nghiên cứu, không dùng để chẩn đoán.
"""

CFG = '''# ---- cấu hình ----
SOURCE = "drive"                      # "drive", "s3" hoặc "local" (chạy thử trên máy)
DRIVE_ROOT = "/content/drive/MyDrive/rop_lake"
LAKE_DIR = "work/lake"                # chỉ dùng khi SOURCE = "local"
DV = "dv-20261222-3"
WORK = "/content/train"
MODELS = ["densenet121.ra_in1k", "efficientnet_b0.ra_in1k", "mobilenetv3_large_100.ra_in1k", "legacy_xception.tf_in1k"]
CONFIG = {}                           # ghi đè tcnn.DEFAULTS, ví dụ {"size": 384, "epochs": 20}
WORKERS = 2
PRETRAINED = True                     # False chỉ để chạy thử
LIMIT = None                          # số ảnh mỗi split, chỉ để chạy thử
'''

INSTALL = "%pip install -q timm==1.0.31 boto3"

SETUP = '''import csv, gc, hashlib, json, os, shutil, time
import torch, timm
import train_cnn as tcnn

GPU = torch.cuda.get_device_name(0) if torch.cuda.is_available() else None
assert GPU or SOURCE == "local", "chọn Runtime → Change runtime type → GPU"
SMOKE = not PRETRAINED or LIMIT is not None
assert not SMOKE or SOURCE == "local", "PRETRAINED=False và LIMIT chỉ dùng khi chạy thử"
KIND = "checkpoint_smoke" if SMOKE else "checkpoint"
if SOURCE == "s3":
    import boto3
    from google.colab import userdata
    s3 = boto3.client("s3", region_name="ap-south-1", aws_access_key_id=userdata.get("AWS_ACCESS_KEY_ID"),
                      aws_secret_access_key=userdata.get("AWS_SECRET_ACCESS_KEY"))
    BUCKET = userdata.get("ROP_BUCKET")
    def fetch(key, dst): s3.download_file(BUCKET, key, dst)
    def put(src, key): s3.upload_file(src, BUCKET, key)
    def exists(key):
        try:
            s3.head_object(Bucket=BUCKET, Key=key)
            return True
        except s3.exceptions.ClientError as e:
            if e.response["ResponseMetadata"]["HTTPStatusCode"] == 404:
                return False
            # 403: không phân biệt được "chưa có" với "không được đọc"; huấn luyện lại từ đầu sẽ ghi đè checkpoint cũ
            raise RuntimeError(f"không đọc được {key}: colab-trainer cần quyền đọc landing/_colab/kind=checkpoint/") from e
else:
    if SOURCE == "drive":
        from google.colab import drive
        drive.mount("/content/drive")
    ROOT = DRIVE_ROOT if SOURCE == "drive" else LAKE_DIR
    def fetch(key, dst): shutil.copyfile(f"{ROOT}/{key}", dst)
    def exists(key): return os.path.exists(f"{ROOT}/{key}")
    def put(src, key):                # chép sang tên tạm rồi đổi tên: ngắt giữa chừng thì bản cũ còn nguyên
        dst = f"{ROOT}/{key}"
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(src, dst + ".tmp")
        os.replace(dst + ".tmp", dst)

def put_bytes(data, key):
    with open(f"{WORK}/upload.tmp", "wb") as f:
        f.write(data)
    put(f"{WORK}/upload.tmp", key)

def get_bytes(key):
    if not exists(key):
        return None
    fetch(key, f"{WORK}/download.tmp")
    with open(f"{WORK}/download.tmp", "rb") as f:
        return f.read()

os.makedirs(WORK, exist_ok=True)
print(torch.__version__, timm.__version__, GPU)
'''

FETCH = '''def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

manifest = json.loads(get_bytes(f"shards/{DV}/manifest.json"))
assert manifest["data_version"] == DV
data = {}
for split in ("train", "val"):
    data[split] = []
    for s in (s for s in manifest["shards"] if s["split"] == split):
        dst = f"{WORK}/{split}-{s['shard']:06d}.tar"
        if not (os.path.exists(dst) and sha256(dst) == s["sha256"]):
            fetch(s["uri"], dst)
        assert sha256(dst) == s["sha256"], f"{s['uri']}: SHA256 khác manifest"
        data[split] += tcnn.read_tar(dst)
    assert len(data[split]) == manifest["counts"][split], split
    data[split] = data[split][:LIMIT]
    print(split, len(data[split]), "ảnh, dương", sum(m["rop_binary"] for _, m in data[split]))
'''

TRAIN = '''cfg = {**tcnn.DEFAULTS, **CONFIG}
assert set(cfg) == set(tcnn.DEFAULTS), set(cfg) - set(tcnn.DEFAULTS)
results = {}
for name in MODELS:
    run = tcnn.run_id(name, cfg, manifest["checksum"])
    out = f"landing/_colab/kind={KIND}/dv={DV}/model={name}/run={run}/"
    try:
        done = json.loads(get_bytes(out + "metrics.json") or "null")
    except ValueError:                # chép dở: coi như chưa xong
        done = None
    # Drive tải lên không theo thứ tự: có metrics.json chưa chắc đã có best.pt nguyên vẹn. Thiếu thì chỉ đánh giá lại từ last.pt
    if done and exists(out + "val_probs.csv") and hashlib.sha256(get_bytes(out + "best.pt") or b"").hexdigest() == done["best_pt_sha256"]:
        results[name] = done
        print(name, run, "đã xong, bỏ qua")
        continue
    print(name, run)
    torch.manual_seed(cfg["seed"])
    model = timm.create_model(name, pretrained=PRETRAINED, num_classes=1, drop_rate=cfg["drop_rate"])
    pre = timm.data.resolve_data_config({}, model=model)
    norm = (pre["mean"], pre["std"])
    st = tcnn.fit(model, data["train"], data["val"], cfg, norm, load=lambda: get_bytes(out + "last.pt"),
                  save=lambda b: put_bytes(b, out + "last.pt"), workers=WORKERS)
    val, rows = tcnn.evaluate(model, st, data["val"], cfg, norm, WORKERS)
    best = tcnn.dump(st["best"])
    put_bytes(best, out + "best.pt")
    with open(f"{WORK}/val_probs.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    put(f"{WORK}/val_probs.csv", out + "val_probs.csv")
    results[name] = {
        "kind": KIND, "model": name, "run": run, "task": "rop_binary", "data_version": DV, "data_checksum": manifest["checksum"],
        "split_version": manifest["split_version"], "preprocess_version": manifest["preprocess_version"],
        "config": cfg, "mean": list(norm[0]), "std": list(norm[1]), "pretrained": PRETRAINED,
        "n_train": len(data["train"]), "epochs_run": st["epoch"], "best_epoch": st["best_epoch"], "val": val, "history": st["history"],
        "best_pt_sha256": hashlib.sha256(best).hexdigest(), "train_code_sha256": sha256(tcnn.__file__),
        "torch": torch.__version__, "timm": timm.__version__, "gpu": GPU,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    put_bytes(json.dumps(results[name], indent=2, ensure_ascii=False).encode(), out + "metrics.json")     # ghi sau cùng
    del model, st, best
    gc.collect()
    torch.cuda.empty_cache()
'''

SHOW = '''def fmt(v): return "-" if v is None else f"{v:.3f}"
for name, r in results.items():
    v = r["val"]
    print(f"{name}: AUC val {fmt(v['auc'])} (CI 95 % {' đến '.join(map(fmt, v['auc_ci95'] or [None, None]))}), epoch {r['best_epoch']}/{r['epochs_run']}")
    for part in ("by_source", "by_device"):
        for k, g in v[part].items():
            print(f"    {k:24} n={g['n']:4} dương={g['pos']:4} AUC {fmt(g['auc'])}")
if SOURCE == "drive":
    drive.flush_and_unmount()         # đợi Drive nhận đủ tệp trước khi tắt máy ảo
'''


def main():
    with open(os.path.join(HERE, "train_cnn.py"), encoding="utf-8") as f:
        module = f.read()
    md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell
    nb = nbf.v4.new_notebook()
    nb.metadata.update({"accelerator": "GPU", "colab": {"provenance": [], "gpuType": "T4"},
                        "kernelspec": {"name": "python3", "display_name": "Python 3"}})
    nb.cells = [md(INTRO), code(CFG), code(INSTALL), code("%%writefile train_cnn.py\n" + module), code(SETUP),
                md("## Lấy shard, kiểm SHA256"), code(FETCH), md("## Huấn luyện"), code(TRAIN), md("## Kết quả val"), code(SHOW)]
    for k, c in enumerate(nb.cells):
        c["id"] = f"c{k:02d}"
    path = os.path.join(HERE, "train_cnn.ipynb")
    nbf.write(nb, path)
    print(path)


if __name__ == "__main__":
    main()
