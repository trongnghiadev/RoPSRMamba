# AWS CDK (Python) cho infra/. Node chỉ để chạy CLI cdk.
FROM node:22.12.0-slim AS node

FROM python:3.12.8-slim
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && npm install -g aws-cdk@2.1151.0 \
 && pip install --no-cache-dir aws-cdk-lib==2.279.0 constructs==10.8.1 cdk-nag==3.1.0 pytest==8.3.4
ENV CDK_DISABLE_VERSION_CHECK=1 JSII_SILENCE_WARNING_UNTESTED_NODE_VERSION=1
WORKDIR /work/infra
