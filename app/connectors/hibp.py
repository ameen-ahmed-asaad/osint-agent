"""Have I Been Pwned v3 - breach exposure for an email (metadata only, never leaked data)."""
from __future__ import annotations

from urllib.parse import quote

from app.config import settings
from app.connectors.base import INFO, VERIFIED, BaseConnector, Finding, NotConfigured

BASE = "https://haveibeenpwned.com/api/v3"


class HIBPConnector(BaseConnector):
    name = "hibp"
    label = "Have I Been Pwned"
    module = "breach_exposure"
    supports = {"email", "domain"}
    requires_key = True
    sends_identifier_to = "haveibeenpwned.com"
    docs_url = "https://haveibeenpwned.com/API/v3"
    rate_per_minute = 10  # entry plan; raise to match your subscription

    def is_configured(self) -> bool:
        return bool(settings.hibp_api_key)

    def _headers(self):
        return {"hibp-api-key": settings.hibp_api_key, "Accept": "application/json"}

    async def search(self, kind: str, value: str) -> list[Finding]:
        if kind == "domain":
            return await self._domain_breaches(value)
        if not self.is_configured():
            raise NotConfigured("HIBP_API_KEY is not set (paid key needed for per-email lookups)")
        out: list[Finding] = []
        resp = await self.request(
            "GET", f"{BASE}/breachedaccount/{quote(value)}",
            params={"truncateResponse": "false"}, headers=self._headers(), ok_statuses=(200, 404),
        )
        if resp.status_code == 404:
            out.append(self.finding(kind, value, category="breach", title="No breaches found in HIBP",
                                    status=INFO, source_url="https://haveibeenpwned.com/"))
        else:
            for b in resp.json():
                out.append(self.finding(
                    kind, value, category="breach", status=VERIFIED,
                    title=f"Appears in breach: {b.get('Title') or b.get('Name')}",
                    detail=f"Breach date {b.get('BreachDate', '?')}; exposed: {', '.join(b.get('DataClasses', []))}",
                    entity_kind="breach", entity_value=b.get("Name", ""),
                    source_url=f"https://haveibeenpwned.com/Breach/{quote(b.get('Name', ''))}",
                    attributes={"breach_date": b.get("BreachDate"), "data_classes": b.get("DataClasses", []),
                                "is_verified_breach": b.get("IsVerified"), "breach_domain": b.get("Domain"),
                                "pwn_count": b.get("PwnCount")},
                    raw=b,
                ))
        # pastes
        resp = await self.request("GET", f"{BASE}/pasteaccount/{quote(value)}",
                                  headers=self._headers(), ok_statuses=(200, 404))
        if resp.status_code == 200:
            for p in resp.json() or []:
                out.append(self.finding(
                    kind, value, category="breach", status=VERIFIED,
                    title=f"Appears in paste on {p.get('Source')}",
                    detail=f"Paste title: {p.get('Title') or 'untitled'}; date {p.get('Date') or 'unknown'}",
                    entity_kind="paste", entity_value=f"{p.get('Source')}:{p.get('Id')}",
                    attributes={"paste_source": p.get("Source"), "email_count": p.get("EmailCount")},
                ))
        return out

    async def _domain_breaches(self, domain: str) -> list[Finding]:
        """Free endpoint: breaches where the breached *service* was this domain (no key needed)."""
        resp = await self.request("GET", f"{BASE}/breaches", params={"domain": domain},
                                  headers={"Accept": "application/json"})
        out = []
        for b in resp.json():
            out.append(self.finding(
                "domain", domain, category="breach", status=VERIFIED,
                title=f"Service on this domain was breached: {b.get('Title')}",
                detail=f"Breach date {b.get('BreachDate')}; {b.get('PwnCount')} accounts; "
                       f"exposed: {', '.join(b.get('DataClasses', []))}",
                entity_kind="breach", entity_value=b.get("Name", ""),
                source_url=f"https://haveibeenpwned.com/Breach/{quote(b.get('Name', ''))}",
                attributes={"breach_date": b.get("BreachDate"), "data_classes": b.get("DataClasses", [])},
            ))
        return out
