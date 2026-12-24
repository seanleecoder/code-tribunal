FROM python:3.15.3-slim-trixie@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a

# Test-only packaging marker with no production runtime behavior; checkout-based tests must not override it.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/opt/ai-review/src \
    AI_REVIEW_PACKAGED_RUNTIME=1 \
    SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt \
    REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates git \
    && rm -rf /var/lib/apt/lists/*

# The constraints are needed only by this install, so they are mounted, not shipped.
RUN --mount=type=bind,source=ai-review/images/python-constraints.txt,target=/tmp/python-constraints.txt \
    python -m pip install --no-cache-dir --constraint /tmp/python-constraints.txt --upgrade pip \
    && python -m pip install --no-cache-dir \
      --constraint /tmp/python-constraints.txt \
      jsonschema PyYAML requests

COPY LICENSE /opt/ai-review/LICENSE
COPY ai-review/adapters /opt/ai-review/adapters
COPY ai-review/config /opt/ai-review/config
COPY ai-review/prompts /opt/ai-review/prompts
COPY ai-review/rules /opt/ai-review/rules
COPY ai-review/schemas /opt/ai-review/schemas
COPY ai-review/src/ai_review /opt/ai-review/src/ai_review

RUN chmod +x /opt/ai-review/adapters/*.sh \
    && python -m compileall -q /opt/ai-review/src

WORKDIR /workspace
