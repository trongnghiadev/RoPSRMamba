"""Vẽ con mắt thủy tinh cho trang trực tiếp. Hình minh họa tính bằng công thức, không lấy từ ảnh nào."""
import sys
import cv2
import numpy as np

N = 1400
yy, xx = np.mgrid[0:N, 0:N].astype(np.float32)
X, Y = (xx - N * .47) / (N * .40), (yy - N * .5) / (N * .40)          # bán kính vỏ ngoài = 1
unit = lambda v: np.asarray(v, np.float32) / np.linalg.norm(v)
LIGHT, FILL, GAZE = unit((-.45, -.75, .62)), unit((.8, .35, .35)), unit((-.60, .02, .80))
rng = np.random.default_rng(11)


def ball(cx, cy, r):
    x, y = (X - cx) / r, (Y - cy) / r
    q = x * x + y * y
    z = np.sqrt(np.clip(1 - q, 0, 1))
    edge = np.clip((1 - np.sqrt(q)) * r * N * .40 / 1.5, 0, 1)
    return np.dstack([x, y, z]), edge


def spec(n, l, p):
    h = unit(l + np.array((0, 0, 1), np.float32))
    return np.clip(n @ h, 0, 1) ** p


def over(dst, a, rgb, alpha):
    alpha = alpha[..., None]
    out = alpha + a * (1 - alpha)
    return (rgb * alpha + dst * a * (1 - alpha)) / np.maximum(out, 1e-6), out


def mix(a, b, t):
    return np.asarray(a, np.float32) * (1 - t[..., None]) + np.asarray(b, np.float32) * t[..., None]


def vessels(r):
    img = np.zeros((N, N), np.float32)

    def walk(p, d, w, steps, depth):
        for _ in range(steps):
            side = np.cross(p, d)
            d = unit(d + side * rng.normal(0, .10) + .010 * (GAZE - p))
            q = unit(p + d * .026)
            if p[2] > .02 and q[2] > .02 and q @ GAZE < .86:
                a, b = [(int((N * .47 + v[0] * r * N * .40) * 8), int((N * .5 + v[1] * r * N * .40) * 8)) for v in (p, q)]
                cv2.line(img, a, b, 1., max(1, int(round(w * (.35 + .65 * q[2])))), cv2.LINE_AA, 3)
            p, w = q, w * .985
            if depth < 4 and w > 2 and rng.random() < .05:
                walk(p, unit(d + side * rng.choice((-1, 1)) * rng.uniform(.5, 1.)), w * .66, int(steps * .62), depth + 1)

    start = unit((.93, .12, .34))
    for ang in np.linspace(0, 2 * np.pi, 10, endpoint=False):
        u = unit(np.cross(start, (0, 1, 0)))
        v = np.cross(start, u)
        walk(start, unit(u * np.cos(ang) + v * np.sin(ang)), rng.uniform(13, 21), 74, 0)
    return img


rgb, a = np.zeros((N, N, 3), np.float32), np.zeros((N, N, 1), np.float32)

# dây thần kinh thị giác màu bạc
t = np.clip((X - .72) / .85, 0, 1)
mid, half = .10 + .20 * t ** 1.6, .155 + .06 * (1 - t) ** 3
q = (Y - mid) / half
n = np.dstack([.15 * np.ones_like(q), q, np.sqrt(np.clip(1 - q * q, 0, 1))])
k = np.clip(n @ LIGHT, 0, 1)
silver = mix((.50, .57, .64), (.97, .985, 1), k ** .8) + .5 * spec(n, LIGHT, 40)[..., None]
silver *= (1 - .10 * np.sin(q * 16 + X * 5) ** 2)[..., None]
rgb, a = over(rgb, a, silver, np.clip((1 - abs(q)) * half * N * .4 / 1.5, 0, 1) * (X > .72) * np.clip((1.30 - X) / .28, 0, 1))

# vỏ sau của lớp thủy tinh
n, e = ball(0, 0, 1)
rgb, a = over(rgb, a, mix((.80, .88, .93), (.95, .98, 1), np.clip(.5 - .5 * n[..., 1], 0, 1)), e * .55)

