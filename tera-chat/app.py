"""Simple Tera chatbot - a plain chat UI over the OpenAI-compatible Tera API.
No tools, no investigations: just conversation using your Tera balance."""
from __future__ import annotations

import os
from pathlib import Path

from typing import List, Optional

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

BASE = Path(__file__).resolve().parent
load_dotenv(BASE / ".env")
load_dotenv(BASE.parent / ".env")  # fall back to the osint-agent .env (same Tera key)

TERA_BASE_URL = os.getenv("TERA_BASE_URL", "https://api.tera.gw/v1").rstrip("/")
TERA_API_KEY = os.getenv("TERA_API_KEY", "")
TERA_MODEL = os.getenv("TERA_MODEL", "")
SYSTEM_PROMPT = os.getenv("SYSTEM_PROMPT", "You are a helpful assistant. Reply in the user's language.")

app = FastAPI(title="Tera Chat")


class Msg(BaseModel):
    role: str
    content: str


class ChatIn(BaseModel):
    messages: List[Msg]
    model: Optional[str] = None
    temperature: float = 0.7


@app.get("/api/models")
async def models():
    if not TERA_API_KEY:
        raise HTTPException(400, "TERA_API_KEY is not set in .env")
    async with httpx.AsyncClient(base_url=TERA_BASE_URL, timeout=20,
                                 headers={"Authorization": f"Bearer {TERA_API_KEY}"}) as c:
        try:
            r = await c.get("/models")
        except httpx.HTTPError as exc:
            raise HTTPException(502, f"Cannot reach Tera: {type(exc).__name__}")
    if r.status_code != 200:
        raise HTTPException(502, f"/models HTTP {r.status_code}: {r.text[:200]}")
    ids = sorted(m.get("id", "") for m in r.json().get("data", []) if m.get("id"))
    return {"models": ids, "default": TERA_MODEL}


@app.post("/api/chat")
async def chat(body: ChatIn):
    if not TERA_API_KEY:
        raise HTTPException(400, "TERA_API_KEY is not set in .env")
    model = body.model or TERA_MODEL
    if not model:
        raise HTTPException(400, "No model selected and TERA_MODEL is empty")
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages += [{"role": m.role, "content": m.content} for m in body.messages]
    payload = {"model": model, "messages": messages, "temperature": body.temperature, "stream": True}

    async def stream():
        async with httpx.AsyncClient(base_url=TERA_BASE_URL, timeout=180,
                                     headers={"Authorization": f"Bearer {TERA_API_KEY}"}) as c:
            async with c.stream("POST", "/chat/completions", json=payload) as r:
                if r.status_code != 200:
                    detail = (await r.aread()).decode()[:300]
                    yield f"\n[error] Tera HTTP {r.status_code}: {detail}"
                    return
                async for line in r.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    data = line[6:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        import json
                        delta = json.loads(data)["choices"][0]["delta"].get("content")
                        if delta:
                            yield delta
                    except (ValueError, KeyError, IndexError):
                        continue

    return StreamingResponse(stream(), media_type="text/plain; charset=utf-8")


app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")


@app.get("/")
async def index():
    return FileResponse(BASE / "static" / "index.html")
