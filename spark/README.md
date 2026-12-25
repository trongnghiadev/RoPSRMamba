# Spark: truy vấn MongoDB (Q1–Q10)

Đề tài §6.11. Chạy trong container `spark` của prototype (`docker/README.md`), sau khi đã nạp dump.

| Tệp | Việc |
|---|---|
| `common/mongo.py` | Đọc MongoDB (đẩy `$match/$project` xuống máy chủ), ghi ngược theo `_id`, schema tường minh |
| `queries/queries.py` | Q1–Q10, mỗi hàm trả về DataFrame |
| `queries/run_all.py` | Chạy Q1–Q10, ghi Parquet vào `work/stats/`, in thời gian |
| `queries/check_answers.py` | So kết quả với đáp án chuẩn `ref/query_answers.csv` và với MongoDB; sai là lỗi |
| `queries/write_back.py` | Ghi `dup_summary` về `images`, chỉ ghi document thay đổi |
| `jobs/bronze_local.py` | Bảng `local.bronze.raw_files` từ tệp gốc trong `data/raw/` (vai `landing/`), giữ nguyên giá trị như nguồn ghi |
| `jobs/j1_sync.py` | J1: đồng bộ tăng dần `images` → `local.bronze.images` theo `sync_state.watermark` (đọc `updated_at` trong khoảng (watermark, now − 5 s]), `MERGE INTO` theo `_id`, watermark chỉ dời sau khi Iceberg commit |
| `jobs/j1_colab.py` | J1 phần Colab: gộp `work/lake/landing/_colab/kind=embedding/pv=…/backbone=…/` vào `local.silver.embeddings` (khóa `image_id` + `backbone_version` + `preprocess_version`) chỉ khi `_manifest.json` đủ (`complete`, SHA256 parquet, số dòng, SHA256 danh sách `image_id`, số chiều, phiên bản khớp tên thư mục); sai một điều kiện thì bỏ cả thư mục; kết quả smoke test không bao giờ được gộp. Lần chạy: `resnet34.a1_in1k` `pv-0.1`, 10 958 vector, đủ mọi ảnh silver, 27 s; chạy lại ghi 0 |
| `jobs/j1_models.py` | J1 phần mô hình: kiểm SHA256 gói `landing/_colab/kind=model/`, chép sang `models/<tên>/<phiên bản>/` (không ghi đè phiên bản đã có), thêm vào `local.ml.models` và document `models` trạng thái `candidate` trên MongoDB. Không đụng trạng thái của document đã có |
| `jobs/j2_labels.py`, `labels/label_map.yaml` | J2: nhãn thống nhất `local.silver.labels` từ `label_raw`/`plus_raw` của bronze theo bảng ánh xạ `lm-0.2` (bảng ánh xạ lưu ở `local.silver.label_map`, mỗi phiên bản một lần; catalog đổi bằng `ROP_CATALOG`); trường nguồn không có thì để null; nhãn gốc lạ ngoài `allow_unmapped` làm job dừng |
| `jobs/j3_qc.py`, `qc/measure.py` | J3: chỉ số chất lượng `local.silver.image_qc` (độ sáng, độ tương phản, phương sai Laplacian, tỉ lệ FOV, cờ `decode_failed`) bằng `mapInPandas`, `qc-0.1`; chưa đặt ngưỡng mờ/tối |
| `jobs/j4_dedup.py`, `dedup/features.py` | J4: khử trùng 3 tầng (SHA256 lúc nạp → pHash 64 bit + LSH 8 băng (chắc chắn bắt cặp lệch ≤ 7 bit), giữ cặp lệch ≤ 10 bit → tương quan mạch máu ≥ 0,8), `local.silver.dup_pairs` (mọi ứng viên kèm điểm, cho E2; có `silver.embeddings` thì thêm `emb_cos`, cosine embedding đã trừ vector trung bình, chỉ để tham khảo vì không tách được trùng, xem E2 embedding) và `local.silver.image_dedup` (`dup_group` theo thành phần liên thông), `dd-0.1` |
| `jobs/j4_write_back.py` | Ghi `dup_group` của J4 về `images` và `image_vectors` trên MongoDB: chỉ ghi phần đổi, lọc theo giá trị cũ để không ghi đè thay đổi đồng thời, ảnh rời nhóm bỏ `dup_summary`. Chạy theo thứ tự J4 → `j4_write_back.py` → `queries/write_back.py` → J1. Sau bước này `rop_ops` khác seed ở 101 ảnh (4 cặp Shenzhen gộp theo dHash bị tách) |
| `jobs/vectors_write_back.py`, `common/vector_search.py`, `common/embeddings.py` | Ghi embedding thật của `local.silver.embeddings` vào MongoDB `image_vectors` (thay vector giả lập `sim-random-0` của seed): vector đã trừ vector trung bình rồi chuẩn hóa L2 (vector trung bình lưu ở `vector_spaces`), trường lọc `org_id`/`status`/`dup_group`/nhãn lấy từ `images`; chỉ ghi document đổi. Tìm ca tương tự: `similar()` tính chính xác bằng numpy (MongoDB cục bộ không có `$vectorSearch`; cũng là phương án dự phòng), `pipeline()` là truy vấn `$vectorSearch` tương đương cho Atlas, `prepare()` đưa embedding của ảnh mới về cùng không gian (trừ vector trung bình ở `vector_spaces`), index ở `tools/atlas/image_vectors.vector_index.json` (`dotProduct`, lọc `org_id`, `status`, `backbone_version`). Lần chạy: 10 958 vector, 80 s, chạy lại ghi 0; ở 70/79 nhóm trùng của J4, ảnh cùng nhóm nằm trong top 10 ca tương tự của ảnh đầu nhóm (1–2 s/truy vấn với cách tính chính xác, vì nạp mọi vector từ Mongo; chỉ dùng làm dự phòng và để kiểm tra) |
| `jobs/j5_preprocess.py`, `preprocess/transform.py` | J5: crop FOV (kênh sáng nhất > max(8, nền ở bốn góc + 10), thành phần lớn nhất, bao lồi), thu cạnh dài về 512 giữ tỉ lệ rồi đệm đen về 512 × 512, CLAHE kênh L trong FOV; ghi `objects/silver/pv=…/{image_id}.png`, shard tar `shards/pv=…/` + `manifest.json` (SHA256 từng shard) cho Colab, bảng `local.silver.image_preprocess` và `local.silver.preprocess_shards`; `pv-0.1`. Đầu ra nằm ở `LAKE_DIR` (mặc định `work/lake`). Lần chạy: 10 958/10 958 ảnh, 1 ảnh `fov_not_found` (đáy mắt trên nền xám sáng, giữ nguyên khung), 11 shard, 753 s. Giới hạn: ở vài ảnh rất tối (Phoenix ICON, Clarity RetCam 3) bao lồi vẫn cắt chéo mép võng mạc tối, có ảnh mất khoảng 1/8 FOV |
| `jobs/j6_split.py`, `split/assign.py` | J6: chia tập theo nhóm = thành phần liên thông của ảnh cùng bệnh nhân (khóa sau sửa dữ liệu, gộp cặp nghi sinh đôi), cùng `dup_group` J4; một nguồn làm test ngoài (`EXTERNAL_SOURCE`, mặc định Shenzhen; HVDROPDB không được chọn), phần còn lại 70/15/15 trong từng nguồn, nhóm lớn xếp trước, mỗi nhóm vào split làm lệch ít nhất cả số ảnh lẫn số ảnh dương tính (seed chỉ phá thế hòa). Ghi `local.gold.manifest` (partition `split`) và `local.gold.split_excluded` (lý do loại), `sp-0.1`. Lần chạy: train 5 082, val 1 090, test 1 088, test ngoài 743 ảnh (tỉ lệ dương 0,335 / 0,307 / 0,308; Ostrava 0,25 / 0,21 / 0,21); loại 2 955 (không có `rop_binary` 2 764, gồm toàn bộ FARFUM; cách ly 146; ảnh ROP-VL chung nhóm với Shenzhen 45); 0 nhóm và 0 bệnh nhân nằm ở hai split; 78 s, chạy lại cho cùng phân chia |
| `jobs/j6_write_back.py` | Ghi `split` (train/val/test/test_external, null nếu bị loại) và `split_version` của J6 về `images` trên MongoDB: chỉ ghi phần đổi, lọc theo giá trị cũ để không ghi đè thay đổi đồng thời, dừng nếu tập ảnh khác nhau. Không nằm trong `build_data_version` (như `j4_write_back`); chạy sau J6, trước J1 lần sau. Lần ghi đầu đổi `updated_at` của mọi ảnh nên J1 lần sau đọc lại cả 10 958 ảnh. Lần chạy: ghi 10 958 ảnh (train 5 082, val 1 090, test 1 088, test_external 743, null 2 955), chạy lại ghi 0 |
| `jobs/j7_contracts.py`, `contracts/checks.py` | J7: data contracts `ct-0.1` trên snapshot hiện hành của `gold.manifest`: id duy nhất; không `split_group`, bệnh nhân, `dup_group` J4, khóa sau sửa dữ liệu (gồm cặp sinh đôi) nằm ở hai split; test ngoài tách biệt; mọi ảnh có `rop_binary`; đủ split; một phiên bản split/tiền xử lý; tỉ lệ QC kém (cờ lỗi J3/J5 hoặc thiếu QC; chưa dùng ngưỡng độ mờ/độ sáng vì phụ thuộc thiết bị) ≤ 2% mỗi split; tỉ lệ dương mỗi split nội bộ lệch ≤ 0,05; cỡ split lệch ≤ 0,03 so với 70/15/15; tệp silver tồn tại và đúng SHA256. Ghi thêm vào `local.dq.results` (`run_id`, snapshot manifest); có mục sai thì thoát mã 1. J8 phải chạy thêm C14 (số mẫu shard = số dòng manifest) trước khi tạo tag. Lần chạy trên `sp-0.1`: 13/13 đạt, 77 s. Test chạy cả job trên bản manifest bị phá (một bệnh nhân ở hai split): job dừng, C03 và C05 sai, các mục khác đạt |
| `jobs/j8_shard_tag.py` | J8: chỉ chạy khi lần J7 gần nhất trên snapshot hiện hành của `gold.manifest` đạt hết. Đóng shard tar theo split (`shards/{data_version}/split=…/shard-*.tar`, gồm cả `split=test_external`; mỗi split chia đều thành max(1, round(N/1 000)) shard, 500–1 500 ảnh ≈ 200–420 MB, mẫu `{image_id}.png` + `.json` nhãn/nguồn/nhóm), ghi vào thư mục tạm và chỉ đổi tên sau khi C14 (đếm lại ảnh trong từng tệp tar) đạt; ghi `local.gold.stats` (phân bố nguồn/nhãn/giai đoạn/thiết bị/QC theo split), `local.gold.data_versions` (snapshot, checksum, số ảnh, run J7, commit mã nguồn) và `manifest.json` (SHA256 từng shard), rồi tạo tag Iceberg `dv-YYYYMMDD-N` trên snapshot đó ở bước cuối (chết giữa chừng thì chưa có tag, chạy lại làm lại từ đầu). Snapshot đã có tag thì không tạo tag mới. Chạy J8 sau khi commit mã, vì `code_commit` là HEAD lúc chạy. Lần chạy: `dv-20261222-1`, 8 003 mẫu (train 5 082, val 1 090, test 1 088, test ngoài 743), 8 shard 262–325 MB, 101 s; dựng lại shard val từ tag cho cùng SHA256 |
| `jobs/lineage_write_back.py` | Đưa `ops.pipeline_runs` về collection `pipeline_runs` (`kind: "step"`, chỉ kèm loại lỗi, không kèm nội dung lỗi), `gold.data_versions` (chỉ phiên bản đã có tag) về collection `data_versions` và `train_code_sha256` về `models` trên MongoDB, cho route truy vết của API. Không ghi đè phiên bản đã có; khác nội dung thì dừng. Chạy sau mỗi lần chạy pipeline, kể cả lần lỗi, và sau `j1_models.py` |
| `jobs/j9_drift.py`, `drift/metrics.py` | J9: so val, test và test_external của tag `dv-` mới nhất với train, ghi `local.ml.drift`. Đặc trưng QC dùng PSI (10 khoảng theo phân vị train) và KS; embedding dùng MMD² kernel RBF, p theo hoán vị, tối đa 500 ảnh mỗi bên. Báo khi PSI > 0,2 hoặc p < 0,01. Lần chạy trên `dv-20261222-3` mất 21 s. PSI ở test_external (Shenzhen): width 10,3, fov_ratio 5,3, blur 2,8, MMD² 0,133. Ở val: width 0,32, fov_ratio 0,33, MMD² 0,015; ở test PSI đều ≤ 0,19. **val và test cũng bị báo**: PSI của val vượt 0,2 ở width, height, fov_ratio vì J6 phân tầng theo nhãn và nguồn mà không theo thiết bị (ảnh rộng 1440 px chiếm 9,6 % train nhưng 26,6 % val); test bị báo vì p của KS (giả định ảnh độc lập, trong khi ảnh cùng bệnh nhân tương quan nên p quá nhỏ) và p của MMD chạm mức thấp nhất của 200 hoán vị. Ngưỡng cảnh báo cần hiệu chỉnh ở E14 |
| `drift/online.py` | Phát hiện drift theo cửa sổ N ảnh cho luồng đang đến: PSI từ histogram đếm, báo khi một đặc trưng vượt ngưỡng ở hai cửa sổ liền nhau. Ngưỡng phải hiệu chỉnh theo nguồn (`experiments/README.md`). Hàm suy luận dùng cùng cách tính, đếm trong Redis (`services/inference/drift.py`) |
| `jobs/j10_maintenance.py` | J10, chạy hằng tuần, không nằm trong `build_data_version`. Gồm ba việc: `rewrite_data_files` (binpack, nhóm từ 5 tệp), `expire_snapshots` (cũ hơn 7 ngày, luôn giữ 5 snapshot mới nhất; snapshot có tag vẫn giữ) và `remove_orphan_files` (tệp cũ hơn 3 ngày). Không compaction `gold.manifest` và bảng có tag trỏ vào snapshot hiện hành của nhánh `main` (để cổng J7 của J8 không phải chạy lại). Đọc lại mọi tag sau khi chạy, ghi `local.ops.maintenance`; `--dry-run` chỉ đếm. Lần chạy 22/12 trên 20 bảng mất 84 s, tệp dữ liệu giảm từ 621 xuống 30 (`silver.dup_pairs` 200 → 1, `gold.split_excluded` 191 → 1). Không snapshot nào bị bỏ vì mọi snapshot còn mới hơn 7 ngày; 3 tag `dv-` vẫn đọc được 8 003 dòng. Snapshot không có tag (ví dụ `ops.pipeline_runs.output_snapshot`) sau 7 ngày không đọc lại được nữa. Không chạy cùng lúc với `build_data_version`. Test (`test_j10.py`, cần Spark) dùng namespace riêng, có ca rollback |
| `pipeline/build_data_version.py`, `pipeline/steps.py`, `pipeline/step.py` | `build_data_version` bằng một lệnh: raw_files → J1 → J1 Colab → J2 → repair → J3 → J4 → J5 → J6 → J7 → J8 (thứ tự dùng chung với state machine trên AWS, `infra/rop_infra/pipeline.py`). Mỗi bước là một lần `spark-submit spark/pipeline/step.py <bước>`: gọi `main()` của job, ghi một dòng `local.ops.pipeline_runs` mỗi lần thử (trạng thái, lỗi, thời gian, số lõi, vCPU-giờ, số dòng và snapshot bảng đầu ra, commit mã nguồn, đọc một lần cho cả chuỗi; chưa có fence, số dòng vào, chi phí, cấu hình máy). Lỗi thì thử lại một lần (trừ J7); job tự dừng (contract sai, chặn tạo tag) thì dừng cả chuỗi, không có tag mới. Chạy tiếp từ một bước: `--from j6`. Lần chạy đầu: 10 bước đạt hết, mỗi bước một lần thử, 1 681 s (J3 274 s, J4 265 s, J5 735 s), tạo `dv-20261222-2` trên snapshot mới của `gold.manifest`, checksum trùng `dv-20261222-1` (dựng lại từ tệp gốc ra cùng dữ liệu, E6) |
| `jobs/j11_health.py` | Chỉ số thẻ sức khỏe cho 5 bộ (`work/stats/health/`): quy mô thật và công bố (`ref/published_counts.csv`), trùng lặp, nhãn, metadata, định danh gián tiếp, chất lượng theo thiết bị, 100 lần mô phỏng chia theo ảnh |
| `jobs/export_stats.py` | Bảng nhỏ cho báo cáo R (`work/stats/r/`): bệnh nhân, ảnh, nhãn trước/sau sửa, 22 cặp trùng giữa nguồn, lượt khám Ostrava |
| `repair/rules.yaml`, `repair/rules.py` | 12 quy tắc sửa dữ liệu (§6.12), mỗi quy tắc có `expect` làm data contract |
| `repair/run.py` | Chạy quy tắc, ghi `local.dq.repairs` (trước/sau) và `local.silver.images_repaired`; bảng trước/sau ở `work/stats/repair_report.csv` |
| `tests/` | Đọc MongoDB (số dòng = `countDocuments`, đẩy lọc, Int64, `labels.raw`); quy tắc sửa trên các ca thật đã biết; J2 khớp nhãn thống nhất của seed ở 10.857 ảnh |
| `../notebooks/pyspark_mongo_queries.ipynb` | Notebook chạy Q1–Q10 và kiểm đáp án |