# cầu xanh ngọc bên trong, mạch máu nổi khối
R = .86
n, e = ball(0, 0, R)
v = vessels(R)
hgt = cv2.GaussianBlur(v, (0, 0), 3.2) * 9 + cv2.GaussianBlur(v, (0, 0), 11) * 10
fine = cv2.GaussianBlur(rng.standard_normal((N, N)).astype(np.float32), (0, 0), 9) * 18
gy, gx = np.gradient(hgt + fine * .22)
nb = n - np.dstack([gx, gy, np.zeros_like(gx)]) * .55
nb /= np.linalg.norm(nb, axis=2, keepdims=True)
k = np.clip(nb @ LIGHT, 0, 1)
base = mix((.015, .20, .42), (.07, .62, .80), np.clip(k * 1.25, 0, 1))
base = mix(base, (.30, .90, .93), np.clip((k - .62) * 1.6, 0, 1) * .8)
vs = np.clip(cv2.GaussianBlur(v, (0, 0), 1.3), 0, 1)
base = mix(base, mix((.02, .30, .58), (.62, .98, .97), np.clip(k * 1.35, 0, 1)), vs * .78)
base += (.42 * spec(nb, LIGHT, 34) + .16 * spec(nb, FILL, 18))[..., None]
base += np.array((.05, .42, .46), np.float32) * ((1 - n[..., 2]) ** 3 * .75)[..., None]

# mống mắt và đồng tử
ang = np.arccos(np.clip(n @ GAZE, -1, 1))
u = unit(np.cross((0, 1, 0), GAZE))
w = np.cross(GAZE, u)
phi = np.arctan2(n @ w, n @ u)
I, Pp = .50, .185
s = np.clip((ang - Pp) / (I - Pp), 0, 1)
fib = sum(np.sin(phi * f + p + s * b) * m for f, p, b, m in ((47, 0, 3, .5), (83, 1.3, -4, .35), (139, 2.1, 6, .25), (23, .4, 1, .3)))
iris = mix((.55, .97, .93), (.02, .30, .55), s ** .8) * (1 + .22 * fib * np.sin(np.pi * np.clip(s, .02, .98)))[..., None]
iris *= (.62 + .55 * np.clip(n @ LIGHT, 0, 1))[..., None]
iris = mix(iris, (.01, .10, .22), np.clip((s - .82) / .18, 0, 1) ** 1.5)
iris = mix(iris, (.004, .03, .07), 1 / (1 + np.exp(np.clip((ang - Pp) * 130, -50, 50))))
base = mix(base, iris, 1 / (1 + np.exp(np.clip((ang - I) * 110, -50, 50))))
base = base * (1 - .30 * np.exp(-((ang - I) / .05) ** 2))[..., None]
rgb, a = over(rgb, a, np.clip(base, 0, 1), e)

# giác mạc và lớp thủy tinh ngoài: gần trong suốt ở giữa, sáng ở mép
def glass(cx, cy, r, power, strength, hot):
    global rgb, a
    n, e = ball(cx, cy, r)
    f = (1 - n[..., 2]) ** power
    c = mix((.58, .74, .85), (1, 1, 1), np.clip(.45 - .75 * (n @ np.array((.3, .8, 0), np.float32)), 0, 1))
    rgb, a = over(rgb, a, c, np.clip(f * strength, 0, 1) * e)
    rgb, a = over(rgb, a, np.ones(3, np.float32), np.clip(spec(n, LIGHT, 70) * hot + spec(n, FILL, 26) * .18, 0, 1) * e)


glass(GAZE[0] * .50, GAZE[1] * .5, .585, 3.2, .75, .85)
glass(0, 0, 1, 2.0, 1.15, .8)
n, e = ball(0, 0, 1)
win = np.exp(-(((X + .30) / .34) ** 2 + ((Y + .74) / .10) ** 2) ** 1.5)          # vệt cửa sổ phản chiếu
rgb, a = over(rgb, a, np.ones(3, np.float32), win * .62 * e)

out = np.dstack([np.clip(rgb[..., ::-1], 0, 1), np.clip(a, 0, 1)])
out[..., :3] *= out[..., 3:]                                                  # nhân alpha trước khi thu nhỏ để mép không viền tối
out = cv2.resize(out, (900, 900), interpolation=cv2.INTER_AREA)
out[..., :3] /= np.maximum(out[..., 3:], 1e-6)
cv2.imwrite(sys.argv[1], np.round(out * 255).clip(0, 255).astype(np.uint8), [cv2.IMWRITE_WEBP_QUALITY, 86])
if len(sys.argv) > 2:
    bg = np.array((248, 244, 240), np.float32) / 255
    cv2.imwrite(sys.argv[2], ((out[..., :3] * out[..., 3:] + bg * (1 - out[..., 3:])) * 255).astype(np.uint8))
