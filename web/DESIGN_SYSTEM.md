# Hệ thống thiết kế

Áp dụng cho mọi trang trong `web/`. Tệp này mô tả đúng những gì mã đang dùng: khi đổi màu, bo góc, bóng hay tên component thì sửa cả ở đây. `tests/design-system.test.ts` so tệp này với `app/tokens.css`, với tương phản tính được và với tên component có thật.

Mục lục: [1. Nguyên tắc](#1-nguyên-tắc) · [2. Màu](#2-màu) · [3. Chữ](#3-chữ) · [4. Khoảng cách, bo góc, bóng](#4-khoảng-cách-bo-góc-bóng) · [5. Chất liệu](#5-chất-liệu) · [6. Bố cục](#6-bố-cục) · [7. Component](#7-component) · [8. Biểu đồ](#8-biểu-đồ) · [9. Kết quả ROP và ảnh đáy mắt](#9-kết-quả-rop-và-ảnh-đáy-mắt) · [10. Trạng thái của trang](#10-trạng-thái-của-trang) · [11. Chuyển động](#11-chuyển-động) · [12. Câu chữ và số](#12-câu-chữ-và-số) · [13. Tiếp cận](#13-tiếp-cận) · [14. Mẫu từng trang](#14-mẫu-từng-trang) · [15. Thêm một trang mới](#15-thêm-một-trang-mới) · [16. Kiểm tra](#16-kiểm-tra)

## 1. Nguyên tắc

Phong cách là kính mờ trên nền xanh xám rất nhạt: thẻ trắng bán trong suốt, bo góc lớn, bóng mỏng, số to và mảnh. Khi vẻ đẹp và độ đúng mâu thuẫn, độ đúng thắng:

1. **Không dựng số.** Trang chỉ hiện số API trả về. Số chạy mượt giữa hai lần đọc thật, không tự dao động cho sinh động.
2. **Số không chắc phải nói là không chắc**, ngay cạnh con số: giả lập, chưa hiệu chỉnh, chưa xác nhận, có nhiễu.
3. **Chưa rõ không phải là không.** Nhãn thiếu, ô bị ẩn và số không đo được có cách hiện riêng, không thành "Không ROP" hay 0.
4. **Không chỉ dùng màu để phân biệt.** Luôn kèm hình, biểu tượng hoặc chữ.
5. **Màu trạng thái nói về hệ thống, không nói về bệnh.** Đỏ, vàng, xanh lá và san hô không dùng cho kết quả ROP.
6. **Ảnh đáy mắt là chính.** Ảnh nằm trên nền đen, không bị cắt, không có gì đè lên, trừ bản đồ nhiệt khi người dùng bật.

## 2. Màu

Mã màu chỉ viết trong `app/tokens.css`. Bảng màu sẵn có của Tailwind đã tắt, nên `text-slate-500` không có tác dụng. Trong mã dùng tên: `bg-card`, `text-muted-foreground`, `var(--color-cyan-1)`. Chỉ có giao diện sáng.

### Nền và chữ

| Tên | Mã | Dùng cho |
|---|---|---|
| `background` | `#f0f4f8` | nền trang, ở giữa dải chuyển sắc tỏa tròn |
| `canvas-edge` | `#e6ecf2` | nền trang ở mép |
| `card` | `#ffffff` | nền ô nhập, vùng thả tệp; pha 65% để thành kính |
| `card-foreground` | `#0f172a` | chữ trên `card` |
| `popover` | `#ffffff` | bảng menu trượt ra |
| `popover-foreground` | `#0f172a` | chữ trên `popover` |
| `foreground` | `#0f172a` | chữ chính, cũng là chữ trên mọi ô chuyển sắc sáng |
| `muted` | `#f1f5f9` | hàng tiêu đề của bảng |
| `muted-foreground` | `#475569` | chữ phụ, nhãn trục |
| `border` | `#e2e8f0` | đường kẻ, rãnh của thang và cung tròn |
| `input` | `#64748b` | viền ô nhập, chấm quanh cung tròn, thanh cuộn |
| `ring` | `#0369a1` | viền khi chọn bằng bàn phím |

### Hành động

| Tên | Mã | Dùng cho |
|---|---|---|
| `primary` | `#0369a1` | nút chính |
| `primary-hover` | `#075985` | nút chính khi trỏ vào |
| `primary-active` | `#0c4a6e` | nút chính khi nhấn |
| `primary-foreground` | `#ffffff` | chữ trên nút chính |
| `link` | `#075985` | liên kết, luôn có gạch chân |
| `secondary` | `#e0f2fe` | nút phụ |
| `secondary-foreground` | `#075985` | chữ trên nút phụ |
| `accent` | `#d3ebfa` | nền khi trỏ vào nút phụ, cột đang chọn trong biểu đồ |
| `accent-foreground` | `#0c4a6e` | chữ trên `accent` |
| `nav` | `#1e293b` | mục đang chọn: trang hiện tại, thẻ, khoảng xem |
| `nav-foreground` | `#ffffff` | chữ trên `nav` |
| `destructive` | `#dc2626` | để dành cho nút xóa, hiện chưa trang nào dùng |
| `destructive-hover` | `#b91c1c` | như trên, khi trỏ vào |
| `destructive-foreground` | `#ffffff` | chữ trên `destructive` |

### Ô chuyển sắc

Mỗi ô đi từ màu 1 tới màu 2. Chữ trên bốn ô sáng luôn là `foreground`: chữ trắng chỉ đạt từ 1,3 tới 3,9 lần, không đọc được với nhiều người.

| Tên | Mã | Dùng cho |
|---|---|---|
| `cyan-1` | `#38bdf8` | số vận hành bình thường, cung tròn, thanh ngang của `Meter` |
| `cyan-2` | `#2dd4bf` | cuối dải xanh |
| `coral-1` | `#fb7185` | lỗi và cảnh báo drift; không bao giờ là kết quả ROP |
| `coral-2` | `#f97316` | cuối dải san hô, điểm sáng khi có cảnh báo |
| `lavender-1` | `#c084fc` | số dự đoán có ROP trong thống kê vận hành |
| `lavender-2` | `#a855f7` | cuối dải tím |
| `sky-1` | `#bae6fd` | chi phí |
| `sky-2` | `#7dd3fc` | cuối dải xanh nhạt |
| `slate-1` | `#475569` | thẻ sóng, đầu dải |
| `slate-2` | `#64748b` | thẻ sóng, giữa dải |
| `slate-3` | `#e2a898` | thẻ sóng, góc cuối; không đặt chữ ở đây |
| `wave-panel` | `#334155` | khung tối chứa biểu đồ sóng |
| `wave-foreground` | `#ffffff` | chữ trên khung tối và nửa đầu thẻ sóng |
| `wave-queued` | `#fdba74` | đường "Gửi vào" |
| `wave-done` | `#67e8f9` | đường "Có dự đoán" |

### Trạng thái của hệ thống

| Tên | Mã | Dùng cho |
|---|---|---|
| `success` | `#15803d` | biểu tượng xong |
| `success-soft` | `#dcfce7` | nền thông báo xong |
| `warning` | `#854d0e` | biểu tượng cảnh báo |
| `warning-soft` | `#fef9c3` | nền cảnh báo |
| `error` | `#b91c1c` | biểu tượng và chữ báo lỗi |
| `error-soft` | `#fee2e2` | nền báo lỗi |
| `neutral` | `#475569` | biểu tượng thông tin |

### Dữ liệu

| Tên | Mã | Dùng cho |
|---|---|---|
| `rop` | `#1e293b` | hình và nhãn "Có ROP" |
| `rop-foreground` | `#ffffff` | chữ trên `rop` và trên nền ảnh |
| `photo` | `#000000` | nền sau ảnh đáy mắt |
| `chart-1` | `#2563eb` | chuỗi thứ nhất; biểu đồ một chuỗi luôn dùng màu này |
| `chart-2` | `#ea580c` | chuỗi thứ hai; bốn màu còn lại để dành, hiện biểu đồ nào cũng chỉ có một chuỗi hoặc dùng màu riêng |
| `chart-3` | `#0d9488` | chuỗi thứ ba |
| `chart-4` | `#9333ea` | chuỗi thứ tư |
| `chart-5` | `#b7791f` | chuỗi thứ năm; từ chuỗi thứ sáu thì gộp thành "khác" |
| `heat-1` | `#dbeafe` | bảng nhiệt, thấp nhất |
| `heat-2` | `#bfdbfe` | |
| `heat-3` | `#93c5fd` | |
| `heat-4` | `#60a5fa` | |
| `heat-5` | `#2563eb` | từ bậc này chữ đổi sang `heat-on-dark` |
| `heat-6` | `#1e40af` | bảng nhiệt, cao nhất |
| `heat-on-dark` | `#ffffff` | chữ trên hai bậc đậm |
| `cam-1` | `#172554` | Grad-CAM, ít ảnh hưởng nhất |
| `cam-2` | `#1d4ed8` | |
| `cam-3` | `#0ea5e9` | |
| `cam-4` | `#67e8f9` | Grad-CAM, nhiều ảnh hưởng nhất |

Bốn màu `cam-*` phải giống `COLORS` trong `services/inference/gradcam.py`, vì lớp màu được tô sẵn lên ảnh ở máy chủ. Thứ tự `chart-1` tới `chart-5` đã được kiểm với người mù màu đỏ và xanh lá, nên không đổi chỗ.

### Tương phản đo được

Chữ cần từ 4,5 lần, hình và viền cần từ 3 lần. Số dưới đây làm tròn xuống. Ngoại lệ: phần đầy của cung tròn và thanh tỉ lệ so với rãnh chỉ khoảng 1,5 tới 2,1 lần ở dải xanh, nên giá trị luôn được ghi bằng chữ ngay cạnh.

| Chữ hoặc hình | Trên nền | Tỉ lệ |
|---|---|---|
| `foreground` | `background` | 16,1 |
| `muted-foreground` | `background` | 6,8 |
| `muted-foreground` | `canvas-edge` | 6,3 |
| `muted-foreground` | `card` | 7,5 |
| `link` | `canvas-edge` | 6,3 |
| `primary-foreground` | `primary` | 5,9 |
| `nav-foreground` | `nav` | 14,6 |
| `foreground` | `cyan-1` | 8,3 |
| `foreground` | `coral-2` | 6,3 |
| `foreground` | `lavender-2` | 4,5 |
| `foreground` | `sky-2` | 10,7 |
| `wave-foreground` | `wave-panel` | 10,3 |
| `wave-foreground` | `slate-2` | 4,7 |
| `wave-queued` | `wave-panel` | 6,1 |
| `wave-done` | `wave-panel` | 7,1 |
| `warning` | `warning-soft` | 6,3 |
| `error` | `error-soft` | 5,2 |
| `success` | `success-soft` | 4,5 |
| `input` | `background` | 4,3 |

Kính trong suốt nên màu nền thật của thẻ nằm giữa `card` và màu ngay phía sau. Phía sau thẻ chỉ có nền trang, vì vậy cả hai đầu mút đều đã được kiểm. Không đặt thẻ kính lên ảnh hay ô chuyển sắc: khi đó không còn biết chắc tương phản.

## 3. Chữ

Font Inter, ba độ đậm 400, 500, 600, đóng gói trong bản build. Không tải font từ máy chủ khác.

| Vai trò | Cỡ | Đậm | Cách viết |
|---|---|---|---|
| Tên trang (`h1`) | 1,875rem; từ 640px là 2,25rem | 500 | `PageHead`; trang trực tiếp đặt `h1` thẳng vào lưới |
| Con số chính của trang | 3,75rem | 500 | `text-6xl font-medium tracking-tight` |
| Số trong cung tròn, số dư ε | 2,5rem | 500 | `Dial`; trang thống kê chung |
| Câu trả lời của trang (`h2`) | 1,75rem | 500 | trạng thái drift, lượt khám đang chọn, thẻ đầu ở trang đầu |
| Số trong ô | 1,75rem; độ trễ 1,5rem vì dài hơn | 500 | `Tile` |
| Số trong nút khoảng xem | 1,125rem | 500 | trang trực tiếp |
| Tiêu đề khối lớn (`h2`) | 1,25rem | 600 | `h2` thường |
| Tiêu đề thẻ nhỏ (`h2`) | 1rem | 600 | `CardTitle` |
| Tên ô số (`h3`) | 0,875rem | 500 | `Tile` |
| Thanh điều hướng | 0,9375rem; từ 1280px tới 1439px là 0,875rem và bỏ biểu tượng | 500 | `Shell` |
| Chữ thường | 1rem | 400 | mặc định, mỗi dòng tối đa 70 ký tự |
| Chữ phụ, bảng, nút | 0,875rem | 400 tới 600 | `.note`, `Table`, `Button` |
| Nhãn kết quả ROP, chữ phụ của bảng nhiệt | 0,8125rem | 400 tới 500 | `RopBadge` |
| Nhãn trong biểu đồ | 12px thật trên màn hình | 400 | `.plot text`, hình vẽ theo `useWidth` |

- Chữ nhỏ nhất là 12px, chỉ dùng cho nhãn trục, hai đầu thang và chữ "phút" trong nút khoảng xem.
- Số trong bảng, trong ô và số có thể thay đổi thêm lớp `.num` để mọi chữ số rộng bằng nhau.
- Số lớn thu hẹp khoảng cách chữ (`tracking-tight`). Không viết hoa toàn bộ, không dùng độ đậm 700.

## 4. Khoảng cách, bo góc, bóng

Khoảng cách theo thang 4px của Tailwind.

| Chỗ | Giá trị |
|---|---|
| Giữa các khối | 20px; từ 1280px là 16px |
| Giữa các thẻ trong một nhóm | 16px |
| Lề trong thẻ nhỏ | 20px; từ 1280px là 16px |
| Lề trong khối lớn | 16px; từ 768px là 24px. Khối ảnh đáy mắt hẹp hơn: 12px và 16px |
| Lề hai bên trang | 16px; từ 768px là 32px |
| Dưới tên trang | 20px |

| Tên | Giá trị | Dùng cho |
|---|---|---|
| `--radius-sm` | `6px` | ô của bảng nhiệt, thang màu |
| `--radius-md` | `12px` | thông báo, ảnh thu nhỏ, khung sóng, nhãn nguồn gốc |
| `--radius-lg` | `20px` | bảng, biểu đồ và ảnh nằm trong khối lớn |
| `--radius-xl` | `28px` | mọi thẻ, khung chờ |
| `--shadow-glass` | `0 8px 32px rgba(31, 38, 135, 0.05)` | thẻ kính và ô chuyển sắc |
| `--shadow-lift` | `0 14px 40px rgba(31, 38, 135, 0.1)` | thẻ nhỏ khi trỏ vào |

Góc của khối bên trong luôn nhỏ hơn góc của khối bọc ngoài. Nút, thẻ chọn, ô chọn và nhãn kết quả là viên thuốc (`rounded-full`, `rounded-2xl`).

## 5. Chất liệu

| Lớp | Trông thế nào | Dùng khi |
|---|---|---|
| `.glass` | trắng 65%, viền trắng 80%, làm mờ 20px, bóng mỏng | mặc định cho thẻ, nút tròn, mục menu |
| `.glass` trong `.glass` | lớp trắng thứ hai, không làm mờ và đổ bóng lại | bảng, biểu đồ, thông báo nằm trong khối lớn |
| `.tile .tile-cyan` | dải xanh | số vận hành bình thường |
| `.tile .tile-coral` | dải san hô | lỗi, cảnh báo |
| `.tile .tile-lavender` | dải tím | số dự đoán có ROP |
| `.tile .tile-sky` | dải xanh nhạt | chi phí |
| `.tile-wave` | dải đá xám ngả ấm, chữ trắng | thẻ sóng ở trang trực tiếp |
| `.part-cyan`, `.part-coral`, `.part-lavender` | dải ngang | phần đã đầy của thanh tỉ lệ |
| `.spend` | sọc chéo đậm trên trắng | phần ngân sách sắp bị trừ, khi xem trước |

Ô chuyển sắc dành cho số cần thấy từ xa ở trang trực tiếp. Các trang khác dùng kính. Riêng khối trạng thái của trang drift đổi nền `warning-soft` khi đang có cảnh báo.

## 6. Bố cục

- Khung trang rộng tối đa 1504px, như nhau ở mọi trang để thanh điều hướng không nhảy khi chuyển trang.
- Từ trên xuống: thanh điều hướng, tên trang, nội dung, dòng cuối trang. Dòng cuối luôn là "Dữ liệu công khai đã khử định danh, người dùng mô phỏng. Không dùng để chẩn đoán."
- Câu trả lời đứng trước, bằng chứng đứng ngay cạnh, cách tính đứng cuối trang.
- Khối không chia đều. Mỗi trang có một khối trội hơn hẳn: rộng hơn, hoặc chữ to hơn. Tránh hàng ba thẻ giống nhau.
- Tỉ lệ cột từ 1280px: drift 42 và 58, thống kê chung 38 và 62, chọn ảnh để tải 28 và 72, dòng thời gian 30 và 70 ở hàng dưới hình, trang đầu 36 và 64. Trang ảnh chia đôi từ 768px, ảnh chiếm 55; từ 1280px ảnh chiếm 45 vì đã đủ lớn. Trang trực tiếp có ba cột, phần chính ở giữa.
- Thứ tự trong mã trùng thứ tự nhìn thấy, không đảo bằng CSS.
- Trang trực tiếp vừa một màn hình 1440 × 900. Trang khác được cuộn dọc. Không trang nào cuộn ngang; bảng và biểu đồ rộng thì cuộn trong khung của mình.

| Mốc | Chiều rộng | Thay đổi |
|---|---|---|
| mặc định | dưới 640px | một cột, menu trong bảng trượt |
| `sm` | 640px | tên trang to hơn, ô số thành hàng |
| `md` | 768px | hai cột cho thẻ nhỏ, lề rộng hơn |
| `xl` | 1280px | đủ cột, menu hiện thành hàng viên thuốc, khoảng cách gọn lại |

Trên màn hình nhỏ, trạng thái đứng đầu, đoạn giải thích dài đứng sau phần chính. Hình con mắt ở trang đầu ẩn dưới 1280px.

## 7. Component

### Khung và thẻ (`components/Glass.tsx`)

| Tên | Dùng cho | Ghi chú |
|---|---|---|
| `Card` | mọi thẻ | `kind`: `glass` (mặc định), `tile tile-…`, hoặc `bg-warning-soft` cho trạng thái drift đang báo. `turn`: thứ tự hiện ra. `flat`: khối lớn chứa bảng, biểu đồ, biểu mẫu; lề rộng hơn và không nổi lên khi trỏ vào |
| `CardTitle` | tiêu đề thẻ nhỏ | là `h2` cỡ 1rem |
| `Dial` | một giá trị trên thang có hai đầu rõ ràng | `mark` vẽ vạch ngưỡng. `label` đọc đủ giá trị, thang và ngưỡng. Ở nhịp dự đoán, đầu thang là số tròn trên phút cao nhất nên có thể đổi |
| `Meter` | một phần của tổng, vẽ thành thanh ngang | cửa sổ đang gom, ngân sách ε. `spend` vẽ sọc phần sắp mất đi |
| `Num` | số cập nhật liên tục | chạy từ số cũ tới số mới trong 0,6 giây |
| `Eye` | hình minh họa | trang nào dùng cũng ghi "Hình minh họa" bên dưới |

### Chung (`components/Common.tsx`, `components/Gate.tsx`)

| Tên | Dùng cho | Ghi chú |
|---|---|---|
| `PageHead` | tên trang | `about`: một đoạn ngắn. `back`: đường về trang trước. `side`: bộ chọn áp dụng cho cả trang |
| `Notice` | trạng thái của hệ thống | `neutral`, `success`, `warning`, `error`; đặt cạnh phần bị ảnh hưởng. Chỉ `error` được đọc lên ngay |
| `Problem` | lỗi từ API | tự đổi mã lỗi thành câu tiếng Việt; hết phiên thì có đường tới trang đăng nhập |
| `RopBadge` | nhãn hoặc dự đoán | xem mục 9 |
| `Origin` | nguồn gốc của con số | "Giả lập", "Chưa hiệu chỉnh", "Chưa xác nhận", "Có nhiễu" |
| `Fact` | một điều đã biết và tên của nó | nằm trong `dl` |
| `Loading` | đang tải | đặt chiều cao gần với khối đầu tiên sẽ hiện; người dùng trình đọc màn hình nghe "Đang tải…" |
| `Gate` | bọc mọi trang trừ trang đầu | lo việc chưa đăng nhập, không có quyền và đang kiểm tra phiên |

### Điều khiển (`components/ui/`)

| Tên | Dùng cho | Ghi chú |
|---|---|---|
| `Button` `default` | việc chính của khối | cao 40px |
| `Button` `secondary` | việc lặp lại ở nhiều dòng | nền xanh nhạt |
| `Button` `outline` | việc phụ, làm lại | viền xám |
| `Button` `ghost` | nút chỉ có biểu tượng, nút trên thanh đầu trang | thêm `glass` khi nằm trên nền trang |
| `Button` `segment` | chọn một trong vài cách xem | đặt trong khung `glass rounded-full p-1`, cỡ `segment`; đang chọn thì nền `nav` |
| `NativeSelect` | chọn một trong nhiều mục | luôn có nhãn; dùng ô chọn của trình duyệt nên chạy tốt trên điện thoại |
| `Table` | bảng | bắt buộc có `label`; cao tối đa 560px rồi cuộn trong khung, giữ hàng tiêu đề; cột số thêm `num` |
| `Badge` | nền của `RopBadge` và `Origin` | không dùng trực tiếp |
| `Alert` | nền của `Notice` | không dùng trực tiếp |
| `Skeleton` | nền của `Loading` | không dùng trực tiếp |
| `Sheet` | menu trên màn hình nhỏ | đóng bằng Esc, bấm ra ngoài hoặc chọn trang |

Trên màn hình cảm ứng, nút, ô chọn và ô nhập cao ít nhất 44px.

### Ô số trực tiếp (`components/LiveCards.tsx`)

| Tên | Dùng cho |
|---|---|
| `Tile` | ô có tên, hình nhỏ, số và chú thích |
| `Bars` | cột nhỏ theo phút; cột cuối nhạt vì phút đó đang chạy |
| `DelayScale` | vị trí trên thang logarit từ 0,5 giây tới 10 phút |
| `Shares` | danh sách tỉ lệ kèm thanh |
| `Wave` | hai đường cùng thang trên khung tối |

### Thanh điều hướng (`components/Shell.tsx`)

Mỗi trang là một viên thuốc cao 44px gồm biểu tượng và tên. Trang hiện tại nền `nav`, chữ trắng, có `aria-current`. Chỉ hiện trang tài khoản có quyền; API mới là nơi chặn quyền. Tên, biểu tượng, mô tả và quyền của từng trang khai báo một lần ở `lib/pages.ts`.

Biểu tượng lấy từ Lucide, 16px trong nút và thanh điều hướng, 20px ở nút mở menu và chuỗi truy vết, 24px ở trang đầu, riêng thẻ đầu 32px. Từ 1280px tới 1439px thanh điều hướng chỉ còn chữ để vừa một hàng. Biểu tượng đứng một mình phải có `aria-label`; đứng cạnh chữ thì `aria-hidden`.

## 8. Biểu đồ

Không dùng thư viện biểu đồ. Biểu đồ có trục vẽ bằng SVG với các lớp `.plot` trong `app/globals.css` và theo bề rộng thật của khung (`lib/width.ts`), nên chữ luôn đúng 12px; hẹp quá thì khung cuộn ngang. Cung tròn, cột nhỏ và thẻ sóng là SVG riêng. Cột ngang, thanh tỉ lệ và bảng nhiệt là HTML.

| Câu hỏi | Hình | Ở đâu |
|---|---|---|
| Đang ở đâu trên thang? | cung tròn | nhịp dự đoán, điểm có ROP |
| Đã được bao nhiêu trên tổng? | thanh ngang | cửa sổ đang gom, ngân sách ε |
| Vượt ngưỡng bao nhiêu lần, khi mỗi thứ có ngưỡng riêng? | thanh ngang chung một vạch ngưỡng | so ba đặc trưng của drift |
| Thay đổi thế nào theo thời gian? | đường | PSI theo cửa sổ, ảnh theo phút |
| Hai phân bố khác nhau ra sao? | cột ngang và vạch so sánh | drift |
| Hai chiều cùng lúc? | bảng nhiệt | thống kê chung |
| Số đếm có sai số? | cột có râu | bệnh nhân theo tháng |
| Diễn biến một bệnh nhân? | điểm theo giai đoạn | dòng thời gian |

- Một hình chỉ có một trục đứng. Hai đại lượng khác đơn vị thì vẽ hai hình.
- Đường dày 2px, lưới mờ, ngưỡng là nét đứt có ghi số. Phút hoặc cửa sổ đang chạy vẽ nét đứt hay nhạt đi vì chưa đủ số.
- Chữ trong hình dùng màu chữ, không dùng màu của chuỗi, trừ hai đường trên khung tối của thẻ sóng.
- Có hai chuỗi trở lên thì có chú giải. Từ sáu chuỗi thì gộp.
- Hình có trục có `aria-label` nói điều chính, và mọi số của nó đọc được ở một bảng hoặc trong chính nhãn đó (PSI theo cửa sổ). Cột nhỏ trong ô chỉ cho thấy dáng nên `aria-hidden`; số nằm ở thẻ "Theo phút".
- Dữ liệu thiếu thì để hở và ghi "–", không nối qua và không vẽ thành 0.

## 9. Kết quả ROP và ảnh đáy mắt

| Giá trị | Hình | Chữ |
|---|---|---|
| Có | đặc, nền `rop` | "Có ROP" hoặc "ROP giai đoạn 2" |
| Không | rỗng, viền liền | "Không ROP" |
| Chưa rõ | rỗng, viền đứt | "Chưa rõ" |

Trong dòng thời gian, hình tròn là nhãn của bộ dữ liệu, hình vuông là dự đoán của mô hình. Cùng quy tắc đặc, rỗng, viền đứt.

- "Dự đoán" là của mô hình, "Nhãn" là của bộ dữ liệu. Không trộn hai từ này và không viết "chẩn đoán" cho cả hai.
- Ở trang ảnh, điểm có ROP đi kèm ngưỡng; nhãn "Chưa hiệu chỉnh" và "Giả lập" nằm ngay dưới số. Trong bảng của dòng thời gian, các chữ này nằm ở tiêu đề cột.
- Điểm dưới 100% không được làm tròn thành 100%, và điểm khác ngưỡng không được hiện như bằng ngưỡng (`beside`).
- Ảnh nằm trên nền `photo`, hiện trọn vẹn (`object-contain`), không đặt chữ hay hình lên trên.
- Grad-CAM chỉ hiện khi người dùng bấm, kèm thang "ít" tới "nhiều" và câu: "Đây là cách mô hình nhìn ảnh, không phải vị trí tổn thương."
- Bản đồ nhiệt của mô hình khác với mô hình đã dự đoán thì không được hiện.
- Ảnh tương tự luôn kèm câu: "Giống về hình ảnh không có nghĩa là cùng chẩn đoán."
- Con mắt ở trang đầu và trang trực tiếp do `tools/draw_eye.py` tính bằng công thức, không lấy từ ảnh bệnh nhân. Điểm sáng nói về cảnh báo drift, không chỉ vị trí tổn thương.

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
| Thẻ hiện ra | mờ tới rõ, lên 14px, phóng từ 0,95 tới 1, trong 0,5 giây; thẻ sau trễ hơn thẻ trước 0,07 giây |
| Trỏ vào thẻ nhỏ | lên 2px trong 0,2 giây, bóng đậm hơn |
| Số đổi | 0,6 giây, chỉ giữa hai số thật |
| Cung tròn, thanh tỉ lệ | 0,5 tới 0,7 giây |
| Đường PSI, đường nối các lượt khám | được vẽ ra một lần khi mở: đường PSI 0,9 giây, mỗi đoạn nối 0,35 giây và lần lượt |
| Đổi cửa sổ, đổi lượt khám | vệt chọn trượt sang chỗ mới trong 0,35 giây, thanh phân bố đổi độ dài trong 0,5 giây |
| Xem trước phần ε bị trừ | sọc hiện trong 0,3 giây khi trỏ hoặc chuyển tiêu điểm vào một bảng |
| Đổi giữa ảnh và Grad-CAM | ảnh mới hiện dần trong 0,3 giây |
| Điểm sáng, vệt quét | lặp để trang trí; chỉ ở trang trực tiếp và có nút tạm dừng |
| Vòng xoay "Đang xử lý", "Đang chạy" | lặp tới khi xong; báo việc đang chạy nên không có nút tạm dừng |

Vật chuyển động phải là thứ vừa đổi, để người xem thấy thao tác của mình tác động vào đâu.

Máy bật chế độ giảm chuyển động thì thẻ không dịch chuyển hay phóng to, chuyển động lặp dừng, số nhảy thẳng tới giá trị mới. Chuyển động lặp để trang trí nào cũng phải có nút tạm dừng.

## 12. Câu chữ và số

- Tiếng Việt, câu ngắn, xưng "bạn". Nút là động từ: "Chọn ảnh", "Xem bảng (trừ 0,5 ε)". Nút tốn ngân sách ghi giá ngay trên nút.
- Báo lỗi nói chuyện gì xảy ra và làm gì tiếp. Mã lỗi lạ, chưa có câu riêng, chỉ nằm trong ngoặc sau câu tiếng Việt để tra cứu. Không đổ lỗi cho người dùng.
- Thuật ngữ giữ nguyên: ROP, drift, PSI, Grad-CAM, p50, p95, ε. Trang dùng nhiều thuật ngữ (drift, thống kê chung, trực tiếp) có câu giải thích ngay trên trang.
- Số theo kiểu Việt Nam qua `lib/format.ts`: `int` "1.234", `dec` "0,5", `pct` "28%", `share` cho tỉ lệ ("< 1%", "> 99%"), `beside` cho điểm đứng cạnh ngưỡng, `bar` cho chính ngưỡng đó (viết đủ chữ số), `day` và `date` "25/12/2026", `clock` "14:05".
- Không có số thì ghi "—" hoặc "Không ghi". Ô bị ẩn vì riêng tư ghi "ẩn". Ước tính thì ghi "khoảng" hoặc "ước tính".
- Đơn vị đi cùng số: "3,1 giây", "512 px", "± 2 điểm %".

## 13. Tiếp cận

- Mỗi trang có một `h1`; tiêu đề không nhảy bậc. Nhóm ô số không có tiêu đề nhìn thấy thì thêm `h2` với lớp `sr-only`.
- Mọi thao tác đều làm được bằng bàn phím và có viền `ring` 2px. Biểu đồ PSI bấm được bằng chuột; bàn phím dùng ô chọn "Phân bố ở cửa sổ". Vùng cuộn ngang có `tabIndex={0}` và tên.
- Nút bật tắt dùng `aria-pressed`, nhóm thẻ dùng Radix Tabs, menu nhỏ dùng Radix Dialog.
- Thay đổi quan trọng được đọc lên bằng `role="status"` hoặc `aria-live="polite"`; lỗi dùng `role="alert"`.
- Có đường "Tới nội dung" ở đầu trang.
- Chưa kiểm: phóng chữ 200%, trình đọc màn hình thật, Safari, Firefox và điện thoại thật.

## 14. Mẫu từng trang

| Trang | Bố cục từ 1280px |
|---|---|
| Trang đầu `/` | trái: lời chào và con mắt; phải: thẻ đầu chiếm cả hàng và chữ to, các thẻ sau nhỏ hơn, cả thẻ bấm được. Khi chưa đăng nhập, bên phải là bảng tài khoản mô phỏng |
| Tải ảnh `/upload/` | hai khối chồng nhau: chọn ảnh (ca khám bên trái, vùng thả tệp bên phải, rồi bảng ảnh sắp gửi) và ảnh đã tải |
| Phát lại trực tiếp `/live/` | ba cột: nhịp và tỉ lệ; con mắt, số chính và ba ô; vận hành và thẻ sóng |
| Drift `/drift/` | hàng đầu: trạng thái viết to bên trái, PSI so với ngưỡng của mọi đặc trưng bên phải. Dưới: ô chọn cửa sổ, rồi các đặc trưng, đang báo đứng trước; đặc trưng đầu chiếm cả hàng, hai đặc trưng sau chia đôi. Cuối: cách tính |
| Dòng thời gian `/timeline/` | bộ chọn bệnh nhân cạnh tên trang; hình các lượt chiếm cả hàng; dưới: lượt đang chọn bên trái, ảnh của lượt đó bên phải, hai nút để sang lượt trước và lượt sau |
| Chi tiết ảnh `/image/` | trái: ảnh, đứng yên khi cuộn; phải: dự đoán, thông tin ảnh, chuỗi truy vết với điều còn thiếu nằm đúng ở mắt xích của nó, mã băm thu gọn. Dưới cùng là dải tám ảnh tương tự |
| Thống kê chung `/shared/` | trái: ngân sách ε; phải: danh sách bảng. Bảng kết quả chiếm cả hàng bên dưới |

## 15. Thêm một trang mới

1. Khai báo trang trong `lib/pages.ts`: đường dẫn, biểu tượng, tên, mô tả, quyền, dành cho ai.
2. Bọc nội dung bằng `Gate`, mở đầu bằng `PageHead`.
3. Xếp nội dung bằng `Card`; khối có bảng hay biểu đồ thì thêm `flat`. Tăng `turn` theo thứ tự đọc.
4. Làm đủ các trạng thái ở mục 10 trước khi chỉnh cho đẹp.
5. Gắn `Origin` cạnh mọi số không chắc.
6. Cần màu mới thì thêm vào `app/tokens.css`, vào bảng ở mục 2 và vào danh sách cặp tương phản trong `tests/tokens.test.ts`.
7. Thêm trang vào `tests/a11y.test.tsx`, rồi xem ở 320, 390, 768, 1024, 1280, 1440 và 1920px.

Không làm:

- viết mã màu trong component, hoặc dùng chữ trắng trên ô sáng;
- dùng đỏ, vàng, xanh lá hay san hô cho kết quả ROP;
- hiện 0 khi thật ra là không có số;
- đặt chữ hay thẻ kính lên ảnh đáy mắt;
- thêm chuyển động lặp để trang trí mà không có nút tạm dừng;
- thêm bóng, bo góc hay cỡ chữ ngoài các bảng trên khi một giá trị có sẵn dùng được.

## 16. Kiểm tra

| Kiểm gì | Ở đâu |
|---|---|
| Tương phản, mù màu, màu viết ngoài token, tên màu không có thật, font ngoài, thang Grad-CAM | `tests/tokens.test.ts` |
| Tệp này khớp với token, tương phản và component | `tests/design-system.test.ts` |
| Cấu trúc trang bằng axe, các trạng thái đang tải, lỗi, không có quyền | `tests/a11y.test.tsx` |
| Hành vi từng trang | `tests/pages.test.tsx`, `tests/upload.test.tsx` |

Test chạy trong jsdom nên không thấy trang được vẽ ra sao. Tràn ngang, chữ chồng nhau và màu thật trên kính phải xem bằng trình duyệt.
