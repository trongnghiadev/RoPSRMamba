# Thí nghiệm

Bộ đo chung `bench.py`: 1 lần khởi động + 5 lần đo, báo trung vị và IQR; bộ nhớ đỉnh là RSS của cả cây tiến trình (gồm JVM của Spark). Mỗi lần chạy ghi vào MongoDB `rop_ops.pipeline_runs` và `work/stats/bench/<thí nghiệm>_<cỡ>.csv`. Mọi cấu hình trong một thí nghiệm phải ra cùng kết quả (cột `check`).

Chạy trong container `spark`, từ thư mục gốc repo, sau các bước ở `spark/README.md`:

```powershell
docker compose -f docker/compose.yaml exec spark python3 -m experiments.make_scaled 1 10
docker compose -f docker/compose.yaml exec spark python3 -m experiments.e10_mongo_pushdown
docker compose -f docker/compose.yaml exec spark python3 -m experiments.e3_engines
docker compose -f docker/compose.yaml exec spark python3 -m experiments.e19_local
docker compose -f docker/compose.yaml exec spark python3 -m experiments.e2_dedup
docker compose -f docker/compose.yaml exec spark python3 -m experiments.e2_label_sheet          # sau J4; rồi `... e2_label_sheet score`
docker compose -f docker/compose.yaml exec spark python3 -m experiments.e2_embedding            # sau J1 Colab và J4
docker compose -f docker/compose.yaml exec spark python3 -m experiments.rq1_summary             # sau J6
```

`make_scaled` chép `images` k lần vào DB riêng `rop_bench` (`_id` thêm `-r{k}`, `bench_only: true`) và xuất bản Parquet tương ứng. **Dữ liệu nhân bản chỉ dùng đo hiệu năng**, không dùng cho thống kê hay huấn luyện.

## Bảng kết quả chung

`results_table.py` đọc thẳng các tệp số đo trong `work/` rồi ghi `work/stats/results/ket_qua.md` và `ket_qua.csv`. Mọi kết quả lấy từ tệp, không gõ tay; tên dòng, vài mô tả điều kiện đo và phần giới hạn thì viết sẵn trong mã. Mỗi thí nghiệm có mẫu, số lần đo, nơi chạy và tệp nguồn; chỗ nào dễ hiểu sai thì có ghi chú dưới bảng.

```powershell
python -m experiments.results_table bench      # một lần: đọc các đợt E3, E10, E19 đã chọn từ pipeline_runs (chỉ đọc)
python -m experiments.results_table
```

- Thiếu tệp thì ghi "chưa có số đo"; không tính được thì ghi "không tính được", không ghi 0. Thiếu cột, hoặc số dòng của một thí nghiệm khác với số đã khai trong mã (`ROWS`), thì script dừng.
- Lặp dưới 5 lần thì được đánh dấu (hiện có thông lượng của E7, 1 lần). Cột "Số lần đo" để trống ở các số p50, p95 lấy từ nhiều request trong một đợt: đó cũng mới là một đợt đo.
- Chưa có số đo: E9 (chi phí thật) và E13 (chưa chạy trên AWS; các lần chạy thử trên máy không được tính).
- E3, E10, E19 lấy đúng đợt chạy mà phần dưới phân tích, không lấy đợt mới nhất.
- Bảng chỉ lấy các con số chính. Đủ số, cách đo và giới hạn ở mục riêng của từng thí nghiệm bên dưới, riêng E15 ở thẻ sức khỏe trong `reports/`.
- Có nhiều tệp cùng loại (E1, E7) thì lấy tệp đo nhiều nhất, không lấy tệp mới nhất.

## Kết quả trên prototype (22/12/2026)

Máy: container Docker 8 nhân, MongoDB và Spark cùng máy (chưa có chi phí mạng). Thời gian là trung vị 5 lần, giây; bộ nhớ đỉnh trong CSV gồm cả JVM của Spark ở mọi cấu hình nên không dùng để so bộ nhớ. Số dưới đây lấy từ các batch ghi trong `pipeline_runs` (cột `batch`). Chạy lại toàn bộ cho trung vị lệch tới khoảng 50% so với lần trước (Pandas 1× gần gấp đôi nhưng chỉ chênh 0,03 s), nên chênh lệch dưới khoảng 0,1 s không nên diễn giải; thứ tự các engine ở E3 và kết quả đúng/sai ở E19 không đổi giữa các lần chạy.

**E10 — truy vấn MongoDB bằng PySpark** (1× = 10.958 document, batch `E10-20261221T182313-a32d4a`; 10× = 109.580, batch `E10-20261221T182341-475f9c`)

| Truy vấn | Cỡ | Đẩy `$match/$project` xuống Mongo | Lọc trong Spark | Parquet đã đồng bộ | Document kéo về (đẩy xuống / lọc trong Spark) |
|---|---|---|---|---|---|
| ảnh dùng được của 2 nguồn, đếm theo nguồn | 1× | 0,341 | 0,259 | 0,470 | 3.107 / 10.958 |
| | 10× | 0,206 | 0,237 | 0,379 | 31.070 / 109.580 |
| ảnh dùng được theo nguồn × nhãn | 1× | 0,289 | 0,345 | 0,323 | 10.820 / 10.958 |
| | 10× | 1,425 | 2,121 | 0,294 | 108.200 / 109.580 |
| trung vị độ nét theo thiết bị | 1× | 0,268 | 0,333 | 0,341 | 7.713 / 10.958 |
| | 10× | 0,989 | 1,205 | 0,518 | 77.130 / 109.580 |

Ở 1× ba cách trong khoảng 0,26–0,47 s, không có cách nào hơn rõ (chi phí cố định của Spark lấn át). Truy vấn đầu ở 10× nhanh hơn ở 1× vì Spark và MongoDB đã "nóng" sau lượt 1×. Ở 10×, đẩy xuống nhanh hơn lọc trong Spark ở cả ba truy vấn, rõ nhất ở truy vấn theo nguồn × nhãn (1,43 so với 2,12 s); ở truy vấn độ nét các lần chạy chồng lên nhau (0,88–1,29 so với 1,02–1,25 s). Đọc Parquet đã đồng bộ nhanh hơn đẩy xuống Mongo 1,9–4,8 lần ở hai truy vấn quét gần hết collection; truy vấn chọn lọc (2 nguồn) thì đẩy xuống Mongo nhanh hơn Parquet.

**E3 — cùng job (QC tổng hợp + Q2) trên 4 engine** (batch `E3-20261221T182040-9f7e0e`, `E3-20261221T182055-dc8447`)

| Engine | 1× | 10× |
|---|---|---|
| Pandas (1 luồng) | 0,058 | 0,107 |
| DuckDB | 0,101 | 0,386 |
| Polars | 0,038 | 0,043 |
| Spark local[8] | 1,035 | 0,679 |

Ở cỡ này Spark chậm nhất (chi phí lập lịch job), Polars nhanh nhất; cả hai lần chạy đầy đủ cho cùng thứ tự. Chưa thấy điểm Spark nhanh hơn một tiến trình; cần đo ở 50× và trên Glue jobs.

**E19 — có và không có pipeline** (24 câu hỏi đếm có đáp án chuẩn, 1×, batch `E19-20261221T181627-36a226`)

| Cách | Số câu sai | Trung vị thời gian |
|---|---|---|
| (A) đọc thẳng tệp gốc bằng Pandas | 11/24 | 0,658 s |
| (B) PySpark trên MongoDB đã nạp và sửa | 0/24 | 3,066 s |

(A) sai mọi câu có đáp án khác số đếm thô (6 trong 11 câu sai là các câu (A) không có cách nào trả lời nếu không băm hoặc so ảnh, nên trả 0; câu thứ 7 cùng loại là của FARFUM, đáp án đúng bằng 0): đếm 11.141 ảnh thay vì 10.958 (sai 1,7%), HVDROPDB 485 thay vì 329 (sai 47%), không thấy 24 ảnh trùng mâu thuẫn nhãn và 22 cặp trùng giữa Shenzhen và ROP-VL. (A) nhanh hơn ở 1×. Chi tiết từng câu: `work/stats/bench/E19_answers.csv`.

**E2 — khử trùng giữa nguồn, khối Shenzhen × ROP-VL** (so vét cạn 2.020 × 1.099 tệp = 2.219.980 cặp; đáp án 22 cặp của khảo sát; `work/stats/e2/e2_cross_source.csv`)

| Phương pháp | TP | FP | FN | Precision | Recall | Số cặp phải chấm mạch máu |
|---|---|---|---|---|---|---|
| SHA256 | 0 | 0 | 22 | – | 0 | 0 |
| dHash 256 bit ≤ 10 | 21 | 28 | 1 | 0,429 | 0,955 | 0 |
| pHash 64 bit ≤ 10 (không xác nhận) | 22 | 26.138 | 0 | 0,001 | 1 | 0 |
| Mạch máu ≥ 0,8 trên mọi cặp | 22 | 0 | 0 | 1 | 1 | 2.219.980 |
| J4 (LSH 8×8 ∧ pHash ≤ 10 ∧ mạch máu ≥ 0,8) | 22 | 0 | 0 | 1 | 1 | 25.832 (1,16%) |

Cặp trùng có tương quan thấp nhất 0,890, cặp không trùng cao nhất 0,377; pHash của cặp trùng lệch tối đa 2 bit, dHash 11 bit. Đáp án đến từ một phép đo mạch máu của khảo sát, nên hai dòng dùng mạch máu cho thấy sự nhất quán, chưa phải kiểm chứng độc lập; 28 FP của dHash cũng là "không trùng" theo phép đo đó, nên vế "precision cao hơn dHash" của tiêu chí E2 mới đúng trên tập chuẩn suy ra từ mạch máu; phần đó do 200 cặp gán tay ở dưới bổ sung.

**E2 — mẫu gán tay 200 cặp** (`ref/e2_labels.csv`, chủ dự án gán ngày 22/12/2026, xem ảnh không thấy điểm số; mẫu phân tầng từ `silver.dup_pairs`, gồm cặp trong cùng nguồn và khác nguồn)

"Trùng" = cùng một lần chụp (có thể đã crop, đổi cỡ, nén lại); hai lần chụp khác nhau của cùng một mắt là "không trùng".

| Tầng (tương quan mạch máu) | Số cặp | Người gán: trùng | Người gán: không trùng |
|---|---|---|---|
| ≥ 0,8 (J4 coi là trùng) | 60 | 50 | 10 |
| 0,5–0,8 | 60 | 0 | 60 |
| 0,3–0,5 | 40 | 0 | 40 |
| < 0,3, pHash ≤ 4 | 40 | 0 | 40 |

J4 trên mẫu: TP 50, FP 10, FN 0, precision 0,833, recall 1. Mẫu chỉ lấy từ ứng viên (LSH ∧ pHash ≤ 10) và phân tầng, nên đây là số trên mẫu, chưa quy về tổng thể, và recall không tính phần mất ở tầng lọc ứng viên (phần đó đo ở bảng trên: 22/22). Cả 10 FP là khung hình liên tiếp trong cùng một lượt khám (Ostrava 9, FARFUM 1), tương quan 0,80–0,93; cặp trùng thật giữa hai nguồn thấp nhất 0,89 (tập chuẩn 22 cặp; trong mẫu 0,90) và cặp trùng thật trong cùng nguồn của mẫu từ 0,81, nên không có ngưỡng tương quan nào tách được hai loại. J4 vẫn gộp các khung hình này vào một `dup_group`: chúng cùng bệnh nhân nên không đổi kết quả chia tập theo bệnh nhân, nhưng báo cáo số "ảnh trùng" phải tách chúng ra.

**E2 — tầng embedding** (`experiments/e2_embedding.py` → `work/stats/e2/e2_embedding.csv`; embedding ResNet-34 `resnet34.a1_in1k` pretrained ImageNet, 512 chiều, tính trên Colab T4 từ ảnh silver `pv-0.1`; "trừ TB" = trừ vector trung bình của mọi ảnh rồi chuẩn hóa lại, vì chưa trừ thì hai ảnh bất kỳ đã có cosine trung vị ~0,93)

| Điểm | Tập | AUC | F1 tốt nhất (ngưỡng) | Precision | Recall | Cặp trùng thấp nhất | Trung vị cặp không trùng |
|---|---|---|---|---|---|---|---|
| Tương quan mạch máu (J4) | 200 cặp gán tay | 0,992 | 0,926 (0,813) | 0,862 | 1 | 0,813 | 0,452 |
| Cosine embedding, trừ TB | 200 cặp gán tay | 0,617 | 0,451 (0,921) | 0,361 | 0,600 | 0,251 | 0,904 |
| Cosine embedding, thô | 200 cặp gán tay | 0,517 | 0,415 (0,948) | 0,262 | 1 | 0,948 | 0,994 |
| Cosine embedding, trừ TB | Shenzhen × ROP-VL, mọi cặp ảnh (2.019 × 1.092), 22 cặp trùng | 0,941 | 0,370 (0,885) | 1 | 0,227 | 0,251 | 0,168 |

Ngưỡng F1 chọn ngay trên dữ liệu đo nên là cận trên. Trên 200 cặp (đều đã qua lọc pHash), embedding gần như không phân biệt được trùng với không trùng (trung vị cặp không trùng 0,904, cặp trùng thấp nhất 0,251). Trên khối giữa hai nguồn, ảnh Shenzhen đúng đứng đầu danh sách cosine của ảnh ROP-VL tương ứng ở 10/22 cặp, trong top 10 ở 12/22 (recall@10 0,545, hạng xấu nhất 535), trong khi pHash ≤ 10 giữ đủ 22/22 ở tầng lọc. Embedding vì vậy không thay được pHash ở tầng lọc ứng viên, cũng không thay được mạch máu ở tầng xác nhận. J4 chỉ ghi `emb_cos` để tham khảo. Đây là embedding ImageNet đóng băng; embedding học riêng cho đáy mắt có thể khác, chưa thử. Khối có 2.019 × 1.092 ảnh (theo `_id`, sau khi gộp tệp trùng SHA256), ít hơn 2.020 × 1.099 tệp ở bảng đầu.

**RQ1 — số liệu đầu** (`experiments/rq1_summary.py` → `work/stats/rq1/rq1.csv`; chỉ đọc bảng bronze, silver, `dq.repairs` và gold của lần chạy pipeline 22/12)

| Nguồn | Ảnh (sau gộp SHA256) | Tệp trùng y hệt đã gộp | Có `rop_binary` thống nhất |
|---|---|---|---|
| Ostrava | 5.985 | 19 | 91,8 % |
| ROP-VL | 2.019 | 1 | 82,9 % |
| Shenzhen | 1.092 | 7 | 68,7 % |
| HVDROPDB | 329 | 156 | 49,8 % |
| FARFUM | 1.533 | 0 | 0 % (chưa chốt bảng ánh xạ nhãn) |
| Tổng | 10.958 | 183 | 73,7 % |

Trùng gần đúng (J4, tương quan mạch máu ≥ 0,8): 82 cặp, 60 trong cùng nguồn và 22 giữa hai nguồn (đều là Shenzhen × ROP-VL); 161 ảnh thuộc 79 nhóm.

Mâu thuẫn và sửa dữ liệu ở lần repair mới nhất. Mỗi luật được đếm theo đơn vị riêng của nó; cột cuối là số tệp có thay đổi ghi trong `dq.repairs`.

| Luật | Hành động | Số theo đơn vị của luật | Tệp đổi |
|---|---|---|---|
| R01 trùng y hệt, nhãn khác nhau | cách ly | 24 ảnh | 50 |
| R02 trùng giữa nguồn | gán nhóm 22 cặp, cách ly 8 ảnh nhãn mâu thuẫn | 22 cặp | 44 |
| R03 bệnh khác ROP, mã DG13 (Ostrava) | cách ly | 114 ảnh | 114 |
| R04 tệp PNG mang đuôi .jpg | sửa | 536 tệp | 536 |
| R05 metadata ngoài khoảng | gắn cờ | 4 bệnh nhân | 62 |
| R06 giới tính lệch giữa các lượt | sửa | 1 lượt khám | 11 |
| R07 PMA lấy từ bảng | sửa | 55 lượt khám | 821 |
| R08 chữ chèn trên ảnh | sửa | 3.426 tệp | 3.426 |
| R09 EXIF có thông tin định danh | sửa | 2.507 tệp | 2.507 |
| R10 mask NEO không nhị phân | sửa | 150 mask | 150 |
| R11 nghi sinh đôi | gắn cờ | 19 cặp | 1.545 |
| R12 không có mã bệnh nhân (HVDROPDB) | gắn cờ | 329 ảnh | 485 |

Rò rỉ giữa các split (tập train/val/test của manifest, 688 nhóm có từ 2 ảnh trở lên):

| Cách chia | Nhóm bị tách ra nhiều split | Ảnh trong các nhóm đó | Bệnh nhân ở nhiều split |
|---|---|---|---|
| J6 (theo nhóm bệnh nhân/trùng) | 0 | 0 | 0 |
| Chia ngẫu nhiên theo từng ảnh, cùng tỉ lệ 70/15/15 trong từng nguồn (trung bình 20 lần; ít nhất) | 431 (420) | 6.086 (6.056) | 443 (431) |

Tập so sánh gồm 7.260 ảnh train/val/test. Không tính test_external (Shenzhen) và 45 ảnh ROP-VL mà J6 loại vì nối với tập ngoài. Vì vậy số rò rỉ của cách chia theo ảnh là cận dưới: chia ngây thơ thật sự còn rò cả giữa Shenzhen và ROP-VL.

Khi chia theo ảnh, trung bình 443 trong 702 bệnh nhân có từ 2 ảnh (khoảng 63 %) bị tách ra nhiều split. Các nhóm bị tách chứa 6.086 trong 7.260 ảnh, khoảng 84 %. Số 0 bệnh nhân rò của J6 chỉ tính trên ảnh có `patient_key`. 163 ảnh HVDROPDB không có mã bệnh nhân (R12), mỗi ảnh là một nhóm riêng trừ ảnh thuộc nhóm trùng, nên với chúng không kiểm tra được rò rỉ theo bệnh nhân.