```powershell
docker compose -f docker/compose.yaml exec spark spark-submit spark/queries/run_all.py
docker compose -f docker/compose.yaml exec spark spark-submit spark/queries/check_answers.py
docker compose -f docker/compose.yaml exec spark spark-submit spark/queries/write_back.py
docker compose -f docker/compose.yaml exec spark spark-submit spark/jobs/bronze_local.py
docker compose -f docker/compose.yaml exec spark spark-submit spark/jobs/j1_sync.py
docker compose -f docker/compose.yaml exec spark spark-submit spark/jobs/j2_labels.py
docker compose -f docker/compose.yaml exec spark spark-submit spark/jobs/j3_qc.py
docker compose -f docker/compose.yaml exec spark spark-submit spark/jobs/j4_dedup.py
docker compose -f docker/compose.yaml exec spark spark-submit spark/jobs/j4_write_back.py
docker compose -f docker/compose.yaml exec spark spark-submit spark/jobs/j5_preprocess.py
docker compose -f docker/compose.yaml exec spark spark-submit spark/jobs/j6_split.py
docker compose -f docker/compose.yaml exec spark spark-submit spark/jobs/j6_write_back.py
docker compose -f docker/compose.yaml exec spark spark-submit spark/jobs/j7_contracts.py
docker compose -f docker/compose.yaml exec spark spark-submit spark/jobs/j8_shard_tag.py
docker compose -f docker/compose.yaml exec spark spark-submit spark/jobs/j9_drift.py
docker compose -f docker/compose.yaml exec spark spark-submit spark/jobs/j10_maintenance.py --dry-run   # bỏ --dry-run để chạy thật
docker compose -f docker/compose.yaml exec -e UPLOADED_BY=<user_id> spark spark-submit spark/jobs/j1_models.py   # sau colab/export_onnx.py
docker compose -f docker/compose.yaml exec spark spark-submit spark/jobs/lineage_write_back.py   # sau mỗi lần chạy pipeline và sau j1_models
docker compose -f docker/compose.yaml exec spark spark-submit spark/jobs/vectors_write_back.py   # sau J1 Colab
docker compose -f docker/compose.yaml exec spark python3 spark/pipeline/build_data_version.py   # cả chuỗi J1 → J8
docker compose -f docker/compose.yaml exec spark spark-submit spark/repair/run.py
docker compose -f docker/compose.yaml exec spark spark-submit spark/jobs/export_stats.py
docker compose -f docker/compose.yaml exec spark python3 -m pytest spark/tests -q -p no:cacheprovider
docker compose -f docker/compose.yaml exec spark jupyter nbconvert --to notebook --execute --inplace notebooks/pyspark_mongo_queries.ipynb
```

