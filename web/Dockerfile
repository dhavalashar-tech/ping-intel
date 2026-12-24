# Build from the repo's top folder:  docker build -f web/Dockerfile -t ping-intel .
FROM python:3.13-slim
WORKDIR /app
COPY web/requirements.txt web/requirements.txt
RUN pip install --no-cache-dir -r web/requirements.txt
COPY tools tools
COPY web web
RUN useradd -m app && mkdir -p /data && chown app /data
USER app
ENV DATA_DIR=/data MPLCONFIGDIR=/tmp/mpl
VOLUME /data
EXPOSE 8000
# One worker on purpose: background runs live inside this process.
CMD ["uvicorn", "web.server.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
