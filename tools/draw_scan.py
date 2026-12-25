"""Vẽ ảnh động mô phỏng các bước nhận diện ROP cho trang đăng nhập. Đáy mắt vẽ bằng công thức, không lấy từ ảnh bệnh nhân.

Ảnh vẽ đi qua đúng hàm tiền xử lý và hàm tô Grad-CAM của hệ thống. Kết quả và vùng chú ý là dựng sẵn, không phải do mô hình tính.

Cần Pillow, và `npm ci` trong web/ để có phông Inter.

    python -m tools.draw_scan web/public/scan.webp web/public/scan-still.webp [ảnh ghép xem thử.png]
"""
import io
import sys
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from services.inference.gradcam import overlay
from spark.preprocess.transform import preprocess

N, FOOT, MS = 448, 64, 80                       # cạnh hình, phần chữ bên dưới, mỗi khung hình (ms)
RING, LENS = .47 * N, .86 * .47 * N             # bán kính vỏ và lòng kính, giống tools/draw_eye.py
BLUE = (125, 196, 251)                          # ocean-1: việc của máy
FONTS = [f"web/node_modules/@fontsource/inter/files/inter-{s}-500-normal.woff2" for s in ("latin", "latin-ext", "vietnamese")]
rng = np.random.default_rng(4)
yy, xx = np.mgrid[0:N, 0:N].astype(np.float32)
RAD, ANG = np.hypot(xx - N / 2, yy - N / 2), np.arctan2(xx - N / 2, N / 2 - yy) % (2 * np.pi)
ease = lambda t: (lambda c: c * c * (3 - 2 * c))(float(np.clip(t, 0, 1)))


def retina():
    """Ảnh chụp giả lập 1200 × 900: nền đen, võng mạc trẻ sinh non có đường gờ ở phía thái dương, mạch máu dừng ở đó. Trả BGR."""
    w, h, r = 1200, 900, 370
    Y, X = np.mgrid[0:h, 0:w].astype(np.float32)
    x, y = (X - w / 2) / r, (Y - h / 2) / r
    q = np.hypot(x, y)
    od = np.array((-.40, .03))
    far, ang = np.hypot(x - od[0], y - od[1]), np.arctan2(y - od[1], x - od[0])
    line = lambda a: 1.02 + .035 * np.sin(a * 5) + .02 * np.sin(a * 11 + 1)          # khoảng cách từ gai thị tới đường gờ
    noise = lambda s: cv2.GaussianBlur(rng.standard_normal((h, w)).astype(np.float32), (0, 0), s) * s * 3.5
    img = np.array((205, 98, 52), np.float32) * (1 - .30 * q ** 2 + .05 * noise(26) + .025 * noise(7))[..., None]
    img *= (1 - .22 * np.exp(-((x - .20) ** 2 + (y - .05) ** 2) / .03))[..., None]                                    # hoàng điểm
    side = np.clip((1.12 - abs(ang)) / .25, 0, 1)
    img += (np.array((196, 158, 138), np.float32) - img) * (np.clip((far - line(ang)) / .03, 0, 1) * side * .55)[..., None]          # phần chưa có mạch máu

    veins, arteries = (np.zeros((h, w), np.float32) for _ in range(2))

    def grow(layer, p, a, bend, width, depth, phase):
        for i in range(150):
            a += bend * .012 + rng.normal(0, .035) + .055 * np.sin(i * .42 + phase)
            n = p + .012 * np.array((np.cos(a), np.sin(a)))
            d, at = np.hypot(*(n - od)), np.arctan2(*(n - od)[::-1])
            if np.hypot(*n) > .985 or (abs(at) < 1.12 and d > line(at) - .01) or width < .8:
                return
            c = [(int((w / 2 + v[0] * r) * 8), int((h / 2 + v[1] * r) * 8)) for v in (p, n)]
            cv2.line(layer, *c, 1., max(1, round(width)), cv2.LINE_AA, 3)
            p, width = n, width * .988
            if depth < 3 and i > 6 and rng.random() < .075:
                s = rng.choice((-1, 1))
                grow(layer, p, a + s * rng.uniform(.4, .8), -s * .5, width * .66, depth + 1, rng.uniform(0, 6))

    for a, bend in ((-1.15, 1.0), (1.15, -1.0), (-2.25, -.5), (2.25, .5), (-.35, .2), (.40, -.2)):
        size = 1 if abs(a) > 1 else .5
        grow(veins, od.copy(), a, bend, 8.5 * size, 0, 0)
        grow(arteries, od.copy(), a + .16, bend, 6 * size, 0, 2)
    for layer, color, k in ((veins, (118, 26, 24), .85), (arteries, (168, 40, 30), .8)):
        img += (np.array(color, np.float32) - img) * (cv2.GaussianBlur(layer, (0, 0), 1.2) * k)[..., None]

    glow = np.exp(-(np.hypot((x - od[0]) / .105, (y - od[1]) / .125)) ** 4)
    img += (np.array((248, 206, 140), np.float32) - img) * (glow * .85)[..., None]                                    # gai thị
    ridge = np.exp(-((far - line(ang)) / .020) ** 2) * side
    img += (np.array((246, 206, 190), np.float32) - img) * (ridge * (.85 + .15 * np.sin(ang * 60)))[..., None]          # đường gờ
    img *= np.clip((1 - q) * r / 3, 0, 1)[..., None]
    ok, png = cv2.imencode(".png", np.clip(img, 0, 255).astype(np.uint8)[..., ::-1])
    assert ok
    return png.tobytes(), (x, y)


