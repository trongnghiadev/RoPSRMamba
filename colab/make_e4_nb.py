"""Sinh colab/e4_formats.ipynb (E4, đề tài §7.1). Hàm đo nằm ở colab/e4_formats.py; sửa xong chạy lại:
    python colab/make_e4_nb.py
"""
import os

import nbformat as nbf

HERE = os.path.dirname(os.path.abspath(__file__))

INTRO = """# E4: định dạng dữ liệu huấn luyện (Colab T4)

So ba cách đóng gói (tệp rời, tar kiểu WebDataset, Parquet chứa bytes) × hai cách mã hóa (PNG như ảnh silver, JPEG q95 4:4:4),
trên cùng ảnh của split train.

1. Chép shard train của `data_version` về đĩa Colab, kiểm SHA256.
2. Sinh sáu bản dữ liệu trên đĩa Colab.
3. Đo riêng khâu nạp (ảnh/giây), page cache bị bỏ trước mỗi lần đo.
4. Đo huấn luyện AMP với DenseNet-121 và MobileNetV3-Large: ảnh/giây, % thời gian chờ dữ liệu, % GPU rảnh; dòng `synthetic`
   là trần của GPU khi không phải đọc dữ liệu.

Trọng số ngẫu nhiên, không lưu mô hình: chỉ đo tốc độ. Kết quả ghi vào `landing/_colab/kind=bench_e4/dv={DV}/`.
Số request S3 tính từ kích thước tệp; thời gian đồng bộ từng định dạng từ S3 chưa đo ở đây.
"""

CFG = '''# ---- cấu hình ----
SOURCE = "drive"                      # "s3", "drive" hoặc "local" (chạy thử trên máy)
DRIVE_ROOT = "/content/drive/MyDrive/rop_lake"
LAKE_DIR = "work/lake"                # chỉ dùng khi SOURCE = "local"
DV = "dv-20261222-3"
WORK = "/content/e4"
WORKERS = 2                           # Colab T4 có 2 vCPU
BATCH = 32
RUNS = 5                              # số lần lặp mỗi cấu hình, khâu nạp
TRAIN_RUNS = 3                        # như trên, khâu huấn luyện
LOADER_IMAGES = 2000
MODELS = ["densenet121", "mobilenetv3_large_100"]
STEPS = 40
WARMUP = 5
LIMIT_SHARDS = None                   # số nguyên để chạy thử
'''

INSTALL = "%pip install -q timm==1.0.31 pyarrow boto3"

SETUP = '''import csv, hashlib, json, os, platform, random, shutil, time
import torch, timm
import e4_formats as e4

GPU = torch.cuda.get_device_name(0) if torch.cuda.is_available() else None
assert GPU or SOURCE == "local", "chọn Runtime → Change runtime type → GPU"
OUT = f"landing/_colab/kind={'bench_e4' if GPU and LIMIT_SHARDS is None else 'bench_e4_smoke'}/dv={DV}/"
if SOURCE == "s3":
    import boto3
    from google.colab import userdata
    s3 = boto3.client("s3", region_name="ap-south-1", aws_access_key_id=userdata.get("AWS_ACCESS_KEY_ID"),
                      aws_secret_access_key=userdata.get("AWS_SECRET_ACCESS_KEY"))
    BUCKET = userdata.get("ROP_BUCKET")
    def fetch(key, dst): s3.download_file(BUCKET, key, dst)
    def put(src, key): s3.upload_file(src, BUCKET, key)
else:
    if SOURCE == "drive":
        from google.colab import drive
        drive.mount("/content/drive")
    ROOT = DRIVE_ROOT if SOURCE == "drive" else LAKE_DIR
    def fetch(key, dst): shutil.copyfile(f"{ROOT}/{key}", dst)
    def put(src, key):
        os.makedirs(os.path.dirname(f"{ROOT}/{key}"), exist_ok=True)
        shutil.copyfile(src, f"{ROOT}/{key}")
def write_csv(name, rows):
    if rows:
        with open(f"{WORK}/{name}", "w", newline="") as f:
            w = csv.DictWriter(f, rows[0].keys())
            w.writeheader()
            w.writerows(rows)
        put(f"{WORK}/{name}", OUT + name)

os.makedirs(WORK, exist_ok=True)
print(torch.__version__, timm.__version__, GPU, os.cpu_count(), "CPU")
'''

FETCH = '''def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

fetch(f"shards/{DV}/manifest.json", f"{WORK}/manifest.json")
manifest = json.load(open(f"{WORK}/manifest.json"))
assert manifest["data_version"] == DV
train = [s for s in manifest["shards"] if s["split"] == "train"][:LIMIT_SHARDS]
tars, t0 = [], time.time()
for s in train:
    dst = f"{WORK}/src-{s['shard']:06d}.tar"
    if not (os.path.exists(dst) and sha256(dst) == s["sha256"]):
        fetch(s["uri"], dst)
    assert sha256(dst) == s["sha256"], f"{s['uri']}: SHA256 khác manifest"
    tars.append(dst)
print(f"{len(tars)} shard, {sum(s['n'] for s in train)} ảnh, SHA256 khớp; {time.time() - t0:.0f} s")
'''

