#!/usr/bin/env bash
# Install the pinned native libraries used by the OCR crates.
#
# Usage:
#   bash scripts/ocr/setup-native-libs.sh [DEST]
#
# Progress goes to stderr; stdout is a KEY=VALUE block suitable for
# $GITHUB_ENV. The caller must also create the ort-sys target directories
# (`target/debug/examples`, `target/debug/build/{examples,deps}`) before
# building, because oar-ocr enables ort/copy-dylibs.
set -euo pipefail

ORT_VERSION="1.28.0"
ORT_WHEEL_URL="https://files.pythonhosted.org/packages/f3/17/4e5ecd8764f87573c495d834ce79e61ecca47f7a01d1e444a606e570edcb/onnxruntime-1.28.0-cp311-cp311-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl"
ORT_WHEEL_SHA256="a166b78ee04f3a37fa1ef82034b6a3ce96d9684e582d4d30b296de83e9998bb5"
PDFIUM_URL="https://github.com/run-llama/pdfium-binaries/releases/download/chromium%2F8172/pdfium-linux-x64.tgz"
PDFIUM_SHA256="8562f2b56bff77b1a9f559807fb4133a3897d5228973b3593cf56fc537c3cb8d"

DEST="${1:-${HOME}/.cache/imgopt-ocr-native}"
ORT_DIR="${DEST}/onnxruntime"
PDFIUM_DIR="${DEST}/pdfium"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "${TMP_DIR}"' EXIT

log() {
    echo "[ocr-native] $*" >&2
}

mkdir -p "${ORT_DIR}/lib" "${PDFIUM_DIR}" "${TMP_DIR}"

log "downloading ONNX Runtime ${ORT_VERSION}"
curl -fsSL "${ORT_WHEEL_URL}" -o "${TMP_DIR}/onnxruntime.whl"
echo "${ORT_WHEEL_SHA256}  ${TMP_DIR}/onnxruntime.whl" | sha256sum -c - >&2
unzip -j "${TMP_DIR}/onnxruntime.whl" \
    'onnxruntime/capi/libonnxruntime.so.1.28.0' \
    'onnxruntime/capi/libonnxruntime_providers_shared.so' \
    -d "${ORT_DIR}/lib" >&2
ln -sf "libonnxruntime.so.${ORT_VERSION}" "${ORT_DIR}/lib/libonnxruntime.so"
ln -sf "libonnxruntime.so.${ORT_VERSION}" "${ORT_DIR}/lib/libonnxruntime.so.1"

log "downloading PDFium"
curl -fsSL "${PDFIUM_URL}" -o "${TMP_DIR}/pdfium.tgz"
echo "${PDFIUM_SHA256}  ${TMP_DIR}/pdfium.tgz" | sha256sum -c - >&2
tar -xzf "${TMP_DIR}/pdfium.tgz" -C "${PDFIUM_DIR}"

cat <<EOF
ORT_LIB_LOCATION=${ORT_DIR}/lib
ORT_PREFER_DYNAMIC_LINK=1
PDFIUM_LIB_PATH=${PDFIUM_DIR}/lib
PDFIUM_INCLUDE_PATH=${PDFIUM_DIR}/include
LD_LIBRARY_PATH=${ORT_DIR}/lib:${PDFIUM_DIR}/lib
EOF
