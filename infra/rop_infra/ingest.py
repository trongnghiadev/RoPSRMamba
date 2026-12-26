"""Stack RopIngest: S3 landing/ → SQS (+DLQ) → Lambda rop-ingest (đề tài §6.1).

Mã hàm ở services/ingest/. Khi synth, thư viện được cài cho Linux x86_64 ngay trong container infra
(pip --platform, không cần Docker lồng nhau). URI Atlas đặt tay ở SSM /rop/ingest/mongo_uri.
"""
import os
import shutil
import subprocess
import sys

import aws_cdk as cdk
import jsii
from aws_cdk import (Duration, RemovalPolicy, Stack, aws_cloudwatch as cw, aws_iam as iam, aws_lambda as lambda_,
                     aws_lambda_event_sources as sources, aws_logs as logs, aws_s3 as s3,
                     aws_s3_notifications as s3n, aws_sqs as sqs)
from constructs import Construct

from rop_infra.nag import ack

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SRC = os.path.join(ROOT, "services", "ingest")
TIMEOUT_S = 60
MAX_RECEIVE = 3
MONGO_URI_PARAM = "/rop/ingest/mongo_uri"
# Ghim đủ cả phụ thuộc bắc cầu, cài --no-deps để gói tái lập được. boto3/botocore lấy của runtime Lambda.
BUNDLE = ["pymongo==4.10.1", "dnspython==2.9.2", "pymongo-auth-aws==1.3.0", "pillow==11.0.0"]


@jsii.implements(cdk.ILocalBundling)
class PipBundle:
    """Cài BUNDLE cho Lambda Python 3.12 x86_64 rồi chép mã vào services/ingest/."""

    def try_bundle(self, output_dir, *args, **kw):
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--no-compile", "--root-user-action=ignore", "--target", output_dir,
                        "--platform", "manylinux2014_x86_64", "--implementation", "cp", "--python-version", "3.12",
                        "--only-binary=:all:", "--no-deps", *BUNDLE], check=True)
        dst = os.path.join(output_dir, "services", "ingest")
        os.makedirs(dst, exist_ok=True)
        open(os.path.join(output_dir, "services", "__init__.py"), "w").close()
        for f in ("__init__.py", "handler.py", "imaging.py"):
            shutil.copy(os.path.join(SRC, f), dst)
        return True


class IngestStack(Stack):
    def __init__(self, scope: Construct, cid: str, *, bucket_name: str, alarm_topic=None, mongo_db="rop_ops", **kw):
        super().__init__(scope, cid, **kw)
        # role rop-ingest thuộc RopCatalog; nhập theo tên để quyền đọc hàng đợi nằm ở stack này (không vòng phụ thuộc)
        role = iam.Role.from_role_name(self, "IngestRole", "rop-ingest", mutable=True)
        # nhập bucket theo tên: thông báo S3 nằm ở stack này, tránh vòng phụ thuộc với RopBase
        bucket = s3.Bucket.from_bucket_name(self, "Lake", bucket_name)

        dlq = sqs.Queue(self, "IngestDlq", queue_name="rop-ingest-dlq", retention_period=Duration.days(14),
                        encryption=sqs.QueueEncryption.SQS_MANAGED, enforce_ssl=True)
        queue = sqs.Queue(self, "IngestQueue", queue_name="rop-ingest",
                          visibility_timeout=Duration.seconds(6 * TIMEOUT_S),
                          encryption=sqs.QueueEncryption.SQS_MANAGED, enforce_ssl=True,
                          dead_letter_queue=sqs.DeadLetterQueue(queue=dlq, max_receive_count=MAX_RECEIVE))
        ack(dlq, "AwsSolutions-SQS3", "Đây là DLQ của rop-ingest")

        log_group = logs.LogGroup(self, "IngestLogs", log_group_name="/aws/lambda/rop-ingest",
                                  retention=logs.RetentionDays.TWO_WEEKS, removal_policy=RemovalPolicy.DESTROY)
        code = lambda_.Code.from_asset(SRC, exclude=["tests", "__pycache__", "*.md"], bundling=cdk.BundlingOptions(
            image=lambda_.Runtime.PYTHON_3_12.bundling_image, local=PipBundle(),
            command=["bash", "-c", "echo 'chỉ hỗ trợ bundling cục bộ' && exit 1"]))
        fn = lambda_.Function(
            self, "Ingest", function_name="rop-ingest", runtime=lambda_.Runtime.PYTHON_3_12,
            architecture=lambda_.Architecture.X86_64, handler="services.ingest.handler.lambda_handler",
            code=code, role=role, timeout=Duration.seconds(TIMEOUT_S), memory_size=1024, log_group=log_group,
            environment={"MONGO_URI_PARAM": MONGO_URI_PARAM, "MONGO_DB": mongo_db})
        ack(fn, "AwsSolutions-L1", "Ghim Python 3.12 cho khớp wheel đã cài khi bundling (Pillow, pymongo)")
        # tối đa 5 hàm chạy song song: giữ số kết nối tới Atlas M0 (giới hạn 500) và 100 thao tác/s ở mức an toàn
        fn.add_event_source(sources.SqsEventSource(queue, batch_size=10, max_batching_window=Duration.seconds(5),
                                                   report_batch_item_failures=True, max_concurrency=5))

        # "=" trong bộ lọc phải viết %3D; viết thẳng "=" thì S3 vẫn nhận cấu hình nhưng không gửi thông báo nào
        bucket.add_event_notification(s3.EventType.OBJECT_CREATED, s3n.SqsDestination(queue),
                                      s3.NotificationKeyFilter(prefix="landing/source%3D"))

        alarm = cw.Alarm(self, "DlqNotEmpty", alarm_name="rop-ingest-dlq",
                         metric=dlq.metric_approximate_number_of_messages_visible(period=Duration.minutes(5)),
                         threshold=1, evaluation_periods=1,
                         comparison_operator=cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
                         treat_missing_data=cw.TreatMissingData.NOT_BREACHING)
        if alarm_topic is not None:
            from aws_cdk import aws_cloudwatch_actions as cwa
            alarm.add_alarm_action(cwa.SnsAction(alarm_topic))

        for c in self.node.find_all():
            if "BucketNotificationsHandler" in c.node.path:
                ack(c, "AwsSolutions-IAM4", "Hàm do CDK tạo để đặt cấu hình thông báo S3, dùng policy quản lý của AWS")
                ack(c, "AwsSolutions-IAM5", "Hàm do CDK tạo để đặt cấu hình thông báo S3")
        self.queue, self.dlq, self.function = queue, dlq, fn
