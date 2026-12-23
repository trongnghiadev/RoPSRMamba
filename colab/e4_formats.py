"""E4: tốc độ nạp ảnh huấn luyện theo cách đóng gói (tệp rời, tar, Parquet chứa bytes) × mã hóa (PNG, JPEG).

Ba cách đóng gói chứa đúng cùng byte ảnh, cùng thứ tự gốc; chỉ khác cách đọc:
- files:   mỗi ảnh một tệp, xáo toàn cục;
- tar:     quy ước WebDataset như J8, xáo thứ tự shard rồi xáo trong bộ đệm;
- parquet: cột `image` kiểu binary, row group 100 ảnh, xáo thứ tự row group rồi xáo trong bộ đệm.
Notebook `e4_formats.ipynb` nhúng nguyên tệp này; sửa ở đây rồi chạy `python colab/make_e4_nb.py`.
"""
import io
import json
import math
import os
import random
import shutil
import subprocess
import tarfile
import time

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from PIL import Image

try:
    import torch
    from torch.utils.data import DataLoader, IterableDataset, get_worker_info
except ImportError:                    # đóng gói và đọc không cần torch (CI)
    IterableDataset = object

LAYOUTS = ("files", "tar", "parquet")
CODECS = ("png", "jpeg")
JPEG_QUALITY = 95
ROW_GROUP = 100
BUFFER = 500
PART = 8 * 1024 * 1024                 # boto3 tải tệp ≥ 8 MB theo từng phần 8 MB


def tar_samples(path):
    """(image_id, bytes ảnh, nhãn 0/1) theo thứ tự trong tar; J8 ghi ảnh rồi json liền nhau."""
    with tarfile.open(path) as t:
        cur, cur_key = {}, None
        for m in t:
            key, ext = m.name.rsplit(".", 1)
            if cur_key not in (None, key):
                raise ValueError(f"{path}: {m.name} chen giữa mẫu {cur_key}")
            cur_key = key
            cur["json" if ext == "json" else "image"] = t.extractfile(m).read()
            if len(cur) == 2:
                yield key, cur["image"], int(json.loads(cur["json"])["rop_binary"])
                cur, cur_key = {}, None
        if cur:
            raise ValueError(f"{path}: mẫu {cur_key} thiếu thành phần")


def encode(png, codec):
    if codec == "png":
        return png
    buf = io.BytesIO()
    Image.open(io.BytesIO(png)).convert("RGB").save(buf, "JPEG", quality=JPEG_QUALITY, subsampling=0)
    return buf.getvalue()


def prepare(tars, out):
    """Từ các shard train của J8 ghi 6 bản `out/{codec}/{layout}/`. Trả [{codec, layout, n, objects, bytes}]."""
    rows = []
    for codec in CODECS:
        root = os.path.join(out, codec)
        for d in LAYOUTS:
            os.makedirs(os.path.join(root, d), exist_ok=True)
        index = []
        for k, src in enumerate(tars):
            ids, blobs, labels = [], [], []
            with tarfile.open(os.path.join(root, "tar", f"shard-{k:06d}.tar"), "w", format=tarfile.USTAR_FORMAT) as t:
                for key, png, y in tar_samples(src):
                    data = encode(png, codec)
                    for name, b in ((f"{key}.{codec}", data), (f"{key}.json", json.dumps({"rop_binary": y}).encode())):
                        ti = tarfile.TarInfo(name)
                        ti.size = len(b)
                        t.addfile(ti, io.BytesIO(b))
                    with open(os.path.join(root, "files", f"{key}.{codec}"), "wb") as f:
                        f.write(data)
                    ids.append(key); blobs.append(data); labels.append(y)
            pq.write_table(pa.table({"image_id": ids, "image": pa.array(blobs, pa.binary()), "rop_binary": labels}),
                           os.path.join(root, "parquet", f"part-{k:06d}.parquet"),
                           row_group_size=ROW_GROUP, compression="none", use_dictionary=False)
            index += list(zip(ids, labels))
        with open(os.path.join(root, "files", "index.json"), "w") as f:
            json.dump(index, f)
        for layout in LAYOUTS:
            sizes = [os.path.getsize(p) for p in data_files(root, layout)]
            rows.append({"codec": codec, "layout": layout, "n": len(index), "objects": len(sizes), "bytes": sum(sizes),
                         "s3_requests": s3_requests(sizes)})
    return rows


