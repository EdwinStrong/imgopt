# syntax=docker/dockerfile:1
# Reproducible AL2023 build for the local OCR CLI. Building inside AL2023 keeps
# the binary at GLIBC_2.34 instead of inheriting GLIBC_2.35 from Debian.
FROM amazonlinux:2023 AS base

ARG ORT_VERSION=1.28.0
ARG ORT_WHEEL_URL=https://files.pythonhosted.org/packages/f3/17/4e5ecd8764f87573c495d834ce79e61ecca47f7a01d1e444a606e570edcb/onnxruntime-1.28.0-cp311-cp311-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl
ARG ORT_WHEEL_SHA256=a166b78ee04f3a37fa1ef82034b6a3ce96d9684e582d4d30b296de83e9998bb5
ARG PDFIUM_URL=https://github.com/run-llama/pdfium-binaries/releases/download/chromium%2F8172/pdfium-linux-x64.tgz
ARG PDFIUM_SHA256=8562f2b56bff77b1a9f559807fb4133a3897d5228973b3593cf56fc537c3cb8d

RUN dnf install -y \
      binutils \
      ca-certificates \
      findutils \
      gcc \
      gcc-c++ \
      gzip \
      make \
      openssl-devel \
      pkg-config \
      tar \
      unzip \
      which \
  && dnf clean all

ENV RUSTUP_HOME=/opt/rustup \
    CARGO_HOME=/opt/cargo \
    PATH=/opt/cargo/bin:/usr/local/bin:/usr/bin:/bin

RUN curl -fsSL https://sh.rustup.rs -o /tmp/rustup.sh \
  && sh /tmp/rustup.sh -y --default-toolchain 1.100.0 --profile minimal \
  && rm -f /tmp/rustup.sh

RUN mkdir -p /opt/onnxruntime/lib /tmp/ort \
  && curl -fsSL "$ORT_WHEEL_URL" -o /tmp/ort/onnxruntime.whl \
  && echo "$ORT_WHEEL_SHA256  /tmp/ort/onnxruntime.whl" | sha256sum -c - \
  && unzip -j /tmp/ort/onnxruntime.whl \
       'onnxruntime/capi/libonnxruntime.so.1.28.0' \
       'onnxruntime/capi/libonnxruntime_providers_shared.so' \
       -d /opt/onnxruntime/lib \
  && ln -s "libonnxruntime.so.$ORT_VERSION" /opt/onnxruntime/lib/libonnxruntime.so \
  && ln -s "libonnxruntime.so.$ORT_VERSION" /opt/onnxruntime/lib/libonnxruntime.so.1 \
  && rm -rf /tmp/ort

RUN mkdir -p /opt/pdfium /tmp/pdfium \
  && curl -fsSL "$PDFIUM_URL" -o /tmp/pdfium/pdfium.tgz \
  && echo "$PDFIUM_SHA256  /tmp/pdfium/pdfium.tgz" | sha256sum -c - \
  && tar -xzf /tmp/pdfium/pdfium.tgz -C /opt/pdfium \
  && strip --strip-unneeded /opt/pdfium/lib/libpdfium.so \
  && rm -rf /tmp/pdfium

ENV ORT_LIB_LOCATION=/opt/onnxruntime/lib \
    ORT_PREFER_DYNAMIC_LINK=1 \
    PDFIUM_LIB_PATH=/opt/pdfium/lib \
    PDFIUM_INCLUDE_PATH=/opt/pdfium/include

# Source-only stage: test and both release targets branch from here, so a test
# run does not have to build the release CLI or the Lambda first.
FROM base AS source

WORKDIR /src
COPY services/worker ./services/worker
WORKDIR /src/services/worker

# Test the OCR crates in the same AL2023/glibc environment as the Lambda.
# This catches the Debian/AL2023 mismatch that a Linux dev image can hide.
# The cache mount keeps the first run expensive and later runs fast.
# Usage: docker build --target test -f docker/ocr/Dockerfile .
FROM source AS test

ENV LD_LIBRARY_PATH=/opt/onnxruntime/lib:/opt/pdfium/lib

RUN --mount=type=cache,target=/opt/cargo/registry \
    --mount=type=cache,target=/src/services/worker/target \
    mkdir -p target/debug/examples target/debug/build/examples target/debug/build/deps \
  && cargo test --locked \
       -p imgopt-ocr-domain \
       -p imgopt-ocr \
       -p imgopt-ocr-cli \
       -p imgopt-ocr-lambda

FROM source AS cli

RUN --mount=type=cache,target=/opt/cargo/registry \
    --mount=type=cache,target=/src/services/worker/target \
    mkdir -p target/release/examples target/release/build/examples target/release/build/deps \
  && cargo build --locked --release -p imgopt-ocr-cli \
  && mkdir -p /out \
  && cp target/release/imgopt-ocr /out/ \
  && cp /opt/onnxruntime/lib/libonnxruntime.so.$ORT_VERSION /out/ \
  && cp /opt/onnxruntime/lib/libonnxruntime_providers_shared.so /out/ \
  && cp /opt/pdfium/lib/libpdfium.so /out/ \
  && ln -s "libonnxruntime.so.$ORT_VERSION" /out/libonnxruntime.so.1

# The OCR Lambda shares the same pinned native libraries but ships a
# `bootstrap` binary at the ZIP root instead of the CLI.
FROM source AS lambda

RUN --mount=type=cache,target=/opt/cargo/registry \
    --mount=type=cache,target=/src/services/worker/target \
    mkdir -p target/release/examples target/release/build/examples target/release/build/deps \
  && cargo build --locked --release -p imgopt-ocr-lambda \
  && mkdir -p /lambda \
  && cp target/release/bootstrap /lambda/ \
  && cp /opt/onnxruntime/lib/libonnxruntime.so.$ORT_VERSION /lambda/libonnxruntime.so.1 \
  && cp /opt/onnxruntime/lib/libonnxruntime_providers_shared.so /lambda/ \
  && cp /opt/pdfium/lib/libpdfium.so /lambda/

FROM amazonlinux:2023 AS runtime

RUN dnf install -y ca-certificates libgomp libstdc++ \
  && dnf clean all

COPY --from=cli /out/ /opt/ocr/

ENV PATH=/opt/ocr:${PATH} \
    LD_LIBRARY_PATH=/opt/ocr \
    PDFIUM_LIB_PATH=/opt/ocr \
    OAR_HOME=/opt/ocr/models

ENTRYPOINT ["/opt/ocr/imgopt-ocr"]
CMD ["--help"]
