FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATABASE_PATH=/data/links.db PYTHONPATH=/app/src
WORKDIR /app

COPY requirements/server.txt requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY migrations ./migrations
COPY public ./public
COPY src/snip ./src/snip

# run as a normal user, not root
RUN useradd --create-home snip && mkdir /data && chown snip /data
USER snip
VOLUME /data

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/healthz')"
CMD ["uvicorn", "snip.server:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
