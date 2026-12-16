# M3 Swahili gold extension — draft for review

`gold_qa_v2_sw.draft.json` — 9 Swahili rows seeded for M3 (roadmap asks for 5–10).
Not yet merged into `eval/gold_qa_v2.json`: appending changes the gold set's
sha256 (`results.json` metadata pins it) and the eval baseline, so merge only
after review.

## What the rows test

| Row | Grounded in | Tests |
|---|---|---|
| v2_sw_01, v2_sw_02 | num_01, num_02 | numeric extraction, cross-language (sw question, en/fr invoice) |
| v2_sw_03 | tmp_01 | date-range aggregation |
| v2_sw_04 | agg_01 | the weak category (aggregation recall@8 = 0.19 today) |
| v2_sw_05 | con_01 | contract term extraction |
| v2_sw_06 | mul_01 | multi-file answer, mixed-language corpus |
| v2_sw_07 | v2_near_miss_amount_01_en | near-miss invoice id disambiguation |
| v2_sw_08, v2_sw_09 | con_08, con_10 | semantic route (the only 8 semantic rows in the set are contracts) |

Each row reuses the source row's `gold_source`/`gold_files`/`gold_values`, so the
retrieval and router targets are already verified facts, not new claims. The
question phrasing follows the roadmap's own examples
("Je, nini kiasi cha kodi ilipigwa?" style).

## Known limitation (by design)

Rows v2_sw_08/09 keep the en/fr `gold_answer` text. Answering *in Swahili* needs
the M3 answer-path work (`src/rag/answers.py` three-way detector + prompt
suffix). Until that lands, these two rows measure routing and retrieval only;
`answer_accuracy` on them will read 0 by design, not by defect. The sql rows'
`gold_answer` values are language-neutral, so they measure end-to-end.

## Merge checklist (when reviewed)

1. Human Swahili review of the 9 question strings.
2. Append to `eval/gold_qa_v2.json` (keep the array sorted by id as the file does).
3. `python eval/run_eval.py` — exit 0; router accuracy on sw rows, recall@k for
   sw questions, answer accuracy on sql rows.
4. Regenerate `eval/results/results.json` + `results.md`; record the sw
   per-category numbers in `results.md`.
5. Commit together with the M3 answer-path change when it lands.