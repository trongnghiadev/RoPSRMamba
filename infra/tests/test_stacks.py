"""Kiểm tra template CDK trước khi deploy (không cần khóa AWS)."""
import json
import re

import aws_cdk as cdk
import pytest
from aws_cdk import aws_iam as iam
from aws_cdk.assertions import Match, Template
from cdk_nag import AwsSolutionsChecks

import app as rop_app

CTX = json.load(open("cdk.json", encoding="utf-8"))["context"]
# §9.4: không bật
FORBIDDEN = ["AWS::EC2::NatGateway", "AWS::EC2::EIP", "AWS::EC2::VPCEndpoint", "AWS::ElastiCache::",
             "AWS::EMR::Cluster", "AWS::SageMaker::", "AWS::MWAA::", "AWS::Kinesis::", "AWS::MSK::",
             "AWS::OpenSearchService::", "AWS::Redshift::", "AWS::QuickSight::", "AWS::DocDB::",
             "AWS::Glue::Crawler", "AWS::Glue::Job", "AWS::IAM::AccessKey"]
GB = 1024 ** 3


def synth(**ctx):
    # bỏ bundling (pip cho Lambda) khi test: chỉ kiểm template
    app = cdk.App(context={**CTX, "aws:cdk:bundling-stacks": [], **ctx})
    base, catalog = rop_app.build(app)
    return app, Template.from_stack(base), Template.from_stack(catalog), base, catalog


@pytest.fixture(scope="module")
def stacks():
    return synth()


def resources(t, kind=None):
    r = t.to_json()["Resources"]
    return {k: v for k, v in r.items() if kind is None or v["Type"] == kind}


def statements(t):
    for kind in ("AWS::IAM::Policy", "AWS::IAM::ManagedPolicy"):
        for v in resources(t, kind).values():
            yield from v["Properties"]["PolicyDocument"]["Statement"]
    for v in resources(t, "AWS::IAM::Role").values():
        for p in v["Properties"].get("Policies", []):
            yield from p["PolicyDocument"]["Statement"]


def as_list(x):
    return x if isinstance(x, list) else [x]


def role_statements(t):
    """{tên role: [statement]} cho các policy gắn vào role."""
    out = {}
    for v in resources(t, "AWS::IAM::Policy").values():
        role = v["Properties"]["Roles"][0]["Ref"].split("Role")[0]
        out.setdefault(role, []).extend(v["Properties"]["PolicyDocument"]["Statement"])
    return out


def actions_on(stmts, action):
    return [r for s in stmts if action in as_list(s["Action"]) for r in map(flat, as_list(s["Resource"]))]


def flat(x):
    """Đổi giá trị CloudFormation (Fn::Join, Ref…) thành chuỗi để so mẫu."""
    if isinstance(x, str):
        return x
    if isinstance(x, list):
        return "".join(flat(i) for i in x)
    if isinstance(x, dict):
        if "Fn::Join" in x:
            return x["Fn::Join"][0].join(flat(i) for i in x["Fn::Join"][1])
        if "Ref" in x:
            return "<" + x["Ref"] + ">"
        if "Fn::GetAtt" in x:
            return "<" + ".".join(x["Fn::GetAtt"]) + ">"
        if "Fn::ImportValue" in x:
            return "<import:" + x["Fn::ImportValue"] + ">"
    return json.dumps(x)


def test_region_and_tags(stacks):
    _, b, c, base, catalog = stacks
    assert base.region == catalog.region == "ap-south-1"
    for t in (b, c):
        for k, v in resources(t).items():
            tags = v.get("Properties", {}).get("Tags")
            if isinstance(tags, list):
                assert {"Key": "project", "Value": "rop-lake"} in tags, k


