# syntax=docker/dockerfile:1
# Reproducible Linux build of the API artifact. Used when developing on Windows.
FROM python:3.14-slim AS build

RUN apt-get update \
  && apt-get install -y --no-install-recommends zip \
  && rm -rf /var/lib/apt/lists/*

WORKDIR /src
COPY requirements.txt .
RUN pip install --no-cache-dir --target /asset/python -r requirements.txt

COPY run.sh main.py ./
COPY src ./src
RUN chmod +x run.sh \
  && zip -qr /asset/api.zip run.sh main.py src python

FROM scratch
COPY --from=build /asset/api.zip /api.zip
