FROM python:3.11-slim
WORKDIR /app
COPY . /app
RUN pip install redis[asyncio]>=5.0
EXPOSE 8001
CMD ["python", "-m", "analyzer.main"]
