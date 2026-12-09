#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UPSTREAM_DIR="${ROOT_DIR}/upstream"
mkdir -p "${UPSTREAM_DIR}"

clone_or_skip() {
  local name="$1"
  local url="$2"
  if [[ -d "${UPSTREAM_DIR}/${name}/.git" ]]; then
    echo "[ok] ${name} already cloned in upstream/${name}"
  else
    echo "[clone] ${url} -> upstream/${name}"
    git clone --depth 1 "${url}" "${UPSTREAM_DIR}/${name}"
  fi
}

clone_or_skip "PageIndex" "https://github.com/VectifyAI/PageIndex.git"
clone_or_skip "LightRAG" "https://github.com/HKUDS/LightRAG.git"
clone_or_skip "multi-modal-rag-with-colpali" "https://github.com/microsoft/multi-modal-rag-with-colpali.git"
clone_or_skip "HippoRAG" "https://github.com/OSU-NLP-Group/HippoRAG.git"
