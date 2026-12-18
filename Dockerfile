# syntax=docker/dockerfile:1
# Core image: API + foundation only. ML/OCR extras are added in later phases via
#   --build-arg EXTRAS="parsing,nlp"   (Tesseract also needs: apt-get install tesseract-ocr)

FROM python:3.11-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

FROM base AS builder
ARG EXTRAS=""
WORKDIR /build
COPY pyproject.toml README.md ./
COPY src ./src
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --upgrade pip \
 && if [ -n "$EXTRAS" ]; then /opt/venv/bin/pip install ".[${EXTRAS}]"; else /opt/venv/bin/pip install .; fi

FROM base AS runtime
RUN useradd --create-home --uid 10001 ats
COPY --from=builder /opt/venv /opt/venv
WORKDIR /app
COPY config ./config
ENV PATH="/opt/venv/bin:$PATH" \
    ATS_ENVIRONMENT=production \
    ATS_HOST=0.0.0.0 \
    ATS_PORT=8000 \
    ATS_SCORING_CONFIG_DIR=/app/config/scoring \
    ATS_MODEL_CACHE_DIR=/app/.models \
    ATS_TEMP_DIR=/tmp
USER ats
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"
CMD ["python", "-m", "ats_engine"]
