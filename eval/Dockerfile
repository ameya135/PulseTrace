FROM python:3.11-slim
WORKDIR /app
COPY . /app
RUN pip install "redis[asyncio]>=5.0" "scikit-learn>=1.4" "sentence-transformers>=2.7"
CMD ["python", "-m", "eval.main"]