Đây là mức rò rỉ pipeline chặn được, chưa phải số đo ảnh hưởng lên độ chính xác mô hình; phần đó ở mục E11.

**E6 — tái lập `data_version`** (bảng `local.gold.data_versions`; checksum của J8 là sha256 của danh sách (split, shard, sha256 từng shard) đã sắp, nên chỉ trùng khi mọi byte của mọi shard trùng)

| Tag | Dựng bằng | Snapshot manifest | Commit mã | Thời gian | Checksum |
|---|---|---|---|---|---|
| `dv-20261222-1` | chạy J1→J8 từng job | 7073578578787080381 | 2d39167 | – | `cf09ad7f…1011` |
| `dv-20261222-2` | `build_data_version` (`bdv-20261222133540-4592`), 10 bước | 7577676435287179729 | 5186813 | 1.681 s | `cf09ad7f…1011` |
| `dv-20261222-3` | `build_data_version` (`bdv-20261222150450-f31b`), 11 bước, có thêm `j1_colab` | 8246263652255271777 | 75b6ef6 | 2.350 s | `cf09ad7f…1011` |
| `dv-20261224-1` | ánh xạ nhãn `lm-0.2`; chỉ chạy lại J1, J2, J6, J7, J8 (`bdv-20261224070633-lm02`) | 7427031203267297776 | 6f54191 | – | `cf09ad7f…1011` |

`lm-0.2` bỏ `treated` của 379 ảnh Ostrava "status post ROP". Các ảnh này không có `rop_binary` nên vốn không nằm trong tập nào: manifest giống hệt `dv-20261222-3` và checksum không đổi, kết quả mô hình đo trên `dv-20261222-3` vẫn dùng được.

Ba lần dựng đầu cho cùng checksum và cùng số ảnh mỗi split: train 5.082, val 1.090, test 1.088, test_external 743. Lần 3 chạy chung máy với các truy vấn RQ1 nên J5 chậm hơn (1.160 s so với 742 s). Ba lần cùng ảnh nguồn, cùng `split_version` sp-0.1 và `preprocess_version` pv-0.1. Mỗi lần đọc lại toàn bộ từ `landing/` và MongoDB, tạo snapshot manifest mới. Đây là tái lập trên cùng một máy; chưa kiểm tra trên EC2 hay với phiên bản thư viện khác.


## E4: định dạng dữ liệu huấn luyện (Colab T4, 23/12/2026)

`colab/e4_formats.ipynb` trên 5 082 ảnh train của `dv-20261222-3` (512 × 512), Tesla T4, 2 vCPU, 2 worker, batch 32. Mỗi ô là
trung vị; khâu nạp đo 5 lần × 2 000 ảnh, huấn luyện đo 3 lần × 40 bước. Số từng lần đo: `loader.csv`, `train.csv` trong
`work/lake/landing/_colab/kind=bench_e4/dv=dv-20261222-3/`.

| Mã hóa | Đóng gói | Dung lượng (MB) | Request S3 (tính) | Nạp (ảnh/s) | MobileNetV3-Large (ảnh/s) | Chờ dữ liệu | GPU rảnh |
|---|---|---|---|---|---|---|---|
| PNG | tệp rời | 1 528 | 10 164 | 106 | 85 | 37 % | 41 % |
| PNG | tar | 1 537 | 190 | 119 | 95 | 31 % | 34 % |
| PNG | Parquet | 1 528 | 190 | 116 | 91 | 33 % | 37 % |
| JPEG q95 | tệp rời | 449 | 10 164 | 222 | 132 | < 1 % | 9 % |
| JPEG q95 | tar | 458 | 61 | 254 | 140 | < 1 % | 3 % |
| JPEG q95 | Parquet | 450 | 60 | 277 | 132 | < 1 % | 9 % |
| – | không đọc dữ liệu | – | – | – | 142 | 0 % | 1 % |

DenseNet-121 đạt khoảng 45 ảnh/s ở mọi cấu hình, bằng lúc không đọc dữ liệu, GPU rảnh 1–2 %.

- **Cách mã hóa quyết định nhiều hơn cách đóng gói.** Đổi PNG sang JPEG tăng tốc độ nạp 2,1–2,4 lần; đổi tệp rời sang tar hoặc
  Parquet tăng 9–12 % với PNG, 14–25 % với JPEG (theo trung vị; khoảng đo chồng lên tệp rời, trừ JPEG Parquet). Nút thắt nhiều
  khả năng là giải mã trên 2 vCPU; E4 không đo riêng thời gian đọc và giải mã.
- **Trong hai mô hình đã đo, chỉ MobileNetV3-Large bị ảnh hưởng.** DenseNet-121 chậm hơn mọi cách nạp nên định dạng nào cũng như
  nhau. MobileNetV3-Large với PNG để GPU rảnh 34–41 % thời gian. JPEG tệp rời và Parquet vẫn để GPU rảnh 9 % dù hầu như không
  phải chờ dữ liệu, chưa rõ nguyên nhân.
- **Tar và Parquet không khác nhau rõ:** các lần đo chồng lên nhau ở cả hai cách mã hóa.
- Đóng gói giảm số request S3 từ khoảng 10 000 xuống dưới 200. Đây là số tính từ kích thước tệp.

Giữ tar + PNG cho `data_version` hiện tại: PNG giữ đúng ảnh silver. JPEG q95 là mất thông tin; ảnh hưởng tới AUC chưa đo.

Giới hạn: một phiên Colab, đọc từ đĩa máy ảo, chưa đo thời gian đồng bộ từ S3. Cache tên tệp không bỏ được nên số của tệp rời hơi
lạc quan.

## Lấy mẫu cân theo bệnh nhân (Colab T4, 23/12/2026)

Ảnh dương Ostrava trong train có 956 ảnh nhưng chỉ của 6 bệnh nhân (5 nhóm), nhóm lớn nhất chiếm 58 %. Thử `balance` = 0,5 trong
`colab/train_cnn.py` (nhóm này còn khoảng 37 %), các cấu hình khác giữ nguyên, một seed. Đo trên cùng 1 090 ảnh val của
`dv-20261222-3`.

| AUC val | DenseNet-121: không cân | cân | EfficientNet-B0: không cân | cân | Hiệu trung bình (CI 95 %) |
|---|---|---|---|---|---|
| Toàn bộ | 0,926 | 0,919 | 0,895 | 0,864 | −0,019 (−0,046 đến 0,016) |
| Ostrava | 0,879 | 0,884 | 0,830 | 0,774 | −0,025 (−0,057 đến 0,053) |
| ROP-VL | 0,981 | 0,981 | 0,984 | 0,984 | 0,000 |

CI từ bootstrap cặp theo nhóm bệnh nhân (2 000 lần). Hiệu của từng mô hình (cân trừ không cân):

| Mô hình | Toàn bộ | Ostrava |
|---|---|---|
| DenseNet-121 | −0,007 (−0,050 đến 0,047) | +0,005 (−0,057 đến 0,177) |
| EfficientNet-B0 | −0,031 (−0,056 đến 0,002) | −0,056 (−0,102 đến −0,010) |

HVDROPDB chỉ có 25 ảnh val nên không tách thành dòng riêng (AUC 1,000 và 0,993 ở cả hai mô hình).

Tiêu chí đặt trước khi chạy: dùng cân mẫu nếu, tính trung bình hai mô hình, AUC Ostrava tăng và AUC toàn val không giảm quá
0,01. Cả hai điều kiện đều không đạt nên **giữ `balance` = 0**.

- Không thấy lợi ích ở mô hình nào. CI của trung bình chứa 0; riêng EfficientNet-B0 trên Ostrava giảm và CI không chứa 0,
  DenseNet-121 không rõ thay đổi. Với 7 nhóm dương và một seed, các CI này kém chắc chắn.
- Ở ngưỡng 0,5, độ nhạy trên Ostrava giảm từ 0,66 xuống 0,32 (DenseNet-121) và từ 0,51 xuống 0,33 (EfficientNet-B0),
  còn độ đặc hiệu tăng từ 0,96 lên 0,99 và 0,98. Một phần là do điểm hoạt động dịch đi, vì ngưỡng 0,5 chưa hiệu chỉnh.
- Giới hạn: một seed, val Ostrava có 7 nhóm bệnh nhân dương, và epoch được chọn trên chính val.

## Bốn CNN trên val (Colab T4, 23/12/2026)

`colab/train_cnn.ipynb`, cùng cấu hình (ảnh 512 × 512, batch 32, AdamW, tối đa 15 epoch, dừng sớm sau 5 epoch, một seed,
`balance` = 0), cùng 1 090 ảnh val của `dv-20261222-3` (335 ảnh dương). Chỉ chuẩn hóa đầu vào theo trọng số pretrained của
từng mô hình: Xception dùng mean/std 0,5, ba mô hình kia dùng mean/std ImageNet. Epoch tốt nhất chọn theo AUC val.

| Mô hình | Run | Epoch tốt nhất / đã chạy | Giây/epoch | AUC val (CI 95 %) | Ostrava (CI 95 %) | ROP-VL |
|---|---|---|---|---|---|---|
| DenseNet-121 | `d057bbc6ed34` | 2 / 7 | 139 | 0,926 (0,862–0,975) | 0,879 (0,621–0,963) | 0,981 |
| Xception | `27291fa33133` | 6 / 11 | 233 | 0,921 (0,866–0,967) | 0,868 (0,649–0,941) | 0,983 |
| EfficientNet-B0 | `7d1266c7188f` | 5 / 10 | 85 | 0,895 (0,813–0,960) | 0,830 (0,533–0,934) | 0,984 |
| MobileNetV3-Large | `6298aa7a96ef` | 6 / 11 | 65 | 0,878 (0,799–0,947) | 0,791 (0,479–0,902) | 0,985 |

CI từ bootstrap theo nhóm bệnh nhân (2 000 lần). Giây/epoch là trung vị, gồm cả lượt đánh giá val.

- **Chưa thấy khác biệt rõ giữa DenseNet-121 và Xception** (hiệu 0,005; CI −0,024 đến 0,027). DenseNet-121 hơn
  EfficientNet-B0 0,031 (0,003 đến 0,067) và hơn MobileNetV3-Large 0,048 (0,018 đến 0,077); Xception hơn MobileNetV3-Large
  0,042 (0,009 đến 0,081). Hai cặp còn lại có CI chứa 0.
- Hiệu chỉnh Bonferroni cho sáu cặp thì chỉ còn DenseNet-121 so với MobileNetV3-Large có CI không chứa 0 (0,007 đến 0,090).
- **Khác biệt nằm ở Ostrava.** Trên ROP-VL bốn mô hình gần như bằng nhau (0,981–0,985). Ostrava val chỉ có 7 nhóm bệnh nhân
  dương nên CI rất rộng.
- Ở ngưỡng 0,5, độ nhạy trên Ostrava từ 0,36 (MobileNetV3-Large) đến 0,66 (DenseNet-121), độ đặc hiệu 0,94–0,98. Ngưỡng này
  chưa hiệu chỉnh, chưa dùng để sàng lọc được.
- Giới hạn: một seed; epoch được chọn trên chính val nên AUC hơi lạc quan; chưa đánh giá trên test và test_external.

## Kết hợp bốn CNN và hiệu chỉnh xác suất (val, 23/12/2026)

```powershell
python -m experiments.ensemble work/lake d057bbc6ed34 27291fa33133 7d1266c7188f 6298aa7a96ef      # chỉ cần numpy, khoảng 1 phút
```

Trọng số, nhiệt độ và ngưỡng khớp bằng cross-fitting 5 phần theo nhóm bệnh nhân, lặp 20 lần: ảnh được chấm bằng tham số khớp trên
các nhóm khác. Số trong bảng là trung bình 20 lần; CI 95 % từ bootstrap theo nhóm (2 000 lần, không khớp lại tham số nên hơi hẹp).
Không dùng DeLong ở đây vì ảnh cùng bệnh nhân không độc lập. Mọi cách đều đã hiệu chỉnh
(nhiệt độ; stacking dùng hồi quy logistic L2 trên xác suất). Kết quả đầy đủ, theo nguồn và thiết bị: `work/stats/ensemble/ensemble.json`.

| Cách | AUC (CI 95 %) | Độ nhạy | Độ đặc hiệu | F1 | ECE trước → sau | NLL trước → sau | Ảnh không cần đọc | Độ nhạy thật ở ngưỡng đó (CI 95 %) |
|---|---|---|---|---|---|---|---|---|
| DenseNet-121 | 0,922 (0,852–0,974) | 0,797 | 0,958 | 0,842 | 0,043 → 0,044 | 0,297 → 0,282 | 34,4 % | 0,936 (0,844–0,996) |
| Xception | 0,918 (0,861–0,967) | 0,776 | 0,934 | 0,806 | 0,076 → 0,035 | 0,434 → 0,300 | 36,5 % | 0,938 (0,846–0,994) |
| EfficientNet-B0 | 0,891 (0,803–0,961) | 0,672 | 0,967 | 0,769 | 0,117 → 0,086 | 1,812 → 0,365 | 26,7 % | 0,933 (0,834–0,994) |
| MobileNetV3-Large | 0,876 (0,793–0,948) | 0,615 | 0,976 | 0,737 | 0,124 → 0,104 | 2,330 → 0,420 | 18,6 % | 0,943 (0,863–0,996) |
| **Trung bình (chọn)** | 0,923 (0,854–0,975) | 0,713 | 0,977 | 0,809 | 0,056 → 0,053 | 0,326 → 0,289 | 34,7 % | 0,935 (0,842–0,997) |
| Có trọng số | 0,921 (0,852–0,975) | 0,765 | 0,960 | 0,824 | – → 0,046 | – → 0,288 | 34,7 % | 0,935 (0,838–0,997) |
| Stacking | 0,911 (0,827–0,973) | 0,767 | 0,961 | 0,828 | – → 0,030 | – → 0,277 | 34,9 % | 0,933 (0,833–0,997) |

Độ nhạy, độ đặc hiệu và F1 ở ngưỡng 0,5. "Ảnh không cần đọc" là tỉ lệ ảnh dưới ngưỡng được đặt để giữ độ nhạy 95 % trên phần
khớp. AUC của mô hình đơn thấp hơn bảng trước tối đa 0,004 vì mỗi phần dùng một nhiệt độ riêng. ECE dùng 15 khoảng bằng nhau.

Tiêu chí đặt trước khi chạy: mặc định dùng trung bình; chỉ đổi sang có trọng số hoặc stacking nếu AUC hơn với CI của hiệu không
chứa 0 và NLL không tệ hơn. Không cách nào đạt: có trọng số −0,001 (−0,021 đến 0,004), stacking −0,011 (−0,034 đến 0,003). **Giữ
trung bình + nhiệt độ** (T = 1,71 khi khớp trên cả val).

- **Chưa thấy ensemble tốt hơn DenseNet-121:** hiệu AUC 0,001 (−0,006 đến 0,008), NLL 0,007 (−0,025 đến 0,039). Trên val, chạy cả
  bốn mô hình chưa có lợi rõ so với một mô hình. Kết quả trên test ở cuối trang: dùng riêng DenseNet-121.
- Ở ngưỡng 0,5, trung bình có độ nhạy thấp hơn DenseNet-121 (0,713 so với 0,797) và F1 thấp hơn (0,809 so với 0,842), đổi lại
  độ đặc hiệu cao hơn (0,977 so với 0,958).
- **Nhiệt độ giảm NLL ở mọi mô hình**, nhiều nhất ở EfficientNet-B0 và MobileNetV3-Large (hai mô hình rất quá tự tin, T khoảng
  10 và 13). ECE giảm rõ nhất ở Xception, gần như không đổi ở DenseNet-121 và trung bình.
- **Ngưỡng "không cần đọc" có thể bỏ sót nhiều trên một số máy.** Với trung bình, độ nhạy thật là 0,52 trên Phoenix ICON (35 ảnh
  dương, 3 nhóm bệnh nhân), 0,94 trên Clarity RetCam 3 (75 ảnh, 2 nhóm) và 1,00 trên Natus RetCam Envision (64 ảnh, 2 nhóm);
  trên cả Ostrava là 0,88. Số nhóm quá ít để kết luận máy nào an toàn.
- Giới hạn: một seed; epoch của từng CNN đã chọn trên val nên AUC vẫn lạc quan; Ostrava val chỉ có 7 nhóm dương; tỉ lệ bệnh ở val
  (31 %) không phải tỉ lệ khi sàng lọc nên "% ảnh không cần đọc" không chuyển thẳng sang thực tế.

## ONNX và INT8 trên CPU (val, 23/12/2026)

Mã: `colab/export_onnx.py` (cách chạy ở `colab/README.md`). ONNX opset 17, ONNX Runtime 1.32, Intel i5-10300H. Độ trễ là trung vị 9 lần
chạy một ảnh 512 px, không gồm giải mã ảnh; mỗi tệp lấy mức nhanh hơn trong hai mức tối ưu đồ thị `all` và `extended`
(cách đo này chốt sau khi đã bắt đầu chấm val, và chỉ có lợi cho FP32). Chỉ để so các tệp với nhau, số chính thức đo trên Lambda.

| Mô hình | Lệch PyTorch tối đa (xác suất) | FP32 1 / 4 luồng | INT8 động, 1 luồng | INT8 tĩnh, 1 luồng | AUC FP32 | AUC INT8 động | AUC INT8 tĩnh |
|---|---|---|---|---|---|---|---|
| DenseNet-121 | 9,4e-07 | 554 / 325 ms | 797 ms | 416 ms | 0,926 | 0,720 | 0,500 |
| Xception | 2,4e-06 | 864 / 461 ms | 1 012 ms | 424 ms | 0,921 | 0,914 | 0,915 |
| EfficientNet-B0 | 8,7e-06 | 163 / 136 ms | 330 ms | 145 ms | 0,895 | 0,512 | 0,585 |
| MobileNetV3-Large | 2,3e-07 | 61 / 56 ms | 182 ms | 64 ms | 0,878 | 0,693 | 0,598 |

