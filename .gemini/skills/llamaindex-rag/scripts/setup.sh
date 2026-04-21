#!/usr/bin/env bash
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(dirname "$SCRIPT_DIR")"
VENV_DIR="$ROOT_DIR/.venv"

echo "Setting up LlamaIndex RAG environment..."

if ! command -v python3 &>/dev/null; then
  echo "ERROR: python3 not found. Install Python 3.10+ first." >&2
  exit 1
fi

python3 -m venv "$VENV_DIR"
# shellcheck source=/dev/null
source "$VENV_DIR/bin/activate"

pip install --quiet --upgrade pip
pip install --quiet \
  "llama-index-core>=0.12" \
  "llama-index-llms-google-genai>=0.4" \
  "llama-index-embeddings-google-genai>=0.3" \
  "llama-index-postprocessor-flag-embedding-reranker" \
  "mcp>=1.0" \
  "rank-bm25>=0.2" \
  "nltk>=3.8"

python3 -c "import nltk; nltk.download('punkt', quiet=True); nltk.download('stopwords', quiet=True)"

echo "Setup complete. Activate with: source $VENV_DIR/bin/activate"
