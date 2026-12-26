"""Multi-step tool-calling agent loop on top of the Tera (OpenAI-compatible) model."""
from __future__ import annotations

import json
import re

from app.agent.investigator import Investigator, ScopeError
from app.agent.prompts import SUMMARY_PROMPT, SYSTEM_PROMPT, TOOLS
from app.agent.scoring import analyze
from app.config import settings
from app.llm.client import LLMClient, LLMError
from app.security import SUBJECT_BASES
from app.storage.repository import Repository

CITATION = re.compile(r"\[F(\d+)\]")
MAX_TOOL_CHARS = 12000


class Agent:
    def __init__(self, repo: Repository, investigator: Investigator, llm: LLMClient):
        self.repo = repo
        self.investigator = investigator
        self.llm = llm

    def _system(self, inv: dict) -> str:
        return SYSTEM_PROMPT.format(
            inv_id=inv["id"], title=inv["title"], basis=SUBJECT_BASES.get(inv["subject_basis"], inv["subject_basis"]),
            note=inv["authorization_note"] or "-",
            identifiers=", ".join(f"{i['kind']}={i['value']}" for i in inv["identifiers"]),
            connectors=", ".join(inv["allowed_connectors"]))

    def _compact_findings(self, inv: dict, min_conf: float = 0, category: str | None = None) -> dict:
        a = analyze(self.repo.findings(inv["id"]), self.repo.identifiers(inv["id"]))
        rows = [{"id": f"F{f['id']}", "status": f["resolved_status"], "confidence": f["confidence"],
                 "category": f["category"], "title": f["title"], "detail": f["detail"][:300],
                 "source": f["source_name"], "url": f["source_url"], "retrieved_at": f["retrieved_at"],
                 "notes": f["notes"]}
                for f in a["findings"] if f["confidence"] >= min_conf and (not category or f["category"] == category)]
        return {"stats": a["stats"], "findings": rows[:150], "correlations": a["correlations"],
                "conflicts": a["conflicts"], "connector_runs": [
                    {k: r[k] for k in ("connector", "query_kind", "query_value", "ok", "error", "finding_count")}
                    for r in self.repo.runs(inv["id"])]}

    async def _call_tool(self, inv: dict, name: str, args: dict) -> dict:
        try:
            if name == "get_search_plan":
                return {"plan": self.investigator.plan(inv)}
            if name == "run_connector":
                res = await self.investigator.run_tool(inv, args.get("connector", ""), args.get("kind", ""),
                                                       str(args.get("value", "")))
                res.pop("findings", None)
                if res.get("ok"):  # give the model IDs to cite
                    res["stored_findings"] = self._compact_findings(inv)["findings"][:60]
                return res
            if name == "get_findings":
                return self._compact_findings(inv, float(args.get("min_confidence") or 0), args.get("category"))
            return {"error": f"Unknown tool {name}"}
        except ScopeError as exc:
            return {"error": f"Refused: {exc}"}

    def verify_citations(self, inv_id: int, text: str) -> tuple[str, list[str]]:
        """Source verification: flag citations to finding IDs that do not exist."""
        valid = {str(f["id"]) for f in self.repo.findings(inv_id)}
        bad = sorted({m for m in CITATION.findall(text) if m not in valid})
        for b in bad:
            text = text.replace(f"[F{b}]", f"[F{b} - unverified citation]")
        return text, bad

    async def chat(self, inv: dict, user_text: str) -> dict:
        if not inv["llm_allowed"]:
            raise LLMError("This investigation does not allow sending data to the AI model (Tera). "
                           "Enable it when creating the investigation, or use 'Run all sources' + report.")
        history = self.repo.messages(inv["id"])[-20:]
        messages = [{"role": "system", "content": self._system(inv)}]
        messages += [{"role": m["role"], "content": m["content"]} for m in history if m["role"] in ("user", "assistant")]
        messages.append({"role": "user", "content": user_text})
        self.repo.add_message(inv["id"], "user", user_text)

        tool_log = []
        for _ in range(settings.agent_max_steps):
            msg = await self.llm.chat(messages, tools=TOOLS)
            calls = msg.get("tool_calls") or []
            if not calls:
                text, bad = self.verify_citations(inv["id"], msg.get("content") or "")
                self.repo.add_message(inv["id"], "assistant", text)
                return {"reply": text, "tool_calls": tool_log, "invalid_citations": bad}
            messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
            for call in calls:
                fn = call.get("function", {})
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                result = await self._call_tool(inv, fn.get("name", ""), args)
                tool_log.append({"tool": fn.get("name"), "args": args,
                                 "ok": "error" not in result and result.get("ok", True)})
                content = json.dumps(result, default=str, ensure_ascii=False)[:MAX_TOOL_CHARS]
                messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": content})
        text = "Stopped: reached the maximum number of reasoning steps. Ask me to continue or narrow the request."
        self.repo.add_message(inv["id"], "assistant", text)
        return {"reply": text, "tool_calls": tool_log, "invalid_citations": []}

    async def summarize(self, inv: dict) -> str:
        res = await self.chat(inv, SUMMARY_PROMPT)
        self.repo.set_summary(inv["id"], res["reply"])
        return res["reply"]
