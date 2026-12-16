from __future__ import annotations

import json
from collections import Counter

import pytest

from tests.conftest import GOLD_PATH, MANIFEST_PATH, REAL_DB
from eval.build_gold_v2 import OUTPUT_PATH, build_gold_v2
from eval.run_eval import (
    build_markdown,
    build_report,
    expected_route,
    normalize,
    recall_at_k,
    reciprocal_rank,
    run,
    summarize,
)


def test_normalize_sorts_and_rounds() -> None:
    values = [{"currency": "XOF", "value": 4605540.1234}, {"currency": "USD", "value": 12673.0}]
    assert normalize(values) == [("USD", 12673.0), ("XOF", 4605540.123)]


def test_normalize_count_currency_default() -> None:
    assert normalize([{"value": 4}]) == [("count", 4.0)]
    assert normalize([]) == []


def test_normalize_mixed_currencies_grouped() -> None:
    values = [
        {"currency": "XOF", "value": 2952950.0},
        {"currency": "USD", "value": 14012.8},
    ]
    assert normalize(values) == [("USD", 14012.8), ("XOF", 2952950.0)]


@pytest.mark.skipif(not REAL_DB.exists(), reason="data/smebrief.db not built")
def test_eval_scores_50_of_50_on_real_db() -> None:
    gold = json.loads(GOLD_PATH.read_text(encoding="utf-8"))
    results, passed = run(GOLD_PATH, REAL_DB)
    assert passed == len(gold) == 50
    failed = [r for r in results if not r["ok"]]
    assert failed == [], f"eval failures: {[r['id'] for r in failed]}"


@pytest.mark.skipif(not REAL_DB.exists(), reason="data/smebrief.db not built")
def test_eval_answers_carry_source_files() -> None:
    gold = json.loads(GOLD_PATH.read_text(encoding="utf-8"))
    results, _ = run(GOLD_PATH, REAL_DB)
    for item, result in zip(gold, results):
        assert set(result["got_files"]) == set(item.get("gold_files") or []), item["id"]


def test_expected_route_supports_v1_and_v2_schemas() -> None:
    assert expected_route({"expected_route": "semantic"}) == "semantic"
    assert expected_route({"sql_path": "sql"}) == "sql"
    assert expected_route({}) == "semantic"


def test_recall_at_k_handles_single_and_multi_document_gold() -> None:
    assert recall_at_k(["a", "b", "c"], ["a"], 1) == 1.0
    assert recall_at_k(["b", "c", "a"], ["a"], 1) == 0.0
    assert recall_at_k(["a", "b", "c"], ["b", "c", "d"], 2) == 1 / 3
    assert recall_at_k(["a", "b", "c"], ["b", "c", "d"], 3) == 2 / 3
    assert recall_at_k(["a", "b"], [], 2) == 0.0


def test_reciprocal_rank_stops_at_retrieval_cutoff() -> None:
    assert reciprocal_rank(["x", "gold"], ["gold"], max_rank=8) == 0.5
    assert reciprocal_rank(["x", "gold"], ["gold"], max_rank=1) == 0.0
    assert reciprocal_rank(["a", "b"], ["gold"], max_rank=8) == 0.0


def test_summarize_rolls_up_categories_and_tags() -> None:
    results = []
    for ok, recall, rank in ((True, 1.0, 1.0), (False, 0.0, 0.0)):
        results.append(
            {
                "category": "temporal",
                "tags": ["date_range"],
                "route_correct": True,
                "ok": ok,
                "recall_at_k": {"1": recall, "3": recall, "5": recall, "8": recall},
                "reciprocal_rank": rank,
            }
        )

    metrics = summarize(results)
    assert metrics["summary"]["total"] == 2
    assert metrics["summary"]["router_accuracy"] == 1.0
    assert metrics["summary"]["answer_accuracy"] == 0.5
    assert metrics["summary"]["recall_at_k"]["1"] == 0.5
    assert metrics["summary"]["mrr_at_8"] == 0.5
    assert metrics["by_category"]["temporal"]["total"] == 2
    assert metrics["by_tag"]["date_range"]["total"] == 2


def test_eval_v2_is_reproducible_from_manifest() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    legacy = json.loads(GOLD_PATH.read_text(encoding="utf-8"))
    committed = json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
    assert build_gold_v2(manifest, legacy) == committed


def test_eval_v2_has_required_scale_and_adversarial_slices() -> None:
    gold = json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
    legacy = json.loads(GOLD_PATH.read_text(encoding="utf-8"))
    tag_counts = Counter(tag for item in gold for tag in item["tags"])

    assert len(gold) >= 200
    assert len(gold) == 244
    assert len({item["id"] for item in gold}) == len(gold)
    assert len({item["question"] for item in gold}) >= len(gold) - 1
    assert {g["id"] for g in legacy}.issubset({item["id"] for item in gold})
    assert {item["expected_route"] for item in gold} == {"sql", "semantic"}

    assert tag_counts["near_miss"] >= 12
    assert tag_counts["currency_ambiguity"] >= 18
    assert tag_counts["date_range"] >= 50
    assert tag_counts["cross_language"] >= 80
    assert sum(1 for item in gold if item["question_lang"] == "fr" and item["answer_doc_lang"] == "en") >= 20
    assert sum(1 for item in gold if item["question_lang"] == "en" and item["answer_doc_lang"] == "fr") >= 20


def test_eval_v2_files_reference_the_manifest() -> None:
    gold = json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    known = {
        doc["file"]
        for doc in manifest["invoices"] + manifest["receipts"] + manifest["contracts"] + manifest["statements"]
    }
    unknown = [f for item in gold for f in item["gold_files"] if f not in known]
    assert unknown == [], f"gold references unknown files: {unknown}"


@pytest.mark.skipif(not REAL_DB.exists(), reason="data/smebrief.db not built")
def test_report_formats_expose_summary_and_cases() -> None:
    gold = json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
    results = [
        {
            "id": "sample_01",
            "category": "temporal",
            "question": "Which invoices were issued in Q1 2024?",
            "question_lang": "en",
            "expected_route": "sql",
            "route": "sql",
            "route_correct": True,
            "ok": True,
            "got_values": [],
            "got_files": [],
            "gold_values": [],
            "gold_files": [],
            "tags": ["date_range"],
            "retrieved_files": [],
            "recall_at_k": {"1": 1.0, "3": 1.0, "5": 1.0, "8": 1.0},
            "reciprocal_rank": 1.0,
        }
    ]
    report = build_report(results, 1, OUTPUT_PATH, REAL_DB, (1, 3, 5, 8), len(gold))
    markdown = build_markdown(report)

    assert report["metadata"]["dataset"].endswith("gold_qa_v2.json")
    assert "Dataset SHA-256:" in markdown
    assert "| Router accuracy | 100.00% (1/1) |" in markdown
    assert "| sample_01 |" in markdown


def test_report_accepts_external_gold_and_database_paths(tmp_path) -> None:
    gold_path = tmp_path / "gold.json"
    db_path = tmp_path / "custom.db"
    gold_path.write_text("[]", encoding="utf-8")
    db_path.write_bytes(b"db")

    report = build_report([], 0, gold_path, db_path, (1, 3, 5, 8), 0)

    assert report["metadata"]["dataset"] == str(gold_path)
    assert report["metadata"]["database"] == str(db_path)