## Đáp án chuẩn

`ref/query_answers.csv` do `tools/query_answers.py` sinh ra từ **tệp gốc** trong `data/raw/` (tự liệt kê tệp, tự băm SHA256, tự lấy nhãn và mã bệnh nhân từ tên tệp, thư mục, xlsx gốc), không đọc dump hay bảng kê của bước dựng dump. Riêng số cặp trùng gần giữa Shenzhen và ROP-VL lấy từ khảo sát (tương quan mạch máu).

```powershell
python -I tools/query_answers.py .
```

Ghi chú: đếm bệnh nhân/ca chỉ theo `images.patient_key` sẽ thiếu bệnh nhân có toàn bộ ảnh trùng tuyệt đối với ảnh của người khác (Shenzhen: 482 thay vì 483). Q1 đếm cả các bản trùng đã gộp trong `also_seen_at`.

## Sửa dữ liệu

Không sửa bronze; mỗi quy tắc chỉ đổi cột ở silver và ghi từng thay đổi vào `dq.repairs` (`run_id`, `repair_version`, quy tắc, bản ghi, trường, trước, sau). Ba cách xử lý: sửa khi biết giá trị đúng, đánh cờ khi nghi ngờ, cách ly (`status = excluded` kèm lý do) khi không biết. Không quy tắc nào đổi nhãn.

