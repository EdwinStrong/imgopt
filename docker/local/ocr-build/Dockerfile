# syntax=docker/dockerfile:1
# Development/test image for the local OCR crates. It pins the two native
# runtime libraries and leaves the workspace mounted at run time so Cargo.lock
# and test output stay on the host.
FROM rust:1.100-bookworm

ARG ORT_VERSION=1.28.0
ARG ORT_WHEEL_URL=https://files.pythonhosted.org/packages/f3/17/4e5ecd8764f87573c495d834ce79e61ecca47f7a01d1e444a606e570edcb/onnxruntime-1.28.0-cp311-cp311-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl
ARG ORT_WHEEL_SHA256=a166b78ee04f3a37fa1ef82034b6a3ce96d9684e582d4d30b296de83e9998bb5
ARG PDFIUM_URL=https://github.com/run-llama/pdfium-binaries/releases/download/chromium%2F8172/pdfium-linux-x64.tgz
ARG PDFIUM_SHA256=8562f2b56bff77b1a9f559807fb4133a3897d5228973b3593cf56fc537c3cb8d

RUN apt-get update \
  && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    libgomp1 \
    libssl-dev \
    pkg-config \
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

RUN mkdir -p /opt/pdfium /tmp/pdfium \
  && curl -fsSL "$PDFIUM_URL" -o /tmp/pdfium/pdfium.tgz \
  && echo "$PDFIUM_SHA256  /tmp/pdfium/pdfium.tgz" | sha256sum -c - \
  && tar -xzf /tmp/pdfium/pdfium.tgz -C /opt/pdfium \
  && rm -rf /tmp/pdfium

ENV ORT_LIB_LOCATION=/opt/onnxruntime/lib \
    ORT_PREFER_DYNAMIC_LINK=1 \
    PDFIUM_LIB_PATH=/opt/pdfium/lib \
    PDFIUM_INCLUDE_PATH=/opt/pdfium/include \
    LD_LIBRARY_PATH=/opt/onnxruntime/lib:/opt/pdfium/lib \
    CARGO_TERM_COLOR=always

WORKDIR /src/services/worker

CMD ["bash"]
