"""Build the versioned Eval v2 gold QA set from the synthetic manifest.

Usage:
  python eval/build_gold_v2.py [--check]

The builder is deterministic: it derives every expected value and source file
from data/synthetic/manifest.json and includes the existing 50-question gold
set as the regression subset. `--check` exits non-zero when the committed JSON
differs from a fresh build.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "data" / "synthetic" / "manifest.json"
LEGACY_GOLD_PATH = ROOT / "data" / "synthetic" / "gold_qa.json"
OUTPUT_PATH = ROOT / "eval" / "gold_qa_v2.json"

NEAR_MISS_CODES = {"ATL-2024-0018", "WHL-2024-0031", "GCP-2024-0024"}

QUARTER_RANGES = {
    "Q1 2024": ("2024-01-01", "2024-03-31"),
    "Q2 2024": ("2024-04-01", "2024-06-30"),
    "Q3 2024": ("2024-07-01", "2024-09-30"),
    "Q4 2024": ("2024-10-01", "2024-12-31"),
}

QUARTER_FR = {
    "Q1 2024": "premier trimestre 2024",
    "Q2 2024": "second trimestre 2024",
    "Q3 2024": "troisième trimestre 2024",
    "Q4 2024": "quatrième trimestre 2024",
}

DATE_RANGE_QUERIES = [
    ("2024-01-01", "2024-03-31", "in Q1 2024", "au premier trimestre 2024"),
    ("2024-04-01", "2024-06-30", "in Q2 2024", "au deuxième trimestre 2024"),
    ("2024-07-01", "2024-09-30", "in Q3 2024", "au troisième trimestre 2024"),
    ("2024-10-01", "2024-12-31", "in Q4 2024", "au quatrième trimestre 2024"),
    ("2024-01-01", "2024-12-31", "in 2024", "en 2024"),
    ("2024-01-01", "2024-06-30", "between January and June 2024", "entre janvier et juin 2024"),
    ("2024-07-01", "2024-12-31", "between July and December 2024", "entre juillet et décembre 2024"),
    ("2024-01-01", "2024-03-31", "between January and March 2024", "entre janvier et mars 2024"),
    ("2024-04-01", "2024-06-30", "between April and June 2024", "entre avril et juin 2024"),
    ("2024-07-01", "2024-09-30", "between July and September 2024", "entre juillet et septembre 2024"),
    ("2024-10-01", "2024-12-31", "between October and December 2024", "entre octobre et décembre 2024"),
    ("2024-01-01", "2024-04-30", "between January and April 2024", "entre janvier et avril 2024"),
    ("2024-01-01", "2024-05-31", "between January and May 2024", "entre janvier et mai 2024"),
    ("2024-02-01", "2024-05-31", "between February and May 2024", "entre février et mai 2024"),
    ("2024-03-01", "2024-06-30", "between March and June 2024", "entre mars et juin 2024"),
    ("2024-04-01", "2024-07-31", "between April and July 2024", "entre avril et juillet 2024"),
    ("2024-05-01", "2024-08-31", "between May and August 2024", "entre mai et août 2024"),
    ("2024-06-01", "2024-09-30", "between June and September 2024", "entre juin et septembre 2024"),
    ("2024-07-01", "2024-10-31", "between July and October 2024", "entre juillet et octobre 2024"),
    ("2024-08-01", "2024-11-30", "between August and November 2024", "entre août et novembre 2024"),
    ("2024-09-01", "2024-12-31", "between September and December 2024", "entre septembre et décembre 2024"),
    ("2024-10-01", "2024-11-30", "between October and November 2024", "entre octobre et novembre 2024"),
]


def format_amount(value: float, currency: str) -> str:
    if currency == "XOF":
        return f"{int(round(value)):,}".replace(",", " ") + " FCFA"
    return f"{value:,.2f} {currency}"


def format_value_blob(values: list[dict]) -> str:
    return " + ".join(
        f"{format_amount(float(v['value']), v['currency'])}" for v in values
    )


def infer_answer_lang(files: list[str], docs_by_file: dict[str, dict]) -> str:
    langs = {docs_by_file[f]["lang"] for f in files if f in docs_by_file}
    if len(langs) == 1:
        return next(iter(langs))
    return "mixed"


def in_range(doc: dict, start: str, end: str) -> bool:
    return start <= doc["date"] <= end


def currencies_in_range(items: list[dict], start: str, end: str) -> list[dict]:
    out: dict[str, float] = {}
    for item in items:
        if in_range(item, start, end):
            cur = item["currency"]
            out[cur] = round(out.get(cur, 0.0) + float(item["total"]), 2)
    return [{"currency": cur, "value": val} for cur, val in sorted(out.items())]


def _gold(
    qid: str,
    category: str,
    question: str,
    question_lang: str,
    answer_doc_lang: str,
    expected_route: str,
    answer: str,
    values: list[dict] | None,
    source: str,
    files: list[str],
    tags: list[str],
) -> dict:
    return {
        "id": qid,
        "category": category,
        "question": question,
        "question_lang": question_lang,
        "answer_doc_lang": answer_doc_lang,
        "expected_route": expected_route,
        "gold_answer": answer,
        "gold_values": values or [],
        "gold_source": source,
        "gold_files": sorted(files),
        "tags": sorted(set(tags)),
    }


def normalize_legacy(legacy: list[dict], docs_by_file: dict[str, dict]) -> list[dict]:
    out: list[dict] = []
    for item in legacy:
        question_lang = item.get("question_lang", item["lang"])
        expected_route = item.get("expected_route", item["sql_path"])
        files = list(item.get("gold_files") or [])
        if item.get("gold_source"):
            files = sorted(set(files + [item["gold_source"]]))
        answer_doc_lang = item.get("answer_doc_lang") or infer_answer_lang(files, docs_by_file)
        tags = ["legacy"]
        if expected_route == "semantic":
            tags.append("semantic")
        if len(item.get("gold_values") or []) > 1:
            tags.append("currency_ambiguity")
        if re.search(r"\b(q[1-4]|2024|month|quarter|trimestre|january|february|march|april|may|june|july|august|september|october|november|december)\b", item["question"], re.IGNORECASE):
            tags.append("date_range")
        if question_lang != answer_doc_lang:
            tags.append("cross_language")
        out.append(
            _gold(
                item["id"],
                item["category"],
                item["question"],
                question_lang,
                answer_doc_lang,
                expected_route,
                item["gold_answer"],
                item.get("gold_values") or [],
                item["gold_source"],
                files,
                tags,
            )
        )
    return out


def build_amount_questions(invoices: list[dict], receipts: list[dict]) -> list[dict]:
    out: list[dict] = []
    index = 0
    for kind, docs in (("invoice", invoices), ("receipt", receipts)):
        for doc in docs:
            index += 1
            amount = float(doc["total"] if kind == "invoice" else doc["amount"])
            currency = doc["currency"]
            for language in ("en", "fr"):
                if language == "en":
                    question = f"What is the total amount shown on {kind} {doc['code']}?"
                else:
                    noun = "facture" if kind == "invoice" else "reçu"
                    question = f"Quel est le montant total indiqué sur {noun} {doc['code']} ?"
                tags = ["cross_language"] if language != doc["lang"] else []
                out.append(
                    _gold(
                        f"v2_amount_{index:03d}_{language}",
                        "numeric_extraction",
                        question,
                        language,
                        doc["lang"],
                        "sql",
                        format_amount(amount, currency),
                        [{"currency": currency, "value": amount}],
                        doc["file"],
                        [doc["file"]],
                        tags,
                    )
                )
    return out


def build_contract_questions(contracts_by_file: dict[str, dict]) -> list[dict]:
    lease = contracts_by_file["contrat_bail_entrepot.pdf"]
    senexport = contracts_by_file["contrat_appro_senexport.pdf"]
    credit = contracts_by_file["convention_credit_bancaire.pdf"]
    facts = [
        ("warehouse_rent", lease, "loyer|rent", {"currency": "XOF", "value": lease["clauses"]["monthly_rent_fcfa"]}, "What is the monthly rent of the warehouse lease?", "Quel est le loyer mensuel du bail de l'entrepôt ?", "rent per month"),
        ("lease_term", lease, "term|duration", {"currency": "count", "value": lease["clauses"]["term_months"]}, "How many months does the warehouse lease last?", "Combien de mois dure le bail de l'entrepôt ?", "term months"),
        ("lease_deposit", lease, "deposit|dépôt", {"currency": "months", "value": lease["clauses"]["deposit_months"]}, "How much deposit is required for the warehouse lease?", "Quel dépôt de garantie est exigé pour le bail de l'entrepôt ?", "deposit months"),
        ("lease_penalty", lease, "penalty|pénalité", {"currency": "pct", "value": lease["clauses"]["late_penalty_pct"]}, "What is the late payment penalty in the warehouse lease?", "Quelle est la pénalité de retard dans le bail de l'entrepôt ?", "penalty percentage"),
        ("senexport_penalty", senexport, "penalty|pénalité", {"currency": "pct", "value": senexport["clauses"]["late_penalty_pct"]}, "What late payment penalty applies in the SENEXPORT supply agreement?", "Quelle pénalité de retard s'applique dans le contrat SENEXPORT ?", "penalty percentage"),
        ("senexport_terms", senexport, "payment terms|conditions de paiement", {"currency": "days", "value": senexport["clauses"]["payment_days"]}, "What are the payment terms in the SENEXPORT supply agreement?", "Quelles sont les conditions de paiement du contrat SENEXPORT ?", "payment days"),
        ("credit_amount", credit, "credit line|ligne de crédit", {"currency": "XOF", "value": credit["clauses"]["credit_line_fcfa"]}, "What is the amount of the bank credit line?", "Quel est le montant de la ligne de crédit bancaire ?", "credit line amount"),
        ("credit_interest", credit, "interest|intérêt", {"currency": "pct", "value": credit["clauses"]["interest_pct"]}, "What interest rate is charged on the bank credit line?", "Quel est le taux d'intérêt sur la ligne de crédit bancaire ?", "interest rate"),
    ]
    out: list[dict] = []
    for fact_id, doc, trigger, value, en_question, fr_question, answer_label in facts:
        for language, question in (("en", en_question), ("fr", fr_question)):
            tags = ["contract_clause"]
            if language != doc["lang"]:
                tags.append("cross_language")
            out.append(
                _gold(
                    f"v2_contract_{fact_id}_{language}",
                    "contract",
                    question,
                    language,
                    doc["lang"],
                    "sql",
                    answer_label,
                    [value],
                    doc["file"],
                    [doc["file"]],
                    tags,
                )
            )
    return out


def build_global_date_questions(invoices: list[dict], receipts: list[dict]) -> list[dict]:
    out: list[dict] = []
    for quarter, (start, end) in QUARTER_RANGES.items():
        issued = [doc for doc in invoices if in_range(doc, start, end)]
        receipts_in = [doc for doc in receipts if in_range(doc, start, end)]
        files = [doc["file"] for doc in issued + receipts_in]
        values = currencies_in_range(issued, start, end)
        receipt_total = round(sum(float(doc["amount"]) for doc in receipts_in), 2)
        answer_langs = {doc["lang"] for doc in issued + receipts_in}
        receipt_langs = {doc["lang"] for doc in receipts_in}
        receipt_answer_lang = "mixed" if len(receipt_langs) > 1 else next(iter(receipt_langs))

        for language in ("en", "fr"):
            list_question = (
                f"Which invoices were issued in {quarter}?"
                if language == "en"
                else f"Quelles factures ont été émises au {QUARTER_FR[quarter]} ?"
            )
            total_question = (
                f"What is the total value of invoices issued in {quarter}?"
                if language == "en"
                else f"Quelle est la valeur totale des factures émises au {QUARTER_FR[quarter]} ?"
            )
            receipt_question = (
                f"List the receipts from {quarter}."
                if language == "en"
                else f"Liste les reçus du {QUARTER_FR[quarter]}."
            )
            base_tags = ["date_range"]
            if len(values) > 1:
                base_tags.append("currency_ambiguity")
            answer_lang = "mixed" if len(answer_langs) > 1 else next(iter(answer_langs))

            out.append(
                _gold(
                    f"v2_date_list_{quarter.replace(' ', '_')}_{language}",
                    "temporal",
                    list_question,
                    language,
                    answer_lang,
                    "sql",
                    ", ".join(doc["code"] for doc in issued),
                    [],
                    issued[0]["file"] if issued else receipts_in[0]["file"],
                    [doc["file"] for doc in issued],
                    base_tags,
                )
            )
            out.append(
                _gold(
                    f"v2_date_total_{quarter.replace(' ', '_')}_{language}",
                    "aggregation",
                    total_question,
                    language,
                    answer_lang,
                    "sql",
                    format_value_blob(values),
                    values,
                    issued[0]["file"] if issued else receipts_in[0]["file"],
                    [doc["file"] for doc in issued],
                    base_tags,
                )
            )
            out.append(
                _gold(
                    f"v2_date_receipts_{quarter.replace(' ', '_')}_{language}",
                    "temporal",
                    receipt_question,
                    language,
                    receipt_answer_lang,
                    "sql",
                    ", ".join(doc["code"] for doc in receipts_in),
                    [{"currency": "XOF", "value": receipt_total}],
                    receipts_in[0]["file"] if receipts_in else issued[0]["file"],
                    [doc["file"] for doc in receipts_in],
                    ["date_range"],
                )
            )
    return out


def build_supplier_date_questions(invoices: list[dict], suppliers: list[str]) -> list[dict]:
    out: list[dict] = []
    for index, supplier in enumerate(suppliers, start=1):
        supplier_invoices = [doc for doc in invoices if doc["supplier"] == supplier]
        quarter = next(
            q for q, (start, end) in QUARTER_RANGES.items()
            if any(in_range(doc, start, end) for doc in supplier_invoices)
        )
        start, end = QUARTER_RANGES[quarter]
        rows = [doc for doc in supplier_invoices if in_range(doc, start, end)]
        values = currencies_in_range(rows, start, end)
        files = [doc["file"] for doc in rows]
        answer_lang = "mixed" if len({doc["lang"] for doc in rows}) > 1 else rows[0]["lang"]
        for language in ("en", "fr"):
            question = (
                f"What was the total spend with {supplier} in {quarter}?"
                if language == "en"
                else f"Quelle est la dépense totale avec {supplier} au {QUARTER_FR[quarter]} ?"
            )
            out.append(
                _gold(
                    f"v2_supplier_range_{index:02d}_{language}",
                    "temporal",
                    question,
                    language,
                    answer_lang,
                    "sql",
                    format_value_blob(values),
                    values,
                    rows[0]["file"],
                    files,
                    ["date_range"],
                )
            )
    return out


def build_currency_questions(invoices: list[dict]) -> list[dict]:
    out: list[dict] = []
    for index, (start, end, phrase_en, _phrase_fr) in enumerate(DATE_RANGE_QUERIES, start=1):
        rows = [doc for doc in invoices if in_range(doc, start, end)]
        values = currencies_in_range(rows, start, end)
        if len(values) <= 1 or not rows:
            continue
        files = [doc["file"] for doc in rows]
        question = f"How much was the total value of all invoices issued {phrase_en}?"
        out.append(
            _gold(
                f"v2_currency_{index:02d}",
                "aggregation",
                question,
                "en",
                "mixed",
                "sql",
                format_value_blob(values),
                values,
                rows[0]["file"],
                files,
                ["currency_ambiguity", "date_range"],
            )
        )
    return out


def build_near_miss_questions(invoices: list[dict]) -> list[dict]:
    out: list[dict] = []
    suppliers = [
        ("Africa Textiles Limited", "Africa Textiles Limited", "espace"),
        ("Weave House Ghana Limited", "Weave House Ghana Limited", "espace"),
        ("Groupe Comptoir du Dakar", "Groupe Comptoir du Dakar", "espace"),
    ]
    for index, (canonical, _alias, _marker) in enumerate(suppliers, start=1):
        rows = [doc for doc in invoices if doc["supplier"] == canonical]
        if not rows:
            raise ValueError(f"near-miss supplier missing from manifest: {canonical}")
        doc = rows[0]
        amount = float(doc["total"])
        for language in ("en", "fr"):
            noun = "facture" if language == "fr" else "invoice"
            if language == "en":
                amount_question = f"What is the total amount shown on invoice {doc['code']}?"
                total_question = f"What was the total spend with {canonical} in 2024?"
            else:
                amount_question = f"Quel est le montant total indiqué sur la facture {doc['code']} ?"
                total_question = f"Quelle est la dépense totale avec {canonical} en 2024 ?"
            out.append(
                _gold(
                    f"v2_near_miss_amount_{index:02d}_{language}",
                    "near_miss",
                    amount_question,
                    language,
                    doc["lang"],
                    "sql",
                    format_amount(amount, doc["currency"]),
                    [{"currency": doc["currency"], "value": amount}],
                    doc["file"],
                    [doc["file"]],
                    ["near_miss"] + (["cross_language"] if language != doc["lang"] else []),
                )
            )
            out.append(
                _gold(
                    f"v2_near_miss_total_{index:02d}_{language}",
                    "near_miss",
                    total_question,
                    language,
                    doc["lang"],
                    "sql",
                    format_amount(amount, doc["currency"]),
                    [{"currency": doc["currency"], "value": amount}],
                    doc["file"],
                    [doc["file"]],
                    ["near_miss"] + (["cross_language"] if language != doc["lang"] else []),
                )
            )
    return out


def build_semantic_questions(contracts_by_file: dict[str, dict]) -> list[dict]:
    lease_file = "contrat_bail_entrepot.pdf"
    facts = [
        ("rent", "Summarize the rent terms in the warehouse lease.", "Résumez les conditions de loyer du bail de l'entrepôt."),
        ("penalty", "Summarize the late payment penalty in the warehouse lease.", "Résumez la pénalité de retard dans le bail de l'entrepôt."),
    ]
    out: list[dict] = []
    for fact_id, en_question, fr_question in facts:
        for language, question in (("en", en_question), ("fr", fr_question)):
            out.append(
                _gold(
                    f"v2_semantic_lease_{fact_id}_{language}",
                    "contract",
                    question,
                    language,
                    contracts_by_file[lease_file]["lang"],
                    "semantic",
                    "Rent, penalty, and deposit terms come from the cited warehouse lease.",
                    [],
                    lease_file,
                    [lease_file],
                    ["semantic"],
                )
            )
    return out


def build_gold_v2(manifest: dict, legacy: list[dict]) -> list[dict]:
    invoices = sorted(manifest["invoices"], key=lambda doc: doc["code"])
    receipts = sorted(manifest["receipts"], key=lambda doc: doc["code"])
    contracts = {doc["file"]: doc for doc in manifest["contracts"]}
    docs_by_file = {
        doc["file"]: doc
        for doc in invoices + receipts + [dict(c, doc_type="contract") for c in contracts.values()]
    }
    docs_by_file.update({doc["file"]: dict(doc, doc_type="statement") for doc in manifest["statements"]})

    original_invoices = [doc for doc in invoices if doc["code"] not in NEAR_MISS_CODES]
    near_miss_invoices = [doc for doc in invoices if doc["code"] in NEAR_MISS_CODES]

    recognized_suppliers = [
        "AfricaTextiles Ltd",
        "Africa Textiles Limited",
        "Groupe Comptoir de Dakar",
        "Groupe Comptoir du Dakar",
        "SENEXPORT SA",
        "IndoFab Textiles",
        "WeaveHouse Ghana Ltd",
        "Weave House Ghana Limited",
        "Cotonou Fabrics SARL",
        "Tissus du Plateau SARL",
    ]

    items = normalize_legacy(legacy, docs_by_file)
    items += build_amount_questions(original_invoices, receipts)
    items += build_contract_questions(contracts)
    items += build_global_date_questions(invoices, receipts)
    items += build_supplier_date_questions(invoices, recognized_suppliers)
    items += build_currency_questions(invoices)
    items += build_near_miss_questions(near_miss_invoices)
    items += build_semantic_questions(contracts)

    ids = [item["id"] for item in items]
    questions = [item["question"] for item in items]
    if len(ids) != len(set(ids)):
        duplicate_ids = sorted({qid for qid in ids if ids.count(qid) > 1})
        raise ValueError(f"duplicate gold ids: {duplicate_ids}")
    legacy_items = items[:len(legacy)]
    legacy_question_counts: dict[str, int] = {}
    for item in legacy_items:
        legacy_question_counts[item["question"]] = legacy_question_counts.get(item["question"], 0) + 1
    for question in sorted({q for q in questions if questions.count(q) > 1}):
        actual = questions.count(question)
        expected = legacy_question_counts.get(question, 0)
        if actual != expected:
            raise ValueError(
                f"duplicate gold question count {actual} != regression baseline {expected}: {question}"
            )
    if len(items) < 200:
        raise ValueError(f"gold v2 too small: {len(items)}")
    return items


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the Eval v2 gold QA set.")
    parser.add_argument("--check", action="store_true", help="verify the committed file matches a fresh build")
    args = parser.parse_args()

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    legacy = json.loads(LEGACY_GOLD_PATH.read_text(encoding="utf-8"))
    items = build_gold_v2(manifest, legacy)

    if args.check:
        committed = json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
        if committed != items:
            print(f"GOLD CHECK FAILED: {OUTPUT_PATH}", file=sys.stderr)
            return 1
        print(f"GOLD CHECK OK ({len(items)} cases)")
        return 0

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(items, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"gold v2 ({len(items)} cases) -> {OUTPUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())