from __future__ import annotations

from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "src" / "ui" / "app.py"

streamlit = pytest.importorskip("streamlit")


@pytest.fixture
def app_test(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    from src.storage.store import FinanceStore

    store = FinanceStore(tmp_path / "smebrief.db")
    doc_id = store.upsert_document(
        "invoice_AT-2024-0007.pdf", doc_type="invoice", lang="en", date="2024-01-15"
    )
    store.set_invoice(
        doc_id,
        number="AT-2024-0007",
        date="2024-01-15",
        supplier="AfricaTextiles Ltd",
        buyer="Aya Traoré (Import/Export)",
        currency="USD",
        amount=7000.0,
        vat=1120.0,
        vat_rate=16.0,
        total=8120.0,
        paid=False,
        payment_terms="Net 30 days",
    )
    monkeypatch.setattr("src.storage.store.get_store", lambda: store)

    at = AppTest.from_file(str(APP), default_timeout=90)
    at.run()
    yield at
    store.close()


def test_ui_boots_without_exceptions(app_test) -> None:
    assert len(app_test.exception) == 0
    assert len(app_test.text_input) == 1
    assert len(app_test.button) == 11


def test_ui_suggestion_chip_answers(app_test) -> None:
    app_test.button[0].click()
    app_test.run()
    assert len(app_test.exception) == 0
    history = app_test.session_state["history"]
    assert len(history) == 1
    turn = history[0]
    assert turn["question"]
    assert turn["text"]
    assert turn["files"]


def test_ui_sql_question_via_form(app_test) -> None:
    app_test.text_input[0].set_value("What was invoice AT-2024-0007?")
    app_test.button[-1].click()
    app_test.run()
    assert len(app_test.exception) == 0
    history = app_test.session_state["history"]
    assert len(history) >= 1
    turn = history[-1]
    assert turn["route"] == "SQL"
    assert turn["text"] == "8,120.00 USD"
    assert turn["files"] == ["invoice_AT-2024-0007.pdf"]


def test_ui_format_answer_renders_values_and_sources() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("ui_app", APP)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)

    lines = mod.format_answer(
        {
            "text": "8,120.00 USD",
            "values": [{"currency": "USD", "value": 8120.0}],
            "files": ["invoice_AT-2024-0007.pdf"],
            "route": "SQL",
        }
    )
    assert "8,120.00 USD" in lines[0]
    assert any(line.startswith("**Values:**") for line in lines)
    assert any(line.startswith("**Sources:**") for line in lines)
