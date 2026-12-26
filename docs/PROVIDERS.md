# Intelligence provider research

Checked 2026-11-26 from providers' public documentation. Pricing and access terms change — re-check before buying.
Nothing in this project simulates a provider: if a provider is not integrated, the app simply does not offer it.

| Provider | Public API? | Status in this project | Notes |
|---|---|---|---|
| **Have I Been Pwned** | Yes – REST v3 (`hibp-api-key`) | **Integrated** (`hibp`) | Per-email breach/paste search needs a paid subscription; plan tier sets requests/minute. Breach list by domain is free. Domain-wide monitoring requires verifying you control the domain. Data is CC BY 4.0 (attribute HIBP). Also publishes an MCP server. |
| **Intelligence X** | Yes – Search API (`free.intelx.io` for free accounts, `2.intelx.io` paid), `x-key` header | Documented, **not integrated** | Returns the leaked/darknet documents themselves. This project deliberately retrieves breach *metadata* only. Commercial integration requires a paid licence. |
| **OSINT Industries** | Commercial API for approved customers | Documented, not integrated | Targeted at law enforcement, journalists and investigators; requires an account and acceptance of their terms. A connector can be added once you have access. |
| **Epieos** | Not confirmed | Not integrated | Primarily a web tool; no public self-serve API could be confirmed. Contact the vendor. |
| **SpiderFoot** | Self-hosted open-source tool with local web UI | Documented, not integrated | You run it yourself (`python sf.py -l 127.0.0.1:5001`). A future connector could drive your own instance. |
| **Maltego** | Graph tool; integrations are "transforms" | Documented, not integrated | Not a data source. Export findings from this app (CSV/JSON) and import them into Maltego. |
| Brave Search API | Yes | **Integrated** (`brave`) | Search-engine and public-document discovery. |
| Internet Archive (Wayback CDX) | Yes, free | **Integrated** (`wayback`) | Historical captures, archived documents. |
| crt.sh | JSON output, best-effort | **Integrated** (`crtsh`) | Certificate transparency; frequently slow. |
| RDAP | IETF standard | **Integrated** (`rdap`) | Registrant personal data is normally redacted. |
| Gravatar | Yes (v3 profiles) | **Integrated** (`gravatar`) | Only the SHA-256 hash of the email is sent. |
| GitHub / GitLab / HN / Keybase / DEV / Docker Hub / Chess.com / Lichess | Public JSON APIs | **Integrated** (`username`) | Same-name account = *unverified*. npm and Reddit removed after the live check (both refuse unauthenticated requests). |

## Dark-web / breach monitoring through legitimate providers

For ongoing monitoring of your **own** domain or mailbox, the legitimate routes are HIBP Domain Search
(after domain verification) and HIBP's notify-me service. Commercial options (e.g. SpyCloud, Recorded Future,
Flare) are enterprise contracts. This project does not scrape forums or markets and never stores credentials.
