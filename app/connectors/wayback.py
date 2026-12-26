"""Internet Archive Wayback Machine - historical captures (CDX API, no key)."""
from __future__ import annotations

from app.connectors.base import INFO, VERIFIED, BaseConnector, Finding

CDX = "https://web.archive.org/cdx/search/cdx"


class WaybackConnector(BaseConnector):
    name = "wayback"
    label = "Internet Archive (Wayback)"
    module = "historical_archive"
    supports = {"domain", "username"}
    sends_identifier_to = "archive.org"
    docs_url = "https://archive.org/developers/wayback-cdx-server.html"
    rate_per_minute = 15
    timeout = 60          # the CDX server is often slow

    # Public profile URL patterns checked in the archive for a username.
    PROFILE_URLS = [
        "github.com/{u}", "twitter.com/{u}", "x.com/{u}", "instagram.com/{u}",
        "reddit.com/user/{u}", "medium.com/@{u}", "youtube.com/@{u}",
    ]

    async def search(self, kind: str, value: str) -> list[Finding]:
        if kind == "domain":
            return await self._domain(value)
        return await self._username(value)

    async def _cdx(self, params: dict) -> list[list[str]]:
        resp = await self.request("GET", CDX, params={"output": "json", **params})
        rows = resp.json() if resp.content.strip() else []
        return rows[1:] if rows else []  # first row is header

    async def _domain(self, domain: str) -> list[Finding]:
        rows = await self._cdx({"url": domain, "fl": "timestamp,original,statuscode",
                                "collapse": "timestamp:4", "limit": "200"})
        if not rows:
            return [self.finding("domain", domain, category="archive", status=INFO,
                                 title="No Wayback captures found",
                                 source_url=f"https://web.archive.org/web/*/{domain}")]
        first, last = rows[0][0], rows[-1][0]
        out = [self.finding(
            "domain", domain, category="archive", status=VERIFIED,
            title=f"Archived since {first[:4]} ({len(rows)} yearly snapshots)",
            detail=f"First capture {_fmt(first)}, latest yearly capture {_fmt(last)}",
            entity_kind="url", entity_value=domain,
            source_url=f"https://web.archive.org/web/*/{domain}",
            attributes={"first_capture": _fmt(first), "last_capture": _fmt(last), "yearly_snapshots": len(rows)},
        )]
        # Distinct historical pages (documents are interesting: pdf/doc/xls)
        docs = await self._cdx({"url": f"{domain}/*", "fl": "timestamp,original,mimetype",
                                "collapse": "urlkey", "limit": "500",
                                "filter": "mimetype:application/(pdf|msword|vnd.*)"})
        for ts, original, mime in docs[:25]:
            out.append(self.finding(
                "domain", domain, category="document", status=VERIFIED,
                title=f"Archived document: {original.rsplit('/', 1)[-1][:80]}",
                detail=f"{mime}, captured {_fmt(ts)}", entity_kind="url", entity_value=original,
                source_url=f"https://web.archive.org/web/{ts}/{original}",
                attributes={"mimetype": mime, "captured": _fmt(ts)},
            ))
        return out

    async def _username(self, username: str) -> list[Finding]:
        out = []
        for pattern in self.PROFILE_URLS:
            url = pattern.format(u=username)
            rows = await self._cdx({"url": url, "fl": "timestamp,original,statuscode",
                                    "filter": "statuscode:200", "limit": "1"})
            if rows:
                ts = rows[0][0]
                out.append(self.finding(
                    "username", username, category="archive", status="unverified",
                    title=f"Historical capture of {url}",
                    detail=f"Earliest successful capture {_fmt(ts)}. Same username does not prove same person.",
                    entity_kind="url", entity_value=url,
                    source_url=f"https://web.archive.org/web/{ts}/{url}",
                    attributes={"captured": _fmt(ts)},
                ))
        return out


def _fmt(ts: str) -> str:
    return f"{ts[0:4]}-{ts[4:6]}-{ts[6:8]}" if len(ts) >= 8 else ts