Độ lệch đo trên 64 ảnh val rải đều nguồn × nhãn, yêu cầu dưới 1e-4. Trên cả val, xác suất FP32 trên CPU lệch bản T4 (fp16) tối đa
0,038, AUC lệch không quá 0,0002.

Tiêu chí đặt trước khi đo: chọn INT8 khi cận dưới CI 95 % của hiệu AUC trên −0,01 (bootstrap theo nhóm bệnh nhân) và nhanh hơn FP32 ít
nhất 1,5 lần. **Không tệp INT8 nào đạt, cả bốn mô hình phục vụ bằng FP32.**

- Xception INT8 tĩnh gần đạt nhất: nhanh hơn 2,0 lần, hiệu AUC −0,005 (−0,011 đến −0,001), 20 trong 1 090 ảnh đổi kết quả ở ngưỡng 0,5.
- Ba mô hình còn lại mất AUC từ 0,19 đến 0,43. Bản tĩnh của DenseNet-121 trả cùng một logit cho mọi ảnh, tức là hỏng hẳn. Chưa tìm ra nguyên nhân;
  kết quả này chỉ nói về hai cấu hình đã thử (động; tĩnh QDQ theo kênh, MinMax, 128 ảnh train), không phải INT8 nói chung.
- INT8 động chậm hơn FP32 ở cả bốn mô hình trên CPU này (không có VNNI).
- **Trọng số cực nhỏ làm DenseNet-121 chậm khoảng 3,5 lần** (hai lần đo khác nhau, tải nền không giống hệt). Bản xuất đầu mất 1 968 ms mỗi ảnh (1 luồng) vì khoảng 78 nghìn trọng số denormal;
  đưa |w| < 1e-20 về 0 thì còn 554 ms, AUC không đổi. INT8 của DenseNet-121 vẫn cho AUC như cũ, nên đây không phải lý do INT8 hỏng.

## Xác suất out-of-fold và ảnh nghi sai nhãn (train, 24/12/2026)

```bash
docker exec rop-mongo-1 mongosh --quiet rop_ops --eval 'print("image_id,exam,diagnosis"); db.images.find({split: "train"}).forEach(x => print([x._id, x.case_id, x.source + ":" + (x.labels.raw.DG ?? "")].join(",")))' > work/stats/label_issues/exams.csv
python -m experiments.label_issues work/lake 2cfb2bfdade1 5ba015e6e057 d886f56272ae d0c4822c6167      # chỉ cần numpy, vài giây
python -m experiments.label_issues sheet work/lake                                                    # trang xem tay 50 ảnh, cần opencv
```

Lệnh đầu chạy trong Git Bash (PowerShell 5.1 ghi `>` bằng UTF-16). `exams.csv` là tùy chọn, tạo thư mục `work/stats/label_issues` trước. Xác suất lấy từ `colab/train_oof.ipynb` (Tesla T4, 5 phần theo
nhóm bệnh nhân): mỗi ảnh train được chấm bởi mô hình chưa từng thấy bệnh nhân đó.

| Mô hình | AUC gộp 5 phần | AUC từng phần 0 / 1 / 2 / 3 / 4 | Ostrava | ROP-VL | HVDROPDB |
|---|---|---|---|---|---|
| DenseNet-121 | 0,980 | 1,000 / 0,992 / 0,964 / 0,968 / 0,991 | 0,973 | 0,990 | 0,988 |
| Xception | 0,979 | 1,000 / 0,981 / 0,964 / 0,957 / 0,994 | 0,970 | 0,992 | 0,992 |
| EfficientNet-B0 | 0,969 | 0,999 / 0,987 / 0,930 / 0,968 / 0,988 | 0,960 | 0,984 | 0,988 |
| MobileNetV3-Large | 0,944 | 0,997 / 0,969 / 0,934 / 0,960 / 0,980 | 0,926 | 0,955 | 0,990 |

AUC này cao hơn val (0,878–0,926) nhưng không so trực tiếp được vì khác bệnh nhân; mỗi phần chỉ có một nhóm dương Ostrava. Không dùng
thay cho số trên test.

Cách đánh cờ: confident learning theo từng mô hình và từng phần, cờ khi ít nhất 3 trong 4 mô hình cho rằng nhãn sai. Quy tắc và giới
hạn 5 % ảnh bị cờ đặt sau khi thấy AUC ở trên, trước khi chạy cờ.

| Số phiếu tối thiểu | Ảnh bị cờ | Bắt được khi lật nhãn từng ảnh |
|---|---|---|
| 1 | 462 | 96,0 % |
| 2 | 212 | 92,5 % |
| **3 (chọn)** | **113 (2,2 %)** | **87,2 %** |
| 4 | 50 | 75,1 % |

Recall khi lật nhãn không đều (từ 3 phiếu): ảnh không ROP 90,4 %, ảnh có ROP 80,6 %, riêng ảnh có ROP của Ostrava 75,2 %. Ở nhóm bệnh nhân
dương lớn nhất (559 ảnh dương), được chấm bởi mô hình học ít ảnh dương hơn, chỉ còn 71,9 %, dưới mục tiêu 80 %.

**Phần lớn cờ dồn vào vài bệnh nhân, chưa đủ căn cứ để coi là nhãn sai** (người xem ảnh không phải bác sĩ):

- 95 ảnh có nhãn ROP thuộc ba nhóm bệnh nhân Ostrava. Nhãn Ostrava gán cho cả lượt khám, không cho từng ảnh.
  - Hai nhóm 29 và 8 ảnh: chủ yếu là cực sau, không thấy tổn thương rõ. Có thể tổn thương nằm ngoài khung hình.
  - Nhóm 58 ảnh (chẩn đoán gốc AP-ROP, thuộc nhóm dương lớn nhất): nhiều ảnh có đốm đỏ sẫm, nhiều ảnh là ngoại vi hoặc mờ. Có thể mô hình bỏ sót ROP
    chứ không phải nhãn sai.
- 8 ảnh thuộc hai bệnh nhân có chẩn đoán gốc là xuất huyết. Nhãn "không ROP" ở đó đúng theo định nghĩa, có vẻ mô hình nhầm xuất huyết với ROP.
- 10 ảnh còn lại (5 ROP-VL, 3 Ostrava, 2 HVDROPDB) nên kiểm tra nhãn trước. Hai trong ba ảnh Ostrava cùng một lượt khám ROP giai đoạn 0
  và cũng thuộc nhóm dương lớn nhất, nên nhóm đó có tổng cộng 60 cờ.

Vì vậy chưa nên bỏ thẳng ảnh bị cờ khỏi train: nhiều khả năng sẽ mất ảnh khó và ảnh bệnh khác. Cờ không đổi nhãn nào.

Giới hạn: con số khi lật nhãn lạc quan, vì lỗi thật hay rơi vào ảnh khó và có thể sai cả lượt khám. Precision chưa đo, cần bác sĩ xem trang
50 ảnh (29 ảnh bị cờ, 21 ảnh đối chứng cùng nguồn và nhãn). 24 ảnh trùng mâu thuẫn nhãn không dùng để đo được: chúng đã bị cách ly khỏi
train, và 19 ảnh Ostrava trong đó đều là "không ROP" ở cả hai bản, chỉ khác bệnh kèm theo.

## Đánh giá mô hình đã khóa trên test (24/12/2026)

```powershell
python -m experiments.final_eval farfum work/lake farfum_images.csv      # danh sách ảnh FARFUM, cần openpyxl
python -m experiments.final_eval score  work/lake test                   # logit từng ảnh; lặp lại với test_external, farfum
python -m experiments.final_eval report work/lake                        # work/stats/final_eval/final_eval.json, predictions.csv
```

Mô hình (theo SHA256), nhiệt độ, ngưỡng, quy tắc chọn và mã chấm được commit trước khi mở test (`ref/eval_protocol.json`). Mọi tham số khớp
trên val, không khớp lại gì trên test. Dữ liệu `dv-20261222-3`, ONNX FP32 trên CPU, CI 95 % từ bootstrap theo nhóm bệnh nhân (2 000 lần).

**Test** (1 088 ảnh, 335 dương, 262 nhóm; Ostrava, ROP-VL, HVDROPDB):

| Cách | AUC (CI 95 %) | Độ nhạy | Độ đặc hiệu | F1 | ECE | NLL | Ảnh không cần đọc | Độ nhạy thật ở ngưỡng đó |
|---|---|---|---|---|---|---|---|---|
| **DenseNet-121 (chọn)** | 0,950 (0,926–0,974) | 0,851 | 0,942 | 0,858 | 0,046 | 0,250 | 25,1 % | 0,994 (0,987–1,000) |
| Xception | 0,953 (0,931–0,980) | 0,821 | 0,955 | 0,854 | 0,064 | 0,240 | 25,2 % | 0,991 (0,976–1,000) |
| EfficientNet-B0 | 0,927 (0,897–0,963) | 0,719 | 0,965 | 0,801 | 0,064 | 0,306 | 22,5 % | 0,985 (0,963–1,000) |
| MobileNetV3-Large | 0,942 (0,906–0,975) | 0,693 | 0,985 | 0,803 | 0,102 | 0,309 | 11,1 % | 1,000 |
| Trung bình bốn mô hình | 0,956 (0,933–0,983) | 0,782 | 0,981 | 0,858 | 0,052 | 0,229 | 25,7 % | 0,991 (0,983–1,000) |

**Test ngoài, Shenzhen** (743 ảnh, 507 dương, 391 nhóm; bộ dữ liệu không có trong train, nhưng cùng bệnh viện với ROP-VL):

| Cách | AUC (CI 95 %) | Độ nhạy | Độ đặc hiệu | F1 | ECE | NLL | Ảnh không cần đọc | Độ nhạy thật ở ngưỡng đó |
|---|---|---|---|---|---|---|---|---|
| **DenseNet-121 (chọn)** | 0,993 (0,989–0,996) | 0,945 | 0,970 | 0,965 | 0,059 | 0,139 | 2,6 % | 1,000 |
| Xception | 0,997 (0,995–0,999) | 0,986 | 0,949 | 0,981 | 0,069 | 0,113 | 2,8 % | 1,000 |
| EfficientNet-B0 | 0,956 (0,941–0,969) | 0,785 | 0,962 | 0,871 | 0,158 | 0,362 | 0,1 % | 1,000 |
| MobileNetV3-Large | 0,961 (0,947–0,973) | 0,659 | 0,987 | 0,791 | 0,231 | 0,434 | 0 % | 1,000 |
| Trung bình bốn mô hình | 0,996 (0,994–0,999) | 0,909 | 1,000 | 0,952 | 0,140 | 0,223 | 3,1 % | 1,000 |

Độ nhạy, độ đặc hiệu, F1 ở ngưỡng 0,5. CI ghi "1,000" không có khoảng vì mọi mẫu bootstrap đều bằng 1; điều đó không có nghĩa là chắc chắn 100 %.

**Quy tắc đặt trước:** chỉ dùng trung bình bốn mô hình nếu AUC test hơn DenseNet-121 với cận dưới CI > 0 và AUC test ngoài không kém quá
0,01. Hiệu trên test là 0,006 (−0,0004 đến 0,0148), sát ngưỡng nhưng không đạt, nên **giữ DenseNet-121**. Trên test ngoài hiệu là 0,003
(0,001 đến 0,006), nhưng NLL của trung bình kém hơn 0,084 (0,066 đến 0,103). Xception có AUC nhỉnh hơn DenseNet-121 ở cả hai tập, nhưng
không nằm trong hai ứng viên đã ghi trước nên không đổi sang sau khi đã xem test. DenseNet-121 đạt cả hai điều kiện để đề nghị kích hoạt
(cận dưới CI AUC test 0,926 ≥ 0,80; AUC test ngoài 0,993 ≥ 0,80).

DenseNet-121 theo nguồn và thiết bị (không có CI, đọc kèm số nhóm dương; "–": một lớp có dưới 10 ảnh nên không báo AUC):

| Nhóm ảnh | Ảnh | Dương | Nhóm dương | AUC | Độ nhạy | Độ đặc hiệu |
|---|---|---|---|---|---|---|
| Ostrava | 821 | 175 | 5 | 0,924 | 0,766 | 0,946 |
| – Clarity RetCam 3 | 424 | 126 | 3 | 0,914 | 0,794 | 0,889 |
| – Natus RetCam Envision | 195 | 41 | 1 | 0,900 | 0,732 | 0,994 |
| – Phoenix ICON | 202 | 8 | 1 | – | 0,500 | 0,995 |
| ROP-VL | 243 | 151 | 128 | 0,978 | 0,940 | 0,913 |
| HVDROPDB | 24 | 9 | 9 | – | 1,000 | 0,933 |

Ảnh có ROP theo giai đoạn, ngưỡng 0,5:

| Tập, nguồn | Giai đoạn | Ảnh | Nhóm | Bỏ sót | Độ nhạy |
|---|---|---|---|---|---|
| Test, Ostrava | 1 | 50 | 3 | 20 | 0,600 |
| Test, Ostrava | 2 | 125 | 4 | 21 | 0,832 |
| Test, ROP-VL | 1 | 35 | 32 | 2 | 0,943 |
| Test, ROP-VL | 2 | 55 | 49 | 3 | 0,945 |
| Test, ROP-VL | 3 | 27 | 22 | 1 | 0,963 |
| Test, ROP-VL | 4 | 7 | 7 | 0 | 1,000 |
| Test, ROP-VL | 5 | 9 | 9 | 2 | 0,778 |
| Test, ROP-VL | A-ROP | 18 | 15 | 1 | 0,944 |
| Test, HVDROPDB | không ghi | 9 | 9 | 0 | 1,000 |
| Shenzhen | 1 | 89 | 66 | 20 | 0,775 |
| Shenzhen | 2 | 159 | 109 | 7 | 0,956 |
| Shenzhen | 3 | 259 | 160 | 1 | 0,996 |

- **Ở ngưỡng 0,5 mô hình bỏ sót 50/335 ảnh dương trên test**, trong đó 41 ảnh của Ostrava (5 nhóm bệnh nhân dương). Ở Ostrava và
  Shenzhen, tỉ lệ sót cao nhất ở giai đoạn 1. Ở ROP-VL có ba ảnh thể nặng bị sót: hai giai đoạn 5, một A-ROP.
- **Ngưỡng "không cần đọc":** trên test này độ nhạy vẫn cao (0,994), nhưng ngưỡng chỉ đặt cho 95 % và trên val đo được 0,936, nên đây không
  phải mức bảo đảm. Bỏ được 273 ảnh, sót 2 ảnh có ROP, đều của Ostrava. 141 trong 273 ảnh là của Phoenix ICON, máy chỉ có 8 ảnh dương từ
  một nhóm và bị sót 1. Ở ROP-VL chỉ bỏ được 7 trong 243 ảnh, ở Shenzhen 19 trong 743 (236 ảnh bình thường), tức gần như không giảm việc đọc.
- **FARFUM** (850 ảnh có ROP theo ít nhất hai chuyên gia, 38 bệnh nhân, chỉ đo được độ nhạy): DenseNet-121 đạt 0,653 (0,546–0,757) ở ngưỡng
  0,5 và 0,994 (0,985–1,000) ở ngưỡng "không cần đọc". Tách thêm sau khi mở test: 0,544 ở 590 ảnh có đúng hai chuyên gia ghi giai đoạn,
  0,900 ở 260 ảnh có ba. Vậy số này phụ thuộc nhiều vào độ chắc của nhãn hoặc mức nặng, không chỉ do khác bệnh viện. Năm cặp nghi sinh
  đôi chưa gộp nhóm nên CI có thể hơi hẹp.

Giới hạn:
- Shenzhen cùng bệnh viện với ROP-VL (có trong train), nên AUC 0,993 không chứng minh mô hình dùng được ở bệnh viện khác. Mã bệnh
  nhân hai bộ không ánh xạ được: ảnh trùng đã bị loại, còn cùng một trẻ với ảnh khác nhau ở hai bộ thì không phát hiện được.
- Ostrava chỉ có 5 nhóm dương trong test; số theo máy chụp dựa trên 1–3 nhóm.
- Một seed. Tỉ lệ dương 31 % và 68 % không phải tỉ lệ khi sàng lọc, nên "% ảnh không cần đọc" không chuyển thẳng sang thực tế.
- Test đã mở. Mọi thay đổi mô hình hay ngưỡng về sau cần dữ liệu khác để đánh giá.

### Ở mức bệnh nhân (R, 25/12/2026)

`reports/_a6_model.qmd`, một phần của `reports/rop_stats.qmd`, tính từ cùng dự đoán. Bệnh nhân có ROP nếu bất kỳ ảnh nào có ROP; điểm là xác suất cao nhất
trong các ảnh, kèm cách lấy trung bình để đối chiếu. Quy tắc gộp ghi trước khi tính, nhưng sau khi đã biết kết quả mức ảnh ở trên. Không có HVDROPDB vì bộ này
không có mã bệnh nhân.

| AUC (CI 95 %) | Test (239 bệnh nhân, 133 có ROP) | Test, điểm trung bình | Shenzhen (397 bệnh nhân, 281 có ROP) |
|---|---|---|---|
| **DenseNet-121 (chọn)** | 0,959 (0,936–0,979) | 0,980 (0,965–0,991) | 0,993 (0,987–0,997) |
| Xception | 0,985 (0,971–0,995) | 0,990 (0,976–0,998) | 0,996 (0,992–0,999) |
| EfficientNet-B0 | 0,941 (0,910–0,967) | 0,978 (0,961–0,991) | 0,957 (0,939–0,973) |
| MobileNetV3-Large | 0,955 (0,929–0,977) | 0,978 (0,961–0,992) | 0,960 (0,941–0,975) |
| Trung bình bốn mô hình | 0,984 (0,970–0,994) | 0,993 (0,984–0,998) | 0,996 (0,992–0,998) |