def data_files(root, layout):
    d = os.path.join(root, layout)
    return sorted(os.path.join(d, f) for f in os.listdir(d) if f != "index.json")


def s3_requests(sizes):
    """Số request khi đồng bộ cả bộ về đĩa bằng `download_file` mặc định: 1 HEAD + các GET mỗi tệp (tính, không phải đo)."""
    return sum(1 + (math.ceil(s / PART) if s >= PART else 1) for s in sizes)


def shuffled(it, rng, size=BUFFER):
    buf = []
    for x in it:
        if len(buf) < size:
            buf.append(x)
            continue
        i = rng.randrange(size)
        buf[i], x = x, buf[i]
        yield x
    rng.shuffle(buf)
    yield from buf


def read(root, layout, seed=0, worker=0, workers=1):
    """Một lượt qua phần dữ liệu của một worker: (image_id, bytes, nhãn). Hợp các worker = đủ bộ, không trùng."""
    order, rng = random.Random(seed), random.Random(seed * 1000 + worker)      # `order` phải giống nhau ở mọi worker
    if layout == "files":
        index = json.load(open(os.path.join(root, "files", "index.json")))
        order.shuffle(index)
        ext = os.path.basename(root)
        for key, y in index[worker::workers]:
            with open(os.path.join(root, "files", f"{key}.{ext}"), "rb") as f:
                yield key, f.read(), y
    elif layout == "tar":
        tars = data_files(root, "tar")
        order.shuffle(tars)
        yield from shuffled((s for p in tars[worker::workers] for s in tar_samples(p)), rng)
    elif layout == "parquet":
        groups = [(p, g) for p in data_files(root, "parquet") for g in range(pq.read_metadata(p).num_row_groups)]
        order.shuffle(groups)

        def rows():
            for p, g in groups[worker::workers]:
                with pq.ParquetFile(p) as f:
                    t = f.read_row_group(g)
                yield from zip(t["image_id"].to_pylist(), t["image"].to_pylist(), t["rop_binary"].to_pylist())
        yield from shuffled(rows(), rng)
    else:
        raise ValueError(layout)


def decode(data):
    """bytes → uint8 CHW."""
    return np.array(Image.open(io.BytesIO(data)).convert("RGB"), dtype=np.uint8).transpose(2, 0, 1)


class Samples(IterableDataset):
    def __init__(self, root, layout, seed):
        self.args = (root, layout, seed)

    def __iter__(self):
        w = get_worker_info()
        for _, data, y in read(*self.args, *((w.id, w.num_workers) if w else (0, 1))):
            yield decode(data), y


def loader(root, layout, seed, batch, workers):
    return DataLoader(Samples(root, layout, seed), batch_size=batch, num_workers=workers, drop_last=True,
                      pin_memory=torch.cuda.is_available())


def drop_cache(paths):
    """Bỏ các tệp khỏi page cache (Linux, không cần root) để mỗi lần đo đọc từ đĩa. Trả False nếu hệ không hỗ trợ.
    Không bỏ được cache tên tệp/inode, nên số đo của tệp rời hơi lạc quan."""
    if not hasattr(os, "posix_fadvise"):
        return False
    for p in paths:
        fd = os.open(p, os.O_RDONLY)
        try:
            os.fsync(fd)                                                       # trang chưa ghi xuống đĩa thì không bỏ được
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
        finally:
            os.close(fd)
    return True


