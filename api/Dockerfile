FROM python:3.11-slim
WORKDIR /app
COPY . /app
RUN pip install -e /app/api/ --no-cache-dir
EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
