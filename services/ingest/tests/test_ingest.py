"""Test ingest: ảnh tổng hợp (không dùng dữ liệu thật), S3 giả trong bộ nhớ, MongoDB thật với validator của seed.
Test cần MongoDB tự bỏ qua khi không kết nối được."""
import io
import json
import os

import pytest
from PIL import Image

from services.ingest import handler, imaging

MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")
TEST_DB = "rop_ingest_test"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


class FakeS3:
    def __init__(self):
        self.objects, self.puts, self.fail_put = {}, 0, False

    def add(self, key, body, meta=None):
        self.objects[key] = (body, meta or {})

    def get_object(self, Bucket, Key):
        body, meta = self.objects[Key]
        return {"Body": io.BytesIO(body), "Metadata": meta}

    def put_object(self, Bucket, Key, Body, ContentType):
        if self.fail_put:
            raise ConnectionError("S3 tạm lỗi")
        self.puts += 1
        self.objects[Key] = (Body, {})


def img(fmt, seed, exif=True, size=(64, 48)):
    im = Image.new("RGB", size, (seed % 256, (seed * 7) % 256, (seed * 13) % 256))
    im.putpixel((seed % size[0], 0), (255, 255, 255))
    buf = io.BytesIO()
    kw = {}
    if exif:
        ex = Image.Exif()
        ex[0x010F] = "MayChupGia"          # Make
        ex[0x0132] = "2026:01:02 03:04:05"  # DateTime
        kw["exif"] = ex.tobytes()
    if fmt == "PNG" and exif:
        from PIL import PngImagePlugin
        info = PngImagePlugin.PngInfo()
        info.add_text("Comment", "benh nhan 123")
        kw["pnginfo"] = info
    im.save(buf, format=fmt, **kw)
    return buf.getvalue()


def event(*keys, bucket="lake", mid="m1"):
    recs = [{"eventName": "ObjectCreated:Put", "s3": {"bucket": {"name": bucket}, "object": {"key": k}}} for k in keys]
    return {"Records": [{"messageId": mid, "body": json.dumps({"Records": recs})}]}


# ---------- imaging ----------

@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "TIFF"])
def test_strip_keeps_pixels_drops_metadata(fmt):
    b = img(fmt, 3)
    f, w, h = imaging.inspect(b)
    clean = imaging.strip_metadata(b, f)
    assert (w, h) == (64, 48)
    with Image.open(io.BytesIO(b)) as a, Image.open(io.BytesIO(clean)) as c:
        assert a.tobytes() == c.tobytes()
        ex = c.getexif()
        assert ex.get(0x010F) is None and ex.get(0x0132) is None   # Make, DateTime
        assert "Comment" not in c.info
    assert b"MayChupGia" not in clean and b"benh nhan" not in clean


def test_sniff_by_magic_not_extension():
    assert imaging.sniff(img("PNG", 1)) == "png"
    assert imaging.sniff(b"id,label\n1,0\n") is None


@pytest.mark.parametrize("data,why", [(b"id,label\n", "không phải"), (b"\xff\xd8\xff\xe0" + b"\0" * 40, "giải mã")])
def test_inspect_rejects(data, why):
    with pytest.raises(imaging.BadImage, match=why):
        imaging.inspect(data)


def test_inspect_rejects_too_big(monkeypatch):
    monkeypatch.setattr(imaging, "MAX_BYTES", 100)
    with pytest.raises(imaging.BadImage, match="quá"):
        imaging.inspect(img("PNG", 1))


def test_parse_key():
    assert handler.parse_key("landing/source=ostrava/images_stack_without_captions/b.JPG") == \
        ("ostrava", "images_stack_without_captions/b.JPG")
    assert handler.parse_key("landing/source=ostrava/images/images/104/04/x.jpg") is None
    assert handler.parse_key("landing/source=hvdropdb/Seg/HVDROPDB-OD/Neo_OpticDisc_masks/m.png") is None
    assert handler.parse_key("landing/source=shenzhen/labels.xlsx") is None
    assert handler.parse_key("landing/_colab/kind=model/x.png") is None
    assert handler.parse_key("objects/bronze/x.jpg") is None


