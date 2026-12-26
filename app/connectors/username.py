"""Username investigation through platforms' own public APIs (no HTML scraping)."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Callable

from app.config import settings
from app.connectors.base import INFO, UNVERIFIED, BaseConnector, ConnectorError, Finding


@dataclass
class Platform:
    name: str
    api: str                         # URL template with {u}
    profile: str                     # public profile URL template
    exists: Callable[[int, object], bool]
    extract: Callable[[object], dict] = lambda data: {}


def _status_200(status, data):
    return status == 200


# npm and Reddit were removed on 2026-11-26: both now refuse unauthenticated API requests.
PLATFORMS: list[Platform] = [
    Platform("GitHub", "https://api.github.com/users/{u}", "https://github.com/{u}", _status_200,
             lambda d: {"display_name": d.get("name"), "created": (d.get("created_at") or "")[:10],
                        "public_repos": d.get("public_repos"), "bio": d.get("bio"), "blog": d.get("blog")}),
    Platform("GitLab", "https://gitlab.com/api/v4/users?username={u}", "https://gitlab.com/{u}",
             lambda s, d: s == 200 and isinstance(d, list) and len(d) > 0,
             lambda d: {"display_name": d[0].get("name")} if d else {}),
    Platform("Hacker News", "https://hacker-news.firebaseio.com/v0/user/{u}.json",
             "https://news.ycombinator.com/user?id={u}", lambda s, d: s == 200 and d is not None,
             lambda d: {"karma": d.get("karma")} if d else {}),
    Platform("Keybase", "https://keybase.io/_/api/1.0/user/lookup.json?usernames={u}", "https://keybase.io/{u}",
             lambda s, d: s == 200 and bool(d) and bool((d.get("them") or [None])[0]),
             lambda d: {"display_name": (((d.get("them") or [{}])[0] or {}).get("profile") or {}).get("full_name")}),
    Platform("DEV Community", "https://dev.to/api/users/by_username?url={u}", "https://dev.to/{u}", _status_200,
             lambda d: {"display_name": d.get("name"), "joined": d.get("joined_at")}),
    Platform("Docker Hub", "https://hub.docker.com/v2/users/{u}/", "https://hub.docker.com/u/{u}", _status_200,
             lambda d: {"display_name": d.get("full_name"), "joined": (d.get("date_joined") or "")[:10]}),
    Platform("Chess.com", "https://api.chess.com/pub/player/{u}", "https://www.chess.com/member/{u}", _status_200,
             lambda d: {"display_name": d.get("name")}),
    Platform("Lichess", "https://lichess.org/api/user/{u}", "https://lichess.org/@/{u}", _status_200),
]


class UsernameConnector(BaseConnector):
    name = "username"
    label = "Username platform check"
    module = "username_investigation"
    supports = {"username"}
    sends_identifier_to = "each listed platform's public API"
    docs_url = ""
    rate_per_minute = 120
    max_retries = 1

    async def _check(self, p: Platform, username: str) -> Finding:
        url = p.api.format(u=username)
        headers = {"Accept": "application/json"}
        if p.name == "GitHub" and settings.github_token:
            headers["Authorization"] = f"Bearer {settings.github_token}"
        try:
            resp = await self.request("GET", url, headers=headers, ok_statuses=(200, 404, 410))
            try:
                data = resp.json()
            except ValueError:
                data = None
            if p.exists(resp.status_code, data):
                attrs = {k: v for k, v in (p.extract(data) or {}).items() if v not in (None, "")}
                attrs["platform"] = p.name
                return self.finding(
                    "username", username, category="account", status=UNVERIFIED,
                    title=f"Account '{username}' exists on {p.name}",
                    detail="Same username on a platform does not by itself prove the same person.",
                    entity_kind="account", entity_value=f"{p.name}:{username}",
                    source_name=p.name, source_url=p.profile.format(u=username), attributes=attrs,
                )
            return self.finding("username", username, category="account", status=INFO,
                                title=f"No account '{username}' on {p.name}", source_name=p.name,
                                attributes={"platform": p.name, "exists": False})
        except ConnectorError as exc:
            return self.finding("username", username, category="account", status=INFO,
                                title=f"{p.name} check failed", detail=str(exc), source_name=p.name,
                                attributes={"platform": p.name, "error": True})

    async def search(self, kind: str, value: str) -> list[Finding]:
        results = list(await asyncio.gather(*(self._check(p, value) for p in PLATFORMS)))
        if all(f.attributes.get("error") for f in results):
            raise ConnectorError("Username check: every platform request failed (network blocked or offline?) - "
                                 + results[0].detail)
        return results
