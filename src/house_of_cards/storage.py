"""SQLite WAL event log and canonical JSON-LD exporter for House of Cards."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


JSONLD_CONTEXT = {
    "@vocab": "https://house-of-cards.dev/schema/v1#",
    "schema": "https://schema.org/",
    "prov": "http://www.w3.org/ns/prov#",
    "TopologyAudit": "https://house-of-cards.dev/schema/v1#TopologyAudit",
    "MinimalCutSet": "https://house-of-cards.dev/schema/v1#MinimalCutSet",
    "FalseRedundancy": "https://house-of-cards.dev/schema/v1#FalseRedundancy",
    "CollapseReplay": "https://house-of-cards.dev/schema/v1#CollapseReplay",
    "MitigationPlan": "https://house-of-cards.dev/schema/v1#MitigationPlan",
    "generatedAt": "prov:generatedAtTime",
    "digestSha256": "https://house-of-cards.dev/schema/v1#digestSha256",
}


def canonical_json(data: Any) -> str:
    """Serialize data deterministically for hashing and canonical JSON-LD export."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)


def compute_digest(data: Any) -> str:
    """Return SHA-256 hex digest of canonical JSON representation."""
    return hashlib.sha256(canonical_json(data).encode("utf-8")).hexdigest()


def to_jsonld(audit_payload: dict[str, Any], *, run_id: str | None = None) -> dict[str, Any]:
    """Wrap an audit result in a canonical JSON-LD document."""
    digest = compute_digest(audit_payload)
    doc_id = f"urn:house-of-cards:audit:{run_id or digest[:16]}"
    return {
        "@context": JSONLD_CONTEXT,
        "@id": doc_id,
        "@type": "TopologyAudit",
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "digestSha256": digest,
        "graph": audit_payload,
    }


class AuditEventStore:
    """Append-only SQLite WAL event store for topology audits and policy intents."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_db(self) -> None:
        with closing(self._connect()) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    topology_name TEXT NOT NULL,
                    payload_digest TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def record_event(
        self,
        event_type: str,
        topology_name: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        """Append an event to the SQLite WAL log and return its metadata."""
        created_at = datetime.now(timezone.utc).isoformat()
        payload_digest = compute_digest(payload)
        payload_json = json.dumps(payload, sort_keys=True, default=str)
        with closing(self._connect()) as conn:
            cur = conn.execute(
                """
                INSERT INTO audit_events (created_at, event_type, topology_name, payload_digest, payload_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (created_at, event_type, topology_name, payload_digest, payload_json),
            )
            conn.commit()
            row_id = cur.lastrowid
        return {
            "id": row_id,
            "created_at": created_at,
            "event_type": event_type,
            "topology_name": topology_name,
            "payload_digest": payload_digest,
        }

    def list_events(self, limit: int = 20) -> list[dict[str, Any]]:
        """Return recent audit events ordered newest first."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT id, created_at, event_type, topology_name, payload_digest, payload_json
                FROM audit_events
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            {
                "id": r[0],
                "created_at": r[1],
                "event_type": r[2],
                "topology_name": r[3],
                "payload_digest": r[4],
                "payload": json.loads(r[5]),
            }
            for r in rows
        ]

    def verify_integrity(self) -> dict[str, Any]:
        """Recompute SHA-256 digests for all stored events to detect tampering."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT id, payload_digest, payload_json FROM audit_events ORDER BY id ASC"
            ).fetchall()
        mismatches: list[int] = []
        for row_id, stored_digest, payload_json in rows:
            recomputed = compute_digest(json.loads(payload_json))
            if recomputed != stored_digest:
                mismatches.append(row_id)
        return {
            "total_events": len(rows),
            "verified": len(mismatches) == 0,
            "mismatched_ids": mismatches,
        }
