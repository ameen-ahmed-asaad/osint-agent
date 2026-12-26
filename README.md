# OSINT Intelligence Agent

A local, AI-assisted OSINT research platform for **self-audits and authorised investigations**.
Python/FastAPI backend, SQLite storage, modular data-source connectors, and an OpenAI-compatible
model (Tera API) as the reasoning engine. Runs on your Mac at `http://127.0.0.1:8000`.

> **Scope.** Every investigation declares its basis (self, owned asset, or documented authorised
> engagement) and its identifiers. Connectors and the AI agent can **only** query those identifiers;
> attempts to pivot elsewhere are refused and logged. The tool does not retrieve leaked data contents,
> does not locate people (home/work addresses), and never simulates provider results.

## تشغيل سريع (عربي)

```bash
cd ~/osint-agent
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # ثم افتح .env وضع TERA_API_KEY
python scripts/check_env.py # يعرض الموديلات المتاحة ويختبر كل المصادر فعلياً
# ضع اسم الموديل في TERA_MODEL داخل .env ثم:
./run.sh                    # افتح http://127.0.0.1:8000
```

## Features

| Area | What it does |
|---|---|
| Chat agent | Multi-step tool-calling loop (plan → run connectors → read findings → answer) with citation checking |
| Search planning | Computes every allowed (connector × identifier) pair, shows what is sent to whom |
| Evidence panel | Each finding: status (verified / unverified / info), confidence bar, source link, retrieval timestamp |
| Entity resolution | Groups findings pointing at the same entity across sources; de-duplicates by fingerprint |
| Correlation | Gravatar-verified accounts confirm username matches; consistent display names corroborate; in-scope domain links |
| Conflict detection | Same username with different display names is flagged as a possible different person |
| Relationship graph | Identifier → entity graph (solid = verified, dashed = unverified); click a node to open its evidence |
| Reports | Markdown, JSON, CSV export, built deterministically from stored evidence (no AI needed) |
| History | All investigations, chat, connector runs and an audit log in SQLite (`chmod 600`) |
| Retention | `RETENTION_DAYS` purge at startup and on demand; per-investigation delete |

### Research modules → connectors

| Module | Connector(s) | Key needed |
|---|---|---|
| Search engine intelligence | `brave` (Brave Search API) | yes |
| Historical archive discovery | `wayback` (CDX API) | no |
| Public document discovery | `brave` filetype queries, `wayback` archived PDFs/Office files | brave: yes |
| Username investigation | `username` (official public APIs of 8 platforms), `wayback` | no (GitHub token optional) |
| Email exposure | `gravatar` (SHA-256 hash only), `dns` (MX/SPF/DMARC) | no |
| Phone intelligence | `phone` (libphonenumber, offline: validity, type, original carrier, region) | no |
| Identity correlation | `app/agent/scoring.py` | – |
| Breach exposure | `hibp` (breaches + pastes, metadata only) | yes for per-email |
| Domain & infrastructure | `dns`, `rdap`, `crtsh` | no |
| Provider discovery | `/api/providers` + `docs/PROVIDERS.md` | – |

## Project layout

```
app/
  config.py            settings from .env
  security.py          input sanitising, identifier validation, scope rules
  main.py              FastAPI app, auth + security headers
  api/                 REST routes and request schemas
  agent/
    investigator.py    search planning + scope-enforced connector execution
    orchestrator.py    LLM tool-calling loop, citation verification
    scoring.py         confidence, entity resolution, correlation, conflicts, graph
    report.py          Markdown / JSON / CSV reports
    prompts.py         system prompt + tool schemas
  connectors/          one file per source family, shared base (auth, rate limit, retries, normalisation)
  llm/client.py        OpenAI-compatible client (Tera)
  storage/             SQLite schema + repository
  static/              dashboard (HTML/CSS/JS, no external CDNs)
scripts/check_env.py   live checks: Python, Tera models, model response, tool calling, every connector
tests/                 pytest suite (mocked HTTP)
docs/                  ARCHITECTURE.md, API.md, PROVIDERS.md, TESTING.md
```

## Installation

Requirements: macOS with Python ≥ 3.9 (`python3 --version`).

```bash
cd ~/osint-agent
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env`: set `TERA_API_KEY`, run `python scripts/check_env.py` to see the model list, then set `TERA_MODEL`.
Optional keys: `HIBP_API_KEY`, `BRAVE_SEARCH_API_KEY`, `GITHUB_TOKEN`.

## Startup

```bash
./run.sh
# or: source .venv/bin/activate && uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. Interactive API docs: http://127.0.0.1:8000/api/docs.

## Tests

```bash
source .venv/bin/activate
pytest -q                       # offline unit/integration tests (mocked providers)
python scripts/check_env.py     # live checks against Tera and every provider
```

See `docs/TESTING.md` for what each layer proves and the latest results.

## Security notes

- Keys live only in `.env` (git-ignored); the frontend never sees them. Optional `APP_ACCESS_TOKEN` protects the API.
- Binds to `127.0.0.1` by default. Don't expose it to the internet.
- Strict CSP (`script-src 'self'`), all rendered text is escaped, Unicode control/bidi characters are stripped.
- Each connector declares which third party receives the identifier; you choose connectors per investigation,
  and AI analysis (sending findings to Tera) is a separate opt-in.
- Tool output is treated as untrusted data in the agent prompt; the agent cannot query out-of-scope values.
- Breach data from Have I Been Pwned is CC BY 4.0 — reports include attribution.
