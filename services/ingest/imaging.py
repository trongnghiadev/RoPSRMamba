"""Kiểm định dạng theo magic bytes, xóa metadata không mã hóa lại pixel, sinh thumbnail (đề tài §6.1)."""
import io
import struct
import zlib

from PIL import Image

MAX_BYTES = 25 * 1024 * 1024      # khớp validator images.bytes
THUMB_PX = 256

EXT = {"jpeg": "jpg", "png": "png", "tiff": "tif"}

# Danh sách trắng: chỉ giữ phần cần để giải mã và hiển thị đúng màu; mọi APPn khác, COM và dữ liệu sau EOI bị bỏ.
_JPEG_APP_KEEP = {0xE0: (b"JFIF\0", b"JFXX\0"), 0xE2: (b"ICC_PROFILE\0",), 0xEE: (b"Adobe",)}
_PNG_KEEP = {b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"cHRM", b"gAMA", b"iCCP", b"sBIT", b"sRGB", b"bKGD", b"pHYs"}
# TIFF chỉ nhận nén không mất mát, để lưu lại mà pixel không đổi
_TIFF_LOSSLESS = {"raw", "tiff_lzw", "tiff_adobe_deflate", "tiff_deflate", "packbits"}


class BadImage(ValueError):
    """Lỗi không sửa được bằng cách chạy lại (sai định dạng, quá lớn, hỏng). `code` là lý do cho người tải ảnh: damaged, too_big, not_image, unsupported."""
    def __init__(self, text, code="damaged"):
        super().__init__(text)
        self.code = code


def sniff(b):
    if b[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if b[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    return None


def _entropy_end(b, i):
    """Vị trí marker đầu tiên sau dữ liệu nén bắt đầu ở i (bỏ qua FF00 và RSTn)."""
    while True:
        j = b.find(b"\xff", i)
        if j < 0 or j + 1 >= len(b):
            raise BadImage("jpeg: thiếu EOI")
        m = b[j + 1]
        if m == 0x00 or 0xD0 <= m <= 0xD7 or m == 0xFF:
            i = j + 1 if m == 0xFF else j + 2
            continue
        return j


def _strip_jpeg(b):
    out, i = bytearray(b[:2]), 2
    while i < len(b):
        if b[i] != 0xFF:
            raise BadImage("jpeg: marker hỏng")
        m = b[i + 1]
        if m == 0xFF:                     # byte đệm
            i += 1
            continue
        if m == 0xD9:                     # EOI: bỏ mọi thứ phía sau
            out += b"\xff\xd9"
            return bytes(out)
        if 0xD0 <= m <= 0xD7 or m == 0x01:
            out += b[i:i + 2]
            i += 2
            continue
        if i + 4 > len(b):
            raise BadImage("jpeg: cụt")
        n = struct.unpack(">H", b[i + 2:i + 4])[0]
        seg = b[i:i + 2 + n]
        if m == 0xDA:                     # SOS: chép header và dữ liệu nén tới marker kế tiếp
            end = _entropy_end(b, i + 2 + n)
            out += b[i:end]
            i = end
            continue
        if 0xE0 <= m <= 0xEF:
            keep = any(seg[4:].startswith(t) for t in _JPEG_APP_KEEP.get(m, ()))
        else:
            keep = m != 0xFE              # COM bỏ; SOFn, DHT, DQT, DRI... giữ
        if keep:
            out += seg
        i += 2 + n
    raise BadImage("jpeg: thiếu EOI")


def _strip_png(b):
    out, i = bytearray(b[:8]), 8
    while i < len(b):
        if i + 12 > len(b):
            raise BadImage("png: cụt")
        n = struct.unpack(">I", b[i:i + 4])[0]
        kind = b[i + 4:i + 8]
        end = i + 12 + n
        chunk = b[i:end]
        if len(chunk) != 12 + n or zlib.crc32(chunk[4:-4]) != struct.unpack(">I", chunk[-4:])[0]:
            raise BadImage("png: chunk hỏng")
        if kind in _PNG_KEEP:
            out += chunk
        i = end
        if kind == b"IEND":
            break
    return bytes(out)


def _strip_tiff(b):
    # metadata TIFF nằm cùng IFD với thông số ảnh nên không cắt bytes được: dựng ảnh mới từ pixel rồi lưu lại
    with Image.open(io.BytesIO(b)) as im:
        if getattr(im, "n_frames", 1) > 1:
            raise BadImage("tiff nhiều trang", "unsupported")
        comp = im.info.get("compression", "raw")
        if comp not in _TIFF_LOSSLESS:
            raise BadImage(f"tiff nén {comp}: lưu lại sẽ đổi pixel", "unsupported")
        im.load()
        px = im.copy()
        icc = im.info.get("icc_profile")
    px.info = {}
    buf = io.BytesIO()
    px.save(buf, format="TIFF", compression=comp, **({"icc_profile": icc} if icc else {}))
    return buf.getvalue()


def strip_metadata(b, fmt):
    try:
        return {"jpeg": _strip_jpeg, "png": _strip_png, "tiff": _strip_tiff}[fmt](b)
    except (BadImage, MemoryError):
        raise
    except Exception as e:  # Pillow không ghi được kiểu ảnh này: lỗi dữ liệu, chạy lại cũng vậy
        raise BadImage(f"không xóa được metadata: {e}", "unsupported") from e


def inspect(b):
    """Trả (format, width, height); BadImage nếu không phải ảnh dùng được."""
    if len(b) > MAX_BYTES:
        raise BadImage(f"quá {MAX_BYTES} byte", "too_big")
    fmt = sniff(b)
    if fmt is None:
        raise BadImage("không phải JPEG/PNG/TIFF", "not_image")
    try:
        with Image.open(io.BytesIO(b)) as im:
            im.verify()
        with Image.open(io.BytesIO(b)) as im:
            im.load()
            w, h = im.size
    except (BadImage, MemoryError):       # hết bộ nhớ là lỗi của Lambda, để SQS giao lại
        raise
    except Exception as e:  # Pillow ném nhiều loại lỗi khác nhau cho ảnh hỏng
        raise BadImage(f"không giải mã được: {e}") from e
    return fmt, w, h


def thumbnail(b):
    with Image.open(io.BytesIO(b)) as im:
        if im.mode in ("I;16", "I;16B", "I;16L", "I", "F"):     # 16 bit: co giãn theo min/max, không cắt ở 255
            im = im.convert("F")
            lo, hi = im.getextrema()
            im = im.point(lambda v: (v - lo) * 255.0 / ((hi - lo) or 1)).convert("L")
        im = im.convert("RGB")
        im.thumbnail((THUMB_PX, THUMB_PX))
        buf = io.BytesIO()
        im.save(buf, format="WEBP", quality=80)
    return buf.getvalue()