# ---------- với MongoDB ----------

@pytest.fixture()
def images():
    pymongo = pytest.importorskip("pymongo")
    cl = pymongo.MongoClient(MONGO_URI, serverSelectionTimeoutMS=1500)
    try:
        cl.admin.command("ping")
    except pymongo.errors.PyMongoError:
        pytest.skip("MongoDB không kết nối được")
    cl.drop_database(TEST_DB)
    v = json.load(open(os.path.join(ROOT, "seed", "validators.json"), encoding="utf-8"))["images"]
    cl[TEST_DB].create_collection("images", validator={"$jsonSchema": v}, validationAction="error")
    yield cl[TEST_DB].images
    cl.drop_database(TEST_DB)


def landing(s3, n, src="ostrava", fmt="JPEG"):
    keys = []
    for i in range(n):
        k = f"landing/source={src}/images_stack_without_captions/anh_{i:02d}.jpg"     # PNG mang đuôi .jpg cũng phải nhận đúng
        s3.add(k, img(fmt, i))
        keys.append(k)
    return keys


def test_twenty_images_then_reload_is_idempotent(images):
    s3 = FakeS3()
    keys = landing(s3, 20)
    assert handler.handle(event(*keys), s3, images) == {"batchItemFailures": []}
    assert images.count_documents({}) == 20
    before = {d["_id"]: d["updated_at"] for d in images.find({}, {"updated_at": 1})}
    assert handler.handle(event(*keys), s3, images) == {"batchItemFailures": []}
    assert images.count_documents({}) == 20
    assert {d["_id"]: d["updated_at"] for d in images.find({}, {"updated_at": 1})} == before


def test_document_fields(images):
    s3 = FakeS3()
    k = landing(s3, 1, src="shenzhen", fmt="PNG")[0]
    assert handler.ingest_object(s3, images, "lake", k) == "inserted"
    d = images.find_one()
    assert d["format"] == "png" and d["s3"]["bronze"].endswith(".png")
    assert d["org_id"] == "org_shenzhen" and d["license"] == "CC-BY-4.0" and d["status"] == "ingested"
    bronze = s3.objects[d["s3"]["bronze"].split("lake/", 1)[1]][0]
    assert b"benh nhan" not in bronze
    thumb = s3.objects[d["s3"]["thumb"].split("lake/", 1)[1]][0]
    with Image.open(io.BytesIO(thumb)) as t:
        assert t.format == "WEBP" and max(t.size) <= imaging.THUMB_PX


def test_same_bytes_other_path_recorded_once(images):
    s3 = FakeS3()
    b = img("JPEG", 5)
    s3.add("landing/source=shenzhen/a.jpg", b)
    s3.add("landing/source=rop_vl/b.jpg", b)
    ev = event("landing/source=shenzhen/a.jpg", "landing/source=rop_vl/b.jpg")
    handler.handle(ev, s3, images)
    handler.handle(ev, s3, images)
    d = images.find_one()
    assert images.count_documents({}) == 1
    assert d["source"] == "shenzhen"
    assert d["also_seen_at"] == [{"source": "rop_vl", "source_path": "b.jpg"}]


def test_bad_files_skipped_not_retried(images):
    s3 = FakeS3()
    s3.add("landing/source=ostrava/images_stack_without_captions/hong.jpg", b"\xff\xd8\xff\xe0" + b"\0" * 40)
    s3.add("landing/source=ostrava/labels.csv", b"id,label\n")
    s3.add("landing/source=upload/x.png", img("PNG", 2))           # thiếu org-id
    ok = landing(s3, 1)[0]
    ev = event("landing/source=ostrava/images_stack_without_captions/hong.jpg", "landing/source=ostrava/labels.csv", "landing/source=upload/x.png", ok)
    assert handler.handle(ev, s3, images) == {"batchItemFailures": []}
    assert images.count_documents({}) == 1
    assert s3.puts == 2                      # chỉ ảnh hợp lệ được ghi bronze + thumb


