"""Stack RopInference: SQS (+DLQ) → Lambda rop-inference chạy từ image ECR, và lịch đóng job kẹt (đề tài §6.8).

Mã và image ở services/inference/. Deploy hai lần: lần đầu tạo kho ECR và hàng đợi; đẩy image xong thì ghi digest vào
`inferenceImage` trong `cdk.json` rồi deploy lại để tạo hàm. Digest nằm trong repo để lần deploy sau không vô tình xóa hàm.
"""
import os
import re
import sys

from aws_cdk import (CfnOutput, Duration, RemovalPolicy, Stack, aws_cloudwatch as cw, aws_cloudwatch_actions as cwa,
                     aws_ecr as ecr, aws_events as events, aws_events_targets as targets, aws_iam as iam,
                     aws_lambda as lambda_, aws_lambda_event_sources as sources, aws_logs as logs, aws_sqs as sqs)
from constructs import Construct

from rop_infra.nag import ack

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
from services.inference.worker import MAX_RECEIVE  # noqa: E402

TIMEOUT_S = 120
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


class InferenceStack(Stack):
    def __init__(self, scope: Construct, cid: str, *, bucket_name: str, alarm_topic, image_digest=None, drift_baseline=None, mongo_db="rop_ops", **kw):
        super().__init__(scope, cid, **kw)
        if image_digest and not DIGEST.fullmatch(image_digest):
            raise ValueError(f"inferenceImage phải là digest sha256:…, không phải {image_digest!r}")
        if drift_baseline and not drift_baseline.startswith("models/"):       # role chỉ đọc được mốc ở đây
            raise ValueError(f"driftBaseline phải là key dưới models/, không phải {drift_baseline!r}")

        repo = ecr.Repository(self, "Image", repository_name="rop-inference", image_scan_on_push=True,
                              image_tag_mutability=ecr.TagMutability.IMMUTABLE,
                              removal_policy=RemovalPolicy.DESTROY, empty_on_delete=True,
                              # image có tag thì dọn tay: ECR không biết hàm đang dùng digest nào, xóa nhầm là hàm hỏng
                              lifecycle_rules=[ecr.LifecycleRule(description="xóa image không tag", tag_status=ecr.TagStatus.UNTAGGED,
                                                                 max_image_age=Duration.days(7))])
        dlq = sqs.Queue(self, "InferenceDlq", queue_name="rop-inference-dlq", retention_period=Duration.days(14),
                        encryption=sqs.QueueEncryption.SQS_MANAGED, enforce_ssl=True)
        ack(dlq, "AwsSolutions-SQS3", "Đây là DLQ của rop-inference")
        queue = sqs.Queue(self, "InferenceQueue", queue_name="rop-inference",
                          visibility_timeout=Duration.seconds(6 * TIMEOUT_S),
                          encryption=sqs.QueueEncryption.SQS_MANAGED, enforce_ssl=True,
                          dead_letter_queue=sqs.DeadLetterQueue(queue=dlq, max_receive_count=MAX_RECEIVE))
        # gửi tin và đọc số tin đang chờ (trang hạ tầng); không nhận hay xóa tin. Kiểm quyền người dùng nằm ở API
        api = iam.Role.from_role_name(self, "ApiRole", "rop-api", mutable=True)
        api.add_to_principal_policy(iam.PolicyStatement(actions=["sqs:SendMessage", "sqs:GetQueueAttributes"], resources=[queue.queue_arn]))
        api.add_to_principal_policy(iam.PolicyStatement(actions=["sqs:GetQueueAttributes"], resources=[dlq.queue_arn]))      # chỉ đếm tin hỏng

        alarm = cw.Alarm(self, "DlqNotEmpty", alarm_name="rop-inference-dlq",
                         metric=dlq.metric_approximate_number_of_messages_visible(period=Duration.minutes(5)),
                         threshold=1, evaluation_periods=1,
                         comparison_operator=cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
                         treat_missing_data=cw.TreatMissingData.NOT_BREACHING)
        alarm.add_alarm_action(cwa.SnsAction(alarm_topic))
        CfnOutput(self, "RepositoryUri", value=repo.repository_uri)
        CfnOutput(self, "QueueUrl", value=queue.queue_url)            # QUEUE_URL của API
        if image_digest:
            self.function(repo, queue, bucket_name, image_digest, alarm_topic, drift_baseline, mongo_db)

    def function(self, repo, queue, bucket_name, image_digest, alarm_topic, drift_baseline, mongo_db):
        role = iam.Role.from_role_name(self, "InferenceRole", "rop-inference", mutable=True)
        log_group = logs.LogGroup(self, "InferenceLogs", log_group_name="/aws/lambda/rop-inference",
                                  retention=logs.RetentionDays.TWO_WEEKS, removal_policy=RemovalPolicy.DESTROY)
        fn = lambda_.DockerImageFunction(
            self, "Inference", function_name="rop-inference", architecture=lambda_.Architecture.X86_64,
            code=lambda_.DockerImageCode.from_ecr(repo, tag_or_digest=image_digest), role=role,
            timeout=Duration.seconds(TIMEOUT_S), memory_size=3008, log_group=log_group,     # 3.008 MB: trần của tài khoản mới
            retry_attempts=1, max_event_age=Duration.minutes(30),       # chỉ cho lịch quét; tin SQS thử lại theo hàng đợi
            environment={"BUCKET": bucket_name, "MONGO_URI_PARAM": "/rop/inference/mongo_uri", "MONGO_DB": mongo_db,
                         "REDIS_URL_PARAM": "/rop/redis/url", "ALERT_TOPIC_ARN": alarm_topic.topic_arn,
                         **({"DRIFT_BASELINE": drift_baseline} if drift_baseline else {})})
        alarm_topic.grant_publish(role)                                 # thông báo drift
        # tối đa 3 hàm song song: tài khoản mới có thể chỉ được chạy 10 hàm cùng lúc, còn phải chừa cho ingest và API
        fn.add_event_source(sources.SqsEventSource(queue, batch_size=5, report_batch_item_failures=True, max_concurrency=3))
        events.Rule(self, "SweepStuckJobs", rule_name="rop-inference-sweep", schedule=events.Schedule.rate(Duration.hours(1)),
                    targets=[targets.LambdaFunction(fn, event=events.RuleTargetInput.from_object({"task": "sweep"}))])