Kết quả chạy trên prototype (rr-0.2, 12/12 khớp data contract, 9.818 dòng thay đổi):

| Quy tắc | Cách xử lý | Bị ảnh hưởng | Ảnh được dùng trước → sau |
|---|---|---:|---|
| R01 ảnh trùng tuyệt đối khác nhãn | cách ly | 24 ảnh | 10.958 → 10.934 |
| R02 trùng giữa Shenzhen và ROP-VL | gộp `dup_group`; cặp khác nhãn cách ly | 22 cặp (4 khác nhãn) | 10.934 → 10.926 |
| R03 mã DG13 (Toxoplasma, giữ ngoài các tập) | cách ly | 114 ảnh | 10.926 → 10.812 |
| R04 PNG mang đuôi `.jpg` | sửa định dạng | 536 tệp | |
| R05 metadata ngoài khoảng | `null` + cờ | 4 bệnh nhân | |
| R06 giới tính lệch | lấy theo bảng + cờ | 1 lượt khám | |
| R07 PMA làm tròn | lấy theo bảng | 55 lượt khám | |
| R08 chữ in đè (D2/D3) | dùng bản không chữ | 3.426 tệp | |
| R09 EXIF có định danh | xóa EXIF | 2.507 tệp | |
| R10 mask Neo 256 mức | ngưỡng > 127 | 150 mask | |
| R11 có thể sinh đôi | chung nhóm chia tập + cờ | 19 cặp (Ostrava 14, FARFUM 5) | |
| R12 không có mã bệnh nhân | nhóm theo ảnh + cờ | 329 ảnh | |

`--rules none` chạy 0 quy tắc, cho 0 thay đổi.
