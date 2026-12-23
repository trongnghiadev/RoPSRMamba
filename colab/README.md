# Colab

| Tệp | Việc |
|---|---|
| `embedding.ipynb` | Embedding ảnh silver bằng backbone pretrained đóng băng (đề tài §6.7), GPU T4 |
| `make_embedding_nb.py` | Sinh `embedding.ipynb`; sửa mã ở đây rồi chạy `python colab/make_embedding_nb.py` |
| `smoke_test.py` | Chạy thử notebook trên máy (CPU, trọng số ngẫu nhiên, 1 shard) |
| `e4_formats.py` | E4: sinh ba cách đóng gói × hai cách mã hóa, đo tốc độ nạp và % GPU rảnh |
| `e4_formats.ipynb` | Notebook E4 cho T4, nhúng nguyên `e4_formats.py`; sinh bằng `python colab/make_e4_nb.py` |
| `smoke_e4.py` | Chạy thử notebook E4 trên CPU (Linux), 1 shard |
| `train_cnn.py` | Huấn luyện CNN phân loại ROP: AMP, checkpoint mỗi epoch, chạy tiếp, chỉ số val |
| `train_cnn.ipynb` | Notebook huấn luyện, nhúng nguyên `train_cnn.py`; sinh bằng `python colab/make_train_nb.py` |
| `smoke_train.py` | Chạy thử notebook huấn luyện trên CPU, 64 ảnh mỗi split |
| `tests/` | Test cho E4 (không cần torch) và huấn luyện (cần torch, CPU đủ) |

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

## Huấn luyện CNN

`train_cnn.ipynb` huấn luyện DenseNet-121, EfficientNet-B0, MobileNetV3-Large và Xception (`timm`, pretrained ImageNet) trên
split train của một `data_version`, chọn epoch theo AUC val. Test và test ngoài không được đọc ở đây.

1. Chép `work/lake/shards/dv-20261222-3/` (`manifest.json`, `split=train/`, `split=val/`, khoảng 1,8 GB) lên Drive thành
   `MyDrive/rop_lake/shards/dv-20261222-3/`.
2. Mở `colab/train_cnn.ipynb` trên Colab, chọn GPU T4, Run all. Mất phiên thì mở lại và Run all: huấn luyện chạy tiếp từ epoch
   cuối đã lưu, mô hình đã xong thì bỏ qua.
3. Chép `MyDrive/rop_lake/landing/_colab/kind=checkpoint/` về `work/lake/landing/_colab/`.

Mỗi lần chạy nằm ở `kind=checkpoint/dv=…/model=…/run=…/`; `run` là băm của mô hình, cấu hình, checksum dữ liệu và phiên bản mã, nên đổi cấu
hình là một lần chạy mới, không ghi đè lần cũ.

| Tệp | Nội dung |
|---|---|
| `last.pt` | Trạng thái đầy đủ sau epoch gần nhất, để chạy tiếp |
| `best.pt` | Trọng số ở epoch có AUC val cao nhất |
| `val_probs.csv` | Logit và xác suất của từng ảnh val, dùng cho ensemble và hiệu chỉnh |
| `metrics.json` | AUC val, CI 95 % (bootstrap theo nhóm bệnh nhân), AUC theo nguồn và thiết bị, cấu hình, lịch sử; ghi sau cùng |

Mặc định: 512 px, batch 32, tối đa 15 epoch, dừng sớm sau 5 epoch, AdamW 3e-4 với khởi động 1 epoch rồi cosine; augment lật, xoay
±15°, sáng và tương phản ±20 %.

Mỗi ảnh được dùng một lần mỗi epoch (`balance` = 0). `CONFIG = {"balance": 0.5}` bật lấy mẫu cân theo bệnh nhân:
trong từng ô nguồn × nhãn, ảnh của nhóm bệnh nhân (`split_group`) có n ảnh trong
ô nhận trọng số 1/√n, để một nhóm nhiều ảnh không lấn át. Tỉ lệ nhãn và nguồn giữ nguyên tính trung bình qua các epoch.
Tùy chọn này không cải thiện AUC val nên không bật mặc định, xem `experiments/README.md`.

Không đặt trọng số lớp (train có 33,5 % ảnh dương) để xác suất không bị lệch trước khi hiệu chỉnh.
Hết bộ nhớ GPU (dễ gặp nhất ở Xception và DenseNet-121) thì để riêng mô hình đó trong `MODELS` và đặt `CONFIG = {"batch": 16}`;
đổi `CONFIG` cho cả bốn mô hình là huấn luyện lại cả bốn. Sau đó Runtime → Restart session rồi Run all, để giải phóng GPU.
Kết quả của các mô hình đã xong vẫn còn trên Drive.
AUC val hơi lạc quan vì val được dùng để chọn epoch. Nhóm có dưới 10 ảnh ở một lớp thì không báo AUC.

`SOURCE = "s3"` chưa dùng được: chạy tiếp cần đọc lại checkpoint, còn `colab-trainer` hiện chỉ được ghi `landing/_colab/`.

```text
python colab/smoke_train.py work/lake                              # mô hình nhẹ
python colab/smoke_train.py work/lake legacy_xception.tf_in1k      # đúng mô hình trong notebook, chậm hơn
python -m pytest colab/tests/test_train_cnn.py
```
