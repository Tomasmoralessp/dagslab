FROM python:3.13-slim-trixie

RUN apt-get update \
 && apt-get install -y --no-install-recommends openjdk-21-jre-headless procps curl \
 && rm -rf /var/lib/apt/lists/*

# The pyspark package ships Spark itself (jars and scripts); [connect] adds the client libraries.
# Spark 4.3 still warns on every job with pandas 3.
RUN pip install --no-cache-dir "pyspark[connect]==4.3.0" "pandas<3"
ENV SPARK_HOME=/usr/local/lib/python3.13/site-packages/pyspark

# Delta Lake is two jars.
RUN cd $SPARK_HOME/jars \
 && curl -fsSLO https://repo1.maven.org/maven2/io/delta/delta-spark_2.13/4.5.0/delta-spark_2.13-4.5.0.jar \
 && curl -fsSLO https://repo1.maven.org/maven2/io/delta/delta-storage/4.5.0/delta-storage-4.5.0.jar
COPY spark-defaults.conf $SPARK_HOME/conf/spark-defaults.conf

# Hadoop refuses to run as a uid without a name: create the one that owns your files.
ARG SPARK_UID=50000
RUN useradd --uid $SPARK_UID --gid 0 --create-home spark
USER spark
