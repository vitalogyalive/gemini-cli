---
name: llamaindex-rag
description: RAG (Retrieval-Augmented Generation) pipeline using LlamaIndex + Gemini. Use this skill when the user wants to index documents (PDFs, text files, code, web pages) and query them with semantic search, or when asked to build a knowledge base, search through local files intelligently, implement hybrid search (BM25 + embeddings), or connect Gemini to private data sources. Also triggers when the user mentions LlamaIndex, vector index, document embedding, or RAG pipeline.
---

# LlamaIndex RAG Skill

Integrates LlamaIndex with Gemini CLI to build RAG pipelines over private data.

## Quick Start

### 1. Setup (first time only)
```bash
bash scripts/setup.sh
```
Sets up a Python venv at `.venv/` and installs all dependencies.

### 2. Index documents
```bash
python scripts/index_docs.py --input ./data --output ./rag_index
```
Accepts any mix of PDFs, `.txt`, `.md`, `.py`, `.html` files. Persists the vector index to disk.

### 3. Query
```bash
python scripts/query_rag.py --index ./rag_index --query "What is the main architecture?"
```
Returns top-k results with sources. Supports `--mode hybrid` (default) or `--mode dense`.

### 4. Run as MCP server (persistent, for production)
```bash
python scripts/mcp_server.py --index ./rag_index
```
Exposes `index_documents` and `query_knowledge_base` as MCP tools callable by the agent.

---

## Key Parameters

| Script | Option | Default | Notes |
|---|---|---|---|
| `index_docs.py` | `--chunk-size` | 512 | tokens per chunk |
| `index_docs.py` | `--chunk-overlap` | 100 | overlap tokens |
| `index_docs.py` | `--model` | `gemini-2.0-flash` | LLM for metadata |
| `query_rag.py` | `--top-k` | 5 | retrieved chunks |
| `query_rag.py` | `--mode` | `hybrid` | `dense`, `hybrid` |
| `query_rag.py` | `--rerank` | false | enable LLM reranking |
| `mcp_server.py` | `--port` | stdio | MCP transport |

## Workflow for Building a Knowledge Base

1. Place documents in a folder (e.g., `./data/`)
2. Run `index_docs.py` — creates `./rag_index/`
3. Test queries with `query_rag.py`
4. For agent integration: run `mcp_server.py`, register in `.gemini/settings.json`

## MCP Registration

After starting the MCP server, register it so the agent can call it as a tool:

```json
// .gemini/settings.json → "mcpServers"
{
  "llamaindex-rag": {
    "command": "python",
    "args": ["scripts/mcp_server.py", "--index", "./rag_index"],
    "env": { "GOOGLE_API_KEY": "${GOOGLE_API_KEY}" }
  }
}
```

Then use the tools `mcp__llamaindex-rag__query_knowledge_base` and `mcp__llamaindex-rag__index_documents` directly.

## Architecture

```
User query
    ↓
query_rag.py
    ├── Embed query (text-embedding-004)
    ├── Dense retrieval (cosine similarity, top-20)
    ├── Sparse retrieval (BM25, top-20)      ← hybrid mode
    ├── Merge + deduplicate
    ├── [Optional] LLM rerank → top-5
    └── Gemini synthesizes answer
```

## Performance Tips

- **Chunk size 300–600** tokens = best precision
- **Hybrid mode** outperforms dense-only by ~15–20% on recall
- Enable `--rerank` only for critical queries (adds ~1s latency)
- Use `text-embedding-004` for embeddings (better than older models)
- See `references/config.md` for advanced Vertex AI setup
