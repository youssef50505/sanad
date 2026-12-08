# syntax=docker/dockerfile:1
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    SANAD_HOST=0.0.0.0 \
    SANAD_PORT=8765 \
    SANAD_REPO=/repo

# git is the only runtime dependency: sanad shells out to it and reads nothing else.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY sanad ./sanad
RUN pip install . && rm -rf /app/sanad

RUN useradd --uid 10001 --create-home sanad
USER sanad

EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/healthz', timeout=2)"

ENTRYPOINT ["sanad"]
CMD ["serve"]
