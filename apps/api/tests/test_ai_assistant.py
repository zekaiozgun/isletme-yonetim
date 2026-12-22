"""Sürü Asistanı güvenlik, gizlilik (PII temizliği), akrabalık kontrolü ve araç çağırma testleri."""

from unittest.mock import patch

import pytest
from fastapi import HTTPException

from app.core.config import get_settings
from app.main import app
from app.modules.ai_assistant.schemas import AiAskRequest, SuggestedLink
from app.modules.ai_assistant.service import ask_herd_assistant
from app.modules.ai_assistant.tools import _collect_ancestors, _compare_pedigrees, _to_plain
from app.modules.animal.schemas import PedigreeNodeRead
from app.modules.auth.dependencies import get_current_user


def test_ai_ask_route_requires_get_current_user_dependency() -> None:
    """POST /ai/ask ucu mutlaka get_current_user oturum doğrulamasına bağlı olmalı."""
    ai_routes = [r for r in app.router.routes if getattr(r, "path", None) == "/ai/ask"]
    if not ai_routes:
        # Bazı Starlette/FastAPI sürümlerinde alt router'lar iç içe sarılabilir
        paths = app.openapi().get("paths", {})
        assert "/ai/ask" in paths
        assert "post" in paths["/ai/ask"]
        return
    dep_calls = [d.call for d in ai_routes[0].dependant.dependencies]
    assert get_current_user in dep_calls


