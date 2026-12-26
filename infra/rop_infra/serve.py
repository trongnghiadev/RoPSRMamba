"""Stack RopServe: trang web, API (API Gateway + Lambda rop-api), đăng nhập Cognito (đề tài §6.8, §6.9).

Người dùng chỉ thấy một tên miền: `/api/*` là API, còn lại là trang tĩnh. Có hai cách, chọn bằng `cloudFront` trong cdk.json:
- `true`: S3 + CloudFront đứng trước API Gateway, đúng đề tài. Cần tài khoản AWS đã được xác minh.
- `false`: API Gateway phục vụ luôn trang web, qua hàm nhỏ `rop-site` chứa sẵn các tệp.
Cognito giữ mật khẩu và phát ID token; API Gateway
kiểm token đó ở đúng một route (`POST /api/auth/token`), rồi API đổi sang token 15 phút của mình, mang theo phiên bản quyền. Quyền nằm ở MongoDB.
Mã API ở services/api/. Bí mật ở SSM, đặt tay trước khi deploy (infra/README.md).
"""
import base64
import gzip
import hashlib
import os
import re
import shutil
import subprocess
import sys

import aws_cdk as cdk
import jsii
from aws_cdk import (Aws, CfnOutput, Duration, Fn, RemovalPolicy, Stack, aws_apigatewayv2 as apigw,
                     aws_apigatewayv2_authorizers as authorizers, aws_apigatewayv2_integrations as integrations,
                     aws_cloudfront as cf, aws_cloudfront_origins as origins, aws_cognito as cognito, aws_iam as iam,
                     aws_lambda as lambda_, aws_logs as logs, aws_s3 as s3)
from constructs import Construct

from rop_infra.nag import ack

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TIMEOUT_S = 29                                  # API Gateway cắt ở 30 giây
SESSION = Duration.hours(8)                     # một ca làm việc; quyền vẫn được kiểm lại mỗi 15 phút
# Ghim đủ cả phụ thuộc bắc cầu, cài --no-deps để gói tái lập được. boto3/botocore lấy của runtime Lambda.
BUNDLE = ["fastapi==0.115.6", "starlette==0.41.3", "pydantic==2.14.4", "pydantic_core==2.50.5", "annotated-types==0.8.0", "typing-inspection==0.4.5",
          "typing_extensions==4.16.0", "anyio==4.16.0", "idna==3.22", "mangum==0.19.0", "pymongo==4.10.1", "dnspython==2.9.2", "pymongo-auth-aws==1.3.0",
          "redis==5.2.1", "numpy==2.1.3", "opendp==0.13.0", "deprecated==3.0.1", "wrapt==2.5.2"]
PACKAGES = ["services/api/app"]                 # chép mọi tệp .py
FILES = ["services/__init__.py", "services/api/__init__.py", "services/api/lambda_handler.py", "services/inference/__init__.py", "services/inference/live.py",
         "spark/__init__.py", "spark/common/__init__.py", "spark/common/vector_search.py", "seed/permissions.json"]

SITE = os.path.join(ROOT, "web", "out")
SITE_CODE = os.path.join(ROOT, "services", "site", "handler.py")

# Mọi trang dùng chung một index.html, trình duyệt tự chọn trang theo đường dẫn. Tệp có đuôi (js, css, ảnh) thì để nguyên.
PAGE_JS = """function handler(event) {
  var r = event.request;
  if (r.uri.split('/').pop().indexOf('.') === -1) r.uri = '/index.html';
  return r;
}"""


def sources():
    out = list(FILES)
    for d in PACKAGES:
        out += [f"{d}/{f}" for f in os.listdir(os.path.join(ROOT, d)) if f.endswith(".py")]
    return sorted(out)


