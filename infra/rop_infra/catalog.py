"""Stack RopCatalog: Glue databases và quyền IAM tối thiểu theo thành phần (đề tài §6.2, §8).

Mỗi thành phần chỉ được đọc/ghi đúng prefix S3 và database Glue nó cần. MongoDB Atlas nhận chính các role
này làm database user (MONGODB-AWS), nên không có mật khẩu Mongo. Mật khẩu Redis và cấu hình nằm ở SSM
dưới /rop/<thành phần>/ (tạo tay, không có trong CDK).
"""
from aws_cdk import Aws, CfnOutput, Stack, aws_glue as glue, aws_iam as iam, aws_s3 as s3
from constructs import Construct

from rop_infra.nag import ack

DATABASES = ["bronze", "silver", "gold", "ml", "ops", "dq"]
GLUE_READ = ["glue:GetDatabase", "glue:GetDatabases", "glue:GetTable", "glue:GetTables",
             "glue:GetPartition", "glue:GetPartitions", "glue:BatchGetPartition"]
GLUE_WRITE = ["glue:CreateTable", "glue:UpdateTable", "glue:DeleteTable", "glue:BatchCreatePartition",
              "glue:CreatePartition", "glue:UpdatePartition", "glue:DeletePartition", "glue:BatchDeletePartition"]


