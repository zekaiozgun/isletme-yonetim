"""Gemini API tabanlı, yalnızca işletme veritabanına dayanan Sürü Asistanı servisi.

Harici paket gerektirmeden Python standart kütüphanesi (urllib) ile çalışır ve
hem yeni AQ. hem eski AIza... anahtarlarıyla uyumlu `x-goog-api-key` başlığını
kullanır.
"""

import json
import logging
from typing import Any
from urllib import error as urlerror
from urllib import request as urlrequest

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.ai_assistant.schemas import AiAskRequest, AiAskResponse, SuggestedLink
from app.modules.ai_assistant.tools import GEMINI_FUNCTION_DECLARATIONS, TOOL_HANDLERS

logger = logging.getLogger(__name__)

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
MAX_TOOL_ROUNDS = 4
REQUEST_TIMEOUT_SECONDS = 30

SYSTEM_INSTRUCTION = """Sen bir büyükbaş hayvancılık işletmesinin yalnızca kendi yazılımındaki gerçek kayıtları kullanan salt okunur Sürü Asistanısın.

KESİN KURALLAR:
1. YALNIZCA araçlardan (tools) dönen gerçek veritabanı kayıtlarını kullan.
2. Veride olmayan hiçbir küpe numarası, tarih, kilo, tutar veya istatistik uydurma. Özet rapor araçları bireysel küpe numarası veya özel bir filtreyi içermiyorsa hemen `run_readonly_sql` aracıyla ham tablolardan (salt okunur SELECT) sorgula; sorgulamadan "sistemde yok" deme. Gerçekten kayıt bulunmazsa "Kayıtlarda bu bilgi bulunamadı" de.
3. Kullanıcı bilgileri, şifreler, müşteri/alıcı isimleri veya işletme dışı konular sorulursa kibarca yalnızca anonim sürü ve işletme kayıtlarıyla ilgili yardımcı olabileceğini belirt.
4. Kayıt ekleme, silme veya değiştirme yapamazsın; böyle bir istek gelirse kullanıcının ilgili ekrandan işlem yapması gerektiğini kısaca söyle.
5. Cevaplarını sade, anlaşılır, profesyonel Türkçe ile ver. Gerekirse kısa madde işaretleri veya küçük özet tablolar kullan; gereksiz uzatma.
6. Sağlık kayıtlarında veteriner teşhisi koyma, yalnızca sistemde kayıtlı hastalık/tedavi/arınma bilgilerini özetle."""


_CACHED_MODEL: str | None = None

DEFAULT_FALLBACK_MODELS = (
    "gemini-2.5-flash-lite",
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-flash-latest",
    "gemini-2.5-flash",
)


def _discover_available_models(api_key: str) -> list[str]:
    """Statik model adları 404 verirse Google AI Studio'nun bu anahtar için
    açtığı canlı model listesini sorgular ve generateContent destekleyen
    Flash modellerini önceliklendirir."""
    req = urlrequest.Request(
        f"{GEMINI_API_BASE}?pageSize=100",
        method="GET",
        headers={"x-goog-api-key": api_key},
    )
    try:
        with urlrequest.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        logger.warning("Gemini model listesi sorgulanamadi: %s", exc)
        return []

    flash_models: list[str] = []
    other_models: list[str] = []
    for item in payload.get("models") or []:
        methods = item.get("supportedGenerationMethods") or []
        if "generateContent" not in methods:
            continue
        raw_name = str(item.get("name") or "")
        short_name = raw_name.removeprefix("models/").strip()
        if not short_name:
            continue
        lower = short_name.lower()
        if any(skip in lower for skip in ("embedding", "imagen", "veo", "lyria", "tts", "audio", "transcribe", "live")):
            continue
        if "flash" in lower:
            flash_models.append(short_name)
        else:
            other_models.append(short_name)
    flash_models.sort(reverse=True)
    return flash_models + other_models


def _call_gemini(
    api_key: str,
    model: str,
    contents: list[dict[str, Any]],
) -> dict[str, Any]:
    url = f"{GEMINI_API_BASE}/{model}:generateContent"
    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
        "contents": contents,
        "tools": [{"functionDeclarations": GEMINI_FUNCTION_DECLARATIONS}],
        "generationConfig": {
            "temperature": 0.15,
            "maxOutputTokens": 1200,
        },
    }
    raw = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
    req = urlrequest.Request(
        url,
        data=raw,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
    )
    with urlrequest.urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _extract_gemini_error_message(raw_body: str) -> str:
    try:
        parsed = json.loads(raw_body)
        if isinstance(parsed, dict):
            err = parsed.get("error")
            if isinstance(err, dict):
                msg = str(err.get("message") or "").strip()
                if msg:
                    return msg[:180]
    except Exception:
        pass
    return ""


def _try_models(
    api_key: str,
    candidates: list[str],
    contents: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, str | None, urlerror.HTTPError | None]:
    last_404: urlerror.HTTPError | None = None
    for model in candidates:
        try:
            return _call_gemini(api_key, model, contents), model, None
        except urlerror.HTTPError as exc:
            if exc.code == 404:
                last_404 = exc
                logger.warning("Gemini modeli bulunamadi (%s), sonraki modele geciliyor.", model)
                continue
            if exc.code == 429:
                raise HTTPException(
                    status_code=429,
                    detail="Ücretsiz yapay zeka kullanım limitine ulaşıldı. Bir dakika bekleyip tekrar deneyin.",
                ) from exc
            if exc.code in (401, 403):
                raise HTTPException(
                    status_code=502,
                    detail="Yapay zeka API anahtarı doğrulanamadı. Render ortam ayarlarındaki GEMINI_API_KEY değerini kontrol edin.",
                ) from exc
            raw_body = exc.read().decode("utf-8", errors="ignore")[:800]
            logger.error("Gemini API HTTP %s (%s): %s", exc.code, model, raw_body[:300])
            reason = _extract_gemini_error_message(raw_body)
            detail = (
                f"Yapay zeka servisinden hata döndü (HTTP {exc.code}, {model}): {reason}"
                if reason
                else f"Yapay zeka servisinden geçici bir hata döndü (HTTP {exc.code}, {model}). Lütfen tekrar deneyin."
            )
            raise HTTPException(
                status_code=502,
                detail=detail,
            ) from exc
        except (urlerror.URLError, TimeoutError) as exc:
            logger.error("Gemini API baglanti hatasi: %s", exc)
            raise HTTPException(
                status_code=504,
                detail="Yapay zeka servisine şu an ulaşılamadı. Lütfen birkaç saniye sonra tekrar deneyin.",
            ) from exc
    return None, None, last_404


