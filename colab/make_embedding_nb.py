"""Sinh colab/embedding.ipynb (đề tài §6.7, "Embedding (batch GPU)"). Sửa notebook ở đây rồi chạy lại:
    python colab/make_embedding_nb.py
Giữ mã trong một tệp .py để review và diff được; notebook chỉ là bản đóng gói cho Colab.
"""
import nbformat as nbf

MD_INTRO = """# Embedding ảnh silver (Colab GPU)

Đề tài §6.7. Notebook này:

1. lấy shard `shards/pv={pv}/shard-*.tar` do J5 tạo (tar theo quy ước WebDataset: `{image_id}.png` + `{image_id}.json`,
   đọc bằng `tarfile` nên không cần thư viện thêm), cùng `manifest.json`;
2. kiểm SHA256 của từng shard với manifest, sai thì dừng;
3. tính embedding bằng backbone pretrained **đóng băng** (`timm`, mặc định `resnet34.a1_in1k`, 512 chiều, L2-chuẩn hóa);
4. ghi Parquet `image_id, backbone_version, preprocess_version, dim, vec` và `_manifest.json` vào
   `landing/_colab/kind=embedding/pv={pv}/backbone={backbone}/`.

**Nguồn và đích** (ô cấu hình):
- `SOURCE = "s3"`: đọc `shards/`, ghi `landing/_colab/` trên bucket, bằng key của IAM user `colab-trainer` đặt trong
  Colab Secrets (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `ROP_BUCKET`). User này chỉ đọc được `shards/` và chỉ ghi được
  `landing/_colab/`.
- `SOURCE = "drive"`: đọc và ghi trong một thư mục Google Drive có cùng bố cục (`shards/…`, `landing/_colab/…`), dùng khi
  chưa có bucket. Sau đó chép thư mục `landing/_colab/` về `LAKE_DIR` trên máy.
- `SOURCE = "local"`: đọc và ghi thẳng trong `LAKE_DIR` (`work/lake`), dùng để chạy thử trên máy, CPU được.

Runtime: GPU (T4). Không cần kết nối MongoDB.
"""

CFG = '''# ---- cấu hình ----
SOURCE = "drive"                      # "s3", "drive" hoặc "local"
DRIVE_ROOT = "/content/drive/MyDrive/rop_lake"
LAKE_DIR = "work/lake"                # chỉ dùng khi SOURCE = "local"
PV = "pv-0.1"
BACKBONE = "resnet34.a1_in1k"         # timm; đầu ra global pool 512 chiều
BATCH = 64
INPUT_SIZE = 512                      # ảnh silver đã là 512 × 512
LOCAL = "/content/rop"                # đĩa Colab, chép shard về đây một lần mỗi phiên
PRETRAINED = True                     # False chỉ để chạy thử (trọng số ngẫu nhiên, không tải về)
LIMIT_SHARDS = None                   # số nguyên để chạy thử trên vài shard đầu; None = tất cả
'''

INSTALL = '''%pip install -q timm==1.0.31 pyarrow boto3'''

SETUP = '''import hashlib, io, json, os, shutil, tarfile, time
import numpy as np, torch, timm, pyarrow as pa, pyarrow.parquet as pq
from PIL import Image

DEV = "cuda" if torch.cuda.is_available() else "cpu"
assert DEV == "cuda" or SOURCE == "local", "chọn Runtime → Change runtime type → GPU"
GPU = torch.cuda.get_device_name(0) if DEV == "cuda" else "cpu"
SHARD_PREFIX = f"shards/pv={PV}/"
# chạy thử (trọng số ngẫu nhiên) ghi vào kind=embedding_smoke, không bao giờ trùng chỗ embedding thật
OUT_PREFIX = f"landing/_colab/kind={'embedding' if PRETRAINED else 'embedding_smoke'}/pv={PV}/backbone={BACKBONE}/"

if SOURCE == "s3":
    import boto3
    from google.colab import userdata
    s3 = boto3.client("s3", region_name="ap-south-1",
                      aws_access_key_id=userdata.get("AWS_ACCESS_KEY_ID"),
                      aws_secret_access_key=userdata.get("AWS_SECRET_ACCESS_KEY"))
    BUCKET = userdata.get("ROP_BUCKET")
    def fetch(key, dst): s3.download_file(BUCKET, key, dst)
    def put(src, key): s3.upload_file(src, BUCKET, key)
elif SOURCE == "drive":
    from google.colab import drive
    drive.mount("/content/drive")
    def fetch(key, dst): shutil.copyfile(f"{DRIVE_ROOT}/{key}", dst)
    def put(src, key):
        os.makedirs(os.path.dirname(f"{DRIVE_ROOT}/{key}"), exist_ok=True)
        shutil.copyfile(src, f"{DRIVE_ROOT}/{key}")
else:
    LOCAL = LAKE_DIR                  # shard đã ở sẵn đây, fetch là no-op khi SHA256 khớp
    def fetch(key, dst): assert os.path.abspath(f"{LAKE_DIR}/{key}") == os.path.abspath(dst), key
    def put(src, key): assert os.path.abspath(f"{LAKE_DIR}/{key}") == os.path.abspath(src), key
os.makedirs(f"{LOCAL}/{SHARD_PREFIX}", exist_ok=True)
print(torch.__version__, timm.__version__, GPU)
'''

