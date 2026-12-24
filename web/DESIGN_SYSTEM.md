# Hệ thống thiết kế

Áp dụng cho mọi trang trong `web/`. Tệp này mô tả đúng những gì mã đang dùng: khi đổi màu, bo góc, bóng hay tên component thì sửa cả ở đây. `tests/design-system.test.ts` so tệp này với `src/styles/tokens.css`, với tương phản tính được và với tên component có thật.

Mục lục: [1. Nguyên tắc](#1-nguyên-tắc) · [2. Màu](#2-màu) · [3. Chữ](#3-chữ) · [4. Khoảng cách, bo góc, bóng](#4-khoảng-cách-bo-góc-bóng) · [5. Chất liệu](#5-chất-liệu) · [6. Bố cục](#6-bố-cục) · [7. Component](#7-component) · [8. Biểu đồ](#8-biểu-đồ) · [9. Kết quả ROP và ảnh đáy mắt](#9-kết-quả-rop-và-ảnh-đáy-mắt) · [10. Trạng thái của trang](#10-trạng-thái-của-trang) · [11. Chuyển động](#11-chuyển-động) · [12. Câu chữ và số](#12-câu-chữ-và-số) · [13. Tiếp cận](#13-tiếp-cận) · [14. Mẫu từng trang](#14-mẫu-từng-trang) · [15. Thêm một trang mới](#15-thêm-một-trang-mới) · [16. Kiểm tra](#16-kiểm-tra)

## 1. Nguyên tắc

Bố cục theo [shadcn-admin](https://github.com/satnaing/shadcn-admin): thanh bên thu gọn được, thanh đầu trang có tìm nhanh, nội dung nằm trên một tấm nổi. Màu chủ đạo là xanh nước biển, có nền sáng và nền tối. Trang trực tiếp là trang trình diễn nên giữ kính mờ, ô chuyển sắc và hình con mắt; các trang khác dùng thẻ phẳng để đọc số liệu. Khi vẻ đẹp và độ đúng mâu thuẫn, độ đúng thắng:

1. **Không dựng số.** Trang chỉ hiện số API trả về. Số chạy mượt giữa hai lần đọc thật, không tự dao động cho sinh động.
2. **Số không chắc phải nói là không chắc**, ngay cạnh con số: giả lập, chưa hiệu chỉnh, chưa xác nhận, có nhiễu.
3. **Chưa rõ không phải là không.** Nhãn thiếu, ô bị ẩn và số không đo được có cách hiện riêng, không thành "Không ROP" hay 0.
4. **Không chỉ dùng màu để phân biệt.** Luôn kèm hình, biểu tượng hoặc chữ.
5. **Màu trạng thái nói về hệ thống, không nói về bệnh.** Đỏ, vàng, xanh lá và san hô không dùng cho kết quả ROP.
6. **Ảnh đáy mắt là chính.** Ảnh nằm trên nền đen, không bị cắt, không có gì đè lên, trừ bản đồ nhiệt khi người dùng bật.

## 2. Màu

Mã màu chỉ viết trong `src/styles/tokens.css`. Bảng màu sẵn có của Tailwind đã tắt, nên `text-slate-500` không có tác dụng. Trong mã dùng tên: `bg-card`, `text-muted-foreground`, `var(--color-cyan-1)`. Nền tối là lớp `.dark` ở thẻ `html`, chỉ ghi lại những tên có giá trị khác.

### Nền và chữ

| Tên | Nền sáng | Nền tối | Dùng cho |
|---|---|---|---|
| `background` | `#f7fbfe` | `#0a1826` | tấm nội dung |
| `foreground` | `#0f172a` | `#e6f0f8` | chữ chính |
| `card` | `#ffffff` | `#0f2234` | thẻ, ô nhập |
| `card-foreground` | `#0f172a` | `#e6f0f8` | chữ trên `card` |
| `popover` | `#ffffff` | `#132a40` | menu thả xuống, hộp tìm nhanh |
| `popover-foreground` | `#0f172a` | `#e6f0f8` | chữ trên `popover` |
| `muted` | `#eef5fa` | `#132a3f` | hàng tiêu đề của bảng, khung nhóm nút, thông báo thường |
| `muted-foreground` | `#475569` | `#a3b8ca` | chữ phụ, nhãn trục |
| `border` | `#d6e3ed` | `#22405a` | đường kẻ, viền thẻ, rãnh của thang |
| `input` | `#64748b` | `#7891a8` | viền ô nhập và nút viền, chấm quanh cung tròn, thanh cuộn |
| `ring` | `#0369a1` | `#38bdf8` | viền khi chọn bằng bàn phím |

### Khung trang

| Tên | Nền sáng | Nền tối | Dùng cho |
|---|---|---|---|
| `sidebar` | `#e6f2fa` | `#071320` | nền ngoài cùng và thanh bên |
| `sidebar-foreground` | `#0f172a` | `#e6f0f8` | chữ trên thanh bên |
| `sidebar-accent` | `#cbe5f5` | `#12324b` | mục thanh bên khi trỏ vào |
| `sidebar-accent-foreground` | `#0c4a6e` | `#e0f2fe` | chữ của mục đó |
| `sea-1` | `#d5ecf9` | `#0d3350` | nền biển của trang trực tiếp, trên cùng |
| `sea-2` | `#f1f8fd` | `#0a1c2d` | nền biển, dưới cùng |

### Hành động

| Tên | Nền sáng | Nền tối | Dùng cho |
|---|---|---|---|
| `primary` | `#0369a1` | `#38bdf8` | nút chính, mục đang chọn, biểu tượng đơn vị và tài khoản |
| `primary-hover` | `#075985` | `#7dd3fc` | nút chính khi trỏ vào |
| `primary-active` | `#0c4a6e` | `#bae6fd` | nút chính khi nhấn |
| `primary-foreground` | `#ffffff` | `#082f49` | chữ trên nền `primary` |
| `link` | `#075985` | `#7dd3fc` | liên kết trong nội dung, luôn có gạch chân |
| `secondary` | `#e0f2fe` | `#14344d` | nút phụ, ô biểu tượng ở trang đầu |
| `secondary-foreground` | `#075985` | `#bae6fd` | chữ trên nút phụ |
| `accent` | `#d3ebfa` | `#17405e` | dòng đang trỏ trong menu, cột đang chọn trong biểu đồ |
| `accent-foreground` | `#0c4a6e` | `#e0f2fe` | chữ trên `accent` |

### Ô chuyển sắc

Mỗi ô đi từ màu 1 tới màu 2. Chữ trên các ô sáng luôn là `ink`, kể cả ở nền tối: chữ trắng trên các màu này không đủ tương phản. Riêng biểu đồ theo phút nền biển sâu thì chữ trắng.

| Tên | Nền sáng | Nền tối | Dùng cho |
|---|---|---|---|
| `ink` | `#0f172a` | như sáng | chữ trên mọi ô chuyển sắc và bốn bậc nhạt của bảng nhiệt, ở cả hai nền |
| `cyan-1` | `#38bdf8` | như sáng | số vận hành bình thường, cung tròn, thanh ngang |
| `cyan-2` | `#22d3ee` | như sáng | cuối dải |
| `ocean-1` | `#93c5fd` | như sáng | số dự đoán có ROP trong thống kê vận hành |
| `ocean-2` | `#60a5fa` | như sáng | cuối dải |
| `sky-1` | `#bae6fd` | như sáng | chi phí |
| `sky-2` | `#7dd3fc` | như sáng | cuối dải |
| `coral-1` | `#fb7185` | như sáng | lỗi và cảnh báo drift khi có thật; không bao giờ là kết quả ROP |
| `coral-2` | `#f97316` | như sáng | cuối dải, điểm sáng khi có cảnh báo |
| `wave-1` | `#082f49` | như sáng | biểu đồ theo phút, góc đậm |
| `wave-2` | `#0b4a6f` | như sáng | biểu đồ theo phút, góc nhạt |
| `wave-foreground` | `#ffffff` | như sáng | chữ trên biểu đồ theo phút |
| `wave-queued` | `#fdba74` | như sáng | đường "Gửi vào" |
| `wave-done` | `#67e8f9` | như sáng | đường "Có dự đoán" |

### Trạng thái của hệ thống

| Tên | Nền sáng | Nền tối | Dùng cho |
|---|---|---|---|
| `success` | `#15803d` | `#4ade80` | biểu tượng xong |
| `success-soft` | `#dcfce7` | `#0f3324` | nền thông báo xong |
| `warning` | `#854d0e` | `#fcd34d` | biểu tượng cảnh báo |
| `warning-soft` | `#fef9c3` | `#3a2f0c` | nền cảnh báo |
| `error` | `#b91c1c` | `#fca5a5` | biểu tượng và chữ báo lỗi |
| `error-soft` | `#fee2e2` | `#451a1f` | nền báo lỗi |
| `neutral` | `#475569` | `#a3b8ca` | biểu tượng thông tin |

### Dữ liệu

| Tên | Nền sáng | Nền tối | Dùng cho |
|---|---|---|---|
| `rop` | `#1e293b` | `#e2e8f0` | hình và nhãn "Có ROP" |
| `rop-foreground` | `#ffffff` | `#0f172a` | chữ trên `rop` |
| `photo` | `#000000` | như sáng | nền sau ảnh đáy mắt |
| `photo-foreground` | `#ffffff` | như sáng | chữ trên nền ảnh khi chưa có ảnh |
| `chart-1` | `#0284c7` | `#38bdf8` | cột và đường của biểu đồ một chuỗi |
| `heat-1` | `#e0f2fe` | như sáng | bảng nhiệt, thấp nhất |
| `heat-2` | `#bae6fd` | như sáng | bậc 2 |
| `heat-3` | `#7dd3fc` | như sáng | bậc 3 |
| `heat-4` | `#38bdf8` | như sáng | bậc 4 |
| `heat-5` | `#0369a1` | như sáng | bậc 5; từ đây chữ đổi sang `heat-on-dark` |
| `heat-6` | `#0c4a6e` | như sáng | bảng nhiệt, cao nhất |
| `heat-on-dark` | `#ffffff` | như sáng | chữ trên hai bậc đậm |
| `cam-1` | `#172554` | như sáng | Grad-CAM, ít ảnh hưởng nhất |
| `cam-2` | `#1d4ed8` | như sáng | bậc 2 |
| `cam-3` | `#0ea5e9` | như sáng | bậc 3 |
| `cam-4` | `#67e8f9` | như sáng | Grad-CAM, nhiều ảnh hưởng nhất |

Bốn màu `cam-*` phải giống `COLORS` trong `services/inference/gradcam.py`, vì lớp màu được tô sẵn lên ảnh ở máy chủ. `wave-queued` và `wave-done` đã được kiểm với người mù màu đỏ và xanh lá.

### Tương phản đo được

Chữ cần từ 4,5 lần, hình và viền cần từ 3 lần, ở cả hai nền. Số dưới đây làm tròn xuống. Ngoại lệ: phần đầy của cung tròn và thanh tỉ lệ so với rãnh thấp hơn 3 lần ở nền sáng, nên giá trị luôn được ghi bằng chữ ngay cạnh.

| Chữ hoặc hình | Trên nền | Nền sáng | Nền tối |
|---|---|---|---|
| `foreground` | `background` | 17,1 | 15,5 |
| `foreground` | `sidebar` | 15,6 | 16,1 |
| `muted-foreground` | `background` | 7,2 | 8,7 |
| `muted-foreground` | `card` | 7,5 | 7,9 |
| `muted-foreground` | `sidebar` | 6,6 | 9,1 |
| `muted-foreground` | `sea-1` | 6,2 | 6,3 |
| `link` | `card` | 7,5 | 9,6 |
| `link` | `sea-1` | 6,1 | 7,8 |
| `primary-foreground` | `primary` | 5,9 | 6,4 |
| `ink` | `cyan-1` | 8,3 | 8,3 |
| `ink` | `ocean-2` | 7,0 | 7,0 |
| `ink` | `sky-2` | 10,7 | 10,7 |
| `ink` | `coral-1` | 6,6 | 6,6 |
| `wave-foreground` | `wave-2` | 9,4 | 9,4 |
| `wave-queued` | `wave-2` | 5,6 | 5,6 |
| `wave-done` | `wave-2` | 6,5 | 6,5 |
| `success` | `success-soft` | 4,5 | 7,9 |
| `warning` | `warning-soft` | 6,3 | 9,1 |
| `error` | `error-soft` | 5,2 | 7,7 |
| `input` | `background` | 4,5 | 5,4 |
| `chart-1` | `card` | 4,0 | 7,5 |

Kính trong suốt nên màu nền thật của thẻ nằm giữa `card` và màu nền biển phía sau; cả hai đầu mút đều đã được kiểm. Không đặt thẻ kính lên ảnh hay ô chuyển sắc: khi đó không còn biết chắc tương phản.

## 3. Chữ

Font Inter, ba độ đậm 400, 500, 600, đóng gói trong bản build. Không tải font từ máy chủ khác.

| Vai trò | Cỡ | Đậm | Cách viết |
|---|---|---|---|
| Tên trang (`h1`) | 1,5rem; từ 640px là 1,75rem | 600 | `PageHead` |
| Con số chính của trang trực tiếp | 3,75rem | 600 | `text-6xl font-semibold tracking-tight` |
| Số trong cung tròn, số dư ε | 2,5rem | 500 | `Dial`; trang thống kê chung |
| Câu trả lời của trang (`h2`) | 1,75rem | 500 | trạng thái drift, lượt khám đang chọn |
| Số trong ô | 1,75rem; độ trễ 1,5rem vì dài hơn | 500 | `Tile` |
| Tiêu đề khối lớn (`h2`) | 1,125rem | 600 | `h2` thường |
| Tiêu đề thẻ nhỏ (`h2`) | 1rem | 600 | `CardTitle` |
| Tên ô số (`h3`) | 0,875rem | 500 | `Tile` |
| Chữ thường | 1rem | 400 | mặc định, mỗi dòng tối đa 70 ký tự |
| Chữ phụ, bảng, nút, thanh bên | 0,875rem | 400 tới 600 | `.note`, `Table`, `Button` |
| Nhãn kết quả ROP, chữ phụ của bảng nhiệt | 0,8125rem | 400 tới 500 | `RopBadge` |
| Tên nhóm và đơn vị ở thanh bên, phím tắt | 0,75rem | 400 tới 500 | `SidebarGroup` |
| Nhãn trong biểu đồ | 12px thật trên màn hình | 400 | `.plot text`, hình vẽ theo `useWidth` |

- Chữ nhỏ nhất là 12px.
- Số trong bảng, trong ô và số có thể thay đổi thêm lớp `.num` để mọi chữ số rộng bằng nhau.
- Số lớn thu hẹp khoảng cách chữ (`tracking-tight`). Không viết hoa toàn bộ, không dùng độ đậm 700.

## 4. Khoảng cách, bo góc, bóng

Khoảng cách theo thang 4px của Tailwind.

| Chỗ | Giá trị |
|---|---|
| Giữa các khối và các thẻ | 16px; giữa các nhóm ở trang đầu 24px, giữa các ô số 12px |
| Lề trong thẻ nhỏ | 16px; ô số 14px |
| Lề trong khối lớn (`flat`) | 16px; từ 1024px là 24px |
| Lề hai bên nội dung | 16px; từ 1024px là 24px |
| Dưới tên trang | 16px |
| Thanh bên | rộng 256px, thu gọn còn 64px (màn hình cảm ứng 76px); thanh đầu trang cao 64px |

| Tên | Giá trị | Dùng cho |
|---|---|---|
| `--radius-sm` | `6px` | ô của bảng nhiệt, dòng trong menu |
| `--radius-md` | `8px` | nút, ô nhập, mục thanh bên, bảng, thông báo, nhãn |
| `--radius-lg` | `10px` | biểu đồ và ảnh nằm trong thẻ, khung nhóm nút, hộp tìm nhanh |
| `--radius-xl` | `14px` | mọi thẻ, tấm nội dung, khung chờ |
| `--shadow-glass` | `0 8px 32px rgba(3, 105, 161, 0.08)` | thẻ kính và ô chuyển sắc |
| `--shadow-lift` | `0 14px 40px rgba(3, 105, 161, 0.14)` | thẻ nhỏ khi trỏ vào |

Góc của khối bên trong không lớn hơn góc của khối bọc ngoài.

## 5. Chất liệu

| Lớp | Trông thế nào | Dùng khi |
|---|---|---|
| `.panel` | nền `card`, viền mảnh, bóng rất nhẹ | mặc định cho thẻ ở mọi trang |
| `.sea` | dải xanh biển nhạt từ trên xuống | nền của khối chính ở trang trực tiếp |
| `.glass` | `card` 65%, làm mờ 20px, bóng mỏng | thẻ nằm trên `.sea` |
| `.tile .tile-cyan` | dải xanh lơ | số vận hành bình thường |
| `.tile .tile-ocean` | dải xanh biển | số dự đoán có ROP |
| `.tile .tile-sky` | dải xanh nhạt | chi phí |
| `.tile .tile-coral` | dải san hô | lỗi, drift, chỉ khi số lớn hơn 0; bằng 0 thì dùng `.glass` |
| `.tile-wave` | biển sâu, chữ trắng | biểu đồ theo phút |
| `.part-cyan`, `.part-coral`, `.part-ocean` | dải ngang | phần đã đầy của thanh tỉ lệ |
| `.spend` | sọc chéo đậm | phần ngân sách sắp bị trừ, khi xem trước |

Kính, nền biển và ô chuyển sắc chỉ có ở trang trực tiếp, nơi số cần thấy từ xa. Riêng khối trạng thái của trang drift đổi nền `warning-soft` khi đang có cảnh báo.

## 6. Bố cục

- Đã đăng nhập: thanh bên trái, tấm nội dung bên phải. Trong tấm, thanh đầu trang dính trên cùng, rồi tên trang, nội dung và dòng cuối. Chưa đăng nhập: không có thanh bên, chỉ có thẻ chọn tài khoản ở giữa.
- Dòng cuối luôn là "Dữ liệu công khai đã khử định danh, người dùng mô phỏng. Không dùng để chẩn đoán."
- Nội dung rộng tối đa 1440px.
- Câu trả lời đứng trước, bằng chứng đứng ngay cạnh, cách tính đứng cuối trang.
- Khối không chia đều: mỗi trang có một khối trội hơn hẳn. Tránh hàng ba thẻ giống nhau.
- Thứ tự trong mã trùng thứ tự nhìn thấy. Ngoại lệ duy nhất là trang trực tiếp khi đủ ba cột: hình con mắt và số chính đứng giữa nhưng đọc trước, vì đó là câu trả lời của trang. Thứ tự phím Tab không bị ảnh hưởng, vì hai cột bên không có nút hay liên kết.
- Không trang nào cuộn ngang; bảng và biểu đồ rộng thì cuộn trong khung của mình.

Mốc xếp cột đo theo **bề rộng phần nội dung** (`@container/content`), không theo màn hình, vì thanh bên mở hay thu gọn làm phần nội dung đổi gần 190px. Chỉ khung trang và lề dùng mốc theo màn hình.

| Mốc | Bề rộng nội dung | Thay đổi |
|---|---|---|
| mặc định | dưới 576px | một cột |
| `@xl/content` | 576px | ô số thành hàng, trang đầu hai cột |
| `@2xl/content` | 672px | hai cột cho thẻ nhỏ; trang ảnh chia đôi |
| `@4xl/content` | 896px | đủ cột ở drift, dòng thời gian, thống kê chung, tải ảnh |
| `@min-[62rem]/content` | 992px | trang trực tiếp đủ ba cột |
| `md` (màn hình) | 768px | thanh bên hiện cố định; nhỏ hơn thì trượt ra từ trái |

## 7. Component

Phần lớn component ở `src/components/ui/` lấy từ shadcn-admin và shadcn/ui (giấy phép MIT, xem `LICENSE-shadcn-admin` và `LICENSE-shadcn-ui`), đã bỏ phần không dùng, đổi màu theo token và đổi chữ sang tiếng Việt.

### Khung trang (`src/components/layout/`)

| Tên | Dùng cho | Ghi chú |
|---|---|---|
| `Shell` | khung của mọi trang | đặt tên cửa sổ và đưa tiêu điểm về nội dung khi chuyển trang |
| `AppSidebar` | thanh bên | trên cùng là đơn vị; giữa là các trang theo nhóm; dưới cùng là tài khoản và Đăng xuất |
| `QuickSearch` | tìm nhanh, Ctrl+K | mở trang, đổi nền, đăng xuất; chỉ có trang tài khoản được phép xem |
| `ThemeSwitch` | nền sáng, nền tối, theo máy | nhớ trên máy; `index.html` chọn nền trước khi vẽ để không nháy |

Tên, nhóm, biểu tượng, mô tả và quyền của từng trang khai báo một lần ở `src/lib/pages.ts`. Chỉ hiện trang tài khoản có quyền; API mới là nơi chặn quyền. Trang hiện tại nền `primary` và có `aria-current`. Khi thanh bên thu gọn, trỏ vào biểu tượng thì hiện tên trang.

Biểu tượng lấy từ Lucide, 16px trong nút và thanh bên, 20px ở trang đầu và chuỗi truy vết. Biểu tượng đứng một mình phải có `aria-label`; đứng cạnh chữ thì `aria-hidden`.

### Thẻ (`src/components/Glass.tsx`)

| Tên | Dùng cho | Ghi chú |
|---|---|---|
| `Card` | mọi thẻ | `kind`: `panel` (mặc định), `glass` và `tile tile-…` ở trang trực tiếp, hoặc nền màu trạng thái. `turn`: thứ tự hiện ra. `flat`: khối lớn chứa bảng, biểu đồ, biểu mẫu; lề rộng hơn và không nổi lên khi trỏ vào |
| `CardTitle` | tiêu đề thẻ nhỏ | là `h2` cỡ 1rem |
| `Dial` | một giá trị trên thang có hai đầu rõ ràng | `mark` vẽ vạch ngưỡng. `label` đọc đủ giá trị, thang và ngưỡng. Ở nhịp dự đoán, đầu thang là số tròn trên phút cao nhất nên có thể đổi |
| `Meter` | một phần của tổng, vẽ thành thanh ngang | cửa sổ đang gom, ngân sách ε. `spend` vẽ sọc phần sắp mất đi |
| `Num` | số cập nhật liên tục | chạy từ số cũ tới số mới trong 0,6 giây |
| `Eye` | hình minh họa | trang nào dùng cũng ghi "Hình minh họa" bên dưới |

### Chung (`src/components/Common.tsx`, `src/components/Gate.tsx`)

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

### Bảng và liên kết

| Tên | Dùng cho | Ghi chú |
|---|---|---|
| `DataTable` | bảng nhiều dòng | bấm tiêu đề cột để sắp xếp, giá trị thiếu luôn xếp cuối; sắp xếp thì về trang đầu; quá 20 dòng thì chia trang và giữ nguyên trang khi số được đọc lại |
| `Link` | liên kết trong trang web | viết như địa chỉ thường, `/image/?id=…`; chuyển trang không tải lại |

### Điều khiển (`src/components/ui/`)

| Tên | Dùng cho | Ghi chú |
|---|---|---|
| `Button` `default` | việc chính của khối | cao 36px |
| `Button` `secondary` | việc lặp lại ở nhiều dòng | nền xanh nhạt |
| `Button` `outline` | việc phụ, làm lại | viền xám |
| `Button` `ghost` | nút chỉ có biểu tượng | |
| `Button` `segment` | chọn một trong vài cách xem | đặt trong khung `rounded-lg bg-muted p-1`, cỡ `segment`; đang chọn thì nền `primary` |
| `NativeSelect` | chọn một trong nhiều mục | luôn có nhãn; dùng ô chọn của trình duyệt nên chạy tốt trên điện thoại |
| `Table` | bảng ngắn, không cần sắp xếp | bắt buộc có `label`; cao tối đa 560px rồi cuộn trong khung, giữ hàng tiêu đề; cột số thêm `num` |
| `Badge` | nền của `RopBadge` và `Origin` | không dùng trực tiếp |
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
| Thay đổi thế nào theo thời gian? | đường | PSI theo cửa sổ, ảnh theo phút |
| Hai phân bố khác nhau ra sao? | cột ngang và vạch so sánh | drift |
| Hai chiều cùng lúc? | bảng nhiệt | thống kê chung |
| Số đếm có sai số? | cột có râu | bệnh nhân theo tháng |
| Diễn biến một bệnh nhân? | điểm theo giai đoạn | dòng thời gian |

- Một hình chỉ có một trục đứng. Hai đại lượng khác đơn vị thì vẽ hai hình.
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

Trong dòng thời gian, hình tròn là nhãn của bộ dữ liệu, hình vuông là dự đoán của mô hình. Cùng quy tắc đặc, rỗng, viền đứt.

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
| Thẻ hiện ra | mờ tới rõ, lên 10px, trong 0,4 giây; thẻ sau trễ hơn thẻ trước 0,05 giây |
| Trỏ vào thẻ nhỏ | lên 2px trong 0,2 giây, bóng đậm hơn |
| Số đổi | 0,6 giây, chỉ giữa hai số thật |
| Cung tròn, thanh tỉ lệ | 0,5 tới 0,7 giây |
| Đường PSI, đường nối các lượt khám | được vẽ ra một lần khi mở: đường PSI 0,9 giây, mỗi đoạn nối 0,35 giây và lần lượt |
| Đổi cửa sổ, đổi lượt khám | vệt chọn trượt sang chỗ mới trong 0,35 giây, thanh phân bố đổi độ dài trong 0,5 giây |
| Xem trước phần ε bị trừ | sọc hiện trong 0,3 giây khi trỏ hoặc chuyển tiêu điểm vào một bảng |
| Đổi giữa ảnh và Grad-CAM | ảnh mới hiện dần trong 0,3 giây |
| Thanh bên thu gọn hay mở, menu, hộp tìm nhanh | 0,2 tới 0,3 giây |
| Điểm sáng, vệt quét | lặp để trang trí; chỉ ở trang trực tiếp và có nút tạm dừng |
| Vòng xoay "Đang xử lý", "Đang chạy" | lặp tới khi xong; báo việc đang chạy nên không có nút tạm dừng |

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
| Trang đầu `/` | các trang xếp thành thẻ theo nhóm, cả thẻ bấm được. Khi chưa đăng nhập là thẻ chọn tài khoản mô phỏng ở giữa |
| Tải ảnh `/upload/` | hai khối chồng nhau: chọn ảnh (ca khám bên trái, vùng thả tệp bên phải, rồi bảng ảnh sắp gửi) và ảnh đã tải |
| Phát lại trực tiếp `/live/` | khối nền biển có ba cột: nhịp và tỉ lệ; con mắt, số chính và ba ô; vận hành. Bên dưới là biểu đồ theo phút chiếm cả hàng, đổi được sang bảng |
| Drift `/drift/` | hàng đầu: trạng thái viết to bên trái, PSI so với ngưỡng của mọi đặc trưng bên phải. Dưới: ô chọn cửa sổ, rồi các đặc trưng, đang báo đứng trước; đặc trưng đầu chiếm cả hàng, hai đặc trưng sau chia đôi. Cuối: cách tính |
| Dòng thời gian `/timeline/` | bộ chọn bệnh nhân ngay dưới tên trang; hình các lượt chiếm cả hàng; dưới: lượt đang chọn bên trái, ảnh của lượt đó bên phải, hai nút để sang lượt trước và lượt sau |
| Chi tiết ảnh `/image/` | trái: ảnh, đứng yên khi cuộn; phải: dự đoán, thông tin ảnh, chuỗi truy vết với điều còn thiếu nằm đúng ở mắt xích của nó, mã băm thu gọn. Dưới cùng là dải tám ảnh tương tự |
| Thống kê chung `/shared/` | trái: ngân sách ε; phải: danh sách bảng. Bảng kết quả chiếm cả hàng bên dưới |

## 15. Thêm một trang mới

1. Khai báo trang trong `src/lib/pages.ts`: đường dẫn, nhóm, biểu tượng, tên, mô tả, quyền, dành cho ai. Thanh bên, tìm nhanh, trang đầu và thư mục trong bản build tự có theo.
2. Tạo `src/features/<tên>/index.tsx` và thêm một dòng `page(…)` trong `src/router.tsx`.
3. Bọc nội dung bằng `Gate`, mở đầu bằng `PageHead`.
4. Xếp nội dung bằng `Card`; khối có bảng hay biểu đồ thì thêm `flat`. Xếp cột bằng mốc `@…/content`.
5. Làm đủ các trạng thái ở mục 10 trước khi chỉnh cho đẹp.
6. Gắn `Origin` cạnh mọi số không chắc.
7. Cần màu mới thì thêm cả nền sáng lẫn nền tối vào `src/styles/tokens.css`, vào bảng ở mục 2 và vào danh sách cặp tương phản trong `tests/tokens.test.ts`.
8. Thêm trang vào `tests/a11y.test.tsx`, rồi xem ở 320, 375, 768, 1024, 1280, 1440 và 1920px, cả hai nền.

## 16. Kiểm tra

| Kiểm gì | Ở đâu |
|---|---|
| Tương phản, mù màu, màu viết ngoài token, tên màu không có thật, font ngoài, thang Grad-CAM | `tests/tokens.test.ts` |
| Tệp này khớp với token, tương phản và component | `tests/design-system.test.ts` |
| Cấu trúc trang bằng axe, các trạng thái đang tải, lỗi, không có quyền, chuyển trang, tìm nhanh, đổi nền, menu | `tests/a11y.test.tsx` |
| Hành vi từng trang | `tests/pages.test.tsx`, `tests/upload.test.tsx` |

Test chạy trong jsdom nên không thấy trang được vẽ ra sao. Tràn ngang, chữ chồng nhau và màu thật trên kính phải xem bằng trình duyệt, ở cả hai nền.