class CatalogStack(Stack):
    def __init__(self, scope: Construct, cid: str, *, bucket: s3.IBucket, workgroup_name: str, **kw):
        super().__init__(scope, cid, **kw)
        self.bucket = bucket
        for name in DATABASES:
            glue.CfnDatabase(self, f"Db{name.title()}", catalog_id=Aws.ACCOUNT_ID,
                             database_input=glue.CfnDatabase.DatabaseInputProperty(
                                 name=name, location_uri=f"s3://{bucket.bucket_name}/warehouse/{name}.db/"))

        lam = iam.ServicePrincipal("lambda.amazonaws.com")
        self.roles = {}

        r = self.role("Ingest", lam, "ingest")
        # landing/ bất biến: ingest chỉ đọc (ảnh vào landing/ qua presigned URL hoặc ropctl)
        self.s3_read(r, ["landing/"])
        self.s3_write(r, ["objects/bronze/", "objects/thumbs/"])

        # Spark trên AWS chạy bằng Glue jobs (EMR Serverless bị chặn bởi chính sách tổ chức). Script ở code/,
        # thư mục tạm của Glue ở tmp/ (xóa sau 1 ngày).
        glue_sp = iam.ServicePrincipal("glue.amazonaws.com",
                                       conditions={"StringEquals": {"aws:SourceAccount": Aws.ACCOUNT_ID}})
        r = self.role("Spark", glue_sp, "spark", log_prefix="/aws-glue/")
        self.s3_read(r, ["landing/", "objects/", "warehouse/", "shards/", "code/", "tmp/"])
        # ghi đè, commit qua _temporary, expire_snapshots/remove_orphan_files của Iceberg đều cần xóa
        self.s3_write(r, ["warehouse/", "objects/silver/", "shards/", "tmp/"], delete=True)
        self.glue(r, DATABASES, write=True)
        # Spark gọi GetDatabase("default") khi khởi động nếu job bật --enable-glue-datacatalog
        r.add_to_policy(iam.PolicyStatement(
            actions=["glue:GetDatabase"],
            resources=[f"arn:{Aws.PARTITION}:glue:{Aws.REGION}:{Aws.ACCOUNT_ID}:catalog",
                       f"arn:{Aws.PARTITION}:glue:{Aws.REGION}:{Aws.ACCOUNT_ID}:database/default"]))
        # metric của job (--enable-metrics); PutMetricData không giới hạn theo tài nguyên, chỉ theo namespace
        r.add_to_policy(iam.PolicyStatement(actions=["cloudwatch:PutMetricData"], resources=["*"],
                                            conditions={"StringEquals": {"cloudwatch:namespace": "Glue"}}))

        r = self.role("Inference", lam, "inference", extra_ssm=["redis"])
        self.s3_read(r, ["models/", "objects/bronze/", "objects/silver/"])
        self.s3_write(r, ["outputs/"])

        r = self.role("Api", lam, "api", extra_ssm=["redis"])
        self.s3_read(r, ["outputs/", "objects/bronze/", "objects/silver/", "objects/thumbs/", "warehouse/gold.db/"])
        self.s3_write(r, ["landing/source=upload/"])
        self.s3_read(r, ["athena-results/"])
        self.s3_write(r, ["athena-results/"])
        r.add_to_policy(iam.PolicyStatement(actions=["s3:GetBucketLocation"], resources=[bucket.bucket_arn]))
        self.glue(r, ["gold"], write=False)
        r.add_to_policy(iam.PolicyStatement(
            actions=["athena:StartQueryExecution", "athena:GetQueryExecution", "athena:GetQueryResults",
                     "athena:StopQueryExecution"],
            resources=[f"arn:{Aws.PARTITION}:athena:{Aws.REGION}:{Aws.ACCOUNT_ID}:workgroup/{workgroup_name}"]))

        # Colab: đọc shard, ghi kết quả vào landing/_colab/. Khóa truy cập tạo tay trên console, không qua CDK.
        user = iam.User(self, "ColabTrainer", user_name="colab-trainer")
        policy = iam.ManagedPolicy(self, "ColabTrainerPolicy", users=[user])
        policy.add_statements(*self.s3_statements(read=["shards/"], write=["landing/_colab/"]))
        self.ack_prefix(policy)

        for name, role in self.roles.items():
            self.ack_prefix(role)
            CfnOutput(self, f"{name}RoleArn", value=role.role_arn)

    def role(self, name, principal, component, log_prefix=None, extra_ssm=()):
        r = iam.Role(self, f"{name}Role", role_name=f"rop-{component}", assumed_by=principal)
        params = [component, *extra_ssm]
        r.add_to_policy(iam.PolicyStatement(
            actions=["ssm:GetParameter", "ssm:GetParameters"],
            resources=[f"arn:{Aws.PARTITION}:ssm:{Aws.REGION}:{Aws.ACCOUNT_ID}:parameter/rop/{p}/*" for p in params]))
        logs = log_prefix or f"/aws/lambda/rop-{component}"
        r.add_to_policy(iam.PolicyStatement(
            actions=["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"],
            resources=[f"arn:{Aws.PARTITION}:logs:{Aws.REGION}:{Aws.ACCOUNT_ID}:log-group:{logs}*"]))
        self.roles[name] = r
        return r

    def s3_statements(self, read=(), write=(), delete=False):
        b = self.bucket
        out = []
        if read:
            out.append(iam.PolicyStatement(actions=["s3:GetObject"], resources=[b.arn_for_objects(p + "*") for p in read]))
        if write:
            out.append(iam.PolicyStatement(
                actions=["s3:PutObject", "s3:AbortMultipartUpload"] + (["s3:DeleteObject"] if delete else []),
                resources=[b.arn_for_objects(p + "*") for p in write]))
        prefixes = sorted({p + "*" for p in (*read, *write)})
        out.append(iam.PolicyStatement(actions=["s3:ListBucket"], resources=[b.bucket_arn],
                                       conditions={"StringLike": {"s3:prefix": prefixes}}))
        return out

    def s3_read(self, role, prefixes):
        for st in self.s3_statements(read=prefixes):
            role.add_to_policy(st)

    def s3_write(self, role, prefixes, delete=False):
        for st in self.s3_statements(write=prefixes, delete=delete):
            role.add_to_policy(st)

    def glue(self, role, dbs, write):
        arn = f"arn:{Aws.PARTITION}:glue:{Aws.REGION}:{Aws.ACCOUNT_ID}"
        res = [f"{arn}:catalog"] + [f"{arn}:database/{d}" for d in dbs] + [f"{arn}:table/{d}/*" for d in dbs]
        role.add_to_policy(iam.PolicyStatement(actions=GLUE_READ + (GLUE_WRITE if write else []), resources=res))

    @staticmethod
    def ack_prefix(construct):
        # test_stacks.py kiểm riêng: mọi dấu * chỉ nằm ở cuối prefix S3/SSM/log group hoặc bảng của database chỉ định
        ack(construct, "AwsSolutions-IAM5",
            "Dấu * chỉ ở cuối prefix S3, tham số SSM, log group hoặc bảng trong database đã chỉ định")
