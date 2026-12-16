FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    OLLAMA_BASE_URL=http://127.0.0.1:11434 \
    DATABASE_PATH=/app/data/processed/enterprise.db

WORKDIR /app
COPY requirements-lock.txt ./
RUN python -m pip install --no-cache-dir -r requirements-lock.txt \
    && python -m pip check \
    && groupadd --system --gid 10001 enterpriseiq \
    && useradd --system --uid 10001 --gid 10001 --no-create-home enterpriseiq \
    && mkdir -p data/raw data/processed \
    && chown -R 10001:10001 /app/data

COPY src/ ./src/
COPY configs/dataset.json ./configs/dataset.json
COPY docs/policies/*.md ./docs/policies/
COPY frontend/index.html frontend/styles.css frontend/dashboard.js ./frontend/

USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=20s --timeout=3s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=2).close()"]
CMD ["python", "-m", "uvicorn", "src.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
