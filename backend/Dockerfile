# Build from the repository root so the engines are included:
#   docker build -f backend/Dockerfile -t chief-backend .
#   docker run -p 8080:8080 -v "$PWD/kit/Mira/data:/data:ro" -v "$PWD/kit/Renewal/data:/renewal-data:ro" chief-backend
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    ENGINE_DIR=/app/engine \
    MIRA_DATA=/data \
    RENEWAL_DIR=/app/renewal \
    RENEWAL_DATA=/renewal-data

WORKDIR /app

COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt

COPY engine ./engine
COPY renewal/renew ./renewal/renew
COPY backend/app ./backend/app

RUN useradd --create-home --uid 1000 appuser && chown -R appuser /app
USER appuser

WORKDIR /app/backend
EXPOSE 8080
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
