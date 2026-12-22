# Colab

| Tệp | Việc |
|---|---|
| `embedding.ipynb` | Embedding ảnh silver bằng backbone pretrained đóng băng (đề tài §6.7), GPU T4 |
| `make_embedding_nb.py` | Sinh `embedding.ipynb`; sửa mã ở đây rồi chạy `python colab/make_embedding_nb.py` |
| `smoke_test.py` | Chạy thử notebook trên máy (CPU, trọng số ngẫu nhiên, 1 shard) |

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