- **Trên test, trung bình bốn mô hình hơn DenseNet-121 0,024 (0,006 đến 0,042; DeLong theo cụm, p sau Holm 0,029).** Lấy điểm trung bình thì hiệu còn 0,013
  (p 0,151), ở mức ảnh 0,006 (p 0,361). Xception cũng hơn 0,025, p sát ngưỡng
  (0,0498), và cũng không còn khi lấy điểm trung bình hay ở mức ảnh. Kết luận phụ thuộc cách gộp và được tính sau khi đã mở test, nên không đổi mô hình; đây là lý do
  để kiểm lại trên dữ liệu mới.
- Ở ngưỡng 0,5, DenseNet-121 báo nhầm 17/106 bệnh nhân không ROP và bỏ sót 8/133 bệnh nhân có ROP; trung bình bốn mô hình là 5 và 13. Chỉ chênh lệch báo nhầm
  có ý nghĩa thống kê (McNemar chính xác, p sau Holm 0,025).

## Drift trực tuyến: báo nhầm và độ trễ (mô phỏng cục bộ, 24/12/2026)

`e14_online_drift.py`, bộ phát hiện ở `spark/drift/online.py`. Phát lại số đo QC đã có (độ sáng, độ nét, cỡ ảnh) theo cửa sổ 100 hoặc 200
ảnh, báo khi cùng một đặc trưng vượt ngưỡng PSI ở hai cửa sổ liền nhau. Luồng lấy từ val và test; tham chiếu và ngưỡng chỉ dùng train.
Ngưỡng hiệu chỉnh nhắm báo nhầm khoảng 5 % số lần phát lại, không thấp hơn 0,2.

```powershell
docker compose -f docker/compose.yaml exec spark python3 -m experiments.e14_online_drift prepare   # cần J1–J6 và data/raw
docker compose -f docker/compose.yaml exec spark python3 -m experiments.e14_online_drift run
```

Tỉ lệ lần phát lại 1.000 ảnh **không có sự cố** mà vẫn báo ít nhất một lần. Trung vị (nhỏ nhất–lớn nhất) của 10 seed, mỗi seed hiệu chỉnh
lại và phát lại 500 lần:

| Nguồn (bệnh nhân) | Cửa sổ | Chung, 0,2 | Riêng, 0,2 | Chung, hiệu chỉnh | Riêng, hiệu chỉnh |
|---|---|---|---|---|---|
| Ostrava, RetCam 3 (41) | 100 | 1,00 | 1,00 | 0,00 (0,00–0,00) | 0,00 (0,00–0,00) |
| | 200 | 1,00 | 0,96 | 0,00 (0,00–0,00) | 0,00 (0,00–0,00) |
| Ostrava, Phoenix ICON (21) | 100 | 1,00 | 1,00 | 0,32 (0,22–0,37) | 0,04 (0,01–0,07) |
| | 200 | 1,00 | 0,56 | 0,15 (0,12–0,17) | 0,03 (0,01–0,04) |
| Ostrava, cả ba máy (89) | 100 | 1,00 | 1,00 | 0,09 (0,06–0,10) | 0,07 (0,02–0,09) |
| | 200 | 1,00 | 0,98 | 0,14 (0,10–0,16) | 0,01 (0,00–0,02) |
| ROP-VL (393) | 100 | 1,00 | 1,00 | 0,02 (0,01–0,04) | 0,02 (0,00–0,04) |
| | 200 | 1,00 | 0,99 | 0,11 (0,06–0,15) | 0,01 (0,01–0,01) |

"Chung" là so với ảnh train của mọi nguồn, "riêng" là so với ảnh train của chính nguồn đó.

Số ảnh từ lúc sự cố đến lúc báo (trung vị / phân vị 95), luồng RetCam 3 của Ostrava, tham chiếu riêng, ngưỡng hiệu chỉnh. Mỗi ô 1.000 lần;
sự cố rơi ngẫu nhiên đều trong một cửa sổ, theo sau là 1.000 ảnh:

| Sự cố | Cửa sổ 100: phát hiện | Độ trễ | Cửa sổ 200: phát hiện | Độ trễ |
|---|---|---|---|---|
| Đổi sang Phoenix ICON (cùng bệnh viện) | 100 % | 155 / 198 | 100 % | 305 / 397 |
| – không dùng cỡ ảnh | 100 % | 223 / 274 | 100 % | 429 / 522 |
| Đổi sang Forus Neo (HVDROPDB) | 100 % | 152 / 197 | 100 % | 313 / 398 |
| – không dùng cỡ ảnh | 100 % | 199 / 246 | 100 % | 381 / 475 |
| Tối 50 % | 100 % | 206 / 255 | 100 % | 395 / 495 |
| Tối 20 % | 93,3 % | 399 / không báo | 100 % | 462 / 560 |
| Mờ, sigma 2 | 100 % | 196 / 244 | 100 % | 373 / 470 |
| Mờ, sigma 0,5 | 40,1 % | không báo | 97,1 % | 502 / 916 |

- **Ngưỡng quy ước 0,2 không dùng được với cửa sổ 100–200 ảnh**, dù so với phân bố chung hay riêng: phần lớn hoặc mọi lần phát lại bình
  thường đều báo. Với tham chiếu riêng, RetCam 3 và Phoenix ICON báo do độ sáng và độ nét: ảnh cùng lượt khám giống nhau, và bệnh nhân
  val/test khác bệnh nhân train. ROP-VL báo chủ yếu do cỡ ảnh, vì có quá nhiều cỡ so với 100–200 ảnh.
- **Cần hiệu chỉnh ngưỡng theo nguồn; tham chiếu riêng ổn định hơn.** Tham chiếu chung với ngưỡng hiệu chỉnh vẫn dùng được cho RetCam 3
  nhưng báo nhầm 15–32 % ở Phoenix ICON. Ngưỡng độ sáng (cửa sổ 100, tham chiếu riêng) từ 0,27 ở ROP-VL đến 1,86 ở RetCam 3.
- **Đổi máy luôn bị phát hiện**, sau khoảng 155 ảnh với cửa sổ 100. Cỡ ảnh làm báo sớm hơn khoảng 50–70 ảnh; bỏ nó vẫn phát hiện đủ.
- **Đổi lại, ngưỡng cao làm khó thấy thay đổi nhẹ:** cửa sổ 100 bỏ lỡ phần lớn trường hợp mờ nhẹ. Cửa sổ 200 bắt được 97 % nhưng báo chậm
  gần gấp đôi khi đổi máy.

Giới hạn:
- Mô phỏng trên số đo có sẵn, chưa qua S3, Lambda, Redis; chưa dùng độ tin cậy của mô hình. So với KS, MMD và kiểm theo ngày ở mục dưới.
- Lượt khám lấy có hoàn lại từ 21–393 bệnh nhân. Khoảng theo seed chỉ gồm sai số của hiệu chỉnh và phát lại, không gồm việc bệnh viện có
  bệnh nhân khác, nên báo nhầm thực tế có thể cao hơn. Độ trễ dùng ngưỡng của một seed, đo cho một nguồn.
- **Thứ tự lượt khám là ngẫu nhiên, nên số của ROP-VL không áp dụng cho luồng theo thời gian**; xem mục "ROP-VL theo đúng ngày khám". Ngày
  khám của Ostrava là giả lập nên chưa kiểm được điều tương tự ở đó.
- Forus Neo chỉ có 160 ảnh, lấy lại nhiều lần, và khác cả bệnh viện chứ không chỉ khác máy. Tối và mờ là làm hỏng nhân tạo trên chính
  ảnh val, test.

### ROP-VL theo đúng ngày khám

`e14_by_date.py`. ROP-VL có ngày khám thật (2005–2023) và đổi cách cắt ảnh trong năm 2014: trước đó ảnh rộng khoảng 620 px, từ 2015 hầu hết
trên 1.000 px, mỗi cỡ còn dao động vài phần trăm. Với mỗi thời điểm T, mốc và ngưỡng chỉ dùng ảnh train trước T; luồng là mọi ảnh từ T trở đi,
đúng thứ tự, trừ bệnh nhân có trong mốc. Cửa sổ 100 ảnh.

```powershell
docker compose -f docker/compose.yaml exec spark python3 -m experiments.e14_by_date prepare   # sau e14_online_drift prepare; cần MongoDB
docker compose -f docker/compose.yaml exec -e OPENBLAS_NUM_THREADS=1 spark python3 -m experiments.e14_by_date run
docker compose -f docker/compose.yaml exec spark python3 -m experiments.e14_online_drift export   # ghi work/e14/baseline.json
```

Tỉ lệ cửa sổ bị báo khi không đặt sự cố, trên các cửa sổ có thể báo (từ cửa sổ thứ hai), trung bình 10 cách đặt điểm đầu:

| Mốc | 7/2020 | 1/2021 | 7/2021 | 1/2022 | 7/2022 |
|---|---|---|---|---|---|
| Mọi năm, có cỡ ảnh (mốc cũ) | 1,00 | 1,00 | 1,00 | 1,00 | 1,00 |
| Mọi năm, chỉ độ sáng và độ nét | 1,00 | 0,79 | 0,79 | 0,69 | 0,39 |
| Từ 2015, có cỡ ảnh | 0,27 | 0,71 | 0,77 | 0,94 | 0,98 |
| Từ 2015, chỉ độ sáng và độ nét | 0,00 | 0,00 | 0,00 | 0,00 | 0,00 |
| **300 ảnh cuối từ 2015, chỉ độ sáng và độ nét** | như trên | như trên | như trên | 0,00 | 0,00 |

Ba cột đầu có dưới 300 ảnh train từ 2015 (194, 250, 290), nên hai hàng cuối là một mốc.

- **Phải bỏ cả ảnh cũ lẫn cỡ ảnh.** Bỏ một thứ thì vẫn báo nhầm nhiều, vì cách cắt ảnh còn đổi tiếp (năm 2022 có một đợt ảnh rộng 1.700 px).
- **Mốc đem dùng là 300 ảnh train cuối** (21/9/2022–30/10/2023). Không còn ảnh nào sau nó, nên chỉ thử được trên ảnh ngoài train từ 2015, phần
  lớn cũ hơn mốc: báo 6 % cửa sổ. Lấy hết 860 ảnh từ 2015 thì ngưỡng chặt hơn (0,29) và báo 17 %. Chênh lệch này đến từ một đợt ảnh cuối 2019
  đến đầu 2020 trên một luồng 5 cửa sổ, nên giữ 300 ảnh là lựa chọn thận trọng, chưa phải kết quả đã chứng minh.

Số ảnh từ lúc sự cố đến lúc báo, 1.000 lần mỗi ô, lượt khám lấy ngẫu nhiên có hoàn lại (không theo ngày), theo sau là 1.000 ảnh. "Năm thời điểm"
là khoảng của năm mốc ở bảng trên:

| Sự cố | Năm thời điểm: trung vị | Mốc đem dùng: trung vị / p95 | Phát hiện |
|---|---|---|---|
| Đổi sang Phoenix ICON | 167–179 | 180 / 225 | 100 % |
| Đổi sang RetCam Envision | 164–176 | 172 / 220 | 100 % |
| Đổi sang Forus Neo | 165–180 | 176 / 222 | 100 % |
| Đổi sang RetCam 3 của FARFUM | 202–216 | 183 / 233 | 100 % |
| Đổi sang RetCam 3 của Ostrava | 192–227 | 272 / 643 | 100 %; mốc đem dùng 98,9 % |
| Tối 50 % | 165–179 | 169 / 216 | 100 % |
| Tối 20 % | 218–233 | 184 / 235 | 100 % |
| Mờ, sigma 2 | 165–177 | 179 / 220 | 100 % |
| Mờ, sigma 0,5 | 173–195 | 187 / 235 | 100 % |

Giới hạn:
- Luồng sau T chỉ dài 510–987 ảnh, tức 5–9 cửa sổ không chồng nhau, và năm luồng chồng lên nhau. 0,00 ở đây chưa chứng minh tỉ lệ thật dưới 5 %.
- Cách lấy mốc được chọn sau khi xem kết quả trên chính các luồng này, chưa có dữ liệu mới để kiểm lại.
- Không theo dõi cỡ ảnh thì bỏ lỡ thay đổi chỉ nằm ở cỡ ảnh. Ảnh cũ hơn mốc nhiều có thể bị báo, nhất là ảnh trước 2015.

### Có nên theo dõi thêm độ tin cậy dự đoán

`e14_confidence.py`. Câu hỏi: đếm thêm độ tin cậy max(p, 1 − p) của DenseNet-121 (mô hình được chọn) theo cửa sổ 100 ảnh có giúp gì không. Mô hình tự tin quá mức
trên ảnh đã học, nên mốc và ngưỡng lấy từ ảnh val, luồng là ảnh test. Thêm một sự cố mà số đo QC không thấy được: ảnh mất màu.

```powershell
python -m experiments.e14_confidence predict   # khoảng 5.000 ảnh, 30–40 phút trên CPU; cần onnxruntime, data/raw, dump seed
python -m experiments.e14_confidence run       # khoảng 1 phút; cần work/stats/final_eval và xác suất out-of-fold
```

Luật đặt trước khi đo: chỉ bật nếu báo nhầm của cả bộ không quá 5 % ở mọi luồng, ít nhất một sự cố được phát hiện nhiều hơn 10 điểm phần trăm, và
không sự cố nào kém đi quá 5 điểm. **Kết quả: không bật**, vì mức tăng lớn nhất ở một sự cố ảnh chỉ là 4 điểm (mất màu). Báo nhầm của cả bộ là 0 %
(RetCam 3), 0,5 % (RetCam Envision), 0,4 % (ROP-VL) và 50 % (Phoenix ICON), bằng đúng của riêng QC: thêm độ tin cậy không thêm báo nhầm. Tỉ lệ phát hiện trong 1.000 ảnh, luồng RetCam 3 của Ostrava, 1.000 lần mỗi ô:

| Sự cố | QC (đang dùng) | Độ tin cậy | QC + độ tin cậy | Độ tin cậy, ngưỡng tốt nhất* |
|---|---|---|---|---|
| Đổi sang Phoenix ICON, Forus Neo | 100 % | 100 % | 100 % | 100 % |
| Đổi sang RetCam 3 của FARFUM | 100 % | 51 % | 100 % | 100 % |
| Đổi sang RetCam Envision | 100 % | 2 % | 100 % | 28 % |
| Tối 50 % | 100 % | 4 % | 100 % | 49 % |
| Tối 20 % | 97 % | 0 % | 97 % | 17 % |
| Mờ, sigma 2 | 100 % | 1 % | 100 % | 24 % |
| Mờ, sigma 0,5 | 49 % | 0 % | 49 % | 3 % |
| Mất màu | 0 % | 4 % | 4 % | 54 % |
| Chỉ còn lượt khám có ROP, ảnh không lỗi (3 bệnh nhân) | 1 % | 97 % | 97 % | 100 % |
| Chỉ còn lượt khám không ROP, ảnh không lỗi | 0 % | 0 % | 0 % | 2 % |

\* Ngưỡng chỉnh ngay trên luồng test để báo nhầm 5 %: cận trên, không dùng thật được. Cột này và bảng dưới thêm vào sau khi thấy kết quả đầu.

Trên ROP-VL chỉ thử đổi máy và đổi tỉ lệ bệnh, chưa thử tối, mờ, mất màu. Độ tin cậy không phát hiện thêm lần đổi máy nào và báo chậm hơn QC. Chỉ còn
lượt khám có ROP thì cả hai hầu như không báo (0 % và 1 %); chỉ còn lượt khám không ROP thì cả hai báo 100 % (74 ảnh, 53 bệnh nhân).

Kết luận của mô hình trên chính các ảnh hỏng đó (424 ảnh, 20 bệnh nhân, ngưỡng 0,5):

| Ảnh | AUC | Đổi kết luận | Độ nhạy | Độ đặc hiệu |
|---|---|---|---|---|
| Gốc | 0,914 | – | 79 % | 89 % |
| Tối 50 % | 0,884 | 7,5 % | 71 % | 87 % |
| Tối 20 % | 0,913 | 4,2 % | 81 % | 88 % |
| Mờ, sigma 2 | 0,863 | 17,9 % | 55 % | 93 % |
| Mờ, sigma 0,5 | 0,915 | 2,6 % | 82 % | 87 % |
| Mất màu | 0,877 | 7,5 % | 70 % | 86 % |

- **Với ngưỡng lấy được từ val, độ tin cậy không cho biết mô hình đang sai.** Mờ sigma 2 làm độ nhạy giảm từ 79 % còn 55 %, nhưng độ tin cậy giảm quá ít để báo (|logit| trung vị 3,4 còn 2,9).
- **Nó có thể báo khi chỉ bệnh nhân đổi, ảnh không lỗi.** Ô 97 % chỉ dựa trên 3 bệnh nhân, nên chưa tách được "tỉ lệ bệnh đổi" khỏi "ít bệnh nhân, ảnh
  giống nhau", và ROP-VL không lặp lại điều này. Đây không phải sự cố ảnh nên không tính vào luật ở trên.
- **QC đang dùng cũng có nhược điểm đó:** ở ROP-VL, chỉ còn lượt khám không ROP thì QC báo 100 %. Có thông báo drift không có nghĩa là máy chụp hỏng.
- **Mất màu vẫn là lỗ hổng:** mô hình có dấu hiệu kém đi mà không số đo nào báo. Muốn bắt thì nên đo thẳng màu của ảnh; việc này chưa làm.
- Mốc out-of-fold của train, vốn nhiều ảnh hơn val, không dùng được: báo nhầm 84–100 % ở cả bốn luồng, có lẽ vì độ tin cậy của năm mô hình out-of-fold khác nhau nhiều và khác mô hình đem dùng.

Giới hạn:
- Val của mỗi máy Ostrava chỉ có 10–21 bệnh nhân nên ngưỡng rộng (0,65 ở RetCam 3). Độ tin cậy vì vậy không báo nhầm, nhưng cũng kém nhạy; có thêm bệnh
  nhân để đặt ngưỡng thì nên đo lại. Val cũng đã dùng để chọn epoch, nên mốc có thể hơi lạc quan.
