# syntax=docker/dockerfile:1
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN pip install --no-cache-dir "boto3>=1.40,<2" "cryptography>=45,<47"

COPY scripts/local/provision.py /app/provision.py

ENTRYPOINT ["python", "/app/provision.py"]
