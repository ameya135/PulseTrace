FROM python:3.11-slim
WORKDIR /app
COPY . /app
ENV PYTHONPATH=/app
RUN pip install --no-cache-dir -e /app/storage/ && \
    pip install --no-cache-dir -e /app/analyzer/
EXPOSE 8001
CMD ["python", "-m", "analyzer.main"]
