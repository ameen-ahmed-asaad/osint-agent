# API integration documentation

## 1. Tera API (reasoning engine)

OpenAI-compatible. Configured with `TERA_BASE_URL` (default `https://api.tera.gw/v1`), `TERA_API_KEY`, `TERA_MODEL`.

| Call | Use |
|---|---|
| `GET /models` | lists models; the dashboard header shows whether `TERA_MODEL` is in the list |
| `POST /chat/completions` with `tools`, `tool_choice: "auto"` | the agent loop |

The agent needs a model that supports OpenAI-style **tool calling**. `scripts/check_env.py` verifies this live
("Model tool calling" check). If your model does not support tools, "Run all sources" + reports still work.

Agent tools exposed to the model: `get_search_plan`, `run_connector(connector, kind, value)`,
`get_findings(min_confidence?, category?)`. Max steps: `AGENT_MAX_STEPS`.

## 2. Data-source connectors

| Connector | Endpoint(s) | Auth | Rate limit used | Sent to provider |
|---|---|---|---|---|
| hibp | `GET /api/v3/breachedaccount/{email}?truncateResponse=false`, `GET /api/v3/pasteaccount/{email}`, `GET /api/v3/breaches?domain=` | `hibp-api-key` header + User-Agent | 10/min (raise to your plan) | email / domain |
| gravatar | `GET https://api.gravatar.com/v3/profiles/{sha256(email)}` | optional Bearer key | 30/min | SHA-256 hash only |
| username | GitHub, GitLab, Hacker News, Keybase, DEV, Docker Hub, Chess.com, Lichess public JSON APIs (npm and Reddit removed: they now require auth) | none (optional `GITHUB_TOKEN`) | 120/min total | username |
| wayback | `GET https://web.archive.org/cdx/search/cdx` | none | 15/min | domain / profile URLs |
| dns | system resolver via dnspython (A, AAAA, MX, NS, TXT, `_dmarc`) | none | – | your resolver |
| rdap | `GET https://rdap.org/domain/{domain}` | none | 20/min | domain |
| crtsh | `GET https://crt.sh/?q=%.{domain}&output=json` | none | 6/min, 3 retries | domain |
| brave | `GET https://api.search.brave.com/res/v1/web/search` | `X-Subscription-Token` | 50/min | identifier in queries |
| phone | none – libphonenumber metadata computed locally | – | – | nothing |

Common behaviour (`connectors/base.py`): 429/5xx retried with `Retry-After` or exponential back-off;
401/403 → "access denied – check API key/plan"; timeouts retried then reported; every result normalised to
`Finding` with `source_name`, `source_url`, `retrieved_at`.

## 3. Application REST API

All under `/api`. If `APP_ACCESS_TOKEN` is set, send it as `X-Access-Token`. OpenAPI UI: `/api/docs`.

| Method & path | Body / query | Returns |
|---|---|---|
| `GET /status` | – | model config, connectors (configured? sends to?), modules, bases, retention |
| `GET /providers` | – | provider catalogue |
| `GET /llm/models` | – | live model list + whether `TERA_MODEL` is available |
| `POST /investigations` | `{title, subject_basis, authorization_note, identifiers:[{kind,value}], allowed_connectors:[], llm_allowed, attestation:true}` | `{id}` |
| `GET /investigations` | – | list with finding counts |
| `GET /investigations/{id}` | – | investigation, analysis (findings, correlations, conflicts, graph, stats), messages, runs, plan |
| `POST /investigations/{id}/run` | `{}` = run plan, or `{connector, kind, value}` | per-run results (403 if out of scope) |
| `POST /investigations/{id}/chat` | `{message}` | `{reply, tool_calls, invalid_citations}` |
| `POST /investigations/{id}/summary` | – | AI summary (stored on the investigation) |
| `GET /investigations/{id}/report?format=md|json|csv` | – | report file |
| `DELETE /investigations/{id}` | – | deletes investigation and all its data |
| `POST /retention/purge` | – | removes investigations older than `RETENTION_DAYS` |

Validation rules: `attestation` must be true; `authorized_engagement` needs an authorisation note (≥15 chars);
identifiers must be valid email / username / domain / E.164 phone; max 20 identifiers.
