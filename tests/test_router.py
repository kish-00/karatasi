from __future__ import annotations

import json

import pytest

from src.retrieval import router as router_module
from tests.conftest import REAL_DB
from src.retrieval.router import CODE_RE, QueryRouter, extract_period, extract_supplier
from src.storage.store import FinanceStore


@pytest.fixture(scope="module")
def router() -> QueryRouter:
    store = FinanceStore(REAL_DB)
    try:
        return QueryRouter(store)
    finally:
        pass


def _normalize(values: list[dict]) -> list[tuple[str, float]]:
    return sorted(
        (v.get("currency", "count"), round(float(v.get("value", 0.0)), 3))
        for v in (values or [])
    )


@pytest.fixture(scope="module")
def real_db_available() -> bool:
    return REAL_DB.exists()


def test_router_sql_questions_match_gold(gold, router, real_db_available) -> None:
    if not real_db_available:
        pytest.skip("data/smebrief.db not built")
    failures = []
    sql_items = [g for g in gold if g["sql_path"] == "sql"]
    assert len(sql_items) == 46
    for item in sql_items:
        ans = router.answer(item["question"])
        values_ok = _normalize(ans.values) == _normalize(item.get("gold_values") or [])
        files_ok = set(ans.files) == set(item.get("gold_files") or [])
        route_ok = ans.route == "sql"
        if not (values_ok and files_ok and route_ok):
            failures.append(
                (item["id"], item["question"], ans.values, ans.files, ans.route)
            )
    assert failures == [], f"SQL route failures: {failures}"


@pytest.mark.parametrize(
    "category",
    ["numeric_extraction", "temporal", "aggregation", "contract", "multilingual"],
)
def test_router_per_category_sql_accuracy(gold, router, real_db_available, category) -> None:
    if not real_db_available:
        pytest.skip("data/smebrief.db not built")
    items = [g for g in gold if g["category"] == category and g["sql_path"] == "sql"]
    assert items, f"no sql items for {category}"
    failures = []
    for item in items:
        ans = router.answer(item["question"])
        values_ok = _normalize(ans.values) == _normalize(item.get("gold_values") or [])
        files_ok = set(ans.files) == set(item.get("gold_files") or [])
        if not (values_ok and files_ok):
            failures.append((item["id"], item["question"]))
    assert failures == [], f"{category} failures: {failures}"


def test_extract_supplier_matches_canonical_names() -> None:
    from src.retrieval.router import extract_supplier

    assert extract_supplier("payments to africatextiles") == "AfricaTextiles Ltd"
    assert extract_supplier("groupe comptoir de dakar factures") == "Groupe Comptoir de Dakar"
    assert extract_supplier("SENEXPORT SA") == "SENEXPORT SA"
    assert extract_supplier("what is our balance?") is None


def test_extract_period_quarters_and_months() -> None:
    from src.retrieval.router import extract_period

    assert extract_period("in Q2 2024") == ("2024-04-01", "2024-06-30")
    assert extract_period("first quarter") == ("2024-01-01", "2024-03-31")
    assert extract_period("between January and March 2024") == ("2024-01-01", "2024-03-31")
    assert extract_period("in 2024") == ("2024-01-01", "2024-12-31")
    assert extract_period("no time reference") is None


def test_code_regex_matches_invoice_and_receipt_codes() -> None:
    from src.retrieval.router import CODE_RE

    m = CODE_RE.search("how much was invoice AT-2024-0007?")
    assert m is not None and m.group(1).upper() == "AT-2024-0007"
    m = CODE_RE.search("reçu RCP-2024-031")
    assert m is not None and m.group(1).upper() == "RCP-2024-031"
    assert CODE_RE.search("no code here") is None


def test_formatting_helpers() -> None:
    from src.retrieval.router import fmt_amount, fmt_usd, fmt_xof

    assert fmt_xof(1250000) == "1 250 000"
    assert fmt_usd(8120.0) == "8,120.00"
    assert fmt_amount(8120.0, "USD") == "8,120.00"
    assert fmt_amount(1250000, "XOF") == "1 250 000"


class FakeStore:
    def __init__(self, responses: dict[str, list[dict]]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, tuple]] = []

    def run_sql(self, sql: str, params: tuple = ()) -> list[dict]:
        self.calls.append((sql, tuple(params)))
        for needle, rows in self.responses.items():
            if needle in sql:
                return rows
        return []


class NeverStore:
    def run_sql(self, sql: str, params: tuple = ()) -> list[dict]:
        raise AssertionError(f"semantic-only question reached SQL: {sql}")


def test_match_sql_intent_extracts_invoice_amount() -> None:
    store = FakeStore(
        {"WHERE i.number = ?": [{"total": 8120.0, "currency": "USD", "file": "invoice_AT-2024-0007.pdf"}]}
    )
    router = QueryRouter(store)

    ans = router.match_sql_intent("How much was invoice AT-2024-0007?")

    assert ans is not None
    assert ans.route == "sql"
    assert _normalize(ans.values) == [("USD", 8120.0)]
    assert ans.files == ["invoice_AT-2024-0007.pdf"]


