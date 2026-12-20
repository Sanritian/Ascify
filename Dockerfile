FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Free fonts only: DejaVu for latin glyphs, Noto Sans CJK for Chinese, Japanese
# and Korean. Nothing proprietary is copied from the source repository.
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 10001 ascify \
    && useradd --uid 10001 --gid ascify --no-create-home --shell /usr/sbin/nologin ascify

COPY --chown=ascify:ascify ascify ./ascify
COPY --chown=ascify:ascify static ./static

# Build-time checks: both alphabets must build a ramp and render from the
# fonts installed above, so a broken image never reaches `docker compose up`.
RUN python -c "from ascify import engine; engine.build_ramp('english', 'complex'); engine.build_ramp('chinese', 'simple')"

USER ascify
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"
CMD ["uvicorn", "ascify.app:app", "--host", "0.0.0.0", "--port", "8000"]
