# OmniRouter API server. Runs on Google Cloud Run, Render, Fly.io, Railway or any Docker host.
# Secrets are never baked in: provide them as environment variables at deploy time (see docs/deployment.md).
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8080

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

# Only the server package is needed at runtime
COPY serverRouter ./serverRouter
# Readable by the non-root user even if the checkout was made under a strict umask
RUN chmod -R a+rX /app

RUN useradd --create-home --uid 10001 omni
USER omni

EXPOSE 8080

# Hosts pass the listening port in $PORT. Exactly one process (hosts such as Render set WEB_CONCURRENCY,
# which uvicorn would otherwise use as its worker count): the Firestore key listener runs in it.
CMD ["sh", "-c", "exec uvicorn serverRouter.router:app --host 0.0.0.0 --port \"${PORT}\" --workers 1"]
