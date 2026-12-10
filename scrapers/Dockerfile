FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN useradd --create-home --uid 10002 appuser \
 && mkdir -p /data/crawler-cache \
 && chown appuser:appuser /data/crawler-cache

WORKDIR /app

COPY pyproject.toml ./
RUN mkdir -p scrapers \
 && pip install --no-cache-dir . \
 && rm -rf scrapers

COPY scrapers ./scrapers
RUN pip install --no-cache-dir --no-deps .

USER appuser

ENTRYPOINT ["python", "-m", "scrapers"]
CMD ["--help"]
