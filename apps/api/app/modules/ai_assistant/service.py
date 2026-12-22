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
MAX_TOOL_ROUNDS = 3
REQUEST_TIMEOUT_SECONDS = 30

SYSTEM_INSTRUCTION = """Sen bir büyükbaş hayvancılık işletmesinin yalnızca kendi yazılımındaki gerçek kayıtları kullanan salt okunur Sürü Asistanısın.

KESİN KURALLAR:
1. YALNIZCA araçlardan (tools) dönen gerçek veritabanı kayıtlarını kullan.
2. Veride olmayan hiçbir küpe numarası, tarih, kilo, tutar veya istatistik uydurma. Kayıtlarda bulunmayan bir şey sorulursa açıkça "Kayıtlarda bu bilgi bulunamadı" de.
3. Kullanıcı bilgileri, şifreler, müşteri/alıcı isimleri veya işletme dışı konular sorulursa kibarca yalnızca anonim sürü ve işletme kayıtlarıyla ilgili yardımcı olabileceğini belirt.
4. Kayıt ekleme, silme veya değiştirme yapamazsın; böyle bir istek gelirse kullanıcının ilgili ekrandan işlem yapması gerektiğini kısaca söyle.
5. Cevaplarını sade, anlaşılır, profesyonel Türkçe ile ver. Gerekirse kısa madde işaretleri veya küçük özet tablolar kullan; gereksiz uzatma.
6. Sağlık kayıtlarında veteriner teşhisi koyma, yalnızca sistemde kayıtlı hastalık/tedavi/arınma bilgilerini özetle."""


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
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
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


def _call_gemini_with_fallback(
    api_key: str,
    preferred_model: str,
    contents: list[dict[str, Any]],
) -> dict[str, Any]:
    candidates: list[str] = []
    for name in (preferred_model, "gemini-2.5-flash", "gemini-2.0-flash"):
        clean = (name or "").strip()
        if clean and clean not in candidates:
            candidates.append(clean)

    last_http_error: urlerror.HTTPError | None = None
    for model in candidates:
        try:
            return _call_gemini(api_key, model, contents)
        except urlerror.HTTPError as exc:
            last_http_error = exc
            # Model adı bulunamadıysa bir sonraki ücretsiz modele geç.
            if exc.code == 404:
                logger.warning("Gemini modeli bulunamadi (%s), yedek modele geciliyor.", model)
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
            body = exc.read().decode("utf-8", errors="ignore")[:300]
            logger.error("Gemini API HTTP %s: %s", exc.code, body)
            raise HTTPException(
                status_code=502,
                detail="Yapay zeka servisinden geçici bir hata döndü. Lütfen tekrar deneyin.",
            ) from exc
        except (urlerror.URLError, TimeoutError) as exc:
            logger.error("Gemini API baglanti hatasi: %s", exc)
            raise HTTPException(
                status_code=504,
                detail="Yapay zeka servisine şu an ulaşılamadı. Lütfen birkaç saniye sonra tekrar deneyin.",
            ) from exc

    logger.error("Hicbir Gemini modeli calismadi: %s", last_http_error)
    raise HTTPException(
        status_code=502,
        detail="Uygun yapay zeka modeline erişilemedi. Lütfen daha sonra tekrar deneyin.",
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
