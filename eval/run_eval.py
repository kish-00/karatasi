"""Gold QA evaluation harness for SME Brief.

Usage:
  python eval/run_eval.py [--gold PATH] [--db PATH] [--output-dir PATH]
                         [--format both|markdown|json] [--fail-fast]

Eval v2 scores three things:
  * router accuracy: predicted route matches the expected route
  * answer accuracy: values and source files match gold exactly
  * retrieval quality: document-level recall@k and MRR@8

Generated results are written as Markdown and JSON. Exit code is 0 only when
every answer value and source file matches gold.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

GOLD = ROOT / "eval" / "gold_qa_v2.json"
DB = ROOT / "data" / "smebrief.db"
DEFAULT_OUTPUT_DIR = ROOT / "eval" / "results"
DEFAULT_K_VALUES = (1, 3, 5, 8)
PRODUCTION_RETRIEVAL_K = 8


def normalize(values: list[dict]) -> list[tuple[str, float]]:
    return sorted(
        (v.get("currency", "count"), round(float(v.get("value", 0.0)), 3)) for v in (values or [])
    )


def expected_route(item: dict) -> str:
    return item.get("expected_route") or item.get("sql_path") or "semantic"


def item_tags(item: dict) -> list[str]:
    return list(item.get("tags") or [])


def recall_at_k(ranked_files: list[str], gold_files: list[str], k: int) -> float:
    gold = set(gold_files or [])
    if not gold:
        return 0.0
    return len(set(ranked_files[:k]) & gold) / len(gold)


def reciprocal_rank(ranked_files: list[str], gold_files: list[str], max_rank: int = PRODUCTION_RETRIEVAL_K) -> float:
    gold = set(gold_files or [])
    for rank, file_name in enumerate(ranked_files[:max_rank], start=1):
        if file_name in gold:
            return 1.0 / rank
    return 0.0


def mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _ratio(correct: int, total: int) -> float:
    return correct / total if total else 0.0


def _metrics_block(rows: list[dict], k_values: tuple[int, ...]) -> dict:
    return {
        "total": len(rows),
        "router_correct": sum(1 for r in rows if r["route_correct"]),
        "router_accuracy": _ratio(sum(1 for r in rows if r["route_correct"]), len(rows)),
        "answer_correct": sum(1 for r in rows if r["ok"]),
        "answer_accuracy": _ratio(sum(1 for r in rows if r["ok"]), len(rows)),
        "recall_at_k": {
            str(k): mean([r["recall_at_k"][str(k)] for r in rows]) for k in k_values
        },
        "mrr_at_8": mean([r["reciprocal_rank"] for r in rows]),
    }


def summarize(results: list[dict], k_values: tuple[int, ...] = DEFAULT_K_VALUES) -> dict:
    by_category: dict[str, dict] = {}
    for category in sorted({r["category"] for r in results}):
        rows = [r for r in results if r["category"] == category]
        by_category[category] = _metrics_block(rows, k_values)

    by_tag: dict[str, dict] = {}
    for tag in sorted({tag for r in results for tag in r["tags"]}):
        rows = [r for r in results if tag in r["tags"]]
        by_tag[tag] = _metrics_block(rows, k_values)

    return {
        "summary": _metrics_block(results, k_values),
        "by_category": by_category,
        "by_tag": by_tag,
    }


def _retrieval_files(store: Any, question: str, k: int) -> list[str]:
    from src.rag.retriever import retrieve

    chunks = retrieve(store, question, k=k)
    files: list[str] = []
    for chunk in chunks:
        if chunk["file"] not in files:
            files.append(chunk["file"])
    return files


def run(
    gold_path: Path = GOLD,
    db_path: Path = DB,
    *,
    k_values: tuple[int, ...] = DEFAULT_K_VALUES,
    fail_fast: bool = False,
) -> tuple[list[dict], int]:
    from src.retrieval.router import QueryRouter
    from src.storage.store import FinanceStore

    max_k = max(k_values) if k_values else PRODUCTION_RETRIEVAL_K
    gold = json.loads(Path(gold_path).read_text(encoding="utf-8"))
    store = FinanceStore(db_path)
    router = QueryRouter(store)
    results: list[dict] = []
    passed = 0
    try:
        for item in gold:
            question = item["question"]
            sql_answer = router.match_sql_intent(question)
            ranked_files = _retrieval_files(store, question, max_k)
            if sql_answer:
                actual_route = "sql"
                got_values = sql_answer.values
                got_files = sql_answer.files
            else:
                actual_route = "semantic"
                got_values = []
                got_files = ranked_files

            values_ok = normalize(got_values) == normalize(item.get("gold_values") or [])
            files_ok = set(got_files) == set(item.get("gold_files") or [])
            route_correct = actual_route == expected_route(item)
            ok = values_ok and files_ok
            passed += int(ok)

            result = _result_row(
                item,
                actual_route,
                route_correct,
                got_values,
                got_files,
                values_ok,
                files_ok,
                ranked_files,
                k_values,
            )
            results.append(result)
            if not ok and fail_fast:
                break
    finally:
        store.close()
    return results, passed


def _result_row(
    item: dict,
    actual_route: str,
    route_correct: bool,
    got_values: list[dict],
    got_files: list[str],
    values_ok: bool,
    files_ok: bool,
    ranked_files: list[str],
    k_values: tuple[int, ...],
) -> dict:
    gold_files = item.get("gold_files") or []
    return {
        "id": item["id"],
        "category": item["category"],
        "question": item["question"],
        "question_lang": item.get("question_lang") or item.get("lang"),
        "expected_route": expected_route(item),
        "route": actual_route,
        "route_correct": route_correct,
        "ok": values_ok and files_ok,
        "got_values": got_values,
        "got_files": got_files,
        "gold_values": item.get("gold_values") or [],
        "gold_files": gold_files,
        "tags": item_tags(item),
        "retrieved_files": ranked_files,
        "recall_at_k": {
            str(k): recall_at_k(ranked_files, gold_files, k) for k in k_values
        },
        "reciprocal_rank": reciprocal_rank(ranked_files, gold_files, max(k_values)),
    }


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _display_path(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def build_report(results: list[dict], passed: int, gold_path: Path, db_path: Path, k_values: tuple[int, ...], total: int) -> dict:
    gold_path = Path(gold_path).resolve()
    db_path = Path(db_path).resolve()
    metrics = summarize(results, k_values)
    return {
        "metadata": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "dataset": _display_path(gold_path),
            "dataset_sha256": _sha256(gold_path),
            "database": _display_path(db_path),
            "database_sha256": _sha256(db_path),
            "k_values": list(k_values),
            "total_cases": total,
        },
        "summary": metrics["summary"],
        "by_category": metrics["by_category"],
        "by_tag": metrics["by_tag"],
        "failures": [
            {
                "id": r["id"],
                "question": r["question"],
                "expected_route": r["expected_route"],
                "actual_route": r["route"],
                "route_correct": r["route_correct"],
                "got_values": r["got_values"],
                "gold_values": r["gold_values"],
                "got_files": r["got_files"],
                "gold_files": r["gold_files"],
            }
            for r in results
            if not r["ok"]
        ],
        "results": results,
    }


def _md_cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _pct(value: float) -> str:
    return f"{value * 100:.2f}%"


def build_markdown(report: dict) -> str:
    lines = [
        "# SME Brief Eval Results",
        "",
        f"- Dataset: `{report['metadata']['dataset']}`",
        f"- Dataset SHA-256: `{report['metadata']['dataset_sha256']}`",
        f"- Generated at: {report['metadata']['generated_at']}",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "|---|---:|",
    ]
    summary = report["summary"]
    lines.extend(
        [
            f"| Total cases | {summary['total']} |",
            f"| Router accuracy | {_pct(summary['router_accuracy'])} ({summary['router_correct']}/{summary['total']}) |",
            f"| Answer accuracy | {_pct(summary['answer_accuracy'])} ({summary['answer_correct']}/{summary['total']}) |",
            f"| MRR@8 | {summary['mrr_at_8']:.4f} |",
        ]
    )
    for k, value in summary["recall_at_k"].items():
        lines.append(f"| Recall@{k} | {_pct(value)} |")

    for title, key in (("By category", "by_category"), ("By tag", "by_tag")):
        lines.extend(["", f"## {title}", ""])
        lines.append("| Group | Items | Route | Answer | Recall@1 | Recall@3 | Recall@5 | Recall@8 | MRR@8 |")
        lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
        for group, metrics in report[key].items():
            recall = metrics["recall_at_k"]
            lines.append(
                f"| {_md_cell(group)} | {metrics['total']} | "
                f"{_pct(metrics['router_accuracy'])} ({metrics['router_correct']}/{metrics['total']}) | "
                f"{_pct(metrics['answer_accuracy'])} ({metrics['answer_correct']}/{metrics['total']}) | "
                f"{_pct(recall['1'])} | {_pct(recall['3'])} | {_pct(recall['5'])} | {_pct(recall['8'])} | "
                f"{metrics['mrr_at_8']:.4f} |"
            )

    lines.extend(["", "## Cases", ""])
    lines.append("| ID | Category | Lang | Expected | Actual | Answer | Recall@1 | Recall@3 | Recall@5 | Recall@8 | MRR |")
    lines.append("|---|---|---|---|---|---|---:|---:|---:|---:|---:|")
    for result in report["results"]:
        recall = result["recall_at_k"]
        lines.append(
            f"| {_md_cell(result['id'])} | {_md_cell(result['category'])} | "
            f"{_md_cell(result['question_lang'])} | {_md_cell(result['expected_route'])} | "
            f"{_md_cell(result['route'])} | {'PASS' if result['ok'] else 'FAIL'} | "
            f"{recall['1']:.4f} | {recall['3']:.4f} | {recall['5']:.4f} | {recall['8']:.4f} | "
            f"{result['reciprocal_rank']:.4f} |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate the SME Brief router and retriever.")
    parser.add_argument("--gold", type=Path, default=GOLD, help="gold QA JSON path")
    parser.add_argument("--db", type=Path, default=DB, help="SQLite database path")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="directory for generated reports")
    parser.add_argument("--format", choices=("both", "markdown", "json"), default="both", help="output format")
    parser.add_argument("--json", dest="format", action="store_const", const="json", help="legacy JSON output")
    parser.add_argument("--fail-fast", action="store_true", help="stop at first mismatch")
    args = parser.parse_args()

    gold = json.loads(args.gold.read_text(encoding="utf-8"))
    results, passed = run(
        args.gold,
        args.db,
        k_values=DEFAULT_K_VALUES,
        fail_fast=args.fail_fast,
    )
    report = build_report(results, passed, args.gold, args.db, DEFAULT_K_VALUES, len(gold))
    markdown = build_markdown(report)
    payload = json.dumps(report, indent=2, ensure_ascii=False)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    if args.format in ("both", "markdown"):
        (args.output_dir / "results.md").write_text(markdown, encoding="utf-8")
    if args.format in ("both", "json"):
        (args.output_dir / "results.json").write_text(payload + "\n", encoding="utf-8")

    if args.format == "json":
        print(payload)
    else:
        print(markdown)

    failed = [r["id"] for r in results if not r["ok"]]
    print(f"PASS {passed}/{len(gold)} FAIL_IDS=[{','.join(failed)}]", file=sys.stderr)
    return 0 if passed == len(gold) and len(results) == len(gold) else 1


if __name__ == "__main__":
    raise SystemExit(main())