def test_upload_needs_org(images):
    s3 = FakeS3()
    s3.add("landing/source=upload/u.jpg", img("JPEG", 9), meta={"Org-Id": "org_rop_vl", "Case-Id": "case_x"})
    assert handler.ingest_object(s3, images, "lake", "landing/source=upload/u.jpg") == "inserted"
    d = images.find_one()
    assert (d["org_id"], d["case_id"], d["license"]) == ("org_rop_vl", "case_x", "upload")


def test_uploader_is_told(images):
    s3, ups = FakeS3(), images.database.uploads
    ups.insert_many([{"_id": i, "status": "waiting"} for i in ("up_ok", "up_bad", "up_org", "up_wait")])
    s3.add("landing/source=upload/org_a/up_ok.jpg", img("JPEG", 5), meta={"org-id": "org_a"})
    s3.add("landing/source=upload/org_a/up_bad.jpg", b"khong phai anh", meta={"org-id": "org_a"})
    s3.add("landing/source=upload/org_a/up_org.jpg", img("JPEG", 6))
    s3.add("landing/source=upload/org_a/up_gone.jpg", img("JPEG", 7), meta={"org-id": "org_a"})             # không có document: không tự tạo
    handler.handle(event(*(f"landing/source=upload/org_a/up_{k}.jpg" for k in ("ok", "bad", "org", "gone"))), s3, images)
    assert {d["_id"]: (d["status"], d.get("reason")) for d in ups.find()} == {
        "up_ok": ("done", None), "up_bad": ("rejected", "not_image"), "up_org": ("rejected", "damaged"), "up_wait": ("waiting", None)}
    s3.fail_put = True
    s3.add("landing/source=upload/org_a/up_wait.jpg", img("JPEG", 8), meta={"org-id": "org_a"})
    assert handler.handle(event("landing/source=upload/org_a/up_wait.jpg"), s3, images)["batchItemFailures"]
    assert ups.find_one({"_id": "up_wait"})["status"] == "waiting"                                          # lỗi tạm thời: còn được giao lại


def test_transient_error_returns_message_for_retry(images):
    s3 = FakeS3()
    keys = landing(s3, 2)
    s3.fail_put = True
    ev = {"Records": [event(keys[0], mid="a")["Records"][0], event(keys[1], mid="b")["Records"][0]]}
    assert handler.handle(ev, s3, images) == {"batchItemFailures": [{"itemIdentifier": "a"}, {"itemIdentifier": "b"}]}
    assert images.count_documents({}) == 0   # S3 lỗi thì chưa ghi MongoDB
    s3.fail_put = False
    assert handler.handle(ev, s3, images) == {"batchItemFailures": []}
    assert images.count_documents({}) == 2


def test_s3_test_event_ignored(images):
    ev = {"Records": [{"messageId": "t", "body": json.dumps({"Event": "s3:TestEvent", "Service": "Amazon S3"})}]}
    assert handler.handle(ev, FakeS3(), images) == {"batchItemFailures": []}


# ---------- các trường hợp metadata khó ----------

def _jpeg_with_extra_segments(progressive=False):
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), (10, 120, 200)).save(buf, format="JPEG", progressive=progressive)
    b = buf.getvalue()
    seg = lambda m, payload: bytes([0xFF, m]) + (len(payload) + 2).to_bytes(2, "big") + payload
    extra = seg(0xE3, b"APP3 bi mat") + seg(0xEC, b"Ducky bi mat") + seg(0xE2, b"FPXR\0bi mat") + seg(0xFE, b"COM bi mat")
    b = b[:2] + extra + b[2:]
    if progressive:                          # chèn COM giữa các scan
        k = b.rfind(b"\xff\xda")
        b = b[:k] + seg(0xFE, b"COM giua scan") + b[k:]
    return b + b"du lieu sau EOI bi mat"


@pytest.mark.parametrize("progressive", [False, True])
def test_jpeg_whitelist_drops_other_segments(progressive):
    b = _jpeg_with_extra_segments(progressive)
    clean = imaging.strip_metadata(b, "jpeg")
    assert b"bi mat" not in clean and b"giua scan" not in clean and clean.endswith(b"\xff\xd9")
    with Image.open(io.BytesIO(b)) as a, Image.open(io.BytesIO(clean)) as c:
        assert a.tobytes() == c.tobytes()


