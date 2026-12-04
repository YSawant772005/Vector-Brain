# Vector-Brain (Notebook LLM Lite) — Architecture & Task Breakdown

## 1. System Overview

**Vector-Brain** is a multi-document Research AI ("Second Brain" for studying) built on Retrieval-Augmented Generation (RAG). Users upload multiple PDFs, which are parsed into page-aware chunks via **Docling**, embedded into 384-dimensional vectors, stored in **PostgreSQL (`pgvector`)**, and queried across all (or selected) documents using cosine similarity and **Groq** streaming inference inside a reactive **Vue.js 3** notebook interface.

```mermaid
flowchart LR
    UI["Vue.js 3 Frontend\n(App, DocumentManager, ChatInterface)"]
    API["FastAPI Backend\n(/api/documents, /api/chat)"]
    DOC["Docling PDF Parser\n(Page-aware Markdown & Chunks)"]
    EMB["384-dim Embedder\n(BAAI/bge-small-en-v1.5)"]
    DB[("PostgreSQL + pgvector\nHNSW Cosine Index <=>")]
    LLM["Groq API\n(Streaming Inference < 1s)"]

    UI -- "Multipart PDF Upload" --> API
    API --> DOC --> EMB --> DB
    UI -- "POST /api/chat (SSE)" --> API
    API -- "Embed Question" --> EMB
    API -- "Cosine Top-K (<=>)" --> DB
    API -- "Grounded Prompt" --> LLM
    LLM -- "Token Stream + Citations" --> UI
```

## 2. Directory Structure

```text
Vector-Brain/
├── ARCHITECTURE.md
├── README.md
├── compose.yaml                  # PostgreSQL (pgvector), FastAPI backend, Vue frontend
├── .env.example                  # GROQ_API_KEY, DATABASE_URL, EMBEDDING_MODEL
├── .gitignore
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── db/
│   │   └── init.sql              # pgvector extension, source_documents, document_chunks, HNSW index
│   ├── app/
│   │   ├── main.py               # FastAPI app, CORS, lifespan DB/embedder init
│   │   ├── config.py             # Pydantic settings
│   │   ├── db.py                 # psycopg3 connection pool & schema bootstrap
│   │   ├── models.py             # Request/response Pydantic schemas
│   │   ├── routers/
│   │   │   ├── health.py         # GET /api/health
│   │   │   ├── documents.py      # GET/POST/DELETE /api/documents
│   │   │   └── chat.py           # POST /api/chat (SSE streaming + non-streaming JSON)
│   │   └── services/
│   │       ├── parser.py         # Docling PDF parser -> page-numbered chunks
│   │       ├── embeddings.py     # 384-dim FastEmbed vector generator
│   │       └── rag.py            # pgvector cosine similarity search + Groq streaming
│   └── tests/
│       ├── test_chunking.py
│       └── test_api.py
└── frontend/
    ├── Dockerfile
    ├── package.json
    ├── vite.config.js            # /api proxy to FastAPI
    ├── index.html
    └── src/
        ├── main.js
        ├── style.css
        ├── services/
        │   └── api.js            # Upload, list, delete, SSE chat client
        ├── App.vue               # Main state & multi-document notebook layout
        └── components/
            ├── DocumentManager.vue
            └── ChatInterface.vue
```

## 3. Orchestrator Task Division

1. **Task 1 — Infrastructure & Database Schema**:
   - Docker Compose with `pgvector/pgvector:pg16`, backend, and frontend services.
   - `init.sql` creating `vector` extension, `source_documents`, `document_chunks(embedding vector(384))`, and HNSW `vector_cosine_ops` index.
2. **Task 2 — Backend Service (FastAPI + Docling + pgvector + Groq)**:
   - Page-preserving PDF parsing with Docling and overlapping text chunking.
   - 384-dim embedding generation (`fastembed`) matching `vector(384)`.
   - Cosine similarity retrieval (`ORDER BY embedding <=> query_vec::vector LIMIT k`) with source filename & page citations.
   - Groq SSE token streaming + latency instrumentation (`retrieval_ms`, `latency_ms`).
   - Automated unit/API tests (`pytest`).
3. **Task 3 — Frontend UI (Vue.js 3 + Vite)**:
   - `App.vue` managing reactive `documents` list and document scoping (`allDocs` or selected IDs).
   - `DocumentManager.vue` supporting multi-PDF upload, page/size metadata display, status badges, and deletion.
   - `ChatInterface.vue` supporting streaming answers, inline citation pills (`Source: <file>, p. <page>`), expandable source excerpts, and latency readout.
4. **Task 4 — End-to-End Integration, Verification & Git Push**:
   - Boot PostgreSQL `pgvector` via Docker, run backend tests & real API/PDF ingestion smoke test, build frontend bundle, and push to `origin/main`.
