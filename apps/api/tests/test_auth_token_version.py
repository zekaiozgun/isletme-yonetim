from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.core.config import get_settings
from app.main import fx_warm_cache
from app.modules.auth.dependencies import get_current_user
from app.modules.auth.security import JWT_ALGORITHM, create_access_token, decode_access_token, decode_token_claims


def _make_request(auth_header: str | None) -> Request:
    headers = []
    if auth_header is not None:
        headers.append((b"authorization", auth_header.encode("utf-8")))
    return Request({"type": "http", "headers": headers})


def test_create_and_decode_token_with_version() -> None:
    token = create_access_token(42, token_version=3)
    assert decode_token_claims(token) == (42, 3)
    assert decode_access_token(token) == 42


def test_legacy_token_without_tv_defaults_to_version_1() -> None:
    settings = get_settings()
    expire = datetime.now(timezone.utc) + timedelta(minutes=10)
    legacy_token = jwt.encode({"sub": "7", "exp": expire}, settings.jwt_secret_key, algorithm=JWT_ALGORITHM)
    assert decode_token_claims(legacy_token) == (7, 1)


def test_get_current_user_rejects_mismatched_token_version(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_user = SimpleNamespace(id=5, is_active=True, token_version=2)
    monkeypatch.setattr("app.modules.auth.service.get_user_by_id", lambda _db, _uid: fake_user)

    old_token = create_access_token(5, token_version=1)
    with pytest.raises(HTTPException) as exc_info:
        get_current_user(_make_request(f"Bearer {old_token}"), db=None)  # type: ignore[arg-type]
    assert exc_info.value.status_code == 401

    fresh_token = create_access_token(5, token_version=2)
    resolved = get_current_user(_make_request(f"Bearer {fresh_token}"), db=None)  # type: ignore[arg-type]
    assert resolved is fake_user


def test_fx_warm_cache_secret_enforcement(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.modules.fx.service.warm_cache", lambda _db: {"warmed": 1})

    # Secret bosken geriye uyumlu olarak acik calisir
    monkeypatch.setattr("app.main.get_settings", lambda: SimpleNamespace(fx_warm_cache_secret=""))
    assert fx_warm_cache(db=None, x_cron_secret=None) == {"warmed": 1}  # type: ignore[arg-type]

    # Secret tanimliyken eksik veya yanlis baslik 403 doner
    monkeypatch.setattr("app.main.get_settings", lambda: SimpleNamespace(fx_warm_cache_secret="top-secret-123"))
    with pytest.raises(HTTPException) as missing_exc:
        fx_warm_cache(db=None, x_cron_secret=None)  # type: ignore[arg-type]
    assert missing_exc.value.status_code == 403

    with pytest.raises(HTTPException) as wrong_exc:
        fx_warm_cache(db=None, x_cron_secret="wrong")  # type: ignore[arg-type]
    assert wrong_exc.value.status_code == 403

    # Dogru baslikla basarili olur
    assert fx_warm_cache(db=None, x_cron_secret="top-secret-123") == {"warmed": 1}  # type: ignore[arg-type]