def test_match_sql_intent_scopes_supplier_totals_to_date_range() -> None:
    store = FakeStore(
        {
            "WHERE i.supplier = ? AND i.date BETWEEN ? AND ?": [
                {"currency": "USD", "total": 31900.0, "files": "invoice_a.pdf,invoice_b.pdf"}
            ]
        }
    )
    router = QueryRouter(store)

    ans = router.match_sql_intent("What was the total spend with AfricaTextiles Ltd in Q1 2024?")

    assert ans is not None
    assert ans.route == "sql"
    assert _normalize(ans.values) == [("USD", 31900.0)]
    assert ans.files == ["invoice_a.pdf", "invoice_b.pdf"]
    assert store.calls[0][1][1:] == ("2024-01-01", "2024-03-31")


def test_match_sql_intent_answers_unpaid_count() -> None:
    store = FakeStore(
        {
            "WHERE i.paid = 0": [
                {"currency": "XOF", "total": 1000.0, "number": "CF-2024-017", "file": "facture_CF-2024-017.pdf"},
                {"currency": "USD", "total": 2000.0, "number": "IF-2024-029", "file": "invoice_IF-2024-029.pdf"},
            ]
        }
    )
    router = QueryRouter(store)

    ans = router.match_sql_intent("How many invoices are unpaid?")

    assert ans is not None
    assert ans.route == "sql"
    assert _normalize(ans.values) == [("count", 2.0)]


def test_match_sql_intent_lists_issued_invoices() -> None:
    store = FakeStore(
        {
            "WHERE i.date BETWEEN ? AND ?": [
                {"number": "AT-2024-0007", "file": "invoice_AT-2024-0007.pdf"},
                {"number": "AT-2024-0012", "file": "invoice_AT-2024-0012.pdf"},
            ]
        }
    )
    router = QueryRouter(store)

    ans = router.match_sql_intent("Which invoices were issued in Q1 2024?")

    assert ans is not None
    assert ans.route == "sql"
    assert ans.files == ["invoice_AT-2024-0007.pdf", "invoice_AT-2024-0012.pdf"]


def test_match_sql_intent_extracts_lease_terms() -> None:
    store = FakeStore(
        {
            "SELECT c.clauses FROM contracts c": [
                {"clauses": json.dumps({"term_months": 36, "monthly_rent_fcfa": 850000})}
            ]
        }
    )
    router = QueryRouter(store)

    ans = router.match_sql_intent("Quel est le loyer mensuel du bail de l'entrepôt ?")

    assert ans is not None
    assert ans.route == "sql"
    assert _normalize(ans.values) == [("XOF", 850000.0)]


def test_supplier_extraction_separates_near_miss_names() -> None:
    assert extract_supplier("we paid AfricaTextiles Ltd") == "AfricaTextiles Ltd"
    assert extract_supplier("we paid Africa Textiles Limited") == "Africa Textiles Limited"
    assert extract_supplier("we paid Groupe Comptoir de Dakar") == "Groupe Comptoir de Dakar"
    assert extract_supplier("we paid Groupe Comptoir du Dakar") == "Groupe Comptoir du Dakar"
    assert extract_supplier("we paid WeaveHouse Ghana Ltd") == "WeaveHouse Ghana Ltd"
    assert extract_supplier("we paid Weave House Ghana Limited") == "Weave House Ghana Limited"


def test_extract_period_handles_french_month_order_and_fourth_quarter() -> None:
    assert extract_period("between March and June 2024") == ("2024-03-01", "2024-06-30")
    assert extract_period("entre mars et juin 2024") == ("2024-03-01", "2024-06-30")
    assert extract_period("au quatrième trimestre 2024") == ("2024-10-01", "2024-12-31")
    assert extract_period("What is the payment status of invoice AT-2024-0007?") is None


AMBIGUOUS_QUESTIONS = [
    "What is the payment status of invoice AT-2024-0007?",
    "Compare invoice AT-2024-0007 with receipt RCP-2024-015.",
    "Summarize which invoices are unpaid.",
    "Explain the invoices issued in Q1 2024.",
    "Describe the payment terms in the warehouse lease.",
    "How much did we pay AfricaTextiles?",
    "What do you know about AfricaTextiles?",
]


@pytest.mark.parametrize("question", AMBIGUOUS_QUESTIONS)
def test_ambiguous_questions_do_not_extract_sql_intent(question: str) -> None:
    router = QueryRouter(NeverStore())
    assert router.match_sql_intent(question) is None


@pytest.mark.parametrize("question", AMBIGUOUS_QUESTIONS)
def test_ambiguous_questions_fall_back_to_semantic(question: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        router_module,
        "answer_semantic",
        lambda store, q, **kwargs: (["semantic_source.pdf"], "semantic answer"),
    )
    router = QueryRouter(NeverStore())

    ans = router.answer(question)

    assert ans.route == "semantic"
    assert ans.files == ["semantic_source.pdf"]
    assert ans.text == "semantic answer"
