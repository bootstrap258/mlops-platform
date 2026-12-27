FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app/application/backend/server

WORKDIR /app

COPY requirements.txt /app/application/backend/requirements.txt

RUN pip install --no-cache-dir \
    -r /app/application/backend/requirements.txt

COPY server /app/application/backend/server

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