def code_hash():
    """Đổi khi thư viện hoặc một tệp mã đổi; không phụ thuộc giờ tệp hay kiểu xuống dòng."""
    h = hashlib.sha256("\n".join(BUNDLE).encode())
    for f in sources():
        with open(os.path.join(ROOT, f), "rb") as fh:
            h.update(f.encode() + b"\0" + fh.read().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def inline_script_hash():
    """Mã băm của đoạn script chọn nền sáng/tối nằm trong index.html, để CSP cho đúng đoạn đó chạy."""
    with open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8", newline="") as f:
        found = re.findall(r"<script>(.*?)</script>", f.read().replace("\r\n", "\n"), re.S)
    if len(found) != 1:
        raise ValueError("web/index.html phải có đúng một đoạn script viết thẳng")
    return "sha256-" + base64.b64encode(hashlib.sha256(found[0].encode()).digest()).decode()


@jsii.implements(cdk.ILocalBundling)
class ApiBundle:
    """Cài BUNDLE cho Lambda Python 3.12 x86_64 rồi chép mã API và các mô-đun nó dùng."""

    def try_bundle(self, output_dir, *args, **kw):
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--no-compile", "--root-user-action=ignore", "--target", output_dir,
                        "--platform", "manylinux2014_x86_64", "--platform", "manylinux_2_28_x86_64", "--implementation", "cp", "--python-version", "3.12",
                        "--only-binary=:all:", "--no-deps", *BUNDLE], check=True)
        for f in sources():
            os.makedirs(os.path.dirname(os.path.join(output_dir, f)), exist_ok=True)
            shutil.copy(os.path.join(ROOT, f), os.path.join(output_dir, f))
        return True


def site_files():
    return sorted(os.path.relpath(os.path.join(d, f), SITE).replace(os.sep, "/") for d, _, fs in os.walk(SITE) for f in fs)


def site_hash():
    """Đổi khi bản build của trang web hoặc hàm trả tệp đổi."""
    h = hashlib.sha256()
    for p in [SITE_CODE, *(os.path.join(SITE, f) for f in site_files())]:
        with open(p, "rb") as f:
            h.update(os.path.relpath(p, ROOT).replace(os.sep, "/").encode() + b"\0" + f.read())
    return h.hexdigest()


@jsii.implements(cdk.ILocalBundling)
class SiteBundle:
    """Hàm trả tệp kèm bản build của trang web; tệp chữ có thêm bản nén vì API Gateway không tự nén."""

    def try_bundle(self, output_dir, *args, **kw):
        if "index.html" not in site_files():
            raise RuntimeError("chưa có web/out: chạy `npm --prefix web run build` trước khi deploy RopServe")
        shutil.copy(SITE_CODE, os.path.join(output_dir, "handler.py"))
        for f in site_files():
            to = os.path.join(output_dir, "site", f)
            os.makedirs(os.path.dirname(to), exist_ok=True)
            shutil.copy(os.path.join(SITE, f), to)
            if f.endswith((".html", ".js", ".css")):
                with open(to, "rb") as src, open(to + ".gz", "wb") as out:
                    out.write(gzip.compress(src.read(), 9, mtime=0))
        return True


def bundling(how):
    return cdk.BundlingOptions(image=lambda_.Runtime.PYTHON_3_12.bundling_image, local=how, command=["bash", "-c", "echo 'chỉ hỗ trợ bundling cục bộ' && exit 1"])


