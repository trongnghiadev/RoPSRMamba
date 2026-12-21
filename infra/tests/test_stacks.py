"""Kiểm tra template CDK trước khi deploy (không cần khóa AWS)."""
import json
import re

import aws_cdk as cdk
import pytest
from aws_cdk import aws_iam as iam
from aws_cdk.assertions import Annotations, Match, Template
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
    app = cdk.App(context={**CTX, **ctx})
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
            return "<import>"
    return json.dumps(x)


def test_region_and_tags(stacks):
    _, b, c, base, catalog = stacks
    assert base.region == catalog.region == "ap-southeast-1"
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
    # mọi bucket đều từ chối kết nối không TLS
    for v in resources(b, "AWS::S3::BucketPolicy").values():
        st = v["Properties"]["PolicyDocument"]["Statement"]
        assert any(s["Effect"] == "Deny" and s.get("Condition", {}).get("Bool", {}).get("aws:SecureTransport") == "false"
                   for s in st)
    # không còn ACL lỗi thời
    assert all("AccessControl" not in v["Properties"] for v in resources(b, "AWS::S3::Bucket").values())


def test_destroy_only_when_asked():
    _, b, *_ = synth(retainData="false")
    assert {v["DeletionPolicy"] for v in resources(b, "AWS::S3::Bucket").values()} == {"Delete"}


def test_budgets(stacks):
    _, b, *_ = stacks
    bud = {v["Properties"]["Budget"]["BudgetName"]: v["Properties"] for v in resources(b, "AWS::Budgets::Budget").values()}
    m = bud["rop-monthly"]
    assert m["Budget"]["TimeUnit"] == "MONTHLY" and m["Budget"]["BudgetLimit"] == {"Amount": 10, "Unit": "USD"}
    got = sorted((n["Notification"]["NotificationType"], n["Notification"]["Threshold"]) for n in m["NotificationsWithSubscribers"])
    assert got == [("ACTUAL", 50), ("ACTUAL", 80), ("ACTUAL", 100), ("FORECASTED", 100)]
    e = bud["rop-emr-serverless"]
    assert e["Budget"]["BudgetLimit"]["Amount"] == 10 and e["Budget"]["CostFilters"] == {"Service": ["Amazon EMR"]}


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


def test_auto_stop(stacks):
    _, b, *_ = stacks
    b.has_resource_properties("AWS::Events::Rule", {"ScheduleExpression": "cron(0 17 * * ? *)"})
    st = list(statements(b))
    stop = [s for s in st if s["Action"] == "ec2:StopInstances"][0]
    assert stop["Condition"] == {"StringEquals": {"aws:ResourceTag/auto-stop": "true"}}
    b.has_resource_properties("AWS::Logs::LogGroup", {"RetentionInDays": 14})


def test_glue_databases(stacks):
    _, _, c, *_ = stacks
    dbs = {v["Properties"]["DatabaseInput"]["Name"]: flat(v["Properties"]["DatabaseInput"]["LocationUri"])
           for v in resources(c, "AWS::Glue::Database").values()}
    assert sorted(dbs) == ["bronze", "dq", "gold", "ml", "ops", "silver"]
    assert all(loc.endswith(f"/warehouse/{n}.db/") for n, loc in dbs.items())


def test_iam_least_privilege(stacks):
    _, b, c, *_ = stacks
    allowed_wild = re.compile(r"(^\*$)|(/(landing|objects|warehouse|shards|outputs|models|athena-results)/[^*]*\*$)"
                              r"|(:parameter/rop/[a-z]+/\*$)|(:log-group:/aws/lambda/rop-[a-z-]+\*$)"
                              r"|(:table/(bronze|silver|gold|ml|ops|dq)/\*$)|(:instance/\*$)")
    for t in (b, c):
        for s in statements(t):
            acts = s["Action"] if isinstance(s["Action"], list) else [s["Action"]]
            assert all(not a.endswith("*") for a in acts), acts
            res = s["Resource"] if isinstance(s["Resource"], list) else [s["Resource"]]
            for r in map(flat, res):
                if "*" in r:
                    assert allowed_wild.search(r), r
                    if r == "*":
                        assert acts == ["ec2:DescribeInstances"], acts


def test_roles_only_reach_their_prefixes(stacks):
    _, _, c, *_ = stacks
    by_role = {}
    for k, v in resources(c, "AWS::IAM::Policy").items():
        role = v["Properties"]["Roles"][0]["Ref"]
        for s in v["Properties"]["PolicyDocument"]["Statement"]:
            if "s3:PutObject" in s["Action"]:
                res = s["Resource"] if isinstance(s["Resource"], list) else [s["Resource"]]
                by_role.setdefault(role, set()).update(flat(r).split("/", 1)[1] for r in res)
    writes = {k.split("Role")[0]: sorted(v) for k, v in by_role.items()}
    assert writes == {
        "Api": ["athena-results/*", "landing/source=upload/*"],
        "Inference": ["outputs/*"],
        "Ingest": ["landing/*", "objects/bronze/*", "objects/thumbs/*"],
        "Spark": ["objects/silver/*", "shards/*", "warehouse/*"],
    }
    # Glue: chỉ Spark được ghi; API chỉ đọc gold
    glue_write = [s for s in statements(c) if any(a in ("glue:CreateTable", "glue:UpdateTable") for a in s["Action"])]
    assert len(glue_write) == 1


def test_colab_user_without_keys(stacks):
    _, _, c, *_ = stacks
    assert len(resources(c, "AWS::IAM::User")) == 1
    assert resources(c, "AWS::IAM::AccessKey") == {}


def test_nothing_forbidden(stacks):
    _, b, c, *_ = stacks
    for t in (b, c):
        for v in resources(t).values():
            assert not any(v["Type"].startswith(f) for f in FORBIDDEN), v["Type"]


def test_nag_clean(stacks):
    app, *_ = stacks
    app.synth()
    for st in app.node.children:
        if isinstance(st, cdk.Stack):
            assert Annotations.from_stack(st).find_error("*", Match.string_like_regexp("AwsSolutions-.*")) == []


def test_nag_actually_runs():
    """Đối chứng: role có quyền * không ghi ngoại lệ phải bị cdk-nag báo lỗi."""
    app = cdk.App()
    st = cdk.Stack(app, "Probe", env=cdk.Environment(region="ap-southeast-1"))
    r = iam.Role(st, "Wild", assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"))
    r.add_to_policy(iam.PolicyStatement(actions=["s3:GetObject"], resources=["*"]))
    cdk.Validations.of(app).add_plugins(AwsSolutionsChecks(app))
    with pytest.raises(RuntimeError, match="AwsSolutions-IAM5"):
        app.synth()
