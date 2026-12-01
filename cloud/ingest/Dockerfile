FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py .
# Kører ikke som root
RUN useradd --uid 10001 --no-create-home app && mkdir /data && chown app /data
USER 10001
EXPOSE 9101
CMD ["python", "-u", "ingest.py"]