class ServeStack(Stack):
    def __init__(self, scope: Construct, cid: str, *, bucket_name: str, vector_search=None, cloudfront=True, **kw):
        super().__init__(scope, cid, **kw)
        if vector_search not in (None, "exact", "atlas"):
            raise ValueError(f"vectorSearch phải là exact hoặc atlas, không phải {vector_search!r}")
        api = apigw.HttpApi(self, "Api", api_name="rop-api", create_default_stage=False, description="API của trang ROP")
        # phần đầu tên miền Cognito phải khác mọi tài khoản AWS: lấy mã của chính stack này, không dùng số tài khoản
        self.prefix = Fn.join("-", ["rop", Fn.select(2, Fn.split("/", Aws.STACK_ID))])
        auth_domain = f"https://{self.prefix}.auth.{Aws.REGION}.amazoncognito.com"
        lake = f"https://{bucket_name}.s3.{Aws.REGION}.amazonaws.com"
        csp = "; ".join(["default-src 'none'", f"script-src 'self' '{inline_script_hash()}'", "style-src 'self' 'unsafe-inline'", "font-src 'self'",
                         f"img-src 'self' data: blob: {lake}", f"connect-src 'self' {lake} {auth_domain}", "manifest-src 'self'", "base-uri 'none'",
                         "form-action 'self'", "frame-ancestors 'none'"])
        host = self.behind_cloudfront(api, csp) if cloudfront else self.behind_gateway(api, csp)
        pool, client = self.sign_in(host)
        # không có CloudFront thì tệp của trang web cũng đi qua đây: mỗi lần mở trang khoảng mười tệp
        self.api(api, pool, client, auth_domain, bucket_name, vector_search or "exact", rate=20 if cloudfront else 50)
        CfnOutput(self, "SiteUrl", value=f"https://{host}")
        CfnOutput(self, "UserPoolId", value=pool.user_pool_id)

    def behind_gateway(self, api, csp):
        """API Gateway trả luôn trang web. Trả về tên miền của trang."""
        log = logs.LogGroup(self, "SiteLogs", log_group_name="/aws/lambda/rop-site", retention=logs.RetentionDays.TWO_WEEKS, removal_policy=RemovalPolicy.DESTROY)
        role = iam.Role(self, "SiteRole", assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"))
        headers = {"content-security-policy": csp, "x-content-type-options": "nosniff", "x-frame-options": "DENY", "referrer-policy": "no-referrer",
                   "strict-transport-security": "max-age=31536000"}
        fn = lambda_.Function(
            self, "SiteFunction", function_name="rop-site", runtime=lambda_.Runtime.PYTHON_3_12, handler="handler.handler", role=role, timeout=Duration.seconds(10),
            memory_size=512, log_group=log, environment={"HEADERS": self.to_json_string(headers)},
            code=lambda_.Code.from_asset(os.path.dirname(SITE_CODE), asset_hash_type=cdk.AssetHashType.CUSTOM, asset_hash=site_hash(), bundling=bundling(SiteBundle())))
        ack(fn, "AwsSolutions-L1", "Cùng phiên bản Python với rop-api")
        # chỉ cần ghi log của chính nó
        role.add_to_policy(iam.PolicyStatement(actions=["logs:CreateLogStream", "logs:PutLogEvents"], resources=[log.log_group_arn]))
        ack(role, "AwsSolutions-IAM5", "Dấu * chỉ thay cho tên luồng log trong đúng nhóm log của hàm")
        to_site = integrations.HttpLambdaIntegration("ToSite", fn)
        for path in ("/", "/{proxy+}"):
            for r in api.add_routes(path=path, methods=[apigw.HttpMethod.GET], integration=to_site):
                ack(r, "AwsSolutions-APIG4", "Tệp giao diện công khai, phải tải được trước khi đăng nhập")
        return f"{api.api_id}.execute-api.{Aws.REGION}.{Aws.URL_SUFFIX}"

    def behind_cloudfront(self, api, csp):
        """S3 riêng và CloudFront đứng trước. Trả về tên miền của trang."""
        site = s3.Bucket(self, "Site", block_public_access=s3.BlockPublicAccess.BLOCK_ALL, encryption=s3.BucketEncryption.S3_MANAGED, enforce_ssl=True,
                         object_ownership=s3.ObjectOwnership.BUCKET_OWNER_ENFORCED, removal_policy=RemovalPolicy.DESTROY)
        ack(site, "AwsSolutions-S1", "Chỉ có tệp giao diện công khai, dựng lại được từ repo; bucket chỉ CloudFront đọc")
        headers = cf.ResponseHeadersPolicy(
            self, "Headers", security_headers_behavior=cf.ResponseSecurityHeadersBehavior(
                content_security_policy=cf.ResponseHeadersContentSecurityPolicy(content_security_policy=csp, override=True),
                content_type_options=cf.ResponseHeadersContentTypeOptions(override=True),
                frame_options=cf.ResponseHeadersFrameOptions(frame_option=cf.HeadersFrameOption.DENY, override=True),
                referrer_policy=cf.ResponseHeadersReferrerPolicy(referrer_policy=cf.HeadersReferrerPolicy.NO_REFERRER, override=True),
                strict_transport_security=cf.ResponseHeadersStrictTransportSecurity(access_control_max_age=Duration.days(365), override=True)))
        page = cf.Function(self, "Page", code=cf.FunctionCode.from_inline(PAGE_JS), runtime=cf.FunctionRuntime.JS_2_0)
        api_host = f"{api.api_id}.execute-api.{Aws.REGION}.{Aws.URL_SUFFIX}"
        dist = cf.Distribution(
            self, "Web", comment="Trang ROP", default_root_object="index.html", price_class=cf.PriceClass.PRICE_CLASS_200,       # 200: có điểm ở Ấn Độ và Đông Nam Á
            http_version=cf.HttpVersion.HTTP2_AND_3,
            default_behavior=cf.BehaviorOptions(
                origin=origins.S3BucketOrigin.with_origin_access_control(site), viewer_protocol_policy=cf.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
                cache_policy=cf.CachePolicy.CACHING_OPTIMIZED, response_headers_policy=headers, compress=True,
                function_associations=[cf.FunctionAssociation(function=page, event_type=cf.FunctionEventType.VIEWER_REQUEST)]),
            # không đặt trang lỗi chung: CloudFront sẽ thay cả lỗi 403/404 dạng JSON của API bằng trang đó
            additional_behaviors={"/api/*": cf.BehaviorOptions(
                origin=origins.HttpOrigin(api_host, protocol_policy=cf.OriginProtocolPolicy.HTTPS_ONLY, read_timeout=Duration.seconds(30)),
                viewer_protocol_policy=cf.ViewerProtocolPolicy.HTTPS_ONLY, allowed_methods=cf.AllowedMethods.ALLOW_ALL,
                cache_policy=cf.CachePolicy.CACHING_DISABLED, origin_request_policy=cf.OriginRequestPolicy.ALL_VIEWER_EXCEPT_HOST_HEADER,
                response_headers_policy=headers)})
        ack(dist, "AwsSolutions-CFR1", "Không cần chặn theo quốc gia: bản trình diễn với dữ liệu công khai")
        ack(dist, "AwsSolutions-CFR2", "WAF tốn tối thiểu khoảng 5 USD mỗi tháng; API đã có giới hạn tần suất ở API Gateway và theo người dùng")
        ack(dist, "AwsSolutions-CFR3", "API Gateway đã ghi nhật ký mọi lần gọi API; tệp tĩnh không cần nhật ký")
        ack(dist, "AwsSolutions-CFR4", "Dùng tên miền và chứng chỉ mặc định của CloudFront nên không chọn được phiên bản TLS tối thiểu; muốn chọn phải có tên miền riêng")
        CfnOutput(self, "SiteBucket", value=site.bucket_name)
        CfnOutput(self, "DistributionId", value=dist.distribution_id)
        return dist.distribution_domain_name

    def sign_in(self, host):
        pool = cognito.UserPool(
            self, "Users", user_pool_name="rop-users", self_sign_up_enabled=False, sign_in_aliases=cognito.SignInAliases(username=True),
            sign_in_case_sensitive=False, feature_plan=cognito.FeaturePlan.LITE, account_recovery=cognito.AccountRecovery.NONE,
            password_policy=cognito.PasswordPolicy(min_length=12, require_lowercase=True, require_uppercase=True, require_digits=True, require_symbols=True,
                                                   temp_password_validity=Duration.days(3)),
            mfa=cognito.Mfa.OFF, removal_policy=RemovalPolicy.DESTROY)
        ack(pool, "AwsSolutions-COG2", "Tài khoản mô phỏng dùng để trình diễn, dữ liệu công khai; để tùy chọn thì trang của Cognito cũng không mời cài, còn bắt buộc thì mỗi tài khoản cần một điện thoại")
        ack(pool, "AwsSolutions-COG3", "Chống dò mật khẩu nâng cao chỉ có ở gói Plus trả phí; Cognito vẫn tự khóa tạm khi sai nhiều lần")
        ack(pool, "AwsSolutions-COG8", "Gói Lite đủ dùng và nằm trong hạn mức miễn phí; gói Plus tính tiền theo người dùng")
        cognito.CfnUserPoolDomain(self, "SignInDomain", domain=self.prefix, user_pool_id=pool.user_pool_id, managed_login_version=1)       # bản 2 không có ở gói Lite
        back = f"https://{host}/sign-in/"
        # user_srp=False phải ghi rõ: bỏ trống thì Cognito tự bật SRP, và ai có client_id cũng thử được mật khẩu ngoài trang đăng nhập
        client = pool.add_client(
            "Web", user_pool_client_name="rop-web", generate_secret=False, prevent_user_existence_errors=True, auth_flows=cognito.AuthFlow(user_srp=False),
            supported_identity_providers=[cognito.UserPoolClientIdentityProvider.COGNITO],
            id_token_validity=SESSION, access_token_validity=Duration.minutes(5), refresh_token_validity=SESSION,       # hạn của ID token không được dài hơn refresh token; trang web không giữ refresh token
            o_auth=cognito.OAuthSettings(flows=cognito.OAuthFlows(authorization_code_grant=True), scopes=[cognito.OAuthScope.OPENID],
                                         callback_urls=[back], logout_urls=[back]))
        return pool, client

    def api(self, api, pool, client, auth_domain, bucket_name, vector_search, rate):
        role = iam.Role.from_role_name(self, "ApiRole", "rop-api", mutable=True)
        queue = "rop-inference"                                        # tên hàng đợi của RopInference
        fn = lambda_.Function(
            self, "ApiFunction", function_name="rop-api", runtime=lambda_.Runtime.PYTHON_3_12, architecture=lambda_.Architecture.X86_64,
            handler="services.api.lambda_handler.handler", role=role, timeout=Duration.seconds(TIMEOUT_S), memory_size=1024,
            code=lambda_.Code.from_asset(os.path.join(ROOT, "services", "api"), asset_hash_type=cdk.AssetHashType.CUSTOM, asset_hash=code_hash(), bundling=bundling(ApiBundle())),
            log_group=logs.LogGroup(self, "ApiLogs", log_group_name="/aws/lambda/rop-api", retention=logs.RetentionDays.TWO_WEEKS, removal_policy=RemovalPolicy.DESTROY),
            environment={"MONGO_URI_PARAM": "/rop/api/mongo_uri", "API_TOKEN_SECRET_PARAM": "/rop/api/token_secret", "REDIS_URL_PARAM": "/rop/redis/url",
                         "MONGO_DB": "rop_ops", "BUCKET": bucket_name, "QUEUE_URL": f"https://sqs.{Aws.REGION}.{Aws.URL_SUFFIX}/{Aws.ACCOUNT_ID}/{queue}",
                         "VECTOR_SEARCH": vector_search, "COGNITO_CLIENT_ID": client.user_pool_client_id, "COGNITO_DOMAIN": auth_domain})
        ack(fn, "AwsSolutions-L1", "Ghim Python 3.12 cho khớp wheel đã cài khi bundling (numpy, opendp, pymongo)")
        to_api = integrations.HttpLambdaIntegration("ToApi", fn)
        checked = authorizers.HttpJwtAuthorizer("CognitoIdToken", f"https://cognito-idp.{Aws.REGION}.amazonaws.com/{pool.user_pool_id}",
                                                jwt_audience=[client.user_pool_client_id])
        api.add_routes(path="/api/auth/token", methods=[apigw.HttpMethod.POST], integration=to_api, authorizer=checked)
        rest = api.add_routes(path="/api/{proxy+}", methods=[apigw.HttpMethod.ANY], integration=to_api)
        for r in rest:
            ack(r, "AwsSolutions-APIG4", "API tự kiểm token 15 phút và quyền ở mọi route; route đổi token thì có JWT authorizer")
        access = logs.LogGroup(self, "ApiAccess", log_group_name="/aws/apigateway/rop-api", retention=logs.RetentionDays.TWO_WEEKS, removal_policy=RemovalPolicy.DESTROY)
        # không ghi địa chỉ IP, query và người dùng vào nhật ký
        fields = {"at": "$context.requestTime", "id": "$context.requestId", "method": "$context.httpMethod", "route": "$context.routeKey", "status": "$context.status",
                  "ms": "$context.responseLatency", "auth": "$context.authorizer.error", "error": "$context.integrationErrorMessage"}
        apigw.CfnStage(self, "Stage", api_id=api.api_id, stage_name="$default", auto_deploy=True,
                       default_route_settings=apigw.CfnStage.RouteSettingsProperty(throttling_rate_limit=rate, throttling_burst_limit=2 * rate),
                       access_log_settings=apigw.CfnStage.AccessLogSettingsProperty(destination_arn=access.log_group_arn, format=self.to_json_string(fields)))
