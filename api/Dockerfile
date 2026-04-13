FROM python:3.11-slim
WORKDIR /app
RUN useradd -r -u 999 -m ptapi
COPY . /app
# Local monorepo package (uv.sources in pyproject is not read by pip).
RUN pip install -e /app/aispm/ --no-cache-dir && \
    pip install -e /app/storage/ --no-cache-dir && \
    pip install -e /app/api/ --no-cache-dir && \
    chown -R ptapi:ptapi /app
USER ptapi
EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
