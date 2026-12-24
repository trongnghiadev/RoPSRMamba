# KHẢO SÁT BỘ DỮ LIỆU ẢNH ĐÁY MẮT ROP CÔNG KHAI

**Ngày khảo sát: 21/12/2026** · Phục vụ: `DE_TAI_HE_THONG_BIGDATA_ROP_AWS.md` (tuần 1, quyết định §14.1)

> **Mức độ kiểm chứng.** Trang tải dữ liệu (Kaggle, Figshare, Mendeley Data) đã được **mở trực tiếp bằng trình duyệt** để xem danh sách tệp, dung lượng, license; nội dung chi tiết (số lớp, camera…) lấy từ bài báo mô tả dữ liệu (bản PMC). **Chưa tải về và chưa mở tệp nào**, nên số ảnh thật và cấu trúc bên trong tệp nén chưa được đếm. Ký hiệu: ✅ thấy trực tiếp trên trang tải · ⚠️ chỉ từ bài báo · ❌ chưa xác minh.

---

## 1. Bảng tổng hợp

| # | Bộ dữ liệu | Ảnh / bệnh nhân | Nhãn | ID bệnh nhân | Tệp tải (✅) | Dung lượng (✅) | License trên trang tải (✅) | Khả dụng |
|---|---|---|---|---|---|---|---|---|
| 1 | **Ostrava (RIDIRP)** (đã tải và kiểm tra, §2.1) | 6.004 / 188 (ROP thật 18 bệnh nhân) | 13 mã chẩn đoán (0–12; dữ liệu có thêm mã 13, viêm hắc võng mạc do Toxoplasma, chỉ ghi trong bài gốc) + plus form | **Có** | [Kaggle](https://www.kaggle.com/datasets/jananowakova/retinal-image-dataset-of-infants-and-rop) v4: `images/`, `images_stack/`, `images_stack_without_captions/`, `infant_retinal_database_info.csv/.xlsx` (cần tài khoản Kaggle để tải) | 8,02 GB (3 bản sao của cùng bộ ảnh) | **CC0** — nhưng mô tả ghi "free-for-non-commercional usage" (xem §2.1) | ✅ Công khai |
| 2 | **Shenzhen** (đã tải và kiểm tra, §2.2) | 1.099 / 483 | Normal, ROP GĐ1–3, sẹo laser | **Có** (trong `zip information.xlsx`) | [Figshare 25514449](https://doi.org/10.6084/m9.figshare.25514449) v2: `ROP dataset.zip` + `zip information.xlsx` | 193,74 MB | **CC BY 4.0** | ✅ Công khai, tải trực tiếp |
| 3 | **FARFUM-RoP** (đã tải và kiểm tra, §2.3) | 1.533 / 68 | Bản công khai chỉ có nhãn 1/2/3 (normal/pre-plus/plus, cần xác nhận); không có stage | **Có** | [Figshare collection 6721269](https://doi.org/10.6084/m9.figshare.c.6721269.v2) v2: 70 mục = 68 tệp `patientNN.rar` + `Dataset_Labels.xlsx` + `Dataset_Details.xlsx` | ví dụ `patient01.rar` 52,63 MB; tổng chưa cộng | **CC BY 4.0** (đã xem trên mục `patient01.rar`) | ✅ Công khai, tải từng tệp |
| 4 | **HVDROPDB** (đã tải và kiểm tra, §2.4) | Phân loại: 185 tệp nhưng **chỉ 164 ảnh khác nhau** (bệnh nhân: không có thông tin) + phân đoạn 300 cặp ảnh/mask | ROP/Normal; mask OD/mạch/ridge | **Không có** | [Mendeley xw5xc7xrmp v3](https://data.mendeley.com/datasets/xw5xc7xrmp/3): `HVDROPDB_RetCam_Neo_Classification.rar` 198 MB, `HVDROPDB_RetCam_Neo_Segmentation.zip` 326 MB | 524 MB | **CC BY 4.0** | ✅ Công khai, tải trực tiếp |
| 5 | **ROP-VL** (đã tải và kiểm tra, §2.5) | 2.020 / 1.116 | 8 lớp: Normal, A-ROP, đã laser, ROP GĐ1–5 + metadata sinh học + mô tả văn bản | **Có** (tên tệp + `img_info.xlsx`) | [Figshare 30143461](https://doi.org/10.6084/m9.figshare.30143461): 1 tệp | 656,71 MB | **CC BY 4.0** | ✅ Công khai (đăng 28/09/2025) |
| 6 | **Macretina** | 973 dùng được / 112 | Ridge/không ridge (465), box đĩa thị (500), mask mạch (38) | Không mô tả | [Figshare link riêng](https://figshare.com/s/4dd5bd1c0816e08a664e): 1 tệp | 40,66 MB | CC BY 4.0 | ⚠️ Trang ghi **"This item is shared privately"** — tải được qua link riêng nhưng chưa có bản công bố chính thức |
| 7 | COph100 | 491 cặp / 100 mắt (tập con Ostrava) | Điểm khớp, mask mạch | Có | Figshare 27061084 | ❌ | ❌ | Không dùng để phân loại |
| 8 | ROPDB (Mendeley 29w6jd6tvs) | — | — | — | Trang ghi "Files not available… only metadata" | — | CC BY 4.0 | ❌ Không có ảnh |

---

## 2. Đánh giá từng bộ

### 2.1. Ostrava (RIDIRP) — **bộ lớn nhất, nhưng ít bệnh nhân ROP (đã tải và kiểm tra 21/12/2026)**

Tải bằng trình duyệt (nút Download trên Kaggle, không cần API token) vào `data/raw/ostrava/archive.zip` (7,97 GB). Chỉ giải nén **một** bản `images/` (2,71 GB) vào `extracted/`; ba bản được so bằng CRC ngay trong zip. Bảng kê `_inspect/manifest.csv`.

**Ba thư mục ảnh:**
- `images/` và `images_stack/` **giống hệt nhau từng byte** (6.004/6.004 tệp), chỉ khác cách xếp thư mục.
- `images_stack_without_captions/` giống hệt ở 2.578 ảnh máy D1; với ảnh máy D2 (2.452) và D3 (974) chỉ khác ở vùng **chữ in đè** ("Intensity:31", "RetCam Image", chấm đánh dấu mắt). Đã xem: chữ là thông tin máy, **không có thông tin bệnh nhân**, nhưng đặc trưng cho từng máy → **ingest bản `images_stack_without_captions/`** để mô hình không học đường tắt theo máy; lấy ID/lượt khám từ tên tệp.

**Số liệu thật:**
- 6.004 ảnh JPEG, 188 bệnh nhân, 484 lượt khám (khớp mô tả). Mỗi bệnh nhân 2–470 ảnh (trung vị 22).
- Ba máy, mỗi máy một độ phân giải: D1 Clarity RetCam 3 **640×480** (2.578), D2 Phoenix ICON **1240×1240** (2.452), D3 Natus RetCam Envision **1440×1080** (974).
- Tên tệp `ID_giới_GA_BW_PA_DG_PF_máy_lượt_số.jpg` đúng mẫu 100% và khớp `infant_retinal_database_info.xlsx` theo (ID, lượt), trừ: **PA** trong xlsx có phần lẻ tuần (ví dụ 33,43) còn tên tệp làm tròn (55 lượt); **giới tính** của bệnh nhân 108 lượt 1 ghi F trong tên tệp nhưng M trong xlsx.
- Bảng mã chẩn đoán (thẻ cột trên Kaggle): `0=physio, 1=ROP0, 2=ROP1, 3=ROP2, 4=ROP3, 5=ROP4A, 6=ROP4B, 7=ROP5, 8=AP-ROP, 9=st.p.ROP, 10=hamartoma, 11=hemorrhage, 12=hypoplasia n.II`; plus form `0=normal, 1=pre-plus, 2=plus`. → Ví dụ "DG2 = hemorrhage" trong phần mô tả là sai; mã đúng của xuất huyết là 11.

**Phân bố nhãn theo ảnh (bệnh nhân):**

| DG | Nghĩa | Ảnh | Bệnh nhân |
|---|---|---|---|
| 0 | physio (bình thường) | 2.980 | 135 |
| 1 | ROP0 | 45 | 4 |
| 2 | ROP1 | 252 | 12 |
| 3 | ROP2 | 458 | 11 |
| 4 | ROP3 | 125 | **2** |
| 5–7 | ROP4A/4B/5 | **0** | 0 |
| 8 | AP-ROP | 470 | **1** (một bệnh nhân) |
| 9 | status post ROP: từng có ROP; bài gốc (Bảng 10) không nói đã điều trị hay tự thoái triển | 379 | 13 |
| 10 | hamartoma | 72 | 2 |
| 11 | xuất huyết | 1.061 | 35 |
| 12 | thiểu sản thần kinh II | 48 | 2 |
| 13 | viêm hắc võng mạc do Toxoplasma (Bảng 10 bài gốc; thẻ cột trên Kaggle không ghi mã này) | 114 | 1 (bệnh nhân 55) |

- Plus form: 5.375 ảnh PF0, 629 ảnh PF2; **không có PF1 (pre-plus)**. Plus chỉ xuất hiện ở AP-ROP, ROP2, ROP1.
- **Hệ quả:** tuy 6.004 ảnh, ROP thật (DG 1–4, 8) chỉ có **18 bệnh nhân** (đếm hợp; cộng theo từng mã ở bảng trên ra 30 vì một trẻ có thể đổi mã giữa các lượt khám; thêm nhóm status post ROP là 20); AP-ROP và ROP3 gần như là một/hai bệnh nhân → khi chia theo bệnh nhân, các lớp này có thể **không có mặt ở tập kiểm tra**; số ảnh lớn không phản ánh độ đa dạng. Một nửa số ảnh là bình thường, 1/6 là xuất huyết (bệnh khác ROP) → cần quyết định gộp vào `rop_binary = 0` hay tách nhãn `other_pathology`.
- 18 bệnh nhân đổi chẩn đoán giữa các lượt khám (ví dụ ROP1 → ROP2 → status post ROP) → nhãn gắn theo **lượt khám**, không theo bệnh nhân.

**Lỗi và rủi ro:**
- **Bệnh nhân 40 và 41** (cùng giới, GA, BW, cùng các mốc PA — có lẽ sinh đôi) có **19 ảnh giống hệt nhau từng byte**, một bên nhãn DG12 (thiểu sản thần kinh II), bên kia DG0 (bình thường) → ảnh bị gán nhầm cho cả hai trẻ, nhãn mâu thuẫn; phải loại hoặc đối soát.
- 14 cặp bệnh nhân trùng giới + GA + BW (nhiều khả năng sinh đôi, ví dụ 43/139: một trẻ AP-ROP, trẻ kia ROP0→ROP2→status post ROP) → nên chia tập theo cặp.
- Mã DG13 là bệnh khác ROP. Lúc chia tập chưa tra được nghĩa nên 114 ảnh này bị loại; nay giữ ngoài, vì nhận vào rồi chia lại sẽ đổi tập của 1.756 trong 8.003 ảnh đang dùng.
- **EXIF:** 974 ảnh máy D3 còn nguyên khối XML RetCam (GUID bệnh nhân, ngày giờ khám, serial máy; không có tên) — giống FARFUM.
- **Không trùng** với Shenzhen, HVDROPDB, ROP-VL, FARFUM-RoP (tương quan mạch máu tối đa 0,24).
- License: trang Kaggle ghi **CC0**, phần mô tả ghi "free-for-non-commercional usage" → **xử lý như chỉ dùng phi thương mại**, ghi cả hai trong `LICENSE_AND_CITATION.md`.

### 2.2. Shenzhen — **dùng được; đã tải và kiểm tra (21/12/2026)**

Tệp tải tay (Figshare chặn tải tự động) vào `data/raw/shenzhen/`; giải nén ở `data/raw/shenzhen/extracted/`; bảng kê từng ảnh ở `data/raw/shenzhen/_inspect/manifest.csv` (SHA256, kích thước, định dạng thật, độ sáng, độ nét), cặp ảnh gần trùng ở `_inspect/near_duplicates.csv`.

**Cấu trúc:**
- `ROP dataset.zip` (203,1 MB) → `ROP dataset/image/{Normal, Stage1, Stage2, Stage3, laser scars}/` — **1.099 ảnh, khớp đúng bài báo** (236 / 94 / 165 / 261 / 343). Không có đường dẫn nguy hiểm trong zip.
- `zip information.xlsx`: **Sheet1** (1.099 dòng: `ID`, `img_name`, `eye` OD/OS) và **Sheet2** (483 dòng: `ID`, `Gender`, tuổi thai lúc sinh theo tuần + ngày, `Birth weight(g)`). Nối khớp 100% với tệp ảnh. → **Có ID bệnh nhân và mắt**, bài báo không nhắc tới.
- `25514449.zip` (bản "Download all") chỉ chứa lại hai tệp trên → trùng, có thể xóa.

**Đặc điểm ảnh:**
- Tất cả **512×512 RGB**, không có EXIF, trung vị 77 KB/ảnh; không ảnh nào quá tối hay quá mờ theo ngưỡng thô.
- **Tên tệp đều đuôi `.jpg` nhưng 536/1.099 ảnh thực chất là PNG** → ingest phải nhận diện định dạng bằng magic bytes, không tin đuôi tệp (đúng thiết kế §6.1 của đề tài).

**Vấn đề chất lượng dữ liệu phát hiện được** (minh họa trực tiếp giá trị của pipeline QC/dedup):

| Vấn đề | Số lượng | Hệ quả |
|---|---|---|
| Ảnh **trùng tuyệt đối** (cùng SHA256) | 7 cặp (14 tệp) | **Cả 7 cặp gắn với hai ID bệnh nhân khác nhau** → lỗi metadata hoặc ảnh bị gán nhầm bệnh nhân |
| Trùng tuyệt đối **nhưng khác nhãn** | 3 cặp: GĐ1↔GĐ2, GĐ2↔GĐ3 (×2) | Nhãn mâu thuẫn; phải loại hoặc gán nhãn lại |
| Gần trùng (dHash, khác ≤ 10/256 bit) không phải trùng tuyệt đối | 4 cặp | 1 cặp cùng bệnh nhân cùng mắt (ảnh liên tiếp); 3 cặp khác bệnh nhân → cần xem bằng mắt |
| Cân nặng lúc sinh = 0 hoặc trống | ít nhất 1 giá trị 0 + 1 ô trống | Data contract phải bắt giá trị không hợp lệ |
| Một bệnh nhân nhiều lớp (bệnh tiến triển / điều trị) | 131/483 bệnh nhân; 147/789 mắt | Phổ biến nhất: GĐ3 → sẹo laser (49 bệnh nhân) |
| Số ảnh mỗi bệnh nhân | 1–12, trung vị 2 | — |

**Rò rỉ nếu chia theo ảnh:** mô phỏng chia ngẫu nhiên 8:1:1 theo ảnh (như cách của tác giả) → **71/96 bệnh nhân trong tập test cũng có ảnh trong tập train**. Kết quả độ chính xác công bố (ResNet50 87,6%) có thể bị thổi phồng. Pipeline phải chia theo `ID` bệnh nhân (và gom các cặp trùng giữa ID vào cùng nhóm).

**Metadata:** 307 nam / 176 nữ (36,4% nữ, khớp bài báo); tuổi thai 23–35 tuần (TB 28,7); cân nặng TB 1.247 g.

### 2.3. FARFUM-RoP — **sạch nhất, nhưng chỉ có nhãn plus (đã tải và kiểm tra 21/12/2026)**
- ✅ CC BY 4.0 (bài báo ghi CC BY-NC-ND cho **bài báo**, còn dữ liệu là CC BY 4.0).
- **Cách tải:** Figshare chặn tải tự động; collection không có nút "Download all". Lấy danh sách 70 mục từ trang collection (trang chỉ hiện 40 mục, phải cuộn danh sách mới tải nốt 30), tạo trang link `ndownloader/articles/{id}/versions/1` cho người dùng bấm. Figshare **giới hạn tốc độ**: lần 1 chỉ được 40/70, phải tải lại 3 lượt mới đủ. Mỗi mục về thành một `.zip` bọc một `.rar` → 2 lớp nén. Thư mục: `data/raw/farfum/` (70 zip, ~2,2 GB), ảnh giải nén ở `extracted/patientNN/`, bảng kê `_inspect/manifest.csv`, nhãn ở `_meta/`.
- **Số liệu thật:** 68 bệnh nhân, **1.533 ảnh JPEG**, khớp 100% với `dataset_labels.csv` (tệp tải về là `.csv`, không phải `.xlsx` như tên mục). Mỗi bệnh nhân 1–46 ảnh (trung vị 24,5), **một lượt khám duy nhất** (một GUID khám/bệnh nhân). Tất cả **1600×1200, RetCam3**, cùng một máy (2016–2020).
- **Nhãn công khai chỉ có một cột `label` ∈ {1, 2, 3}** (782 / 479 / 272), không có nhãn giai đoạn, vùng hay chỉ định điều trị, không có nhãn của từng chuyên gia. Hiểu là normal / pre-plus / plus nhưng tệp không ghi nghĩa → phải đối chiếu bài báo trước khi đưa vào `label_map`. 65/68 bệnh nhân chỉ có một nhãn.
- **Chất lượng:** không có ảnh trùng tuyệt đối hay gần trùng (kể cả trong cùng bệnh nhân); ảnh nét nhất trong các bộ (phương sai Laplacian trung vị 95). **Không trùng** với Shenzhen, HVDROPDB, ROP-VL (tương quan mạch máu tối đa 0,29).
- **Metadata (`dataset_details.csv`):** giới tính, ngày sinh, cân nặng, tuổi thai. Lỗi: patient05 và patient11 ghi cân nặng 29 g / 27 g, tuổi thai 16 / 9 tuần (có vẻ lệch cột) → data contract phải chặn. 5 cặp bệnh nhân trùng ngày sinh + cân nặng + tuổi thai (37/38, 40/41, 49/50, 53/54, 67/68), có lẽ là sinh đôi → chia tập theo cặp. Cột ngày sinh trong tệp nhãn bị cộng thêm giây theo thứ tự ảnh (artefact khi xuất).
- ⚠️ **EXIF của mọi ảnh còn nguyên khối XML của RetCam:** GUID bệnh nhân, GUID khám, **ngày giờ khám**, **số serial máy**, phiên bản phần mềm. Không có tên bệnh nhân (đã kiểm tra: các trường định danh đều là GUID), nhưng ngày khám + serial máy là chỉ danh gián tiếp → **xác nhận bước xóa EXIF trong Lambda ingest (§6.1 đề tài) là bắt buộc**, và nên lưu `exam_date` (nếu cần) thành cột đã làm mờ trong `bronze.images` thay vì giữ trong tệp ảnh.
- ⚠️ Số liệu bảng 1 của bài báo (2.085/915) không khớp 1.533 → dùng số đếm thật.

### 2.4. HVDROPDB — **quá nhỏ cho phân loại; giá trị chính là phần phân đoạn (đã tải và kiểm tra 21/12/2026)**

Tải tự động được bằng `curl` từ Mendeley (API zip, chuyển hướng tới S3, 549 MB) vào `data/raw/hvdropdb/`; giải nén (RAR bằng WinRAR `UnRAR.exe`) ở `data/raw/hvdropdb/extracted/`; bảng kê ở `_inspect/manifest.csv`, cặp gần trùng ở `_inspect/near_duplicates.csv`. Không có đường dẫn nguy hiểm trong các tệp nén.

**Cấu trúc:**
- `HVDROPDB_RetCam_Neo_Classification.rar` → 4 thư mục: `RetCam_Normal` 50, `RetCam_ROP` 50, `Neo_Normal` 50, `Neo_ROP` 35 → **185 tệp**. Tên tệp chỉ là số thứ tự (`1.png`…); **không có ID bệnh nhân, không có tệp metadata**.
- `HVDROPDB_RetCam_Neo_Segmentation.zip` → `HVDROPDB-{BV, OD, RIDGE}/{RetCam, Neo}_*_{images, masks}`, mỗi thư mục 50 → 300 ảnh + 300 mask, ghép cặp ảnh–mask khớp 100%.
- Tất cả PNG RGB; RetCam **640×480**, Forus Neo **2040×2040**.

**Vấn đề phát hiện được:**

| Vấn đề | Số lượng | Hệ quả |
|---|---|---|
| Ảnh trùng tuyệt đối trong phần phân loại | 185 tệp → **164 ảnh khác nhau** (16 nhóm trùng, có nhóm 3–4 bản) | Số ảnh thật ít hơn công bố |
| **`Neo_ROP`: 35 tệp nhưng chỉ 15 ảnh khác nhau** | 20 tệp là bản sao | Lớp ROP của camera Neo gần như không dùng được để huấn luyện |
| Trùng tuyệt đối **khác nhãn** | `RetCam_Normal/14.png` = `RetCam_ROP/19.png` | Nhãn mâu thuẫn, phải loại |
| Ảnh phân loại dùng lại trong phần phân đoạn | 97 ảnh | Không được dùng phần phân đoạn làm tập kiểm tra cho mô hình phân loại (và ngược lại) |
| Ảnh trùng giữa các tập phân đoạn (BV/OD/RIDGE) | 300 ảnh → 262 ảnh khác nhau | Chia tập phân đoạn phải theo ảnh gốc, không theo thư mục |
| **Mask của camera Neo không nhị phân** (256 mức xám, cả 150 mask) | BV, OD, RIDGE của Neo | Phải ngưỡng hóa (ví dụ >127) trước khi dùng; mask RetCam đã nhị phân |
| Độ nét đo bằng phương sai Laplacian của ảnh Neo rất thấp (~2) so với RetCam (~50–80) | Do ảnh Neo 2040 px mịn hơn, không hẳn là mờ | Chỉ số QC phải chuẩn hóa theo độ phân giải/camera, không dùng một ngưỡng chung |
| Trùng với bộ Shenzhen | 0 (SHA256 và dHash) | Không cần lo trùng giữa hai bộ này |

**Kết luận:** sau khi khử trùng, phần phân loại chỉ còn **163 ảnh dùng được** (ảnh khác nhau theo thư mục: RetCam_Normal 50, RetCam_ROP 50, Neo_Normal 50, Neo_ROP 15; bỏ cặp ảnh mâu thuẫn Normal/ROP → 49 Normal + 49 ROP RetCam, 50 Normal + 15 ROP Neo), không có ID bệnh nhân → **không đủ làm tập kiểm tra ngoài đáng tin**. Chuyển HVDROPDB sang vai trò **phụ**: kiểm tra chéo thiết bị (Forus Neo) ở quy mô nhỏ và **cung cấp mask phân đoạn** (mạch máu, đĩa thị, ridge) cho đề cương RoP-SR-Mamba. Bài báo nói đã thu thập 10.570 ảnh RetCam và 8.280 ảnh Neo, nhưng phần công bố chỉ là một phần rất nhỏ.

### 2.5. ROP-VL — **bộ tốt nhất về cấu trúc; trùng với Shenzhen ít hơn dự kiến (đã tải và kiểm tra 21/12/2026)**

Tải tay (Figshare chặn tải tự động) vào `data/raw/rop_vl/ROP-VL.zip` (688,6 MB); giải nén ở `data/raw/rop_vl/extracted/`; bảng kê `_inspect/manifest.csv`, danh sách ảnh trùng với Shenzhen `_inspect/overlap_shenzhen.csv`.

**Cấu trúc:**
- `Image/{A-ROP, Laser-treated ROP, Normal, Stage 1 ROP … Stage 5 ROP}/` — **2.020 ảnh JPEG, khớp mô tả**: Normal 623, GĐ1 236, GĐ2 338, GĐ3 241, **GĐ4 59, GĐ5 30, A-ROP 148**, đã laser 345.
- Tên tệp chuẩn hóa `{patient_id}_{ngày khám}_{L|R}_{số}.jpg` (100% tệp đúng mẫu) → có **ID bệnh nhân, ngày khám, mắt**.
- `img_info.xlsx` (2.020 dòng): `image, patient_id, gender, gestational_age, birth_weight, plurality, delivery_mode, categories` — khớp 100% với tệp ảnh và thư mục nhãn, **không có ô trống**, không có giá trị ngoài khoảng hợp lý.
- `disease_description.xlsx`: mô tả văn bản cho 8 lớp (dùng cho mô hình thị giác–ngôn ngữ).
- 1.116 bệnh nhân, 1.694 cặp bệnh nhân–mắt, 1.346 lượt khám; 1–7 ảnh/bệnh nhân (trung vị 2); 225 bệnh nhân có ảnh ở nhiều lớp. Ngày khám 2005–2023.
- Ảnh vuông, **173 độ phân giải khác nhau** từ 328 đến 1.732 px: khoảng 600 ảnh nhỏ (< 700 px, chủ yếu giai đoạn trước ~2010) và khoảng 1.250 ảnh lớn (≥ 1.400 px, chủ yếu từ 2019) → hai thế hệ máy chụp; tiền xử lý phải chuẩn hóa kích thước và ngưỡng QC theo độ phân giải. Không có EXIF.

**Trùng với Shenzhen** (cùng nhóm tác giả, cùng bệnh viện):
- Không có tệp trùng tuyệt đối (SHA256) — Shenzhen đã crop/resize ảnh.
- Phép so khớp được hiệu chỉnh: tương quan chi tiết mạch máu (ảnh lọc thông cao, kênh xanh lá, chỉ vùng trung tâm để bỏ ảnh hưởng của viền tròn). Phân bố tách bạch rõ: cặp trùng ≥ 0,82, cặp không trùng ≤ 0,3. (Hai phép thử thô hơn — dHash và tương quan ảnh 64×64 — cho kết quả sai vì mọi ảnh đáy mắt đều giống nhau ở độ phân giải thấp; đây là bài học cho thiết kế job `J4_dedup`.)
- **Chỉ 22 ảnh ROP-VL (20 bệnh nhân) trùng với 22 ảnh Shenzhen** (2% / 2%). Hai bộ phần lớn là **ảnh khác nhau từ cùng bệnh viện**.
- Trong 22 cặp trùng: **4 cặp khác nhãn** (Shenzhen GĐ1 ↔ ROP-VL GĐ2 ×3; Shenzhen GĐ2 ↔ ROP-VL GĐ3 ×1) và **8 cặp khác mắt** (L/R ↔ OD/OS) → ít nhất một trong hai bộ có lỗi nhãn hoặc lỗi ghi mắt. ID bệnh nhân hai bộ theo hai hệ khác nhau (không ánh xạ được trực tiếp).

**Lỗi trong nội bộ ROP-VL:**
- 1 cặp trùng tuyệt đối: `A-ROP/525_2021-01-26_L_13.jpg` = `Stage 3 ROP/525_2021-01-26_R_15.jpg` → cùng ảnh nhưng **khác nhãn và khác mắt**.
- 17 cặp gần trùng (ảnh liên tiếp), 1 cặp khác bệnh nhân, 1 cặp khác nhãn.
- Không trùng với HVDROPDB.

**Kết luận:** ROP-VL là bộ **sạch và đầy đủ metadata nhất**, có đủ 8 lớp gồm GĐ4–5 và A-ROP. Có thể dùng cùng Shenzhen sau khi loại/đối soát 22 ảnh trùng; vẫn nên **gộp hai bộ thành một nguồn "Shenzhen Eye Hospital"** khi làm kiểm tra ngoài (cùng bệnh viện, cùng thiết bị, cùng người gán nhãn → không phải kiểm tra ngoài thật).

### 2.6. Macretina — **chỉ dùng phụ**
- ✅ CC BY 4.0, 40,66 MB, nhưng trang ghi **"This item is shared privately"** (link dành cho bình duyệt). Bài báo đã đăng (24/12/2025) nhưng chưa thấy bản công khai chính thức. Nếu dùng: trích dẫn bài báo, ghi rõ nguồn là link riêng; tốt hơn là chờ bản công khai hoặc liên hệ tác giả.
- Cùng loại camera Forus Neo với HVDROPDB → chạy dedup giữa hai bộ.

### 2.7. Loại bỏ
- **COph100:** tập con của Ostrava, dùng cho đăng ký ảnh → không huấn luyện; dùng làm **phép thử cho job dedup** (mọi ảnh phải được nhận ra là trùng với Ostrava).
- **ROPDB:** không có tệp ảnh.

---

## 3. Tổ hợp dữ liệu đề xuất

| Vai trò | Bộ dữ liệu |
|---|---|
| **Huấn luyện + kiểm tra chính** | Ostrava, Shenzhen, FARFUM-RoP, ROP-VL |
| **Kiểm tra ngoài (leave-one-dataset-out)** | Lần lượt Ostrava, FARFUM-RoP; **gộp Shenzhen + ROP-VL thành một nguồn** khi giữ lại (vì cùng bệnh viện) |
| **Kiểm tra chéo thiết bị quy mô nhỏ** | HVDROPDB phân loại (163 ảnh sau khử trùng, camera Forus Neo + RetCam) |
| **Bổ sung khi có bản công khai** | Macretina |
| **Kiểm thử hệ thống** | COph100 (dedup); phần phân đoạn HVDROPDB/Macretina (cho đề cương RoP-SR-Mamba) |

**Quy mô (đã đo trên tệp thật, 21/12/2026):** Ostrava 6.004 tệp (5.985 ảnh khác nhau), Shenzhen 1.099 (1.092), FARFUM-RoP 1.533, ROP-VL 2.020 (2.019; 22 ảnh trùng Shenzhen), HVDROPDB phân loại 185 (164) → **khoảng 10.770 ảnh khác nhau**, ~2.000 bệnh nhân. Trùng chéo giữa các bộ chỉ có cặp Shenzhen ↔ ROP-VL. Lưu ý số bệnh nhân **có ROP** nhỏ hơn nhiều so với số ảnh (Ostrava chỉ 18 bệnh nhân ROP trên 188). Dung lượng tải về: Ostrava 7,97 GB (3 bản; một bản 2,6–2,7 GB) + Shenzhen 0,2 + ROP-VL 0,69 + HVDROPDB 0,55 + FARFUM 2,2 GB ≈ **11,6 GB** ở tầng `landing/`, khoảng **6,3 GB** sau khi chỉ giữ một bản Ostrava. Nằm trong hạn mức S3 và ngân sách ở §9 của đề tài.

### 3.1. Khả năng hợp nhất nhãn

| Nhãn thống nhất | Ostrava | Shenzhen | FARFUM | HVDROPDB | ROP-VL |
|---|---|---|---|---|---|
| `rop_binary` | ✅ từ mã DG | ✅ (laser: quyết định riêng) | ❌ (nhãn plus không suy ra có/không ROP) | ✅ | ✅ |
| `rop_stage` | ✅ ROP0–3 (không có GĐ4–5) | ✅ 1–3 | ❌ (không có trong bản công khai) | ❌ | ✅ 1–5 |
| `aggressive_rop` | ⚠️ AP-ROP chỉ 1 bệnh nhân | ❌ | ❌ | ❌ | ✅ |
| `plus_status` | ⚠️ none/plus | ❌ | ✅ normal/pre-plus/plus | ❌ | ❌ (chưa rõ) |
| `treated` (laser) | ❌ ("status post ROP" không nói đã điều trị) | ✅ | ❌ | ❌ | ✅ |

→ Đề xuất thêm nhãn `treated` vào schema thống nhất thay vì ép sẹo laser vào `rop_binary`.

### 3.2. Rủi ro dữ liệu pipeline phải xử lý

1. **Trùng giữa các bộ:** Shenzhen ↔ ROP-VL (đã đo: 22 ảnh, 4 cặp khác nhãn, 8 cặp khác mắt), COph100 ⊂ Ostrava, HVDROPDB ↔ Macretina (cùng camera) → dedup giữa nguồn là bắt buộc, và là **thí nghiệm E2 có ý nghĩa thật**. **Bài học thiết kế:** pHash/dHash trên ảnh toàn cục không đủ cho ảnh đáy mắt đã crop/resize (mọi ảnh đều giống nhau ở độ phân giải thấp do viền tròn); `J4_dedup` cần so khớp chi tiết mạch máu trong vùng trung tâm (hoặc embedding) và hiệu chỉnh ngưỡng bằng các cặp trùng đã biết.
2. **Bản sao trong cùng bộ:** Ostrava có 3 thư mục (2 bản giống hệt từng byte, 1 bản đã xóa chữ in đè) → chỉ ingest `images_stack_without_captions/`; Ostrava bệnh nhân 40/41 có 19 ảnh giống hệt nhưng khác nhãn.
3. **Rò rỉ trong một bộ:** Shenzhen **có** ID bệnh nhân (đã kiểm tra) nhưng 7 cặp ảnh trùng lại mang hai ID khác nhau → chia theo nhóm hợp nhất (ID bệnh nhân ∪ `dup_group`); ROP-VL và FARFUM-RoP có ID (FARFUM có 5 cặp nghi sinh đôi → chia theo cặp); HVDROPDB không có ID.
7. **EXIF chứa chỉ danh gián tiếp** (FARFUM: ngày giờ khám, serial máy RetCam, GUID bệnh nhân trong XML) → xóa EXIF khi ingest là bắt buộc, không phải tùy chọn.
4. **Định dạng nén khác nhau:** zip, rar (FARFUM, HVDROPDB) → bước giải nén trên EC2.
5. **License không nhất quán** (Ostrava CC0 vs "non-commercial"; Macretina chia sẻ riêng) → cột `license`, `access_note` cho từng ảnh; không công khai dữ liệu dẫn xuất.
6. **Số liệu bài báo không khớp** (Ostrava, FARFUM) → data contract đối chiếu số đếm thật.

---

## 4. Việc còn lại

| Việc | Cách làm |
|---|---|
| Shenzhen (§2.2) và HVDROPDB (§2.4): **đã tải và kiểm tra**. Ghi chú về cách tải | **21/12/2026: tải tự động Shenzhen thất bại, tải tay bằng trình duyệt thì được** — Figshare trả `202 Accepted` rỗng (trang thử thách chống bot) cho `curl`, và `403 Forbidden` cho trình duyệt tự động (cả "Download all" lẫn từng tệp). Cần **tải bằng trình duyệt thường**, đặt vào `data/raw/shenzhen/`, rồi kiểm tra tên tệp, đếm ảnh, mở `zip information.xlsx`. Hệ quả cho pipeline: lệnh `ropctl ingest` không thể dựa vào tải tự động từ Figshare; nên hỗ trợ chế độ "tệp đã tải tay" (đọc từ thư mục cục bộ rồi `aws s3 sync`), hoặc thử Figshare API chính thức có token |
| Ostrava | **Đã xong** (§2.1); mã DG13 đã tra trong bài báo Sci Data 2024 |
| FARFUM-RoP | **Đã xong** (§2.3); còn đối chiếu nghĩa nhãn 1/2/3 với bài báo |
| ROP-VL | **Đã xong** (§2.5) |
| Macretina | Theo dõi bản công khai chính thức |
| Ghi nhận | Với mỗi bộ, tạo `raw/source={dataset}/LICENSE_AND_CITATION.md` (license, phiên bản, ngày tải, trích dẫn) |

---

## 5. Nguồn

Trang tải (đã mở trực tiếp):
- Ostrava – Kaggle: https://www.kaggle.com/datasets/jananowakova/retinal-image-dataset-of-infants-and-rop
- Shenzhen – Figshare: https://doi.org/10.6084/m9.figshare.25514449
- FARFUM-RoP – Figshare collection: https://doi.org/10.6084/m9.figshare.c.6721269.v2 ; mục mẫu https://figshare.com/articles/dataset/patient01_rar/23607633
- HVDROPDB – Mendeley Data: https://data.mendeley.com/datasets/xw5xc7xrmp/3
- ROP-VL – Figshare: https://doi.org/10.6084/m9.figshare.30143461
- Macretina – Figshare (link riêng): https://figshare.com/s/4dd5bd1c0816e08a664e
- ROPDB – Mendeley Data: https://data.mendeley.com/datasets/29w6jd6tvs/2

Bài báo:
- Timkovič et al. 2024 (Ostrava): https://pmc.ncbi.nlm.nih.gov/articles/PMC11266588/
- Zhao et al. 2024 (Shenzhen): https://pmc.ncbi.nlm.nih.gov/articles/PMC11130119/
- Akbari et al. 2024 (FARFUM-RoP): https://pmc.ncbi.nlm.nih.gov/articles/PMC11525552/
- Agrawal et al. 2024 (HVDROPDB): https://pmc.ncbi.nlm.nih.gov/articles/PMC10749257/
- Trivedi et al. 2025 (Macretina): https://pmc.ncbi.nlm.nih.gov/articles/PMC12808750/
- COph100: https://ar5iv.labs.arxiv.org/html/2501.02800