- Bảng kết luận trên ảnh hỏng chỉ có 3 bệnh nhân có ROP trong 20, nên độ nhạy rất bất định. Lấy mẫu lại theo bệnh nhân (khoảng 95 %), AUC giảm 0,004–0,116 khi mờ
  sigma 2 và 0,014–0,054 khi tối 50 %; khi mất màu thì từ giảm 0,070 đến tăng 0,015, tức chưa chắc có giảm.
- Luồng Phoenix ICON chỉ gồm ảnh test (11 bệnh nhân) thì riêng QC đã báo nhầm 50 % số lần: ảnh test tối hơn train (độ sáng trung vị 70 so với 85).
  Trên val và test gộp lại (mục đầu E14) là 2 %. Mốc đang xuất không theo dõi luồng này.
- Chỉ đo với DenseNet-121, chưa đo độ bất đồng giữa các mô hình.

### So PSI với KS, MMD và kiểm theo ngày

`e14_compare.py`, cùng cách phát lại, tham chiếu riêng, 5 seed. Mỗi seed hiệu chỉnh lại ngưỡng (1.000 lần phát lại trên train), đo báo nhầm
400 lần và mỗi sự cố 200 lần. KS dùng độ sáng, độ nét, bề rộng ảnh; MMD² (kernel RBF) dùng số đo QC hoặc embedding ResNet-34. "Cuối ngày"
là gom ảnh cả ngày rồi kiểm một lần bằng PSI và KS, báo ngay khi một ngày vượt ngưỡng. Nó phỏng theo luật báo một lần của `j9_drift.py`,
không phải chính job đó: J9 so với train của mọi nguồn, dùng sáu số đo QC cộng MMD trên embedding, và ngưỡng cố định.

```powershell
docker compose -f docker/compose.yaml exec spark python3 -m experiments.e14_compare prepare   # sau e14_online_drift prepare
docker compose -f docker/compose.yaml exec -e OPENBLAS_NUM_THREADS=1 spark python3 -m experiments.e14_compare run   # khoảng 3 phút
```

Tỉ lệ lần phát lại 1.000 ảnh không sự cố mà vẫn báo, ngưỡng hiệu chỉnh, trung vị (nhỏ nhất–lớn nhất) của 5 seed:

| Cách | RetCam 3 | Phoenix ICON | Ostrava, cả ba máy | ROP-VL |
|---|---|---|---|---|
| Trực tuyến, PSI | 0,00 (0,00–0,00) | 0,02 (0,02–0,05) | 0,06 (0,05–0,07) | 0,02 (0,01–0,04) |
| Trực tuyến, KS | 0,00 (0,00–0,00) | 0,05 (0,03–0,06) | 0,01 (0,00–0,01) | 0,20 (0,18–0,32) |
| – KS, cỡ ảnh dùng PSI hạng mục | 0,00 (0,00–0,00) | 0,03 (0,02–0,04) | 0,07 (0,02–0,08) | 0,01 (0,00–0,01) |
| Trực tuyến, MMD trên số đo QC | 0,00 (0,00–0,00) | 0,10 (0,06–0,12) | 0,00 (0,00–0,00) | 0,11 (0,09–0,13) |
| Trực tuyến, MMD trên embedding | 0,00 (0,00–0,00) | 0,02 (0,01–0,08) | 0,01 (0,00–0,01) | 0,10 (0,09–0,14) |
| Cuối ngày, 50 ảnh/ngày | 0,00 (0,00–0,00) | 0,11 (0,10–0,14) | 0,00 (0,00–0,00) | 0,03 (0,03–0,05) |
| Cuối ngày, 100 ảnh/ngày | 0,00 (0,00–0,00) | 0,06 (0,05–0,08) | 0,01 (0,00–0,01) | 0,08 (0,05–0,09) |
| – cùng chỉ số, hai lần liền | 0,00 (0,00–0,00) | 0,03 (0,02–0,06) | 0,03 (0,01–0,06) | 0,14 (0,10–0,24) |
| Cuối ngày, 200 ảnh/ngày | 0,00 (0,00–0,00) | 0,03 (0,03–0,05) | 0,04 (0,03–0,05) | 0,18 (0,15–0,20) |

Với ngưỡng quy ước (PSI 0,2; p < 0,01), mọi cách đều báo ở 98–100 % số lần bình thường trên ba luồng Ostrava. Ở ROP-VL, KS báo 65 %, MMD
trên số đo QC 41 %, MMD trên embedding 90 %, các cách còn lại 100 %.

Luồng RetCam 3 của Ostrava, tỉ lệ phát hiện trong 1.000 ảnh (trong ngoặc: thấp nhất–cao nhất theo seed) và số ảnh đến lúc báo (trung vị /
phân vị 95):

| Cách | Đổi sang Phoenix ICON | Tối 50 % | Tối 20 % | Mờ, sigma 0,5 |
|---|---|---|---|---|
| Trực tuyến, PSI | 100 %, 154 / 198 | 100 %, 201 / 251 | 96 % (91–100), 305 / 940 | 42 % (31–52) |
| Trực tuyến, KS | 100 %, 150 / 196 | 100 %, 199 / 249 | 92 % (88–98), 375 / không báo | 19 % (16–23) |
| Trực tuyến, MMD trên số đo QC | 100 %, 194 / 241 | 100 %, 195 / 242 | 98 % (96–100), 287 / 779 | 7 % (3–10) |
| Trực tuyến, MMD trên embedding | 100 %, 214 / 259 | chưa đo | chưa đo | chưa đo |
| Cuối ngày, 50 ảnh/ngày | 100 %, 26 / 48 | 100 %, 68 / 92 | 8 % (5–13) | 10 % (6–14) |
| Cuối ngày, 100 ảnh/ngày | 100 %, 50 / 96 | 100 %, 120 / 167 | 36 % (22–57) | 16 % (15–16) |
| – cùng chỉ số, hai lần liền | 100 %, 150 / 196 | 100 %, 201 / 250 | 92 % (77–99), 368 / không báo | 31 % (23–40) |
| Cuối ngày, 200 ảnh/ngày | 100 %, 104 / 193 | 100 %, 215 / 307 | 95 % (80–100), 346 / 967 | 55 % (44–68), 906 / không báo |

Đổi sang Forus Neo và mờ sigma 2 cũng được mọi cách đã đo phát hiện 100 %. Luồng Phoenix ICON đổi sang RetCam 3 hoặc Forus Neo cho kết quả
tương tự: PSI 151–153 ảnh, KS 148–149, MMD 172–181. Số của PSI ở thay đổi nhẹ khác mục trên vì ngưỡng ở đây thay đổi theo seed.

- **Đổi máy: mọi cách đều phát hiện.** PSI và KS báo sớm hơn MMD khoảng 20–60 ảnh, vì xét riêng cỡ ảnh, còn MMD gộp mọi số đo.
- **Giữ PSI cho phần trực tuyến** vì chỉ cần lưu số đếm và báo nhầm thấp ở cả bốn luồng. Lợi thế trước KS ở ROP-VL đến từ việc coi cỡ ảnh
  là hạng mục, không phải từ PSI: KS dùng cùng cách đó cũng chỉ báo nhầm 1 %. Chênh lệch giữa các cách chưa chắc chắn vì mỗi luồng chỉ có
  21–393 bệnh nhân. Không cách nào tốt nhất ở mọi sự cố.
- **Gom theo ngày hay trực tuyến không quan trọng bằng luật báo.** Ở cỡ 100 ảnh, chỉ đổi từ một lần sang hai lần liền đã đưa phát hiện tối
  20 % từ 36 % lên 92 %, và độ trễ khi đổi máy từ 50 lên 150 ảnh. Báo ngay một lần thì nhanh với sự cố lớn nhưng yếu với thay đổi nhẹ, trừ
  khi mỗi lần kiểm có 200 ảnh.
- **Hiệu chỉnh trên train không bảo đảm mức 5 % với bệnh nhân mới.** Ở ROP-VL, KS (20 %), cuối ngày 200 ảnh (18 %) và MMD (10–11 %) đều vượt.
  Với KS, nguyên nhân là bề rộng ảnh phân bố khác nhau giữa train và val/test.
- Tỉ lệ phát hiện được đo trên RetCam 3, nơi mọi cách đều báo nhầm 0 %, tức ngưỡng đang chặt hơn mục tiêu 5 %. Vì vậy đây chưa phải so sánh
  độ nhạy ở cùng mức báo nhầm.

## Bỏ từng nguồn khi huấn luyện (Colab T4, 24/12/2026)

`colab/train_lodo.ipynb` huấn luyện lại bốn CNN khi bỏ hẳn một bộ dữ liệu khỏi train và val, rồi chấm ảnh train + val của bộ đó. Test không
được đọc. `leave_one_out.py` kiểm tệp (SHA256, không lẫn nguồn, không có ảnh test, nhãn trùng bản out-of-fold) và tính lại các chỉ số.

```powershell
work/envs/onnx/Scripts/python.exe -m experiments.leave_one_out work/lake 2cfb2bfdade1 5ba015e6e057 d886f56272ae d0c4822c6167
```

AUC trên nguồn mô hình chưa từng thấy (CI 95 %, bootstrap 2.000 lần theo nhóm bệnh nhân):

| Mô hình | Bỏ ROP-VL (1.381 ảnh, 473 nhóm dương) | Bỏ Ostrava (4.652 ảnh, 12 nhóm dương) | Bỏ HVDROPDB (139 ảnh, 55 dương) |
|---|---|---|---|
| DenseNet-121 | 0,943 (0,930–0,955) | 0,946 (0,851–0,972) | 0,965 (0,932–0,990) |
| Xception | 0,932 (0,918–0,945) | 0,926 (0,818–0,960) | 0,982 (0,961–0,999) |
| EfficientNet-B0 | 0,817 (0,792–0,841) | 0,903 (0,772–0,947) | 0,984 (0,964–0,998) |
| MobileNetV3-Large | 0,743 (0,712–0,774) | 0,915 (0,814–0,951) | 0,969 (0,935–0,993) |
| Trung bình bốn mô hình | 0,923 (0,908–0,937) | 0,930 (0,824–0,963) | 0,981 (0,958–0,999) |

So với mô hình có thấy nguồn đó, trên cùng ảnh train (hiệu AUC, bỏ nguồn trừ out-of-fold; tính trên các cặp ảnh cùng phần vì mỗi phần
out-of-fold do một mô hình khác chấm):

| Mô hình | ROP-VL (1.137 ảnh) | Ostrava (3.831 ảnh) | HVDROPDB (114 ảnh) |
|---|---|---|---|
| DenseNet-121 | −0,047 (−0,061 đến −0,035) | −0,010 (−0,058 đến 0,007) | −0,031 (−0,079 đến 0,002) |
| Xception | −0,058 (−0,072 đến −0,043) | −0,020 (−0,129 đến 0,014) | −0,010 (−0,038 đến 0,012) |
| EfficientNet-B0 | −0,150 (−0,179 đến −0,124) | −0,041 (−0,133 đến −0,004) | −0,005 (−0,021 đến 0,003) |
| MobileNetV3-Large | −0,214 (−0,249 đến −0,179) | −0,029 (−0,077 đến 0,001) | −0,023 (−0,059 đến 0,000) |
| Trung bình bốn mô hình | −0,067 (−0,082 đến −0,051) | −0,022 (−0,100 đến 0,004) | −0,018 (−0,049 đến 0,000) |

DenseNet-121 khi dùng ngưỡng cố định. Ngưỡng "không cần đọc" đặt ở độ nhạy 95 % trên val của các nguồn còn lại:

| Nguồn bị bỏ | Độ nhạy, ngưỡng 0,5 | Độ đặc hiệu, ngưỡng 0,5 | Độ nhạy, ngưỡng "không cần đọc" | Ảnh bỏ được |
|---|---|---|---|---|
| ROP-VL | 0,740 (0,704–0,772) | 0,964 (0,946–0,979) | 1,000 | 2,4 % |
| Ostrava | 0,801 (0,532–0,885) | 0,935 (0,910–0,956) | 0,750 (0,470–0,842) | 79,8 % |
| HVDROPDB | 0,982 (0,940–1,000) | 0,774 (0,682–0,857) | 1,000 | 5,8 % |

Đối chứng của ngưỡng, DenseNet-121 trên cùng ảnh train: cũng đặt ngưỡng 95 % trên nguồn khác, nhưng mô hình có thấy nguồn này (out-of-fold,
mỗi phần một ngưỡng):

| Nguồn được chấm | Chưa thấy nguồn: độ nhạy / bỏ được | Có thấy nguồn: độ nhạy / bỏ được |
|---|---|---|
| ROP-VL | 1,000 / 2,5 % | 0,979 / 26,5 % |
| Ostrava | 0,834 / 77,1 % | 0,816 / 78,4 % |
| HVDROPDB | 1,000 / 4,4 % | 0,978 / 50,0 % |

- **DenseNet-121 đạt AUC từ 0,943 đến 0,965 trên nguồn chưa thấy.** Ở ROP-VL, AUC giảm rõ (−0,047) so với khi có thấy nguồn đó. Ở Ostrava chưa
  đủ dữ liệu để kết luận có giảm hay không: hiệu chỉ dựa trên năm nhóm bệnh nhân dương của phần train. Ở HVDROPDB kết luận tùy cách tính: CI
  chứa 0 khi chỉ xét cặp cùng phần, không chứa 0 với AUC gộp (−0,031, −0,064 đến −0,003).
- **Bốn mô hình khác nhau nhiều khi đổi nguồn.** Trên cùng 244 ảnh val của ROP-VL, khi có thấy nguồn này AUC gần bằng nhau (0,981–0,985), còn
  khi chưa thấy là 0,947 (DenseNet-121), 0,929 (Xception), 0,754 (EfficientNet-B0), 0,715 (MobileNetV3-Large).
- **Trung bình đều bốn mô hình không hơn DenseNet-121 ở hai trong ba nguồn:** kém ở ROP-VL (−0,020, CI −0,029 đến −0,011) và Ostrava (−0,016,
  −0,035 đến −0,002), hơn ở HVDROPDB (0,016, 0,005 đến 0,031). Nó hơn rõ hai mô hình yếu ở ROP-VL và Ostrava, và không khác rõ Xception. Chưa
  thử trung bình có trọng số và stacking.
- **Ngưỡng đặt trên nguồn này không giữ được ở nguồn khác.** Đặt cho độ nhạy 95 %, khi chấm Ostrava chỉ còn 75 %. Nguyên nhân không phải do mô
  hình chưa thấy Ostrava: mô hình có thấy nguồn này cũng vậy (bảng trên). Ở ROP-VL và HVDROPDB, chưa thấy nguồn thì ngưỡng gần như không bỏ
  được ảnh nào. Muốn dùng ở nơi mới phải đặt lại ngưỡng trên dữ liệu của nơi đó.

Giới hạn:
- Bỏ một nguồn cũng làm giảm dữ liệu huấn luyện: bỏ Ostrava chỉ còn 1.251 ảnh; bỏ ROP-VL thì 956/1.001 ảnh dương còn lại là của năm nhóm
  bệnh nhân Ostrava. Hiệu AUC vì vậy không chỉ do khác nguồn. Mô hình out-of-fold huấn luyện trên khoảng 4/5 train nên bị thiệt; mức
  giảm thật có thể lớn hơn số ở đây.
- Ostrava có 12 nhóm dương, riêng một nhóm chiếm 559/1.130 ảnh dương, nên CI rộng. AUC 0,946 ở đây và 0,879 trên val là hai tập ảnh khác
  nhau; trên cùng 821 ảnh val thì chưa thấy Ostrava được 0,864, có thấy được 0,879. HVDROPDB nhỏ, không có mã bệnh nhân nên CI tính theo ảnh.
- Một seed. Kiến trúc và cấu hình đã chọn khi có đủ ba nguồn. Ảnh train và val của ba nguồn đã được dùng trong các bước trước, nên đây không
  phải tập kiểm tra mới.

## E17: thống kê chung có nhiễu (cục bộ, 24/12/2026)

`python -m experiments.e17_private_stats work/e17` (`e17_private_stats.py`, vài giây, chỉ đọc MongoDB). Ba bảng của `services/api/app/shared_stats.py`
trên 1.855 bệnh nhân của bốn đơn vị có `share_aggregate` (1.567 người biết có ROP hay không). Mỗi cấu hình 4.000 lần sinh nhiễu; nhiễu lấy bằng
numpy từ cùng phân bố với cơ chế OpenDP của API. Sai số tính trên các ô được hiện, so với số đếm thật.

Với k = 5, "ẩn nhầm" là phần ô có từ 5 người trở lên mà vẫn bị ẩn:

| Bảng | ε | Hiện từ | Ẩn nhầm | Bệnh nhân nằm trong ô được hiện | Sai số tương đối (trung vị / p90) |
|---|---|---|---|---|---|
| ROP theo tuổi thai × cân nặng | 0,1 | 57 | 36 % | 92,5 % | 7,1 % / 31,5 % |
| | 0,3 | 22 | 23 % | 98,0 % | 2,9 % / 14,0 % |
| | **0,5** | 15 | 19 % | 98,5 % | 1,8 % / 8,8 % |
| | 1,0 | 10 | 16 % | 98,9 % | 0,9 % / 5,9 % |
| Giai đoạn × máy chụp | 0,1 | 44 | 25 % | 93,1 % | 5,2 % / 34,7 % |
| | **0,3** | 18 | 0,3 % | 98,8 % | 2,5 % / 14,5 % |
| | 0,5 | 13 | 0 % | 98,9 % | 1,4 % / 7,5 % |
| Bệnh nhân theo tháng, năm 2022 | 0,2 | 25 | 56 % | 49,7 % | 13,9 % / 54,5 % |
| | 0,3 | 18 | 17 % | 86,4 % | 8,0 % / 27,8 % |
| | **0,5** | 13 | 1,4 % | 99,0 % | 5,6 % / 19,2 % |

- **ε mặc định (in đậm).** Bảng theo tháng dự định dùng 0,2 nhưng mất hơn nửa số ô, nên nâng lên 0,5. Hai bảng kia giữ 0,5 và 0,3. ε được
  chọn sau khi xem số thật nên bản thân lựa chọn này không nằm trong phần được bảo vệ.
