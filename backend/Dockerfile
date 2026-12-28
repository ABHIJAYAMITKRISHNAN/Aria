# Aria backend: FastAPI + uvicorn. Render / Railway inject $PORT.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app
COPY data ./data

# Run as an unprivileged user; SQLite lives in /app/var unless DATABASE_PATH is set.
RUN useradd --create-home aria && mkdir -p /app/var && chown aria /app/var
USER aria
ENV DATABASE_PATH=/app/var/aura.db

EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
