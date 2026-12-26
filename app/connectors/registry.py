"""Connector registry and the intelligence-provider catalogue (provider discovery module)."""
from __future__ import annotations

from app.connectors.base import BaseConnector
from app.connectors.email_phone import GravatarConnector, PhoneConnector
from app.connectors.hibp import HIBPConnector
from app.connectors.infrastructure import CrtShConnector, DNSConnector, RDAPConnector
from app.connectors.username import UsernameConnector
from app.connectors.wayback import WaybackConnector
from app.connectors.web_search import BraveSearchConnector

CONNECTOR_CLASSES: list[type[BaseConnector]] = [
    HIBPConnector, GravatarConnector, UsernameConnector, WaybackConnector,
    DNSConnector, RDAPConnector, CrtShConnector, BraveSearchConnector, PhoneConnector,
]

MODULES = {
    "search_engine": "Search engine intelligence",
    "historical_archive": "Historical archive discovery",
    "public_documents": "Public document discovery (Brave filetype: queries + archived documents)",
    "username_investigation": "Username investigation",
    "email_exposure": "Email exposure investigation",
    "phone_intelligence": "Phone intelligence (offline metadata)",
    "identity_correlation": "Identity correlation (app.agent.correlation)",
    "breach_exposure": "Breach exposure monitoring",
    "domain_infrastructure": "Domain and infrastructure intelligence",
    "provider_discovery": "Intelligence provider discovery (this catalogue)",
}

# Providers researched for integration. "integrated" = a connector exists in this project.
# Facts here were checked on 2026-11-26; re-check before relying on pricing.
PROVIDER_CATALOG = [
    {"name": "Have I Been Pwned", "api": "Official REST API v3", "auth": "hibp-api-key header (paid subscription)",
     "status": "integrated", "connector": "hibp",
     "notes": "Per-email breach and paste lookups need a key; breach list by domain is free. "
              "Breach data is CC BY 4.0 - attribute HIBP with a link.",
     "url": "https://haveibeenpwned.com/API/v3"},
    {"name": "Intelligence X", "api": "Official Search API (free.intelx.io / 2.intelx.io)", "auth": "x-key header",
     "status": "documented_not_integrated", "connector": None,
     "notes": "Returns full leaked/darknet documents, not just metadata. Not integrated because this project "
              "does not retrieve leaked content. Commercial integration needs a paid licence.",
     "url": "https://help.intelx.io/api/"},
    {"name": "OSINT Industries", "api": "Commercial API (account required)", "auth": "API key from their account",
     "status": "documented_not_integrated", "connector": None,
     "notes": "Offers an API to approved customers; aimed at law enforcement / investigators. Add a connector "
              "only after you obtain access and accept their terms.",
     "url": "https://docs.osint.industries/docs"},
    {"name": "Epieos", "api": "No public self-serve API confirmed", "auth": "-",
     "status": "unverified", "connector": None,
     "notes": "Web tool. API availability could not be confirmed from public sources; contact the vendor. "
              "Not simulated.", "url": "https://epieos.com/"},
    {"name": "SpiderFoot", "api": "Self-hosted tool with a local web UI/REST interface", "auth": "local",
     "status": "documented_not_integrated", "connector": None,
     "notes": "Open-source scanner you run yourself (sf.py -l 127.0.0.1:5001). Could be wrapped as a connector "
              "that starts a scan on your own instance.", "url": "https://github.com/smicallef/spiderfoot"},
    {"name": "Maltego", "api": "Desktop graph tool; integrations are 'transforms'", "auth": "Maltego account",
     "status": "documented_not_integrated", "connector": None,
     "notes": "Not a data source itself. This app can export findings as JSON/CSV for import into Maltego.",
     "url": "https://www.maltego.com/"},
    {"name": "Brave Search API", "api": "Official REST API", "auth": "X-Subscription-Token",
     "status": "integrated", "connector": "brave", "notes": "Used for search-engine and document discovery.",
     "url": "https://brave.com/search/api/"},
    {"name": "Internet Archive", "api": "Wayback CDX API (free)", "auth": "none", "status": "integrated",
     "connector": "wayback", "notes": "", "url": "https://archive.org/developers/"},
    {"name": "crt.sh", "api": "JSON output (free, best-effort)", "auth": "none", "status": "integrated",
     "connector": "crtsh", "notes": "Often slow; retries are built in.", "url": "https://crt.sh/"},
    {"name": "RDAP", "api": "IETF standard (rdap.org bootstrap)", "auth": "none", "status": "integrated",
     "connector": "rdap", "notes": "Personal registrant data is usually redacted - by design.",
     "url": "https://about.rdap.org/"},
]


def build_connectors(transport=None) -> dict[str, BaseConnector]:
    return {cls.name: cls(transport=transport) for cls in CONNECTOR_CLASSES}
