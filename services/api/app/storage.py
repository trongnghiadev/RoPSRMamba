"""Đường dẫn tạm (presigned URL) tới tệp trên S3, để trình duyệt tải thẳng mà không qua API."""


class S3Storage:
    def __init__(self, bucket):
        import boto3
        from botocore.config import Config
        self.s3, self.bucket = boto3.client("s3", config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"})), bucket

    def url(self, key, seconds):
        return self.s3.generate_presigned_url("get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=seconds)
