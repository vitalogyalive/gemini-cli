# LlamaIndex RAG — Configuration Reference

## Chunking Strategy

| Use case | chunk_size | chunk_overlap |
|---|---|---|
| Short Q&A, FAQ | 256–384 | 50 |
| General documents | 512 | 100 (default) |
| Long-form / narrative | 768–1024 | 150 |
| Code files | 384 | 64 |

Rule: overlap ≈ 15–20% of chunk size. Larger overlap = better context at chunk boundaries, more memory.

## Supported File Formats

Out-of-the-box via SimpleDirectoryReader:
- `.txt`, `.md`, `.rst` — plain text / Markdown
- `.pdf` — requires `pypdf` (`pip install pypdf`)
- `.py`, `.ts`, `.js`, `.go`, `.java` — source code
- `.html` — web pages (stripped)
- `.csv` — tabular data (each row = document)
- `.docx` — Word documents (requires `python-docx`)

## Retrieval Modes

### Dense (default for small corpora)
Pure embedding similarity. Fast, good for semantic similarity.
```bash
python scripts/query_rag.py --index ./rag_index --query "..." --mode dense
```

### Hybrid (recommended for production)
Combines BM25 (keyword) + dense (semantic) with Reciprocal Rank Fusion.
Outperforms dense-only by ~15–20% on recall for technical documents.
```bash
python scripts/query_rag.py --index ./rag_index --query "..." --mode hybrid
```

Requires: `pip install llama-index-retrievers-bm25`

## Reranking

LLMRerank sends top-20 chunks to Gemini for scoring, returns top-5. Adds ~1–2s latency.
Best for: precision-critical queries, long documents with similar chunks.

```bash
python scripts/query_rag.py --index ./rag_index --query "..." --rerank
```

## Vertex AI (Production / GCP)

Replace API key auth with Application Default Credentials:

```python
from llama_index.llms.google_genai import GoogleGenAI

llm = GoogleGenAI(
    model="gemini-2.0-flash",
    vertexai_config={
        "project": "my-gcp-project",
        "location": "us-central1",
    }
)
```

Set up ADC: `gcloud auth application-default login`

## Persistent Vector Stores (scale-out)

For corpora > 100k chunks, replace the default in-memory store:

### ChromaDB (local, free)
```python
import chromadb
from llama_index.vector_stores.chroma import ChromaVectorStore
from llama_index.core import StorageContext

client = chromadb.PersistentClient(path="./chroma_db")
collection = client.get_or_create_collection("my_docs")
vector_store = ChromaVectorStore(chroma_collection=collection)
storage_context = StorageContext.from_defaults(vector_store=vector_store)
index = VectorStoreIndex(nodes, storage_context=storage_context)
```

### Pinecone / Weaviate / pgvector
See LlamaIndex docs for each integration package.

## MCP Server — settings.json Registration

```json
{
  "mcpServers": {
    "llamaindex-rag": {
      "command": "python",
      "args": [
        "/absolute/path/to/.gemini/skills/llamaindex-rag/scripts/mcp_server.py",
        "--index", "./rag_index",
        "--model", "gemini-2.0-flash"
      ],
      "env": {
        "GOOGLE_API_KEY": "${GOOGLE_API_KEY}"
      },
      "timeout": 30000
    }
  }
}
```

After registration, the agent can call:
- `mcp__llamaindex-rag__index_documents`
- `mcp__llamaindex-rag__query_knowledge_base`

## Environment Variables

| Variable | Required | Description |
|---|---|---|
| `GOOGLE_API_KEY` | Yes (unless Vertex AI) | Gemini API key |
| `GOOGLE_CLOUD_PROJECT` | Vertex AI only | GCP project ID |
| `LLAMAINDEX_RAG_INDEX_DIR` | No | Override default index path |
| `LLAMAINDEX_RAG_MODEL` | No | Override default LLM model |
