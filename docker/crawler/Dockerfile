# Modern Python 3 + Java runtime shell for revived Harta Politicii crawlers.
# Note: legacy scripts in python/src/ were written for Python 2 and should be
# ported to Python 3 as each crawler is revived.
FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      openjdk-17-jre-headless \
      default-mysql-client \
      curl \
      ca-certificates \
 && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir \
      requests \
      beautifulsoup4 \
      lxml \
      pymysql \
      pillow

WORKDIR /workspace
CMD ["bash"]
