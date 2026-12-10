FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN useradd --create-home --uid 10001 appuser

WORKDIR /app

COPY pyproject.toml ./
RUN mkdir -p app \
 && pip install --no-cache-dir . \
 && rm -rf app

COPY app ./app
RUN pip install --no-cache-dir --no-deps .

USER appuser

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
