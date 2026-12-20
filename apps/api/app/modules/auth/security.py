"""Sifre hash'leme ve JWT uretimi/dogrulamasi."""

from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.core.config import get_settings

JWT_ALGORITHM = "HS256"


def hash_password(plain_password: str) -> str:
    hashed = bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt())
    return hashed.decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))


def create_access_token(user_id: int, token_version: int = 1) -> str:
    settings = get_settings()
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)
    payload = {"sub": str(user_id), "tv": token_version, "exp": expire}
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=JWT_ALGORITHM)


def decode_token_claims(token: str) -> tuple[int, int] | None:
    """Gecerliyse (user_id, token_version) doner, gecersiz/suresi dolmussa None doner.

    Migrasyon oncesi uretilmis ve 'tv' alani tasimayan eski token'lar tv=1
    kabul edilir; boylece dagitim aninda kimse gereksiz yere cikis yapmaz,
    ancak ilk revoke/sifre degisikliginde (token_version >= 2) aninda dusulur.
    """
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[JWT_ALGORITHM])
    except jwt.InvalidTokenError:
        return None
    try:
        user_id = int(payload["sub"])
        token_version = int(payload.get("tv", 1))
        return (user_id, token_version)
    except (KeyError, ValueError, TypeError):
        return None


def decode_access_token(token: str) -> int | None:
    """Gecerliyse user_id doner, gecersiz/suresi dolmussa None doner."""
    claims = decode_token_claims(token)
    return claims[0] if claims is not None else None
