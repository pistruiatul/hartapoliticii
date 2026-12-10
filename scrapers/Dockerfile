FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN useradd --create-home --uid 10002 appuser \
 && mkdir -p /data/crawler-cache \
 && chown appuser:appuser /data/crawler-cache

WORKDIR /app

COPY pyproject.toml ./
COPY scrapers ./scrapers

RUN pip install --no-cache-dir .

USER appuser

ENTRYPOINT ["python", "-m", "scrapers"]
CMD ["--help"]
