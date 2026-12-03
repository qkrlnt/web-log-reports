FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        fonts-dejavu-core libharfbuzz-subset0 libpango-1.0-0 libpangoft2-1.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY src/ ./src/
RUN python -m pip install --no-cache-dir .
COPY tests/fixtures/lab6_access.log ./tests/fixtures/lab6_access.log

CMD ["python", "-m", "uvicorn", "web_log_reports.main:app", "--host", "0.0.0.0", "--port", "8000", "--root-path", "/api"]
