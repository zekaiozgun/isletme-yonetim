from typing import Literal

from pydantic import BaseModel, Field


class ChatHistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1, max_length=2000)


class AiAskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    history: list[ChatHistoryItem] = Field(default_factory=list, max_length=6)


class SuggestedLink(BaseModel):
    label: str
    href: str


class AiAskResponse(BaseModel):
    answer: str
    tools_used: list[str] = Field(default_factory=list)
    links: list[SuggestedLink] = Field(default_factory=list)
