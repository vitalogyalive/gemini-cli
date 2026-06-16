#!/usr/bin/env python3
"""
LlamaIndex RAG — MCP Server

Exposes two tools over the Model Context Protocol (stdio transport):
  - index_documents   : index a directory into the vector store
  - query_knowledge_base : semantic/hybrid query with source citations

Start with:
  python mcp_server.py --index ./rag_index

Register in .gemini/settings.json → mcpServers:
  {
    "llamaindex-rag": {
      "command": "python",
      "args": ["/path/to/mcp_server.py", "--index", "./rag_index"]
    }
  }
"""

import argparse
import asyncio
import json
import os
import sys
from typing import Any

# --- Lazy LlamaIndex globals (loaded on first use) ---
_index = None
_settings_initialised = False


def _init_llama_settings(api_key: str, model: str, embed_model: str) -> None:
    global _settings_initialised
    if _settings_initialised:
        return
    from llama_index.core import Settings
    from llama_index.llms.google_genai import GoogleGenAI
    from llama_index.embeddings.google_genai import GoogleGenAIEmbedding

    Settings.llm = GoogleGenAI(model=model, api_key=api_key, max_retries=3)
    Settings.embed_model = GoogleGenAIEmbedding(model_name=embed_model, api_key=api_key)
    _settings_initialised = True


def _load_index(index_dir: str):
    global _index
    if _index is not None:
        return _index
    from llama_index.core import StorageContext, load_index_from_storage
    storage_context = StorageContext.from_defaults(persist_dir=index_dir)
    _index = load_index_from_storage(storage_context)
    return _index


def _do_index(input_path: str, output_dir: str, chunk_size: int, chunk_overlap: int) -> str:
    global _index
    from llama_index.core import (
        VectorStoreIndex, SimpleDirectoryReader, StorageContext
    )
    from llama_index.core.node_parser import SentenceSplitter

    if not os.path.exists(input_path):
        return f"ERROR: input path not found: {input_path}"

    reader_kwargs: dict[str, Any] = {}
    if os.path.isdir(input_path):
        reader_kwargs = {
            "required_exts": [".txt", ".md", ".pdf", ".py", ".ts", ".js", ".html"],
            "recursive": True,
        }

    documents = SimpleDirectoryReader(
        input_dir=input_path if os.path.isdir(input_path) else None,
        input_files=[input_path] if os.path.isfile(input_path) else None,
        **reader_kwargs,
    ).load_data()

    splitter = SentenceSplitter(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    nodes = splitter.get_nodes_from_documents(documents)

    os.makedirs(output_dir, exist_ok=True)
    storage_context = StorageContext.from_defaults()
    _index = VectorStoreIndex(nodes, storage_context=storage_context)
    _index.storage_context.persist(persist_dir=output_dir)

    return f"Success: indexed {len(documents)} document(s) into {len(nodes)} chunks → saved to {output_dir}"


def _do_query(query: str, index_dir: str, top_k: int, mode: str) -> dict[str, Any]:
    index = _load_index(index_dir)

    if mode == "hybrid":
        from llama_index.core.retrievers import VectorIndexRetriever
        from llama_index.core.query_engine import RetrieverQueryEngine

        dense = VectorIndexRetriever(index=index, similarity_top_k=top_k * 2)
        try:
            from llama_index.retrievers.bm25 import BM25Retriever
            from llama_index.core.retrievers import QueryFusionRetriever
            nodes = list(index.docstore.docs.values())
            bm25 = BM25Retriever.from_defaults(nodes=nodes, similarity_top_k=top_k * 2)
            retriever = QueryFusionRetriever(
                retrievers=[dense, bm25],
                similarity_top_k=top_k,
                num_queries=1,
                mode="reciprocal_rerank",
            )
        except ImportError:
            retriever = dense
        engine = RetrieverQueryEngine.from_args(retriever=retriever)
    else:
        engine = index.as_query_engine(similarity_top_k=top_k)

    response = engine.query(query)

    sources = []
    if hasattr(response, "source_nodes"):
        for node in response.source_nodes:
            meta = node.node.metadata or {}
            sources.append({
                "file": meta.get("file_name", meta.get("source", "unknown")),
                "score": round(node.score, 4) if node.score else None,
                "preview": node.node.text[:300].replace("\n", " "),
            })

    return {"answer": str(response), "sources": sources, "mode": mode}


# ---------------------------------------------------------------------------
# MCP server implementation (stdio transport, JSON-RPC 2.0)
# ---------------------------------------------------------------------------

def _jsonrpc(id_: Any, result: Any) -> str:
    return json.dumps({"jsonrpc": "2.0", "id": id_, "result": result})


def _jsonrpc_error(id_: Any, code: int, message: str) -> str:
    return json.dumps({"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}})


TOOLS = [
    {
        "name": "index_documents",
        "description": "Index a local directory or file into the RAG vector store.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_path": {"type": "string", "description": "Directory or file path to index"},
                "output_dir": {"type": "string", "description": "Where to persist the index", "default": "./rag_index"},
                "chunk_size": {"type": "integer", "description": "Tokens per chunk", "default": 512},
                "chunk_overlap": {"type": "integer", "description": "Overlap tokens", "default": 100},
            },
            "required": ["input_path"],
        },
    },
    {
        "name": "query_knowledge_base",
        "description": "Query the indexed knowledge base with semantic + hybrid search. Returns an answer and source citations.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Question or search query"},
                "top_k": {"type": "integer", "description": "Number of chunks to retrieve", "default": 5},
                "mode": {"type": "string", "enum": ["dense", "hybrid"], "default": "hybrid"},
            },
            "required": ["query"],
        },
    },
]