FETCH = '''def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

t0 = time.time()
fetch(SHARD_PREFIX + "manifest.json", f"{LOCAL}/{SHARD_PREFIX}manifest.json")
manifest = json.load(open(f"{LOCAL}/{SHARD_PREFIX}manifest.json"))
assert manifest["preprocess_version"] == PV, manifest["preprocess_version"]
SHARD_LIST = manifest["shards"][:LIMIT_SHARDS]
for s in SHARD_LIST:
    dst = f"{LOCAL}/{s['uri']}"
    if not (os.path.exists(dst) and sha256(dst) == s["sha256"]):
        fetch(s["uri"], dst)
    got = sha256(dst)
    assert got == s["sha256"], f"{s['uri']}: SHA256 {got} khác manifest"
n_expected = sum(s["n"] for s in SHARD_LIST)
print(f"{len(SHARD_LIST)}/{len(manifest['shards'])} shard, {n_expected} ảnh, SHA256 khớp; {time.time() - t0:.0f} s")
'''

EMBED = '''model = timm.create_model(BACKBONE, pretrained=PRETRAINED, num_classes=0).eval().to(DEV)   # num_classes=0: đầu ra global pool
cfg = timm.data.resolve_data_config({}, model=model)
mean = torch.tensor(cfg["mean"], device=DEV).view(1, 3, 1, 1)
std = torch.tensor(cfg["std"], device=DEV).view(1, 3, 1, 1)
DIM = model.num_features

def to_tensor(png):
    a = np.array(Image.open(io.BytesIO(png)).convert("RGB"), dtype=np.uint8)   # bản sao ghi được cho torch
    assert a.shape == (INPUT_SIZE, INPUT_SIZE, 3), a.shape
    return torch.from_numpy(a).permute(2, 0, 1)

def samples(paths):
    """(image_id, png, json) theo thứ tự trong tar; J5 ghi {id}.png rồi {id}.json liền nhau."""
    for p in paths:
        with tarfile.open(p) as t:
            cur, cur_key = {}, None
            for m in t:
                key, ext = m.name.rsplit(".", 1)
                assert cur_key in (None, key), f"{p}: {m.name} chen giữa mẫu {cur_key}"
                cur_key = key
                cur[ext] = t.extractfile(m).read()
                if "png" in cur and "json" in cur:
                    yield key, cur["png"], cur["json"]
                    cur, cur_key = {}, None
            assert not cur, f"{p}: mẫu thiếu thành phần"

ids, vecs, t0 = [], [], time.time()
batch_k, batch_x = [], []

@torch.no_grad()
def flush():
    x = torch.stack(batch_x).to(DEV).float().div_(255).sub_(mean).div_(std)
    with torch.autocast(DEV, dtype=torch.float16, enabled=DEV == "cuda"):
        f = model(x)
    f = torch.nn.functional.normalize(f.float(), dim=1)
    vecs.append(f.cpu().numpy().astype(np.float32))
    ids.extend(batch_k)
    batch_k.clear(); batch_x.clear()

for key, png, meta in samples([f"{LOCAL}/{s['uri']}" for s in SHARD_LIST]):
    m = json.loads(meta)
    assert m["image_id"] == key and m["preprocess_version"] == PV
    batch_k.append(key); batch_x.append(to_tensor(png))
    if len(batch_k) == BATCH:
        flush()
if batch_k:
    flush()
V = np.concatenate(vecs)
assert len(ids) == n_expected == len(set(ids)), (len(ids), n_expected)
print(f"{len(ids)} vector {DIM} chiều trong {time.time() - t0:.0f} s; chuẩn L2 {np.linalg.norm(V, axis=1).min():.4f}–{np.linalg.norm(V, axis=1).max():.4f}")
'''

