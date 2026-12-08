# Vector-Brain â€” Notebook LLM Lite

A full-stack **Multi-Document Research AI ("Second Brain" for studying)** built with **Vue.js 3**, **FastAPI**, **Docling**, **PostgreSQL (`pgvector`)**, and the **Groq API**.

Upload multiple PDFs, index them into 384-dimensional semantic vectors with **page-level provenance**, and ask questions across all (or selected) documents with cosine similarity retrieval and streaming citations.

---

## Problem Statement

Students and researchers working across multiple textbooks, slide decks, and research PDFs lose trust in generic AI chat tools when answers lack source attribution or require repeatedly uploading files to hosted third-party vector APIs.

## Target Users

- **University Students & Researchers:** Query dense study libraries and verify every AI statement directly against the cited document name and exact page number.

## Key Features & Product Decisions

- **Page-Level Provenance:** `Docling` parses PDFs page-by-page so every row in PostgreSQL `document_chunks` stores `filename` and `page_number`, powering expandable inline citations in the Vue 3 chat interface.
- **Local ONNX Embeddings:** Generates 384-dim embeddings locally via `FastEmbed` (`BAAI/bge-small-en-v1.5`)â€”eliminating external embedding API latency and cost.
- **Persistent `pgvector` Storage:** Uses PostgreSQL with an HNSW cosine index (`<=>`) and cascade deletes (`ON DELETE CASCADE`) so study collections persist across restarts.
- **Real-Time SSE Streaming & XSS Safety:** Streams `sources`, `token`, and `done` events over Server-Sent Events while escaping untrusted markdown payloads.

## Architecture

See [ARCHITECTURE.md](./ARCHITECTURE.md) for the full system diagram, directory layout, and component breakdown.

| Layer | Technology | Role |
| :--- | :--- | :--- |
| **Frontend** | Vue.js 3, Vite, Lucide Icons | Reactive notebook UI (`App.vue`, `DocumentManager.vue`, `ChatInterface.vue`) with SSE token streaming and expandable page citations |
| **Backend** | FastAPI, Python 3.11+ | REST & SSE endpoints (`/api/health`, `/api/documents`, `/api/documents/upload`, `/api/chat`) |
| **PDF Parsing** | Docling (`DocumentConverter`) | Extracts structured page-aware text from uploaded PDFs |
| **Embeddings** | FastEmbed (`BAAI/bge-small-en-v1.5`) | Generates 384-dimensional vectors locally via ONNX |
| **Vector DB** | PostgreSQL + `pgvector` | Stores chunks in `vector(384)` with HNSW cosine similarity index (`<=>`) |
| **LLM Inference** | Groq API (`qwen/qwen3.8-27b`) | Fast streaming answers grounded in retrieved document excerpts |

## Quick Start (Zero Docker — Free Cloud Postgres + Terminal)

To avoid running Docker Desktop locally:

1. **Create a free `pgvector` database on [Neon](https://neon.tech)** (free tier includes `pgvector` with no credit card):
   - Create a project and copy the PostgreSQL connection string (`postgresql://...?sslmode=require`).
2. **Configure `.env`**:
   ```bash
   cp .env.example .env
   ```
   Set:
   - `DATABASE_URL=<your Neon connection string>`
   - `GROQ_API_KEY=<your key from console.groq.com>`
   - `PDF_PARSER=auto` (uses fast, low-RAM `pypdf` for normal PDFs and only loads Docling if a PDF has no extractable text)
3. **Start backend + frontend in one terminal** (Windows PowerShell):
   ```powershell
   .\start-local.ps1
   ```
   Open **http://localhost:5173** in your browser. Press `Ctrl+C` to stop both servers.

---

## Quick Start (Docker Compose)

1. **Clone and configure environment:**
   ```bash
   git clone https://github.com/YSawant772005/Vector-Brain.git
   cd Vector-Brain
   cp .env.example .env
   ```
   Edit `.env` and set your `GROQ_API_KEY` (get one at [console.groq.com](https://console.groq.com)).

2. **Start all services (`pgvector` + FastAPI + Vue/Nginx):**
   ```bash
   docker compose up --build
   ```

3. Open **http://localhost:5173** in your browser.

## Local Development

### 1. Start PostgreSQL (`pgvector`)
```bash
docker compose up -d db
```

### 2. Run the FastAPI Backend
```bash
cd backend
uv venv .venv
.venv\Scripts\activate
uv pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### 3. Run the Vue.js 3 Frontend
```bash
cd frontend
npm install
npm run dev
```
The Vite dev server runs at **http://localhost:5173** and proxies `/api` requests to **http://localhost:8000**.

## API Endpoints

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Checks PostgreSQL `pgvector` connection, Groq key status, and embedding model |
| `GET` | `/api/documents` | Lists uploaded documents with page counts, file sizes, and chunk counts |
| `POST` | `/api/documents/upload` | Uploads a PDF/TXT/MD file (`file` form field), parses pages via Docling, embeds chunks, and stores in `pgvector` |
| `DELETE` | `/api/documents/{id}` | Deletes a document and cascades deletion to its vector chunks |
| `POST` | `/api/chat` | Embeds the question, runs cosine similarity search (`<=>`), and streams `sources`, `token`, and `done` SSE events |

## Tests

- **Frontend (`node:test` + Vite build):** `cd frontend && npm test && npm run build` (covers SSE chunk parsing, citation rendering, XSS escaping, and formatters)
- **Backend (`pytest`):** `cd backend && pytest -v` (covers chunking and API endpoints)

## Known Limitations & Roadmap

- **Scanned Image PDFs:** Purely image-based PDFs without embedded text require an upstream OCR pass (planned integration with page-level OCR routing).
- **Single-Workspace Scope:** Multi-user authentication and separate notebook folders are planned for multi-tenant deployment.


## My Role & Product Decisions (@YSawant772005)

- **What I Owned:** Product concept, UX trust design, cost choices, and full-stack build.
- **Solving User Trust:** Students stop using AI study tools when they can't check where an answer came from. I stored the exact file name and page number with every text chunk so users can click and verify every quote.
- **Keeping Costs Down:** Ran document parsing (`Docling`) and embeddings (`FastEmbed`) locally with PostgreSQL `pgvector` so uploaded notes stay saved across sessions without paying per-upload embedding fees.
