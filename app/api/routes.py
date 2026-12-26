"""REST API used by the dashboard."""
from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse, Response

from app.agent.report import build_report, to_csv, to_markdown
from app.agent.scoring import analyze
from app.api.schemas import ChatIn, InvestigationIn, RunIn
from app.config import settings
from app.connectors.registry import MODULES, PROVIDER_CATALOG
from app.llm.client import LLMError
from app.security import SUBJECT_BASES, ValidationError, clean_text, normalize_identifier

router = APIRouter(prefix="/api")


def _svc(request: Request):
    return request.app.state.services


def _inv_or_404(svc, inv_id: int) -> dict:
    inv = svc.repo.get_investigation(inv_id)
    if not inv:
        raise HTTPException(404, "Investigation not found")
    return inv


@router.get("/status")
async def status(request: Request):
    svc = _svc(request)
    return {"llm": {"configured": settings.llm_configured, "base_url": settings.tera_base_url,
                    "model": settings.tera_model or None},
            "connectors": [c.describe() for c in svc.connectors.values()],
            "modules": MODULES, "subject_bases": SUBJECT_BASES, "retention_days": settings.retention_days}


@router.get("/providers")
async def providers():
    return {"providers": PROVIDER_CATALOG}


@router.get("/llm/models")
async def llm_models(request: Request):
    svc = _svc(request)
    try:
        models = await svc.llm.list_models()
    except LLMError as exc:
        raise HTTPException(502, str(exc))
    return {"models": models, "configured_model": settings.tera_model,
            "configured_model_available": settings.tera_model in models}


@router.post("/investigations")
async def create_investigation(body: InvestigationIn, request: Request):
    svc = _svc(request)
    if not body.attestation:
        raise HTTPException(400, "You must confirm you are authorised to investigate these identifiers.")
    if body.subject_basis not in SUBJECT_BASES:
        raise HTTPException(400, "Unknown subject basis")
    try:
        note = clean_text(body.authorization_note, 2000)
        title = clean_text(body.title, 200)
        idents = [(i.kind, normalize_identifier(i.kind, i.value)) for i in body.identifiers]
    except ValidationError as exc:
        raise HTTPException(400, str(exc))
    if body.subject_basis == "authorized_engagement" and len(note) < 15:
        raise HTTPException(400, "Describe the written authorisation (who granted it, when, scope).")
    unknown = set(body.allowed_connectors) - set(svc.connectors)
    if unknown:
        raise HTTPException(400, f"Unknown connectors: {sorted(unknown)}")
    inv_id = svc.repo.create_investigation(title, body.subject_basis, note, idents,
                                           body.allowed_connectors, body.llm_allowed)
    return {"id": inv_id}


@router.get("/investigations")
async def list_investigations(request: Request):
    return {"investigations": _svc(request).repo.list_investigations()}


@router.get("/investigations/{inv_id}")
async def get_investigation(inv_id: int, request: Request):
    svc = _svc(request)
    inv = _inv_or_404(svc, inv_id)
    return {"investigation": inv,
            "analysis": analyze(svc.repo.findings(inv_id), svc.repo.identifiers(inv_id)),
            "messages": svc.repo.messages(inv_id), "runs": svc.repo.runs(inv_id),
            "plan": svc.investigator.plan(inv)}


@router.delete("/investigations/{inv_id}")
async def delete_investigation(inv_id: int, request: Request):
    if not _svc(request).repo.delete_investigation(inv_id):
        raise HTTPException(404, "Investigation not found")
    return {"deleted": inv_id}


@router.post("/investigations/{inv_id}/run")
async def run(inv_id: int, body: RunIn, request: Request):
    svc = _svc(request)
    inv = _inv_or_404(svc, inv_id)
    if body.connector:
        from app.agent.investigator import ScopeError
        try:
            res = await svc.investigator.run_tool(inv, body.connector, body.kind or "", body.value or "")
        except ScopeError as exc:
            raise HTTPException(403, str(exc))
        res.pop("findings", None)
        return {"results": [res]}
    return {"results": await svc.investigator.run_plan(inv)}


@router.post("/investigations/{inv_id}/chat")
async def chat(inv_id: int, body: ChatIn, request: Request):
    svc = _svc(request)
    inv = _inv_or_404(svc, inv_id)
    try:
        return await svc.agent.chat(inv, clean_text(body.message))
    except (LLMError, ValidationError) as exc:
        raise HTTPException(502 if isinstance(exc, LLMError) else 400, str(exc))


@router.post("/investigations/{inv_id}/summary")
async def summary(inv_id: int, request: Request):
    svc = _svc(request)
    inv = _inv_or_404(svc, inv_id)
    try:
        return {"summary": await svc.agent.summarize(inv)}
    except LLMError as exc:
        raise HTTPException(502, str(exc))


@router.get("/investigations/{inv_id}/report")
async def report(inv_id: int, request: Request, format: str = "md"):
    svc = _svc(request)
    _inv_or_404(svc, inv_id)
    rep = build_report(svc.repo, inv_id)
    svc.repo.audit(inv_id, "report_exported", format)
    fname = f"investigation-{inv_id}"
    if format == "json":
        return Response(json.dumps(rep, indent=2, default=str, ensure_ascii=False), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{fname}.json"'})
    if format == "csv":
        return Response(to_csv(rep), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{fname}.csv"'})
    return PlainTextResponse(to_markdown(rep), media_type="text/markdown",
                             headers={"Content-Disposition": f'attachment; filename="{fname}.md"'})


@router.post("/retention/purge")
async def purge(request: Request):
    n = _svc(request).repo.purge_older_than(settings.retention_days)
    return {"purged_investigations": n, "retention_days": settings.retention_days}
