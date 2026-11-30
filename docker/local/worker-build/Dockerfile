# syntax=docker/dockerfile:1
FROM rust:1.98-bookworm

RUN apt-get update \
  && apt-get install -y --no-install-recommends musl-tools nasm zip \
  && rm -rf /var/lib/apt/lists/*

RUN rustup target add x86_64-unknown-linux-musl

WORKDIR /src
COPY services/worker ./services/worker

WORKDIR /src/services/worker
RUN cargo build --locked --release --target x86_64-unknown-linux-musl -p imgopt-lambda

RUN mkdir -p /worker \
  && cp target/x86_64-unknown-linux-musl/release/bootstrap /worker/bootstrap \
  && chmod +x /worker/bootstrap \
  && cd /worker \
  && zip -q /worker.zip bootstrap

CMD ["cp", "/worker.zip", "/out/worker.zip"]