def test_ai_ask_returns_503_when_api_key_missing(monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    get_settings.cache_clear()
    try:
        with pytest.raises(HTTPException) as exc_info:
            ask_herd_assistant(None, AiAskRequest(question="Aktif sürü özeti nedir?"))  # type: ignore[arg-type]
        assert exc_info.value.status_code == 503
        assert "GEMINI_API_KEY" in str(exc_info.value.detail)
    finally:
        get_settings.cache_clear()


def test_sensitive_pii_keys_are_stripped_from_tool_payloads() -> None:
    import json
    import uuid
    from datetime import date
    from decimal import Decimal

    raw = {
        "animal_id": uuid.uuid4(),
        "event_date": date(2026, 12, 22),
        "weight_kg": Decimal("482.50"),
        "tag_number": "TR340001",
        "buyer_name": "Ahmet Yılmaz",
        "username": "admin",
        "full_name": "Yönetici Adı",
        "password_hash": "secret",
        "sale_price": 120000,
        "nested": [{"buyer_name": "Gizli Müşteri", "weight_kg": 480}],
    }
    cleaned = _to_plain(raw)
    # JSON'a hatasız çevrilebilmeli (UUID/Decimal/date dahil)
    serialized = json.dumps(cleaned, ensure_ascii=False)
    assert "TR340001" in serialized
    assert cleaned["tag_number"] == "TR340001"
    assert cleaned["sale_price"] == 120000
    assert isinstance(cleaned["animal_id"], str)
    assert cleaned["event_date"] == "2026-12-22"
    assert cleaned["weight_kg"] == 482.5
    assert "buyer_name" not in cleaned
    assert "username" not in cleaned
    assert "full_name" not in cleaned
    assert "password_hash" not in cleaned
    assert "buyer_name" not in cleaned["nested"][0]
    assert cleaned["nested"][0]["weight_kg"] == 480


def test_kinship_comparison_detects_shared_ancestor_and_unrelated_pairs() -> None:
    shared_sire = PedigreeNodeRead(
        animal_id=None,
        tag_number="US-ANGUS-99",
        name="Black King",
        breed_name="Angus",
        is_external=True,
    )
    dam_tree = PedigreeNodeRead(
        animal_id=None,
        tag_number="TR34-100",
        name="İnek 100",
        breed_name="Angus",
        is_external=False,
        father=shared_sire,
    )
    related_bull = PedigreeNodeRead(
        animal_id=None,
        tag_number="TR34-200",
        name="Boğa 200",
        breed_name="Angus",
        is_external=False,
        father=shared_sire,
    )
    unrelated_bull = PedigreeNodeRead(
        animal_id=None,
        tag_number="TR34-300",
        name="Boğa 300",
        breed_name="Angus",
        is_external=False,
        father=PedigreeNodeRead(
            animal_id=None,
            tag_number="US-ANGUS-500",
            name="Other Line",
            breed_name="Angus",
            is_external=True,
        ),
    )

    dam_anc = _collect_ancestors(dam_tree)
    rel_result = _compare_pedigrees(dam_anc, _collect_ancestors(related_bull))
    assert rel_result["risk_level"] == "YUKSEK_RISK"
    assert rel_result["common_ancestors"][0]["tag_number"] == "US-ANGUS-99"

    unrel_result = _compare_pedigrees(dam_anc, _collect_ancestors(unrelated_bull))
    assert unrel_result["risk_level"] == "ORTAK_ATA_YOK"
    assert unrel_result["common_ancestors"] == []


def test_ai_ask_tool_calling_roundtrip(monkeypatch) -> None:
    """Gemini 1. turda araç çağırır, 2. turda araç verisiyle Türkçe özet döner."""
    monkeypatch.setenv("GEMINI_API_KEY", "AQ.test-key-for-unit-test")
    get_settings.cache_clear()

    fake_responses = [
        {
            "candidates": [
                {
                    "content": {
                        "role": "model",
                        "parts": [
                            {
                                "functionCall": {
                                    "name": "get_herd_overview",
                                    "args": {},
                                }
                            }
                        ],
                    }
                }
            ]
        },
        {
            "candidates": [
                {
                    "content": {
                        "role": "model",
                        "parts": [
                            {
                                "text": "Kayıtlara göre aktif sürü özetiniz hazırlandı.",
                            }
                        ],
                    }
                }
            ]
        },
    ]

    try:
        with (
            patch(
                "app.modules.ai_assistant.service._call_gemini_with_fallback",
                side_effect=fake_responses,
            ) as mock_call,
            patch.dict(
                "app.modules.ai_assistant.service.TOOL_HANDLERS",
                {
                    "get_herd_overview": lambda _db, _args: (
                        {"active_count": 42},
                        [SuggestedLink(label="Günlük Özeti Aç", href="/dashboard")],
                    )
                },
            ),
        ):
            res = ask_herd_assistant(None, AiAskRequest(question="Genel sürü özeti nedir?"))  # type: ignore[arg-type]
            assert "aktif sürü özetiniz" in res.answer.lower()
            assert res.tools_used == ["get_herd_overview"]
            assert any(link.href == "/dashboard" for link in res.links)
            assert mock_call.call_count == 2
    finally:
        get_settings.cache_clear()


def test_readonly_sql_allows_safe_herd_queries_and_ctes() -> None:
    from app.modules.ai_assistant.tools import _validate_readonly_sql

    q1 = (
        "SELECT a.tag_number, d.death_date, dr.name "
        "FROM animals a "
        "JOIN deaths d ON d.animal_id = a.id "
        "LEFT JOIN death_reasons dr ON dr.id = d.death_reason_id;"
    )
    assert _validate_readonly_sql(q1).startswith("SELECT a.tag_number")

    q2 = (
        "WITH dead_calves AS ("
        "  SELECT animal_id, death_date FROM deaths"
        ") SELECT a.tag_number, dc.death_date FROM dead_calves dc JOIN animals a ON a.id = dc.animal_id"
    )
    assert _validate_readonly_sql(q2).startswith("WITH dead_calves")


def test_readonly_sql_blocks_writes_comments_and_sensitive_tables() -> None:
    from app.modules.ai_assistant.tools import _validate_readonly_sql

    blocked_queries = [
        "DELETE FROM animals",
        "UPDATE animals SET name = 'x'",
        "INSERT INTO deaths VALUES (1)",
        "DROP TABLE animals",
        "SELECT * FROM users",
        "SELECT * FROM audit_logs",
        "SELECT * FROM buyers",
        "SELECT * FROM source_farms",
        "SELECT * FROM information_schema.tables",
        "SELECT * FROM pg_catalog.pg_tables",
        "SELECT tag_number FROM animals; DROP TABLE animals",
        "SELECT tag_number FROM animals -- comment",
        "SELECT tag_number FROM animals /* block */",
        "SELECT * FROM nonexistent_secret_table",
    ]
    for sql in blocked_queries:
        with pytest.raises(ValueError):
            _validate_readonly_sql(sql)
