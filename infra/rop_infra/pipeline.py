"""Stack RopPipeline: state machine Step Functions `build_data_version` (đề tài §6.3, Điều phối), engine EC2.

Thứ tự bước và chính sách thử lại lấy từ spark/pipeline/steps.py, chung với bộ chạy cục bộ
spark/pipeline/build_data_version.py:

    bật EC2 → raw_files → J1 → J1 Colab → J2 → repair → J3 → J4 → J5 → J6 → J7 → J8 → tắt EC2

J3 và J4 không phụ thuộc nhau nhưng chạy lần lượt: cả chuỗi chỉ có một máy, hai JVM song song sẽ tranh RAM.

Mỗi bước: SSM Run Command chạy `spark-submit spark/pipeline/step.py <bước> --run-id <tên execution> --engine ec2`
trong image Spark trên máy EC2, rồi hỏi lại trạng thái 30 s một lần. Mã thoát 3 (job tự dừng: contract sai, chặn tạo
tag) → lỗi `StepStopped`, không thử lại; mã khác 0 → `StepFailed`, thử lại một lần sau 60 s (trừ J7). Bước nào lỗi
thì tắt máy rồi kết thúc thất bại; bước sau không chạy, không có tag mới. Execution hết giờ (8 h) hoặc bị dừng tay
thì state machine không tự tắt máy được: máy phải có tag `auto-stop=true` để Lambda rop-auto-stop (RopBase) tắt lúc
00:00 (cũng vì thế mà không nên bắt đầu chạy sát nửa đêm: Lambda sẽ tắt máy giữa chừng). Mỗi lần thử ghi một dòng
`ops.pipeline_runs` (do step.py ghi, như khi chạy cục bộ) với `--attempt` = RetryCount + 1. Trên EC2 mỗi bước tự đọc
commit từ /opt/rop/repo/.git: không cập nhật repo trên máy khi đang chạy.

Stack chỉ được tạo khi có `-c sparkInstanceId=i-…`: quyền bật/tắt máy và chạy lệnh chỉ trên đúng máy đó. Máy EC2,
image Spark (ECR) và mã ở /opt/rop là việc tuần 8; stack này chưa tạo chúng. Chưa có engine Glue (đề tài chỉ dùng
Glue cho E3).
"""
import os
import sys

from aws_cdk import Duration, RemovalPolicy, Stack, aws_logs as logs, aws_stepfunctions as sfn
from aws_cdk import aws_stepfunctions_tasks as tasks
from constructs import Construct

from rop_infra.nag import ack

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
from spark.pipeline.steps import STAGES, STEPS, STOPPED  # noqa: E402

NAME = "build_data_version"
IMAGE = "rop-spark:0.1"
# Lệnh trên máy EC2; {} là run_id (tên execution). Không dùng nháy đơn (States.Format).
# Xóa container cùng tên còn sót (SSM hết giờ không dừng được container) trước khi chạy lại.
COMMAND = ("docker rm -f rop-{step} >/dev/null 2>&1; docker run --rm --name rop-{step} --network host "
           "--env-file /opt/rop/spark.env -v /opt/rop/repo:/work -w /work " + IMAGE
           + " spark-submit spark/pipeline/step.py {step} --run-id \"{{}}\" --attempt {{}} --engine ec2")
STEP_TIMEOUT_S = 3 * 3600
POLL_S = 30
RUN_SHELL = "AWS-RunShellScript"


