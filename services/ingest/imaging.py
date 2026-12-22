"""Kiểm định dạng theo magic bytes, xóa metadata không mã hóa lại pixel, sinh thumbnail (đề tài §6.1)."""
import io
import struct
import zlib

from PIL import Image

MAX_BYTES = 25 * 1024 * 1024      # khớp validator images.bytes
THUMB_PX = 256

EXT = {"jpeg": "jpg", "png": "png", "tiff": "tif"}

# JPEG: bỏ APP1 (EXIF, XMP), APP13 (IPTC/Photoshop), COM. Giữ APP0 (JFIF), APP2 (ICC), APP14 (Adobe) vì ảnh hưởng màu.
_JPEG_DROP = {0xE1, 0xED, 0xFE}
# PNG: bỏ chunk văn bản, EXIF và thời gian; chunk ảnh và màu giữ nguyên.
_PNG_DROP = {b"tEXt", b"zTXt", b"iTXt", b"eXIf", b"tIME"}


class BadImage(ValueError):
    """Lỗi không sửa được bằng cách chạy lại (sai định dạng, quá lớn, hỏng)."""


def sniff(b):
    if b[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if b[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    return None


def _strip_jpeg(b):
    out, i = bytearray(b[:2]), 2
    while i < len(b):
        if b[i] != 0xFF:
            raise BadImage("jpeg: marker hỏng")
        m = b[i + 1]
        if m == 0xFF:                     # byte đệm
            i += 1
            continue
        if m == 0xD9 or 0xD0 <= m <= 0xD7 or m == 0x01:
            out += b[i:i + 2]
            i += 2
            continue
        if i + 4 > len(b):
            raise BadImage("jpeg: cụt")
        n = struct.unpack(">H", b[i + 2:i + 4])[0]
        if m == 0xDA:                     # SOS: phần còn lại là dữ liệu ảnh nén
            out += b[i:]
            return bytes(out)
        if m not in _JPEG_DROP:
            out += b[i:i + 2 + n]
        i += 2 + n
    return bytes(out)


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
        if kind not in _PNG_DROP:
            out += chunk
        i = end
        if kind == b"IEND":
            break
    return bytes(out)


def _strip_tiff(b):
    # TIFF giữ metadata trong IFD cùng chỗ với thông số ảnh nên không cắt bytes được; lưu lại không nén mất mát.
    im = Image.open(io.BytesIO(b))
    buf = io.BytesIO()
    im.save(buf, format="TIFF", compression=im.info.get("compression", "raw"))
    return buf.getvalue()


def strip_metadata(b, fmt):
    return {"jpeg": _strip_jpeg, "png": _strip_png, "tiff": _strip_tiff}[fmt](b)


def inspect(b):
    """Trả (format, width, height); BadImage nếu không phải ảnh dùng được."""
    if len(b) > MAX_BYTES:
        raise BadImage(f"quá {MAX_BYTES} byte")
    fmt = sniff(b)
    if fmt is None:
        raise BadImage("không phải JPEG/PNG/TIFF")
    try:
        with Image.open(io.BytesIO(b)) as im:
            im.verify()
        with Image.open(io.BytesIO(b)) as im:
            im.load()
            w, h = im.size
    except BadImage:
        raise
    except Exception as e:  # Pillow ném nhiều loại lỗi khác nhau cho ảnh hỏng
        raise BadImage(f"không giải mã được: {e}") from e
    return fmt, w, h


def thumbnail(b):
    with Image.open(io.BytesIO(b)) as im:
        im = im.convert("RGB")
        im.thumbnail((THUMB_PX, THUMB_PX))
        buf = io.BytesIO()
        im.save(buf, format="WEBP", quality=80)
    return buf.getvalue()
