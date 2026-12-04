FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATABASE_PATH=/data/rental.sqlite3
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --system rental && mkdir /data && chown rental /data
COPY app ./app
USER rental
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