PREP = '''t0 = time.time()
shutil.rmtree(f"{WORK}/data", ignore_errors=True)
sizes = e4.prepare(tars, f"{WORK}/data")
assert all(r["n"] == sum(s["n"] for s in train) for r in sizes)
for r in sizes:
    print(f"{r['codec']:5} {r['layout']:8} {r['objects']:6} tệp {r['bytes'] / 1e6:8.0f} MB  {r['s3_requests']:6} request S3")
write_csv("sizes.csv", sizes)
if hasattr(os, "sync"):
    os.sync()                         # ghi xong xuống đĩa trước khi đo
print(f"{time.time() - t0:.0f} s")
'''

LOAD = '''configs = [(c, l) for c in e4.CODECS for l in e4.LAYOUTS]
loader_rows = []
for run in range(RUNS):
    for codec, layout in random.Random(run).sample(configs, len(configs)):       # đổi thứ tự mỗi vòng
        r = e4.measure_loader(f"{WORK}/data/{codec}", layout, run, BATCH, WORKERS, LOADER_IMAGES)
        loader_rows.append({"codec": codec, "layout": layout, "run": run, **r})
write_csv("loader.csv", loader_rows)          # ghi ngay sau từng khâu, Colab ngắt giữa chừng không mất
loader_sum = e4.summary(sorted(loader_rows, key=lambda r: configs.index((r["codec"], r["layout"]))),
                        ["codec", "layout"], ["img_s", "first_batch_s"])
for r in loader_sum:
    print(f"{r['codec']:5} {r['layout']:8} {r['img_s']:7.1f} ảnh/s ({r['img_s_min']:.1f}–{r['img_s_max']:.1f}); batch đầu {r['first_batch_s']:.1f} s")
'''

TRAIN = '''train_rows = []
torch.backends.cudnn.benchmark = True
plan = [("-", "synthetic")] + configs
for name in MODELS:
    model = timm.create_model(name, pretrained=False, num_classes=1).to("cuda" if GPU else "cpu").train()
    for run in range(TRAIN_RUNS):
        for codec, layout in random.Random(run).sample(plan, len(plan)):
            if layout == "synthetic":
                batches = e4.synthetic(BATCH, 512)
            else:
                e4.drop_cache(e4.data_files(f"{WORK}/data/{codec}", layout))
                batches = e4.loader(f"{WORK}/data/{codec}", layout, run, BATCH, WORKERS)
            r = e4.measure_train(model, batches, STEPS, WARMUP)
            train_rows.append({"model": name, "codec": codec, "layout": layout, "run": run, **r})
    del model
    write_csv("train.csv", train_rows)
train_rows.sort(key=lambda r: (MODELS.index(r["model"]), plan.index((r["codec"], r["layout"]))))
train_sum = e4.summary(train_rows, ["model", "codec", "layout"], ["img_s", "wait_pct", "gpu_idle_pct"])
for r in train_sum:
    idle = "-" if r["gpu_idle_pct"] is None else f"{r['gpu_idle_pct']:.0f} %"
    print(f"{r['model']:22} {r['codec']:5} {r['layout']:9} {r['img_s']:6.1f} ảnh/s; chờ dữ liệu {r['wait_pct']:.0f} %; GPU rảnh {idle}")
'''

SAVE = '''info = {"kind": OUT.split("/")[2][5:], "data_version": DV, "checksum": manifest["checksum"], "images": sizes[0]["n"],
        "gpu": GPU, "cpu_count": os.cpu_count(), "machine": platform.platform(), "torch": torch.__version__, "timm": timm.__version__,
        "workers": WORKERS, "batch": BATCH, "runs": RUNS, "train_runs": TRAIN_RUNS, "jpeg": f"q{e4.JPEG_QUALITY} 4:4:4", "steps": STEPS, "warmup": WARMUP, "loader_images": LOADER_IMAGES,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "loader": loader_sum, "train": train_sum}
with open(f"{WORK}/_manifest.json", "w") as f:
    json.dump(info, f, indent=2)
put(f"{WORK}/_manifest.json", OUT + "_manifest.json")
if SOURCE == "drive":
    drive.flush_and_unmount()         # đợi Drive nhận đủ tệp trước khi tắt máy ảo
print("đã ghi", OUT)
'''


def main():
    with open(os.path.join(HERE, "e4_formats.py"), encoding="utf-8") as f:
        module = f.read()
    md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell
    nb = nbf.v4.new_notebook()
    nb.metadata.update({"accelerator": "GPU", "colab": {"provenance": [], "gpuType": "T4"},
                        "kernelspec": {"name": "python3", "display_name": "Python 3"}})
    nb.cells = [md(INTRO), code(CFG), code(INSTALL), code("%%writefile e4_formats.py\n" + module), code(SETUP),
                md("## Lấy shard, kiểm SHA256"), code(FETCH), md("## Sinh sáu bản dữ liệu"), code(PREP),
                md("## Khâu nạp"), code(LOAD), md("## Huấn luyện"), code(TRAIN), md("## Ghi kết quả"), code(SAVE)]
    for k, c in enumerate(nb.cells):
        c["id"] = f"c{k:02d}"
    path = os.path.join(HERE, "e4_formats.ipynb")
    nbf.write(nb, path)
    print(path)


if __name__ == "__main__":
    main()