def measure_loader(root, layout, seed, batch, workers, max_images):
    """ảnh/giây của riêng khâu nạp (đọc + giải mã + gom batch), không tính batch đầu (khởi động worker, đầy bộ đệm)."""
    cold = drop_cache(data_files(root, layout))
    t0 = time.perf_counter()
    n, first = 0, None
    for x, _ in loader(root, layout, seed, batch, workers):
        if first is None:
            first = time.perf_counter()
            continue
        n += len(x)
        if n >= max_images:
            break
    return {"img_s": n / (time.perf_counter() - first), "first_batch_s": first - t0, "images": n, "cache_dropped": cold}


class GpuUtil:
    """Lấy mẫu utilization.gpu của nvidia-smi 5 lần/giây trong lúc đo; `idle` là None khi máy không có nvidia-smi."""
    def __enter__(self):
        self.p = self.idle = None
        if not shutil.which("nvidia-smi"):
            return self
        self.p = subprocess.Popen(["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits", "-lms", "200"],
                                  stdout=subprocess.PIPE, text=True)
        return self

    def __exit__(self, *a):
        if self.p is None:
            return
        self.p.terminate()
        v = [int(x) for x in self.p.communicate()[0].split() if x.isdigit()]
        self.idle = 100 - sum(v) / len(v) if v else None


def measure_train(model, batches, steps, warmup=5):
    """Huấn luyện AMP `steps` bước sau `warmup` bước. `wait_pct`: % thời gian vòng lặp đứng chờ batch;
    `gpu_idle_pct`: 100 − trung bình utilization.gpu. Không có GPU thì chạy float32 trên CPU, chỉ để thử mã."""
    gpu = torch.cuda.is_available()
    dev = "cuda" if gpu else "cpu"
    opt = torch.optim.AdamW(model.parameters(), lr=1e-4)
    scaler = torch.amp.GradScaler(dev, enabled=gpu)
    it, n, wait = iter(batches), 0, 0.0

    def step():
        nonlocal n, wait
        t = time.perf_counter()
        x, y = next(it)
        wait += time.perf_counter() - t
        x = x.to(dev, non_blocking=True).float().div_(255)
        y = y.to(dev, non_blocking=True).float()
        with torch.autocast(dev, dtype=torch.float16, enabled=gpu):
            loss = torch.nn.functional.binary_cross_entropy_with_logits(model(x).squeeze(1), y)
        opt.zero_grad(set_to_none=True)
        scaler.scale(loss).backward()
        scaler.step(opt)
        scaler.update()
        if gpu:
            torch.cuda.synchronize()
        n += len(x)

    for _ in range(warmup):
        step()
    n, wait = 0, 0.0
    with GpuUtil() as g:
        t0 = time.perf_counter()
        for _ in range(steps):
            step()
        total = time.perf_counter() - t0
    return {"img_s": n / total, "wait_pct": 100 * wait / total, "gpu_idle_pct": g.idle, "images": n}


def synthetic(batch, size):
    """Một batch lặp lại, không đọc đĩa: trần tốc độ của GPU."""
    x, y = torch.randint(0, 256, (batch, 3, size, size), dtype=torch.uint8), torch.randint(0, 2, (batch,))
    if torch.cuda.is_available():
        x = x.pin_memory()
    while True:
        yield x, y


def summary(rows, keys, metrics):
    """Trung vị, min, max theo nhóm `keys`, giữ thứ tự xuất hiện."""
    groups = {}
    for r in rows:
        groups.setdefault(tuple(r[k] for k in keys), []).append(r)
    out = []
    for g, rs in groups.items():
        d = dict(zip(keys, g), runs=len(rs))
        for m in metrics:
            v = [r[m] for r in rs if r.get(m) is not None]
            d.update({m: float(np.median(v)), f"{m}_min": min(v), f"{m}_max": max(v)} if v else {m: None, f"{m}_min": None, f"{m}_max": None})
        out.append(d)
    return out