def test_jpeg_keeps_icc_profile():
    from PIL import ImageCms
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    buf = io.BytesIO()
    Image.new("RGB", (8, 8)).save(buf, format="JPEG", icc_profile=icc)
    with Image.open(io.BytesIO(imaging.strip_metadata(buf.getvalue(), "jpeg"))) as c:
        assert c.info.get("icc_profile") == icc


def test_tiff_drops_xmp_iptc():
    from PIL import TiffImagePlugin
    info = TiffImagePlugin.ImageFileDirectory_v2()
    info[700] = b"<x:xmpmeta>bi mat</x:xmpmeta>"       # XMP
    info[305] = "PhanMemBiMat"                          # Software
    buf = io.BytesIO()
    Image.new("RGB", (16, 16), (1, 2, 3)).save(buf, format="TIFF", tiffinfo=info, compression="tiff_lzw")
    b = buf.getvalue()
    assert b"bi mat" in b
    clean = imaging.strip_metadata(b, "tiff")
    assert b"bi mat" not in clean and b"PhanMemBiMat" not in clean
    with Image.open(io.BytesIO(b)) as a, Image.open(io.BytesIO(clean)) as c:
        assert a.tobytes() == c.tobytes()


def test_tiff_lossy_or_multipage_rejected():
    buf = io.BytesIO()
    Image.new("RGB", (16, 16)).save(buf, format="TIFF", compression="jpeg")
    with pytest.raises(imaging.BadImage, match="jpeg"):
        imaging.strip_metadata(buf.getvalue(), "tiff")
    buf = io.BytesIO()
    Image.new("L", (8, 8)).save(buf, format="TIFF", save_all=True, append_images=[Image.new("L", (8, 8), 9)])
    with pytest.raises(imaging.BadImage, match="nhiều trang"):
        imaging.strip_metadata(buf.getvalue(), "tiff")


def test_thumbnail_16bit_not_saturated():
    im = Image.new("I;16", (32, 32))
    for x in range(32):
        for y in range(32):
            im.putpixel((x, y), 1000 + 30 * x)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    with Image.open(io.BytesIO(imaging.thumbnail(buf.getvalue()))) as t:
        lo, hi = t.convert("L").getextrema()
    assert lo < 20 and hi > 230


# ---------- handler: các trường hợp còn lại ----------

def test_url_encoded_key_with_space(images):
    s3 = FakeS3()
    s3.add("landing/source=rop_vl/Image/Stage 1 ROP/a+b.jpg", img("JPEG", 4))
    ev = event("landing/source=rop_vl/Image/Stage+1+ROP/a%2Bb.jpg")
    assert handler.handle(ev, s3, images) == {"batchItemFailures": []}
    assert images.find_one()["source_path"] == "Image/Stage 1 ROP/a+b.jpg"


def test_public_source_ignores_org_metadata(images):
    s3 = FakeS3()
    s3.add("landing/source=farfum/p/x.jpg", img("JPEG", 6), meta={"Org-Id": "org_khac"})
    handler.ingest_object(s3, images, "lake", "landing/source=farfum/p/x.jpg")
    assert images.find_one()["org_id"] == "org_farfum"


def test_seed_like_doc_with_rich_also_seen_at_unchanged(images):
    s3 = FakeS3()
    b = img("JPEG", 7)
    s3.add("landing/source=shenzhen/a.jpg", b)
    s3.add("landing/source=shenzhen/b.jpg", b)
    handler.ingest_object(s3, images, "lake", "landing/source=shenzhen/a.jpg")
    _id = images.find_one()["_id"]
    # dump mẫu ghi thêm case_id, labels_raw trong also_seen_at
    images.update_one({"_id": _id}, {"$set": {"also_seen_at": [
        {"source": "shenzhen", "source_path": "b.jpg", "case_id": "case_1", "labels_raw": {"x": 1}}]}})
    t0 = images.find_one()["updated_at"]
    assert handler.ingest_object(s3, images, "lake", "landing/source=shenzhen/b.jpg") == "unchanged"
    d = images.find_one()
    assert len(d["also_seen_at"]) == 1 and d["updated_at"] == t0