WRITE = '''order = np.argsort(ids)
ids_sorted = [ids[i] for i in order]
V = V[order]
table = pa.table({
    "image_id": pa.array(ids_sorted, pa.string()),
    "backbone_version": pa.array([BACKBONE] * len(ids_sorted), pa.string()),
    "preprocess_version": pa.array([PV] * len(ids_sorted), pa.string()),
    "dim": pa.array([DIM] * len(ids_sorted), pa.int32()),
    "vec": pa.FixedSizeListArray.from_arrays(pa.array(V.ravel(), pa.float32()), DIM),
    "pretrained": pa.array([PRETRAINED] * len(ids_sorted), pa.bool_()),
})
local_out = f"{LOCAL}/{OUT_PREFIX}"
assert PRETRAINED or SOURCE == "local", "chỉ ghi kết quả trọng số ngẫu nhiên khi chạy thử local"
os.makedirs(local_out, exist_ok=True)
pq.write_table(table, f"{local_out}part-000.parquet", compression="zstd")
out_manifest = {
    "kind": "embedding" if PRETRAINED else "embedding_smoke", "preprocess_version": PV, "backbone_version": BACKBONE, "dim": DIM, "n": len(ids_sorted),
    "parquet_sha256": sha256(f"{local_out}part-000.parquet"),
    "image_ids_sha256": hashlib.sha256("\\n".join(ids_sorted).encode()).hexdigest(),   # để J1 so với danh sách ảnh
    "shards_manifest_sha256": sha256(f"{LOCAL}/{SHARD_PREFIX}manifest.json"),
    "torch": torch.__version__, "timm": timm.__version__, "gpu": GPU, "pretrained": PRETRAINED,
    "complete": LIMIT_SHARDS is None,
    "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
}
json.dump(out_manifest, open(f"{local_out}_manifest.json", "w"), indent=2)
for name in ("part-000.parquet", "_manifest.json"):
    put(f"{local_out}{name}", OUT_PREFIX + name)
print(json.dumps(out_manifest, indent=2))
'''

CHECK = '''# Kiểm nhanh: ảnh cùng dup_group (đã biết trùng) phải có cosine cao hơn hẳn cặp ngẫu nhiên.
# Danh sách cặp không có ở đây (Colab không đọc MongoDB/Iceberg); so sánh làm ở J1/E2 trên máy hoặc AWS.
rng = np.random.default_rng(0)
i, j = rng.integers(0, len(V), 2000), rng.integers(0, len(V), 2000)
print("cosine cặp ngẫu nhiên: trung vị", float(np.median((V[i] * V[j]).sum(1))))
'''


def main():
    nb = nbf.v4.new_notebook()
    nb.metadata.update({"accelerator": "GPU", "colab": {"provenance": [], "gpuType": "T4"},
                        "kernelspec": {"name": "python3", "display_name": "Python 3"}})
    nb.cells = [nbf.v4.new_markdown_cell(MD_INTRO), nbf.v4.new_code_cell(CFG), nbf.v4.new_code_cell(INSTALL),
                nbf.v4.new_code_cell(SETUP), nbf.v4.new_markdown_cell("## Lấy shard, kiểm SHA256"),
                nbf.v4.new_code_cell(FETCH), nbf.v4.new_markdown_cell("## Tính embedding"), nbf.v4.new_code_cell(EMBED),
                nbf.v4.new_markdown_cell("## Ghi Parquet + manifest"), nbf.v4.new_code_cell(WRITE),
                nbf.v4.new_code_cell(CHECK)]
    for k, c in enumerate(nb.cells):
        c["id"] = f"c{k:02d}"                  # id cố định: sinh lại không đổi tệp nếu mã không đổi
    nbf.write(nb, "colab/embedding.ipynb")
    print("colab/embedding.ipynb")


if __name__ == "__main__":
    main()
