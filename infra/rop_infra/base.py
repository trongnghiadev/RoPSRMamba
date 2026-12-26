"""Stack RopBase: bucket lake, Athena workgroup, ngân sách, tự dừng EC2."""
import re

from aws_cdk import (Aws, CfnOutput, Duration, RemovalPolicy, Stack, aws_athena as athena,
                     aws_budgets as budgets, aws_events as events, aws_events_targets as targets, aws_iam as iam,
                     aws_lambda as lambda_, aws_logs as logs, aws_s3 as s3, aws_sns as sns,
                     aws_sns_subscriptions as subs)
from constructs import Construct

from rop_infra.nag import ack

# prefix ngoài models/: bản cũ (versioning) hết hạn sau 1 ngày
# Budget cho Spark trên AWS (Glue jobs) là trần tổng cho cả đề tài: một kỳ năm 12/2026–11/2027 phủ hết dự án
# (kết thúc 05/2027). Glue Data Catalog cùng tên dịch vụ nhưng nằm trong hạn mức miễn phí.
SPARK_BUDGET_START = "1796083200"  # 2026-12-01T00:00:00Z
# Tên dịch vụ trong Cost Explorer; kiểm lại bằng `aws ce get-dimension-values --dimension SERVICE` sau lần
# tính phí Glue đầu tiên (tên không khớp thì budget âm thầm ghi $0)
SPARK_SERVICE_NAMES = ["AWS Glue"]
SHORT_VERSION_PREFIXES = ["landing/", "objects/", "warehouse/", "shards/", "outputs/", "athena-results/", "code/",
                          "tmp/"]

AUTO_STOP_CODE = '''
import boto3


def handler(event, context):
    ec2 = boto3.client("ec2")
    pages = ec2.get_paginator("describe_instances").paginate(Filters=[
        {"Name": "tag:auto-stop", "Values": ["true"]},
        {"Name": "instance-state-name", "Values": ["running"]}])
    ids = [i["InstanceId"] for p in pages for r in p["Reservations"] for i in r["Instances"]]
    if ids:
        ec2.stop_instances(InstanceIds=ids)
    print({"stopped": ids})
    return {"stopped": ids}
'''


