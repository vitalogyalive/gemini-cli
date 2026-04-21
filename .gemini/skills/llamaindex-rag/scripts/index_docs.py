#!/usr/bin/env python3
"""Index documents into a persistent LlamaIndex vector store."""
import argparse
import os
import sys

def main():
    parser = argparse.ArgumentParser(description="Index documents with LlamaIndex + Gemini embeddings")
    parser.add_argument("--input", required=True, help="Directory or file to index")
    parser.add_argument("--output", default="./rag_index", help="Output directory for the index")
    parser.add_argument("--chunk-size", type=int, default=512, help="Tokens per chunk (300-800 recommended)")
    parser.add_argument("--chunk-overlap", type=int, default=100, help="Overlap between chunks")
    parser.add_argument("--model", default="gemini-2.0-flash", help="Gemini model for metadata extraction")
    parser.add_argument("--embed-model", default="text-embedding-004", help="Embedding model name")
    parser.add_argument("--extensions", nargs="*",
                        default=[".txt", ".md", ".pdf", ".py", ".ts", ".js", ".html", ".rst"],
                        help="File extensions to include")
    args = parser.parse_args()

    api_key = os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        print("ERROR: GOOGLE_API_KEY environment variable not set.", file=sys.stderr)
        sys.exit(1)

    try:
        from llama_index.core import (
            VectorStoreIndex,
            SimpleDirectoryReader,
            Settings,
            StorageContext,
        )
        from llama_index.core.node_parser import SentenceSplitter
        from llama_index.llms.google_genai import GoogleGenAI
        from llama_index.embeddings.google_genai import GoogleGenAIEmbedding
    except ImportError as e:
        print(f"ERROR: Missing dependency — {e}\nRun: bash scripts/setup.sh", file=sys.stderr)
        sys.exit(1)

    Settings.llm = GoogleGenAI(
        model=args.model,
        api_key=api_key,
        max_retries=3,
    )
    Settings.embed_model = GoogleGenAIEmbedding(
        model_name=args.embed_model,
        api_key=api_key,
    )

    input_path = os.path.abspath(args.input)
    if not os.path.exists(input_path):
        print(f"ERROR: Input path not found: {input_path}", file=sys.stderr)
        sys.exit(1)

    print(f"Loading documents from: {input_path}")
    reader_kwargs = {}
    if os.path.isdir(input_path):
        reader_kwargs["required_exts"] = args.extensions
        reader_kwargs["recursive"] = True

    documents = SimpleDirectoryReader(
        input_dir=input_path if os.path.isdir(input_path) else None,
        input_files=[input_path] if os.path.isfile(input_path) else None,
        **reader_kwargs,
    ).load_data()

    print(f"Loaded {len(documents)} document(s)")

    splitter = SentenceSplitter(
        chunk_size=args.chunk_size,
        chunk_overlap=args.chunk_overlap,
    )
    nodes = splitter.get_nodes_from_documents(documents)
    print(f"Split into {len(nodes)} chunk(s) "
          f"(chunk_size={args.chunk_size}, overlap={args.chunk_overlap})")

    os.makedirs(args.output, exist_ok=True)
    storage_context = StorageContext.from_defaults()
    index = VectorStoreIndex(
        nodes,
        storage_context=storage_context,
        show_progress=True,
    )
    index.storage_context.persist(persist_dir=args.output)

    print(f"Success: Index saved to {args.output} ({len(nodes)} chunks embedded)")
    print(f"Query with: python scripts/query_rag.py --index {args.output} --query \"...\"")


if __name__ == "__main__":
    main()
