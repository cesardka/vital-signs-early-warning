FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY dashboard ./dashboard
COPY eval ./eval
COPY tests ./tests

RUN mkdir -p /app/data

ENV PYTHONUNBUFFERED=1
ENV VITAL_DB_PATH=/app/data/vitals.db

EXPOSE 8000 8501

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
