# Hệ thống thiết kế

Áp dụng cho mọi trang trong `web/`. Tệp này mô tả đúng những gì mã đang dùng: khi đổi màu, bo góc, bóng hay tên component thì sửa cả ở đây. `tests/design-system.test.ts` so tệp này với `src/styles/tokens.css`, với tương phản tính được và với tên component có thật.

Mục lục: [1. Nguyên tắc](#1-nguyên-tắc) · [2. Màu](#2-màu) · [3. Chữ](#3-chữ) · [4. Khoảng cách, bo góc, bóng](#4-khoảng-cách-bo-góc-bóng) · [5. Nền và khung](#5-nền-và-khung) · [6. Bố cục](#6-bố-cục) · [7. Component](#7-component) · [8. Biểu đồ](#8-biểu-đồ) · [9. Kết quả ROP và ảnh đáy mắt](#9-kết-quả-rop-và-ảnh-đáy-mắt) · [10. Trạng thái của trang](#10-trạng-thái-của-trang) · [11. Chuyển động](#11-chuyển-động) · [12. Câu chữ và số](#12-câu-chữ-và-số) · [13. Tiếp cận](#13-tiếp-cận) · [14. Mẫu từng trang](#14-mẫu-từng-trang) · [15. Thêm một trang mới](#15-thêm-một-trang-mới) · [16. Kiểm tra](#16-kiểm-tra)

## 1. Nguyên tắc

Phong cách là **trang quản trị sáng, phẳng, ít khung**, theo hệ thiết kế của [shadcn-admin](https://github.com/satnaing/shadcn-admin): nền trắng, thang xám trung tính, thẻ viền mảnh bóng nhẹ, biểu tượng Lucide nét mảnh. Xanh nước biển dành cho nút chính, liên kết và biểu đồ. Cả hệ thống chỉ có năm họ màu lấy từ biển, xếp thành ba cặp đối nhau, mỗi họ một nghĩa ở mọi trang và mọi thứ có màu.

1. **Không lồng khung trong khung.** Trong thẻ, các phần tách nhau bằng khoảng trống và đường kẻ mảnh.
2. **Mỗi thẻ có một thứ nổi nhất**: con số hoặc câu trả lời, đậm 700. Những thứ khác lùi lại.
3. **Các thẻ cùng một hàng rộng bằng nhau.**
4. **Một màu, một nghĩa.** Thẻ số, biểu tượng trạng thái, thông báo, thanh và biểu đồ dùng chung năm họ màu ở mục 2. Không trang nào có màu riêng.
5. **Trang nào có số tổng thì mở đầu bằng cùng một hàng thẻ số** (`Grid` và `Stat`), mỗi thẻ có đúng một trong năm màu. Riêng trang tải ảnh để việc chính, là ô chọn ảnh, đứng trước; trang drift để câu trả lời đứng trước.

Trang trực tiếp là trang trình diễn nên giữ phong cách riêng ở phần nội dung: nền biển sáng, hình con mắt và biểu đồ sóng; khung bên ngoài giống mọi trang.

Khi vẻ đẹp và độ đúng mâu thuẫn, độ đúng thắng:

1. **Không dựng số.** Trang chỉ hiện số API trả về. Số chạy mượt giữa hai lần đọc thật, không tự dao động cho sinh động.
2. **Số không chắc phải nói là không chắc**, ngay cạnh con số: giả lập, chưa hiệu chỉnh, chưa xác nhận, có nhiễu.
3. **Chưa rõ không phải là không.** Nhãn thiếu, ô bị ẩn và số không đo được có cách hiện riêng, không thành "Không ROP" hay 0.
4. **Không chỉ dùng màu để phân biệt.** Luôn kèm hình, biểu tượng hoặc chữ.
5. **Màu trạng thái nói về hệ thống, không nói về bệnh.** Không họ màu nào nói về kết quả ROP: hình đặc hay rỗng nói có hay không, màu chỉ nói ai đưa ra, người hay mô hình.
6. **Ảnh đáy mắt là chính.** Ảnh nằm trên nền đen, không bị cắt, không có gì đè lên, trừ bản đồ nhiệt khi người dùng bật.

## 2. Màu

Mã màu chỉ viết trong `src/styles/tokens.css`. Bảng màu sẵn có của Tailwind đã tắt, nên `text-slate-500` không có tác dụng. Trong mã dùng tên: `bg-card`, `text-muted-foreground`, `var(--color-ocean-1)`. Nền tối là lớp `.dark` ở thẻ `html`, chỉ ghi lại những tên có giá trị khác.

### Năm họ màu, ba cặp đối nhau

Màu có nghĩa nhờ đứng cạnh màu ngược với nó. Năm họ xếp thành ba cặp, mỗi cặp trả lời một câu hỏi:

| Câu hỏi | Một bên | Bên kia | Đối nhau ở |
|---|---|---|---|
| Xong chưa? | vàng nắng: còn chờ, chưa có kết luận | xanh biển: máy đã làm | nóng và lạnh |
| Có ổn không? | đỏ san hô: hỏng, lệch, cần xem | xanh lục rong biển: ổn, dùng được | đỏ và lục |
| Ai? | biển ban ngày: mô hình, máy | biển đêm: con người, quyền, hồ sơ | sáng và tối |

| `tone` | Họ màu | Nghĩa, ở mọi trang | Lớp của thẻ | Bậc đậm, cho hình và biểu tượng | Ví dụ |
|---|---|---|---|---|---|
| `flow` | vàng nắng | chưa xong, đang chờ, chưa đủ để kết luận | `.tile-sand` | `waiting` | hàng đợi, ảnh của cửa sổ đang gom, phần hệ thống chưa thử |
| `model` | xanh biển ban ngày | việc máy đã làm, và thời gian, chi phí để làm; mô hình | `.tile-ocean` | `chart-1`; nút và liên kết cũng thuộc họ này | tổng số job, ảnh có dự đoán, độ trễ |
| `alert` | đỏ san hô | lỗi, vượt ngưỡng, cảnh báo thật | `.tile-coral` | `warning` cho hình, `error` cho chữ | job lỗi, drift đang báo, điều nên xem |
| `good` | xanh lục rong biển | đã kiểm và ổn, dùng được, còn đủ | `.tile-kelp` | `success` | 0 job lỗi, MongoDB đang chạy, ảnh đang dùng, còn ngân sách ε |
| `people` | biển đêm | con người, quyền, đơn vị, nhật ký, nguồn gốc dữ liệu | `.tile-deep` | `people` | tài khoản, lượt khám, việc đã ghi, phiên bản dữ liệu |

- **Mọi thẻ một con số có đúng một màu.** `Stat` bắt buộc có `tone`.
- **Hai loại màu.** `flow`, `model`, `people` đi theo chủ đề nên không đổi khi số về 0: thẻ "Đang chờ" luôn vàng. `alert` và `good` là lời kết luận nên đổi theo số.
- **Chưa kiểm được thì không xanh lục.** `alarm(n, known)` trả về đỏ khi n lớn hơn 0, xanh lục khi bằng 0 và đã có gì để kiểm, vàng khi chưa có gì để kiểm. `verdict` làm vậy với một kết luận. Đơn vị chưa theo dõi drift, hay job chưa cái nào chạy xong, là vàng chứ không phải ổn.
- Độ trễ, thời gian và chi phí là số đo, không phải lời khen, nên là `model`, không phải `good`.
- Thẻ chứa bảng, biểu đồ hay biểu mẫu thì trắng (`Card` không có `kind`), ở trang trực tiếp là `.glass`. Hai ngoại lệ là thẻ trả lời câu hỏi chính của trang: kết luận ở trang drift và ngân sách ε.
- Thẻ ở trang chính có chủ đề cố định thì mang màu của trang nó dẫn tới (`THEMES` trong `Glance.tsx`). Thẻ nói kết quả (hạ tầng, bảo mật, drift) chỉ có màu khi đã đọc được số; đọc không được thì vàng.
- Chi tiết ảnh không có thẻ màu: trang đó nói về kết quả ROP.
- Khóa một tài khoản hay đơn vị là việc cố ý, không phải lỗi, nên trạng thái màu xám.
- Màu luôn đi cùng tên thẻ, biểu tượng và chữ, không thay cho chúng. "Dự đoán có ROP" ở trang trực tiếp là số việc của mô hình nên mang màu `model`.
- Trong `.tile`, chữ, biểu tượng, đường kẻ và thanh đều đổi sang `ink`; trong `.tile-deep` thì đổi sang trắng. Component đặt trong thẻ màu không cần sửa gì. Viền bàn phím của thẻ bấm được vẽ vào phía trong thẻ: vẽ ra ngoài thì chìm vào nền trang.
- Màu duy nhất nằm ngoài năm họ là thang Grad-CAM, vì nó được tô sẵn lên ảnh ở máy chủ.
- `tests/tokens.test.ts` tính lại khi đổi màu: năm màu thẻ, và sáu màu của biểu đồ (năm bậc đậm và màu xám) ở cả hai nền, phân biệt được từng đôi cả với người mù màu đỏ hoặc xanh lá; bậc đậm phải cùng sắc với màu thẻ. Vì vậy lục ngả xanh ngọc và đỏ ngả hồng: đỏ tươi cạnh lục tươi thì người mù màu lục không phân biệt được.

### Nền, chữ và viền

| Tên | Nền sáng | Nền tối | Dùng cho |
|---|---|---|---|
| `sidebar` | `#ffffff` | `#020618` | nền ngoài cùng, dưới thanh bên và quanh tấm nội dung; cùng màu với tấm, tấm tách ra nhờ viền và bóng |
| `background` | `#ffffff` | `#020618` | tấm nội dung, thanh đầu trang |
| `card` | `#ffffff` | `#060d1f` | thẻ, bảng, ô nhập |
| `card-foreground` | `#020618` | `#f8fafc` | chữ trên `card` |
| `foreground` | `#020618` | `#f8fafc` | chữ chính |
| `muted-foreground` | `#3e4c64` | `#b4c0d1` | chữ phụ, tên cột, nhãn trục, biểu tượng phụ |
| `popover` | `#ffffff` | `#0f172b` | menu thả xuống, hộp tìm nhanh, hộp hỏi lại |
| `popover-foreground` | `#020618` | `#f8fafc` | chữ trên `popover` |
| `muted` | `#f1f5f9` | `#1d293d` | ô biểu tượng, khung nhóm nút, rãnh của thanh, khung chờ, dòng đang trỏ trong bảng |
| `border` | `#e2e8f0` | `#1e293c` | đường kẻ và viền của thẻ, bảng; chỉ để chia chỗ nên không cần đủ tương phản |
| `input` | `#75849d` | `#6d7d96` | viền ô nhập và ô chọn, viền thẻ bấm được khi trỏ vào, thanh cuộn |
| `ring` | `#1577c9` | `#4ba3f2` | viền khi chọn bằng bàn phím |
| `overlay` | `#020618` | `#000000` | lớp phủ sau hộp thoại và menu trên màn hình nhỏ, 50% |

### Hành động

| Tên | Nền sáng | Nền tối | Dùng cho |
|---|---|---|---|
| `primary` | `#005b96` | `#86c8fc` | nút chính, ô biểu tượng của hệ thống, trang đang xem ở chân bảng |
| `primary-hover` | `#004d7f` | `#a3d5fc` | nút chính khi trỏ vào |
| `primary-active` | `#00406b` | `#c2e3fd` | nút chính khi nhấn |
| `primary-foreground` | `#ffffff` | `#07202f` | chữ trên nền `primary` |
| `link` | `#004d7f` | `#86c8fc` | liên kết, luôn có gạch chân |
| `accent` | `#f1f5f9` | `#1d293d` | trang đang mở trong menu, nút phụ và dòng menu khi trỏ vào |
| `accent-foreground` | `#0f172b` | `#f8fafc` | chữ trên `accent` |

### Thẻ màu và trang trực tiếp

Mỗi ô chuyển sắc đi từ màu 1 tới màu 2. Chữ trên các ô sáng luôn là `ink`, kể cả ở nền tối: chữ trắng trên các màu này không đủ tương phản. Riêng thẻ biển đêm và biểu đồ theo phút nền đậm thì chữ trắng.

| Tên | Nền sáng | Nền tối | Dùng cho |
|---|---|---|---|
| `sea-1` | `#d9eefa` | `#12344c` | nền biển của trang trực tiếp, trên cùng |
| `sea-2` | `#f4fafe` | `#0c1f30` | nền biển, dưới cùng |
| `ink` | `#030a16` | như sáng | chữ trên mọi ô chuyển sắc và bốn bậc nhạt của bảng nhiệt, ở cả hai nền |
| `ocean-1` | `#7dc4fb` | như sáng | thẻ `model`, đường "Có dự đoán" ở biểu đồ theo phút |
| `ocean-2` | `#4ba3f2` | như sáng | cuối dải |
| `sand-1` | `#ffe58a` | như sáng | thẻ `flow`, đường "Gửi vào" ở biểu đồ theo phút |
| `sand-2` | `#ffc21a` | như sáng | cuối dải |
| `kelp-1` | `#a8f7dc` | như sáng | thẻ `good`, điểm sáng khi không có cảnh báo |
| `kelp-2` | `#2fe0ab` | như sáng | cuối dải |
| `coral-1` | `#ff9b98` | như sáng | thẻ `alert`, khi có lỗi hoặc cảnh báo thật; không bao giờ là kết quả ROP |
| `coral-2` | `#ff6a63` | như sáng | cuối dải, điểm sáng khi có cảnh báo |
| `deep-1` | `#2c3f86` | như sáng | thẻ `people` |
| `deep-2` | `#16204f` | như sáng | cuối dải |
| `deep-foreground` | `#ffffff` | như sáng | chữ và biểu tượng trên thẻ `people` |
| `deep-muted` | `#dbe4fb` | như sáng | chữ phụ trên thẻ `people` |
| `wave-1` | `#072a42` | như sáng | biểu đồ theo phút, góc đậm |
| `wave-2` | `#0a3f5f` | như sáng | biểu đồ theo phút, góc nhạt |
| `wave-foreground` | `#ffffff` | như sáng | chữ trên biểu đồ theo phút |

### Trạng thái của hệ thống

Là bậc đậm của các họ màu ở trên.

| Tên | Nền sáng | Nền tối | Dùng cho |
|---|---|---|---|
| `waiting` | `#b37600` | `#ffc21a` | biểu tượng đang chờ, vòng xoay khi đang chạy, phần chưa xong của cột; không tô chữ |
| `success` | `#089a62` | `#4ee6b5` | biểu tượng ổn, cột và thanh trong ngưỡng; không tô chữ |
| `success-soft` | `#ecfdf7` | `#0a2a24` | nền thông báo xong |
| `warning` | `#c0152f` | `#ff6159` | biểu tượng cảnh báo, cột và thanh lỗi hoặc vượt ngưỡng; không tô chữ |
| `warning-soft` | `#fff4f3` | `#2e161b` | nền cảnh báo |
| `error` | `#a00f28` | `#ffccd0` | biểu tượng và chữ báo lỗi |
| `error-soft` | `#fff1f2` | `#3a1820` | nền báo lỗi |

### Dữ liệu

| Tên | Nền sáng | Nền tối | Dùng cho |
|---|---|---|---|
| `people` | `#24336f` | `#c3ceff` | nhãn do người ghi, cột đếm số người |
| `photo` | `#000000` | như sáng | nền sau ảnh đáy mắt |
| `photo-foreground` | `#ffffff` | như sáng | chữ trên nền ảnh khi chưa có ảnh |
| `chart-1` | `#1577c9` | `#4ba3f2` | việc máy đã làm: cột job xong, cung tròn, dự đoán của mô hình |
| `heat-1` | `#e3f1fe` | như sáng | bảng nhiệt, thấp nhất |
| `heat-2` | `#bcdffd` | như sáng | bậc 2 |
| `heat-3` | `#7dc4fb` | như sáng | bậc 3 |
| `heat-4` | `#4ba3f2` | như sáng | bậc 4 |
| `heat-5` | `#005b96` | như sáng | bậc 5; từ đây chữ đổi sang `heat-on-dark` |
| `heat-6` | `#003d66` | như sáng | bảng nhiệt, cao nhất |
| `heat-on-dark` | `#ffffff` | như sáng | chữ trên hai bậc đậm |
| `cam-1` | `#172554` | như sáng | Grad-CAM, ít ảnh hưởng nhất |
| `cam-2` | `#1d4ed8` | như sáng | bậc 2 |
| `cam-3` | `#0ea5e9` | như sáng | bậc 3 |
| `cam-4` | `#67e8f9` | như sáng | Grad-CAM, nhiều ảnh hưởng nhất |

Bốn màu `cam-*` phải giống `COLORS` trong `services/inference/gradcam.py`, vì lớp màu được tô sẵn lên ảnh ở máy chủ. Hai đường `sand-1` và `ocean-1` của biểu đồ theo phút đã được kiểm với người mù màu đỏ và xanh lá.

### Tương phản đo được

Chữ cần từ **7 lần** (mức AAA của WCAG), hình, biểu tượng và viền của ô nhập cần từ 3 lần, ở cả hai nền. Số dưới đây làm tròn xuống. `waiting`, `success` và `warning` không đủ 7 lần nên chỉ tô biểu tượng, chữ bên cạnh dùng `foreground`.

| Chữ hoặc hình | Trên nền | Nền sáng | Nền tối |
|---|---|---|---|
| `foreground` | `sidebar` | 20,1 | 19,2 |
| `foreground` | `card` | 20,1 | 18,4 |
| `foreground` | `accent` | 18,3 | 13,9 |
| `muted-foreground` | `sidebar` | 8,6 | 10,9 |
| `muted-foreground` | `card` | 8,6 | 10,5 |
| `muted-foreground` | `muted` | 7,9 | 7,9 |
| `muted-foreground` | `accent` | 7,9 | 7,9 |
| `muted-foreground` | `sea-1` | 7,2 | 7,0 |
| `link` | `card` | 8,8 | 10,7 |
| `link` | `sidebar` | 8,8 | 11,2 |
| `link` | `error-soft` | 8,0 | 8,7 |
| `primary-foreground` | `primary` | 7,1 | 9,2 |
| `primary-foreground` | `primary-active` | 10,7 | 12,4 |
| `ink` | `ocean-2` | 7,3 | 7,3 |
| `ink` | `sand-2` | 12,2 | 12,2 |
| `ink` | `kelp-2` | 11,6 | 11,6 |
| `ink` | `coral-2` | 7,0 | 7,0 |
| `deep-foreground` | `deep-1` | 9,7 | 9,7 |
| `deep-muted` | `deep-1` | 7,6 | 7,6 |
| `wave-foreground` | `wave-2` | 11,1 | 11,1 |
| `sand-1` | `wave-2` | 8,9 | 8,9 |
| `ocean-1` | `wave-2` | 5,9 | 5,9 |
| `error` | `error-soft` | 7,3 | 11,1 |
| `waiting` | `card` | 3,8 | 11,9 |
| `success` | `success-soft` | 3,4 | 9,7 |
| `warning` | `warning-soft` | 5,7 | 5,6 |
| `people` | `card` | 11,8 | 12,5 |
| `waiting` | `muted` | 3,4 | 9,0 |
| `success` | `muted` | 3,2 | 9,2 |
| `warning` | `muted` | 5,6 | 4,9 |
| `input` | `card` | 3,7 | 4,6 |
| `input` | `sea-1` | 3,1 | 3,0 |
| `ring` | `card` | 4,6 | 7,2 |
| `ring` | `accent` | 4,2 | 5,4 |
| `chart-1` | `card` | 4,6 | 7,2 |
| `chart-1` | `muted` | 4,2 | 5,4 |

## 3. Chữ

Font Inter, bốn độ đậm 400, 500, 600, 700, đóng gói trong bản build. Không tải font từ máy chủ khác.

| Vai trò | Cỡ | Đậm | Cách viết |
|---|---|---|---|
| Tên trang (`h1`) | 1,5rem | 700 | `PageHead` |
| Con số chính của trang trực tiếp | 3,75rem | 700 | `value text-6xl` |
| Số trong cung tròn | 2,5rem | 700 | `Dial` |
| Số của một thẻ | 1,75rem | 700 | `Stat`, `Glance`, `Tile` |
| Câu trả lời của trang (`h2`) | 1,25rem | 700 | trạng thái drift, lượt khám đang chọn, kết quả của ảnh |
| Tiêu đề thẻ có bảng hay biểu đồ (`h2`) | 1rem | 600 | `CardHead` |
| Tên của thẻ một con số (`h2`) | 0,875rem | 500 | `Stat` |
| Tên dòng, mắt xích (`h3`) | 0,875rem | 600 | `h3` thường |
| Chữ thường | 0,875rem | 400; giá trị trong `Fact` là 500 | mặc định, mỗi dòng tối đa 75 ký tự |
| Bảng, nút, thanh bên, ghi chú, tên cột, trạng thái | 0,875rem | 400 hoặc 500 | `text-sm`, `.note`, `.name` |
| Nhãn trong biểu đồ | 13px thật trên màn hình | 400 | `.plot text`, hình vẽ theo `useWidth` |

- Mỗi trang thường chỉ có bốn cỡ: 14, 16, 24, 28px. Các cỡ cách nhau rõ; hai cỡ sát nhau như 14 và 15 làm chữ trông lệch mà không ai thấy thứ bậc. Muốn nhấn trong cùng một cỡ thì đổi độ đậm hoặc màu.
- Con số to gấp đôi chữ quanh nó (28 trên 14). shadcn-admin dùng 24 trên 12, nhưng 12px quá nhỏ với dấu tiếng Việt.
- Chữ nhỏ nhất là 14px, riêng nhãn trong biểu đồ là 13px. `text-xs` và `text-sm` đều là 14px.
- Chỉ dùng độ đậm 700 cho tên trang, câu trả lời và con số. Tiêu đề 600, còn lại 400 hoặc 500.
- Số trong bảng, trong thẻ và số có thể thay đổi thêm lớp `.num` để mọi chữ số rộng bằng nhau.
- Chỉ thu khoảng cách chữ 2% ở chữ lớn; thu nhiều hơn thì dấu tiếng Việt chạm nhau. Không viết hoa toàn bộ.

### Thứ tự chữ trong một thẻ

Mọi thẻ đọc từ trên xuống, chữ sát lề trái:

1. Tên của thẻ hoặc của giá trị. Biểu tượng, nếu có, nằm ở góc phải cùng dòng và màu xám.
2. Con số hoặc câu trả lời, to và đậm nhất thẻ.
3. Đơn vị hoặc giải thích, màu phụ, nằm ở dòng riêng dưới con số.
4. Trạng thái (`Status`), rồi tới hình hoặc thanh.

Nguồn gốc của số (`Origin`) đứng ngay sau con số, trên cùng dòng, như một đơn vị đo. Không đóng khung, không tô nền quanh một hai chữ: khung chỉ dành cho thứ bấm được.

Không đặt tên ở dưới số, không lặp một ý bằng cả câu lẫn nhãn. Ngoại lệ: cung tròn đặt số trong lòng và căn giữa; danh sách tỉ lệ đặt phần trăm ở mép phải để so theo cột.

## 4. Khoảng cách, bo góc, bóng

Khoảng cách theo thang 4px của Tailwind, ưu tiên 8, 16, 24. Thứ thuộc về nhau thì gần, thứ khác nhau thì xa: từ con số tới đơn vị 4px, từ tên tới con số 16px, từ đầu thẻ tới nội dung 24px. Khoảng cách tăng dần theo mức độ rời nhau nên không cần thêm đường kẻ.

| Chỗ | Giá trị |
|---|---|
| Giữa các thẻ | 16px; giữa các nhóm ở trang quản trị 24px |
| Lề trong thẻ | 16px; từ 640px là 24px; mọi thẻ như nhau |
| Lề của tấm nội dung | 16px; từ 640px là 24px |
| Dưới tên trang và dưới đầu thẻ | 24px |
| Tên thẻ tới con số; con số tới đơn vị; đơn vị tới trạng thái | 16px; 4px; 16px |
| Mục ở thanh bên | cao 32px, lề 8px, biểu tượng cách chữ 8px |
| Quanh tấm nội dung | 8px; dưới 768px tấm chiếm cả màn hình, không viền |
| Thanh bên | rộng 256px, thu gọn còn 52px (màn hình cảm ứng 60px) |
| Thanh đầu trang | cao 64px |
| Nút, ô nhập, ô chọn | cao 36px; nút nhỏ 32px; màn hình cảm ứng 44px |

| Tên | Giá trị | Dùng cho |
|---|---|---|
| `--radius-sm` | `6px` | mục trong menu, ô rất nhỏ |
| `--radius-md` | `8px` | nút, ô nhập, ô chọn, mục ở thanh bên |
| `--radius-lg` | `10px` | bảng đứng riêng, thông báo, khung nhóm nút, ô biểu tượng |
| `--radius-xl` | `14px` | thẻ, tấm nội dung, hộp thoại, khối nền biển |
| `--shadow-card` | `0 1px 3px rgba(2, 6, 24, 0.1), 0 1px 2px -1px rgba(2, 6, 24, 0.1)` | thẻ, tấm nội dung, nút |
| `--shadow-float` | `0 4px 6px rgba(2, 6, 24, 0.05), 0 12px 32px rgba(2, 6, 24, 0.14)` | thứ nằm đè lên trang: menu, hộp thoại, thanh bên trên màn hình nhỏ |
| `--shadow-glass` | `0 6px 24px rgba(3, 105, 161, 0.08)` | thẻ trong ở trang trực tiếp |

Chỉ ảnh đại diện tài khoản và thanh tỉ lệ được bo tròn hết cỡ. Góc của khối bên trong không lớn hơn góc của khối bọc ngoài.

## 5. Nền và khung

| Lớp hoặc thứ | Trông thế nào | Dùng khi |
|---|---|---|
| nền ngoài cùng | `sidebar`, không viền | dưới thanh bên |
| tấm nội dung | `background`, viền mảnh, bo góc | chứa thanh đầu trang và mọi nội dung |
| `Card` | `card`, viền mảnh, bóng rất nhẹ | mọi nhóm nội dung |
| bảng đứng riêng | viền mảnh, không cần thẻ bọc ngoài | bảng là nội dung chính của trang, có bộ lọc ngay phía trên |
| bảng trong thẻ | không viền, chữ thẳng lề với tiêu đề thẻ | bảng là một phần của thẻ |
| danh sách | các dòng cách nhau bằng đường kẻ | `Rows` |
| `.topbar` | nền tấm nội dung, dính trên cùng | đường kẻ dưới chỉ hiện khi đã cuộn |
| `.sea` | dải xanh biển nhạt từ trên xuống | nền của khối chính ở trang trực tiếp |
| `.glass` | `card` 65%, bóng mỏng | thẻ có hình hoặc danh sách, nằm trên `.sea` |
| `.tile .tile-sand` | dải vàng nắng | `tone="flow"` |
| `.tile .tile-ocean` | dải xanh biển | `tone="model"` |
| `.tile .tile-kelp` | dải xanh lục | `tone="good"` |
| `.tile .tile-coral` | dải đỏ san hô | `tone="alert"` |
| `.tile .tile-deep` | dải xanh đêm, chữ trắng | `tone="people"` |
| `.tile-wave` | biển sâu, chữ trắng | biểu đồ theo phút |
| `.stripes` | màu `warning` có sọc trắng | phần lỗi trong biểu đồ job, bước lỗi hoặc tự dừng trong lịch sử pipeline |
| `.spend` | sọc chéo đậm | phần ngân sách sắp bị trừ, khi xem trước |

Nền biển và thẻ trong chỉ có ở trang trực tiếp.

## 6. Bố cục

- Đã đăng nhập: thanh bên bên trái; bên phải là tấm nội dung, có thanh đầu trang dính trên cùng, rồi tới tên trang, nội dung và dòng cuối. Chưa đăng nhập: không có thanh bên, chỉ có trang đăng nhập với một thẻ ở giữa.
- Thanh đầu trang, từ trái sang: nút thu gọn thanh bên, ô tìm nhanh; bên phải là nút đổi nền và tài khoản. Thanh bên: tên hệ thống và đơn vị ở trên, rồi các trang theo nhóm.
- Dòng cuối luôn là "Dữ liệu công khai đã khử định danh, người dùng mô phỏng. Không dùng để chẩn đoán."
- Nội dung rộng tối đa 1344px, căn giữa tấm.
- Hàng thẻ một con số đứng trên, biểu đồ và danh sách ở giữa, bảng dài ở dưới. Trang drift và trang ảnh thì câu trả lời đứng trước, bằng chứng đứng ngay cạnh.
- Thứ tự trong mã trùng thứ tự nhìn thấy. Ngoại lệ duy nhất là trang trực tiếp khi đủ ba cột: hình con mắt và số chính đứng giữa nhưng đọc trước, vì đó là câu trả lời của trang. Thứ tự phím Tab không bị ảnh hưởng, vì hai cột bên không có nút hay liên kết.
- Không trang nào cuộn ngang; bảng và biểu đồ rộng thì cuộn trong khung của mình.

Mốc xếp cột đo theo **bề rộng phần nội dung** (`@container/content`), không theo màn hình, vì thanh bên mở hay thu gọn làm phần nội dung đổi gần 200px. Chỉ khung trang và lề dùng mốc theo màn hình.

| Mốc | Bề rộng nội dung | Thay đổi |
|---|---|---|
| mặc định | dưới 576px | một cột |
| `@xl/content` | 576px | ô số thành hàng, sự thật của ảnh và lượt khám thành hàng |
| `@2xl/content` | 672px | hai cột cho thẻ nhỏ; trang ảnh chia đôi |
| `@min-[54rem]/content` | 864px | đủ cột ở trang chính, drift, thống kê chung, tải ảnh, chi tiết ảnh và quản trị. Đủ rộng trên màn hình 1280px khi thanh bên đang mở |
| `@3xl/content` | 768px | trang bảo mật: trạng thái sang cột bên phải |
| `@4xl/content` | 896px | dòng thời gian: lượt đang chọn cạnh bảng ảnh |
| `@min-[60rem]/content` | 960px | danh sách đơn vị thành ba cột |
| `@min-[62rem]/content` | 992px | trang trực tiếp đủ ba cột |
| `md` (màn hình) | 768px | thanh bên hiện cố định; nhỏ hơn thì trượt ra từ trái |

Thẻ một con số không cần mốc: `Grid` tự chia cột, mỗi thẻ rộng từ 248px, nên màn hình 1440px có bốn thẻ một hàng.

## 7. Component

Phần lớn component ở `src/components/ui/` lấy từ shadcn-admin và shadcn/ui (giấy phép MIT, xem `LICENSE-shadcn-admin` và `LICENSE-shadcn-ui`), đã bỏ phần không dùng, đổi màu theo token và đổi chữ sang tiếng Việt.

### Khung trang (`src/components/layout/`)

| Tên | Dùng cho | Ghi chú |
|---|---|---|
| `Shell` | khung của mọi trang | đặt tên cửa sổ và đưa tiêu điểm về nội dung khi chuyển trang |
| `AppSidebar` | thanh bên | trên cùng là tên hệ thống và đơn vị, bấm để về trang chính; dưới là các trang theo nhóm |
| `Account` | tài khoản ở góc phải | hai chữ đại diện lấy từ tên (`initials`); bấm vào thấy tên, mã và nút đăng xuất |
| `QuickSearch` | tìm nhanh, Ctrl+K | mở trang, đổi nền, đăng xuất; chỉ có trang tài khoản được phép xem |
| `ThemeSwitch` | nền sáng, nền tối, theo máy | nhớ trên máy; `index.html` chọn nền trước khi vẽ để không nháy |

Tên, nhóm, biểu tượng, mô tả và quyền của từng trang khai báo một lần ở `src/lib/pages.ts`. Chỉ hiện trang tài khoản có quyền; API mới là nơi chặn quyền. Trang hiện tại có nền `accent`, chữ đậm 500 và `aria-current`. Khi thanh bên thu gọn, trỏ vào biểu tượng thì hiện tên trang.

Biểu tượng lấy từ Lucide, 16px ở mọi chỗ, 20px ở chuỗi truy vết và ô thả ảnh. Biểu tượng của trang (`src/lib/pages.ts`) cũng là biểu tượng của thẻ ở trang chính. Biểu tượng đứng một mình phải có `aria-label`; đứng cạnh chữ thì `aria-hidden`.

### Thẻ (`src/components/Card.tsx`)

| Tên | Dùng cho | Ghi chú |
|---|---|---|
| `Card` | mọi thẻ | `kind` là một màu trong `TONES`, hoặc `glass` ở trang trực tiếp; `turn` (thứ tự hiện ra) chỉ dùng ở trang trực tiếp. Thẻ bấm được thì viền đậm lên khi trỏ vào |
| `CardHead` | đầu của thẻ có bảng, biểu đồ hay danh sách | `title`, `about` là một câu ngay dưới, `side` là liên kết hoặc bộ chọn ở bên phải |
| `Stat` | thẻ một con số | tên và biểu tượng, số, nguồn gốc, đơn vị, trạng thái; `tone` bắt buộc, là chủ đề của số. Số đếm lỗi hay cảnh báo thì `tone={alarm(n, known)}`, với `known` là đã có gì để kiểm |
| `Grid` | hàng thẻ ngang nhau | mọi cột rộng bằng nhau; hàng cuối thiếu thẻ thì để trống. Trang Hạ tầng có đúng năm phần nên chia ba rồi hai cho kín hàng |
| `Rows` | danh sách trong thẻ | các dòng cách nhau bằng đường kẻ |
| `Chip` | biểu tượng trong ô vuông bo góc, hoặc hai chữ đại diện trong vòng tròn | chỉ để trang trí, luôn `aria-hidden` |
| `Dial` | một giá trị trên thang có hai đầu rõ ràng | `mark` vẽ vạch ngưỡng. `label` đọc đủ giá trị, thang và ngưỡng. Ở nhịp dự đoán, đầu thang là số tròn trên phút cao nhất nên có thể đổi |
| `Meter` | một phần của tổng, vẽ thành thanh ngang | cửa sổ đang gom, ngân sách ε. `spend` vẽ sọc phần sắp mất đi |
| `Num` | số cập nhật liên tục | chạy từ số cũ tới số mới trong 0,6 giây |
| `Eye` | hình minh họa | trang nào dùng cũng ghi "Hình minh họa" bên dưới |

### Chung (`src/components/Common.tsx`, `src/components/Gate.tsx`)

| Tên | Dùng cho | Ghi chú |
|---|---|---|
| `PageHead` | tên trang | `about`: một đoạn ngắn. `back`: đường về trang trước. `side`: bộ chọn áp dụng cho cả trang |
| `Notice` | trạng thái của hệ thống | `neutral`, `success`, `warning`, `error`; đặt cạnh phần bị ảnh hưởng. Chỉ `error` được đọc lên ngay |
| `Status` | trạng thái viết ngắn | biểu tượng rồi tới chữ, không khung không nền. Bình thường là dấu tích xanh lục, đang chờ là đồng hồ cát vàng, chưa có gì hoặc đã tắt là vòng rỗng xám, cần xem là tam giác đỏ, lỗi là dấu nhân đỏ sẫm; `busy` thì xoay. Câu dài hoặc cần làm gì tiếp thì dùng `Notice` |
| `Segments` | khung của nhóm nút chọn một, nền `muted` | chứa các `Button` `segment`; bắt buộc có `aria-label` |
| `Problem` | lỗi từ API | tự đổi mã lỗi thành câu tiếng Việt; hết phiên thì có đường tới trang đăng nhập |
| `Rop` | kết quả ROP | hình rồi tới chữ; `of` là `label` (tròn) hoặc `prediction` (vuông); xem mục 9 |
| `RopShape` | riêng phần hình của `Rop` | chú thích của dòng thời gian |
| `Origin` | nguồn gốc của con số | "Giả lập", "Chưa hiệu chỉnh", "Chưa xác nhận", "Có nhiễu". Chữ thường màu phụ, gạch chân chấm, trỏ vào thì hiện giải thích |
| `Fact` | một điều đã biết và tên của nó | tên màu phụ ở trên, giá trị ở dưới, không khung; nằm trong `dl` |
| `Loading` | đang tải | đặt chiều cao gần với khối đầu tiên sẽ hiện; người dùng trình đọc màn hình nghe "Đang tải…" |
| `Confirm` | nút của việc có hậu quả | nằm ở `Confirm.tsx`. Hỏi lại, giữ nguyên câu hỏi dù số trên trang đổi, nói rõ điều gì sẽ đổi rồi mới làm; lỗi thì hộp vẫn mở và nói lý do; xong thì tiêu điểm về đầu nội dung |
| `Gate` | bọc mọi trang trừ trang chính và trang đăng nhập | lo việc chưa đăng nhập, không có quyền và đang kiểm tra phiên |

### Bảng và liên kết

| Tên | Dùng cho | Ghi chú |
|---|---|---|
| `DataTable` | bảng nhiều dòng | bấm tiêu đề cột để sắp xếp, giá trị thiếu luôn xếp cuối; sắp xếp thì về trang đầu; quá 20 dòng thì chia trang và giữ nguyên trang khi số được đọc lại |
| `Pager` | chân của bảng nhiều trang | `label` là tên của bảng; số trang đầu, cuối, đang xem và hai trang cạnh nó; nút đầu và cuối dùng `aria-disabled` để không mất tiêu điểm |
| `Link` | liên kết trong trang web | viết như địa chỉ thường, `/image/?id=…`; chuyển trang không tải lại |
| `Go` | chuyển trang tự động | sang địa chỉ khác ngay khi được vẽ, thay địa chỉ cũ trong lịch sử nên nút Quay lại không bị kẹt |

### Điều khiển (`src/components/ui/`)

| Tên | Dùng cho | Ghi chú |
|---|---|---|
| `Button` `default` | việc chính của khối | nền `primary`; mỗi khối một nút |
| `Button` `outline` | việc phụ, việc lặp lại ở từng dòng, nút trên thanh đầu trang | nền thẻ, viền mảnh |
| `Button` `ghost` | nút chỉ có biểu tượng, và nút tài khoản | |
| `Button` `segment` | chọn một trong vài cách xem | đặt trong `Segments`, cỡ `segment`; đang chọn thì nổi lên như một thẻ nhỏ |
| `NativeSelect` | chọn một trong nhiều mục | luôn có nhãn; dùng ô chọn của trình duyệt nên chạy tốt trên điện thoại |
| `Table` | bảng ngắn, không cần sắp xếp | bắt buộc có `label`; đứng riêng thì có viền, trong `Card` thì không; `tall` cho bảng dài: cuộn trong khung và giữ hàng tiêu đề; cột số thêm `num` |
| `Input` | ô gõ chữ | luôn có nhãn |
| `AlertDialog` | nền của `Confirm` | không dùng trực tiếp |
| `Alert` | nền của `Notice` | không dùng trực tiếp |
| `Skeleton` | nền của `Loading` | không dùng trực tiếp, trừ khung chờ nhiều phần của trang chi tiết ảnh |
| `Sidebar` | nền của `AppSidebar` | Ctrl+B để thu gọn hay mở, nhớ trên máy |
| `Sheet` | thanh bên trên màn hình nhỏ | đóng bằng Esc, bấm ra ngoài hoặc chọn trang |
| `DropdownMenu` | menu tài khoản, menu đổi nền | |
| `Command` | nền của `QuickSearch` | |
| `Tooltip` | tên trang khi thanh bên thu gọn | không đặt điều quan trọng chỉ ở đây |

Trên màn hình cảm ứng, nút, ô chọn, mục menu và ô nhập cao ít nhất 44px.

### Ô số trực tiếp (`src/features/live/LiveCards.tsx`)

| Tên | Dùng cho |
|---|---|
| `Tile` | ô có tên, hình nhỏ, số và chú thích |
| `Bars` | cột nhỏ theo phút; cột cuối nhạt vì phút đó đang chạy |
| `DelayScale` | vị trí trên thang logarit từ 0,5 giây tới 10 phút |
| `Shares` | danh sách tỉ lệ kèm thanh |
| `Wave` | biểu đồ theo phút: hai đường cùng thang trên nền biển sâu |

## 8. Biểu đồ

### Màu trong biểu đồ

Màu của một cột hay thanh luôn trả lời một câu hỏi, không để trang trí. Chọn màu theo câu hỏi của hình:

| Hình hỏi gì | Màu | Ở đâu |
|---|---|---|
| Việc kết thúc thế nào? | xong `chart-1`, chưa xong `waiting`, lỗi `warning` có sọc, đã hủy `input` | số job mỗi ngày |
| Có vượt ngưỡng không? | trong ngưỡng `success`, vượt `warning` | PSI theo cửa sổ, so các đặc trưng |
| Lệch ở chỗ nào? | phần trùng `chart-1`, phần nhiều hơn mốc `warning` nếu đặc trưng đó vượt ngưỡng | phân bố ở trang drift |
| Cách nào tốt hơn? | cho kết quả sai `warning`, đã đối chiếu và đúng `success`; chưa đối chiếu thì nhanh nhất `chart-1`, còn lại `input` | các lần đo tốc độ |
| Ai đưa ra? | người `people`, mô hình `chart-1` | dòng thời gian, mọi kết quả ROP |
| Có bao nhiêu người? | `people` | bệnh nhân theo tháng |
| Vào bao nhiêu, ra bao nhiêu? | gửi vào `sand-1`, có dự đoán `ocean-1` | ảnh theo phút |
| Nhiều hay ít? | một sắc xanh biển, đậm là nhiều, có thang ghi hai đầu | bảng nhiệt |

- Ý của màu cũng phải đọc được không cần màu: chú giải, vạch ngưỡng, sọc, dấu ▲ hoặc chữ.
- Điểm có ROP không tô đỏ hay xanh lục: đó là số của mô hình, không phải lời khen chê.

### Cách vẽ

Không dùng thư viện biểu đồ, khác với shadcn-admin (Recharts): các hình ở đây phải vẽ được ngưỡng riêng, phút chưa trọn, số thiếu và số có nhiễu. Biểu đồ có trục vẽ bằng SVG với các lớp `.plot` trong `src/styles/index.css` và theo bề rộng thật của khung (`src/lib/width.ts`), nên chữ luôn đúng 13px; hẹp quá thì khung cuộn ngang. Cung tròn, cột nhỏ và biểu đồ theo phút là SVG riêng. Cột ngang, thanh tỉ lệ và bảng nhiệt là HTML.

| Câu hỏi | Hình | Ở đâu |
|---|---|---|
| Đang ở đâu trên thang? | cung tròn | nhịp dự đoán, điểm có ROP |
| Đã được bao nhiêu trên tổng? | thanh ngang | cửa sổ đang gom, ngân sách ε |
| Vượt ngưỡng bao nhiêu lần, khi mỗi thứ có ngưỡng riêng? | thanh ngang chung một vạch ngưỡng | so ba đặc trưng của drift |
| Thay đổi thế nào theo thời gian? | đường | ảnh theo phút |
| Mỗi đợt riêng một số, so với một ngưỡng? | cột đứng, ngưỡng là nét đứt nằm trên cột | PSI theo cửa sổ |
| Hai phân bố khác nhau ra sao? | cột ngang và vạch so sánh | drift |
| Hai chiều cùng lúc? | bảng nhiệt | thống kê chung |
| Số đếm có sai số? | cột có râu | bệnh nhân theo tháng |
| Diễn biến một bệnh nhân? | điểm theo giai đoạn | dòng thời gian |

- Một hình chỉ có một trục đứng. Hai đại lượng khác đơn vị thì vẽ hai hình.
- Cột đứng và thanh ngang luôn bắt đầu từ 0, bo góc nhẹ. Cột rộng tối đa 30px.
- Đường dày 2px, lưới mờ, ngưỡng là nét đứt có ghi số. Phút hoặc cửa sổ đang chạy vẽ nét đứt hay nhạt đi vì chưa đủ số.
- Chữ trong hình dùng màu chữ, không dùng màu của chuỗi, kể cả ở biểu đồ theo phút.
- Có hai phần trở lên thì ghi tên từng phần, và chỉ ghi những phần đang có. Cần thêm màu thì kiểm với người mù màu trước.
- Hình có trục có `aria-label` nói điều chính, và mọi số của nó đọc được ở một bảng hoặc trong chính nhãn đó (PSI theo cửa sổ). Cột nhỏ trong ô chỉ cho thấy dáng nên `aria-hidden`; số nằm ở thẻ "Theo phút".
- Dữ liệu thiếu thì để hở và ghi "–", không nối qua và không vẽ thành 0.

## 9. Kết quả ROP và ảnh đáy mắt

| Giá trị | Hình | Chữ |
|---|---|---|
| Có | đặc | "Có ROP" hoặc "ROP giai đoạn 2" |
| Không | rỗng, viền liền | "Không ROP" |
| Chưa rõ | rỗng, viền đứt | "Chưa rõ" |

Ở mọi trang, hình tròn màu `people` là nhãn của người, hình vuông màu `chart-1` là dự đoán của mô hình. Cùng quy tắc đặc, rỗng, viền đứt.

- "Dự đoán" là của mô hình, "Nhãn" là của bộ dữ liệu. Không trộn hai từ này và không viết "chẩn đoán" cho cả hai.
- Ở trang ảnh, điểm có ROP đi kèm ngưỡng; ghi chú "chưa hiệu chỉnh" và "giả lập" nằm ngay dưới số. Trong bảng của dòng thời gian, các chữ này nằm ở tiêu đề cột.
- Điểm dưới 100% không được làm tròn thành 100%, và điểm khác ngưỡng không được hiện như bằng ngưỡng (`beside`).
- Ảnh nằm trên nền `photo`, hiện trọn vẹn (`object-contain`), không đặt chữ hay hình lên trên.
- Grad-CAM chỉ hiện khi người dùng bấm, kèm thang "ít" tới "nhiều" và câu: "Đây là cách mô hình nhìn ảnh, không phải vị trí tổn thương."
- Bản đồ nhiệt của mô hình khác với mô hình đã dự đoán thì không được hiện.
- Ảnh tương tự luôn kèm câu: "Giống về hình ảnh không có nghĩa là cùng chẩn đoán."
- Mô phỏng ở trang đăng nhập do `tools/draw_scan.py` vẽ: đáy mắt vẽ bằng công thức, đi qua đúng hàm tiền xử lý và hàm tô Grad-CAM của hệ thống; kết quả và vùng chú ý là dựng sẵn. Bên dưới luôn ghi đây là hình vẽ, kết quả và vùng chú ý là dựng sẵn.
- Con mắt nhìn thẳng ở trang trực tiếp, biểu tượng của tab và đầu ảnh mô phỏng do `tools/draw_eye.py` tính bằng công thức, không lấy từ ảnh bệnh nhân. Điểm sáng nói về cảnh báo drift, không chỉ vị trí tổn thương.

## 10. Trạng thái của trang

| Trạng thái | Cách hiện |
|---|---|
| Đang tải lần đầu | `Loading` ở chỗ nội dung sẽ hiện; trang nhiều phần thì khung chờ cao gần bằng trang thật để chân trang không bị đẩy đi |
| Trống | `Notice` nói vì sao trống, và làm gì tiếp nếu có việc để làm |
| Một phần lỗi | `Problem` ở đúng phần đó; phần còn lại vẫn dùng được |
| Đọc lại bị lỗi | giữ số cũ, làm mờ còn 85%, thêm câu "Số bên dưới là lần đọc được gần nhất." (trang tải ảnh: "Bảng bên dưới…"); số vẫn ghi đúng khoảng xem của nó |
| Hết phiên | `Problem` kèm đường tới trang đăng nhập; ở đó vẫn ghi lý do, và đăng nhập xong thì về lại trang cũ. Tự đăng xuất thì lần sau vào trang chính |
| Chưa đăng nhập | tự chuyển tới `/sign-in/?redirect=…`; chỉ nhận trang có trong `src/lib/pages.ts` |
| Không có quyền | nói trang dành cho ai; không gọi API của trang |
| Đang gửi | nút đổi chữ, ví dụ "Đang gửi…", và không bấm được lần nữa |

## 11. Chuyển động

| Chuyển động | Thông số |
|---|---|
| Sang trang khác | nội dung cũ mờ đi trong 0,12 giây, nội dung mới lên 6px trong 0,22 giây; khung đứng yên. Trình duyệt chưa có View Transitions thì đổi ngay |
| Thẻ ở trang trực tiếp hiện ra | mờ tới rõ, lên 10px, trong 0,35 giây; thẻ sau trễ hơn thẻ trước 0,04 giây, theo thứ tự đọc |
| Trỏ vào nút, thẻ bấm được, mục thanh bên | đổi màu nền hoặc viền trong 0,15 tới 0,2 giây; không dịch chuyển. Dòng trong menu thả xuống và ô tìm nhanh đổi ngay |
| Cột, thanh, cung tròn khi mở trang | dài ra từ 0 trong 0,7 tới 1 giây, cột sau trễ hơn cột trước (`.grow-x`, `.grow-y`, `.arc-in`) |
| Số đổi | 0,6 giây, chỉ giữa hai số thật |
| Cung tròn, thanh tỉ lệ khi số đổi | 0,5 tới 0,7 giây |
| Đường nối các lượt khám | được vẽ ra một lần khi mở, mỗi đoạn 0,35 giây và lần lượt |
| Đổi cửa sổ, đổi lượt khám | vệt chọn trượt sang chỗ mới trong 0,35 giây, thanh phân bố đổi độ dài trong 0,5 giây |
| Xem trước phần ε bị trừ | sọc hiện trong 0,3 giây khi trỏ hoặc chuyển tiêu điểm vào một bảng |
| Đổi giữa ảnh và Grad-CAM | ảnh mới hiện dần trong 0,3 giây |
| Thanh bên thu gọn hay mở, menu, hộp tìm nhanh | 0,2 tới 0,3 giây |
| Điểm sáng, vệt quét | lặp để trang trí; chỉ ở trang trực tiếp và có nút tạm dừng |
| Mô phỏng các bước nhận diện ở trang đăng nhập | ảnh động lặp khoảng 12 giây, có nút dừng; máy đặt giảm chuyển động thì hiện ảnh tĩnh ở bước kết quả |
| Vòng xoay "Đang xử lý", "Đang chạy" | lặp tới khi xong; báo việc đang chạy nên không có nút tạm dừng |

Hình được phép dài ra từ 0, còn chữ số thì không chạy từ 0 lên: giữa chừng nó sẽ hiện những con số không có thật, và ở trang này một con số sai trong nửa giây vẫn là sai.

Vật chuyển động phải là thứ vừa đổi, để người xem thấy thao tác của mình tác động vào đâu.

Máy bật chế độ giảm chuyển động thì thẻ không dịch chuyển hay phóng to, chuyển động lặp dừng, số nhảy thẳng tới giá trị mới. Chuyển động lặp để trang trí nào cũng phải có nút tạm dừng.

## 12. Câu chữ và số

- Tiếng Việt, câu ngắn, xưng "bạn". Nút là động từ: "Chọn ảnh", "Xem bảng (trừ 0,5 ε)". Nút tốn ngân sách ghi giá ngay trên nút.
- Báo lỗi nói chuyện gì xảy ra và làm gì tiếp. Mã lỗi lạ, chưa có câu riêng, chỉ nằm trong ngoặc sau câu tiếng Việt để tra cứu. Không đổ lỗi cho người dùng.
- Thuật ngữ giữ nguyên: ROP, drift, PSI, Grad-CAM, p50, p95, ε. Trang dùng nhiều thuật ngữ (drift, thống kê chung, trực tiếp) có câu giải thích ngay trên trang.
- Số theo kiểu Việt Nam qua `src/lib/format.ts`: `int` "1.234", `dec` "0,5", `pct` "28%", `share` cho tỉ lệ ("< 1%", "> 99%"), `beside` cho điểm đứng cạnh ngưỡng, `bar` cho chính ngưỡng đó (viết đủ chữ số), `day` và `date` "25/12/2026", `clock` "14:05".
- Không có số thì ghi "—" hoặc "Không ghi". Ô bị ẩn vì riêng tư ghi "ẩn". Ước tính thì ghi "khoảng" hoặc "ước tính".
- Đơn vị đi cùng số: "3,1 giây", "512 px", "± 2 điểm %".
- Gọi người bằng tên (`name`, `nameOf`), hồ sơ không ghi tên thì dùng mã tài khoản. Hai người trong cùng danh sách trùng tên thì `nameOf` tự kèm mã. Nhật ký, trang tài khoản và hộp xác nhận luôn ghi cả mã (`withId`).

## 13. Tiếp cận

- Mỗi trang có một `h1`; tiêu đề không nhảy bậc. Tên của thẻ một con số là `h2`.
- Cột sắp xếp được có `aria-sort`.
- Mọi thao tác đều làm được bằng bàn phím và có viền `ring` 2px. Biểu đồ PSI bấm được bằng chuột; bàn phím dùng ô chọn "Phân bố ở cửa sổ". Vùng cuộn ngang có `tabIndex={0}` và tên.
- Nút bật tắt dùng `aria-pressed`, nhóm thẻ dùng Radix Tabs, menu và hộp thoại dùng Radix.
- Thay đổi quan trọng được đọc lên bằng `role="status"` hoặc `aria-live="polite"`; lỗi dùng `role="alert"`.
- Có đường "Tới nội dung" ở đầu trang. Chuyển trang thì tiêu điểm về đầu nội dung và tên cửa sổ đổi theo.
- Chưa kiểm: phóng chữ 200%, trình đọc màn hình thật, Safari, Firefox và điện thoại thật.

## 14. Mẫu từng trang

| Trang | Bố cục khi đủ rộng |
|---|---|
| Trang chính `/` | mỗi trang một thẻ: tên, số mới nhất đọc từ API của chính trang đó, đơn vị, rồi trạng thái; cả thẻ bấm được. Hàng dưới, tùy quyền: job mỗi ngày hoặc drift của đơn vị, cạnh bốn việc vừa ghi trong nhật ký. Chưa đo được thì là một câu, không phải số 0; số đã cũ thì trạng thái ghi rõ. Dòng thời gian chỉ có mô tả, vì đọc danh sách bệnh nhân chỉ để đếm là mở dữ liệu khi chưa cần. |
| Đăng nhập `/sign-in/` | một thẻ ở giữa, chia đôi: trái là ô chọn tài khoản, nút đăng nhập, rồi mỗi vai trò một nút vào ngay; phải là mặt xanh đêm, lúc đầu là ảnh mô phỏng các bước nhận diện, chọn tài khoản rồi thì liệt kê những trang tài khoản đó mở được. Màn hẹp thì hai nửa xếp dọc và bỏ ảnh mô phỏng. Không có ô mật khẩu, vì API trên máy không kiểm mật khẩu |
| Tải ảnh `/upload/` | thẻ chọn ảnh (ca khám bên trái, vùng thả tệp bên phải, rồi bảng ảnh sắp gửi); dưới là ba con số theo tình trạng, rồi bảng ảnh đã tải có nhóm nút lọc |
| Tra cứu ảnh `/explore/` | nút đổi cách xem cạnh tên trang. Mọi ảnh: ba con số của đơn vị, hàng ô chọn có tên ở trên và số ảnh trong từng lựa chọn, rồi lưới ảnh, sáu ảnh một hàng. Lựa chọn không còn ảnh nào thì ẩn; ô chỉ có một lựa chọn thì không hiện. Nhóm gần trùng: bốn con số, rồi mỗi nhóm một thẻ, các ảnh đặt cạnh nhau, điều không khớp nằm ở góc thẻ và nhóm đó đứng trước; điều chưa so được thì ghi ở cuối thẻ, con số của nó là gạch ngang và thẻ màu vàng |
| Phát lại trực tiếp `/live/` | khối nền biển có ba cột: nhịp và tỉ lệ; con mắt, số chính và ba ô; vận hành. Bên dưới là biểu đồ theo phút chiếm cả hàng, đổi được sang bảng |
| Drift `/drift/` | hàng đầu: trạng thái viết to bên trái; bên phải là PSI so với ngưỡng của mọi đặc trưng. Hàng dưới: ba thẻ số về cửa sổ. Dưới: ô chọn cửa sổ, rồi các đặc trưng, đang báo đứng trước; đặc trưng đầu chiếm cả hàng, hai đặc trưng sau chia đôi. Cuối: cách tính |
| Dòng thời gian `/timeline/` | bộ chọn bệnh nhân cạnh tên trang; ba con số của bệnh nhân; hình các lượt chiếm cả hàng; dưới: lượt đang chọn bên trái, ảnh của lượt đó bên phải, hai nút để sang lượt trước và lượt sau |
| Chi tiết ảnh `/image/` | trái: ảnh, đứng yên khi cuộn; phải: dự đoán, thông tin ảnh, chuỗi truy vết với điều còn thiếu nằm đúng ở mắt xích của nó, mã băm thu gọn. Dưới cùng là tám ảnh tương tự, bốn ảnh một hàng |
| Thống kê chung `/shared/` | trái: ngân sách ε; phải: danh sách bảng, mỗi bảng một dòng có nút ghi giá. Bảng kết quả chiếm cả hàng bên dưới |
| Hạ tầng `/admin/system/` | mỗi phần của hệ thống một thẻ; dưới: dung lượng MongoDB theo bảng, thông tin API và khóa đang giữ |
| Job suy luận `/admin/jobs/` | bộ chọn đơn vị và khoảng ngày cạnh tên trang; bốn con số; biểu đồ theo ngày, phần lỗi kẻ sọc; theo đơn vị và lỗi hay gặp; job gần đây có nút hủy, chạy lại |
| Dữ liệu và pipeline `/admin/data/` | bốn con số; ảnh theo nguồn; ảnh gần trùng theo nguồn; phiên bản dữ liệu cạnh lần đồng bộ; các lần đo tốc độ, cách nào trả lời sai thì ghi rõ |
| Lịch sử pipeline `/admin/pipeline/` | bốn con số; các bước của một lần chạy trên cùng trục thời gian, có ô chọn lần chạy; rồi bảng các lần chạy. Thanh xanh biển là bước đã xong, xanh lục là bước kiểm tra đã đạt, đỏ có sọc là lỗi hoặc tự dừng |
| Mô hình `/admin/models/` | ba con số, đầu tiên là mô hình đang dùng; rồi bảng các mô hình với nút kích hoạt |
| Tài khoản và quyền `/admin/users/` | bốn con số; bảng tài khoản có tìm và lọc, rồi bảng quyền theo vai trò. `?id=` mở một tài khoản: trạng thái cạnh vai trò, dưới là từng quyền với kết quả tính lại ngay khi sửa |
| Đơn vị `/admin/orgs/` | ba con số; rồi mỗi đơn vị một thẻ. `?id=` mở một đơn vị: thông tin và nút khóa bên trái, tính năng bên phải |
| Bảo mật `/admin/security/` | ba con số; các điều đã kiểm, cần sửa đứng đầu; quyền hỗ trợ đang mở |
| Nhật ký `/admin/audit/` | ba con số; bộ lọc, rồi bảng: lúc nào, ai, việc gì, đổi gì |

Trang quản trị dùng khung `Board` (`src/features/admin/Board.tsx`): kiểm quyền, đọc lại định kỳ, lỗi thì giữ số cũ và nói rõ. Trang sửa giữ phần đang sửa khi số mới về; có người khác vừa sửa thì không cho lưu đè.

## 15. Thêm một trang mới

1. Khai báo trang trong `src/lib/pages.ts`: đường dẫn, nhóm, biểu tượng, tên, mô tả, quyền, dành cho ai. Thanh bên, tìm nhanh, trang chính và thư mục trong bản build tự có theo.
2. Tạo `src/features/<tên>/index.tsx` và thêm một dòng `page(…)` trong `src/router.tsx`.
3. Bọc nội dung bằng `Gate`, mở đầu bằng `PageHead`.
4. Xếp nội dung bằng `Card` và `CardHead`, thẻ một con số bằng `Stat` trong `Grid`, đứng ngay dưới tên trang (ngoại lệ ở mục 1), `tone` chọn theo bảng ở mục 2. Xếp cột bằng mốc `@…/content`.
5. Bảng là nội dung chính của trang thì đứng riêng dưới bộ lọc, không bọc thêm thẻ. Muốn trang có số ở trang chính thì thêm vào `src/features/home/Glance.tsx`, cả màu của trang trong `THEMES`.
6. Làm đủ các trạng thái ở mục 10 trước khi chỉnh cho đẹp.
7. Gắn `Origin` cạnh mọi số không chắc.
8. Không thêm họ màu mới. Cần một bậc mới của họ đã có thì thêm cả nền sáng lẫn nền tối vào `src/styles/tokens.css`, vào bảng ở mục 2 và vào danh sách cặp tương phản trong `tests/tokens.test.ts`.
9. Thêm trang vào `tests/a11y.test.tsx`, rồi xem ở 320, 375, 768, 1024, 1280, 1440 và 1920px, cả hai nền.

## 16. Kiểm tra

| Kiểm gì | Ở đâu |
|---|---|
| Tương phản, mù màu, màu viết ngoài token, tên màu không có thật, font ngoài, thang Grad-CAM | `tests/tokens.test.ts` |
| Tệp này khớp với token, tương phản và component | `tests/design-system.test.ts` |
| Cấu trúc trang bằng axe, các trạng thái đang tải, lỗi, không có quyền, chuyển trang, tìm nhanh, đổi nền, menu | `tests/a11y.test.tsx` |
| Hành vi từng trang | `tests/pages.test.tsx`, `tests/upload.test.tsx`, `tests/admin.test.tsx` |

Test chạy trong jsdom nên không thấy trang được vẽ ra sao. Tràn ngang và chữ chồng nhau phải xem bằng trình duyệt, ở cả hai nền.
