FROM python:3.11-slim
WORKDIR /app
COPY . /app
ENV PYTHONPATH=/app
RUN pip install --no-cache-dir \
    "redis[asyncio]>=5.0" \
    "sqlalchemy[asyncio]>=2.0" \
    "asyncpg>=0.29"
EXPOSE 8001
CMD ["python", "-m", "analyzer.main"]
