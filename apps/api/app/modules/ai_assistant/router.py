"""Sürü Asistanı API uç noktası.

main.py'de Depends(get_current_user) ile korunur; oturum açmamış hiçbir dış
istek bu uç noktaya erişemez.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.ai_assistant import service
from app.modules.ai_assistant.schemas import AiAskRequest, AiAskResponse

router = APIRouter(prefix="/ai", tags=["ai-assistant"])


@router.post("/ask", response_model=AiAskResponse)
def ask_assistant(body: AiAskRequest, db: Session = Depends(get_db)) -> AiAskResponse:
    return service.ask_herd_assistant(db, body)
