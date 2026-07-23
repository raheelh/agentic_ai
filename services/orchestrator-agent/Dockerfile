# Build context is the repo root (see docker-compose.yml / CI build steps)
# so this Dockerfile can pull in shared/ alongside the service's own code.
FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY shared /app/shared
RUN pip install -e /app/shared

COPY services/orchestrator-agent/requirements.txt /app/service-requirements.txt
RUN pip install -r /app/service-requirements.txt

COPY services/orchestrator-agent/orchestrator_app /app/orchestrator_app
COPY scripts /app/scripts

RUN addgroup --system savora && adduser --system --ingroup savora savora
USER savora

EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health', timeout=2).status==200 else 1)"

CMD ["uvicorn", "orchestrator_app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
