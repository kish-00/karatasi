# ADTC 2026 Contest Story

This document preserves the Africa Deep Tech Challenge 2026 submission history for **SME Brief**. It is a historical snapshot of why the product was built and how it was originally presented to judges.

- **Contest:** Africa Deep Tech Challenge 2026, "The Laptop LLM Challenge"
- **Link:** https://adtc-2026.devpost.com/
- **Deadline:** Aug 24-25, 2026
- **Application source:** this repository
- **Official submission repo:** https://github.com/kish-00/adtc-2026-submission
- **Track / domain:** corporate_enterprise · small-business finance · languages FR + EN
- **Claims:** African Use Case Bonus (data sovereignty / federated-by-default) + 8 GB budget-laptop

## Why SME Brief was built

African SMEs keep their books in invoices, receipts, contracts, bank statements, and scanned photos. They do not keep them in a tidy database. Cloud assistants cannot safely help because most of these documents contain sensitive financial records and many SMEs have unreliable or expensive connectivity.

SME Brief was built for the opposite environment: a single ordinary 8 GB laptop, no cloud services, no daemon, and no API keys.

## Original submission framing

The original submission highlighted:

- **African use case:** local-first, data-sovereign question answering over SME documents.
- **Bilingual reality:** ask in French or English, answer in the same language.
- **Budget hardware:** runs offline on a normal 8 GB RAM laptop.
- **Hybrid answer path:** deterministic SQL for money, semantic RAG for open questions.
- **Citations:** every answer names its source documents.
- **Local models:** multilingual-e5-small embeddings and Qwen2.5-1.5B-Instruct Q4_K_M.

## Original contest-time status

At the time of the submission the system reported:

| Area | Status |
|---|---|
| OCR/extraction pipeline, original Karatasi direction | Built, then replaced by the RAG pivot |
| Pivot to offline RAG QA | Complete |
| Synthetic corpus | 60 documents |
| Gold QA eval | 50 question/answer pairs, 46 SQL + 4 semantic |
| Test suite | 36 tests green |
| Ask-a-question UI | Streamlit bilingual chat |
| Contest stage | Polish, demo, submission |

The product repository now carries the current engineering baseline. This contest document is retained for provenance and historical context.

## Demo and submission assets

- Devpost submission copy: `docs/demo/SUBMISSION.md`
- Copy/paste blocks: `docs/demo/DEVPOST_PASTE.md`
- Demo script: `docs/demo/DEMO_SCRIPT.md`
- Model customization notes: `docs/MODEL_CUSTOMIZATION.md`
- Architecture: `docs/ARCHITECTURE.md`