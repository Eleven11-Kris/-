FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY finmetrics ./finmetrics
COPY paper ./paper
COPY tutor ./tutor
COPY learning ./learning
COPY jf-system-v1.0 ./jf-system-v1.0
COPY workspace.py ./

RUN mkdir -p /app/data/uploads /app/data/runs /app/data/papers \
    /app/data/lineage /app/data/materials /app/data/samples \
    && chmod -R 777 /app/data

ENV FIN_STORE_PATH=/app/data/tutor.json \
    FIN_UPLOAD_DIR=/app/data/uploads \
    FIN_RUNS_DIR=/app/data/runs \
    FIN_PAPERS_DIR=/app/data/papers \
    FIN_LINEAGE_DIR=/app/data/lineage

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"

# 单 worker：learning.store 是单文件 JSON，开多进程会互相覆盖。
CMD ["sh", "-c", "mkdir -p /app/data/uploads /app/data/runs /app/data/papers /app/data/lineage /app/data/materials /app/data/samples && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
