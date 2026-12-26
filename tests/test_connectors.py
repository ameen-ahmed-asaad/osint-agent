import httpx
import pytest

from app.connectors.base import ConnectorError, NotConfigured
from app.connectors.email_phone import GravatarConnector, PhoneConnector
from app.connectors.hibp import HIBPConnector
from app.connectors.infrastructure import CrtShConnector, DNSConnector, RDAPConnector
from app.connectors.username import UsernameConnector
from app.connectors.wayback import WaybackConnector
from app.connectors.web_search import BraveSearchConnector
from app.config import settings

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def test_hibp_breaches_and_attribution(router):
    router.json("haveibeenpwned.com", "/api/v3/breachedaccount/", [
        {"Name": "Adobe", "Title": "Adobe", "BreachDate": "2013-10-04", "DataClasses": ["Email addresses", "Passwords"],
         "IsVerified": True, "Domain": "adobe.com", "PwnCount": 152445165}])
    router.json("haveibeenpwned.com", "/api/v3/pasteaccount/", [], status=404)
    fs = await HIBPConnector(router.transport()).search("email", "me@example.com")
    assert len(fs) == 1
    f = fs[0]
    assert f.status == "verified" and f.entity_value == "Adobe"
    assert f.source_url == "https://haveibeenpwned.com/Breach/Adobe"
    assert f.retrieved_at.endswith("Z")
    req = router.calls[0]
    assert req.headers["hibp-api-key"] == "test-key" and req.headers["user-agent"]


async def test_hibp_not_found_is_info(router):
    router.json("haveibeenpwned.com", "/api/v3/", None, status=404)
    fs = await HIBPConnector(router.transport()).search("email", "me@example.com")
    assert [f.status for f in fs] == ["info"]


async def test_hibp_requires_key(router, monkeypatch):
    monkeypatch.setattr(settings, "hibp_api_key", "")
    with pytest.raises(NotConfigured):
        await HIBPConnector(router.transport()).search("email", "me@example.com")


async def test_hibp_bad_key_error(router):
    router.json("haveibeenpwned.com", "/api/v3/", {"statusCode": 401}, status=401)
    with pytest.raises(ConnectorError, match="access denied"):
        await HIBPConnector(router.transport()).search("email", "me@example.com")


