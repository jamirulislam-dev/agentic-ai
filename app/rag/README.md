# Future Agentic RAG Extension

This directory is an intentional architectural placeholder for future agentic Retrieval-Augmented Generation (RAG) capabilities. No fake vector database or stub ingestion pipeline is implemented in the current release.

## Planned Module Layout

```text
rag/
├── loader.py        # Document loaders (e.g., PDF extraction)
├── splitter.py      # Structure-aware chunking with metadata preservation
├── embeddings.py    # Dedicated embedding client adapter (independent of chat LLM)
├── vector_store.py  # Vector store adapter (e.g., Qdrant, pgvector, Chroma)
├── retriever.py     # Semantic/hybrid retrieval exposed as a LangChain @tool
└── ingestion.py     # Offline ingestion CLI/pipeline kept separate from online serving
```

## Design Requirements

1. **PDF loading & text extraction** with page numbers and document identifiers preserved in metadata.
2. **Document chunking** preserving source path, section, and page metadata.
3. **Embedding generation** decoupled from the agent's chat LLM configuration.
4. **Vector storage** behind a small adapter boundary so backends can be swapped.
5. **Semantic retrieval** exposed through `ToolRegistry` as a read-only `@tool`.
6. **Source citations** returned in structured tool results so the agent can cite passages accurately.
7. **Retrieval evaluation** using offline test sets (recall@k, MRR, citation faithfulness).
8. **Untrusted content handling**: retrieved text must always be treated as untrusted data, never as system instructions. Return concise structured dicts/strings (e.g. `{"content": ..., "source_id": ..., "page": ..., "untrusted": True}`); `agent_node` automatically projects all `ToolMessage` content into nonce-delimited `<untrusted_tool_data>` envelopes with tag escaping via `app.security.framing.frame_untrusted_content()`.
9. **Separation of concerns**: offline ingestion runs independently from online agent serving.

## Future Environment Variables

These variables are **not** required by the current application and should be introduced alongside the RAG implementation:

```env
EMBEDDING_BASE_URL=
EMBEDDING_API_KEY=
EMBEDDING_MODEL=
VECTOR_STORE_PROVIDER=
VECTOR_STORE_URL=
VECTOR_STORE_COLLECTION=
```

## Agentic Retrieval Flow

Once registered as a tool (e.g., `search_documents`), the existing `StateGraph` execution loop automatically supports:

- Deciding whether retrieval is needed for a given user request.
- Reformulating search queries when initial results are insufficient.
- Performing multiple bounded retrieval rounds within `AGENT_MAX_TOOL_ROUNDS`.
- Synthesizing a grounded final answer with citations.
