"""Shared connector contract: auth, rate limiting, retries, normalisation, attribution."""
from __future__ import annotations

import asyncio
import hashlib
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, ClassVar

import httpx

from app.config import settings

# Finding status vocabulary used everywhere (DB, agent, UI, reports).
VERIFIED = "verified"        # source returned a direct, exact match for the queried identifier
UNVERIFIED = "unverified"    # a match exists but may belong to someone else (e.g. same username)
INFO = "info"                # metadata about the identifier itself (DNS, number format, ...)


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class Finding:
    connector: str
    query_kind: str
    query_value: str
    category: str               # account | breach | archive | certificate | dns | registration | phone | web | profile
    title: str
    status: str
    source_name: str
    source_url: str = ""
    detail: str = ""
    entity_kind: str = ""       # what the finding points at (account, domain, url, breach, ...)
    entity_value: str = ""
    confidence: float = 0.0     # filled by app.agent.scoring
    retrieved_at: str = field(default_factory=utcnow)
    attributes: dict[str, Any] = field(default_factory=dict)
    raw: Any = None

    @property
    def fingerprint(self) -> str:
        key = "|".join([self.connector, self.query_kind, self.query_value.lower(),
                        self.category, (self.entity_value or self.title).lower()])
        return hashlib.sha256(key.encode()).hexdigest()[:32]

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("raw", None)
        d["fingerprint"] = self.fingerprint
        return d


class ConnectorError(Exception):
    """Raised for an error the user should see (bad key, provider down, ...)."""


class NotConfigured(ConnectorError):
    pass


class RateLimiter:
    """Simple async token bucket, one per connector."""

    def __init__(self, rate_per_minute: float):
        self.interval = 60.0 / rate_per_minute if rate_per_minute > 0 else 0
        self._next = 0.0
        self._lock: asyncio.Lock | None = None  # created lazily inside the running loop (Python 3.9 safe)

    async def wait(self):
        if not self.interval:
            return
        if self._lock is None:
            self._lock = asyncio.Lock()
        async with self._lock:
            now = time.monotonic()
            if self._next > now:
                await asyncio.sleep(self._next - now)
            self._next = max(now, self._next) + self.interval


class BaseConnector:
    name: ClassVar[str] = "base"
    label: ClassVar[str] = "Base"
    supports: ClassVar[set[str]] = set()       # identifier kinds
    module: ClassVar[str] = ""                  # research module it belongs to
    requires_key: ClassVar[bool] = False
    sends_identifier_to: ClassVar[str] = ""     # third party that receives the identifier
    docs_url: ClassVar[str] = ""
    rate_per_minute: ClassVar[float] = 30
    max_retries: ClassVar[int] = 2
    timeout: ClassVar[float] = 0                # 0 = HTTP_TIMEOUT_SECONDS from .env

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        self._transport = transport           # injectable for tests
        self._limiter = RateLimiter(self.rate_per_minute)

    # ---- override points -------------------------------------------------
    def is_configured(self) -> bool:
        return True

    async def search(self, kind: str, value: str) -> list[Finding]:
        raise NotImplementedError

    # ---- helpers ---------------------------------------------------------
    def describe(self) -> dict:
        return {
            "name": self.name, "label": self.label, "module": self.module,
            "supports": sorted(self.supports), "requires_key": self.requires_key,
            "configured": self.is_configured(), "sends_identifier_to": self.sends_identifier_to,
            "docs_url": self.docs_url, "rate_per_minute": self.rate_per_minute,
        }

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=self.timeout or settings.http_timeout,
            headers={"User-Agent": settings.user_agent},
            transport=self._transport,
            follow_redirects=True,
        )

    async def request(self, method: str, url: str, *, ok_statuses=(200,), **kwargs) -> httpx.Response:
        """HTTP with rate limiting, retry on 429/5xx (honours Retry-After), clear errors."""
        attempt = 0
        async with self.client() as client:
            while True:
                await self._limiter.wait()
                try:
                    resp = await client.request(method, url, **kwargs)
                except httpx.TimeoutException as exc:
                    if attempt < self.max_retries:
                        attempt += 1
                        continue
                    raise ConnectorError(f"{self.label}: request timed out") from exc
                except httpx.HTTPError as exc:
                    raise ConnectorError(f"{self.label}: network error ({type(exc).__name__})") from exc

                if resp.status_code in ok_statuses:
                    return resp
                if resp.status_code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                    attempt += 1
                    retry_after = resp.headers.get("Retry-After", "")
                    delay = float(retry_after) if retry_after.replace(".", "", 1).isdigit() else 2 ** attempt
                    await asyncio.sleep(min(delay, 30))
                    continue
                if resp.status_code in (401, 403):
                    raise ConnectorError(f"{self.label}: access denied (HTTP {resp.status_code}) - check API key/plan")
                if resp.status_code == 429:
                    raise ConnectorError(f"{self.label}: rate limit reached, try again later")
                raise ConnectorError(f"{self.label}: unexpected HTTP {resp.status_code}")

    def finding(self, kind: str, value: str, **kw) -> Finding:
        kw.setdefault("source_name", self.label)
        return Finding(connector=self.name, query_kind=kind, query_value=value, **kw)
