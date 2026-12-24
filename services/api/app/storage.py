"""Đường dẫn tạm (presigned URL) tới tệp trên S3, để trình duyệt tải thẳng mà không qua API."""
import base64


def put_headers(content_type, sha256, meta):
    """Header trình duyệt phải gửi kèm ảnh; đều nằm trong chữ ký. S3 tự so SHA-256 với nội dung nhận được."""
    return {"Content-Type": content_type, "x-amz-checksum-sha256": base64.b64encode(bytes.fromhex(sha256)).decode(), **{f"x-amz-meta-{k}": v for k, v in meta.items()}}


class S3Storage:
    def __init__(self, bucket):
        import boto3
        from botocore.config import Config
        self.s3, self.bucket = boto3.client("s3", config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"})), bucket

    def url(self, key, seconds):
        return self.s3.generate_presigned_url("get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=seconds)

    def put_url(self, key, seconds, size, content_type, sha256, meta):
        """→ (đường dẫn, header). Cỡ tệp cũng được ký: gửi nhiều hay ít byte hơn đều bị S3 từ chối."""
        headers = put_headers(content_type, sha256, meta)
        return self.s3.generate_presigned_url("put_object", ExpiresIn=seconds, Params={
            "Bucket": self.bucket, "Key": key, "ContentType": content_type, "ContentLength": size, "ChecksumSHA256": headers["x-amz-checksum-sha256"],
            "Metadata": meta}), headers