def test_lake_bucket(stacks):
    _, b, *_ = stacks
    b.has_resource("AWS::S3::Bucket", {
        "DeletionPolicy": "Retain",
        "Properties": Match.object_like({
            "PublicAccessBlockConfiguration": {"BlockPublicAcls": True, "BlockPublicPolicy": True,
                                               "IgnorePublicAcls": True, "RestrictPublicBuckets": True},
            "BucketEncryption": {"ServerSideEncryptionConfiguration": [
                {"ServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]},
            "VersioningConfiguration": {"Status": "Enabled"},
            "LoggingConfiguration": Match.object_like({"LogFilePrefix": "lake/"}),
        })})
    lake = [v for v in resources(b, "AWS::S3::Bucket").values() if "VersioningConfiguration" in v["Properties"]][0]
    rules = {r["Id"]: r for r in lake["Properties"]["LifecycleConfiguration"]["Rules"]}
    assert rules["athena-results"]["ExpirationInDays"] == 7 and rules["athena-results"]["Prefix"] == "athena-results/"
    assert rules["abort-multipart"]["AbortIncompleteMultipartUpload"]["DaysAfterInitiation"] == 1
    assert rules["colab-landing"]["ExpirationInDays"] == 30
    assert rules["models-old-versions"]["NoncurrentVersionExpiration"]["NoncurrentDays"] == 30
    assert rules["delete-markers"]["ExpiredObjectDeleteMarker"] is True
    short = {r["Prefix"] for r in rules.values() if r.get("NoncurrentVersionExpiration", {}).get("NoncurrentDays") == 1}
    assert short == {"landing/", "objects/", "warehouse/", "shards/", "outputs/", "athena-results/", "code/", "tmp/"}
    assert rules["glue-tmp"]["ExpirationInDays"] == 1 and rules["glue-tmp"]["Prefix"] == "tmp/"
    # mọi bucket đều từ chối kết nối không TLS
    for v in resources(b, "AWS::S3::BucketPolicy").values():
        st = v["Properties"]["PolicyDocument"]["Statement"]
        assert any(s["Effect"] == "Deny" and s.get("Condition", {}).get("Bool", {}).get("aws:SecureTransport") == "false"
                   for s in st)
    # không còn ACL lỗi thời
    assert all("AccessControl" not in v["Properties"] for v in resources(b, "AWS::S3::Bucket").values())


def test_destroy_only_when_asked(stacks):
    _, b0, *_ = stacks
    assert not [v for v in resources(b0).values() if v["Type"] == "Custom::S3AutoDeleteObjects"]
    _, b, *_ = synth(retainData="false")
    assert {v["DeletionPolicy"] for v in resources(b, "AWS::S3::Bucket").values()} == {"Delete"}
    # bucket có versioning phải được dọn object trước khi xóa
    assert len([v for v in resources(b).values() if v["Type"] == "Custom::S3AutoDeleteObjects"]) == 2


def test_budgets(stacks):
    _, b, *_ = stacks
    bud = {v["Properties"]["Budget"]["BudgetName"]: v["Properties"] for v in resources(b, "AWS::Budgets::Budget").values()}
    m = bud["rop-monthly"]
    assert m["Budget"]["TimeUnit"] == "MONTHLY" and m["Budget"]["BudgetLimit"] == {"Amount": 10, "Unit": "USD"}
    got = sorted((n["Notification"]["NotificationType"], n["Notification"]["Threshold"]) for n in m["NotificationsWithSubscribers"])
    assert got == [("ACTUAL", 50), ("ACTUAL", 80), ("ACTUAL", 100), ("FORECASTED", 100)]
    e = bud["rop-glue-jobs"]["Budget"]
    assert e["BudgetLimit"]["Amount"] == 10 and e["CostFilters"] == {"Service": ["AWS Glue"]}
    # một kỳ duy nhất phủ hết dự án (12/2026–11/2027), không bị đặt lại giữa chừng
    assert e["TimeUnit"] == "ANNUALLY" and e["TimePeriod"]["Start"] == "1796083200"
    # gói Free trả bằng tín dụng: budget trừ tín dụng thì luôn thấy 0
    assert len(bud) == 2 and all(p["Budget"]["CostTypes"] == {"IncludeCredit": False} for p in bud.values())
    for p in bud.values():
        assert {s["SubscriptionType"] for n in p["NotificationsWithSubscribers"] for s in n["Subscribers"]} == {"SNS"}
    pol = list(resources(b, "AWS::SNS::TopicPolicy").values())[0]["Properties"]["PolicyDocument"]["Statement"]
    pub = [s for s in pol if s["Effect"] == "Allow" and s.get("Principal", {}).get("Service") == "budgets.amazonaws.com"]
    assert len(pub) == 1 and "aws:SourceAccount" in pub[0]["Condition"]["StringEquals"]


def test_alert_email_only_from_context(stacks):
    _, b, *_ = stacks
    assert resources(b, "AWS::SNS::Subscription") == {}
    _, b2, *_ = synth(alertEmail="nguoi-nhan@example.org")
    subs = list(resources(b2, "AWS::SNS::Subscription").values())
    assert len(subs) == 1 and subs[0]["Properties"]["Protocol"] == "email"


def test_athena_limit(stacks):
    _, b, *_ = stacks
    b.has_resource_properties("AWS::Athena::WorkGroup", {"Name": "rop", "WorkGroupConfiguration": Match.object_like({
        "BytesScannedCutoffPerQuery": GB, "EnforceWorkGroupConfiguration": True})})
    wg = list(resources(b, "AWS::Athena::WorkGroup").values())[0]["Properties"]["WorkGroupConfiguration"]
    rc = wg["ResultConfiguration"]
    assert flat(rc["OutputLocation"]).endswith("/athena-results/")
    assert rc["EncryptionConfiguration"] == {"EncryptionOption": "SSE_S3"}


def test_auto_stop(stacks):
    _, b, *_ = stacks
    b.has_resource_properties("AWS::Events::Rule", {"ScheduleExpression": "cron(0 17 * * ? *)"})
    st = list(statements(b))
    stop = [s for s in st if s["Action"] == "ec2:StopInstances"][0]
    assert stop["Condition"] == {"StringEquals": {"aws:ResourceTag/auto-stop": "true"}}
    b.has_resource_properties("AWS::Logs::LogGroup", {"RetentionInDays": 14})
    b.has_resource_properties("AWS::Lambda::Function", {"Runtime": "python3.14", "Handler": "index.handler"})
    # Access Analyzer bị chính sách tổ chức chặn: không được có trong template
    assert resources(b, "AWS::AccessAnalyzer::Analyzer") == {}


def test_glue_databases(stacks):
    _, _, c, *_ = stacks
    dbs = {v["Properties"]["DatabaseInput"]["Name"]: flat(v["Properties"]["DatabaseInput"]["LocationUri"])
           for v in resources(c, "AWS::Glue::Database").values()}
    assert sorted(dbs) == ["bronze", "dq", "gold", "ml", "ops", "silver"]
    assert all(loc.endswith(f"/warehouse/{n}.db/") for n, loc in dbs.items())


LAKE = r"<import:RopBase:ExportsOutputFnGetAttLake[0-9A-F]+Arn[0-9A-F]+>"
ACC = r"arn:<AWS::Partition>:{svc}:<AWS::Region>:<AWS::AccountId>:"
# mọi tài nguyên có dấu * phải khớp trọn một mẫu dưới đây, kèm đúng nhóm action được phép
WILD = [
    (re.compile(rf"^{LAKE}/(landing|objects|warehouse|shards|outputs|models|athena-results|code|tmp)/[a-z0-9=_/.-]*\*$"),
     {"s3:GetObject", "s3:PutObject", "s3:AbortMultipartUpload", "s3:DeleteObject"}),
    (re.compile("^" + ACC.format(svc="ssm") + r"parameter/rop/[a-z]+/\*$"), {"ssm:GetParameter", "ssm:GetParameters"}),
    (re.compile("^" + ACC.format(svc="logs") + r"log-group:(/aws/lambda/rop-[a-z]+|/aws-glue/)\*$"),
     {"logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"}),
    (re.compile("^" + ACC.format(svc="glue") + r"table/(bronze|silver|gold|ml|ops|dq)/\*$"),
     {a for a in __import__("rop_infra.catalog", fromlist=["x"]).GLUE_READ + __import__("rop_infra.catalog", fromlist=["x"]).GLUE_WRITE}),
    (re.compile("^" + ACC.format(svc="ec2") + r"instance/\*$"), {"ec2:StopInstances"}),
    (re.compile(r"^\*$"), {"ec2:DescribeInstances", "cloudwatch:PutMetricData"}),
]


def test_wildcard_patterns_are_anchored():
    """Mẫu phải từ chối bucket khác, vùng/tài khoản bất kỳ và * ở giữa."""
    lake = "<import:RopBase:ExportsOutputFnGetAttLake5F1B88EAArn65E67816>"
    bad = ["arn:aws:s3:::*/landing/*", "arn:aws:s3:::other/models/*", lake + "/*", lake + "/landing/*/x",
           "arn:aws:glue:*:*:table/gold/*", "x" + lake + "/landing/*"]
    for r in bad:
        assert not any(p.search(r) for p, _ in WILD), r
    assert any(p.search(lake + "/landing/source=upload/*") for p, _ in WILD)


def test_iam_least_privilege(stacks):
    _, b, c, *_ = stacks
    for t in (b, c):
        for s in statements(t):
            assert s["Effect"] == "Allow"
            acts = set(as_list(s["Action"]))
            assert all("*" not in a for a in acts), acts
            for r in map(flat, as_list(s["Resource"])):
                if "*" in r:
                    ok = [allowed for p, allowed in WILD if p.search(r)]
                    assert ok and acts <= ok[0], (r, acts)
                    if r == "*":
                        assert len(acts) == 1, acts
                        if acts == {"cloudwatch:PutMetricData"}:
                            assert s["Condition"] == {"StringEquals": {"cloudwatch:namespace": "Glue"}}


def test_roles_only_reach_their_prefixes(stacks):
    _, _, c, *_ = stacks
    rs = role_statements(c)

    def under(stmts, action):
        return sorted(r.split("/", 1)[1] for r in actions_on(stmts, action))

    assert {k: under(v, "s3:PutObject") for k, v in rs.items()} == {
        "Api": ["athena-results/*", "landing/source=upload/*"],
        "Inference": ["outputs/*"],
        "Ingest": ["objects/bronze/*", "objects/thumbs/*"],
        "Spark": ["objects/silver/*", "shards/*", "tmp/*", "warehouse/*"],
    }
    # landing/ bất biến: chỉ đọc; chỉ Spark được xóa, và chỉ ở vùng nó ghi
    assert {k: under(v, "s3:DeleteObject") for k, v in rs.items() if under(v, "s3:DeleteObject")} == {
        "Spark": ["objects/silver/*", "shards/*", "tmp/*", "warehouse/*"]}
    assert under(rs["Ingest"], "s3:GetObject") == ["landing/*"]
    assert {"objects/silver/*", "objects/thumbs/*", "outputs/*"} <= set(under(rs["Api"], "s3:GetObject"))      # mọi thứ API ký đường dẫn
    # Athena cần GetBucketLocation trên bucket kết quả
    assert [re.fullmatch(LAKE, r) is not None for r in actions_on(rs["Api"], "s3:GetBucketLocation")] == [True]
    # Glue: chỉ Spark ghi; API chỉ đọc gold
    writers = [k for k, v in rs.items() if actions_on(v, "glue:CreateTable")]
    assert writers == ["Spark"]
    assert any(r.endswith(":database/default") for r in actions_on(rs["Spark"], "glue:GetDatabase"))
    assert not any("default" in r for r in actions_on(rs["Spark"], "glue:CreateTable"))
    assert "shards/*" in under(rs["Spark"], "s3:GetObject")
    assert all("/gold" in r or r.endswith(":catalog") for r in actions_on(rs["Api"], "glue:GetTable"))


def test_spark_trust_is_scoped(stacks):
    _, _, c, *_ = stacks
    spark = [v for k, v in resources(c, "AWS::IAM::Role").items() if k.startswith("SparkRole")][0]
    st = spark["Properties"]["AssumeRolePolicyDocument"]["Statement"][0]
    assert st["Principal"] == {"Service": "glue.amazonaws.com"}
    assert "aws:SourceAccount" in st["Condition"]["StringEquals"]


def test_colab_user_without_keys(stacks):
    _, _, c, *_ = stacks
    assert len(resources(c, "AWS::IAM::User")) == 1
    assert resources(c, "AWS::IAM::AccessKey") == {}


def test_nothing_forbidden(stacks, ingest):
    _, b, c, *_ = stacks
    for t in (b, c, ingest):
        for v in resources(t).values():
            assert not any(v["Type"].startswith(f) for f in FORBIDDEN), v["Type"]


def test_nag_clean():
    """cdk-nag 3 chạy như validation plugin: còn vi phạm chưa ghi lý do thì synth ném lỗi."""
    app, *_ = synth()
    app.synth()


def test_nag_actually_runs():
    """Đối chứng: role có quyền * không ghi ngoại lệ phải bị cdk-nag báo lỗi."""
    app = cdk.App()
    st = cdk.Stack(app, "Probe", env=cdk.Environment(region="ap-south-1"))
    r = iam.Role(st, "Wild", assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"))
    r.add_to_policy(iam.PolicyStatement(actions=["s3:GetObject"], resources=["*"]))
    cdk.Validations.of(app).add_plugins(AwsSolutionsChecks(app))
    with pytest.raises(RuntimeError, match="AwsSolutions-IAM5"):
        app.synth()


# ---------- RopIngest ----------

@pytest.fixture(scope="module")
def ingest():
    app, *_ = synth()
    return Template.from_stack(app.node.find_child("RopIngest"))


def test_ingest_queue_and_dlq(ingest):
    qs = {v["Properties"]["QueueName"]: v["Properties"] for v in resources(ingest, "AWS::SQS::Queue").values()}
    main, dlq = qs["rop-ingest"], qs["rop-ingest-dlq"]
    assert main["RedrivePolicy"]["maxReceiveCount"] == 3
    assert main["VisibilityTimeout"] >= 6 * 60                      # ≥ 6 lần timeout của hàm
    assert main["SqsManagedSseEnabled"] and dlq["SqsManagedSseEnabled"]
    assert dlq["MessageRetentionPeriod"] == 14 * 24 * 3600
    # chỉ nhận qua TLS
    denies = [s for v in resources(ingest, "AWS::SQS::QueuePolicy").values()
              for s in v["Properties"]["PolicyDocument"]["Statement"] if s["Effect"] == "Deny"]
    assert denies and all(s["Condition"]["Bool"]["aws:SecureTransport"] == "false" for s in denies)


def test_ingest_function(ingest):
    fn = next(v["Properties"] for v in resources(ingest, "AWS::Lambda::Function").values()
              if v["Properties"].get("FunctionName") == "rop-ingest")
    assert fn["Runtime"] == "python3.12" and fn["Handler"] == "services.ingest.handler.lambda_handler"
    assert fn["Timeout"] == 60 and fn["Environment"]["Variables"]["MONGO_URI_PARAM"] == "/rop/ingest/mongo_uri"
    assert "rop-ingest" in flat(fn["Role"])                          # dùng role của RopCatalog, không tạo role mới
    esm = next(iter(resources(ingest, "AWS::Lambda::EventSourceMapping").values()))["Properties"]
    assert esm["FunctionResponseTypes"] == ["ReportBatchItemFailures"]
    assert esm["BatchSize"] == 10 and esm["ScalingConfig"]["MaximumConcurrency"] == 5
    assert not [k for k, v in resources(ingest, "AWS::IAM::Role").items()
                if "rop-ingest" in json.dumps(v)]                      # role ingest không bị tạo lại ở đây


def test_ingest_notification_only_landing(ingest):
    n = next(iter(resources(ingest, "Custom::S3BucketNotifications").values()))["Properties"]
    qc = n["NotificationConfiguration"]["QueueConfigurations"]
    assert len(qc) == 1 and qc[0]["Events"] == ["s3:ObjectCreated:*"]
    rules = qc[0]["Filter"]["Key"]["FilterRules"]
    assert rules == [{"Name": "prefix", "Value": "landing/source%3D"}]          # "=" phải mã hóa, nếu không S3 không khớp ảnh nào
    assert n["Managed"] is False                                       # bucket nhập vào: giữ cấu hình thông báo khác


def test_ingest_dlq_alarm(ingest):
    al = next(iter(resources(ingest, "AWS::CloudWatch::Alarm").values()))["Properties"]
    assert al["Threshold"] == 1 and al["AlarmActions"]


def test_ingest_role_grants_stay_in_ingest_stack(ingest):
    """Quyền đọc hàng đợi gắn vào role rop-ingest bằng policy trong RopIngest, chỉ trên đúng hàng đợi."""
    pols = [v["Properties"] for v in resources(ingest, "AWS::IAM::Policy").values()
            if v["Properties"]["Roles"] == ["rop-ingest"]]
    acts = {a for p in pols for s in p["PolicyDocument"]["Statement"] for a in as_list(s["Action"])}
    assert "sqs:ReceiveMessage" in acts and "sqs:DeleteMessage" in acts
    assert all("*" not in flat(r) for p in pols for s in p["PolicyDocument"]["Statement"] for r in as_list(s["Resource"]))


def test_ingest_queue_accepts_only_lake_bucket(ingest):
    allows = [s for v in resources(ingest, "AWS::SQS::QueuePolicy").values()
              for s in v["Properties"]["PolicyDocument"]["Statement"] if s["Effect"] == "Allow"]
    s3s = [s for s in allows if isinstance(s.get("Principal"), dict) and s["Principal"].get("Service") == "s3.amazonaws.com"]
    assert len(s3s) == 1 and "aws:SourceArn" in s3s[0]["Condition"]["ArnLike"]


def test_alarm_topic_allows_cloudwatch(stacks, ingest):
    _, b, *_ = stacks
    pol = [s for v in resources(b, "AWS::SNS::TopicPolicy").values()
           for s in v["Properties"]["PolicyDocument"]["Statement"]]
    cw_ = [s for s in pol if isinstance(s.get("Principal"), dict) and s["Principal"].get("Service") == "cloudwatch.amazonaws.com"]
    assert cw_ and cw_[0]["Condition"]["StringEquals"]["aws:SourceAccount"]
    al = next(iter(resources(ingest, "AWS::CloudWatch::Alarm").values()))["Properties"]
    assert "BudgetAlerts" in flat(al["AlarmActions"][0])


# ---------- RopPipeline ----------

INSTANCE = "i-0123456789abcdef0"


@pytest.fixture(scope="module")
def pipeline():
    app = cdk.App(context={**CTX, "aws:cdk:bundling-stacks": [], "sparkInstanceId": INSTANCE})
    rop_app.build(app)
    t = Template.from_stack(app.node.find_child("RopPipeline"))
    sm = list(resources(t, "AWS::StepFunctions::StateMachine").values())[0]["Properties"]
    return app, t, sm, json.loads(flat(sm["DefinitionString"]))


def step_names(state):
    """Tên bước (spark/pipeline/step.py <bước>) trong một state, theo thứ tự nhánh."""
    s = json.dumps(state)
    return re.findall(r"step\.py (\w+) --run-id", s)


def test_pipeline_only_with_instance(stacks):
    app, *_ = stacks
    assert app.node.try_find_child("RopPipeline") is None


def test_pipeline_order_matches_steps(pipeline):
    from spark.pipeline.steps import STAGES
    *_, d = pipeline
    states, name, seen = d["States"], d["StartAt"], []
    while name:
        seen.append(name)
        name = states[name].get("Next")
    assert seen[0] == "StartInstance" and seen[-2:] == ["StopInstance", "Done"]
    assert [step_names(states[n]) for n in seen[1:-2]] == [[s] for st in STAGES for s in st]   # một máy: lần lượt
    assert "--engine ec2" in json.dumps(states["j8"])
    assert states["j8"]["Parameters"] == {"attempt.$": "$$.State.RetryCount"}
    assert "--attempt {}" in json.dumps(states["j8"]) and "States.MathAdd($.attempt, 1)" in json.dumps(states["j8"])
    assert "docker rm -f rop-j8" in json.dumps(states["j8"])


def test_pipeline_retry_and_stop_on_error(pipeline):
    from spark.pipeline.steps import STEPS
    *_, d = pipeline
    states = d["States"]
    wraps = {n: s for n, s in states.items() if n in STEPS}
    assert set(wraps) == set(STEPS)
    for n, s in wraps.items():
        retry = [r for r in s.get("Retry", []) if "StepFailed" in r["ErrorEquals"]]
        assert bool(retry) == STEPS[n].retry, n
        assert not any("StepStopped" in r["ErrorEquals"] for r in s.get("Retry", [])), n
        inner = s["Branches"][0]["States"]
        assert inner[f"{n}-Stopped"]["Error"] == "StepStopped" and inner[f"{n}-Error"]["Error"] == "StepFailed"
        assert any(c.get("NumericEquals") == 3 and c["Next"] == f"{n}-Stopped" for c in inner[f"{n}-Done?"]["Choices"])
    for n in ["StartInstance"] + list(STEPS):
        assert [c["Next"] for c in states[n]["Catch"]] == ["StopInstanceAfterError"], n
    assert states["StopInstanceAfterError"]["Next"] == "Failed" and states["Failed"]["Type"] == "Fail"


def test_pipeline_iam_only_that_instance(pipeline):
    _, t, *_ = pipeline
    inst = f"arn:<AWS::Partition>:ec2:ap-south-1:<AWS::AccountId>:instance/{INSTANCE}"
    doc = "arn:<AWS::Partition>:ssm:ap-south-1::document/AWS-RunShellScript"
    for s in statements(t):
        acts, res = set(as_list(s["Action"])), sorted(map(flat, as_list(s["Resource"])))
        assert s["Effect"] == "Allow"
        if acts & {"ec2:startInstances", "ec2:stopInstances"}:
            assert res == [inst], res
        elif acts == {"ssm:sendCommand"}:
            assert res == sorted([inst, doc]), res
        else:
            assert res == ["*"] and (acts == {"ssm:GetCommandInvocation"} or all(a.split(":")[0] in ("logs", "xray") for a in acts)), acts


def test_pipeline_logs_and_tracing(pipeline):
    _, t, sm, _ = pipeline
    assert sm["StateMachineName"] == "build_data_version"
    assert sm["LoggingConfiguration"]["Level"] == "ALL" and sm["TracingConfiguration"]["Enabled"] is True
    lg = list(resources(t, "AWS::Logs::LogGroup").values())[0]
    assert lg["Properties"]["RetentionInDays"] == 14
    for v in resources(t).values():
        assert not any(v["Type"].startswith(f) for f in FORBIDDEN), v["Type"]


def test_pipeline_nag_clean(pipeline):
    app, *_ = pipeline
    app.synth()


# ---------- RopInference ----------

DIGEST = "sha256:" + "a" * 64


def inference_app(**ctx):
    app, *_ = synth(**ctx)
    return app, Template.from_stack(app.node.find_child("RopInference"))


@pytest.fixture(scope="module")
def inference():
    return inference_app(inferenceImage=DIGEST)


@pytest.mark.parametrize("ctx, want", [({}, "rop_ops"), ({"mongoDb": "rop_replay"}, "rop_replay")])
def test_only_the_two_pipeline_functions_follow_the_database_choice(ctx, want):
    app, *_ = synth(inferenceImage=DIGEST, **ctx)
    got = {}
    for stack in ("RopIngest", "RopInference", "RopServe"):
        for v in resources(Template.from_stack(app.node.find_child(stack)), "AWS::Lambda::Function").values():
            db = v["Properties"].get("Environment", {}).get("Variables", {}).get("MONGO_DB")
            if db:
                got[v["Properties"]["FunctionName"]] = db
    assert got.pop("rop-ingest") == got.pop("rop-inference") == want
    assert set(got.values()) <= {"rop_ops"}                          # trang web không đi theo


def test_unknown_database_is_rejected():
    with pytest.raises(ValueError, match="mongoDb"):
        synth(mongoDb="rop_opps")


def test_inference_first_deploy_has_no_function():
    """Lần deploy đầu chưa có image trong ECR: chỉ có kho và hàng đợi."""
    _, t = inference_app(inferenceImage=None)          # cdk.json có thể đã ghi digest
    assert len(resources(t, "AWS::ECR::Repository")) == 1 and len(resources(t, "AWS::SQS::Queue")) == 2
    for kind in ("AWS::Lambda::Function", "AWS::Lambda::EventSourceMapping", "AWS::Events::Rule"):
        assert resources(t, kind) == {}


@pytest.mark.parametrize("bad", ["latest", "0.1", "sha256:abc", DIGEST.upper()])
def test_inference_image_must_be_a_digest(bad):
    with pytest.raises(ValueError, match="inferenceImage"):
        inference_app(inferenceImage=bad)


def test_inference_queue_matches_the_worker(inference):
    from services.inference import worker
    qs = {v["Properties"]["QueueName"]: v["Properties"] for v in resources(inference[1], "AWS::SQS::Queue").values()}
    main, dlq = qs["rop-inference"], qs["rop-inference-dlq"]
    fn = next(iter(resources(inference[1], "AWS::Lambda::Function").values()))["Properties"]
    assert main["RedrivePolicy"]["maxReceiveCount"] == worker.MAX_RECEIVE
    assert main["VisibilityTimeout"] >= 6 * fn["Timeout"]
    # job chỉ bị coi là kẹt sau khi hết mọi lần giao
    assert worker.MAX_RECEIVE * main["VisibilityTimeout"] < worker.STALE.total_seconds()
    assert main["SqsManagedSseEnabled"] and dlq["SqsManagedSseEnabled"] and dlq["MessageRetentionPeriod"] == 14 * 24 * 3600
    denies = [s for v in resources(inference[1], "AWS::SQS::QueuePolicy").values()
              for s in v["Properties"]["PolicyDocument"]["Statement"]]
    assert len(denies) == 2 and all(s["Effect"] == "Deny" and s["Condition"]["Bool"]["aws:SecureTransport"] == "false" for s in denies)


def test_inference_function(inference):
    fns = list(resources(inference[1], "AWS::Lambda::Function").values())
    assert len(fns) == 1
    fn = fns[0]["Properties"]
    assert fn["PackageType"] == "Image" and flat(fn["Code"]["ImageUri"]).endswith("@" + DIGEST)
    assert fn["Timeout"] == 120 and fn["Architectures"] == ["x86_64"]
    cfg = next(iter(resources(inference[1], "AWS::Lambda::EventInvokeConfig").values()))["Properties"]
    assert (cfg["MaximumRetryAttempts"], cfg["MaximumEventAgeInSeconds"]) == (1, 1800)
    assert fn["MemorySize"] == 3008 and "rop-inference" in flat(fn["Role"])
    env = fn["Environment"]["Variables"]
    assert set(env) == {"BUCKET", "MONGO_URI_PARAM", "MONGO_DB", "REDIS_URL_PARAM", "ALERT_TOPIC_ARN"} and "BudgetAlerts" in flat(env["ALERT_TOPIC_ARN"])
    src = "".join(open(f"../services/inference/{f}.py", encoding="utf-8").read() for f in ("worker", "handler"))
    assert set(re.findall(r'environ\["(\w+)"\]', src)) - {"LAKE_DIR"} <= set(env)         # biến bắt buộc của mã
    # tên tham số phải nằm trong vùng role đọc được
    assert env["MONGO_URI_PARAM"].startswith("/rop/inference/") and env["REDIS_URL_PARAM"].startswith("/rop/redis/")
    esm = next(iter(resources(inference[1], "AWS::Lambda::EventSourceMapping").values()))["Properties"]
    assert esm["FunctionResponseTypes"] == ["ReportBatchItemFailures"]
    assert esm["BatchSize"] == 5 and esm["ScalingConfig"]["MaximumConcurrency"] == 3


def test_inference_drift_baseline():
    _, t = inference_app(inferenceImage=DIGEST, driftBaseline="models/drift/baseline.json")
    fn = next(iter(resources(t, "AWS::Lambda::Function").values()))["Properties"]
    assert fn["Environment"]["Variables"]["DRIFT_BASELINE"] == "models/drift/baseline.json"
    with pytest.raises(ValueError, match="driftBaseline"):
        inference_app(inferenceImage=DIGEST, driftBaseline="work/e14/baseline.json")


def test_inference_sweep_schedule(inference):
    r = next(iter(resources(inference[1], "AWS::Events::Rule").values()))["Properties"]
    assert r["ScheduleExpression"] == "rate(1 hour)" and r["State"] == "ENABLED"
    assert json.loads(r["Targets"][0]["Input"]) == {"task": "sweep"}
    p = [v["Properties"] for v in resources(inference[1], "AWS::Lambda::Permission").values()]
    assert [x["Principal"] for x in p] == ["events.amazonaws.com"] and p[0]["SourceArn"]


def test_inference_grants(inference):
    """API chỉ được gửi tin và đếm tin; hàm chỉ đọc hàng đợi chính và gửi vào topic cảnh báo. Không tạo role mới, không có dấu *."""
    acts, dead = {}, []
    for v in resources(inference[1], "AWS::IAM::Policy").values():
        for s in v["Properties"]["PolicyDocument"]["Statement"]:
            for a in as_list(s["Action"]):
                acts.setdefault(v["Properties"]["Roles"][0], set()).add(a)
            if "InferenceDlq" in flat(s["Resource"]):                      # DLQ: API chỉ đếm tin, không ai khác được đụng tới
                dead.append((v["Properties"]["Roles"][0], s["Action"], len(as_list(s["Resource"]))))
                continue
            want = "BudgetAlerts" if s["Action"] == "sns:Publish" else "InferenceQueue"
            assert all(want in flat(r) and "*" not in flat(r) for r in as_list(s["Resource"]))
    assert acts["rop-api"] == {"sqs:SendMessage", "sqs:GetQueueAttributes"}
    assert dead == [("rop-api", "sqs:GetQueueAttributes", 1)]
    assert {"sqs:ReceiveMessage", "sqs:DeleteMessage"} <= acts["rop-inference"] and "sqs:SendMessage" not in acts["rop-inference"] and "sns:Publish" in acts["rop-inference"]
    assert set(acts) == {"rop-api", "rop-inference"} and resources(inference[1], "AWS::IAM::Role") == {}


def test_inference_repository(inference):
    r = next(iter(resources(inference[1], "AWS::ECR::Repository").values()))["Properties"]
    assert r["ImageTagMutability"] == "IMMUTABLE" and r["ImageScanningConfiguration"] == {"ScanOnPush": True}
    rules = json.loads(r["LifecyclePolicy"]["LifecyclePolicyText"])["rules"]
    assert [x["selection"]["tagStatus"] for x in rules] == ["untagged"]        # không được tự xóa image hàm đang dùng
    pull = [s for s in r["RepositoryPolicyText"]["Statement"] if s["Principal"] == {"Service": "lambda.amazonaws.com"}]
    assert pull and "ecr:BatchGetImage" in pull[0]["Action"]


def test_inference_alarm_and_nag(inference):
    app, t = inference
    al = next(iter(resources(t, "AWS::CloudWatch::Alarm").values()))["Properties"]
    assert al["Threshold"] == 1 and "BudgetAlerts" in flat(al["AlarmActions"][0])
    assert not [v["Type"] for v in resources(t).values() if any(v["Type"].startswith(f) for f in FORBIDDEN)]
    app.synth()


def lake_cors(**ctx):
    lake = [v for v in resources(synth(**ctx)[1], "AWS::S3::Bucket").values() if "VersioningConfiguration" in v["Properties"]][0]
    return lake["Properties"].get("CorsConfiguration")


def test_browser_upload_only_from_the_given_site():
    assert lake_cors() is None
    rule, = lake_cors(webOrigin="https://rop.example.com")["CorsRules"]
    assert (rule["AllowedMethods"], rule["AllowedOrigins"]) == (["PUT"], ["https://rop.example.com"]) and "*" not in rule["AllowedHeaders"]
    for bad in ("*", "http://rop.example.com", "https://*", "https://rop.example.com/"):
        with pytest.raises(ValueError):
            lake_cors(webOrigin=bad)


# ---------- RopServe ----------

def serve_app(front):
    app, *_ = synth(cloudFront=front)
    return app, Template.from_stack(app.node.find_child("RopServe"))


@pytest.fixture(scope="module")
def cdn():
    """Có CloudFront, đúng đề tài."""
    return serve_app("true")


@pytest.fixture(scope="module")
def gateway():
    """API Gateway phục vụ luôn trang web."""
    return serve_app("false")


@pytest.fixture(scope="module", params=["cdn", "gateway"])
def serve(request):
    return request.getfixturevalue(request.param)


def one(t, kind):
    return next(iter(resources(t, kind).values()))["Properties"]


def test_serve_only_the_sign_in_route_takes_a_cognito_token(serve):
    """Route đổi token phải có JWT authorizer. Mọi route còn lại dùng token của API, API tự kiểm."""
    t = serve[1]
    routes = {v["Properties"]["RouteKey"]: v["Properties"] for v in resources(t, "AWS::ApiGatewayV2::Route").values()}
    site = {k for k in routes if not k.split()[1].startswith("/api/")}
    assert set(routes) - site == {"POST /api/auth/token", "ANY /api/{proxy+}"}
    assert site == ({"GET /", "GET /{proxy+}"} if "AWS::CloudFront::Distribution" not in {v["Type"] for v in resources(t).values()} else set())
    assert routes["POST /api/auth/token"]["AuthorizationType"] == "JWT" and routes["ANY /api/{proxy+}"].get("AuthorizationType", "NONE") == "NONE"
    jwt = one(t, "AWS::ApiGatewayV2::Authorizer")
    client, = resources(t, "AWS::Cognito::UserPoolClient")
    pool, = resources(t, "AWS::Cognito::UserPool")
    assert jwt["JwtConfiguration"]["Audience"] == [{"Ref": client}] and pool in flat(jwt["JwtConfiguration"]["Issuer"]) and jwt["IdentitySource"] == ["$request.header.Authorization"]


def test_serve_users_are_created_by_an_admin(serve):
    t = serve[1]
    pool, client = one(t, "AWS::Cognito::UserPool"), one(t, "AWS::Cognito::UserPoolClient")
    assert pool["AdminCreateUserConfig"]["AllowAdminCreateUserOnly"] is True and pool["UserPoolTier"] == "LITE" and "SmsConfiguration" not in pool
    assert client["AllowedOAuthFlows"] == ["code"] and client["AllowedOAuthScopes"] == ["openid"] and client["GenerateSecret"] is False
    # chỉ còn đường qua trang của Cognito: không API nào nhận thẳng mật khẩu
    assert client["ExplicitAuthFlows"] == ["ALLOW_REFRESH_TOKEN_AUTH"]          # thiếu thuộc tính này thì Cognito tự bật SRP
    assert all(flat(u).startswith("https://") and flat(u).endswith("/sign-in/") for u in client["CallbackURLs"] + client["LogoutURLs"])


def test_serve_site_is_private_and_api_is_never_cached(cdn):
    t = cdn[1]
    site = one(t, "AWS::S3::Bucket")
    assert set(site["PublicAccessBlockConfiguration"].values()) == {True} and "WebsiteConfiguration" not in site
    conf = one(t, "AWS::CloudFront::Distribution")["DistributionConfig"]
    assert "CustomErrorResponses" not in conf                     # sẽ thay cả lỗi JSON của API
    api, = conf["CacheBehaviors"]
    assert api["PathPattern"] == "/api/*" and api["CachePolicyId"] == "4135ea2d-6df8-44a3-9df3-4b5a84be39ad"            # CachingDisabled
    assert api["OriginRequestPolicyId"] == "b689b0a8-53d0-40ab-baf2-68738e2966ac"                                      # AllViewerExceptHostHeader
    assert {conf["DefaultCacheBehavior"]["ViewerProtocolPolicy"], api["ViewerProtocolPolicy"]} == {"redirect-to-https", "https-only"}
    reads = [s for v in resources(t, "AWS::S3::BucketPolicy").values() for s in v["Properties"]["PolicyDocument"]["Statement"] if s["Effect"] == "Allow"]
    assert [(s["Action"], s["Principal"]) for s in reads] == [("s3:GetObject", {"Service": "cloudfront.amazonaws.com"})] and "AWS:SourceArn" in flat(list(reads[0]["Condition"]["StringEquals"]))


def function(t, name):
    return next(v["Properties"] for v in resources(t, "AWS::Lambda::Function").values() if v["Properties"].get("FunctionName") == name)


def test_serve_both_ways_send_the_same_security_headers(cdn, gateway):
    sent = flat(function(gateway[1], "rop-site")["Environment"]["Variables"]["HEADERS"])
    conf = one(cdn[1], "AWS::CloudFront::ResponseHeadersPolicy")["ResponseHeadersPolicyConfig"]["SecurityHeadersConfig"]
    same = {"content-security-policy": flat(conf["ContentSecurityPolicy"]["ContentSecurityPolicy"]), "x-content-type-options": "nosniff",
            "x-frame-options": conf["FrameOptions"]["FrameOption"], "referrer-policy": conf["ReferrerPolicy"]["ReferrerPolicy"],
            "strict-transport-security": f"max-age={conf['StrictTransportSecurity']['AccessControlMaxAgeSec']}"}
    assert "ContentTypeOptions" in conf and len(conf) == len(same) and same["x-frame-options"] == "DENY"
    assert sent == "{" + ",".join(f'"{k}":"{v}"' for k, v in same.items()) + "}"


def test_serve_gateway_mode_needs_no_cloudfront(gateway):
    """Hàm trả tệp chỉ ghi được log của mình; không có bucket web, không có CloudFront."""
    t = gateway[1]
    assert not [v["Type"] for v in resources(t).values() if v["Type"].startswith(("AWS::CloudFront::", "AWS::S3::"))]
    role, = resources(t, "AWS::IAM::Role")
    mine = [s for v in resources(t, "AWS::IAM::Policy").values() if v["Properties"]["Roles"] == [{"Ref": role}] for s in v["Properties"]["PolicyDocument"]["Statement"]]
    assert {a for s in mine for a in as_list(s["Action"])} == {"logs:CreateLogStream", "logs:PutLogEvents"}
    log, = resources(t, "AWS::Logs::LogGroup").keys() & {k for k in resources(t) if k.startswith("SiteLogs")}
    assert [s["Resource"] for s in mine] == [{"Fn::GetAtt": [log, "Arn"]}]
    assert "execute-api" in flat(one(t, "AWS::Cognito::UserPoolClient")["CallbackURLs"][0])
    with pytest.raises(ValueError, match="cloudFront"):
        synth(cloudFront="yes")


@pytest.mark.parametrize("value, cloudfront", [(None, True), (True, True), ("true", True), (False, False), ("false", False)])
def test_serve_switch_reads_json_booleans(value, cloudfront):
    """Gõ false không có dấu nháy mà vẫn ra CloudFront thì deploy nhầm."""
    app = synth(cloudFront=value)[0]
    assert ("AWS::CloudFront::Distribution" in {v["Type"] for v in resources(Template.from_stack(app.node.find_child("RopServe"))).values()}) is cloudfront


def test_site_handler(tmp_path, monkeypatch):
    """Trang nào cũng trả index.html; tệp lạ và đường dẫn đi ra ngoài thư mục thì 404."""
    import base64
    import gzip
    import os

    from services.site import handler as site
    monkeypatch.setattr(site, "HEADERS", {"x-frame-options": "DENY"})
    root = tmp_path / "site"
    (tmp_path / "site2").mkdir()
    (tmp_path / "site2" / "ben-canh.js").write_text("x")
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("trang", encoding="utf-8")
    (root / "assets" / "a-1.js").write_text("js", encoding="utf-8")
    (root / "assets" / "a-1.js.gz").write_bytes(gzip.compress(b"js"))
    (root / "la.txt").write_text("x")
    (tmp_path / "bimat.js").write_text("x")

    def get(path, **h):
        r = site.handler({"rawPath": path, "headers": h}, None, root=os.path.realpath(root))
        assert r["headers"]["x-frame-options"] == "DENY", path                       # cả 200 lẫn 404
        return r["statusCode"], r["headers"], base64.b64decode(r["body"]) if r.get("isBase64Encoded") else r["body"]
    for path in ("/", "/live/", "/admin/jobs", "/sign-in/"):
        code, head, body = get(path)
        assert (code, body.decode(), head["cache-control"]) == (200, "trang", "no-cache") and head["content-type"].startswith("text/html")
    code, head, body = get("/assets/a-1.js")
    assert (code, body) == (200, b"js") and "immutable" in head["cache-control"] and "content-encoding" not in head and head["content-type"].startswith("text/javascript")
    assert head["vary"] == "accept-encoding"
    code, head, body = get("/assets/a-1.js", **{"Accept-Encoding": "gzip, br"})
    assert head["content-encoding"] == "gzip" and gzip.decompress(body) == b"js"
    for path in ("/khong-co.js", "/../bimat.js", "/assets/../../bimat.js", "//bimat.js", "/la.txt", "/assets/a-1.js.gz", "/../site2/ben-canh.js", "/assets/khong-co.js", "/a\0.js"):
        code, head, _ = get(path)
        assert (code, head["cache-control"]) == (404, "no-store"), path


def test_site_bundle(tmp_path, monkeypatch):
    import gzip

    from rop_infra import serve as s
    monkeypatch.setattr(s, "SITE", str(tmp_path / "out"))
    with pytest.raises(RuntimeError, match="web/out"):
        s.SiteBundle().try_bundle(str(tmp_path / "goi"))
    (tmp_path / "out" / "assets").mkdir(parents=True)
    (tmp_path / "out" / "index.html").write_text("trang", encoding="utf-8")
    (tmp_path / "out" / "assets" / "a.woff2").write_bytes(b"f")
    for f in ("a.js", "a.css"):
        (tmp_path / "out" / "assets" / f).write_text(f, encoding="utf-8")
    (tmp_path / "goi").mkdir()
    old = s.site_hash()
    assert s.SiteBundle().try_bundle(str(tmp_path / "goi"))
    assert gzip.decompress((tmp_path / "goi/site/index.html.gz").read_bytes()).decode() == "trang" and (tmp_path / "goi/handler.py").exists()
    assert (tmp_path / "goi/site/assets/a.woff2").exists() and not (tmp_path / "goi/site/assets/a.woff2.gz").exists()
    assert [gzip.decompress((tmp_path / f"goi/site/assets/{f}.gz").read_bytes()).decode() for f in ("a.js", "a.css")] == ["a.js", "a.css"]
    (tmp_path / "out" / "index.html").write_text("trang 2", encoding="utf-8")
    new = s.site_hash()
    assert new != old
    (tmp_path / "handler.py").write_text("khác", encoding="utf-8")                   # sửa hàm mà không sửa trang cũng phải deploy lại
    monkeypatch.setattr(s, "SITE_CODE", str(tmp_path / "handler.py"))
    assert s.site_hash() != new


def test_serve_csp(cdn):
    import base64
    import hashlib
    csp = flat(one(cdn[1], "AWS::CloudFront::ResponseHeadersPolicy")["ResponseHeadersPolicyConfig"]["SecurityHeadersConfig"]["ContentSecurityPolicy"]["ContentSecurityPolicy"])
    rules = dict(r.split(" ", 1) for r in csp.split("; "))
    assert rules["default-src"] == "'none'" and rules["frame-ancestors"] == "'none'" and "unsafe" not in rules["script-src"] and "*" not in csp and "http:" not in csp
    page = open("../web/index.html", encoding="utf-8").read()
    script = page.split("<script>")[1].split("</script>")[0]
    assert f"'sha256-{base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()}'" in rules["script-src"]
    assert "amazoncognito.com" in rules["connect-src"] and ".s3." in rules["connect-src"] and ".s3." in rules["img-src"]


def test_serve_function(serve):
    """Không tạo role mới, không đặt bí mật vào biến môi trường, không bật đăng nhập giả lập."""
    t = serve[1]
    fn = function(t, "rop-api")
    env = fn["Environment"]["Variables"]
    assert flat(fn["Role"]).endswith("role/rop-api") and fn["Timeout"] < 30 and fn["Runtime"] == "python3.12"
    assert not {"DEV_LOGIN", "MONGO_URI", "API_TOKEN_SECRET", "REDIS_URL"} & set(env) and "mongodb" not in json.dumps(env)
    assert flat(env["QUEUE_URL"]).endswith("/rop-inference") and {"COGNITO_CLIENT_ID", "COGNITO_DOMAIN", "BUCKET"} <= set(env)
    assert [k for k, v in resources(t, "AWS::IAM::Role").items() if "Api" in k] == []
    stage = one(t, "AWS::ApiGatewayV2::Stage")
    assert stage["DefaultRouteSettings"]["ThrottlingRateLimit"] == (20 if "AWS::CloudFront::Distribution" in {v["Type"] for v in resources(t).values()} else 50)
    assert not re.search(r"sourceIp|querystring|claims|\$context\.path", flat(stage["AccessLogSettings"]["Format"]), re.I)


def test_serve_params_are_readable_by_the_api_role(stacks, serve):
    """Tham số SSM mà hàm đọc phải nằm trong phần role rop-api được đọc."""
    env = function(serve[1], "rop-api")["Environment"]["Variables"]
    stmts = role_statements(stacks[2])["Api"]
    for action in ("ssm:GetParameters",):
        allowed = [r.split(":parameter")[1] for r in actions_on(stmts, action)]
        for name in (v for k, v in env.items() if k.endswith("_PARAM")):
            assert any(name.startswith(a.rstrip("*")) for a in allowed), (name, allowed)


def test_serve_package_has_every_module_it_imports():
    """Thiếu một tệp thì hàm hỏng lúc khởi động, sau khi đã deploy."""
    import ast
    import os

    from rop_infra import serve as s
    have = set(s.sources())
    for f in [x for x in have if x.endswith(".py")]:
        for n in ast.walk(ast.parse(open(os.path.join(s.ROOT, f), encoding="utf-8").read())):
            names = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module, *(f"{n.module}.{a.name}" for a in n.names)] if isinstance(n, ast.ImportFrom) and n.module and not n.level else []
            for m in names:
                p = m.replace(".", "/") + ".py"
                if m.split(".")[0] in ("services", "spark") and os.path.exists(os.path.join(s.ROOT, p)):
                    assert p in have, f"{f} dùng {p} nhưng gói không có"
    assert "seed/permissions.json" in have and not [f for f in have if "/tests/" in f]


def test_serve_bundle_matches_the_api_requirements():
    from rop_infra.serve import BUNDLE
    pins = dict(b.split("==") for b in BUNDLE)
    want = dict(re.sub(r"\[.*?\]", "", r).split("==") for r in open("../services/api/requirements.txt", encoding="utf-8").read().split())
    for p in ("fastapi", "pymongo", "numpy", "opendp", "redis", "mangum"):
        assert pins[p] == want[p]


def test_serve_page_function():
    """Địa chỉ trang nào cũng trả index.html, tệp thì giữ nguyên."""
    import subprocess

    from rop_infra.serve import PAGE_JS
    uris = ["/", "/live/", "/admin/jobs", "/assets/a-1.js", "/icon.webp"]
    out = subprocess.run(["node", "-e", PAGE_JS + f"\nconsole.log(JSON.stringify({json.dumps(uris)}.map(u => handler({{request: {{uri: u}}}}).uri)))"], capture_output=True, text=True, check=True)
    assert json.loads(out.stdout) == ["/index.html"] * 3 + uris[3:]


def test_serve_nothing_forbidden(serve):
    assert not [v["Type"] for v in resources(serve[1]).values() if any(v["Type"].startswith(f) for f in [*FORBIDDEN, "AWS::WAFv2::"])]
    with pytest.raises(ValueError, match="vectorSearch"):
        synth(vectorSearch="knn")