- **Xu hướng chính giữ nguyên:** tỉ lệ ROP giảm theo tuổi thai (85 %, 69 %, 28 % ở các nhóm <28, 28–31, 32–36 tuần) còn đúng thứ tự trong
  99,7 % số lần ở ε = 0,1 và mọi lần từ ε = 0,2.
- **Tỉ lệ ROP** trong ô được hiện lệch 1,0 điểm phần trăm (trung vị), 5,1 (p90) ở ε = 0,5; ở ε = 0,1 là 3,7 và 15,2.
- **k lớn hơn** ẩn thêm ô: ở ε = 0,5, k = 10 và 20, bảng theo tháng chỉ còn 89,7 % và 23,8 % bệnh nhân nằm trong ô được hiện. Ô thật dưới k
  người lọt ra trong tối đa 0,9 % số lần.
- **Ngân sách 2,0 mỗi tháng** đủ hỏi mỗi bảng không theo năm một lần và hai năm của bảng theo tháng (0,5 + 0,3 + 2 × 0,5 = 1,8), hoặc bốn năm.

Tấn công trên một ô, khi kẻ tấn công biết mọi người khác trong ô và chỉ đoán một người có mặt hay không (đoán bừa đúng 50 %). Khi có nhiều
câu trả lời, dùng phép đoán tốt nhất là tỉ số hợp lý, không chỉ lấy trung bình:

| ε | Một bản công bố | Giới hạn lý thuyết | 100 lần hỏi, nếu mỗi lần nhiễu mới | 12 bản của 12 tháng |
|---|---|---|---|---|
| 0,1 | 52,3 % | 52,5 % | 68,5 % | 56,8 % |
| 0,3 | 57,7 % | 57,4 % | 93,2 % | 69,1 % |
| 0,5 | 62,2 % | 62,2 % | 99,5 % | 80,5 % |
| 1,0 | 73,0 % | 73,1 % | 100 % | 95,2 % |

- **Trung bình hóa:** nếu mỗi lần hỏi sinh nhiễu mới thì 100 lần là gần như lộ. Hệ thống dùng chung một bản mỗi tháng nên hỏi lại một
  bảng bao nhiêu lần, hay bao nhiêu người cùng hỏi, vẫn chỉ được cột "Một bản công bố".
- **Gộp các bảng thì lộ nhiều hơn:** một người nằm trong cả ba bảng. Nếu mọi bảng và mọi năm đều được hỏi, tổng ε của một bệnh nhân mỗi tháng là
  1,3 (trung vị) và tối đa 2,3, tức kẻ tấn công đoán đúng tối đa 78,6 % và 90,9 %. Danh sách đơn vị đổi trong tháng thì tính thêm một lần như vậy.
- **Còn lộ dần theo thời gian:** mỗi tháng là một bản mới của cùng dữ liệu; sau 12 tháng, riêng một bảng ở ε = 0,5 đã cho đoán đúng 80,5 %.
  Đây là giới hạn lớn nhất: nên công bố thưa hơn nếu dữ liệu ít đổi.
- **Không giấu quy mô đơn vị:** khi một đơn vị rút khỏi danh sách trong tháng, hiệu hai bản cho số người của đơn vị đó trong một ô với sai số
  khoảng 4 người (ε = 0,5). Cơ chế bảo vệ từng bệnh nhân, không bảo vệ cả đơn vị.
  Ngay trong một bản cũng vậy: các năm 2005–2015 chỉ ROP-VL có ca, và tên máy chụp thường chỉ ra đơn vị.

Giới hạn: ngày khám của phần lớn dữ liệu là giả lập nên bảng theo tháng chỉ thử cơ chế. Tỉ lệ ROP phản ánh cách chọn ca của từng bộ dữ liệu
công khai, không phải tỉ lệ mắc. Chưa chạy qua Athena.

## E16: tìm ca tương tự (cục bộ, 24/12/2026)

`e16_similar.py`, trên 10.820 ảnh dùng được có vector ResNet-34 (ImageNet, đóng băng, 512 chiều). Chưa có Atlas Vector Search nên chưa có recall và độ
trễ của Atlas. Phần dùng vector để tìm ảnh trùng đã đo ở E2: vector không thay được pHash và mạch máu.

```powershell
python -m experiments.e16_similar labels      # nhãn của ảnh lân cận, khoảng 1 phút; cần MongoDB đã có image_vectors
python -m experiments.e16_similar coverage    # kiểm khoảng 95 %, 2–3 phút
python -m experiments.e16_similar approx      # recall@10 của tìm gần đúng, 40 giây; cần faiss-cpu (đã chạy với 1.16.1)
$env:OPENBLAS_NUM_THREADS = "1"; python -m experiments.e16_similar latency   # khoảng 90 giây; không chạy việc khác cùng lúc
```

**Ảnh lân cận có cùng nhãn ROP không.** Tìm như API (cùng đơn vị, khác bệnh nhân, 10 ảnh), bỏ thêm ảnh cùng nhóm trùng; ảnh lân cận không có nhãn thì
không tính vào tỉ lệ. Mức nền là lấy ngẫu nhiên ảnh có nhãn của bệnh nhân khác. Trung bình theo bệnh nhân; ± là nửa khoảng 95 %; p là phép xáo nhãn
giữa bệnh nhân (999 lần, một phía).

| Đơn vị | Ảnh hỏi | Ảnh / bệnh nhân | Cùng nhãn | Nền | Hơn nền (điểm %) | p |
|---|---|---|---|---|---|---|
| Ostrava | có ROP | 1.305 / 18 | 30 % | 23 % | 7 ± 18 | 0,010 |
| | không ROP | 4.159 / 175 | 85 % | 76 % | 9 ± 12 | 0,001 |
| Shenzhen | có ROP | 511 / 283 | 91 % | 68 % | 23 ± 4 | 0,001 |
| | không ROP | 236 / 130 | 60 % | 31 % | 29 ± 7 | 0,001 |
| ROP-VL | có ROP | 1.050 / 617 | 79 % | 63 % | 16 ± 3 | 0,001 |
| | không ROP | 623 / 381 | 58 % | 37 % | 21 ± 4 | 0,001 |

Chỉ Ostrava ghi máy chụp. So với lấy ngẫu nhiên trong ảnh cùng máy với ảnh lân cận, Ostrava hơn 8 ± 18 điểm (có ROP) và 10 ± 12 điểm (không ROP).

Luật: nhãn lân cận đáng để tham khảo nếu ở cả ba đơn vị, cả hai loại ảnh hỏi đều hơn mức nền ít nhất 10 điểm và cận dưới trên 0. **Không đạt**, vì
Ostrava.

- **Danh sách dùng để xem ảnh giống, không dùng để đoán nhãn.** Ở Ostrava, trung bình cứ 10 ảnh lân cận có nhãn của một ảnh có ROP thì 7 ảnh không ROP.
- Shenzhen và ROP-VL hơn mức nền rõ, nhưng hai bộ này không ghi máy chụp nên chưa loại được khả năng mức hơn đó đến từ máy hay cách thu ảnh.
- Ostrava: phép xáo nhãn cho thấy có liên hệ, nhưng không ước lượng chắc được lớn hay nhỏ. Chỉ có 18 bệnh nhân có ROP và một người chiếm 470 trong 1.305
  ảnh.
- Ở Ostrava, trên 99 % ảnh lân cận cùng máy với ảnh hỏi (nền 34–35 %). Mỗi máy ở đây cũng có một cỡ ảnh riêng, nên chưa biết vector phân biệt máy hay
  khung hình.

**Tìm gần đúng so với tính chính xác.** recall@10 của danh sách cuối cùng, sau khi bỏ ảnh cùng bệnh nhân như API; 300 ảnh hỏi mỗi đơn vị, năm đơn vị.
Danh sách chuẩn trùng với hàm API đang chạy ở 100/100 lượt đối chiếu. HNSW dùng M = 16, efConstruction = 100 và số ứng viên như truy vấn gửi Atlas; đây là
phép thử thay thế, không phải kết quả của Atlas. Thời gian đo ở Ostrava, đơn vị lớn nhất, và chỉ gồm bước tìm.

| Cách tìm | recall@10, đơn vị thấp nhất–cao nhất | Lượt thiếu ít nhất một ảnh, đơn vị nhiều nhất | p50 / p95 ở 1× (ms) | p50 / p95 ở 10× (ms) |
|---|---|---|---|---|
| Ma trận nạp sẵn (numpy) | 1 | 0 | 1,5 / 2,9 | 13,9 / 19,5 |
| FAISS Flat | 1 | 0 | 1,9 / 4,1 | 15,9 / 19,8 |
| FAISS HNSW, ứng viên như truy vấn Atlas | 1,000 | 0,3 % | 3,0 / 40,1 | 3,4 / 37,2 |
| FAISS HNSW, ứng viên bằng số kết quả | 0,991–1,000 | 4 % | 0,4 / 1,5 | 0,4 / 1,6 |
| FAISS IVF, dò 32 cụm | 0,992–0,999 | 3 % | 0,6 / 1,6 | 1,8 / 2,8 |
| FAISS IVF, dò 8 cụm | 0,938–0,953 | 33 % | 0,3 / 0,9 | 0,7 / 1,1 |

Cả lượt tìm của API ở Ostrava, gồm mọi truy vấn MongoDB (120 lượt):

| Cách | p50 / p95 (ms) |
|---|---|
| Đang dùng: đọc vector từ MongoDB rồi tính | 175 / 230 |
| Vector nạp sẵn, tính chính xác | 14 / 23 |

- **Ở cỡ hiện tại, với MongoDB cùng máy, không cần tìm gần đúng.** Cách đang dùng có p95 0,23 s ở đơn vị lớn nhất (tiêu chí O16 là dưới 1 s).
- Thời gian của cách đang dùng chủ yếu là đọc vector nên tăng theo số ảnh. Nếu tăng đều thì ở 10× sẽ khoảng 2 giây, vượt tiêu chí (suy ra, chưa đo).
- **Phương án dự phòng: nạp sẵn tệp vector rồi tính chính xác.** Tệp 21 MB, danh sách trùng cách đang dùng ở 60/60 ảnh hỏi. Ở 10× (211 MB), bước tìm vẫn
  dưới 25 ms. Khi đó phải cập nhật tệp mỗi khi có ảnh mới, và vẫn đối chiếu lại với `images` như hiện nay.
- Ở 10×, HNSW và IVF có trung vị thấp hơn, nhưng chỉ bớt hơn chục mili giây mà có thể sót ảnh. HNSW đạt ngưỡng recall 0,95 ở mọi đơn vị; IVF dò 8 cụm thì không.

Giới hạn:
- HNSW dễ đạt recall cao ở cỡ này: số ứng viên trung vị khoảng 1.000 trên 10.820 vector. Bộ lọc theo đơn vị của FAISS cũng không giống cách lọc của Atlas.
- Thời gian đo trên một máy, một luồng, MongoDB cùng máy. Với Atlas M0, mỗi lượt ở Ostrava phải kéo khoảng 12 MB vector qua mạng nên có thể chậm hơn
  nhiều; chưa đo. Chưa đo trên Lambda.
- Bản 10× là vector gốc cộng nhiễu nhỏ, chỉ dùng đo thời gian.
- Khoảng 95 % tính bằng cách bỏ lần lượt từng nhóm bệnh nhân (20 nhóm, trung bình 10 cách chia). Cách tính đầu tiên chỉ lấy mẫu lại bệnh nhân hỏi, cho
  khoảng quá hẹp, nên đã thay sau khi thấy kết quả; theo cả hai cách, Ostrava đều không đạt luật. Xáo nhãn 120 lần (2 cách chia) thì khoảng mới chứa 0 ở
  94–100 % số lần. Phép kiểm này chỉ nói về trường hợp không có liên hệ, không chứng minh độ rộng ±18 ở Ostrava là đúng.
- Nhãn ROP có hay không là nhãn thống nhất từ các bộ dữ liệu, mỗi bộ gán theo cách riêng. HVDROPDB không có mã bệnh nhân và FARFUM không có nhãn ROP nên
  không vào bảng đầu.

## E12: cache Redis (cục bộ, 25/12/2026)

`e12_cache.py`: API thật chạy bằng uvicorn, gọi qua HTTP, trên bản sao `rop_e12` và Redis DB 11 (cả hai tự xóa khi xong). Một đơn vị, ROP-VL.

```powershell
python -m experiments.e12_cache latency    # khoảng 1 phút mỗi phần
python -m experiments.e12_cache session
python -m experiments.e12_cache revoke
python -m experiments.e12_cache down
```

Độ trễ p50 / p95 (ms) và số lệnh MongoDB cho mỗi yêu cầu. "Trượt" là trượt key dữ liệu; quyền và mô hình đang dùng vẫn nằm trong cache:

| Route | Có cache | Trượt | Không cache | 10 người cùng lúc: có / không cache (p50) | Lệnh MongoDB: có / trượt / không |
|---|---|---|---|---|---|
| Trạng thái job | 3,4 / 4,5 | 5,2 / 7,1 | 5,0 / 6,9 | 16,5 / 22,9 | 0 / 1 / 3 |
| Dự đoán của ảnh | 5,1 / 7,0 | 6,9 / 9,0 | 6,8 / 9,0 | 22,7 / 30,9 | 1 / 2 / 5 |
| Danh sách ca | 4,0 / 5,4 | 8,3 / 11,0 | 7,1 / 9,1 | 20,1 / 29,5 | 0 / 1 / 3 |
| Dashboard | 3,3 / 5,0 | 20,1 / 26,6 | 20,2 / 24,2 | 16,0 / 56,9 | 0 / 4 / 6 |

- **Cache đáng nhất ở dashboard** (nhanh hơn 6 lần). Ba route kia chỉ nhanh hơn 1,3–1,8 lần vì truy vấn đã có index và MongoDB nằm cùng máy.
- **Lợi ích chính là bớt việc cho MongoDB.** Mười phiên giả lập trong 30 giây (hỏi trạng thái job mỗi 2 giây, mở một ảnh mỗi giây, danh sách ca và dashboard mỗi
  10 giây), 476 yêu cầu: 356 lệnh MongoDB khi có cache, 2.046 khi không, tức ít hơn 5,7 lần. Tỉ lệ trúng: quyền 99 %, danh sách ca 95 %, job 94 %, dự đoán 90 %,
  dashboard 83 %. Các tỉ lệ này phụ thuộc cách dùng giả định.
- **Số lệnh Redis cao hơn dự tính:** 4–5 lệnh cho mỗi yêu cầu, thiết kế ước tính 2. Bản đầu còn cao hơn, 6–7, vì bộ đếm tần suất gói trong `MULTI`/`EXEC` không cần thiết;
  đã bỏ. Nếu hạn mức 500 nghìn lệnh mỗi tháng tính từng lệnh thì đủ khoảng 100–125 nghìn yêu cầu, không phải 200 nghìn.
- **Thu hồi quyền:** 40 lần đổi quyền, bốn luồng hỏi liên tục, cache quyền bị xóa liên tục để ép nạp lại đúng lúc đổi. Trong 1.007 câu hỏi gửi sau khi lệnh đổi quyền trả lời,
  không câu nào còn vào được bằng token cũ. Lệnh đổi quyền mất 38 ms (p50). Đối chứng không xóa key: 1.438/1.438 câu vẫn vào được, nên phép đo có phát hiện được lỗi.
- **Redis bị ngắt hoặc treo trong 8 giây:** không yêu cầu nào lỗi (955 và 951 yêu cầu). Mỗi lần API thử lại Redis thì một yêu cầu mất tới 225–239 ms, các yêu cầu khác chỉ chậm
  bằng khi không có cache. API thử lại sau mỗi 5 giây, nên dùng lại cache trong vòng khoảng 5 giây sau khi Redis chạy lại.

Phép đo tìm ra một việc thừa đã sửa: khi không có Redis, API vẫn đọc quyền lần thứ hai để canh cache (5 lệnh MongoDB cho mỗi lần hỏi trạng thái job, nay còn 3).

Giới hạn: MongoDB, Redis và API cùng một máy, không có độ trễ mạng tới Atlas và Upstash. Độ trễ tuyệt đối đổi tới 1,5 lần giữa các lần chạy khi máy bận, chỉ nên so các cột với nhau.
Phần phiên giả lập chạy một lần mỗi cấu hình. Thu hồi quyền chỉ đo với một tiến trình API và Redis đang chạy; nếu Redis lỗi đúng lúc đổi quyền, tiến trình khác có thể còn cho xem
theo quyền cũ tối đa 15 phút.

## E18: khóa phân tán (cục bộ, 25/12/2026)

`e18_locks.py`, trên database nháp `rop_e18` và Redis DB 12. Tách hai yếu tố: khóa (không, lease trong MongoDB, Redis) và cách ghi (kiểm rồi ghi, hay ghi có điều kiện trong MongoDB).

```powershell
python -m experiments.e18_locks burst      # khoảng 1 phút mỗi phần
python -m experiments.e18_locks stall
python -m experiments.e18_locks outage
python -m experiments.e18_locks latency
```

200 yêu cầu cùng lúc, 5 đợt (10 và 50 yêu cầu cho cùng kết luận). "Làm" là số lần làm việc nặng, trung vị:

| Tình huống | Không khóa, kiểm rồi ghi | Không khóa, ghi có điều kiện | Lease MongoDB | Khóa Redis |
|---|---|---|---|---|
| Job đồng bộ J1 | làm 129, **sai 5/5 đợt** (dữ liệu ghi lặp) | làm 132, đúng | làm 1, đúng | làm 1, đúng |
| Kích hoạt mô hình | 67 lần được nhận, **sai 5/5** | 1 lần được nhận | 1 | 1 |
| Ngân sách ε (đủ cho 4 câu) | 200 câu được trả lời, **sai 5/5** | đúng 4 câu | 1 câu, còn lại phải hỏi lại | như lease |
| Nạp lại cache dashboard | chạy truy vấn 200 lần | – | 1 lần | 1 lần |
| Phiên phát lại | 200 phiên chồng nhau, **sai 5/5** | – | 1 phiên | 1 phiên |

