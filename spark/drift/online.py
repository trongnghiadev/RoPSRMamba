"""Phát hiện drift theo cửa sổ N ảnh cho luồng ảnh đang đến (đề tài §6.15.1). Chỉ dùng numpy; không phụ thuộc Spark hay Redis.

`build_reference` tính một lần từ ảnh huấn luyện và lưu được thành JSON. `Detector` nhận từng ảnh, đếm vào histogram; đủ một cửa sổ thì
tính PSI từng đặc trưng và báo khi cùng một đặc trưng vượt ngưỡng ở `consecutive` cửa sổ liền nhau. Trạng thái chỉ là số đếm, nên chuyển
sang Redis được.

Khác metrics.psi (J9) hai điểm:
- Độ phân giải là hạng mục, không phải số: mọi ảnh tham chiếu cùng cỡ thì ngưỡng phân vị không phân biệt được cỡ lớn hơn (PSI = 0).
- Cộng 0,5 vào mỗi ô đếm thay vì chặn dưới 1e-4: cửa sổ nhỏ hay có ô trống, một ô trống theo cách cũ đã góp khoảng 0,7 vào PSI."""
import numpy as np

NUMERIC = ("brightness", "blur_lapvar")
RESOLUTION = "resolution"
FEATURES = (*NUMERIC, RESOLUTION)
OTHER = "khác"


def resolution(width, height):
    return f"{int(width)}x{int(height)}"


def build_reference(rows, bins=10, min_share=0.01):
    """rows: {đặc trưng: dãy giá trị}. Cỡ ảnh chiếm dưới `min_share` gộp vào OTHER."""
    ref = {}
    for f in NUMERIC:
        v = np.asarray([x for x in rows[f] if x is not None and x == x], float)
        if not len(v):
            raise ValueError(f"tham chiếu không có số đo {f}")
        edges = np.unique(np.quantile(v, np.linspace(0, 1, bins + 1)[1:-1]))
        ref[f] = {"edges": edges.tolist(), "counts": np.bincount(np.searchsorted(edges, v, side="right"), minlength=len(edges) + 1).tolist()}
    names, n = np.unique(np.asarray([x for x in rows[RESOLUTION] if x is not None and x == x], str), return_counts=True)
    if not n.sum():
        raise ValueError("tham chiếu không có cỡ ảnh")
    keep = n >= min_share * n.sum()
    ref[RESOLUTION] = {"names": [*names[keep].tolist(), OTHER], "counts": [*n[keep].tolist(), int(n[~keep].sum())]}
    return ref


def bin_of(ref, feature, value):
    r = ref[feature]
    if "names" in r:
        return r["names"].index(value) if value in r["names"] else len(r["names"]) - 1
    return int(np.searchsorted(r["edges"], value, side="right"))


def psi_counts(ref, cur):
    """PSI từ số đếm; `cur` có thể là nhiều cửa sổ (chiều cuối là ô)."""
    ref, cur = np.asarray(ref, float) + 0.5, np.asarray(cur, float) + 0.5
    a, b = ref / ref.sum(), cur / cur.sum(-1, keepdims=True)
    return ((b - a) * np.log(b / a)).sum(-1)


class Detector:
    """thresholds: {đặc trưng: ngưỡng PSI}. Ngưỡng phải hiệu chỉnh theo từng nguồn (experiments/e14_online_drift.py)."""

    def __init__(self, ref, thresholds, window=100, consecutive=2):
        self.ref, self.thresholds, self.window, self.consecutive = ref, thresholds, window, consecutive
        self.streak = dict.fromkeys(thresholds, 0)
        self._reset()

    def _reset(self):
        self.n, self.counts = 0, {f: np.zeros(len(self.ref[f]["counts"]), int) for f in self.thresholds}

    def add(self, row):
        """row: {đặc trưng: giá trị}, thiếu hoặc None thì ảnh vẫn tính vào cửa sổ nhưng không vào histogram đó.
        Trả None khi cửa sổ chưa đủ, ngược lại {"psi": {...}, "alert": [đặc trưng đang báo]}. PSI là None khi dưới nửa cửa sổ có số đo:
        ít số đo thì PSI lớn dù phân bố không đổi."""
        for f, c in self.counts.items():
            v = row.get(f)
            if v is not None and v == v:
                c[bin_of(self.ref, f, v)] += 1
        self.n += 1
        if self.n < self.window:
            return None
        psi = {f: float(psi_counts(self.ref[f]["counts"], c)) if 2 * c.sum() >= self.window else None for f, c in self.counts.items()}
        for f, v in psi.items():                          # dưới nửa cửa sổ có số đo: không kết luận, chuỗi về 0
            self.streak[f] = self.streak[f] + 1 if v is not None and v > self.thresholds[f] else 0
        self._reset()
        return {"psi": psi, "alert": [f for f, s in self.streak.items() if s >= self.consecutive]}
