# OSINT Agent

A local research tool for checking what public sources show about you, your domain, or an account you are authorised to investigate. A language model plans the searches, reads the results and answers with links to the evidence.

It runs on your own computer at `http://127.0.0.1:8000`.

## Limits built into it

- You say what you are investigating and on what basis before anything runs
- It can only look up the identifiers you entered. Attempts to go further are refused and logged
- It does not look for home or work addresses
- It does not fetch the contents of leaked data
- Sending findings to the language model is a separate choice

## What it does

- Searches public sources: usernames, domains, email setup, web archives and breach records
- Marks each finding as verified, unverified or information only, with its source link
- Flags results that may belong to a different person
- Draws a graph of how the findings connect
- Exports reports as Markdown, JSON or CSV
- Keeps history on your computer and can delete old investigations

## Built with

Python, FastAPI and SQLite, with plain HTML, CSS and JavaScript for the dashboard. The model is reached through an OpenAI-compatible API (Tera).

## Run it

You need Python 3.9 or newer and a Tera API key.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

1. Put your key in `.env` as `TERA_API_KEY`.
2. Run `python scripts/check_env.py` to see the models you can use.
3. Put one of them in `.env` as `TERA_MODEL`.
4. Run `./run.sh` and open http://127.0.0.1:8000.

Keys for Brave Search, Have I Been Pwned and GitHub are optional. Without them, only the sources that need them are off.

## Tests

```bash
python -m pytest
```

The tests use fake answers from the sources, so they need no keys and no internet.

## Folders

| Path | What is inside |
|---|---|
| `app/agent/` | Search planning, the model loop, scoring and reports |
| `app/connectors/` | One file for each kind of source |
| `app/static/` | The dashboard |
| `app/security.py` | The rules on what may be looked up |
| `docs/` | Architecture, API, sources and testing notes |

Keep it on your own computer and don't open it to the internet. Breach records come from Have I Been Pwned (CC BY 4.0).