Tiêm lỗi, mỗi ô 10 lần. Kịch bản ép đúng thứ tự xấu nhất, nên kết quả cho biết có chặn được không, không phải xác suất xảy ra:

| Lỗi | Kiểm rồi ghi, dù có khóa | Ghi có điều kiện |
|---|---|---|
| Người giữ khóa treo quá TTL, người mới đã làm xong | sai 10/10 ở cả ba tình huống | 0/10 |
| Người giữ khóa tỉnh lại và ghi trước khi người mới ghi | sai 10/10 ở cả ba | 0/10; riêng job **chỉ so fencing token thì vẫn sai 10/10** |
| Redis bị ngắt khi có 11 yêu cầu cùng lúc | sai 10/10 | 0/10 |

| Lấy khóa, p50 / p95 (ms) | 1 luồng | 10 luồng |
|---|---|---|
| Lease MongoDB | 3,0 / 4,0 | 5,4 / 8,3 |
| Khóa Redis | 0,6 / 0,8 | 1,5 / 2,7 |

- **Tính đúng đến từ ghi có điều kiện, không đến từ khóa.** Không khóa mà ghi có điều kiện thì không sai lần nào; có khóa mà kiểm rồi ghi thì sai ngay khi khóa hết hạn hoặc Redis mất.
- **Khóa chỉ để khỏi làm thừa,** và ở việc này lease MongoDB làm tốt như Redis. Redis hơn ở chỗ lấy khóa nhanh khoảng 5 lần trên máy này và không tốn thao tác MongoDB (lease tốn 2). Hai bên
  không bền như nhau: lease được ghi xuống đĩa trước khi trả lời.
- **Khóa ngân sách ε làm người dùng phải hỏi lại:** gửi song song thì chỉ một câu được nhận dù ngân sách đủ bốn.

Ba lỗi tìm ra và đã sửa trong `services/api/app`:

1. Chỉ so fencing token lớn hơn thì chưa đủ: người giữ khóa cũ ghi trước khi người mới ghi thì cả hai đều được nhận. `fenced_update` nay nhận thêm `read_fence`, số đã đọc trước khi làm.
2. Redis mất dữ liệu thì bộ đếm fencing chạy lại từ 1, và mọi lần chạy bị từ chối cho tới khi vượt số cũ (sau 50 lần chạy thì bị từ chối 50 lần). `Lock.acquire(last_fence)` đếm tiếp từ số trong MongoDB.
3. `get_or_fill` không đọc lại cache sau khi lấy được khóa, nên yêu cầu tới trễ có lúc chạy lại truy vấn (2 lần thay vì 1, ở 200 yêu cầu).

Giới hạn: 200 luồng trong một tiến trình, không phải 200 Lambda. `fenced_update` chưa có job nào gọi: J1 vẫn chưa có khóa. Ở mô hình và ngân sách ε, lúc treo nằm trước cả lệnh ghi có điều kiện; bằng
chứng về ghi chen nhau lấy từ phần bắn đồng thời và phần Redis bị ngắt. Chưa đo số byte Athena quét. Cần đo lại trên Atlas, Upstash và Lambda.

## E1: thu nhận ảnh trên AWS (26/12/2026)

`experiments/e1_ingest.py` đọc nhật ký của hàm `rop-ingest`, giờ S3 ghi object và `updated_at` trong MongoDB Atlas; chỉ đọc. Hàm 1 GB, tối đa 5 lần gọi song song, mỗi lần tối đa 10 tin.

```powershell
python -m experiments.e1_ingest --bucket <bucket> --mongo-host <cụm Atlas> --since 2026-12-26T01:40:00Z
```

Nạp toàn bộ 5 nguồn: 11.141 tệp ảnh của 10.958 ảnh khác nhau. Số dưới đây lấy từ 7 đợt, mỗi đợt 1.500 ảnh gửi trong khoảng 15 giây.

| Chỉ số | Trung vị của 7 đợt | Khoảng |
|---|---|---|
| Thông lượng (ảnh/phút) | 893 (IQR 854–911) | 824–994 |
| Xong một nửa đợt (giây từ lúc hàm bắt đầu chạy) | 42,9 | 32,3–46,4 |
| Xong 95% đợt (giây) | 92,9 | 79,6–96,8 |
| Độ trễ S3 → MongoDB, riêng Ostrava, p50 (giây) | 14,8 | 10,8–17,5 |
| Độ trễ S3 → MongoDB, riêng Ostrava, p95 (giây) | 41,1 | 29,9–49,7 |
| Số hàm chạy cùng lúc, trung bình | 2,7 | 2,4–2,9 |
| Thời gian xử lý một ảnh trong hàm (ms) | 182 | 147–187 |

- **Không có lỗi:** 0 tin lỗi trên 11.141, hàng đợi lỗi rỗng.
- **Không trùng:** số bản ghi giữ nguyên 10.958. So với bản sao lưu trước khi nạp, chỉ `s3.bronze`, `s3.thumb` và `updated_at` đổi. Đọc thử 150 ảnh: điểm ảnh giống gốc và không còn EXIF.
- **Chưa xác định được nút thắt.** Cả 7 đợt đều có lúc chạm giới hạn 5 hàm, nhưng trung bình chỉ 2,7 hàm bận, nên chưa thể nói tăng giới hạn này thì nhanh hơn.
- **Tải lần lượt 20 ảnh, không có hàng chờ:** trung vị vẫn 11,8 giây, lâu nhất 21,0 giây. Hàng đợi được cấu hình gom tin tối đa 5 giây trước khi gọi hàm; phần còn lại chưa tách riêng để đo.

Giới hạn: độ trễ chỉ tính trên ảnh Ostrava (khoảng 800 ảnh mỗi đợt), vì bốn nguồn kia được nạp bằng tin gửi thẳng vào hàng đợi, không ghi lại object; không suy số này ra cho khoảng 700 ảnh còn lại của mỗi đợt, vốn được gửi sau. Hàm lấy `updated_at` ngay trước khi ghi ảnh và ghi MongoDB, nên độ trễ chưa gồm các bước ghi đó. Giờ của S3 làm tròn đến giây. Mọi ảnh đều đã có bản ghi từ trước nên đây là thời gian cập nhật, chưa phải chèn mới. Các đợt chạy nối tiếp trong một buổi. Chưa đo đồng bộ MongoDB → Iceberg trên AWS và số thao tác đỉnh trên Atlas.

## E7: suy luận trên Lambda (26/12/2026)

`experiments/e7_lambda.py` gọi thẳng hàm `rop-inference` (3.008 MB, x86, FP32) trên ảnh val rồi đọc thời gian Lambda tự báo. Không đi qua hàng đợi, không ghi dự đoán hay job. Mỗi lần gọi đều so xác suất với kết quả ONNX đã đo; lệch lớn nhất dưới 1e-15.

```powershell
python -m experiments.e7_lambda cold work/lake        # hàm phải nghỉ một lúc trước đó
python -m experiments.e7_lambda warm work/lake
python -m experiments.e7_lambda load work/lake 1000
python -m experiments.e7_lambda report
```

| Cách gọi | Số ảnh | p50 (ms) | p95 (ms) | Ảnh/phút | USD/1.000 ảnh |
|---|---|---|---|---|---|
| DenseNet-121, lần lượt | 100 | 552 | 1.031 | | 0,029 |
| DenseNet-121, 3 lời gọi cùng lúc | 100 | 610 | 1.076 | 211 | 0,032 |
| DenseNet-121, 3 lời gọi cùng lúc | 1.000 | 599 | 768 | 231 | 0,029 |
| Cả bốn mô hình, lần lượt | 30 | 1.184 | 1.682 | | 0,060 |

- **Khởi động nguội:** 5 lần, tổng thời gian khởi động và chạy từ 2,1 đến 4,3 giây, trung vị 2,3 giây. Lần gọi đầu tiên ngay sau khi deploy lâu hơn nhiều: 15,3 giây, đọc một lần từ nhật ký Lambda, không phải do script này đo.
- **Mô hình chiếm khoảng một nửa thời gian:** 306 ms trên 599 ms. Phần còn lại là tiền xử lý (168 ms), đọc ảnh từ S3 (58 ms) và đo chất lượng (22 ms).
- **Ảnh chậm nhất đều là ảnh HVDROPDB:** trong 1.000 ảnh có 12 ảnh trên 0,9 giây, và cả 12 thuộc bộ này (trên 25 ảnh của bộ). Chúng chậm ở bước tiền xử lý (501 ms so với 168 ms) và đo chất lượng (122 ms so với 22 ms). Mẫu 100 ảnh có p95 cao hơn vì chứa 25% ảnh HVDROPDB, trong khi mẫu 1.000 ảnh chỉ có 2,5%.
- **INT8 chưa dùng được:** với hai cấu hình nén đã thử, không bản nào của bốn mô hình đạt tiêu chí AUC, nên không đo trên Lambda. Xception trượt sát ngưỡng: cận dưới −0,0106 và −0,0110, tiêu chí là trên −0,01. Bản nén tĩnh của DenseNet-121 cho mọi ảnh cùng một điểm (AUC 0,5).
- **So với GPU, chỉ theo bảng giá:** một endpoint SageMaker `ml.g4dn.xlarge` giá 0,8106 USD/giờ, tính cả lúc không có ảnh, khoảng 592 USD nếu bật cả tháng. Số tiền một giờ đó trả được khoảng 27.600 ảnh trên Lambda. Dưới mức này thì Lambda rẻ hơn. Lần đo này mới đạt khoảng 13.900 ảnh/giờ với 3 lời gọi cùng lúc, nên chưa kiểm được Lambda có chạy tới mức đó hay không.

Giới hạn: chi phí chỉ gồm thời gian chạy và lời gọi Lambda theo giá niêm yết, chưa có SQS, S3, MongoDB và chưa trừ hạn mức miễn phí; các lần chạy trong bảng không có lần khởi động nguội nào. Số ảnh/phút gồm cả đường mạng từ máy cá nhân tới AWS. Khởi động nguội mới có 5 mẫu, lấy trong một đợt. Chưa đo tốc độ trên GPU và PyTorch CPU. Độ trễ người dùng thấy, qua hàng đợi và cơ sở dữ liệu, thuộc E13.

## E8: tiêm lỗi (26/12/2026)

Đo trên máy với dữ liệu tổng hợp và database nháp. Tiến trình bị giết thật, chạy lại, rồi so trạng thái cuối với lần chạy không lỗi: document, bản trùng, tệp thiếu hoặc thừa (phần Spark so ảnh và phiên bản của từng dòng).

```powershell
python -m experiments.e8_faults lambda
python -m experiments.e8_faults images
python -m experiments.e8_faults colab
docker compose -f docker/compose.yaml run --rm --no-deps spark python3 -m experiments.e8_spark
```

| Lỗi | Số lần thử | Mất hoặc trùng dữ liệu sau khi chạy lại |
|---|---|---|
| Hàm nạp ảnh chết ở từng lệnh ghi (11 điểm) | 44 | 0 |
| Hàm dự đoán chết ở từng lệnh ghi (11 điểm) | 44 | 0 |
| Hàm Grad-CAM chết ở từng lệnh ghi (4 điểm) | 16 | 0 |
| Job Spark J1 bị giết (3 điểm) | 9 | 0 |
| Phiên huấn luyện bị giết, mỗi phiên 3 lần | 12 | 0; trọng số trùng từng byte với chạy liền |
| Ảnh hỏng đi cùng ảnh tốt trong một lô | 240 lô | ảnh tốt được nạp đủ 240/240 |

- **Hàm Lambda:** mỗi điểm được thử chết ngay trước và ngay sau lệnh ghi. Trong 104 lần thử, 52 lần định giết một lần và 52 lần định giết hai lần liên tiếp. Chỉ 29 trong 52 lần sau chết đủ hai, vì lần giao sau có thể ghi ít hơn nên không tới điểm đó nữa. Giao lại tin lần nữa cũng không đổi gì. Chết đủ ba lần thì tin vào DLQ, lượt dọn đóng job với lý do `timed_out`, và chạy lại từ DLQ thì job có đủ kết quả.
- **Bộ đếm trực tiếp có thể thiếu.** Hàm chết sau khi ghi kết quả vào job nhưng trước khi cộng bộ đếm trong Redis thì trang theo dõi thiếu ảnh đó: 28 trên 44 lần thử, trong đó 26 lần thiếu một ảnh và 2 lần chết hai lần nên thiếu hai ảnh. Không lần nào đếm thừa. Số chính xác vẫn ở MongoDB.
- **Iceberg so với ghi Parquet thẳng:** cùng khoảng đọc, cùng ba giai đoạn bị giết, mỗi ô 3 lần và cả 3 lần cho cùng kết quả.

| Cách ghi | Lúc bị giết | Người đọc thấy ngay sau đó | Dòng trùng sau khi chạy lại |
|---|---|---|---|
| J1, MERGE vào Iceberg | tệp dữ liệu đầu tiên vừa xuất hiện | bản cũ nguyên vẹn | 0 |
| J1, MERGE vào Iceberg | đang commit | bản cũ nguyên vẹn | 0 |
| J1, MERGE vào Iceberg | đã commit, chưa ghi watermark | bản mới đầy đủ | 0 |
| Nối thêm Parquet | tệp dữ liệu đầu tiên vừa xuất hiện | bản cũ nguyên vẹn | 0 |
| Nối thêm Parquet | đang commit | mới có 62–63 trên 1.000 dòng | 1.000 |
| Nối thêm Parquet | đã commit, chưa ghi watermark | bản mới đầy đủ | 1.000 |

  Với Parquet, commit là dời từng tệp ra thư mục bảng. Job chết lúc đó để lại 15 trên 16 tệp trong `_temporary`, và job chạy sau dời luôn các tệp này vào bảng cùng với tệp của chính nó. Iceberg không trùng, nhưng job chết trước khi commit để lại 1–3 tệp dữ liệu không snapshot nào dùng. Người đọc không thấy các tệp này, chúng chỉ tốn chỗ cho tới khi dọn (`remove_orphan_files`).
- **Đầu ra Colab ghi dở:** cả bốn trạng thái (chưa có manifest, Parquet chép dở, Parquet mới với manifest cũ, chưa chạy đủ shard) đều bị J1 từ chối kèm lý do.
- **Ảnh hỏng:** tệp rỗng, trang HTML và tệp cụt bị từ chối ở cả JPEG, PNG, TIFF. PNG bị đổi bit cũng bị từ chối nhờ mã kiểm trong tệp. **JPEG và TIFF bị đổi bit hay mất một khối ở giữa vẫn được nhận**, vì hai định dạng này không có mã kiểm. Ảnh gửi từ trang web tránh được trường hợp này khi hỏng trên đường truyền, vì trình duyệt gửi kèm SHA-256 để S3 đối chiếu. Ảnh chép thẳng vào `landing/` hoặc đã hỏng từ nguồn thì chưa phát hiện được.

Giới hạn: SQS và S3 là bản thay thế trên máy, chưa giết hàm thật trên AWS và chưa thử hai lần giao chạy song song. Chưa phủ phần ghi thống kê drift (đang tắt) và nhánh hàm báo lỗi `internal_error` ở lần giao cuối. J1 thử với 3.000 document trên một máy, mỗi điểm 3 lần, warehouse là thư mục chứ không phải Glue Catalog. TIFF chỉ thử loại không nén. Phần huấn luyện dùng mạng nhỏ trên CPU và checkpoint ghi vào đĩa, không phải Google Drive. Chưa thử MongoDB hay Redis ngắt giữa chừng (E18 có phần Redis).

## E11: ảnh hưởng của sửa dữ liệu lên chỉ số mô hình (26/12/2026)

Cùng một mô hình, cùng cấu hình, chỉ khác bộ ảnh và cách chia tập. Mô hình là bộ phân loại trên embedding ResNet-34 (ImageNet, không tinh chỉnh): hồi quy logistic, và 5-NN làm ví dụ về mô hình dễ nhớ ảnh đã thấy. AUC chấm chéo 5 phần, lặp 5 lần. Shenzhen (703 ảnh) không nằm trong phiên bản nào, dùng làm thước đo chung.

```powershell
docker compose -f docker/compose.yaml run --rm --no-deps spark python3 -m experiments.e11_repair export
python -m experiments.e11_repair
```

| Phiên bản dữ liệu | Số tệp | Ảnh test có ảnh cùng nhóm trong train | Logistic: AUC báo cáo | Logistic: Shenzhen | 5-NN: AUC báo cáo | 5-NN: Shenzhen |
|---|---|---|---|---|---|---|
| (a) gộp thô, chia theo tệp | 7.371 | 89,3 % | 0,961 | 0,978 | 0,959 | 0,840 |
| (b) khử trùng, chia theo bệnh nhân | 7.294 | 14,4 % | 0,924 | 0,978 | 0,794 | 0,840 |
| (c) sửa đủ, chia theo nhóm | 7.260 | 0,0 % | 0,926 | 0,977 | 0,805 | 0,841 |
| (c) sửa đủ nhưng chia theo ảnh | 7.260 | 89,2 % | 0,961 | 0,977 | 0,959 | 0,841 |
| (d) như (c), bỏ 113 ảnh nghi sai nhãn khi huấn luyện | 7.260 | 0,0 % | 0,927 | 0,978 | 0,808 | 0,842 |

Hiệu AUC, CI 95 % bootstrap theo nhóm bệnh nhân (1.000 lần):

| Hiệu | Logistic | 5-NN |
|---|---|---|
| (a) − (c): tổng mức thổi phồng | +0,035 (+0,017 đến +0,049) | +0,154 (+0,085 đến +0,202) |
| chia theo ảnh − chia theo nhóm, cùng ảnh của (c) | +0,035 (+0,016 đến +0,050) | +0,154 (+0,085 đến +0,202) |
| (b) − (c): phần sửa thêm sau khi đã chia theo bệnh nhân | −0,001 (−0,006 đến +0,005) | −0,011 (−0,030 đến +0,005) |
| (d) − (c): bỏ ảnh nghi sai nhãn | +0,002 (−0,002 đến +0,004) | +0,003 (−0,000 đến +0,006) |

