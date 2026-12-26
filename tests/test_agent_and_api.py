import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.llm.client import LLMClient
from app.main import create_app


def make_llm(script):
    """Fake OpenAI-compatible server that replays a list of assistant messages."""
    calls = []

    def handler(req: httpx.Request):
        if req.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "test-model"}, {"id": "other"}]})
        body = json.loads(req.content)
        calls.append(body)
        msg = script[min(len(calls) - 1, len(script) - 1)]
        return httpx.Response(200, json={"choices": [{"message": msg}]})
    return LLMClient(base_url="https://llm.test/v1", api_key="k", model="test-model",
                     transport=httpx.MockTransport(handler)), calls


@pytest.fixture
def mocked_sources(router):
    router.json("haveibeenpwned.com", "/api/v3/breachedaccount/", [
        {"Name": "Adobe", "Title": "Adobe", "BreachDate": "2013-10-04", "DataClasses": ["Passwords"]}])
    router.json("haveibeenpwned.com", "/api/v3/pasteaccount/", None, status=404)
    router.json("haveibeenpwned.com", "/api/v3/breaches", [])
    router.json("api.gravatar.com", "/v3/profiles/", {"display_name": "Me", "profile_url": "https://gravatar.com/me",
                                                      "verified_accounts": [{"url": "https://github.com/ameen"}]})
    router.json("api.github.com", "/users/", {"login": "ameen", "name": "Ameen", "blog": "https://example.com"})
    return router


def client_for(tmp_path, router, llm=None):
    app = create_app(db_path=tmp_path / "api.db", transport=router.transport(), llm=llm)
    return TestClient(app)


INV = {"title": "Self audit", "subject_basis": "self", "identifiers": [
    {"kind": "email", "value": "me@example.com"}, {"kind": "username", "value": "ameen"}],
    "allowed_connectors": ["hibp", "gravatar", "username"], "llm_allowed": True, "attestation": True}


def test_attestation_and_authorisation_required(tmp_path, router):
    c = client_for(tmp_path, router)
    assert c.post("/api/investigations", json={**INV, "attestation": False}).status_code == 400
    r = c.post("/api/investigations", json={**INV, "subject_basis": "authorized_engagement", "authorization_note": "ok"})
    assert r.status_code == 400
    assert c.post("/api/investigations", json={**INV, "identifiers": [{"kind": "email", "value": "x"}]}).status_code == 400


def test_full_flow_run_correlate_report_delete(tmp_path, mocked_sources):
    c = client_for(tmp_path, mocked_sources)
    inv_id = c.post("/api/investigations", json=INV).json()["id"]
    results = c.post(f"/api/investigations/{inv_id}/run", json={}).json()["results"]
    assert all(r["ok"] for r in results), results

    # running again must not duplicate findings
    first = c.get(f"/api/investigations/{inv_id}").json()["analysis"]["stats"]["total"]
    c.post(f"/api/investigations/{inv_id}/run", json={})
    data = c.get(f"/api/investigations/{inv_id}").json()
    assert data["analysis"]["stats"]["total"] == first

    gh = next(f for f in data["analysis"]["findings"] if f["source_name"] == "GitHub" and f["category"] == "account")
    assert gh["resolved_status"] == "verified"          # upgraded by Gravatar verified-account link
    assert any("in-scope domain" in n for n in gh["notes"])
    assert data["analysis"]["graph"]["edges"]

    md = c.get(f"/api/investigations/{inv_id}/report?format=md").text
    assert "Verified findings" in md and "haveibeenpwned.com" in md
    assert c.get(f"/api/investigations/{inv_id}/report?format=csv").text.startswith("id,")
    assert json.loads(c.get(f"/api/investigations/{inv_id}/report?format=json").text)["investigation"]["id"] == inv_id

    assert c.delete(f"/api/investigations/{inv_id}").status_code == 200
    assert c.get(f"/api/investigations/{inv_id}").status_code == 404


