# Testing results

Two layers, kept separate on purpose:

| Layer | Command | Proves | Does **not** prove |
|---|---|---|---|
| Offline suite | `pytest -q` | our parsing, normalisation, error handling, rate limiting, scope enforcement, de-duplication, correlation, persistence, agent tool loop, citation checking, API validation, dashboard assets & CSP | that any provider or the Tera API is reachable from your network |
| Live check | `python scripts/check_env.py` | Python version, `.env`, Tera `/models`, configured model availability, a real model reply, real tool calling, every connector against a safe test target | – (it reports real responses only) |

## Offline suite — 36 passed (2026-11-26, Python 3.9 and 3.13, Linux build sandbox)

- **Security (10):** email/domain/username/phone validation and normalisation, invalid input rejection,
  control/bidi character stripping, scope = declared identifiers + email domain only.
- **Connectors (17):** HIBP breaches + attribution URL + headers; HIBP 404 → info; missing key → not configured;
  401 → readable error; 429 with `Retry-After` retried; timeout → error; crt.sh hostname de-dup and
  out-of-domain filtering; RDAP registrar/date parsing; Wayback first capture; username: exists → unverified,
  not-found and failed sub-checks reported, all-failed → connector error; Gravatar sends only the hash and
  extracts verified accounts; Brave without key; phone metadata offline (no network call); DNS MX/SPF/DMARC
  parsing; DNS resolver failure → error; rate limiter spacing.
- **Agent & API (9):** attestation / authorisation-note / identifier validation; full flow (run plan → re-run
  produces no duplicates → Gravatar link upgrades GitHub match to verified → in-scope domain note → graph →
  MD/CSV/JSON reports → delete); out-of-scope manual run → 403; disabled connector → 403; agent tool loop with
  an out-of-scope tool call refused and a fabricated citation `[F999]` flagged; AI-disabled investigation
  refuses chat; `/llm/models` availability; access token; dashboard assets + CSP; retention purge.

## Dashboard (browser test, headless Chrome)

Loaded the dashboard against a mocked backend, opened an investigation, switched Evidence / Sources / Graph /
Conflicts tabs, clicked a citation, opened and submitted the New-investigation dialog. **No JavaScript errors
or CSP violations.**

## Live check — run on the build sandbox (network restricted)

The sandbox where this was built blocks outbound traffic except package registries, so live results there were:
DNS, RDAP, crt.sh, Wayback, Gravatar and the username platforms **failed with proxy/network errors** (correctly
reported as FAIL, not as empty results); phone metadata **passed** (offline); HIBP, Brave and Tera **skipped**
(no keys). **The Tera API, the selected model and tool calling have therefore not yet been verified.**
Run `python scripts/check_env.py` on your Mac; results are saved to `data/check_env_results.json`.
