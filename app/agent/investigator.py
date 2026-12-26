"""Search planning and execution with scope enforcement. Works with or without the LLM."""
from __future__ import annotations

import asyncio

from app.agent.scoring import score
from app.connectors.base import BaseConnector, ConnectorError, NotConfigured
from app.security import derived_scope, in_scope, normalize_identifier
from app.storage.repository import Repository


class ScopeError(PermissionError):
    pass


class Investigator:
    def __init__(self, repo: Repository, connectors: dict[str, BaseConnector]):
        self.repo = repo
        self.connectors = connectors

    def plan(self, inv: dict) -> list[dict]:
        """Every (connector, identifier) pair that is allowed, configured and applicable."""
        steps = []
        identifiers = [(i["kind"], i["value"]) for i in inv["identifiers"]]
        for kind, value in sorted(derived_scope(identifiers)):
            for name in inv["allowed_connectors"]:
                c = self.connectors.get(name)
                if not c or kind not in c.supports:
                    continue
                steps.append({"connector": name, "kind": kind, "value": value,
                              "configured": c.is_configured(), "module": c.module,
                              "sends_to": c.sends_identifier_to})
        return steps

    async def run_tool(self, inv: dict, connector: str, kind: str, value: str) -> dict:
        """Run one connector for one identifier. Refuses anything outside the investigation scope."""
        identifiers = [(i["kind"], i["value"]) for i in inv["identifiers"]]
        if connector not in inv["allowed_connectors"]:
            raise ScopeError(f"Connector '{connector}' is not enabled for this investigation")
        c = self.connectors.get(connector)
        if not c:
            raise ScopeError(f"Unknown connector '{connector}'")
        if kind not in c.supports:
            raise ScopeError(f"{c.label} does not support '{kind}'")
        if not in_scope(kind, value, identifiers):
            self.repo.audit(inv["id"], "scope_refused", f"{connector} {kind}={value}")
            raise ScopeError(f"'{value}' is not one of this investigation's identifiers. "
                             "Add it to the investigation first if you are authorised to research it.")
        value = normalize_identifier(kind, value)
        self.repo.audit(inv["id"], "connector_run", f"{connector} {kind}={value} -> {c.sends_identifier_to}")
        try:
            findings = score(await c.search(kind, value))
        except NotConfigured as exc:
            self.repo.log_run(inv["id"], connector, kind, value, False, str(exc))
            return {"connector": connector, "ok": False, "error": str(exc), "not_configured": True}
        except ConnectorError as exc:
            self.repo.log_run(inv["id"], connector, kind, value, False, str(exc))
            return {"connector": connector, "ok": False, "error": str(exc)}
        except Exception as exc:  # never crash the investigation because one source broke
            msg = f"{c.label}: internal error ({type(exc).__name__})"
            self.repo.log_run(inv["id"], connector, kind, value, False, msg)
            return {"connector": connector, "ok": False, "error": msg}
        new = self.repo.save_findings(inv["id"], findings)
        self.repo.log_run(inv["id"], connector, kind, value, True, "", len(findings))
        self.repo.touch(inv["id"])
        return {"connector": connector, "ok": True, "kind": kind, "value": value,
                "count": len(findings), "new": new, "duplicates": len(findings) - new,
                "findings": [f.to_dict() for f in findings]}

    async def run_plan(self, inv: dict, only_configured: bool = True) -> list[dict]:
        steps = [s for s in self.plan(inv) if s["configured"] or not only_configured]
        results = await asyncio.gather(*(self.run_tool(inv, s["connector"], s["kind"], s["value"])
                                         for s in steps))
        return [{k: v for k, v in r.items() if k != "findings"} for r in results]
