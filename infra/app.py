"""CDK app: hạ tầng nền trên AWS (đề tài §6.2, §8, §9). Vùng cố định ap-south-1 (tổ chức quản lý tài khoản chỉ mở vùng này).

    cdk synth                                   kiểm tra trên máy, không cần khóa AWS
    cdk deploy --all -c alertEmail=<email>      cần khóa AWS; email chỉ truyền lúc deploy, không ghi vào repo
    cdk deploy RopBase -c alertEmail=<email> -c webOrigin=https://<tên miền>   cho trang web đó gửi ảnh thẳng lên bucket
    cdk destroy --all -c retainData=false       xóa cả bucket (mặc định bucket được giữ lại)
    cdk deploy RopPipeline -c sparkInstanceId=i-…   state machine build_data_version cho đúng máy EC2 đó
    cdk deploy RopServe --exclusively           trang web, API và đăng nhập (đọc infra/README.md trước)
    cdk deploy RopIngest RopInference --exclusively -c mongoDb=rop_replay   tạm ghi vào database phát lại (E13); deploy lại không có tham số là về rop_ops
    cdk deploy RopInference --exclusively       hàm suy luận chỉ có khi cdk.json ghi inferenceImage (digest trên ECR)
"""
import os

import aws_cdk as cdk
from cdk_nag import AwsSolutionsChecks

from rop_infra.base import BaseStack
from rop_infra.catalog import CatalogStack
from rop_infra.inference import InferenceStack
from rop_infra.ingest import IngestStack
from rop_infra.pipeline import PipelineStack
from rop_infra.serve import ServeStack

REGION = "ap-south-1"


def build(app):
    env = cdk.Environment(account=os.environ.get("CDK_DEFAULT_ACCOUNT"), region=REGION)
    retain = str(app.node.try_get_context("retainData") or "true").lower() != "false"
    base = BaseStack(app, "RopBase", env=env, alert_email=app.node.try_get_context("alertEmail"), retain_data=retain,
                     web_origin=app.node.try_get_context("webOrigin"))
    catalog = CatalogStack(app, "RopCatalog", env=env, bucket=base.bucket, workgroup_name=base.workgroup_name)
    mongo_db = app.node.try_get_context("mongoDb") or "rop_ops"
    if mongo_db not in ("rop_ops", "rop_replay"):
        raise ValueError(f"mongoDb phải là rop_ops hoặc rop_replay, không phải {mongo_db!r}")
    ingest = IngestStack(app, "RopIngest", env=env, bucket_name=base.bucket.bucket_name, alarm_topic=base.topic, mongo_db=mongo_db)
    ingest.add_stack_dependency(catalog)
    inference = InferenceStack(app, "RopInference", env=env, bucket_name=base.bucket.bucket_name, alarm_topic=base.topic,
                               image_digest=app.node.try_get_context("inferenceImage"), drift_baseline=app.node.try_get_context("driftBaseline"),
                               mongo_db=mongo_db)
    inference.add_stack_dependency(catalog)
    front = app.node.try_get_context("cloudFront")
    front = "true" if front is None else str(front).lower()              # cdk.json ghi "false" hay false đều được
    if front not in ("true", "false"):
        raise ValueError(f"cloudFront phải là true hoặc false, không phải {front!r}")
    serve = ServeStack(app, "RopServe", env=env, bucket_name=base.bucket.bucket_name, vector_search=app.node.try_get_context("vectorSearch"),
                       cloudfront=front == "true")
    serve.add_stack_dependency(catalog)
    instance = app.node.try_get_context("sparkInstanceId")
    if instance:                                  # máy EC2 chạy Spark (tuần 8); chưa có thì không tạo state machine
        PipelineStack(app, "RopPipeline", env=env, instance_id=instance)
    cdk.Tags.of(app).add("project", "rop-lake")
    cdk.Validations.of(app).add_plugins(AwsSolutionsChecks(app))
    return base, catalog


if __name__ == "__main__":
    app = cdk.App()
    build(app)
    app.synth()