def _call_gemini_with_fallback(
    api_key: str,
    preferred_model: str,
    contents: list[dict[str, Any]],
) -> dict[str, Any]:
    global _CACHED_MODEL

    candidates: list[str] = []
    for name in (_CACHED_MODEL, preferred_model, *DEFAULT_FALLBACK_MODELS):
        clean = (name or "").strip()
        if clean and clean not in candidates:
            candidates.append(clean)

    result, used_model, last_404 = _try_models(api_key, candidates, contents)
    if result is not None:
        _CACHED_MODEL = used_model
        return result

    discovered = [m for m in _discover_available_models(api_key) if m not in candidates][:8]
    if discovered:
        result, used_model, last_404 = _try_models(api_key, discovered, contents)
        if result is not None:
            _CACHED_MODEL = used_model
            return result

    logger.error("Hicbir Gemini modeli calismadi: %s", last_404)
    tried = ", ".join(candidates[:4])
    raise HTTPException(
        status_code=502,
        detail=f"Uygun yapay zeka modeline erişilemedi ({tried}). Lütfen daha sonra tekrar deneyin.",
    )


def _extract_parts(response_json: dict[str, Any]) -> list[dict[str, Any]]:
    candidates = response_json.get("candidates") or []
    if not candidates:
        return []
    content = candidates[0].get("content") or {}
    return content.get("parts") or []


def ask_herd_assistant(db: Session, req: AiAskRequest) -> AiAskResponse:
    settings = get_settings()
    api_key = (settings.gemini_api_key or "").strip()
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="Sürü Asistanı henüz etkin değil (GEMINI_API_KEY tanımlı değil).",
        )

    try:
        contents: list[dict[str, Any]] = []
        for item in req.history[-4:]:
            role = "user" if item.role == "user" else "model"
            contents.append({"role": role, "parts": [{"text": item.text}]})
        contents.append({"role": "user", "parts": [{"text": req.question.strip()}]})

        tools_used: list[str] = []
        links_by_href: dict[str, SuggestedLink] = {}

        for _ in range(MAX_TOOL_ROUNDS):
            resp = _call_gemini_with_fallback(api_key, settings.gemini_model, contents)
            parts = _extract_parts(resp)

            function_calls = [p["functionCall"] for p in parts if "functionCall" in p]
            if not function_calls:
                text_chunks = [p.get("text", "") for p in parts if isinstance(p.get("text"), str)]
                answer = "\n".join(chunk.strip() for chunk in text_chunks if chunk.strip()).strip()
                if not answer:
                    answer = "Bu soru için kayıtlardan bir özet üretilemedi. Lütfen sorunuzu biraz daha açık yazın."
                return AiAskResponse(
                    answer=answer,
                    tools_used=tools_used,
                    links=list(links_by_href.values())[:5],
                )

            # Modelin araç çağrısını konuşma geçmişine ekle.
            contents.append({"role": "model", "parts": parts})

            response_parts: list[dict[str, Any]] = []
            for fc in function_calls:
                fn_name = str(fc.get("name") or "")
                fn_args = fc.get("args") if isinstance(fc.get("args"), dict) else {}
                handler = TOOL_HANDLERS.get(fn_name)
                if handler is None:
                    tool_result: dict[str, Any] = {"error": f"Tanımsız araç: {fn_name}"}
                else:
                    if fn_name not in tools_used:
                        tools_used.append(fn_name)
                    try:
                        tool_result, tool_links = handler(db, fn_args)
                        for link in tool_links:
                            links_by_href.setdefault(link.href, link)
                    except Exception:
                        logger.exception("Suru asistani araci hata verdi: %s", fn_name)
                        tool_result = {"error": "Bu kayıt grubu okunurken geçici bir hata oluştu."}

                response_parts.append(
                    {
                        "functionResponse": {
                            "name": fn_name,
                            "response": {"result": tool_result},
                        }
                    }
                )

            contents.append({"role": "user", "parts": response_parts})

        # Maksimum araç turu dolduysa son bir metin yanıtı iste.
        final_resp = _call_gemini_with_fallback(api_key, settings.gemini_model, contents)
        final_parts = _extract_parts(final_resp)
        text_chunks = [p.get("text", "") for p in final_parts if isinstance(p.get("text"), str)]
        answer = "\n".join(chunk.strip() for chunk in text_chunks if chunk.strip()).strip()
        if not answer:
            answer = "Kayıtlar incelendi ancak özet oluşturulamadı. Lütfen soruyu daha dar bir aralıkla tekrar deneyin."
        return AiAskResponse(
            answer=answer,
            tools_used=tools_used,
            links=list(links_by_href.values())[:5],
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Suru asistaninda beklenmeyen hata olustu")
        raise HTTPException(
            status_code=500,
            detail=f"Sürü asistanında beklenmeyen sunucu hatası ({type(exc).__name__}).",
        ) from exc
