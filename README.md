# SME Brief

[![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](https://python.org)
[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)
[![Offline](https://img.shields.io/badge/Runs-Offline%20%7C%208GB%20Laptop-success)](https://github.com/kish-00/karatasi)
[![ADTC 2026](https://img.shields.io/badge/ADTC-2026%20Contest%20Story-informational)](docs/CONTEST.md)

> The Africa Deep Tech Challenge 2026 contest story is documented in [docs/CONTEST.md](docs/CONTEST.md).

An SME's books live in PDFs, scans, receipts, contracts, and statements. Cloud AI cannot reach those records without uploading sensitive business data, and most SMEs in West Africa work from offices and cybercafés with unreliable connectivity.

**SME Brief** answers questions about a company's own documents in French or English, entirely offline on an ordinary 8 GB laptop. Money questions are answered with deterministic SQL. Open-ended questions use semantic retrieval and a local language model. Every answer cites the documents it came from.

## Quick Start

```bash
# Prerequisites: Python 3.11

git clone https://github.com/kish-00/karatasi.git
cd karatasi

# Create virtual environment
python -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Download models (Qwen2.5-1.5B GGUF + multilingual-e5-small)
python scripts/download_models.py

# 1) Regenerate the synthetic corpus (manifest + gold QA + documents)
python data/synthetic/generator.py

# 2) Build the knowledge base (data/smebrief.db)
python -m src.ingest --force

# 3) Verify against the gold suite
python eval/run_eval.py

# 4) Launch the ask-a-question UI
python -m streamlit run src/ui/app.py

# 5) Or ask from the command line
python -c "
from src.storage.store import get_store
from src.retrieval.router import QueryRouter
ans = QueryRouter(get_store()).answer('Combien de factures sont impayées ?')
print(ans.text)
print(ans.files)
print(ans.route)
"
```

## How It Works

```
"Combien de factures sont impayées ?"      "What was invoice AT-2024-0007?"
         │                                          │
         ▼                                          ▼
    ┌─────────────────────────────────────────────────────┐
    │  QueryRouter → SQL intents  OR  semantic RAG (LLM)  │
    │  over a single-file SQLite store (documents + vec)  │
    └─────────────────────────────────────────────────────┘
         │                                          │
         ▼                                          ▼
    "3 factures"                            "8,120.00 USD"
    files: [facture_…, …]                   files: [invoice_AT-2024-0007.pdf]
```

- **Local-first** — models load with `local_files_only=True`; no daemon, no cloud, no API keys.
- **Bilingual** — ask in French or English, get an answer in the same language.
- **Hybrid by design** — numeric answers are computed by SQL, never guessed by the LLM.
- **Cited** — every answer names the source document(s) and page.
- **Single-file knowledge base** — structured rows, text, and embeddings live in one SQLite file.
- **Budget hardware** — approximately 1.5-2 GB RAM at runtime.

## Tech Stack

| Layer | Technology | Purpose |
|---|---|---|
| Embeddings | multilingual-e5-small | 384-dim bilingual FR/EN vectors |
| Vector store | SQLite + sqlite-vec | Single-file cosine kNN |
| Structured store | SQLite | Deterministic answers over financial rows |
| LLM | Qwen2.5-1.5B-Instruct Q4_K_M, llama.cpp | CPU-only semantic answer generation |
| PDF text | PyMuPDF | Per-page text extraction |
| Scanned OCR | Tesseract | Text extraction for scanned images |
| UI | Streamlit | Bilingual ask-a-question chat |

## Project Structure

```
karatasi/
├── docs/
│   ├── CONTEST.md            # Contest history and submission story
│   ├── ARCHITECTURE.md       # System architecture & data flow
│   ├── BUILD_PLAN.md         # Build history, pivot, and remaining work
│   └── TECH_STACK.md         # Technology decisions & rationale
├── scripts/
│   └── download_models.py   # Qwen GGUF + multilingual-e5-small
├── data/
│   ├── synthetic/
│   │   ├── generator.py     # Corpus generator (manifest + gold QA + documents)
│   │   ├── manifest.json    # Single source of truth
│   │   ├── gold_qa.json    # Regression gold questions
│   │   └── documents/       # Generated PDFs + scanned PNGs
│   └── smebrief.db         # SQLite store, built by ingest
├── eval/
│   ├── build_gold_v2.py   # Deterministic Eval v2 gold builder
│   ├── gold_qa_v2.json   # 244-case evaluation benchmark
│   └── run_eval.py         # Router, answer, and retrieval metrics
├── src/
│   ├── embeddings.py      # multilingual-e5-small helpers
│   ├── ingest/            # Corpus → store (extract, chunk, embed)
│   ├── llm/               # llama.cpp server (lazy load, idle unload)
│   ├── rag/               # Retriever, context builder, semantic answers
│   ├── retrieval/         # QueryRouter: SQL intents + semantic fallback
│   ├── storage/           # SQLite schema + FinanceStore
│   └── ui/                # Streamlit ask-a-question chat
├── tests/                 # Generator, ingest, router, eval, and UI tests
├── models/                # Downloaded models (gitignored)
├── samples/               # Sample documents
├── requirements.txt
├── pyproject.toml         # Packaging metadata (deps mirror requirements.txt)
└── README.md
```

The legacy OCR module now lives on the `archive/legacy-ocr` branch.

## Tests

```bash
python -m pytest tests/
```

## License

Apache 2.0