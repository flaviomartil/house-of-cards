"""Unit tests for policy containment, SQLite WAL storage, JSON-LD, and MCP 2026 server."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from house_of_cards.mcp_server import handle_jsonrpc_request
from house_of_cards.policy import ActionIntent, PolicyGuard, PolicyViolationError
from house_of_cards.storage import AuditEventStore, to_jsonld


class TestPolicyStorageMcp(unittest.TestCase):
    def test_policy_path_containment_and_digest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            guard = PolicyGuard(workspace_root=tmp, read_only=True)
            inside = guard.contain_path("subdir/file.yaml")
            self.assertTrue(str(inside).startswith(str(Path(tmp).resolve())))
            with self.assertRaises(PolicyViolationError):
                guard.contain_path("../../etc/passwd")

            intent = ActionIntent.create("write", inside, {"a": 1}, dry_run=False, approved_by_flag=False)
            with self.assertRaises(PolicyViolationError):
                guard.authorize_mutation(intent, {"a": 1})

            approved = ActionIntent.create("write", inside, {"a": 1}, dry_run=False, approved_by_flag=True)
            guard.authorize_mutation(approved, {"a": 1})
            with self.assertRaises(PolicyViolationError):
                guard.authorize_mutation(approved, {"a": 2})

    def test_sqlite_wal_store_and_jsonld(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "audit.sqlite"
            store = AuditEventStore(db_path)
            payload = {"min_cut_order": 1, "cards": ["substrate:cache:token-signing"]}
            meta = store.record_event("cutsets", "demo", payload)
            self.assertEqual(meta["id"], 1)
            events = store.list_events()
            self.assertEqual(len(events), 1)
            integrity = store.verify_integrity()
            self.assertTrue(integrity["verified"])
            self.assertEqual(integrity["total_events"], 1)

            doc = to_jsonld(payload)
            self.assertEqual(doc["@type"], "TopologyAudit")
            self.assertIn("@context", doc)
            self.assertIn("digestSha256", doc)

    def test_mcp_jsonrpc_lifecycle(self) -> None:
        init_resp = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertIsNotNone(init_resp)
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], "house-of-cards")

        list_resp = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tool_names = {t["name"] for t in list_resp["result"]["tools"]}
        self.assertIn("cards_demo", tool_names)
        self.assertIn("cards_cutsets", tool_names)

        call_resp = handle_jsonrpc_request(
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "cards_cutsets", "arguments": {}}}
        )
        self.assertFalse(call_resp["result"]["isError"])
        self.assertEqual(call_resp["result"]["structuredContent"]["min_cut_order"], 1)


if __name__ == "__main__":
    unittest.main()