def fonts(size):
    return [ImageFont.truetype(f, size) for f in FONTS]


def write(img, text, alpha, mark):
    """Một dòng chữ ở giữa phần chân. `mark`: hình vuông đặc đứng trước, là dấu của dự đoán có ROP."""
    fs = fonts(24)
    pick = lambda c: next(f for f in fs if f.getmask(c).getbbox() and f.getmask(c).size != f.getmask("\uffff").size) if c != " " else fs[0]
    run = [(c, pick(c)) for c in text]
    wide = sum(f.getlength(c) for c, f in run) + (30 if mark else 0)
    layer = Image.new("RGBA", img.size)
    d, x, y = ImageDraw.Draw(layer), (N - wide) / 2, N + 40
    a = round(255 * alpha)
    if mark:
        d.rounded_rectangle((x, y - 17, x + 18, y + 1), 4, fill=(*BLUE, a))
        x += 30
    for c, f in run:
        d.text((x, y), c, font=f, fill=(255, 255, 255, a), anchor="ls")
        x += f.getlength(c)
    return Image.alpha_composite(img, layer)


def view(src, scale, cx=.5, cy=.5):
    """Phần của `src` nhìn qua lòng kính: phóng `scale` lần quanh điểm (cx, cy); ngoài ảnh là đen."""
    h, w = src.shape[:2]
    m = np.float32(((scale, 0, N / 2 - scale * cx * w), (0, scale, N / 2 - scale * cy * h)))
    return cv2.warpAffine(src, m, (N, N), flags=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR).astype(np.float32)


mix = lambda a, b, t: a * (1 - t) + b * t
raw_png, (x, y) = retina()
raw = cv2.imdecode(np.frombuffer(raw_png, np.uint8), 1)[..., ::-1]
done = preprocess(raw_png)
assert not done["flags"], done["flags"]
clean = cv2.imdecode(np.frombuffer(done["png"], np.uint8), 1)[..., ::-1]
cx, cy, cw, ch = done["crop"]
heat = np.exp(-((x - .34) / .34) ** 2 - ((y + .16) / .42) ** 2)[cy:cy + ch, cx:cx + cw]          # dựng sẵn: rộng và lệch, không khoanh đúng đường gờ
heat = cv2.resize(heat, (16, 16), interpolation=cv2.INTER_AREA)                     # bản đồ của mô hình cũng thưa như vậy
seen = np.asarray(Image.open(io.BytesIO(overlay(done["png"], heat, .95))).convert("RGB"))

eye = np.asarray(Image.open("web/public/eye.webp").convert("RGBA").resize((N, N), Image.LANCZOS)).astype(np.float32)
NIGHT = (33, 47, 103)                                                                # giữa deep-1 và deep-2: vỏ kính tô sẵn trên nền này
eye[..., :3] = eye[..., :3] * eye[..., 3:] / 255 + np.array(NIGHT, np.float32) * (1 - eye[..., 3:] / 255)
eye[..., 3] = np.clip(RING - RAD + .5, 0, 1) * 255                                  # đục hẳn, để tệp nhẹ và không để lại vệt
inside = np.clip(LENS - RAD + .5, 0, 1)[..., None]
FULL = 2 * LENS / clean.shape[0] * 1.03                                              # ảnh đã cắt lấp đầy lòng kính
START = FULL * clean.shape[0] / max(cw, ch) * .68                                      # ảnh gốc lúc đầu nhỏ hơn, thấy rõ viền đen
END = FULL * clean.shape[0] / max(cw, ch)

