"""OpenAI-compatible chat-completions client for the Tera API."""
from __future__ import annotations

import httpx

from app.config import settings


class LLMError(Exception):
    pass


class LLMClient:
    def __init__(self, base_url: str | None = None, api_key: str | None = None, model: str | None = None,
                 transport: httpx.AsyncBaseTransport | None = None):
        self.base_url = (base_url or settings.tera_base_url).rstrip("/")
        self.api_key = api_key if api_key is not None else settings.tera_api_key
        self.model = model or settings.tera_model
        self._transport = transport

    def _client(self, timeout: float | None = None) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=self.base_url, timeout=timeout or settings.llm_timeout,
                                 headers={"Authorization": f"Bearer {self.api_key}"}, transport=self._transport)

    async def list_models(self) -> list[str]:
        async with self._client(20) as c:
            try:
                r = await c.get("/models")
            except httpx.HTTPError as exc:
                raise LLMError(f"Cannot reach {self.base_url}: {type(exc).__name__}") from exc
        if r.status_code != 200:
            raise LLMError(f"/models returned HTTP {r.status_code}: {r.text[:200]}")
        data = r.json()
        return sorted(m.get("id", "") for m in data.get("data", []) if m.get("id"))

    async def chat(self, messages: list[dict], tools: list[dict] | None = None, temperature: float = 0.2) -> dict:
        """Returns the assistant message dict ({role, content, tool_calls?})."""
        if not self.api_key or not self.model:
            raise LLMError("TERA_API_KEY and TERA_MODEL must be set in .env")
        body = {"model": self.model, "messages": messages, "temperature": temperature}
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        async with self._client() as c:
            try:
                r = await c.post("/chat/completions", json=body)
            except httpx.TimeoutException as exc:
                raise LLMError("Tera API timed out") from exc
            except httpx.HTTPError as exc:
                raise LLMError(f"Cannot reach Tera API: {type(exc).__name__}") from exc
        if r.status_code != 200:
            raise LLMError(f"Tera API HTTP {r.status_code}: {r.text[:300]}")
        try:
            return r.json()["choices"][0]["message"]
        except (KeyError, IndexError, ValueError) as exc:
            raise LLMError("Tera API returned an unexpected response shape") from exc
