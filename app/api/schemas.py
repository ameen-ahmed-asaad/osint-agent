from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


class IdentifierIn(BaseModel):
    kind: str
    value: str = Field(max_length=320)


class InvestigationIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    subject_basis: str
    authorization_note: str = Field(default="", max_length=2000)
    identifiers: List[IdentifierIn] = Field(min_length=1, max_length=20)
    allowed_connectors: List[str] = Field(min_length=1)
    llm_allowed: bool = False
    attestation: bool = False


class RunIn(BaseModel):
    connector: Optional[str] = None
    kind: Optional[str] = None
    value: Optional[str] = None


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
