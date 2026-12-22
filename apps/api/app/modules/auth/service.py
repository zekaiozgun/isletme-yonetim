import threading
import time

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.modules.auth.models import User
from app.modules.auth.schemas import UserCreate
from app.modules.auth.security import hash_password, verify_password

# Her API isteginde (orn. paralel sayfa yuklemelerinde) Neon'a tekrar tekrar
# SELECT users gitmesini onlemek icin 30 saniyelik hafif bellek ici onbellek.
# Sifre degisimi, pasife alma veya oturum iptalinde aninda temizlenir.
_USER_CACHE_TTL_SECONDS = 30.0
_user_cache_lock = threading.Lock()
_user_cache: dict[int, tuple[float, User]] = {}


def _snapshot_user(user: User) -> User:
    return User(
        id=user.id,
        username=user.username,
        password_hash=user.password_hash,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
        token_version=user.token_version,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


def invalidate_user_cache(user_id: int) -> None:
    with _user_cache_lock:
        _user_cache.pop(user_id, None)


def clear_user_cache() -> None:
    with _user_cache_lock:
        _user_cache.clear()


def authenticate_user(db: Session, username: str, password: str) -> User | None:
    user = db.scalars(select(User).where(User.username == username)).first()
    if user is None or not user.is_active:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


def get_user_by_id(db: Session, user_id: int) -> User | None:
    now = time.monotonic()
    with _user_cache_lock:
        cached = _user_cache.get(user_id)
        if cached is not None and cached[0] > now:
            return cached[1]
    user = db.get(User, user_id)
    if user is None:
        return None
    snap = _snapshot_user(user)
    with _user_cache_lock:
        _user_cache[user_id] = (now + _USER_CACHE_TTL_SECONDS, snap)
    return snap


def list_users(db: Session) -> list[User]:
    return list(db.scalars(select(User).order_by(User.username)).all())


def any_user_exists(db: Session) -> bool:
    return db.scalars(select(User.id).limit(1)).first() is not None


def create_user(db: Session, data: UserCreate) -> User:
    user = User(
        username=data.username,
        password_hash=hash_password(data.password),
        full_name=data.full_name,
        role=data.role,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(f"'{data.username}' kullanıcı adı zaten kayıtlı.") from exc
    db.refresh(user)
    return user


def deactivate_user(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise NotFoundError(f"Kullanıcı bulunamadı: {user_id}")
    user.is_active = False
    user.token_version += 1
    db.commit()
    db.refresh(user)
    invalidate_user_cache(user_id)
    return user


def activate_user(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise NotFoundError(f"Kullanıcı bulunamadı: {user_id}")
    user.is_active = True
    db.commit()
    db.refresh(user)
    invalidate_user_cache(user_id)
    return user


def revoke_user_sessions(db: Session, user_id: int) -> User:
    """Kullanicinin tum cihazlardaki acik oturumlarini aninda sonlandirir."""
    user = db.get(User, user_id)
    if user is None:
        raise NotFoundError(f"Kullanıcı bulunamadı: {user_id}")
    user.token_version += 1
    db.commit()
    db.refresh(user)
    invalidate_user_cache(user_id)
    return user


def change_own_password(db: Session, user: User, current_password: str, new_password: str) -> bool:
    """Mevcut sifre eslesmezse False doner (router 400'e cevirir) - login'deki
    authenticate_user ile ayni desen: gecersizlik burada degil router'da HTTP
    hatasina cevrilir."""
    db_user = db.get(User, user.id)
    if db_user is None or not verify_password(current_password, db_user.password_hash):
        return False
    db_user.password_hash = hash_password(new_password)
    db_user.token_version += 1
    db.commit()
    invalidate_user_cache(db_user.id)
    return True


def reset_user_password(db: Session, user_id: int, new_password: str) -> User:
    """YONETICI'nin baska bir kullanicinin sifresini mevcut sifreyi bilmeden
    sifirlamasi - unutulan sifre senaryosu."""
    user = db.get(User, user_id)
    if user is None:
        raise NotFoundError(f"Kullanıcı bulunamadı: {user_id}")
    user.password_hash = hash_password(new_password)
    user.token_version += 1
    db.commit()
    db.refresh(user)
    invalidate_user_cache(user_id)
    return user
