#!/usr/bin/env python3
"""Query a persisted LlamaIndex RAG index with optional hybrid search and reranking."""
import argparse
import os
import sys
import json


def build_hybrid_engine(index, args):
    """Combine BM25 sparse retriever + dense vector retriever."""
    from llama_index.core.retrievers import VectorIndexRetriever
    from llama_index.core.query_engine import RetrieverQueryEngine
    from llama_index.core.postprocessor import SimilarityPostprocessor

    retrievers = []

    # Dense retriever
    dense = VectorIndexRetriever(index=index, similarity_top_k=args.top_k * 2)
    retrievers.append(("dense", dense))

    # BM25 sparse retriever (best-effort)
    try:
        from llama_index.retrievers.bm25 import BM25Retriever
        nodes = list(index.docstore.docs.values())
        if nodes:
            bm25 = BM25Retriever.from_defaults(nodes=nodes, similarity_top_k=args.top_k * 2)
            retrievers.append(("bm25", bm25))
    except ImportError:
        print("Note: BM25 not available; using dense-only (install llama-index-retrievers-bm25)")

    if len(retrievers) == 1:
        retriever = retrievers[0][1]
    else:
        from llama_index.core.retrievers import QueryFusionRetriever
        retriever = QueryFusionRetriever(
            retrievers=[r for _, r in retrievers],
            similarity_top_k=args.top_k,
            num_queries=1,
            mode="reciprocal_rerank",
        )

    postprocessors = [SimilarityPostprocessor(similarity_cutoff=0.0)]

    if args.rerank:
        try:
            from llama_index.core.postprocessor import LLMRerank
            postprocessors.append(LLMRerank(choice_batch_size=10, top_n=args.top_k))
            print("Reranking enabled (LLMRerank)")
        except ImportError:
            print("Note: LLMRerank not available; skipping rerank step")

    return RetrieverQueryEngine.from_args(
        retriever=retriever,
        node_postprocessors=postprocessors,
    )


def main():
    parser = argparse.ArgumentParser(description="Query a LlamaIndex RAG index")
    parser.add_argument("--index", default="./rag_index", help="Path to persisted index")
    parser.add_argument("--query", required=True, help="Question to ask")
    parser.add_argument("--top-k", type=int, default=5, help="Number of retrieved chunks")
    parser.add_argument("--mode", choices=["dense", "hybrid"], default="hybrid",
                        help="Retrieval mode")
    parser.add_argument("--rerank", action="store_true", help="Enable LLM reranking (slower)")
    parser.add_argument("--model", default="gemini-2.0-flash", help="Gemini model for synthesis")
    parser.add_argument("--embed-model", default="text-embedding-004", help="Embedding model")
    parser.add_argument("--json", action="store_true", help="Output JSON (for MCP / programmatic use)")
    args = parser.parse_args()

    api_key = os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        print("ERROR: GOOGLE_API_KEY not set.", file=sys.stderr)
        sys.exit(1)

    try:
        from llama_index.core import Settings, StorageContext, load_index_from_storage
        from llama_index.llms.google_genai import GoogleGenAI
        from llama_index.embeddings.google_genai import GoogleGenAIEmbedding
    except ImportError as e:
        print(f"ERROR: Missing dependency — {e}\nRun: bash scripts/setup.sh", file=sys.stderr)
        sys.exit(1)

    if not os.path.isdir(args.index):
        print(f"ERROR: Index not found at {args.index}\nRun index_docs.py first.", file=sys.stderr)
        sys.exit(1)

    Settings.llm = GoogleGenAI(model=args.model, api_key=api_key, max_retries=3)
    Settings.embed_model = GoogleGenAIEmbedding(model_name=args.embed_model, api_key=api_key)

    storage_context = StorageContext.from_defaults(persist_dir=args.index)
    index = load_index_from_storage(storage_context)

    if args.mode == "hybrid":
        engine = build_hybrid_engine(index, args)
    else:
        engine = index.as_query_engine(similarity_top_k=args.top_k)

    response = engine.query(args.query)

    sources = []
    if hasattr(response, "source_nodes"):
        for node in response.source_nodes:
            meta = node.node.metadata or {}
            sources.append({
                "file": meta.get("file_name", meta.get("source", "unknown")),
                "score": round(node.score, 4) if node.score else None,
                "text_preview": node.node.text[:200].replace("\n", " "),
            })

    if args.json:
        print(json.dumps({
            "answer": str(response),
            "sources": sources,
            "mode": args.mode,
            "top_k": args.top_k,
        }, ensure_ascii=False, indent=2))
    else:
        print(f"\n{'='*60}")
        print(f"ANSWER:\n{response}")
        if sources:
            print(f"\n{'='*60}")
            print(f"SOURCES ({len(sources)} chunks retrieved):")
            for i, s in enumerate(sources, 1):
                score_str = f"  score={s['score']}" if s['score'] else ""
                print(f"  [{i}] {s['file']}{score_str}")
                print(f"      {s['text_preview']}...")
        print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
