# Roadmap — M3 Swahili → M4 Distribution → M5 Pilots

Builds on M1–M2 (offline RAG QA, 50/50 gold eval, bilingual FR/EN, Streamlit UI), which shipped for ADTC 2026.

## M3 — Swahili (language expansion)

**Goal**: answer in Swahili as well as French and English.

West-African and East-African commerce is multilingual. multilingual-e5-small already covers 100+ languages including Swahili, so the embedding layer is ready — the gap is the answer path.

**Work**:
- Extend `_detect_french` in `src/rag/answers.py` to a three-way detector (French / English / Swahili), keyed on high-confidence Swahili markers (`ni`, `ya`, `wa`, `kwa`, `na`, `ku`, `li`, `si`).
- Append `Answer in Swahili.` to the build_prompt line when Swahili is detected, mirroring the existing FR/EN pattern.
- Add Swahili suggested questions to `src/ui/app.py` (e.g. "Je, nini kiasi cha kodi ilipigwa?" / "Neno gani linalotumika kwenye serikali?").
- Add Swahili questions to `eval/gold_qa_v2.json` (5–10 semantic/ SQL questions with Swahili phrasing), verified by `eval/run_eval.py`.

**Exit criteria**: `python eval/run_eval.py` exits 0 with Swahili questions included; Swahili question answered in Swahili.

## M4 — Distribution (federated multi-SME)

**Goal**: ship the knowledge base to many SMEs without centralizing their documents.

The architecture is already federated-by-default: one SQLite file per SME, zero outbound network calls, ~1.5–2GB footprint. M4 makes it shippable.

**Work**:
- **Multi-company workspaces**: per-SME isolated knowledge bases (separate DB files, separate upload dirs), workspace switcher in the Streamlit UI.
- **pgvector backend**: optional `pgvector` seam in `FinanceStore` for corpora beyond 100k chunks (swap-in behind the existing `swappable seam` interface, sqlite-vec stays default).
- **Portable distribution**: a single archive containing `venv/`, models (GGUF + multilingual-e5-small), the knowledge base DB, and a launcher script — no pip install, no system dependencies, runs offline on any 8GB laptop.
- **Network-offline test**: CI asserts zero outbound calls at runtime (verify `HUGGINGFACEHUB_API_TOKEN` is never set in production paths).

**Exit criteria**: one-command offline install on a clean laptop; per-SME DB isolation verified by tests; `eval/run_eval.py` still exits 0.

## M5 — Pilots (real SME deployment)

**Goal**: real users asking questions about their own documents.

**Work**:
- **PDF ingestion of user's own documents at runtime**: the existing `/upload` pattern (from the ai-pdf-assistant v1 prototype) adapted for SME Brief — users drop their own invoices/contracts/statements into the workspace, they're indexed into their local DB, and answers cite their files.
- **LoRA fine-tuning**: fine-tune Qwen2.5-1.5B on West-African SME corpora (invoices, contracts, statements in FR/EN/Swahili) once GPU credits land; swap into `src/llm/serve.py` behind the existing model-loading seam.
- **Pilot feedback loop**: 3–5 pilot SMEs, weekly usage review, eval suite expanded with real pilot questions.

**Exit criteria**: ≥1 pilot SME using the system on their own documents; eval suite includes ≥10 real pilot questions; all exit 0.

---

## Milestone map

| Milestone | Focus | Key files |
|-----------|-------|-----------|
| M3 Swahili | Language expansion | `src/rag/answers.py`, `src/ui/app.py`, `eval/gold_qa_v2.json` |
| M4 Distribution | Shippable, federated | `src/storage/`, `src/ui/app.py`, `.github/workflows/test.yml` |
| M5 Pilots | Real users, real docs | `src/llm/serve.py`, upload/index path, pilot eval questions |

## Verification (every milestone)

```bash
venv/bin/python data/synthetic/generator.py   # regenerate corpus
venv/bin/python -m src.ingest --force          # rebuild DB
venv/bin/python -m pytest tests/               # all tests pass
venv/bin/python eval/run_eval.py               # PASS on gold suite
venv/bin/streamlit run src/ui/app.py           # UI boots, no exceptions
```