async def test_rate_limit_retry_then_success(router, monkeypatch):
    import asyncio
    sleeps = []

    async def fake_sleep(s):
        sleeps.append(s)
    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    state = {"n": 0}

    def handler(req):
        state["n"] += 1
        if state["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "2"})
        return httpx.Response(404)
    router.add("haveibeenpwned.com", "/api/v3/", handler)
    fs = await HIBPConnector(router.transport()).search("email", "me@example.com")
    assert fs and 2.0 in sleeps


async def test_timeout_becomes_connector_error(router):
    def boom(req):
        raise httpx.ReadTimeout("t", request=req)
    router.add("crt.sh", "/", boom)
    with pytest.raises(ConnectorError, match="timed out"):
        await CrtShConnector(router.transport()).search("domain", "example.com")


async def test_crtsh_dedupes_hostnames(router):
    router.json("crt.sh", "/", [{"name_value": "a.example.com\n*.example.com", "not_before": "2024-01-01T00:00"},
                                 {"name_value": "a.example.com", "not_before": "2023-01-01T00:00"},
                                 {"name_value": "evil.com", "not_before": "2023-01-01"},
                                 {"name_value": "as207960 test intermediate - example.com", "not_before": "2023-01-01"},
                                 {"name_value": "notexample.com", "not_before": "2023-01-01"}])
    fs = await CrtShConnector(router.transport()).search("domain", "example.com")
    hosts = sorted(f.entity_value for f in fs)
    assert hosts == ["a.example.com", "example.com"]


async def test_rdap_parses_registrar(router):
    router.json("rdap.org", "/domain/", {
        "events": [{"eventAction": "registration", "eventDate": "2001-05-01T00:00:00Z"}],
        "entities": [{"roles": ["registrar"], "vcardArray": ["vcard", [["fn", {}, "text", "Example Registrar"]]]}],
        "status": ["active"], "nameservers": [{"ldhName": "ns1.example.com"}], "links": []})
    f = (await RDAPConnector(router.transport()).search("domain", "example.com"))[0]
    assert "2001-05-01" in f.title and f.entity_value == "Example Registrar"


async def test_wayback_domain(router):
    router.json("web.archive.org", "/cdx/", [["timestamp", "original", "statuscode"],
                                              ["20050101000000", "example.com", "200"],
                                              ["20240101000000", "example.com", "200"]])
    fs = await WaybackConnector(router.transport()).search("domain", "example.com")
    assert fs[0].attributes["first_capture"] == "2005-01-01"


async def test_username_exists_is_unverified_and_failures_reported(router):
    router.json("api.github.com", "/users/", {"login": "ameen", "name": "Ameen", "created_at": "2020-01-01T00:00:00Z"})
    router.json("gitlab.com", "/api/v4/users", [])
    router.add("lichess.org", "/", lambda r: httpx.Response(403))
    fs = await UsernameConnector(router.transport()).search("username", "ameen")
    gh = next(f for f in fs if f.source_name == "GitHub")
    assert gh.status == "unverified" and gh.attributes["display_name"] == "Ameen"
    gl = next(f for f in fs if f.source_name == "GitLab")
    assert gl.attributes["exists"] is False
    rd = next(f for f in fs if f.source_name == "Lichess")
    assert rd.attributes.get("error") is True


async def test_gravatar_sends_only_hash(router):
    router.json("api.gravatar.com", "/v3/profiles/", {"display_name": "Me", "profile_url": "https://gravatar.com/me",
                                                      "verified_accounts": [{"url": "https://github.com/ameen"}]})
    fs = await GravatarConnector(router.transport()).search("email", "me@example.com")
    assert "me@example.com" not in str(router.calls[0].url)
    assert any(f.entity_value == "https://github.com/ameen" and f.status == "verified" for f in fs)


async def test_brave_requires_key(router):
    with pytest.raises(NotConfigured):
        await BraveSearchConnector(router.transport()).search("domain", "example.com")


async def test_phone_is_offline(router):
    fs = await PhoneConnector(router.transport()).search("phone", "+96891234567")
    assert fs[0].attributes["region"] == "OM" and not router.calls


async def test_dns_without_network(monkeypatch):
    c = DNSConnector()
    monkeypatch.setattr(c, "_resolve", lambda name, rtype: {"MX": ["10 mx.example.com."],
                                                           "TXT": ['"v=spf1 -all"']}.get(rtype, []))
    fs = await c.search("email", "me@example.com")
    titles = " ".join(f.title for f in fs)
    assert "MX record" in titles and "No DMARC" in titles
    assert any(f.attributes.get("spf") for f in fs)


async def test_rate_limiter_spaces_requests():
    import time
    from app.connectors.base import RateLimiter
    lim = RateLimiter(600)  # one per 0.1 s
    t0 = time.monotonic()
    for _ in range(4):
        await lim.wait()
    assert time.monotonic() - t0 >= 0.29


async def test_username_all_failed_raises(router):
    router.add("", "/", lambda r: httpx.Response(500))
    import app.connectors.username as u
    c = u.UsernameConnector(httpx.MockTransport(lambda r: httpx.Response(503)))
    with pytest.raises(ConnectorError, match="every platform"):
        await c.search("username", "ameen")


async def test_dns_resolver_failure_is_error(monkeypatch):
    import dns.resolver
    c = DNSConnector()

    def fail(*a, **k):
        raise dns.resolver.NoNameservers()
    monkeypatch.setattr(dns.resolver, "resolve", fail)
    with pytest.raises(ConnectorError):
        await c.search("domain", "example.com")


def test_connectors_constructible_without_event_loop():
    """Regression: on Python 3.9 asyncio.Lock() in __init__ fails when no loop is set."""
    import asyncio
    from app.connectors.registry import build_connectors
    asyncio.set_event_loop(None)
    assert build_connectors()
