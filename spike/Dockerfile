# syntax=docker/dockerfile:1
FROM rust:1.100-bookworm

# ONNX Runtime 1.28.0 from the manylinux_2_28 PyPI wheel. The PyPI build targets
# glibc 2.28, so it also loads on Lambda AL2023 (glibc 2.34). The binaries that
# ort-sys downloads by default are built against glibc 2.38 and do not link on
# bookworm/AL2023; see docs/research/ocr-spike-2026-12.md.
ARG ORT_VERSION=1.28.0
ARG ORT_WHEEL_URL=https://files.pythonhosted.org/packages/f3/17/4e5ecd8764f87573c495d834ce79e61ecca47f7a01d1e444a606e570edcb/onnxruntime-1.28.0-cp311-cp311-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl
ARG ORT_WHEEL_SHA256=a166b78ee04f3a37fa1ef82034b6a3ce96d9684e582d4d30b296de83e9998bb5

RUN apt-get update \
  && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    libgomp1 \
    libssl-dev \
    pkg-config \
    poppler-utils \
    python3 \
    python3-pip \
    python3-venv \
    time \
    unzip \
  && rm -rf /var/lib/apt/lists/*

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

RUN python3 -m venv /opt/venv \
  && /opt/venv/bin/pip install --no-cache-dir img2pdf Pillow

ENV PATH="/opt/venv/bin:${PATH}" \
    OAR_HOME=/models \
    RUST_LOG=warn \
    LD_LIBRARY_PATH=/out

WORKDIR /src
COPY spike ./spike

WORKDIR /src/spike/ocr-bench
RUN --mount=type=cache,target=/usr/local/cargo/registry \
    --mount=type=cache,target=/src/spike/ocr-bench/target \
    mkdir -p target/release/examples target/release/build/examples target/release/build/deps \
  && ORT_LIB_LOCATION=/opt/onnxruntime/lib \
    ORT_PREFER_DYNAMIC_LINK=1 \
    cargo build --release \
  && mkdir -p /out \
  && cp target/release/imgopt-ocr-spike /out/ \
  && cp -L /opt/onnxruntime/lib/libonnxruntime.so.1.28.0 /out/ \
  && ln -s libonnxruntime.so.1.28.0 /out/libonnxruntime.so.1 \
  && cp /opt/onnxruntime/lib/libonnxruntime_providers_shared.so /out/

ENTRYPOINT ["/out/imgopt-ocr-spike"]
