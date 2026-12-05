# Evaluation Methodology

This document explains how SME Brief's Eval v2 benchmark is built, scored, reproduced, and interpreted. A third party should be able to run the same commands and compare the same numbers.

## Scope

Eval v2 measures three independent things:

- **Router accuracy**: does the router choose SQL or semantic RAG as expected?
- **Answer accuracy**: do the routed answer values and source files match gold exactly?
- **Retrieval quality**: when the vector retriever is asked the same question, how well does it rank the gold source documents?

It does not score LLM wording quality. The harness never measures whether a generated semantic answer is elegant, only whether the router and retrieval path selected the correct source documents.

## Datasets

There are two datasets.

| Dataset | Purpose | Location | Cases |
|---|---|---|---:|
| Gold v1 | Fast regression suite derived with the original corpus | `data/synthetic/gold_qa.json` | 50 |
| Eval v2 | Primary product benchmark and default eval input | `eval/gold_qa_v2.json` | 244 |

Eval v2 includes all 50 v1 cases unchanged and adds 194 generated cases. The v1 file remains the explicit regression gate.

### Controlled corpus

The synthetic corpus now contains 63 documents:

- 37 invoices
- 14 receipts
- 6 contracts
- 6 statements

Three invoices were added specifically for near-miss supplier disambiguation:

- `Africa Textiles Limited` beside `AfricaTextiles Ltd`
- `Weave House Ghana Limited` beside `WeaveHouse Ghana Ltd`
- `Groupe Comptoir du Dakar` beside `Groupe Comptoir de Dakar`

Those documents are paid and dated outside the Q1 and Q3 windows so the original 50-question gold answers remain unchanged.

## Eval v2 composition

The 244 cases are split as follows.

| Slice | Cases |
|---|---:|
| Legacy regression subset | 50 |
| Document amount extraction, FR and EN | 96 |
| Contract-clause facts, FR and EN | 16 |
| Global quarter and date ranges | 24 |
| Supplier date ranges | 20 |
| Currency-ambiguous aggregations | 22 |
| Near-miss supplier cases | 12 |
| Semantic contract summaries | 4 |
| **Total** | **244** |

Required adversarial slices are tagged in the gold file.

| Tag | Meaning | Cases |
|---|---|---:|
| `near_miss` | Deliberately similar supplier names | 12 |
| `currency_ambiguity` | Multi-currency questions with no forced single currency | 40 |
| `date_range` | Quarter, month-range, or annual date questions | 95 |
| `cross_language` | Question language differs from answer document language | 87 |
| `semantic` | Open-ended questions expected to use semantic RAG | 8 |

Cases can carry multiple tags. For example, a quarter total can be both `date_range` and `currency_ambiguity`.

## Gold record schema

Each Eval v2 record has these fields.

| Field | Meaning |
|---|---|
| `id` | Stable case ID |
| `category` | numeric extraction, temporal, aggregation, contract, contract clause, or near miss |
| `question` | User question exactly as submitted to the router |
| `question_lang` | `fr` or `en` |
| `answer_doc_lang` | `fr`, `en`, or `mixed` for multi-document answers |
| `expected_route` | `sql` or `semantic` |
| `gold_answer` | Human-readable answer text for review |
| `gold_values` | Expected currency and numeric values |
| `gold_source` | Primary source document |
| `gold_files` | Complete set of relevant source documents |
| `tags` | Adversarial and language tags |

## Router and answer scoring

For every case:

1. `QueryRouter.match_sql_intent(question)` tries all deterministic SQL handlers.
2. If a handler returns an answer, the actual route is `sql`.
3. Otherwise the case is expected to fall back to semantic retrieval, and the actual route is `semantic`.
4. Router correctness compares the actual route with `expected_route`.
5. Answer correctness compares both:
   - values with the same currency and numeric value, rounded to three decimals and sorted
   - source files with set equality

A case fails if either the expected route is wrong, the value set is wrong, or the source file set is wrong.

## Retrieval scoring

Retrieval is scored independently from the SQL answer. Every question is passed through the production retriever with `k=8`.

The retriever can use the existing warehouse-lease routing shortcut for lease questions; otherwise it uses:

- `multilingual-e5-small`
- the e5 `query: ` prefix
- normalized 384-dimensional vectors
- the existing sqlite-vec cosine virtual table
- production k of 8

Chunks are collapsed to a document ranking. If several chunks from the same file appear, the document is ranked by its highest chunk position.

For a case with relevant documents `G` and retrieved document ranking `R(k)`:

```text
Recall@k = |top-k(R) ∩ G| / |G|

MRR@8   = 1 / rank of the first retrieved document in G
          where rank is measured in the top 8; otherwise 0
```

Reported retrieval metrics are:

- `Recall@1`
- `Recall@3`
- `Recall@5`
- `Recall@8`
- `MRR@8`

`Recall@k` is document-level. For single-document cases it is binary. For multi-document aggregation cases it is the fraction of relevant documents found in the first `k`.

SQL questions are also scored for retrieval. A correct SQL answer does not make the snapshot's retrieval quality good, so the metrics stay separate.

## Reproduce

Use a Python environment with the repository dependencies installed.

```bash
# Verify the gold set is reproducible from the manifest
python eval/build_gold_v2.py --check

# Rebuild the local knowledge base
python -m src.ingest --force

# Run Eval v2 and write both report formats
python eval/run_eval.py --format both --output-dir eval/results
```

Outputs:

- `eval/results/results.md`
- `eval/results/results.json`

JSON contains:

- metadata: dataset path and SHA-256, database path and SHA-256, retention cutoff values, generation timestamp, and case count
- summary: router accuracy, answer accuracy, Recall@1/3/5/8, and MRR@8
- category and tag breakdowns
- every failure with expected and actual routes, values, and files
- every case with its retrieved document ranking

To run the original 50-question regression suite:

```bash
python eval/run_eval.py \
  --gold data/synthetic/gold_qa.json \
  --output-dir eval/results-legacy
```

## Baseline

The recorded baseline on the repository's local offline models is:

| Metric | Value |
|---|---:|
| Cases | 244 |
| Router accuracy | 100.00% (244/244) |
| Answer accuracy | 100.00% (244/244) |
| Recall@1 | 35.67% |
| Recall@3 | 49.64% |
| Recall@5 | 60.72% |
| Recall@8 | 67.28% |
| MRR@8 | 0.5366 |

The baseline was generated from this repository's synthetic 63-document corpus with:

- Dataset: `eval/gold_qa_v2.json`
- Dataset SHA-256: `4d0cda3dc7a8f19b86c7b7270bbbbfd09d1340916637c9a169193616b0a19063`
- Database: `data/smebrief.db`
- Database SHA-256: `91ebb9ae4ef139b82014eeae34370319edbd84560a4fa2f069b902fc2cb5da77`

Re-run the harness before treating the numbers as current. The local SQLite database is a generated artifact and can differ after corpus changes.

## Interpretation and limits

- Router and answer accuracy of 100% do not mean retrieval is perfect. Semantic fallback documents are still ranked by embeddings, and broad aggregation questions often have many relevant documents.
- Recall is lower for currency-ambiguous aggregations because those cases have many gold documents.
- The benchmark is intentionally synthetic, so it proves reproducibility and routing behavior, not production accuracy on real SME scans.
- Document-level recall is scored, not chunk-level or page-level recall.
- The benchmark does not score generated semantic prose.