class BaseStack(Stack):
    def __init__(self, scope: Construct, cid: str, *, alert_email=None, retain_data=True,
                 monthly_usd=10, spark_usd=10, web_origin=None, **kw):
        if web_origin and not re.fullmatch(r"https://[a-z0-9.-]+", web_origin):
            raise ValueError("webOrigin phải là một nguồn https cụ thể, không có đường dẫn hay dấu *")
        super().__init__(scope, cid, **kw)
        removal = RemovalPolicy.RETAIN if retain_data else RemovalPolicy.DESTROY

        access_logs = s3.Bucket(
            self, "AccessLogs", block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED, enforce_ssl=True,
            object_ownership=s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
            lifecycle_rules=[s3.LifecycleRule(id="expire-logs", expiration=Duration.days(30))],
            removal_policy=removal, auto_delete_objects=not retain_data)
        ack(access_logs, "AwsSolutions-S1",
            "Đây là bucket nhận access log; ghi log của chính nó sẽ lặp vô hạn")

        rules = [
            s3.LifecycleRule(id="abort-multipart", abort_incomplete_multipart_upload_after=Duration.days(1)),
            s3.LifecycleRule(id="athena-results", prefix="athena-results/", expiration=Duration.days(7)),
            s3.LifecycleRule(id="glue-tmp", prefix="tmp/", expiration=Duration.days(1)),
            s3.LifecycleRule(id="colab-landing", prefix="landing/_colab/", expiration=Duration.days(30)),
            # delete marker do các rule hết hạn ở trên sinh ra (bucket có versioning)
            s3.LifecycleRule(id="delete-markers", expired_object_delete_marker=True),
            s3.LifecycleRule(id="models-old-versions", prefix="models/",
                             noncurrent_version_expiration=Duration.days(30)),
        ] + [s3.LifecycleRule(id="old-versions-" + p.strip("/").replace("_", "-"), prefix=p,
                              noncurrent_version_expiration=Duration.days(1)) for p in SHORT_VERSION_PREFIXES]
        self.bucket = s3.Bucket(
            self, "Lake", bucket_name=f"rop-lake-{Aws.ACCOUNT_ID}",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL, encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True, versioned=True, object_ownership=s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
            server_access_logs_bucket=access_logs, server_access_logs_prefix="lake/",
            lifecycle_rules=rules, removal_policy=removal, auto_delete_objects=not retain_data,
            # trang web gửi ảnh thẳng lên landing/source=upload/ bằng presigned PUT; chưa có tên miền thì không mở
            cors=[s3.CorsRule(allowed_methods=[s3.HttpMethods.PUT], allowed_origins=[web_origin], max_age=3000,
                              allowed_headers=["content-type", "x-amz-checksum-sha256", "x-amz-meta-*"])] if web_origin else None)

        # Athena: giới hạn 1 GB mỗi truy vấn, bắt buộc dùng cấu hình của workgroup
        self.workgroup_name = "rop"
        athena.CfnWorkGroup(
            self, "Athena", name=self.workgroup_name, state="ENABLED", recursive_delete_option=True,
            work_group_configuration=athena.CfnWorkGroup.WorkGroupConfigurationProperty(
                bytes_scanned_cutoff_per_query=1024 ** 3, enforce_work_group_configuration=True,
                publish_cloud_watch_metrics_enabled=True,
                engine_version=athena.CfnWorkGroup.EngineVersionProperty(
                    selected_engine_version="Athena engine version 3"),
                result_configuration=athena.CfnWorkGroup.ResultConfigurationProperty(
                    output_location=f"s3://{self.bucket.bucket_name}/athena-results/",
                    encryption_configuration=athena.CfnWorkGroup.EncryptionConfigurationProperty(
                        encryption_option="SSE_S3"))))

        # Ngân sách: cảnh báo vào SNS; email chỉ thêm khi deploy với -c alertEmail=...
        topic = sns.Topic(self, "BudgetAlerts", topic_name="rop-budget-alerts", enforce_ssl=True)
        topic.add_to_resource_policy(iam.PolicyStatement(
            principals=[iam.ServicePrincipal("budgets.amazonaws.com")], actions=["SNS:Publish"],
            resources=[topic.topic_arn], conditions={"StringEquals": {"aws:SourceAccount": Aws.ACCOUNT_ID}}))
        # cảnh báo vận hành (DLQ, drift) dùng chung topic; drift do hàm suy luận gửi bằng quyền của role
        topic.add_to_resource_policy(iam.PolicyStatement(
            principals=[iam.ServicePrincipal("cloudwatch.amazonaws.com")], actions=["SNS:Publish"],
            resources=[topic.topic_arn], conditions={"StringEquals": {"aws:SourceAccount": Aws.ACCOUNT_ID}}))
        self.topic = topic
        if alert_email:
            topic.add_subscription(subs.EmailSubscription(alert_email))
        ack(topic, "AwsSolutions-SNS2",
            "Chỉ chứa cảnh báo chi phí và vận hành, không có dữ liệu bệnh nhân; KMS thêm phí và "
                                           "phải cấp khóa cho Budgets")

        def notify(kind, pct):
            return budgets.CfnBudget.NotificationWithSubscribersProperty(
                notification=budgets.CfnBudget.NotificationProperty(
                    comparison_operator="GREATER_THAN", notification_type=kind, threshold=pct,
                    threshold_type="PERCENTAGE"),
                subscribers=[budgets.CfnBudget.SubscriberProperty(subscription_type="SNS", address=topic.topic_arn)])

        # không trừ tín dụng: gói Free trả bằng tín dụng, trừ đi thì budget luôn thấy 0 và không bao giờ cảnh báo
        gross = budgets.CfnBudget.CostTypesProperty(include_credit=False)
        budgets.CfnBudget(self, "MonthlyBudget", budget=budgets.CfnBudget.BudgetDataProperty(
            budget_name="rop-monthly", budget_type="COST", time_unit="MONTHLY", cost_types=gross,
            budget_limit=budgets.CfnBudget.SpendProperty(amount=monthly_usd, unit="USD")),
            notifications_with_subscribers=[notify("ACTUAL", 50), notify("ACTUAL", 80), notify("ACTUAL", 100),
                                            notify("FORECASTED", 100)])
        budgets.CfnBudget(self, "SparkBudget", budget=budgets.CfnBudget.BudgetDataProperty(
            budget_name="rop-glue-jobs", budget_type="COST", time_unit="ANNUALLY", cost_types=gross,
            time_period=budgets.CfnBudget.TimePeriodProperty(start=SPARK_BUDGET_START),
            cost_filters={"Service": SPARK_SERVICE_NAMES},
            budget_limit=budgets.CfnBudget.SpendProperty(amount=spark_usd, unit="USD")),
            notifications_with_subscribers=[notify("ACTUAL", 80), notify("ACTUAL", 100)])

        # Tự dừng EC2 có tag auto-stop=true lúc 00:00 giờ Việt Nam
        log_group = logs.LogGroup(self, "AutoStopLogs", log_group_name="/aws/lambda/rop-auto-stop",
                                  retention=logs.RetentionDays.TWO_WEEKS, removal_policy=RemovalPolicy.DESTROY)
        role = iam.Role(self, "AutoStopRole", assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"))
        role.add_to_policy(iam.PolicyStatement(actions=["ec2:DescribeInstances"], resources=["*"]))
        role.add_to_policy(iam.PolicyStatement(
            actions=["ec2:StopInstances"],
            resources=[f"arn:{Aws.PARTITION}:ec2:{Aws.REGION}:{Aws.ACCOUNT_ID}:instance/*"],
            conditions={"StringEquals": {"aws:ResourceTag/auto-stop": "true"}}))
        role.add_to_policy(iam.PolicyStatement(actions=["logs:CreateLogStream", "logs:PutLogEvents"],
                                               resources=[log_group.log_group_arn]))
        fn = lambda_.Function(
            self, "AutoStop", function_name="rop-auto-stop", runtime=lambda_.Runtime.PYTHON_3_14,
            handler="index.handler", code=lambda_.Code.from_inline(AUTO_STOP_CODE), role=role,
            timeout=Duration.seconds(60), memory_size=128, log_group=log_group)
        ack(fn, "AwsSolutions-L1", "Ghim Python 3.14 (đã có trên Lambda); bản mới hơn trong CDK chưa kiểm tra ở "
                                   "ap-south-1, nâng khi đã xác nhận")
        events.Rule(self, "AutoStopSchedule", schedule=events.Schedule.cron(minute="0", hour="17"),
                    targets=[targets.LambdaFunction(fn)])
        ack(role, "AwsSolutions-IAM5",
            "DescribeInstances không giới hạn theo tài nguyên được; "
                                           "StopInstances chỉ áp dụng cho máy có tag auto-stop=true")

        CfnOutput(self, "BucketName", value=self.bucket.bucket_name)
        CfnOutput(self, "BudgetTopic", value=topic.topic_arn)
        CfnOutput(self, "AthenaWorkgroup", value=self.workgroup_name)