class PipelineStack(Stack):
    def __init__(self, scope: Construct, cid: str, *, instance_id: str, **kw):
        super().__init__(scope, cid, **kw)
        self.instance_id = instance_id
        instance_arn = self.format_arn(service="ec2", resource="instance", resource_name=instance_id)
        doc_arn = self.format_arn(service="ssm", account="", resource="document", resource_name=RUN_SHELL)
        ids = {"InstanceIds": [instance_id]}

        start = tasks.CallAwsService(self, "StartInstance", service="ec2", action="startInstances", parameters=ids,
                                     iam_resources=[instance_arn], result_path=sfn.JsonPath.DISCARD)
        stop_ok = self.stop(instance_arn, ids, "StopInstance")
        stop_err = self.stop(instance_arn, ids, "StopInstanceAfterError")
        failed = sfn.Fail(self, "Failed", cause="Một bước của build_data_version lỗi hoặc tự dừng; xem $.error",
                          error="BuildFailed")
        stop_err.next(failed)

        chain = sfn.Chain.start(start)
        for name in (s for stage in STAGES for s in stage):
            state = self.step(name, instance_arn, doc_arn)
            state.add_catch(stop_err, errors=["States.ALL"], result_path="$.error")
            chain = chain.next(state)
        chain = chain.next(stop_ok).next(sfn.Succeed(self, "Done"))
        start.add_catch(stop_err, errors=["States.ALL"], result_path="$.error")

        log_group = logs.LogGroup(self, "Logs", log_group_name=f"/aws/vendedlogs/states/{NAME}",
                                  retention=logs.RetentionDays.TWO_WEEKS, removal_policy=RemovalPolicy.DESTROY)
        self.machine = sfn.StateMachine(
            self, "BuildDataVersion", state_machine_name=NAME, definition_body=sfn.DefinitionBody.from_chainable(chain),
            timeout=Duration.hours(8), tracing_enabled=True,
            logs=sfn.LogOptions(destination=log_group, level=sfn.LogLevel.ALL, include_execution_data=False))
        ack(self.machine.role, "AwsSolutions-IAM5", "ssm:GetCommandInvocation chỉ nhận Resource *; log delivery và X-Ray của "
                                       "Step Functions cũng chỉ nhận Resource * (CDK tự thêm)")

    def stop(self, instance_arn, ids, cid):
        return tasks.CallAwsService(self, cid, service="ec2", action="stopInstances", parameters=ids,
                                    iam_resources=[instance_arn], result_path=sfn.JsonPath.DISCARD)

    def step(self, name, instance_arn, doc_arn):
        """Một bước: gửi lệnh → chờ → hỏi trạng thái → lặp đến khi xong. Bọc trong Parallel một nhánh để thử lại cả
        vòng (Retry chỉ gắn được vào Task/Parallel)."""
        p = f"{name}-"
        send = tasks.CallAwsService(
            self, p + "Send", service="ssm", action="sendCommand", iam_resources=[instance_arn, doc_arn],
            parameters={"DocumentName": RUN_SHELL, "InstanceIds": [self.instance_id], "TimeoutSeconds": 600,
                        "Parameters": {"executionTimeout": [str(STEP_TIMEOUT_S)],
                                       "commands": sfn.JsonPath.array(sfn.JsonPath.format(
                                           COMMAND.format(step=name), sfn.JsonPath.string_at("$$.Execution.Name"),
                                           sfn.JsonPath.math_add(sfn.JsonPath.number_at("$.attempt"), 1)))}},
            result_selector={"command_id": sfn.JsonPath.string_at("$.Command.CommandId")}, result_path="$.cmd")
        # máy vừa bật, SSM Agent chưa đăng ký xong
        send.add_retry(errors=["Ssm.InvalidInstanceIdException"], interval=Duration.seconds(30), max_attempts=10,
                       backoff_rate=1)
        send.add_retry(errors=["Ssm.ThrottlingException", "Ssm.SsmException"], interval=Duration.seconds(10),
                       max_attempts=3)
        wait = sfn.Wait(self, p + "Wait", time=sfn.WaitTime.duration(Duration.seconds(POLL_S)))
        get = tasks.CallAwsService(
            self, p + "Status", service="ssm", action="getCommandInvocation", iam_resources=["*"],
            iam_action="ssm:GetCommandInvocation",
            parameters={"CommandId": sfn.JsonPath.string_at("$.cmd.command_id"), "InstanceId": self.instance_id},
            result_selector={"status": sfn.JsonPath.string_at("$.Status"),
                             "code": sfn.JsonPath.number_at("$.ResponseCode")}, result_path="$.inv")
        get.add_retry(errors=["Ssm.InvocationDoesNotExistException"], interval=Duration.seconds(5), max_attempts=5)
        get.add_retry(errors=["Ssm.ThrottlingException", "Ssm.SsmException"], interval=Duration.seconds(10),
                      max_attempts=3)
        running = sfn.Condition.or_(*(sfn.Condition.string_equals("$.inv.status", s)
                                      for s in ("Pending", "InProgress", "Delayed", "Cancelling")))
        done = (sfn.Choice(self, p + "Done?")
                .when(sfn.Condition.string_equals("$.inv.status", "Success"), sfn.Succeed(self, p + "Ok"))
                .when(running, wait)
                .when(sfn.Condition.number_equals("$.inv.code", STOPPED),
                      sfn.Fail(self, p + "Stopped", error="StepStopped", cause=f"{name} tự dừng (mã {STOPPED})"))
                .otherwise(sfn.Fail(self, p + "Error", error="StepFailed", cause=f"{name} lỗi")))
        # RetryCount của chính Parallel này = số lần đã thử lại → --attempt
        wrap = sfn.Parallel(self, name, result_path=sfn.JsonPath.DISCARD,
                            parameters={"attempt": sfn.JsonPath.number_at("$$.State.RetryCount")})
        wrap.branch(sfn.Chain.start(send).next(wait).next(get).next(done))
        if STEPS[name].retry:
            wrap.add_retry(errors=["StepFailed"], interval=Duration.seconds(60), max_attempts=1)
        return wrap
