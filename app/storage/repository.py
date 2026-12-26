"""All database reads/writes. Nothing else touches SQL."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from app.connectors.base import Finding
from app.storage.db import Database


class Repository:
    def __init__(self, db: Database, store_raw: bool = False):
        self.db = db
        self.store_raw = store_raw

    # ---- investigations ------------------------------------------------
    def create_investigation(self, title, basis, note, identifiers, allowed_connectors, llm_allowed) -> int:
        with self.db.connect() as c:
            cur = c.execute(
                "INSERT INTO investigations(title, subject_basis, authorization_note, allowed_connectors, llm_allowed)"
                " VALUES (?,?,?,?,?)",
                (title, basis, note, json.dumps(sorted(allowed_connectors)), int(llm_allowed)))
            inv_id = cur.lastrowid
            c.executemany("INSERT OR IGNORE INTO identifiers(investigation_id, kind, value) VALUES (?,?,?)",
                          [(inv_id, k, v) for k, v in identifiers])
        self.audit(inv_id, "investigation_created",
                   f"basis={basis}; identifiers={len(identifiers)}; connectors={sorted(allowed_connectors)}")
        return inv_id

    def list_investigations(self) -> list[dict]:
        with self.db.connect() as c:
            rows = c.execute(
                "SELECT i.*, (SELECT COUNT(*) FROM findings f WHERE f.investigation_id=i.id) AS finding_count "
                "FROM investigations i ORDER BY i.updated_at DESC").fetchall()
        return [self._inv(r) for r in rows]

    def get_investigation(self, inv_id: int) -> dict | None:
        with self.db.connect() as c:
            r = c.execute("SELECT i.*, 0 AS finding_count FROM investigations i WHERE id=?", (inv_id,)).fetchone()
            if not r:
                return None
            inv = self._inv(r)
            inv["identifiers"] = [dict(x) for x in c.execute(
                "SELECT kind, value FROM identifiers WHERE investigation_id=? ORDER BY id", (inv_id,))]
        return inv

    def identifiers(self, inv_id: int) -> list[tuple[str, str]]:
        with self.db.connect() as c:
            return [(r["kind"], r["value"]) for r in c.execute(
                "SELECT kind, value FROM identifiers WHERE investigation_id=?", (inv_id,))]

    def set_summary(self, inv_id: int, summary: str):
        with self.db.connect() as c:
            c.execute("UPDATE investigations SET summary=?, updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now') "
                      "WHERE id=?", (summary, inv_id))

    def touch(self, inv_id: int):
        with self.db.connect() as c:
            c.execute("UPDATE investigations SET updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?",
                      (inv_id,))

    def delete_investigation(self, inv_id: int) -> bool:
        with self.db.connect() as c:
            n = c.execute("DELETE FROM investigations WHERE id=?", (inv_id,)).rowcount
        if n:
            self.audit(inv_id, "investigation_deleted", "")
        return bool(n)

    # ---- findings ------------------------------------------------------
    def save_findings(self, inv_id: int, findings: list[Finding]) -> int:
        """Insert, de-duplicating on fingerprint. Returns number of new rows."""
        new = 0
        with self.db.connect() as c:
            for f in findings:
                cur = c.execute(
                    "INSERT OR IGNORE INTO findings(investigation_id, fingerprint, connector, query_kind, query_value,"
                    " category, title, detail, entity_kind, entity_value, status, confidence, source_name,"
                    " source_url, retrieved_at, attributes, raw) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (inv_id, f.fingerprint, f.connector, f.query_kind, f.query_value, f.category, f.title,
                     f.detail, f.entity_kind, f.entity_value, f.status, f.confidence, f.source_name,
                     f.source_url, f.retrieved_at, json.dumps(f.attributes, default=str),
                     json.dumps(f.raw, default=str) if (self.store_raw and f.raw is not None) else None))
                new += cur.rowcount
        return new

    def findings(self, inv_id: int) -> list[dict]:
        with self.db.connect() as c:
            rows = c.execute("SELECT * FROM findings WHERE investigation_id=? ORDER BY confidence DESC, id",
                             (inv_id,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["attributes"] = json.loads(d["attributes"] or "{}")
            d.pop("raw", None)
            out.append(d)
        return out

    def log_run(self, inv_id, connector, kind, value, ok, error="", count=0):
        with self.db.connect() as c:
            c.execute("INSERT INTO connector_runs(investigation_id, connector, query_kind, query_value, ok, error,"
                      " finding_count) VALUES (?,?,?,?,?,?,?)", (inv_id, connector, kind, value, int(ok), error, count))

    def runs(self, inv_id: int) -> list[dict]:
        with self.db.connect() as c:
            return [dict(r) for r in c.execute(
                "SELECT * FROM connector_runs WHERE investigation_id=? ORDER BY id", (inv_id,))]

    # ---- chat ------------------------------------------------------------
    def add_message(self, inv_id: int, role: str, content: str):
        with self.db.connect() as c:
            c.execute("INSERT INTO messages(investigation_id, role, content) VALUES (?,?,?)", (inv_id, role, content))

    def messages(self, inv_id: int) -> list[dict]:
        with self.db.connect() as c:
            return [dict(r) for r in c.execute(
                "SELECT role, content, created_at FROM messages WHERE investigation_id=? ORDER BY id", (inv_id,))]

    # ---- audit / retention ----------------------------------------------
    def audit(self, inv_id, action, detail=""):
        with self.db.connect() as c:
            c.execute("INSERT INTO audit_log(investigation_id, action, detail) VALUES (?,?,?)",
                      (inv_id, action, detail[:2000]))

    def audit_log(self, inv_id: int) -> list[dict]:
        with self.db.connect() as c:
            return [dict(r) for r in c.execute(
                "SELECT action, detail, created_at FROM audit_log WHERE investigation_id=? ORDER BY id", (inv_id,))]

    def purge_older_than(self, days: int) -> int:
        if days <= 0:
            return 0
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self.db.connect() as c:
            n = c.execute("DELETE FROM investigations WHERE updated_at < ?", (cutoff,)).rowcount
            c.execute("DELETE FROM audit_log WHERE created_at < ?", (cutoff,))
        return n

    @staticmethod
    def _inv(r) -> dict:
        d = dict(r)
        d["allowed_connectors"] = json.loads(d.get("allowed_connectors") or "[]")
        d["llm_allowed"] = bool(d.get("llm_allowed"))
        return d
