"""Search-engine intelligence and public-document discovery via Brave Search API."""
from __future__ import annotations

from app.config import settings
from app.connectors.base import INFO, UNVERIFIED, BaseConnector, Finding, NotConfigured

API = "https://api.search.brave.com/res/v1/web/search"


def build_queries(kind: str, value: str) -> list[tuple[str, str]]:
    """(purpose, query) pairs. Exact-match quoting keeps results tied to the identifier."""
    q = f'"{value}"'
    queries = [("web", q)]
    if kind == "domain":
        queries = [("web", f"site:{value}"),
                   ("document", f"site:{value} (filetype:pdf OR filetype:docx OR filetype:xlsx OR filetype:pptx)"),
                   ("mentions", f'"{value}" -site:{value}')]
    elif kind == "email":
        queries.append(("document", f"{q} (filetype:pdf OR filetype:docx OR filetype:xlsx OR filetype:txt)"))
    elif kind == "username":
        queries.append(("profile", f'{q} (profile OR user OR account)'))
    return queries


class BraveSearchConnector(BaseConnector):
    name = "brave"
    label = "Brave Search API"
    module = "search_engine"
    supports = {"email", "username", "domain", "phone"}
    requires_key = True
    sends_identifier_to = "api.search.brave.com"
    docs_url = "https://api-dashboard.search.brave.com/app/documentation/web-search/get-started"
    rate_per_minute = 50

    def is_configured(self) -> bool:
        return bool(settings.brave_api_key)

    async def search(self, kind: str, value: str) -> list[Finding]:
        if not self.is_configured():
            raise NotConfigured("BRAVE_SEARCH_API_KEY is not set")
        out: list[Finding] = []
        for purpose, query in build_queries(kind, value):
            resp = await self.request("GET", API, params={"q": query, "count": 20},
                                      headers={"X-Subscription-Token": settings.brave_api_key,
                                               "Accept": "application/json"})
            results = (resp.json().get("web") or {}).get("results", [])
            for r in results:
                text = f"{r.get('title', '')} {r.get('description', '')}".lower()
                exact = value.lower() in text or value.lower() in r.get("url", "").lower()
                out.append(self.finding(
                    kind, value, category="document" if purpose == "document" else "web",
                    status=UNVERIFIED,
                    title=r.get("title", "")[:200] or r.get("url", ""),
                    detail=(r.get("description", "") or "")[:400],
                    entity_kind="url", entity_value=r.get("url", ""), source_url=r.get("url", ""),
                    source_name=f"Brave Search ({purpose})",
                    attributes={"query": query, "identifier_in_snippet": exact, "age": r.get("age")},
                ))
        if not out:
            out.append(self.finding(kind, value, category="web", status=INFO, title="No web results"))
        return out
