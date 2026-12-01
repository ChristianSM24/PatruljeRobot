# Bygges fra repo-roden (se docker-compose.yml), så storage.py kan deles med ingest
FROM python:3.12-slim
WORKDIR /app
COPY dashboard/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY ingest/storage.py .
COPY dashboard/*.py .
COPY dashboard/templates templates
COPY dashboard/static static
RUN useradd --uid 10001 --no-create-home app && mkdir /data && chown app /data
USER 10001
EXPOSE 8000
# Én worker: login-spærringen og MQTT-forbindelsen ligger i hukommelsen
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "1", "--threads", "8", \
     "--access-logfile", "-", "wsgi:app"]