- **Dữ liệu chưa sửa làm AUC báo cáo cao hơn, còn mô hình không tốt hơn.** Trên Shenzhen, mô hình huấn luyện từ (a) và (c) chênh nhau dưới 0,001. Cùng là 5-NN, (a) báo 0,96 còn chia đúng chỉ được 0,81.
- **Gần như toàn bộ mức thổi phồng do chia theo ảnh.** Lấy đúng bộ ảnh đã sửa mà chia theo ảnh thì AUC cũng tăng như (a).
- **Chưa đo được tác dụng riêng của các bước sửa khác lên AUC.** Các khoảng tin cậy ở hai dòng cuối của bảng trên chứa 0. Hiệu (b) − (c) gộp nhiều việc: cách ly ảnh mâu thuẫn nhãn, gộp cặp nghi sinh đôi, giữ lại ảnh gần trùng trong cùng nhóm, và bỏ ảnh dính với Shenzhen. 50 trong 70 ảnh có ở (b) mà không có ở (c) thuộc việc cuối, chủ yếu để giữ sạch tập test ngoài chứ không phải sửa lỗi. Ở hai số đo phụ của 5-NN, khoảng tin cậy không chứa 0: (b) − (c) chỉ tính cặp cùng nguồn là −0,029 (−0,061 đến −0,003), (d) − (c) trên Shenzhen là +0,002 (+0,000 đến +0,004). Hiệu đầu chưa tính dao động do chia phần, hiệu sau có cận dưới sát 0, và cả hai nằm trong nhiều số đo phụ, nên không dùng để kết luận.
- **Mức 14,4 % của (b)** đến từ 14 nhóm mà nguồn ghi hai mã bệnh nhân (nghi sinh đôi hoặc có ảnh trùng nhau), gồm 1.178 ảnh, nhóm lớn nhất 567 ảnh. AUC của (b) không cao hơn (c), nên chưa thấy phần rò rỉ này làm tăng điểm.
- **Mức thổi phồng tùy bộ dữ liệu.** Ostrava có nhiều ảnh mỗi bệnh nhân và lệch nhiều nhất; hai bộ còn lại lệch ít:

| Nguồn | Logistic: (a) / (c) | 5-NN: (a) / (c) |
|---|---|---|
| Ostrava (171 nhóm, nhóm lớn nhất 576 ảnh) | 0,962 / 0,911 | 0,976 / 0,745 |
| ROP-VL (964 nhóm, nhiều nhất 6 ảnh) | 0,919 / 0,915 | 0,839 / 0,825 |
| HVDROPDB (không có mã bệnh nhân) | 0,942 / 0,937 | 0,883 / 0,873 |

- Đổi mức phạt L2 từ 1 đến 10.000, hiệu (a) − (c) của logistic nằm trong 0,027–0,040 (mỗi mức chạy một lần chia phần).
- AUC trên Shenzhen của logistic cao hơn AUC nội bộ. Ảnh Shenzhen dễ phân biệt hơn với mô hình này, nên chỉ so cột Shenzhen giữa các phiên bản, không so với cột nội bộ.

Giới hạn:
- Đây là mô hình trên đặc trưng cố định. CNN tinh chỉnh có thể nhớ ảnh nhiều hơn hồi quy logistic; cần GPU nên chưa đo.
- Bản "gộp thô" vẫn dùng ảnh đã qua tiền xử lý và ánh xạ nhãn chung. Ảnh hưởng của chữ in đè trên 3.426 ảnh Ostrava và của cách gộp nhãn tùy tiện chưa được tính.
- Bootstrap giữ nguyên điểm số, không huấn luyện lại. Riêng việc chia phần đã làm AUC dao động (độ lệch chuẩn giữa 5 lần): (b) 0,008 và (c) 0,006 với logistic, (b) 0,033 và (c) 0,010 với 5-NN; khoảng tin cậy chưa gồm phần này.
- Dùng chấm chéo thay cho một lần chia 70/15/15. Ảnh của tập test có tham gia, nhưng không dùng kết quả này để chọn mô hình.
- Ostrava chỉ có 17 trong 171 nhóm có ảnh dương, nên số của Ostrava phụ thuộc vào ít bệnh nhân.
- Nhánh (d) chỉ có cờ cho ảnh thuộc tập train cũ, và 60 trong 113 cờ nằm ở một nhóm. Phần lớn cờ chưa đủ căn cứ là nhãn sai (xem mục ảnh nghi sai nhãn), nên đây không phải phép đo tác dụng của việc sửa nhãn.
- 163 ảnh HVDROPDB không có mã bệnh nhân nên không biết có rò rỉ hay không.

## E5: cách lưu bảng, bản cục bộ (26/12/2026)

Cùng các dòng và cột của `bronze.images` (cột lồng được làm phẳng vì CSV không chứa được), lưu theo bảy cách rồi chạy bốn truy vấn bằng Spark. Parquet và Iceberg đều nén zstd; CSV có bản không nén và bản nén gzip. Mỗi ô là trung vị của 6 lần đo sau 2 vòng khởi động; bảy cách phải cho cùng kết quả, nếu không script dừng. Số byte không đổi qua các lần lặp, nhưng đổi khi dựng lại bảng vì thứ tự dòng khác: hai lần dựng ở cỡ 100×, Spark đọc 87 và 128 MB cho cùng câu lấy mọi cột từ Parquet.

```powershell
docker compose -f docker/compose.yaml run --rm --no-deps spark python3 -m experiments.e5_layouts
```

Mỗi ô ghi: MB cần đọc / MB Spark đọc / giây. "Cần đọc" tính từ chân tệp Parquet: các cột cần dùng ở những nhóm dòng không loại được, cộng chân tệp; CSV thì là cả tệp. "Spark đọc" là bộ đếm của Hadoop, gồm cả metadata và phần đọc dư khi mở tệp.

Cỡ thật, 10.958 dòng:

| Cách lưu | Số tệp | Dung lượng (MB) | Đếm theo nguồn và nhãn, cả bảng | Chất lượng ảnh theo máy, một nguồn | Mọi cột của một nguồn | Tìm một ảnh theo mã |
|---|---|---|---|---|---|---|
| CSV | 1 | 5,07 | 5,07 / 5,18 / 0,11 | 5,07 / 5,18 / 0,12 | 5,07 / 5,18 / 0,09 | 5,07 / 5,18 / 0,09 |
| CSV nén gzip | 1 | 0,99 | 0,99 / 0,99 / 0,12 | 0,99 / 0,99 / 0,11 | 0,99 / 0,99 / 0,10 | 0,99 / 0,99 / 0,10 |
| Parquet | 1 | 1,44 | 0,01 / 0,15 / 0,07 | 0,05 / 0,29 / 0,08 | 1,44 / 1,54 / 0,07 | 1,44 / 1,48 / 0,07 |
| Iceberg, không phân vùng | 1 | 1,44 | 0,01 / 0,16 / 0,07 | 0,05 / 0,23 / 0,09 | 1,44 / 1,55 / 0,06 | 1,44 / 1,48 / 0,06 |
| Iceberg, phân vùng theo nguồn | 5 | 1,47 | 0,03 / 0,43 / 0,08 | 0,01 / 0,09 / 0,08 | 0,05 / 0,08 / 0,05 | 1,46 / 1,53 / 0,08 |
| Như trên, ghi bằng 100 lần nối nhỏ | 499 | 5,29 | 2,28 / 7,81 / 0,60 | 0,46 / 1,61 / 0,19 | 0,62 / 1,49 / 0,31 | 4,48 / 7,74 / 1,28 |
| Như trên, sau khi gộp tệp | 5 | 1,47 | 0,03 / 0,55 / 0,11 | 0,01 / 0,21 / 0,09 | 0,05 / 0,20 / 0,06 | 1,47 / 1,65 / 0,09 |

Nhân 100, 1.095.800 dòng:

| Cách lưu | Số tệp | Dung lượng (MB) | Đếm theo nguồn và nhãn, cả bảng | Chất lượng ảnh theo máy, một nguồn | Mọi cột của một nguồn | Tìm một ảnh theo mã |
|---|---|---|---|---|---|---|
| CSV | 10 | 507 | 507 / 511 / 1,34 | 507 / 511 / 1,15 | 507 / 511 / 1,82 | 507 / 511 / 1,42 |
| CSV nén gzip | 10 | 104 | 104 / 104 / 1,72 | 104 / 104 / 1,54 | 104 / 104 / 2,29 | 104 / 104 / 1,83 |
| Parquet | 10 | 132 | 0,47 / 1,53 / 0,14 | 2,91 / 5,09 / 0,12 | 132 / 128 / 0,89 | 132 / 134 / 0,60 |
| Iceberg, không phân vùng | 10 | 132 | 0,46 / 1,51 / 0,12 | 2,91 / 4,17 / 0,11 | 132 / 134 / 0,82 | 132 / 134 / 0,45 |
| Iceberg, phân vùng theo nguồn | 5 | 127 | 0,24 / 0,82 / 0,12 | 0,16 / 0,36 / 0,08 | 3,72 / 3,78 / 0,40 | 127 / 128 / 0,52 |
| Như trên, ghi bằng 100 lần nối nhỏ | 500 | 146 | 2,58 / 41,2 / 0,57 | 1,03 / 7,51 / 0,17 | 4,88 / 5,82 / 0,64 | 145 / 151 / 1,32 |
| Như trên, sau khi gộp tệp | 5 | 127 | 0,24 / 0,94 / 0,12 | 0,16 / 0,48 / 0,08 | 3,72 / 3,90 / 0,43 | 127 / 128 / 0,52 |

- **Ở cỡ thật, cách lưu chưa làm tiền quét khác nhau.** Cả bảng chỉ 1–5,3 MB, dưới mức tính tối thiểu 10 MB mỗi truy vấn của Athena, nên theo bảng giá mọi ô đều là 50 USD cho một triệu truy vấn. Số này chưa gồm tiền yêu cầu đọc S3, vốn tăng theo số tệp phải mở và bất lợi cho bảng vụn. Về thời gian, sáu cách lưu ít tệp đều có trung vị dưới 0,15 giây.
- **Định dạng cột có lợi khi truy vấn chỉ cần vài cột.** Ở cỡ 100×, câu đếm cần 0,47 MB với Parquet, còn CSV phải đọc cả tệp: 507 MB, hoặc 104 MB nếu nén gzip.
- **Lấy mọi cột thì Parquet không tiết kiệm hơn CSV nén.** Với dữ liệu này, CSV nén gzip nhỏ hơn cả Parquet (104 so với 132 MB). Lợi ở câu này đến từ phân vùng: từ 132 xuống 3,72 MB.
- **Phân vùng theo nguồn chỉ giúp khi truy vấn lọc theo nguồn.** Tìm một ảnh theo mã gần như không giảm (127 so với 132 MB), nên việc này để cho MongoDB.
- **Iceberg không phân vùng cần đọc bằng Parquet.** Phần lợi về byte đến từ định dạng cột và phân vùng, không phải từ riêng Iceberg.
- **Tệp vụn mới là vấn đề thật ở cỡ này.** 100 lần nối nhỏ tạo 499 tệp, nặng gấp 3,6 lần. Câu đếm phải đọc 7,81 MB thay vì 0,55 MB và mất 0,60 giây thay vì 0,11 giây. Gộp tệp mất khoảng 3 giây và đưa bảng về 5 tệp.
- **Gộp tệp không dọn metadata.** Sau khi gộp, metadata vẫn 8,27 MB. Cho snapshot cũ hết hạn chỉ còn 6,56 MB, vì phần lớn là các phiên bản `metadata.json` cũ. Bật thêm `write.metadata.delete-after-commit.enabled` và chỉ giữ một phiên bản cũ thì còn 0,15 MB. Đổi lại, bảng không còn xem hay quay về các snapshot cũ được nữa.

Tiền quét ước tính cho một triệu truy vấn ở cỡ 100×, theo số MB cần đọc và giá 5 USD mỗi TB (us-east-1, vùng khác có thể khác):

| Cách lưu | Đếm cả bảng | Mọi cột của một nguồn |
|---|---|---|
| CSV | 2.536 | 2.536 |
| CSV nén gzip | 518 | 518 |
| Parquet | 50 | 662 |
| Iceberg, phân vùng theo nguồn | 50 | 50 |

50 USD là mức tối thiểu.

Giới hạn:
- Chạy bằng Spark trên đĩa của một máy, chưa phải Athena trên S3. Số byte Athena tính tiền chưa đo; tiền yêu cầu S3 chưa tính.
- Dữ liệu nhân bản chép lại các dòng thật với mã mới, nên nén tốt hơn dữ liệu thật ở cùng cỡ. Cỡ 100× chỉ để thấy xu hướng.
- "Cần đọc" chỉ tính bỏ cả cột và cả nhóm dòng. Spark còn bỏ được từng trang, nên với Parquet nó có thể đọc ít hơn (128 so với 132 MB).
- Câu tìm theo mã dùng một mã nằm giữa bảng. Mã nằm sát đầu hoặc cuối thứ tự có thể bỏ qua được nhiều tệp hơn.
- Bảng vụn mô phỏng 100 lần đồng bộ, mỗi lần có ảnh mới từ cả năm nguồn. Đồng bộ thật có thể ít tệp hơn.
- Các chênh lệch dưới 0,1 giây nằm trong dao động giữa các lần, không dùng để xếp hạng.

## E13: phát lại lượt khám trên AWS (chưa chạy)

`experiments/e13_replay.py` gửi ảnh theo lịch của `ropctl replay` qua đúng luồng thật: S3 → SQS → `rop-ingest` → MongoDB Atlas → SQS → `rop-inference`. Mới chạy thử trên máy với 60 ảnh để kiểm script, **chưa có số đo trên AWS**.

```powershell
python -m experiments.e13_replay plan
python -m experiments.e13_replay run --local --speed 20000 --minutes 1 --images 60
python -m experiments.e13_replay run --bucket <bucket> --speed 1000 --minutes 10
python -m experiments.e13_replay collect --bucket <bucket> --run <mã lần chạy>
python -m experiments.e13_replay check --bucket <bucket>
python -m experiments.e13_replay report
python -m experiments.e13_replay clean --bucket <bucket> --run <mã lần chạy>
```

Trước khi chạy trên AWS phải cho hai hàm ghi tạm sang database `rop_replay` (xem `infra/README.md`); script dừng nếu hàm còn ghi vào `rop_ops`, đang theo dõi drift, hoặc hàng đợi chưa rỗng. `MONGO_URI` là địa chỉ cụm Atlas. Mốc giờ thô được lưu khi đo xong hoặc dừng vì lỗi: hỏng ở bước đọc nhật ký hay MongoDB thì chạy `collect`, không phải đo lại. `clean` chỉ đếm; thêm `--delete` mới xóa, và chỉ xóa những gì manifest của lần chạy ghi lại, khi hàng đợi đã rỗng.

Chạy thẳng trên máy đo, không chạy trong container: cần AWS CLI và Python có thư viện của `services/api/requirements.txt` và `services/ingest/requirements.txt`, thêm `opencv-python-headless` và `onnxruntime`.

Khóa của `aws login` hết hạn sau 15 phút, nên đừng xuất khóa ra biến môi trường. Thêm vào `~/.aws/config` một hồ sơ tự làm mới rồi đặt `$env:AWS_PROFILE = "rop-do"`:

```ini
[profile rop-do]
region = ap-south-1
credential_process = aws configure export-credentials --profile default --format process
```

Kế hoạch đo, mỗi lần lấy đoạn đầu của lịch năm đơn vị, mọi ảnh đều gửi dự đoán:

| Hệ số tua | Đoạn lịch | Số lần | Ảnh mỗi lần | Phút dày nhất (ảnh) | Dự kiến, đủ số lần (USD) |
|---|---|---|---|---|---|
| 100× | 15 phút | 1 | 36 | 19 | 0,002 |
| 1.000× | 10 phút | 1 | 291 | 49 | 0,016 |
| 5.000× | 5 phút | 3 | 773 | 198 | 0,127 |
| 20.000× | 2 phút | 3 | 1.258 | 677 | 0,207 |

Hàm suy luận xử lý khoảng 231 ảnh/phút khi gọi thẳng (E7), nên 5.000× nằm sát mức này và 20.000× vượt hẳn. Tiền tính theo giá niêm yết, chưa trừ hạn mức miễn phí.

Mỗi lần chạy ghi: độ trễ từ lúc gửi tới lúc có dự đoán, số tin chờ mỗi 5 giây, thời gian xả hết sau ảnh cuối, số hàm chạy cùng lúc, ảnh thiếu, tin vào DLQ, tin còn chờ sau khi đo, và chi phí cho 1.000 ca. Độ trễ của mỗi ảnh chia ba đoạn (cộng được theo từng ảnh, không cộng được theo phân vị): từ lúc gửi tới lúc thấy ảnh trong MongoDB, yêu cầu `/predict`, và từ lúc `/predict` trả lời tới lúc có dự đoán.

Giới hạn đã biết trước khi chạy:
- Ảnh được chép sẵn lên S3 rồi sao sang `landing/` đúng giờ, nên không đo thời gian tải ảnh từ bệnh viện.
- API chạy trên máy đo, không phải trên Lambda. Đoạn `/predict` gồm cả đường mạng từ máy đo tới Atlas và SQS, nên được tách riêng.
- Máy đo hỏi MongoDB khoảng mỗi giây xem ảnh đã vào chưa, nên đoạn đầu và độ trễ cả luồng dài hơn thật ít nhất nửa giây.
- Tin bị lỗi chỉ vào DLQ sau ba lần giao, tức khoảng 18 phút (nạp ảnh) hoặc 36 phút (suy luận). Script chờ tối đa 15 phút sau ảnh cuối, nên lỗi thường hiện ở "ảnh thiếu" và "tin còn chờ" chứ chưa ở DLQ.
- Atlas M0 không cho đọc bộ đếm thao tác qua lệnh, nên số thao tác đỉnh phải xem ở trang theo dõi của Atlas. Hạn mức lệnh Redis chưa được đo.
- Độ dài hàng đợi do SQS báo chỉ gần đúng.
