FROM python:3.11-slim
WORKDIR /app
COPY . .
RUN pip install -e ".[dev]"
EXPOSE 4317 4318
CMD ["python", "-m", "uvicorn", "collector.placeholder.main:app", "--host", "0.0.0.0", "--port", "4318"]
