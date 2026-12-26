#!/usr/bin/env python3
"""Environment + live connectivity check. Run on your Mac: `python scripts/check_env.py`.

It prints real results only. Nothing here is mocked. Live checks use safe test targets:
example.com, GitHub's 'octocat' test account, and HIBP's documented integration-test address."""
from __future__ import annotations

import asyncio
import json
import platform
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings  # noqa: E402
from app.connectors.registry import build_connectors  # noqa: E402
from app.llm.client import LLMClient, LLMError  # noqa: E402

OK, FAIL, SKIP = "PASS", "FAIL", "SKIP"
COLOR = {OK: "\033[32m", FAIL: "\033[31m", SKIP: "\033[33m"}
results: list[tuple[str, str, str]] = []


def report(name, status, detail=""):
    results.append((name, status, detail))
    print(f"[{COLOR[status]}{status}\033[0m] {name}" + (f" - {detail}" if detail else ""))


async def check_llm():
    if not settings.tera_api_key:
        report("Tera API key", SKIP, "TERA_API_KEY missing in .env")
        return
    llm = LLMClient()
    try:
        models = await llm.list_models()
        report("Tera /models reachable", OK, f"{len(models)} models: {', '.join(models[:12])}"
               + (" ..." if len(models) > 12 else ""))
    except LLMError as exc:
        report("Tera /models reachable", FAIL, str(exc))
        models = []
    if not settings.tera_model:
        report("TERA_MODEL set", FAIL, "set TERA_MODEL in .env to one of the models above")
        return
    if models:
        report("Configured model available", OK if settings.tera_model in models else FAIL, settings.tera_model)
    try:
        msg = await llm.chat([{"role": "user", "content": "Reply with exactly: OK"}])
        report("Model basic response", OK, repr((msg.get("content") or "")[:60]))
    except LLMError as exc:
        report("Model basic response", FAIL, str(exc))
        return
    tool = [{"type": "function", "function": {"name": "get_time", "description": "Get the current time",
                                              "parameters": {"type": "object", "properties": {}}}}]
    try:
        msg = await llm.chat([{"role": "user", "content": "Call the get_time tool now."}], tools=tool)
        calls = msg.get("tool_calls") or []
        report("Model tool calling", OK if calls else FAIL,
               f"called {calls[0]['function']['name']}" if calls else "model answered without calling the tool - "
               "the agent chat needs a model that supports OpenAI-style tool calling")
    except LLMError as exc:
        report("Model tool calling", FAIL, str(exc))


LIVE = [("dns", "domain", "example.com"), ("rdap", "domain", "example.com"), ("crtsh", "domain", "example.com"),
        ("wayback", "domain", "example.com"), ("username", "username", "octocat"),
        ("hibp", "email", "account-exists@hibp-integration-tests.com"), ("phone", "phone", "+96824000000"),
        ("gravatar", "email", "test@example.com"), ("brave", "domain", "example.com")]


async def check_connectors():
    connectors = build_connectors()
    for name, kind, value in LIVE:
        c = connectors[name]
        if not c.is_configured():
            report(f"Connector {name}", SKIP, "API key not configured")
            continue
        try:
            fs = await c.search(kind, value)
            sample = fs[0].title if fs else "no findings"
            failed = [f for f in fs if f.attributes.get("error")]
            detail = f"{len(fs)} findings; first: {sample[:70]}"
            if failed:
                detail += f"; {len(failed)} sub-checks failed: " + ", ".join(f.source_name for f in failed)
            report(f"Connector {name} ({kind}={value})", FAIL if failed and len(failed) == len(fs) else OK, detail)
        except Exception as exc:  # report every failure plainly
            report(f"Connector {name} ({kind}={value})", FAIL, f"{type(exc).__name__}: {exc}")


async def main():
    print(f"Python {sys.version.split()[0]} on {platform.platform()} ({platform.machine()})")
    report("Python >= 3.9", OK if sys.version_info >= (3, 9) else FAIL, sys.version.split()[0])
    env = Path(__file__).resolve().parent.parent / ".env"
    report(".env present", OK if env.exists() else FAIL, str(env))
    await check_llm()
    await check_connectors()
    out = Path(__file__).resolve().parent.parent / "data" / "check_env_results.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps([{"check": n, "status": s, "detail": d}
                               for n, s, d in results], indent=2))
    print(f"\nSaved results to {out}")


if __name__ == "__main__":
    asyncio.run(main())
