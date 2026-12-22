"""Chỉ số drift (J9, đề tài §6.5 bảng job và §6.15.1): PSI, KS hai mẫu, MMD² với kernel RBF. Chỉ dùng numpy."""
import numpy as np

PSI_ALERT = 0.2          # quy ước thường dùng: < 0,1 ổn định, 0,1–0,2 lệch vừa, > 0,2 lệch đáng kể
P_ALERT = 0.01
QC_FEATURES = ("brightness", "contrast", "blur_lapvar", "fov_ratio", "width", "height")


def psi(ref, cur, bins=10, eps=1e-4):
    """Population Stability Index; ngưỡng chia theo phân vị của `ref` (bỏ ngưỡng trùng khi dữ liệu rời rạc)."""
    ref, cur = np.asarray(ref, float), np.asarray(cur, float)
    edges = np.unique(np.quantile(ref, np.linspace(0, 1, bins + 1)[1:-1]))
    a = np.bincount(np.searchsorted(edges, ref, side="right"), minlength=len(edges) + 1) / len(ref)
    b = np.bincount(np.searchsorted(edges, cur, side="right"), minlength=len(edges) + 1) / len(cur)
    a, b = np.maximum(a, eps), np.maximum(b, eps)
    return float(np.sum((b - a) * np.log(b / a)))


def ks(ref, cur):
    """KS hai mẫu: (D, p) với p theo phân phối tiệm cận Kolmogorov."""
    x, y = np.sort(np.asarray(ref, float)), np.sort(np.asarray(cur, float))
    allv = np.concatenate([x, y])
    d = float(np.max(np.abs(np.searchsorted(x, allv, side="right") / len(x) - np.searchsorted(y, allv, side="right") / len(y))))
    en = np.sqrt(len(x) * len(y) / (len(x) + len(y)))
    lam = (en + 0.12 + 0.11 / en) * d
    k = np.arange(1, 101)
    # chuỗi Kolmogorov hội tụ kém khi λ nhỏ (cắt 100 số hạng thì p sai về 0); Q(λ < 0,2) ≈ 1
    p = float(np.clip(2 * np.sum((-1) ** (k - 1) * np.exp(-2 * (k * lam) ** 2)), 0, 1)) if lam >= 0.2 else 1.0
    return d, p


def _sqdist(a, b):
    return np.maximum((a * a).sum(1)[:, None] + (b * b).sum(1)[None, :] - 2 * a @ b.T, 0)


def mmd(ref, cur, n_max=500, n_perm=200, seed=0):
    """MMD² (ước lượng không chệch) với kernel RBF, độ rộng theo trung vị khoảng cách; p theo hoán vị.
    Lấy mẫu tối đa n_max điểm mỗi bên để giữ chi phí O(n²)."""
    r = np.random.default_rng(seed)
    x, y = np.asarray(ref, np.float64), np.asarray(cur, np.float64)
    if len(x) > n_max:
        x = x[r.choice(len(x), n_max, replace=False)]
    if len(y) > n_max:
        y = y[r.choice(len(y), n_max, replace=False)]
    z = np.vstack([x, y])
    d2 = _sqdist(z, z)
    med = np.median(d2[np.triu_indices(len(z), 1)])
    k = np.exp(-d2 / max(med, 1e-12))
    n = len(x)

    def stat(idx):
        a, b = idx[:n], idx[n:]
        kxx, kyy, kxy = k[np.ix_(a, a)], k[np.ix_(b, b)], k[np.ix_(a, b)]
        m, q = len(a), len(b)
        return ((kxx.sum() - np.trace(kxx)) / (m * (m - 1)) + (kyy.sum() - np.trace(kyy)) / (q * (q - 1))
                - 2 * kxy.mean())

    idx = np.arange(len(z))
    s0 = stat(idx)
    perm = np.array([stat(r.permutation(idx)) for _ in range(n_perm)])
    return float(s0), float((1 + np.sum(perm >= s0)) / (n_perm + 1))


def compare(ref_qc, cur_qc, ref_emb, cur_emb, features=QC_FEATURES, n_perm=200):
    """ref_qc/cur_qc: {đặc trưng: mảng}; ref_emb/cur_emb: ma trận đã chuẩn hóa (hoặc None) → [(đặc trưng, chỉ số,
    giá trị, p, ngưỡng, báo)]."""
    out = []
    for f in features:
        a, b = np.asarray(ref_qc[f], float), np.asarray(cur_qc[f], float)
        a, b = a[~np.isnan(a)], b[~np.isnan(b)]
        if len(a) == 0 or len(b) == 0:
            continue                                                 # đặc trưng không có giá trị ở một bên
        v = psi(a, b)
        out.append((f, "psi", v, None, PSI_ALERT, v > PSI_ALERT))
        d, p = ks(a, b)
        out.append((f, "ks", d, p, P_ALERT, p < P_ALERT))
    if ref_emb is not None and cur_emb is not None and len(cur_emb) > 1:
        s, p = mmd(ref_emb, cur_emb, n_perm=n_perm)
        out.append(("embedding", "mmd2", s, p, P_ALERT, p < P_ALERT))
    return out
