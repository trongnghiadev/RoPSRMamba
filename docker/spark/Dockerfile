FROM apache/spark:3.5.3-scala2.12-java17-python3-ubuntu

USER root
# Jar ghim phiên bản: MongoDB Spark Connector 10.4 (+ driver Java) và Iceberg 1.6.
ARG MAVEN=https://repo1.maven.org/maven2
RUN set -eux; cd /opt/spark/jars; \
    for j in \
      org/mongodb/spark/mongo-spark-connector_2.12/10.4.0/mongo-spark-connector_2.12-10.4.0.jar \
      org/mongodb/mongodb-driver-sync/5.1.4/mongodb-driver-sync-5.1.4.jar \
      org/mongodb/mongodb-driver-core/5.1.4/mongodb-driver-core-5.1.4.jar \
      org/mongodb/bson/5.1.4/bson-5.1.4.jar \
      org/mongodb/bson-record-codec/5.1.4/bson-record-codec-5.1.4.jar \
      org/apache/iceberg/iceberg-spark-runtime-3.5_2.12/1.6.1/iceberg-spark-runtime-3.5_2.12-1.6.1.jar ; \
    do curl -fsSLO "$MAVEN/$j"; done

RUN pip install --no-cache-dir pyarrow==17.0.0 pandas==2.2.3 pymongo==4.10.1 \
    pytest==8.3.4 nbconvert==7.16.4 nbformat==5.10.4 ipykernel==6.29.5 pyyaml==6.0.2 openpyxl==3.1.5 duckdb==1.1.3 polars==1.17.1 psutil==6.1.1 \
    opencv-python-headless==4.10.0.84

COPY spark-defaults.conf /opt/spark/conf/spark-defaults.conf
ENV PATH="/opt/spark/bin:${PATH}" PYSPARK_PYTHON=python3
RUN mkdir -p /warehouse && chown spark /warehouse
USER spark