def test_scope_enforced_on_manual_run(tmp_path, mocked_sources):
    c = client_for(tmp_path, mocked_sources)
    inv_id = c.post("/api/investigations", json=INV).json()["id"]
    r = c.post(f"/api/investigations/{inv_id}/run",
               json={"connector": "hibp", "kind": "email", "value": "victim@other.com"})
    assert r.status_code == 403
    r = c.post(f"/api/investigations/{inv_id}/run", json={"connector": "crtsh", "kind": "domain", "value": "example.com"})
    assert r.status_code == 403  # connector not enabled for this investigation


def test_agent_tool_loop_scope_and_citation_check(tmp_path, mocked_sources):
    script = [
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": "1", "type": "function", "function": {"name": "run_connector",
             "arguments": json.dumps({"connector": "hibp", "kind": "email", "value": "me@example.com"})}},
            {"id": "2", "type": "function", "function": {"name": "run_connector",
             "arguments": json.dumps({"connector": "hibp", "kind": "email", "value": "someone@else.com"})}}]},
        {"role": "assistant", "content": "Your email is in the Adobe breach [F1]. Also [F999]."},
    ]
    llm, calls = make_llm(script)
    c = client_for(tmp_path, mocked_sources, llm)
    inv_id = c.post("/api/investigations", json=INV).json()["id"]
    r = c.post(f"/api/investigations/{inv_id}/chat", json={"message": "check my email"}).json()
    assert r["invalid_citations"] == ["999"]
    assert "[F999 - unverified citation]" in r["reply"]
    tool_msgs = [m for m in calls[1]["messages"] if m["role"] == "tool"]
    assert "Refused" in tool_msgs[1]["content"]           # out-of-scope email blocked
    assert calls[0]["tools"] and calls[0]["model"] == "test-model"
    msgs = c.get(f"/api/investigations/{inv_id}").json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant"]


def test_llm_disabled_investigation(tmp_path, mocked_sources):
    llm, _ = make_llm([{"role": "assistant", "content": "hi"}])
    c = client_for(tmp_path, mocked_sources, llm)
    inv_id = c.post("/api/investigations", json={**INV, "llm_allowed": False}).json()["id"]
    r = c.post(f"/api/investigations/{inv_id}/chat", json={"message": "hi"})
    assert r.status_code == 502 and "does not allow" in r.json()["detail"]


def test_models_endpoint(tmp_path, router):
    llm, _ = make_llm([])
    r = client_for(tmp_path, router, llm).get("/api/llm/models").json()
    assert r["configured_model_available"] is True


def test_access_token(tmp_path, router, monkeypatch):
    monkeypatch.setattr(settings, "access_token", "s3cret")
    c = client_for(tmp_path, router)
    assert c.get("/api/investigations").status_code == 401
    assert c.get("/api/investigations", headers={"X-Access-Token": "s3cret"}).status_code == 200
    assert c.get("/").status_code == 200                   # page itself loads, API is protected


def test_dashboard_assets_and_csp(tmp_path, router):
    c = client_for(tmp_path, router)
    r = c.get("/")
    assert "OSINT Intelligence Agent" in r.text and "script-src 'self'" in r.headers["content-security-policy"]
    for a in ("app.js", "graph.js", "styles.css"):
        assert c.get(f"/static/{a}").status_code == 200


def test_retention_purge(tmp_path, router, monkeypatch):
    c = client_for(tmp_path, router)
    inv_id = c.post("/api/investigations", json=INV).json()["id"]
    repo = c.app.state.services.repo
    with repo.db.connect() as conn:
        conn.execute("UPDATE investigations SET updated_at='2000-01-01T00:00:00Z' WHERE id=?", (inv_id,))
    monkeypatch.setattr(settings, "retention_days", 30)
    assert c.post("/api/retention/purge").json()["purged_investigations"] == 1