async def handle_request(request: dict, index_dir: str, model: str, embed_model: str) -> str:
    method = request.get("method", "")
    req_id = request.get("id")

    if method == "initialize":
        return _jsonrpc(req_id, {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "llamaindex-rag", "version": "1.0.0"},
        })

    if method == "tools/list":
        return _jsonrpc(req_id, {"tools": TOOLS})

    if method == "tools/call":
        params = request.get("params", {})
        tool_name = params.get("name", "")
        args = params.get("arguments", {})

        api_key = os.environ.get("GOOGLE_API_KEY", "")
        if not api_key:
            return _jsonrpc_error(req_id, -32603, "GOOGLE_API_KEY not set")

        try:
            _init_llama_settings(api_key, model, embed_model)

            if tool_name == "index_documents":
                text = _do_index(
                    input_path=args["input_path"],
                    output_dir=args.get("output_dir", index_dir),
                    chunk_size=args.get("chunk_size", 512),
                    chunk_overlap=args.get("chunk_overlap", 100),
                )
                return _jsonrpc(req_id, {"content": [{"type": "text", "text": text}]})

            if tool_name == "query_knowledge_base":
                result = _do_query(
                    query=args["query"],
                    index_dir=index_dir,
                    top_k=args.get("top_k", 5),
                    mode=args.get("mode", "hybrid"),
                )
                text = f"{result['answer']}\n\nSources:\n"
                for i, s in enumerate(result["sources"], 1):
                    score = f" (score={s['score']})" if s["score"] else ""
                    text += f"  [{i}] {s['file']}{score}\n      {s['preview']}\n"
                return _jsonrpc(req_id, {"content": [{"type": "text", "text": text}]})

            return _jsonrpc_error(req_id, -32601, f"Unknown tool: {tool_name}")

        except Exception as exc:
            return _jsonrpc_error(req_id, -32603, str(exc))

    if method == "notifications/initialized":
        return ""

    return _jsonrpc_error(req_id, -32601, f"Unknown method: {method}")


async def serve(index_dir: str, model: str, embed_model: str) -> None:
    loop = asyncio.get_event_loop()
    reader = asyncio.StreamReader()
    protocol = asyncio.StreamReaderProtocol(reader)
    await loop.connect_read_pipe(lambda: protocol, sys.stdin)
    w_transport, w_protocol = await loop.connect_write_pipe(asyncio.BaseProtocol, sys.stdout)
    writer = asyncio.StreamWriter(w_transport, w_protocol, reader, loop)

    while True:
        try:
            line = await reader.readline()
            if not line:
                break
            request = json.loads(line.decode())
            response = await handle_request(request, index_dir, model, embed_model)
            if response:
                writer.write((response + "\n").encode())
                await writer.drain()
        except (json.JSONDecodeError, Exception) as e:
            err = _jsonrpc_error(None, -32700, str(e))
            writer.write((err + "\n").encode())
            await writer.drain()


def main():
    parser = argparse.ArgumentParser(description="LlamaIndex RAG MCP server (stdio)")
    parser.add_argument("--index", default="./rag_index", help="Persisted index directory")
    parser.add_argument("--model", default="gemini-2.0-flash", help="Gemini LLM model")
    parser.add_argument("--embed-model", default="text-embedding-004", help="Embedding model")
    args = parser.parse_args()

    print(f"LlamaIndex RAG MCP server ready (index={args.index})", file=sys.stderr)
    asyncio.run(serve(args.index, args.model, args.embed_model))


if __name__ == "__main__":
    main()
