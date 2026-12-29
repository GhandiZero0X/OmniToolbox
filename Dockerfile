FROM python:3.12-slim

LABEL org.opencontainers.image.source="https://github.com/GhandiZero0X/OmniToolbox" \
      org.opencontainers.image.description="OmniToolbox — All-in-one self-hosted media, PDF, image, archive, and utility suite" \
      org.opencontainers.image.licenses="MIT"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    FLASK_ENV=production \
    PORT=5000 \
    RATELIMIT_STORAGE_URI=memory:// \
    HOME=/home/appuser

ARG INSTALL_AI=0

RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg \
        ghostscript \
        libreoffice-writer \
        libreoffice-calc \
        libreoffice-impress \
        tesseract-ocr \
        tesseract-ocr-ind \
        p7zip-full \
        libglib2.0-0 \
        libgl1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt requirements-ai.txt ./
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt "gunicorn>=22.0,<24" \
    && if [ "${INSTALL_AI}" = "1" ]; then pip install --no-cache-dir -r requirements-ai.txt; fi

RUN useradd --create-home --shell /bin/bash appuser

COPY --chown=appuser:appuser . .

RUN mkdir -p /app/uploads /app/outputs /app/session \
    && chown -R appuser:appuser /app/uploads /app/outputs /app/session

USER appuser

EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.getenv('PORT', '5000') + '/api/system-status', timeout=4)"

CMD ["sh", "-c", "if [ -z \"${SECRET_KEY:-}\" ]; then export SECRET_KEY=\"$(python -c 'import secrets; print(secrets.token_hex(32))')\"; fi && exec gunicorn -w 1 --threads 4 --timeout 900 -b \"0.0.0.0:${PORT:-5000}\" run:app"]
