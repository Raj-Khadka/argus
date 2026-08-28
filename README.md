# Argus

A grid-based financial document analysis workspace. Upload financial PDFs, ask questions across documents, and get grounded, cited answers populated cell by cell — like a spreadsheet built for verification.

## Architecture

- **Backend:** FastAPI (Python) — PDF parsing, retrieval, generation, evaluation
- **Frontend:** Next.js + Tailwind CSS — grid workspace UI
- **Embeddings:** BAAI/bge-m3 (local)
- **Vector Store:** Local embedded Qdrant
- **LLM:** Groq API (free tier)

## Local Setup

### Prerequisites

- Python 3.10+
- Node.js 18+
- npm

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp ../.env.example ../.env   # add your GROQ_API_KEY
uvicorn app.main:app --reload
```

Backend runs at `http://localhost:8000`. Health check: `GET /health`.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Frontend runs at `http://localhost:3000`.

## Project Structure

```
argus/
├── backend/
│   ├── app/
│   │   ├── main.py        # FastAPI application
│   │   └── models.py      # Data models & schemas
│   ├── data/
│   │   ├── raw/           # Uploaded PDFs
│   │   └── processed/     # Parsed chunks, indexes
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── app/           # Next.js App Router pages
│   │   └── types/         # TypeScript type definitions
│   └── package.json
├── .env.example
└── README.md
```
