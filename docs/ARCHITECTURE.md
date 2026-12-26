# Architecture

```
Browser (static/app.js)  ──REST──►  FastAPI (api/routes.py)
                                        │
                     ┌──────────────────┼────────────────────┐
                     ▼                  ▼                    ▼
              Agent (orchestrator)  Investigator        Report builder
              LLM tool loop ───────► plan / run_tool ──► scoring.analyze
                     │                  │  scope check (security.in_scope)
                     ▼                  ▼
              LLMClient (Tera)     Connectors (BaseConnector)
                                        │ rate limit · retries · normalise → Finding
                                        ▼
                                   Repository ──► SQLite (investigations, identifiers,
                                                  findings, connector_runs, messages, audit_log)
```

## Data flow for one investigation

1. **Create** – user declares title, basis, authorisation note, identifiers, connectors, AI opt-in, attestation.
   Identifiers are validated and normalised (`security.normalize_identifier`).
2. **Plan** – `Investigator.plan` lists every enabled connector × in-scope identifier (declared identifiers plus
   the domain of any declared email).
3. **Run** – either "Run all sources" (deterministic) or the agent's `run_connector` tool. Each call:
   scope check → audit log entry → connector → base confidence → de-duplicated insert → `connector_runs` row.
   A failing source never aborts the investigation; its error is stored and shown.
4. **Analyse** – `scoring.analyze` (run on read, so it always reflects all evidence):
   entity resolution, cross-source corroboration, Gravatar-verified account confirmation, display-name
   agreement/conflict, in-scope domain links, graph construction.
5. **Answer / summarise** – the LLM receives compact findings with IDs and must cite `[F<id>]`.
   `Agent.verify_citations` marks any citation that does not exist in the database.
6. **Export** – reports are generated from stored evidence, independent of the LLM.

## Finding model

| Field | Meaning |
|---|---|
| `status` | `verified` (source confirmed for the exact identifier), `unverified` (could be someone else), `info` (metadata / negative result) |
| `confidence` | status base × source reliability, then adjusted by correlation (0–0.99) |
| `source_name`, `source_url` | attribution for every finding |
| `retrieved_at` | UTC timestamp of retrieval (data freshness) |
| `fingerprint` | SHA-256 of connector/query/category/entity — used for duplicate detection |

## Confidence formula

```
base = {verified: 0.90, unverified: 0.45, info: 0.70}[status] × reliability[connector]
reliability: hibp/rdap/dns 1.0 · phone/crtsh/gravatar 0.95 · wayback 0.9 · username 0.85 · brave 0.6
+0.10  web result whose snippet contains the identifier
+0.10  same entity confirmed by ≥2 different sources
+0.15  same display name on several same-username accounts
+0.20  profile links to an in-scope domain
→ ≥0.90 and status upgraded to verified when the email owner linked the account on Gravatar
```

## Adding a connector

1. Create `app/connectors/<name>.py` subclassing `BaseConnector`; set `name`, `label`, `module`, `supports`,
   `requires_key`, `sends_identifier_to`, `docs_url`, `rate_per_minute`.
2. Implement `is_configured()` (if it needs a key) and `async search(kind, value) -> list[Finding]`.
   Use `self.request(...)` for HTTP — you get rate limiting, retries on 429/5xx with `Retry-After`,
   and readable errors for free. Build results with `self.finding(...)`.
3. Register the class in `connectors/registry.py` (and the provider catalogue).
4. Add a reliability value in `agent/scoring.py`, a mocked test in `tests/test_connectors.py`, and a live target
   in `scripts/check_env.py`.
