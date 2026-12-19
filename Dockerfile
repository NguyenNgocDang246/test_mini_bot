FROM python:3.13-slim

# Logs go straight to stdout (docker logs / CI) instead of sitting in a buffer.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN useradd --create-home app && chown -R app /app
USER app

# One run: scrape -> upload delta -> exit (0 = success).
ENTRYPOINT ["python", "main.py"]
