FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=UTC
WORKDIR /app

# Pinned Supercronic binary verified against its official GitHub release.
# https://github.com/aptible/supercronic/releases/tag/v0.2.52
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && curl -fsSL --retry 3 -o /usr/local/bin/supercronic \
       https://github.com/aptible/supercronic/releases/download/v0.2.52/supercronic-linux-amd64 \
    && echo 'ceb24d8f00dd413eae87e7ff0b3b10d065acbf98  /usr/local/bin/supercronic' | sha1sum -c - \
    && chmod +x /usr/local/bin/supercronic

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY pipeline/ ./pipeline/
COPY healer/ ./healer/
# Strict, human-reviewed data-only mapping rules.
COPY repairs/ ./repairs/
COPY scripts/ ./scripts/
COPY observability/ ./observability/
COPY notify/ ./notify/
COPY ops/ ./ops/
COPY tests/fixtures/ ./tests/fixtures/
ENTRYPOINT ["python", "-m", "pipeline.run"]
