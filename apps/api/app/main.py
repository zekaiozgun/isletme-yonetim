import logging
import secrets

import sentry_sdk
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core import audit  # noqa: F401 - import kaydi tetikler (mapper event listener'lari)
from app.core.config import get_settings
from app.core.database import get_db
from app.core.exceptions import ConflictError, DomainError, NotFoundError
from app.core.request_context import current_user_id
from app.modules.ai_assistant.router import router as ai_assistant_router
from app.modules.animal.router import router as animal_router
from app.modules.audit.router import router as audit_router
from app.modules.auth.dependencies import extract_bearer_token, get_current_user
from app.modules.auth.router import router as auth_router
from app.modules.auth.security import decode_access_token
from app.modules.breeding.router import router as breeding_router
from app.modules.death.router import router as death_router
from app.modules.evaluation.router import router as evaluation_router
from app.modules.expense.router import router as expense_router
from app.modules.feed.router import router as feed_router
from app.modules.fx import service as fx_service
from app.modules.genetic_resource.router import router as genetic_resource_router
from app.modules.health.router import router as health_router
from app.modules.pdf_export.router import router as pdf_export_router
from app.modules.pen.router import router as pen_router
from app.modules.reports.router import router as reports_router
from app.modules.sale.router import router as sale_router
from app.modules.valuation.router import router as valuation_router
from app.modules.weight.router import router as weight_router

settings = get_settings()

# DSN gizli bir anahtar degildir (Sentry'nin kendi dokumantasyonu istemci
# tarafi/genel kodlara gomulmesini onerir - sadece olay GONDERMEK icin
# kullanilir, okuma yetkisi vermez), bu yuzden dogrudan koda yazilmasi
# guvenlik riski olusturmaz.
# Hata izleme SDK'sindaki olasi bir uyumsuzluk ana uygulamayi asla
# cokertmemeli; baslatma hatasi yakalanip loglanir.
try:
    sentry_sdk.init(
        dsn="https://e12046afa4a95f169bc2b88b0a406b19@o4511835793915904.ingest.de.sentry.io/4511835813249104",
        send_default_pii=False,
    )
except Exception:
    logging.getLogger(__name__).warning("Sentry baslatilamadi, uygulama Sentry olmadan devam ediyor", exc_info=True)

app = FastAPI(title="İşletme Yönetim API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# Mobil baglantida buyuk JSON listelerini (hayvanlar, raporlar vb.) %70-85 kucultur.
app.add_middleware(GZipMiddleware, minimum_size=1000)


@app.middleware("http")
async def set_current_user_context(request: Request, call_next):
    """current_user_id contextvar'ini istegin EN DISINDAKI async baglamda
    (route/dependency'lerin calistigi threadpool'lardan ONCE) set eder.
    Boylece her run_in_threadpool cagrisi bu degeri iceren bir context
    kopyalar - get_current_user Depends'i icinde set etmeye calismak
    islemez (o zaten ayri bir threadpool cagrisidir, disariya yazamaz).
    Bu middleware sadece audit log icin gozlemseldir; yetkilendirmeyi
    hala get_current_user/require_admin (401/403) yapar."""
    token = extract_bearer_token(request)
    user_id = decode_access_token(token) if token else None
    reset_token = current_user_id.set(user_id)
    try:
        response = await call_next(request)
        # Arama motoru ve harici yapay zeka tarayıcılarının indekslemesini engelle.
        response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        return response
    finally:
        current_user_id.reset(reset_token)


# /auth/login (ve /health, asagida) girissiz erisilebilen tek uc noktalar -
# geri kalan tum router'lar get_current_user'a bagimli, gecerli bir JWT
# (Authorization: Bearer ...) olmadan 401 doner.
app.include_router(auth_router)
app.include_router(audit_router)

for router in (
    animal_router,
    pen_router,
    genetic_resource_router,
    weight_router,
    breeding_router,
    health_router,
    feed_router,
    sale_router,
    death_router,
    evaluation_router,
    expense_router,
    reports_router,
    valuation_router,
    pdf_export_router,
    ai_assistant_router,
):
    app.include_router(router, dependencies=[Depends(get_current_user)])


@app.exception_handler(NotFoundError)
def handle_not_found(request: Request, exc: NotFoundError) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(ConflictError)
def handle_conflict(request: Request, exc: ConflictError) -> JSONResponse:
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(DomainError)
def handle_domain_error(request: Request, exc: DomainError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.get("/health", operation_id="health_get")
@app.head("/health", operation_id="health_head")
def health() -> dict[str, str]:
    return {"status": "ok"}


# Gunluk GitHub Actions is akisi (fx-rate-warmup.yml) tarafindan tetiklenir.
# FX_WARM_CACHE_SECRET ortam degiskeni tanimliysa X-Cron-Secret basligi
# zorunlu tutulur; tanimli degilse geriye uyumlu olarak acik calisir.
@app.get("/fx/warm-cache")
def fx_warm_cache(
    db: Session = Depends(get_db),
    x_cron_secret: str | None = Header(default=None, alias="X-Cron-Secret"),
) -> dict[str, float | int]:
    expected = get_settings().fx_warm_cache_secret
    if expected and not secrets.compare_digest(x_cron_secret or "", expected):
        raise HTTPException(status_code=403, detail="Geçersiz veya eksik cron anahtarı.")
    return fx_service.warm_cache(db)
