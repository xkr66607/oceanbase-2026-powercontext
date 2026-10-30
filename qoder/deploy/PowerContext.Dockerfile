FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    POWERCONTEXT_HOME=/data \
    POWERCONTEXT_SERVER_HTTP_HOST=0.0.0.0 \
    POWERCONTEXT_SERVER_HTTP_PORT=8000 \
    POWERCONTEXT_SERVER_DATABASE_KIND=sqlite \
    POWERCONTEXT_SERVER_MCP_ENABLED=false \
    POWERCONTEXT_SERVER_DASHBOARD_ENABLED=false \
    POWERCONTEXT_SERVER_ACCESS_MODE=disabled \
    POWERCONTEXT_SERVER_LOGGING_LEVEL=INFO

RUN pip install --upgrade pip && \
    pip install "powercontext[builtin,server,cli]==1.4.1"

VOLUME ["/data"]
EXPOSE 8000

CMD ["powercontext", "server", "run", "--no-env-file", "--host", "0.0.0.0", "--port", "8000"]