def test_upload_same_bytes_other_org_keeps_owner(images):
    s3 = FakeS3()
    b = img("JPEG", 8)
    s3.add("landing/source=upload/a.jpg", b, meta={"org-id": "org_a", "case-id": "case_a"})
    s3.add("landing/source=upload/b.jpg", b, meta={"org-id": "org_b", "case-id": "case_b"})
    handler.ingest_object(s3, images, "lake", "landing/source=upload/a.jpg")
    handler.ingest_object(s3, images, "lake", "landing/source=upload/b.jpg")
    d = images.find_one()
    assert d["org_id"] == "org_a"
    assert d["also_seen_at"] == [{"source": "upload", "source_path": "b.jpg", "org_id": "org_b", "case_id": "case_b"}]


def test_redelivery_skips_s3_writes(images):
    s3 = FakeS3()
    k = landing(s3, 1)[0]
    handler.ingest_object(s3, images, "lake", k)
    n = s3.puts
    handler.ingest_object(s3, images, "lake", k)
    assert s3.puts == n


class FlakyImages:
    """Bọc collection: lần insert đầu ném lỗi mạng."""
    def __init__(self, coll):
        self.coll, self.failed = coll, False

    def find_one(self, *a, **kw):
        return self.coll.find_one(*a, **kw)

    def insert_one(self, doc):
        if not self.failed:
            self.failed = True
            from pymongo.errors import AutoReconnect
            raise AutoReconnect("mất kết nối")
        return self.coll.insert_one(doc)

    def update_one(self, *a, **kw):
        return self.coll.update_one(*a, **kw)


def test_mongo_transient_error_retried(images):
    s3 = FakeS3()
    k = landing(s3, 1)[0]
    flaky = FlakyImages(images)
    assert handler.handle(event(k, mid="x"), s3, flaky) == {"batchItemFailures": [{"itemIdentifier": "x"}]}
    assert handler.handle(event(k, mid="x"), s3, flaky) == {"batchItemFailures": []}
    assert images.count_documents({}) == 1


def test_duplicate_key_race(images):
    s3 = FakeS3()
    k = landing(s3, 1)[0]

    class Racy(FlakyImages):
        def find_one(self, *a, **kw):
            if not self.failed:              # lần đầu giả như chưa có, rồi tiến trình khác chèn trước
                self.failed = True
                handler.ingest_object(s3, images, "lake", k)
                return None
            return self.coll.find_one(*a, **kw)

        def insert_one(self, doc):
            return self.coll.insert_one(doc)

    assert handler.ingest_object(s3, Racy(images), "lake", k) == "unchanged"
    assert images.count_documents({}) == 1


def test_tiff_keeps_icc_profile():
    from PIL import ImageCms
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    buf = io.BytesIO()
    Image.new("RGB", (8, 8)).save(buf, format="TIFF", icc_profile=icc)
    with Image.open(io.BytesIO(imaging.strip_metadata(buf.getvalue(), "tiff"))) as c:
        assert c.info.get("icc_profile") == icc


def test_mongo_uri_env_then_ssm(monkeypatch):
    monkeypatch.setenv("MONGO_URI", "mongodb://cuc-bo")
    assert handler.mongo_uri() == "mongodb://cuc-bo"
    monkeypatch.delenv("MONGO_URI")
    monkeypatch.setenv("MONGO_URI_PARAM", "/rop/ingest/mongo_uri")
    calls = []

    class Ssm:
        def get_parameter(self, **kw):
            calls.append(kw)
            return {"Parameter": {"Value": "mongodb+srv://atlas"}}

    import boto3
    monkeypatch.setattr(boto3, "client", lambda name: Ssm())
    assert handler.mongo_uri() == "mongodb+srv://atlas"
    assert calls == [{"Name": "/rop/ingest/mongo_uri", "WithDecryption": True}]
