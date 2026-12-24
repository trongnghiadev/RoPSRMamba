# Build từ gốc repo: docker build -f services/inference/Dockerfile -t rop-inference:0.1 .
FROM public.ecr.aws/lambda/python:3.12@sha256:ac81fb445707cc12a7779355c6665683dbe1b52df528b67d87965cce11726fc1
COPY services/inference/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && rm /tmp/requirements.txt
COPY spark/__init__.py ${LAMBDA_TASK_ROOT}/spark/
COPY spark/preprocess/__init__.py spark/preprocess/transform.py ${LAMBDA_TASK_ROOT}/spark/preprocess/
COPY spark/qc/__init__.py spark/qc/measure.py ${LAMBDA_TASK_ROOT}/spark/qc/
COPY spark/drift/__init__.py spark/drift/online.py ${LAMBDA_TASK_ROOT}/spark/drift/
COPY services/__init__.py ${LAMBDA_TASK_ROOT}/services/
COPY services/inference/__init__.py services/inference/models.py services/inference/gradcam.py services/inference/worker.py services/inference/drift.py services/inference/live.py services/inference/handler.py ${LAMBDA_TASK_ROOT}/services/inference/
# ONNX Runtime bản phát hành gửi telemetry về Microsoft khi mở session; tắt bằng biến này, gọi API không đủ.
ENV ORT_DISABLE_TELEMETRY=1
# cache Redis dùng chung với API
COPY services/api/__init__.py ${LAMBDA_TASK_ROOT}/services/api/
COPY services/api/app/__init__.py services/api/app/cache.py services/api/app/locks.py ${LAMBDA_TASK_ROOT}/services/api/app/
CMD ["services.inference.handler.lambda_handler"]