# (tên, chữ, số khung hình)
STEPS = [("eye", "Chụp đáy mắt", 20), ("raw", "Ảnh gốc", 11), ("crop", "Cắt vùng võng mạc", 17), ("clahe", "Tăng tương phản", 19),
         ("models", "Mô hình chấm điểm", 25), ("result", "Dự đoán: có ROP", 17), ("cam", "Vùng mô hình chú ý", 30), ("back", "", 7)]


def picture(step, t):
    """(ảnh trong lòng kính, phần vỏ kính đã sáng xanh 0..1)."""
    if step == "eye":
        z = np.exp(np.log(7.5) * ease((t - .35) / .65))
        return mix(view(eye[..., :3].astype(np.uint8), z), view(raw, START), ease((t - .82) / .18)), 0
    if step == "raw":
        return view(raw, START), 0
    if step == "crop":
        s = START * np.exp(np.log(END / START) * ease((t - .45) / .55))
        img = view(raw, s, (cx + cw / 2) / raw.shape[1], (cy + ch / 2) / raw.shape[0])
        show = ease(t / .2) * (1 - ease((t - .8) / .2))
        hw, hh, arm = cw * s / 2, ch * s / 2, 26
        lines = np.zeros((N, N), np.uint8)
        for i in (-1, 1):
            for j in (-1, 1):
                p = np.array((N / 2 + i * hw * .97, N / 2 + j * hh * .97))
                cv2.polylines(lines, [np.int32([(p[0] - i * arm, p[1]), p, (p[0], p[1] - j * arm)])], False, 255, 3, cv2.LINE_AA)
        return mix(img, np.array((255, 255, 255), np.float32), lines[..., None] / 255 * show), 0
    a, b = view(raw, END, (cx + cw / 2) / raw.shape[1], (cy + ch / 2) / raw.shape[0]), view(clean, FULL)
    if step == "clahe":
        edge = N / 2 - LENS + 2 * LENS * ease(t / .85)
        img = mix(a, b, np.clip(edge - xx, 0, 1)[..., None])
        beam = np.exp(-abs(xx - edge) / 5) + .35 * np.exp(-np.clip(edge - xx, 0, None) / 30) * (xx < edge)
        return mix(img, np.array(BLUE, np.float32), np.clip(beam, 0, 1)[..., None] * (1 - ease((t - .8) / .15))), 0
    if step == "models":
        return b, ease((t - .05) / .85)
    if step == "result":
        return b, 1
    c = view(seen, FULL)
    if step == "cam":
        return mix(b, c, ease(t / .16)), 1
    return mix(c, eye[..., :3], ease(t)), 1 - ease(t)


def frame(step, text, t, n):
    img, lit = picture(step, t)
    rgb = mix(eye[..., :3], img, inside)
    alpha = np.maximum(eye[..., 3:], inside * 255)
    if lit:
        band = np.clip((RING - 6 - RAD) / 1.5, 0, 1) * np.clip((RAD - LENS - 6) / 1.5, 0, 1)
        part = np.clip((lit * 2 * np.pi - ANG) * 30, 0, 1) if lit < 1 and step != "back" else lit
        rgb = mix(rgb, np.array(BLUE, np.float32), (band * part)[..., None])
        alpha = np.maximum(alpha, (band * part)[..., None] * 255)
    full = np.zeros((N + FOOT, N, 4), np.uint8)
    full[:N] = np.dstack([rgb, alpha]).clip(0, 255).round()
    out = Image.fromarray(full)
    return write(out, text, min(ease((t * n + 1) / 3), ease((n - t * n) / 2)), step == "result") if text else out


frames = [frame(s, text, i / n, n) for s, text, n in STEPS for i in range(n)]
frames[0].save(sys.argv[1], save_all=True, append_images=frames[1:], duration=MS, loop=0, quality=80, method=3, kmin=13, kmax=24)
first = sum(n for *_, n in STEPS[:5]) + 6
frames[first].save(sys.argv[2], quality=80, method=6)
if len(sys.argv) > 3:
    pick, at = [], 0
    for _, _, n in STEPS:
        pick += [at + n // 3, at + min(n - 2, n * 5 // 6)]
        at += n
    sheet = Image.new("RGB", (N * 4, N + FOOT), (32, 45, 105))
    for k, i in enumerate(pick):
        s = frames[i].resize((N // 2, (N + FOOT) // 2), Image.LANCZOS)
        sheet.paste(s, (k % 8 * N // 2, k // 8 * (N + FOOT) // 2), s)
    sheet.save(sys.argv[3])
print(f"{len(frames)} khung hình, {len(frames) * MS / 1000:.1f} giây")
