# Hệ thống thiết kế

Áp dụng cho mọi trang trong `web/`. Tệp này mô tả đúng những gì mã đang dùng: khi đổi màu, bo góc, bóng hay tên component thì sửa cả ở đây. `tests/design-system.test.ts` so tệp này với `src/styles/tokens.css`, với tương phản tính được và với tên component có thật.

Mục lục: [1. Nguyên tắc](#1-nguyên-tắc) · [2. Màu](#2-màu) · [3. Chữ](#3-chữ) · [4. Khoảng cách, bo góc, bóng](#4-khoảng-cách-bo-góc-bóng) · [5. Chất liệu](#5-chất-liệu) · [6. Bố cục](#6-bố-cục) · [7. Component](#7-component) · [8. Biểu đồ](#8-biểu-đồ) · [9. Kết quả ROP và ảnh đáy mắt](#9-kết-quả-rop-và-ảnh-đáy-mắt) · [10. Trạng thái của trang](#10-trạng-thái-của-trang) · [11. Chuyển động](#11-chuyển-động) · [12. Câu chữ và số](#12-câu-chữ-và-số) · [13. Tiếp cận](#13-tiếp-cận) · [14. Mẫu từng trang](#14-mẫu-từng-trang) · [15. Thêm một trang mới](#15-thêm-một-trang-mới) · [16. Kiểm tra](#16-kiểm-tra)

## 1. Nguyên tắc

Phong cách là **kính nhiều lớp dưới biển sâu**: bốn lớp chồng từ sau ra trước, mỗi lớp tách hẳn khỏi lớp sau nó bằng độ sáng, viền và bóng. Chủ đạo là xanh nước biển. Khung dựng trên component của [shadcn-admin](https://github.com/satnaing/shadcn-admin).

1. **Biển sâu**: nền tối sau cùng, có vệt lơ, lam và lục.
2. **Khung nổi**: thanh bên và thanh đầu trang, kính tối viền sáng, chữ trắng, không chạm mép màn hình.
3. **Sân khấu**: tấm lớn, xanh nhạt ở nền sáng và gần đen ở nền tối. Tên trang nằm thẳng trên đó, chữ đậm.
4. **Thẻ kính**: gần như đặc để chữ dễ đọc, viền sáng. Trong thẻ còn có ô nhỏ khác một bậc màu.

Nút chính là viên đen, trang đang mở trong menu là viên lơ phát sáng: hai chỗ duy nhất tương phản mạnh, để mắt tìm thấy ngay. Nền tối giữ nguyên bốn lớp, chỉ đổi sân khấu và thẻ sang màu đậm, nút chính thành viên trắng.

Trang trực tiếp là trang trình diễn nên giữ phong cách riêng ở phần nội dung: nền biển sáng, ô chuyển sắc, hình con mắt và biểu đồ sóng; khung bên ngoài giống mọi trang.

Khi vẻ đẹp và độ đúng mâu thuẫn, độ đúng thắng:

1. **Không dựng số.** Trang chỉ hiện số API trả về. Số chạy mượt giữa hai lần đọc thật, không tự dao động cho sinh động.
2. **Số không chắc phải nói là không chắc**, ngay cạnh con số: giả lập, chưa hiệu chỉnh, chưa xác nhận, có nhiễu.
3. **Chưa rõ không phải là không.** Nhãn thiếu, ô bị ẩn và số không đo được có cách hiện riêng, không thành "Không ROP" hay 0.
4. **Không chỉ dùng màu để phân biệt.** Luôn kèm hình, biểu tượng hoặc chữ.
5. **Màu trạng thái nói về hệ thống, không nói về bệnh.** Đỏ, vàng, xanh lá và san hô không dùng cho kết quả ROP.
6. **Ảnh đáy mắt là chính.** Ảnh nằm trên nền đen, không bị cắt, không có gì đè lên, trừ bản đồ nhiệt khi người dùng bật.

## 2. Màu

Mã màu chỉ viết trong `src/styles/tokens.css`. Bảng màu sẵn có của Tailwind đã tắt, nên `text-slate-500` không có tác dụng. Trong mã dùng tên: `bg-card`, `text-muted-foreground`, `var(--color-cyan-1)`. Nền tối là lớp `.dark` ở thẻ `html`, chỉ ghi lại những tên có giá trị khác.

### Biển sâu và khung nổi

Giống nhau ở hai nền. Chữ trên khung luôn trắng hoặc `shell-muted`.

| Tên | Nền sáng | Nền tối | Dùng cho |
|---|---|---|---|
| `deep-1` | `#0b2739` | `#06161f` | nền sau cùng, phía trên |
| `deep-2` | `#082233` | `#040e17` | nền sau cùng, phía dưới |
| `deep-3` | `#13456d` | `#0a2542` | vệt xanh dương bên phải |
| `deep-4` | `#175c5e` | `#0c3637` | vệt xanh lục ở góc trên trái và góc dưới phải |
| `side-1` | `#0b5468` | như sáng | thanh bên, trên cùng |
| `side-2` | `#114560` | như sáng | thanh bên, giữa |
| `side-3` | `#16324c` | như sáng | thanh bên, dưới cùng |
| `bar-1` | `#0c5165` | như sáng | thanh đầu trang, bên trái |
| `bar-2` | `#0e2b43` | như sáng | thanh đầu trang, giữa |
| `bar-3` | `#0f385c` | như sáng | thanh đầu trang, bên phải |
| `shell-foreground` | `#ffffff` | như sáng | chữ, viền và lớp phủ khi trỏ vào trên khung |
| `shell-muted` | `#dceff6` | như sáng | chữ phụ trên khung |
| `nav-1` | `#075f7e` | như sáng | trang đang mở trong menu, bên trái |
| `nav-2` | `#085479` | như sáng | trang đang mở, bên phải |
| `nav-edge` | `#5fd6ee` | như sáng | viền sáng quanh trang đang mở, vòng tròn tài khoản |

### Sân khấu

| Tên | Nền sáng | Nền tối | Dùng cho |
|---|---|---|---|
| `stage-1` | `#8fd5e6` | `#08293a` | vệt lơ ở góc trên trái |
| `stage-2` | `#a9cadb` | `#061826` | màu nền chung |
| `stage-3` | `#a3c6ea` | `#082039` | vệt xanh dương bên phải |
| `stage-4` | `#96d3c9` | `#072a29` | vệt xanh lục ở góc dưới phải |
| `stage-5` | `#9bd2e4` | `#072533` | vệt lơ ở giữa phía dưới |

Chữ nằm thẳng trên sân khấu chỉ dùng `foreground`. Màu phụ và màu liên kết không đủ tương phản ở đó, nên `.note` và `.link` tự đổi sang `foreground` khi ở ngoài thẻ. Đừng viết `text-muted-foreground` ngoài thẻ.

### Thẻ và chữ

| Tên | Nền sáng | Nền tối | Dùng cho |
|---|---|---|---|
| `card` | `#ffffff` | `#1c435d` | thẻ kính (pha theo `--glass-hi` và `--glass-lo`), ô nhập |
| `card-foreground` | `#061321` | `#f5fbfe` | chữ trên `card` |
| `inset` | `#dcecf4` | `#0a2031` | ô nhỏ trong thẻ, pha theo `--glass-inset` |
| `edge` | `#ffffff` | `#6fb4cf` | viền sáng quanh thẻ, pha theo `--glass-edge` |
| `foreground` | `#061321` | `#f5fbfe` | chữ chính, và mọi chữ nằm thẳng trên sân khấu |
| `muted-foreground` | `#2c3e50` | `#cfe1eb` | chữ phụ trong thẻ, nhãn trục |
| `popover` | `#ffffff` | `#1c435d` | menu thả xuống, hộp tìm nhanh |
| `popover-foreground` | `#061321` | `#f5fbfe` | chữ trên `popover` |
| `muted` | `#dcecf4` | `#0c2739` | hàng tiêu đề của bảng, khung nhóm nút, rãnh của thanh, thông báo thường |
| `border` | `#8fafc0` | `#4a7a94` | đường kẻ, rãnh của cung tròn |
| `input` | `#3f5568` | `#a3bccb` | viền ô nhập và nút viền, chấm quanh cung tròn, thanh cuộn |
| `ring` | `#061321` | `#ffffff` | viền khi chọn bằng bàn phím; trên khung thì viền trắng |

### Hành động

| Tên | Nền sáng | Nền tối | Dùng cho |
|---|---|---|---|
| `primary` | `#0d182c` | `#e9f6fb` | nút chính, lựa chọn đang bật |
| `primary-hover` | `#22344f` | `#c3e6f2` | nút chính khi trỏ vào |
| `primary-active` | `#2f4566` | `#a5d8ea` | nút chính khi nhấn |
| `primary-foreground` | `#ffffff` | `#0d182c` | chữ trên nền `primary` |
| `link` | `#064a6e` | `#a5e8fa` | liên kết trong thẻ, luôn có gạch chân; trên sân khấu liên kết dùng `foreground` |
| `secondary` | `#dcecf4` | `#0c2739` | nút phụ, vòng tròn biểu tượng |
| `secondary-foreground` | `#061321` | `#f5fbfe` | chữ trên `secondary` |
| `accent` | `#bfe4f0` | `#164459` | dòng đang trỏ trong menu và bảng, cột đang chọn trong biểu đồ |
| `accent-foreground` | `#061321` | `#ffffff` | chữ trên `accent` |

### Trang trực tiếp

Mỗi ô chuyển sắc đi từ màu 1 tới màu 2. Chữ trên các ô sáng luôn là `ink`, kể cả ở nền tối: chữ trắng trên các màu này không đủ tương phản. Riêng biểu đồ theo phút nền biển sâu thì chữ trắng.

| Tên | Nền sáng | Nền tối | Dùng cho |
|---|---|---|---|
| `sea-1` | `#d9eefa` | `#123f5e` | nền biển của trang trực tiếp, trên cùng |
| `sea-2` | `#f4fafe` | `#0b2033` | nền biển, dưới cùng |
| `ink` | `#030a16` | như sáng | chữ trên mọi ô chuyển sắc và bốn bậc nhạt của bảng nhiệt, ở cả hai nền |
| `cyan-1` | `#38bdf8` | như sáng | số vận hành bình thường, cung tròn, thanh ngang |
| `cyan-2` | `#22d3ee` | như sáng | cuối dải |
| `ocean-1` | `#93c5fd` | như sáng | số dự đoán có ROP trong thống kê vận hành |
| `ocean-2` | `#60a5fa` | như sáng | cuối dải |
| `sky-1` | `#bae6fd` | như sáng | chi phí |
| `sky-2` | `#7dd3fc` | như sáng | cuối dải |
| `coral-1` | `#fb7185` | như sáng | lỗi và cảnh báo drift khi có thật; không bao giờ là kết quả ROP |
| `coral-2` | `#f97316` | như sáng | cuối dải, điểm sáng khi có cảnh báo |
| `wave-1` | `#072a42` | như sáng | biểu đồ theo phút, góc đậm |
| `wave-2` | `#0a3f5f` | như sáng | biểu đồ theo phút, góc nhạt |
| `wave-foreground` | `#ffffff` | như sáng | chữ trên biểu đồ theo phút |
| `wave-queued` | `#fdc48e` | như sáng | đường "Gửi vào" |
| `wave-done` | `#67e8f9` | như sáng | đường "Có dự đoán" |

### Trạng thái của hệ thống

| Tên | Nền sáng | Nền tối | Dùng cho |
|---|---|---|---|
| `success` | `#064a2a` | `#8df0ba` | biểu tượng xong |
| `success-soft` | `#c9f0d8` | `#0b3324` | nền thông báo xong |
| `warning` | `#5a3303` | `#ffe09a` | biểu tượng cảnh báo |
| `warning-soft` | `#fbe9b4` | `#3a2d0a` | nền cảnh báo |
| `error` | `#821414` | `#ffd3d3` | biểu tượng và chữ báo lỗi |
| `error-soft` | `#fbd5d7` | `#4a1720` | nền báo lỗi |
| `neutral` | `#2c3e50` | `#cfe1eb` | biểu tượng thông tin |

### Dữ liệu

| Tên | Nền sáng | Nền tối | Dùng cho |
|---|---|---|---|
| `rop` | `#0f1c2e` | `#f1f6fa` | hình và nhãn "Có ROP" |
| `rop-foreground` | `#ffffff` | `#0f172a` | chữ trên `rop` |
| `photo` | `#000000` | như sáng | nền sau ảnh đáy mắt |
| `photo-foreground` | `#ffffff` | như sáng | chữ trên nền ảnh khi chưa có ảnh |
| `chart-1` | `#086489` | `#4cc6fb` | cột và đường của biểu đồ một chuỗi |
| `heat-1` | `#e0f2fe` | như sáng | bảng nhiệt, thấp nhất |
| `heat-2` | `#bae6fd` | như sáng | bậc 2 |
| `heat-3` | `#7dd3fc` | như sáng | bậc 3 |
| `heat-4` | `#38bdf8` | như sáng | bậc 4 |
| `heat-5` | `#075985` | như sáng | bậc 5; từ đây chữ đổi sang `heat-on-dark` |
| `heat-6` | `#0a3f5e` | như sáng | bảng nhiệt, cao nhất |
| `heat-on-dark` | `#ffffff` | như sáng | chữ trên hai bậc đậm |
| `cam-1` | `#172554` | như sáng | Grad-CAM, ít ảnh hưởng nhất |
| `cam-2` | `#1d4ed8` | như sáng | bậc 2 |
| `cam-3` | `#0ea5e9` | như sáng | bậc 3 |
| `cam-4` | `#67e8f9` | như sáng | Grad-CAM, nhiều ảnh hưởng nhất |

Bốn màu `cam-*` phải giống `COLORS` trong `services/inference/gradcam.py`, vì lớp màu được tô sẵn lên ảnh ở máy chủ. `wave-queued` và `wave-done` đã được kiểm với người mù màu đỏ và xanh lá.

### Tỉ lệ pha của kính

| Tên | Nền sáng | Nền tối | Dùng cho |
|---|---|---|---|
| `--glass-hi` | 96% | 96% | góc trên trái của thẻ |
| `--glass-lo` | 88% | 90% | góc dưới phải của thẻ |
| `--glass-inset` | 80% | 80% | ô nhỏ trong thẻ |
| `--glass-edge` | 100% | 45% | viền thẻ |

### Tương phản đo được

Chữ cần từ **7 lần** (mức AAA của WCAG), hình và viền cần từ 3 lần, ở cả hai nền. Mức tối thiểu 4,5 lần vẫn khó đọc khi chữ nhỏ nằm trên nền có màu. Thẻ phải tách khỏi sân khấu từ 1,35 lần, ô nhỏ tách khỏi thẻ từ 1,1 lần. Chỉ chữ trên nút của khung lúc đang trỏ vào được thấp hơn 7, và không dưới 4,5. Số dưới đây làm tròn xuống. Kính trong suốt nên màu thật của thẻ tùy chỗ nó nằm: với "thẻ kính" và "ô trong thẻ", số ghi là số **thấp nhất** khi pha lên cả năm màu của sân khấu, ở hai đầu của dải pha. Ngoại lệ: phần đầy của cung tròn và thanh tỉ lệ so với rãnh thấp hơn 3 lần ở nền sáng, nên giá trị luôn được ghi bằng chữ ngay cạnh.

| Chữ hoặc hình | Trên nền | Nền sáng | Nền tối |
|---|---|---|---|
| `shell-foreground` | `side-1` | 8,4 | 8,4 |
| `shell-foreground` | `nav-1` | 7,1 | 7,1 |
| `shell-muted` | `side-1` | 7,1 | 7,1 |
| `shell-muted` | `bar-1` | 7,4 | 7,4 |
| `foreground` | `stage-1` | 11,4 | 14,4 |
| `foreground` | `stage-2` | 10,8 | 17,2 |
| `foreground` | `stage-3` | 10,5 | 15,7 |
| `foreground` | `stage-4` | 11,0 | 14,6 |
| `foreground` | `stage-5` | 11,3 | 15,2 |
| `primary-foreground` | `primary` | 17,7 | 16,0 |
| `foreground` | `muted` | 15,4 | 14,7 |
| `muted-foreground` | `muted` | 9,0 | 11,4 |
| `foreground` | `accent` | 13,8 | 10,0 |
| `muted-foreground` | `sea-1` | 9,1 | 8,2 |
| `link` | `sea-1` | 7,9 | 8,1 |
| `ink` | `cyan-1` | 9,2 | 9,2 |
| `ink` | `ocean-2` | 7,8 | 7,8 |
| `ink` | `sky-2` | 11,8 | 11,8 |
| `ink` | `coral-1` | 7,3 | 7,3 |
| `wave-foreground` | `wave-2` | 11,1 | 11,1 |
| `wave-queued` | `wave-2` | 7,1 | 7,1 |
| `wave-done` | `wave-2` | 7,6 | 7,6 |
| `success` | `success-soft` | 8,3 | 10,1 |
| `warning` | `warning-soft` | 9,1 | 10,5 |
| `error` | `error-soft` | 7,5 | 10,8 |
| `foreground` | thẻ kính | 17,5 | 10,1 |
| `foreground` | ô trong thẻ | 15,8 | 14,6 |
| `muted-foreground` | thẻ kính | 10,2 | 7,8 |
| `muted-foreground` | ô trong thẻ | 9,2 | 11,4 |
| `link` | thẻ kính | 8,8 | 7,8 |
| `link` | ô trong thẻ | 8,0 | 11,3 |
| `error` | thẻ kính | 9,5 | 7,8 |
| `error` | ô trong thẻ | 8,6 | 11,3 |
| `input` | thẻ kính | 7,2 | 5,3 |
| `input` | ô trong thẻ | 6,5 | 7,7 |
| `chart-1` | thẻ kính | 6,1 | 5,4 |
| `chart-1` | ô trong thẻ | 5,5 | 7,8 |

## 3. Chữ

Font Inter, bốn độ đậm 400, 500, 600, 700, đóng gói trong bản build. Không tải font từ máy chủ khác.

| Vai trò | Cỡ | Đậm | Cách viết |
|---|---|---|---|
| Tên trang (`h1`) | 1,75rem; từ 640px là 2,125rem | 700 | `PageHead` |
| Con số chính của trang trực tiếp | 3,75rem | 700 | `value text-6xl` |
| Số dư ε; số trong cung tròn và ở trang chính | 2,75rem; 2,5rem | 700 | `.value` |
| Câu trả lời của trang (`h2`) | 1,75rem; 1,5rem | 700 | trạng thái drift; lượt khám đang chọn |
| Số trong ô | 1,75rem; 1,5rem | 700 | `Tile`; `Mini` |
| Tiêu đề thẻ (`h2`) | 1,125rem | 600 | `h2` thường, `CardTitle` |
| Tên dòng, mắt xích (`h3`) | 1rem | 600 | `h3` thường |
| Chữ thường | 1rem | 400; giá trị trong `Fact` là 500 | mặc định, mỗi dòng tối đa 70 ký tự |
| Tên của một giá trị | 0,9375rem | 500 | `.name` |
| Ghi chú, bảng, nút, thanh bên | 0,9375rem | 400 tới 600 | `.note`, `text-sm` |
| Tên cột, tên nhóm ở thanh bên | 0,875rem | 500 tới 600 | `text-xs` |
| Trạng thái, nguồn gốc của số | 0,9375rem | 500; 400 | `Status`; `Origin` |
| Nhãn trong biểu đồ | 13px thật trên màn hình | 400 | `.plot text`, hình vẽ theo `useWidth` |

- Chữ nhỏ nhất là 14px, riêng nhãn trong biểu đồ là 13px. `text-xs` và `text-sm` đã đổi thành 14px và 15px, lớn hơn mặc định của Tailwind.
- Chỉ dùng độ đậm 700 cho tên trang, câu trả lời và con số. Tiêu đề 600, còn lại 400 hoặc 500. Nhờ vậy mỗi thẻ có đúng một thứ nổi nhất.
- Số trong bảng, trong ô và số có thể thay đổi thêm lớp `.num` để mọi chữ số rộng bằng nhau.
- Chỉ thu khoảng cách chữ 2% ở chữ lớn; thu nhiều hơn thì dấu tiếng Việt chạm nhau. Không viết hoa toàn bộ.

### Thứ tự chữ trong một thẻ

Mọi thẻ đọc từ trên xuống, chữ sát lề trái:

1. Tên của thẻ hoặc của giá trị. Có biểu tượng thì đứng cùng dòng, bên trái tên.
2. Con số hoặc câu trả lời, to và đậm nhất thẻ.
3. Đơn vị hoặc giải thích, màu phụ, nằm ở dòng riêng dưới con số.
4. Trạng thái (`Status`), rồi tới hình hoặc thanh.

Nguồn gốc của số (`Origin`) đứng ngay sau con số, trên cùng dòng, như một đơn vị đo. Không đóng khung, không tô nền quanh một hai chữ: khung chỉ dành cho thứ bấm được.

Không đặt tên ở dưới số, không để hai cụm chữ kéo về hai mép thẻ, không lặp một ý bằng cả câu lẫn nhãn. Ngoại lệ: cung tròn đặt số trong lòng và căn giữa; danh sách tỉ lệ đặt phần trăm ở mép phải để so theo cột; thẻ trạng thái drift đặt trạng thái ở góc.

## 4. Khoảng cách, bo góc, bóng

Khoảng cách theo thang 4px của Tailwind.

| Chỗ | Giá trị |
|---|---|
| Giữa các khối và các thẻ | 16px; giữa các ô nhỏ 12px |
| Lề trong thẻ nhỏ | 16px; từ 1024px là 20px; ô số trực tiếp 16px |
| Lề trong khối lớn (`flat`) | 16px; từ 1024px là 24px; khối chỉ chứa một bảng 12px |
| Lề của sân khấu | 16px; từ 640px là 24px, từ 1024px là 32px |
| Dưới tên trang | 24px |
| Giữa khung nổi, sân khấu và mép màn hình | 16px; dưới 768px là 12px |
| Thanh bên | rộng 272px, thu gọn còn 62px (màn hình cảm ứng 70px) |
| Thanh đầu trang | cao 64px |

| Tên | Giá trị | Dùng cho |
|---|---|---|
| `--radius-sm` | `6px` | ô của bảng nhiệt |
| `--radius-md` | `10px` | mục trong menu |
| `--radius-lg` | `14px` | ô nhỏ trong thẻ, bảng, thông báo, ảnh |
| `--radius-xl` | `18px` | thẻ, thanh bên, hộp tìm nhanh, vùng thả tệp |
| `--radius-2xl` | `26px` | sân khấu, khối nền biển ở trang trực tiếp |
| `--shadow-glass` | `0 8px 32px rgba(3, 105, 161, 0.08)` | thẻ kính và ô chuyển sắc ở trang trực tiếp |
| `--shadow-lift` | `0 14px 40px rgba(3, 105, 161, 0.14)` | thẻ đó khi trỏ vào |
| `--shadow-card` | `0 1px 2px rgba(8, 34, 51, 0.16), 0 10px 28px rgba(8, 34, 51, 0.16)` | mọi thẻ, nút chính |
| `--shadow-float` | `0 18px 50px rgba(3, 14, 24, 0.35)` | thanh bên, thanh đầu trang, menu thả xuống, thẻ khi trỏ vào |

Nút, ô nhập, ô chọn, nhãn và khung nhóm nút bo tròn hết cỡ. Góc của khối bên trong không lớn hơn góc của khối bọc ngoài.

## 5. Chất liệu

| Lớp | Trông thế nào | Dùng khi |
|---|---|---|
| `.deep` | biển sâu, đứng yên khi cuộn | sau cùng, và dải bọc thanh đầu trang để nội dung cuộn lên thì khuất sau dải |
| `.float .float-side`, `.float .float-bar` | kính tối viền sáng, bóng sâu | thanh bên, thanh đầu trang |
| `.nav-on` | dải lơ, viền sáng, tỏa sáng nhẹ | trang đang mở trong menu |
| `.stage` | dải xanh nhạt ở nền sáng, gần đen ở nền tối; đứng yên khi cuộn, viền mảnh | tấm chứa mọi nội dung |
| `.panel` | gần như đặc: trắng ở nền sáng, xanh đậm sáng hơn sân khấu ở nền tối; viền sáng | mặc định cho thẻ ở mọi trang |
| `.inset` | xanh rất nhạt ở nền sáng, tối hơn thẻ ở nền tối, không viền | ô nhỏ, bảng, khung biểu đồ, dòng việc nằm **trong** thẻ. Không đặt thẳng lên sân khấu |
| `.chip` | vòng tròn sáng | biểu tượng mở đầu thẻ hoặc dòng |
| `.sea` | dải xanh biển nhạt từ trên xuống | nền của khối chính ở trang trực tiếp |
| `.glass` | `card` 65%, làm mờ 20px, bóng mỏng | thẻ nằm trên `.sea` |
| `.tile .tile-cyan` | dải xanh lơ | số vận hành bình thường |
| `.tile .tile-ocean` | dải xanh biển | số dự đoán có ROP |
| `.tile .tile-sky` | dải xanh nhạt | chi phí |
| `.tile .tile-coral` | dải san hô | lỗi, drift, chỉ khi số lớn hơn 0; bằng 0 thì dùng `.glass` |
| `.tile-wave` | biển sâu, chữ trắng | biểu đồ theo phút |
| `.part-cyan`, `.part-coral`, `.part-ocean` | dải ngang | phần đã đầy của thanh tỉ lệ |
| `.spend` | sọc chéo đậm | phần ngân sách sắp bị trừ, khi xem trước |

Biển sâu và sân khấu chỉ là dải màu CSS, không dùng ảnh. Cả hai vẽ ở một lớp cố định theo cửa sổ rồi cắt theo khung, nên trang dài không kéo giãn dải màu. Sân khấu đã là dải màu mịn nên `.panel` không cần `backdrop-filter`; nhờ vậy trang nhiều thẻ vẫn cuộn nhẹ. Nền biển và ô chuyển sắc chỉ có ở trang trực tiếp.

## 6. Bố cục

- Đã đăng nhập: thanh bên nổi bên trái; bên phải là thanh đầu trang nổi, dính trên cùng, rồi tới sân khấu chứa tên trang, nội dung và dòng cuối. Chưa đăng nhập: không có thanh bên, chỉ có thẻ chọn tài khoản ở giữa sân khấu.
- Thanh đầu trang, từ trái sang: nút thu gọn thanh bên, ô tìm nhanh, nút đổi nền, tài khoản. Thanh bên: đơn vị ở trên, các trang theo nhóm, dưới cùng là số trang tài khoản được mở.
- Dòng cuối luôn là "Dữ liệu công khai đã khử định danh, người dùng mô phỏng. Không dùng để chẩn đoán."
- Nội dung rộng tối đa 1536px.
- Câu trả lời đứng trước, bằng chứng đứng ngay cạnh, cách tính đứng cuối trang.
- Khối không chia đều: mỗi trang có một khối trội hơn hẳn. Ngoại lệ là trang chính, nơi các trang ngang hàng nhau.
- Thứ tự trong mã trùng thứ tự nhìn thấy. Ngoại lệ duy nhất là trang trực tiếp khi đủ ba cột: hình con mắt và số chính đứng giữa nhưng đọc trước, vì đó là câu trả lời của trang. Thứ tự phím Tab không bị ảnh hưởng, vì hai cột bên không có nút hay liên kết.
- Không trang nào cuộn ngang; bảng và biểu đồ rộng thì cuộn trong khung của mình.

Mốc xếp cột đo theo **bề rộng phần nội dung** (`@container/content`), không theo màn hình, vì thanh bên mở hay thu gọn làm phần nội dung đổi gần 210px. Chỉ khung trang và lề dùng mốc theo màn hình.

| Mốc | Bề rộng nội dung | Thay đổi |
|---|---|---|
| mặc định | dưới 576px | một cột |
| `@xl/content` | 576px | ô số thành hàng, sự thật của ảnh và lượt khám thành hàng |
| `@2xl/content` | 672px | hai cột cho thẻ nhỏ; trang ảnh chia đôi |
| `@min-[54rem]/content` | 864px | đủ cột ở drift, thống kê chung, tải ảnh, chi tiết ảnh. Đủ rộng trên màn hình 1280px khi thanh bên đang mở |
| `@4xl/content` | 896px | dòng thời gian: lượt đang chọn cạnh bảng ảnh. Trang chính tự xếp: mỗi thẻ rộng từ 304px |
| `@min-[62rem]/content` | 992px | trang trực tiếp đủ ba cột |
| `md` (màn hình) | 768px | thanh bên hiện cố định; nhỏ hơn thì trượt ra từ trái |

## 7. Component

Phần lớn component ở `src/components/ui/` lấy từ shadcn-admin và shadcn/ui (giấy phép MIT, xem `LICENSE-shadcn-admin` và `LICENSE-shadcn-ui`), đã bỏ phần không dùng, đổi màu theo token và đổi chữ sang tiếng Việt.

### Khung trang (`src/components/layout/`)

| Tên | Dùng cho | Ghi chú |
|---|---|---|
| `Shell` | khung của mọi trang | đặt tên cửa sổ và đưa tiêu điểm về nội dung khi chuyển trang |
| `AppSidebar` | thanh bên | trên cùng là đơn vị; giữa là các trang theo nhóm; dưới cùng là số trang được mở trên tổng số |
| `Account` | tài khoản ở góc phải | hai chữ đại diện lấy từ mã (`initials`); bấm vào để đăng xuất |
| `QuickSearch` | tìm nhanh, Ctrl+K | mở trang, đổi nền, đăng xuất; chỉ có trang tài khoản được phép xem |
| `ThemeSwitch` | nền sáng, nền tối, theo máy | nhớ trên máy; `index.html` chọn nền trước khi vẽ để không nháy |

Tên, nhóm, biểu tượng, mô tả và quyền của từng trang khai báo một lần ở `src/lib/pages.ts`. Chỉ hiện trang tài khoản có quyền; API mới là nơi chặn quyền. Trang hiện tại có lớp `.nav-on` và `aria-current`. Khi thanh bên thu gọn, trỏ vào biểu tượng thì hiện tên trang.

Biểu tượng lấy từ Lucide, 16px trong nút và thanh bên, 18px trong `Chip`, 20px ở chuỗi truy vết. Biểu tượng đứng một mình phải có `aria-label`; đứng cạnh chữ thì `aria-hidden`.

### Thẻ (`src/components/Glass.tsx`)

| Tên | Dùng cho | Ghi chú |
|---|---|---|
| `Card` | mọi thẻ | `kind`: `panel` (mặc định), `glass` và `tile tile-…` ở trang trực tiếp, hoặc nền màu trạng thái. `turn`: thứ tự hiện ra. `flat`: khối lớn chứa bảng, biểu đồ, biểu mẫu; lề rộng hơn và không nổi lên khi trỏ vào |
| `CardTitle` | tiêu đề thẻ nhỏ | là `h2` cỡ 1rem |
| `Chip` | biểu tượng hay hai chữ đại diện trong vòng tròn sáng | chỉ để trang trí, luôn `aria-hidden` |
| `Mini` | ô nhỏ: tên ở trên, số ở dưới | nằm trong `dl`, xếp ba ô một hàng |
| `Dial` | một giá trị trên thang có hai đầu rõ ràng | `mark` vẽ vạch ngưỡng. `label` đọc đủ giá trị, thang và ngưỡng. Ở nhịp dự đoán, đầu thang là số tròn trên phút cao nhất nên có thể đổi |
| `Meter` | một phần của tổng, vẽ thành thanh ngang | cửa sổ đang gom, ngân sách ε. `spend` vẽ sọc phần sắp mất đi |
| `Num` | số cập nhật liên tục | chạy từ số cũ tới số mới trong 0,6 giây |
| `Eye` | hình minh họa | trang nào dùng cũng ghi "Hình minh họa" bên dưới |

### Chung (`src/components/Common.tsx`, `src/components/Gate.tsx`)

| Tên | Dùng cho | Ghi chú |
|---|---|---|
| `PageHead` | tên trang | `about`: một đoạn ngắn. `back`: đường về trang trước. `side`: bộ chọn áp dụng cho cả trang |
| `Notice` | trạng thái của hệ thống | `neutral`, `success`, `warning`, `error`; đặt cạnh phần bị ảnh hưởng. Chỉ `error` được đọc lên ngay |
| `Status` | trạng thái viết ngắn | dấu hiệu rồi tới chữ, không khung không nền. Bình thường là chấm đặc, chưa có gì là vòng rỗng, cần xem là tam giác, lỗi là bát giác; `busy` thì xoay. Câu dài hoặc cần làm gì tiếp thì dùng `Notice` |
| `Segments` | khung của nhóm nút chọn một | chứa các `Button` `segment`; bắt buộc có `aria-label` |
| `Problem` | lỗi từ API | tự đổi mã lỗi thành câu tiếng Việt; hết phiên thì có đường tới trang đăng nhập |
| `Rop` | kết quả ROP | hình rồi tới chữ; `of` là `label` (tròn) hoặc `prediction` (vuông); xem mục 9 |
| `RopShape` | riêng phần hình của `Rop` | chú thích của dòng thời gian |
| `Origin` | nguồn gốc của con số | "Giả lập", "Chưa hiệu chỉnh", "Chưa xác nhận", "Có nhiễu". Chữ thường màu phụ, gạch chân chấm, trỏ vào thì hiện giải thích |
| `Fact` | một điều đã biết và tên của nó | ô nhỏ trong thẻ, nằm trong `dl` |
| `Loading` | đang tải | đặt chiều cao gần với khối đầu tiên sẽ hiện; người dùng trình đọc màn hình nghe "Đang tải…" |
| `Confirm` | nút của việc có hậu quả | nằm ở `Confirm.tsx`. Hỏi lại, giữ nguyên câu hỏi dù số trên trang đổi, nói rõ điều gì sẽ đổi rồi mới làm; lỗi thì hộp vẫn mở và nói lý do; xong thì tiêu điểm về đầu nội dung |
| `Gate` | bọc mọi trang trừ trang đầu | lo việc chưa đăng nhập, không có quyền và đang kiểm tra phiên |

### Bảng và liên kết

| Tên | Dùng cho | Ghi chú |
|---|---|---|
| `DataTable` | bảng nhiều dòng | bấm tiêu đề cột để sắp xếp, giá trị thiếu luôn xếp cuối; sắp xếp thì về trang đầu; quá 20 dòng thì chia trang và giữ nguyên trang khi số được đọc lại |
| `Link` | liên kết trong trang web | viết như địa chỉ thường, `/image/?id=…`; chuyển trang không tải lại |

### Điều khiển (`src/components/ui/`)

| Tên | Dùng cho | Ghi chú |
|---|---|---|
| `Button` `default` | việc chính của khối | viên đen, cao 40px; ở nền tối là viên trắng |
| `Button` `secondary` | việc phụ nằm thẳng trên sân khấu | viên sáng |
| `Button` `outline` | việc phụ, làm lại | viền xám |
| `Button` `ghost` | nút chỉ có biểu tượng trong thẻ, và nút tài khoản | |
| `Button` `shell` | nút trên thanh bên và thanh đầu trang | tối hơn khung một bậc (`ink` 25%), trỏ vào thì sáng lên (trắng 16%) |
| `Button` `segment` | chọn một trong vài cách xem | đặt trong `Segments`, cỡ `segment`; đang chọn thì nền `primary` |
| `NativeSelect` | chọn một trong nhiều mục | luôn có nhãn; dùng ô chọn của trình duyệt nên chạy tốt trên điện thoại |
| `Table` | bảng ngắn, không cần sắp xếp | bắt buộc có `label`; cao tối đa 560px rồi cuộn trong khung, giữ hàng tiêu đề; cột số thêm `num` |
| `Input` | ô gõ chữ | luôn có nhãn |
| `AlertDialog` | nền của `Confirm` | không dùng trực tiếp |
| `Alert` | nền của `Notice` | không dùng trực tiếp |
| `Skeleton` | nền của `Loading` | không dùng trực tiếp |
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

Không dùng thư viện biểu đồ, khác với shadcn-admin (Recharts): các hình ở đây phải vẽ được ngưỡng riêng, phút chưa trọn, số thiếu và số có nhiễu. Biểu đồ có trục vẽ bằng SVG với các lớp `.plot` trong `src/styles/index.css` và theo bề rộng thật của khung (`src/lib/width.ts`), nên chữ luôn đúng 12px; hẹp quá thì khung cuộn ngang. Cung tròn, cột nhỏ và biểu đồ theo phút là SVG riêng. Cột ngang, thanh tỉ lệ và bảng nhiệt là HTML.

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
- Chữ trong hình dùng màu chữ, không dùng màu của chuỗi, trừ tên và số của hai đường ở biểu đồ theo phút.
- Có hai chuỗi trở lên thì ghi tên từng chuỗi. Hiện không hình nào quá hai chuỗi; cần thêm màu thì kiểm với người mù màu trước.
- Hình có trục có `aria-label` nói điều chính, và mọi số của nó đọc được ở một bảng hoặc trong chính nhãn đó (PSI theo cửa sổ). Cột nhỏ trong ô chỉ cho thấy dáng nên `aria-hidden`; số nằm ở thẻ "Theo phút".
- Dữ liệu thiếu thì để hở và ghi "–", không nối qua và không vẽ thành 0.

## 9. Kết quả ROP và ảnh đáy mắt

| Giá trị | Hình | Chữ |
|---|---|---|
| Có | đặc, nền `rop` | "Có ROP" hoặc "ROP giai đoạn 2" |
| Không | rỗng, viền liền | "Không ROP" |
| Chưa rõ | rỗng, viền đứt | "Chưa rõ" |

Ở mọi trang, hình tròn là nhãn của bộ dữ liệu, hình vuông là dự đoán của mô hình. Cùng quy tắc đặc, rỗng, viền đứt.

- "Dự đoán" là của mô hình, "Nhãn" là của bộ dữ liệu. Không trộn hai từ này và không viết "chẩn đoán" cho cả hai.
- Ở trang ảnh, điểm có ROP đi kèm ngưỡng; nhãn "Chưa hiệu chỉnh" và "Giả lập" nằm ngay dưới số. Trong bảng của dòng thời gian, các chữ này nằm ở tiêu đề cột.
- Điểm dưới 100% không được làm tròn thành 100%, và điểm khác ngưỡng không được hiện như bằng ngưỡng (`beside`).
- Ảnh nằm trên nền `photo`, hiện trọn vẹn (`object-contain`), không đặt chữ hay hình lên trên.
- Grad-CAM chỉ hiện khi người dùng bấm, kèm thang "ít" tới "nhiều" và câu: "Đây là cách mô hình nhìn ảnh, không phải vị trí tổn thương."
- Bản đồ nhiệt của mô hình khác với mô hình đã dự đoán thì không được hiện.
- Ảnh tương tự luôn kèm câu: "Giống về hình ảnh không có nghĩa là cùng chẩn đoán."
- Con mắt ở trang trực tiếp do `tools/draw_eye.py` tính bằng công thức, không lấy từ ảnh bệnh nhân. Điểm sáng nói về cảnh báo drift, không chỉ vị trí tổn thương.

## 10. Trạng thái của trang

| Trạng thái | Cách hiện |
|---|---|
| Đang tải lần đầu | `Loading` ở chỗ nội dung sẽ hiện |
| Trống | `Notice` nói vì sao trống, và làm gì tiếp nếu có việc để làm |
| Một phần lỗi | `Problem` ở đúng phần đó; phần còn lại vẫn dùng được |
| Đọc lại bị lỗi | giữ số cũ, làm mờ còn 85%, thêm câu "Số bên dưới là lần đọc được gần nhất." (trang tải ảnh: "Bảng bên dưới…"); số vẫn ghi đúng khoảng xem của nó |
| Hết phiên | `Problem` kèm đường tới trang đăng nhập |
| Không có quyền | nói trang dành cho ai; không gọi API của trang |
| Đang gửi | nút đổi chữ, ví dụ "Đang gửi…", và không bấm được lần nữa |

## 11. Chuyển động

| Chuyển động | Thông số |
|---|---|
| Sang trang khác | nội dung cũ mờ và nhòe đi trong 0,2 giây; khung và sân khấu đứng yên. Trình duyệt chưa có View Transitions thì đổi ngay |
| Thẻ hiện ra | mờ tới rõ, lên 18px, trong 0,5 giây; thẻ sau trễ hơn thẻ trước 0,065 giây, theo thứ tự đọc |
| Trỏ vào thẻ nhỏ | lên 4px trong 0,2 giây, bóng sâu hơn, viền sáng hẳn |
| Nút khi nhấn | thu còn 97% |
| Cột, thanh, cung tròn khi mở trang | dài ra từ 0 trong 0,7 tới 1 giây, cột sau trễ hơn cột trước (`.grow-x`, `.grow-y`, `.arc-in`) |
| Số đổi | 0,6 giây, chỉ giữa hai số thật |
| Cung tròn, thanh tỉ lệ khi số đổi | 0,5 tới 0,7 giây |
| Đường nối các lượt khám | được vẽ ra một lần khi mở, mỗi đoạn 0,35 giây và lần lượt |
| Đổi cửa sổ, đổi lượt khám | vệt chọn trượt sang chỗ mới trong 0,35 giây, thanh phân bố đổi độ dài trong 0,5 giây |
| Xem trước phần ε bị trừ | sọc hiện trong 0,3 giây khi trỏ hoặc chuyển tiêu điểm vào một bảng |
| Đổi giữa ảnh và Grad-CAM | ảnh mới hiện dần trong 0,3 giây |
| Thanh bên thu gọn hay mở, menu, hộp tìm nhanh | 0,2 tới 0,3 giây |
| Điểm sáng, vệt quét | lặp để trang trí; chỉ ở trang trực tiếp và có nút tạm dừng |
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

## 13. Tiếp cận

- Mỗi trang có một `h1`; tiêu đề không nhảy bậc. Nhóm ô số không có tiêu đề nhìn thấy thì thêm `h2` với lớp `sr-only`.
- Cột sắp xếp được có `aria-sort`.
- Mọi thao tác đều làm được bằng bàn phím và có viền `ring` 2px. Biểu đồ PSI bấm được bằng chuột; bàn phím dùng ô chọn "Phân bố ở cửa sổ". Vùng cuộn ngang có `tabIndex={0}` và tên.
- Nút bật tắt dùng `aria-pressed`, nhóm thẻ dùng Radix Tabs, menu và hộp thoại dùng Radix.
- Thay đổi quan trọng được đọc lên bằng `role="status"` hoặc `aria-live="polite"`; lỗi dùng `role="alert"`.
- Có đường "Tới nội dung" ở đầu trang. Chuyển trang thì tiêu điểm về đầu nội dung và tên cửa sổ đổi theo.
- Chưa kiểm: phóng chữ 200%, trình đọc màn hình thật, Safari, Firefox và điện thoại thật.

## 14. Mẫu từng trang

| Trang | Bố cục khi đủ rộng |
|---|---|
| Trang chính `/` | mỗi trang một thẻ: biểu tượng, tên, số mới nhất đọc từ API của chính trang đó, đơn vị, rồi trạng thái; cả thẻ bấm được. Chưa đo được thì là một câu, không phải số 0; số đã cũ thì trạng thái ghi rõ. Dòng thời gian chỉ có mô tả, vì đọc danh sách bệnh nhân chỉ để đếm là mở dữ liệu khi chưa cần. Khi chưa đăng nhập là bảng chọn tài khoản mô phỏng ở giữa |
| Tải ảnh `/upload/` | hai khối chồng nhau: chọn ảnh (ca khám bên trái, vùng thả tệp bên phải, rồi bảng ảnh sắp gửi) và ảnh đã tải, có nhóm nút lọc theo tình trạng kèm số ảnh của từng nhóm |
| Phát lại trực tiếp `/live/` | khối nền biển có ba cột: nhịp và tỉ lệ; con mắt, số chính và ba ô; vận hành. Bên dưới là biểu đồ theo phút chiếm cả hàng, đổi được sang bảng |
| Drift `/drift/` | hàng đầu: trạng thái viết to bên trái; bên phải là PSI so với ngưỡng của mọi đặc trưng. Hàng dưới: cửa sổ đang gom. Dưới: ô chọn cửa sổ, rồi các đặc trưng, đang báo đứng trước; đặc trưng đầu chiếm cả hàng, hai đặc trưng sau chia đôi. Cuối: cách tính |
| Dòng thời gian `/timeline/` | bộ chọn bệnh nhân ngay dưới tên trang; hình các lượt chiếm cả hàng; dưới: lượt đang chọn bên trái, ảnh của lượt đó bên phải, hai nút để sang lượt trước và lượt sau |
| Chi tiết ảnh `/image/` | trái: ảnh, đứng yên khi cuộn; phải: dự đoán, thông tin ảnh, chuỗi truy vết với điều còn thiếu nằm đúng ở mắt xích của nó, mã băm thu gọn. Dưới cùng là tám ảnh tương tự, bốn ảnh một hàng |
| Thống kê chung `/shared/` | trái: ngân sách ε; phải: danh sách bảng, mỗi bảng một dòng có nút ghi giá. Bảng kết quả chiếm cả hàng bên dưới |
| Hạ tầng `/admin/system/` | mỗi phần của hệ thống một thẻ; dưới: dung lượng MongoDB theo bảng, thông tin API và khóa đang giữ |
| Job suy luận `/admin/jobs/` | bộ chọn đơn vị và khoảng ngày cạnh tên trang; bốn con số; biểu đồ theo ngày, phần lỗi kẻ sọc; theo đơn vị và lỗi hay gặp; job gần đây có nút hủy, chạy lại |
| Dữ liệu và pipeline `/admin/data/` | ảnh theo nguồn; phiên bản dữ liệu cạnh lần đồng bộ; các lần đo tốc độ, cách nào trả lời sai thì ghi rõ |
| Mô hình `/admin/models/` | mô hình đang dùng, rồi bảng các mô hình với nút kích hoạt |
| Tài khoản và quyền `/admin/users/` | bảng tài khoản có tìm và lọc, rồi bảng quyền theo vai trò. `?id=` mở một tài khoản: trạng thái cạnh vai trò, dưới là từng quyền với kết quả tính lại ngay khi sửa |
| Đơn vị `/admin/orgs/` | mỗi đơn vị một thẻ. `?id=` mở một đơn vị: thông tin và nút khóa bên trái, tính năng bên phải |
| Bảo mật `/admin/security/` | ba con số; các điều đã kiểm, cần sửa đứng đầu; quyền hỗ trợ đang mở |
| Nhật ký `/admin/audit/` | bộ lọc, rồi bảng: lúc nào, ai, việc gì, đổi gì |

Trang quản trị dùng khung `Board` (`src/features/admin/Board.tsx`): kiểm quyền, đọc lại định kỳ, lỗi thì giữ số cũ và nói rõ. Trang sửa giữ phần đang sửa khi số mới về; có người khác vừa sửa thì không cho lưu đè.

## 15. Thêm một trang mới

1. Khai báo trang trong `src/lib/pages.ts`: đường dẫn, nhóm, biểu tượng, tên, mô tả, quyền, dành cho ai. Thanh bên, tìm nhanh, trang chính và thư mục trong bản build tự có theo.
2. Tạo `src/features/<tên>/index.tsx` và thêm một dòng `page(…)` trong `src/router.tsx`.
3. Bọc nội dung bằng `Gate`, mở đầu bằng `PageHead`.
4. Xếp nội dung bằng `Card`; khối có bảng hay biểu đồ thì thêm `flat`. Xếp cột bằng mốc `@…/content`.
5. Bảng, khung biểu đồ và ô nhỏ (`.inset`) phải nằm trong thẻ. Muốn trang có số ở trang chính thì thêm vào `src/features/home/Glance.tsx`.
6. Làm đủ các trạng thái ở mục 10 trước khi chỉnh cho đẹp.
7. Gắn `Origin` cạnh mọi số không chắc.
8. Cần màu mới thì thêm cả nền sáng lẫn nền tối vào `src/styles/tokens.css`, vào bảng ở mục 2 và vào danh sách cặp tương phản trong `tests/tokens.test.ts`.
9. Thêm trang vào `tests/a11y.test.tsx`, rồi xem ở 320, 375, 768, 1024, 1280, 1440 và 1920px, cả hai nền.

## 16. Kiểm tra

| Kiểm gì | Ở đâu |
|---|---|
| Tương phản, mù màu, màu viết ngoài token, tên màu không có thật, font ngoài, thang Grad-CAM | `tests/tokens.test.ts` |
| Tệp này khớp với token, tương phản và component | `tests/design-system.test.ts` |
| Cấu trúc trang bằng axe, các trạng thái đang tải, lỗi, không có quyền, chuyển trang, tìm nhanh, đổi nền, menu | `tests/a11y.test.tsx` |
| Hành vi từng trang | `tests/pages.test.tsx`, `tests/upload.test.tsx`, `tests/admin.test.tsx` |

Test chạy trong jsdom nên không thấy trang được vẽ ra sao. Tràn ngang, chữ chồng nhau và màu thật trên kính phải xem bằng trình duyệt, ở cả hai nền.
