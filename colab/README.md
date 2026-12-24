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

## Xác suất out-of-fold

`train_oof.ipynb` chia ảnh train thành 5 phần theo nhóm bệnh nhân (`split_group`, nhóm có ảnh dương rải đều theo nguồn), huấn luyện
mỗi mô hình 5 lần trên 4 phần rồi chấm phần còn lại. Mỗi ảnh train có một xác suất từ mô hình chưa từng thấy bệnh nhân đó, dùng
để tìm nhãn nghi sai. Cấu hình huấn luyện giống `train_cnn.ipynb`; epoch chọn trên val, không chọn trên phần được chấm.

1. Dữ liệu trên Drive giống mục trên, không phải chép thêm. Drive nên còn trống khoảng 8 GB: checkpoint bị ghi đè có thể còn nằm
   trong thùng rác của Drive.
2. Mở `colab/train_oof.ipynb` trên Colab, chọn GPU T4, Run all. Cả bốn mô hình ước lượng khoảng 6 giờ (tính từ thời gian mỗi epoch của
   `train_cnn.ipynb`), tối đa khoảng 9 giờ nếu không phần nào dừng sớm. Mất phiên thì mở lại và Run all: phần đã xong được bỏ qua, phần đang dở chạy tiếp từ checkpoint gần nhất.
3. Chép `MyDrive/rop_lake/landing/_colab/kind=oof/` về `work/lake/landing/_colab/`.

| Tệp trong `kind=oof/dv=…/model=…/run=…/` | Nội dung |
|---|---|
| `fold=0..4.csv` | Logit của từng ảnh trong phần đó |
| `fold=0..4.json` | Số ảnh, AUC, epoch, cấu hình, SHA256 của csv; ghi sau cùng |
| `oof_probs.parquet` | Gộp 5 phần, mỗi ảnh train đúng một dòng |
| `last.pt` | Checkpoint của phần đang chạy, lưu khoảng 10 phút một lần, dùng chung cho 5 phần |

Trọng số của các lần huấn luyện này không được giữ. Ostrava chỉ có 5 nhóm bệnh nhân dương trong train nên mỗi phần có đúng một nhóm;
phần chứa nhóm lớn nhất (559 ảnh) được chấm bởi mô hình chỉ học 397 ảnh dương Ostrava, nên xác suất ở đó kém tin cậy hơn.

```text
python colab/smoke_oof.py work/lake        # chạy thử trên CPU, có ngắt giữa chừng
python -m pytest colab/tests/test_oof.py
```

## Huấn luyện bỏ một nguồn

`train_lodo.ipynb` bỏ hẳn một bộ dữ liệu khỏi train và val, huấn luyện trên các bộ còn lại rồi chấm chính bộ bị bỏ (ảnh train và val của
nó; test không được đọc). Epoch chọn trên val của các nguồn còn lại, nên nguồn bị bỏ không ảnh hưởng tới huấn luyện
và chọn epoch (cấu hình và bốn kiến trúc thì đã chốt từ trước, trên đủ ba nguồn).

1. Dữ liệu trên Drive giống mục trên. Drive nên còn trống khoảng 5 GB, tính cả checkpoint bị ghi đè còn trong thùng rác.
2. Mở `colab/train_lodo.ipynb` trên Colab, chọn GPU T4, Run all. Ước lượng khoảng 3 giờ cho ba nguồn × bốn mô hình, tối đa khoảng 4 giờ nếu không lần nào dừng sớm. Mất phiên thì mở lại và
   Run all.
3. Chép `MyDrive/rop_lake/landing/_colab/kind=lodo/` về `work/lake/landing/_colab/`, không cần `last.pt`.

| Tệp trong `kind=lodo/dv=…/model=…/run=…/` | Nội dung |
|---|---|
| `held={nguồn}.csv` | Logit: `part=held` là ảnh của nguồn bị bỏ, `part=val` là val của các nguồn còn lại (để khớp nhiệt độ, ngưỡng) |
| `held={nguồn}.json` | AUC trên nguồn bị bỏ, CI theo nhóm bệnh nhân, epoch, cấu hình, SHA256 của csv; ghi sau cùng |

Trọng số không được giữ. AUC trong json tính trên cả train và val của nguồn bị bỏ; muốn so với xác suất out-of-fold thì lọc `split=train` rồi tính lại.

Khi đọc kết quả:

- Bỏ ROP-VL thì ảnh dương còn lại gần như chỉ của Ostrava: 956 trong 1.001 ảnh, từ 5 nhóm bệnh nhân. AUC thấp có thể do quá ít bệnh nhân dương, không chỉ do khác nguồn.
- Bỏ Ostrava thì train chỉ còn 1.251 ảnh, nên AUC giảm có cả phần do ít dữ liệu.
- HVDROPDB chỉ có 139 ảnh nên khoảng tin cậy rộng.

```text
python colab/smoke_lodo.py work/lake       # chạy thử trên CPU, có ngắt giữa chừng
python -m pytest colab/tests/test_lodo.py
```

## Xuất ONNX và model card

`export_onnx.py` chạy trên CPU của máy cá nhân, không cần Colab. ONNX Runtime chưa có bản cho Python 3.15 nên dùng môi trường Python 3.12
riêng: `torch==2.9.1` (bản CPU), `timm==1.0.31`, `onnx==1.24.0`, `onnxruntime==1.32.0`, `pillow`, `pytest`.

```text
python colab/export_onnx.py export  work/lake <run>...     # model.onnx, hai bản INT8; dừng nếu lệch PyTorch từ 1e-4 trở lên
python colab/export_onnx.py measure work/lake <run>...     # logit của mọi ảnh val, 10–40 phút mỗi mô hình, ngắt rồi chạy tiếp được
python colab/export_onnx.py speed   work/lake <run>...     # độ trễ một ảnh, không chạy cùng việc khác
python colab/export_onnx.py card    work/lake <run>...     # metrics.json, model_card.md, _manifest.json
python -m pytest colab/tests/test_export_onnx.py
```

- Đầu vào của tệp ONNX là ảnh uint8 N×3×512×512 đã tiền xử lý `pv-0.1`, đầu ra là logit. Chuẩn hóa nằm trong đồ thị vì Xception dùng
  mean/std khác ba mô hình kia.
- Trọng số có |w| < 1e-20 được đưa về 0 trước khi xuất. DenseNet-121 có 82.886 trọng số như vậy, phần lớn là số denormal, làm CPU chạy
  chậm nhiều lần; độ lệch vẫn tính so với trọng số gốc.
- INT8 động và INT8 tĩnh (hiệu chỉnh bằng 128 ảnh train) chỉ được chọn khi cận dưới CI 95 % của hiệu AUC val trên −0,01 và nhanh hơn
  FP32 ít nhất 1,5 lần. Kết quả ở `experiments/README.md`.

Đầu ra nằm ở `landing/_colab/kind=model/dv=…/model=…/version=<run>/`; `spark/jobs/j1_models.py` kiểm tra rồi đăng ký.
