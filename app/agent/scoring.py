"""Confidence scoring, duplicate detection, entity resolution, cross-source correlation."""
from __future__ import annotations

import re
from collections import defaultdict

from app.connectors.base import INFO, UNVERIFIED, VERIFIED, Finding

# How much we trust each source's own statement (0..1).
SOURCE_RELIABILITY = {
    "hibp": 1.0, "rdap": 1.0, "dns": 1.0, "phone": 0.95, "crtsh": 0.95, "gravatar": 0.95,
    "wayback": 0.9, "username": 0.85, "brave": 0.6,
}
STATUS_BASE = {VERIFIED: 0.9, UNVERIFIED: 0.45, INFO: 0.7}


def base_confidence(f: Finding) -> float:
    score = STATUS_BASE.get(f.status, 0.4) * SOURCE_RELIABILITY.get(f.connector, 0.7)
    if f.connector == "brave" and f.attributes.get("identifier_in_snippet"):
        score += 0.1
    return round(min(score, 0.99), 2)


def score(findings: list[Finding]) -> list[Finding]:
    for f in findings:
        f.confidence = base_confidence(f)
    return findings


def _norm_name(s: str | None) -> str:
    return re.sub(r"[^a-z0-9؀-ۿ]", "", (s or "").lower())


def _is_negative(f: dict) -> bool:
    a = f.get("attributes") or {}
    return f["status"] == INFO and (a.get("exists") is False or a.get("error"))


def analyze(findings: list[dict], identifiers: list[tuple[str, str]]) -> dict:
    """Return findings with resolved status/confidence, correlations, conflicts and a graph."""
    items = [dict(f, resolved_status=f["status"], notes=[]) for f in findings]
    correlations, conflicts = [], []

    # 1) Entity resolution: group findings that point at the same entity from different sources.
    entities: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for f in items:
        if f["entity_value"] and not _is_negative(f):
            entities[(f["entity_kind"], f["entity_value"].lower().rstrip("/"))].append(f)
    for (kind, value), group in entities.items():
        sources = {g["connector"] for g in group}
        if len(sources) > 1:
            for g in group:
                g["confidence"] = min(0.99, g["confidence"] + 0.1)
                g["notes"].append(f"Corroborated by {len(sources)} sources")
            correlations.append({"type": "same_entity_multiple_sources", "entity": f"{kind}:{value}",
                                 "sources": sorted(sources), "finding_ids": [g["id"] for g in group]})

    # 2) Accounts the email owner linked themselves (Gravatar verified accounts) confirm username matches.
    linked_urls = {f["entity_value"].lower().rstrip("/") for f in items
                   if f["connector"] == "gravatar" and f["entity_kind"] == "account"}
    for f in items:
        if f["connector"] == "username" and f["resolved_status"] == UNVERIFIED:
            url = (f["source_url"] or "").lower().rstrip("/")
            if url and any(url == u or url.split("//")[-1] == u.split("//")[-1] for u in linked_urls):
                f["resolved_status"] = VERIFIED
                f["confidence"] = max(f["confidence"], 0.9)
                f["notes"].append("Linked to the email by its owner (Gravatar verified account)")
                correlations.append({"type": "email_linked_account", "finding_ids": [f["id"]],
                                     "entity": f["entity_value"]})

    # 3) Display names across same-username accounts: agreement corroborates, disagreement is a conflict.
    names: dict[str, list[dict]] = defaultdict(list)
    for f in items:
        if f["connector"] == "username" and f["category"] == "account" and not _is_negative(f):
            n = _norm_name((f.get("attributes") or {}).get("display_name"))
            if n:
                names[n].append(f)
    if len(names) == 1 and sum(len(v) for v in names.values()) > 1:
        group = next(iter(names.values()))
        for g in group:
            g["confidence"] = min(0.99, g["confidence"] + 0.15)
            g["notes"].append("Same display name on several platforms")
        correlations.append({"type": "consistent_display_name", "finding_ids": [g["id"] for g in group]})
    elif len(names) > 1:
        conflicts.append({
            "type": "display_name_mismatch",
            "description": "Accounts with the same username show different display names - "
                           "they may belong to different people.",
            "values": {g[0]["attributes"].get("display_name"): [x["attributes"].get("platform") for x in g]
                       for g in names.values()},
            "finding_ids": [x["id"] for g in names.values() for x in g],
        })

    # 4) Scoped domain mentioned in a profile (e.g. GitHub blog field) links the username to the domain.
    scoped_domains = {v for k, v in identifiers if k == "domain"} | {v.split("@")[1] for k, v in identifiers
                                                                       if k == "email"}
    for f in items:
        blog = str((f.get("attributes") or {}).get("blog") or "").lower()
        if blog and any(d in blog for d in scoped_domains):
            f["confidence"] = min(0.99, f["confidence"] + 0.2)
            f["notes"].append(f"Profile links to an in-scope domain ({blog})")
            correlations.append({"type": "profile_links_scoped_domain", "finding_ids": [f["id"]]})

    for f in items:
        f["confidence"] = round(f["confidence"], 2)
    items.sort(key=lambda f: (-f["confidence"], f["id"]))
    return {
        "findings": items,
        "correlations": correlations,
        "conflicts": conflicts,
        "graph": build_graph(items, identifiers),
        "stats": {
            "total": len(items),
            "verified": sum(f["resolved_status"] == VERIFIED for f in items),
            "unverified": sum(f["resolved_status"] == UNVERIFIED for f in items),
            "info": sum(f["resolved_status"] == INFO for f in items),
            "sources": sorted({f["source_name"] for f in items}),
        },
    }


def build_graph(items: list[dict], identifiers: list[tuple[str, str]], max_nodes: int = 120) -> dict:
    nodes, edges, seen = [], [], set()
    for kind, value in identifiers:
        nid = f"id:{kind}:{value}"
        nodes.append({"id": nid, "label": value, "group": "subject", "kind": kind})
        seen.add(nid)
    for f in items:
        if not f["entity_value"] or _is_negative(f) or f["category"] == "dns":
            continue
        nid = f"{f['entity_kind']}:{f['entity_value'].lower()}"
        if nid not in seen:
            if len(nodes) >= max_nodes:
                continue
            nodes.append({"id": nid, "label": f["entity_value"][:60], "group": f["category"],
                          "status": f["resolved_status"], "confidence": f["confidence"]})
            seen.add(nid)
        src = f"id:{f['query_kind']}:{f['query_value']}"
        if src not in seen:
            nodes.append({"id": src, "label": f["query_value"], "group": "subject", "kind": f["query_kind"]})
            seen.add(src)
        edges.append({"from": src, "to": nid, "label": f["category"], "status": f["resolved_status"],
                      "finding_id": f["id"]})
    return {"nodes": nodes, "edges": edges}
