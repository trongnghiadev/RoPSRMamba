# Colab

| Tệp | Việc |
|---|---|
| `embedding.ipynb` | Embedding ảnh silver bằng backbone pretrained đóng băng (đề tài §6.7), GPU T4 |
| `make_embedding_nb.py` | Sinh `embedding.ipynb`; sửa mã ở đây rồi chạy `python colab/make_embedding_nb.py` |
| `smoke_test.py` | Chạy thử notebook trên máy (CPU, trọng số ngẫu nhiên, 1 shard) |
| `e4_formats.py` | E4: sinh ba cách đóng gói × hai cách mã hóa, đo tốc độ nạp và % GPU rảnh |
| `e4_formats.ipynb` | Notebook E4 cho T4, nhúng nguyên `e4_formats.py`; sinh bằng `python colab/make_e4_nb.py` |
| `smoke_e4.py` | Chạy thử notebook E4 trên CPU (Linux), 1 shard |
| `tests/` | Test phần đóng gói và đọc của E4 (không cần torch) |

## Embedding

Đầu vào là shard J5: `shards/pv={pv}/shard-*.tar` + `manifest.json` (`spark-submit spark/jobs/j5_preprocess.py`, ghi vào
`LAKE_DIR`, mặc định `work/lake`). Với `pv-0.1`: 11 shard, 10 958 ảnh 512 × 512, khoảng 3,2 GB.

Đầu ra: `landing/_colab/kind=embedding/pv={pv}/backbone={backbone}/part-000.parquet` (`image_id`, `backbone_version`,
`preprocess_version`, `dim`, `vec` float32 L2-chuẩn hóa, `pretrained`) và `_manifest.json` (số ảnh, SHA256 Parquet, SHA256 danh sách
ảnh, SHA256 manifest shard, phiên bản torch/timm, GPU).

Chạy trên Colab, khi chưa có bucket (`SOURCE = "drive"`):

1. Chép thư mục `work/lake/shards/pv=pv-0.1/` lên Google Drive thành `MyDrive/rop_lake/shards/pv=pv-0.1/`.
2. Mở `colab/embedding.ipynb` trên Colab (File → Open notebook → GitHub), chọn Runtime → GPU (T4).
3. Run all. Notebook mount Drive, chép shard về đĩa Colab, kiểm SHA256 với `manifest.json`, tính embedding, ghi kết quả
   vào `MyDrive/rop_lake/landing/_colab/…`.
4. Chép thư mục `landing/_colab/` trên Drive về `work/lake/landing/_colab/`.

Khi đã có bucket (`SOURCE = "s3"`): đặt `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `ROP_BUCKET` của IAM user
`colab-trainer` trong Colab Secrets; user này chỉ đọc `shards/` và chỉ ghi `landing/_colab/`.

Chạy thử trên máy (cần torch, timm, pyarrow, pillow):

```text
python colab/smoke_test.py work/lake
```

Kết quả chạy thử dùng trọng số ngẫu nhiên, chỉ để kiểm đường đi dữ liệu. Nó ghi vào `landing/_colab/kind=embedding_smoke/`
(không phải `kind=embedding/`), cột `pretrained` = false, `_manifest.json` ghi `pretrained: false`, `complete: false`.

## E4: định dạng dữ liệu huấn luyện

So tệp rời, tar (quy ước WebDataset, như J8) và Parquet chứa bytes, mỗi loại với PNG (ảnh silver) và JPEG q95 4:4:4, trên 5 082 ảnh
train của một `data_version`. Tar đọc bằng `tarfile`, không qua thư viện `webdataset`, để ba cách dùng chung một `DataLoader`,
chung cách giải mã và cách xáo.

1. Chép `work/lake/shards/dv-20261222-3/` (chỉ cần `manifest.json` và `split=train/`, khoảng 1,5 GB) lên Drive thành
   `MyDrive/rop_lake/shards/dv-20261222-3/`.
2. Mở `colab/e4_formats.ipynb` trên Colab, chọn GPU T4, Run all.
3. Chép `MyDrive/rop_lake/landing/_colab/kind=bench_e4/` về `work/lake/landing/_colab/`: `loader.csv`, `train.csv` (từng
   lần đo), `sizes.csv` và `_manifest.json` (trung vị, min, max, GPU, số CPU, phiên bản).

Khâu nạp đo khi page cache của các tệp đã bị bỏ (`posix_fadvise`), không tính batch đầu (cột
`first_batch_s`, gồm thời gian đầy bộ đệm xáo của tar và Parquet). Cache tên tệp của hệ điều hành không bỏ được, nên số của
tệp rời hơi lạc quan. Huấn luyện dùng trọng số ngẫu nhiên,
chỉ đo tốc độ. Số request S3 tính từ kích thước tệp (1 HEAD mỗi tệp, GET chia phần 8 MB); thời gian đồng bộ từng định dạng từ S3 đo sau, khi
có bucket.

Chạy thử (Linux, cần torch, timm, pyarrow, pillow) và test:

```text
python colab/smoke_e4.py work/lake
python -m pytest colab/tests
```
