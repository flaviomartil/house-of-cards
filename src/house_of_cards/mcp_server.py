"""Stdio MCP 2026 JSON-RPC 2.0 server for House of Cards."""

from __future__ import annotations

import json
import sys
from typing import Any, TextIO

from . import __version__
from .engine import (
    audit_redundancy,
    get_demo_topology,
    load_topology_file,
    map_topology,
    parse_topology_text,
    rank_mitigations,
    run_full_dossier,
    simulate_collapse,
)
from .policy import PolicyGuard


MCP_PROTOCOL_VERSION = "2026-03-26"

TOOLS: list[dict[str, Any]] = [
    {
        "name": "cards_demo",
        "description": "Run the built-in 3-replica false-redundancy cluster dossier (map, cutsets, collapse, fortify).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "seed": {"type": "integer", "default": 42},
            },
        },
    },
    {
        "name": "cards_map",
        "description": "Parse a topology file or inline YAML/JSON and compute Kleene 3-valued load-bearing ranking.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Workspace-contained topology file path."},
                "topology_text": {"type": "string", "description": "Inline YAML/JSON topology text."},
                "seed": {"type": "integer", "default": 42},
            },
        },
    },
    {
        "name": "cards_cutsets",
        "description": "Compute exact bounded Minimal Cut Sets (MOCUS) and flag False Redundancy.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "topology_text": {"type": "string"},
                "max_order": {"type": "integer", "default": 4},
            },
        },
    },
    {
        "name": "cards_collapse",
        "description": "Simulate time-indexed cascade collapse from an initial shock set.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "topology_text": {"type": "string"},
                "shock_cards": {"type": "array", "items": {"type": "string"}},
            },
        },
    },
    {
        "name": "cards_fortify",
        "description": "Synthesize and rank structural mitigations by cut-set order improvement per cost.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "topology_text": {"type": "string"},
            },
        },
    },
]


def _resolve_graph(args: dict[str, Any], guard: PolicyGuard):
    if args.get("topology_text"):
        return parse_topology_text(str(args["topology_text"]), source_name="mcp://inline")
    if args.get("path"):
        safe_path = guard.contain_path(str(args["path"]))
        return load_topology_file(safe_path)
    return get_demo_topology()


def handle_jsonrpc_request(req: dict[str, Any], guard: PolicyGuard | None = None) -> dict[str, Any] | None:
    """Process one JSON-RPC 2.0 request and return response dict (or None for notifications)."""
    policy = guard or PolicyGuard()
    req_id = req.get("id")
    method = req.get("method", "")
    params = req.get("params") or {}

    if method == "notifications/initialized":
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "house-of-cards", "version": __version__},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        name = params.get("name", "")
        args = params.get("arguments") or {}
        try:
            graph = _resolve_graph(args, policy)
            if name == "cards_demo":
                data = run_full_dossier(graph, seed=int(args.get("seed", 42)))
            elif name == "cards_map":
                data = map_topology(graph, seed=int(args.get("seed", 42)))
            elif name == "cards_cutsets":
                data = audit_redundancy(graph, max_order=int(args.get("max_order", 4)))
            elif name == "cards_collapse":
                data = simulate_collapse(graph, shock_cards=args.get("shock_cards"))
            elif name == "cards_fortify":
                data = rank_mitigations(graph)
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Unknown tool: {name}"},
                }
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(data, indent=2, default=str)}],
                    "structuredContent": data,
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"Error: {exc}"}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def serve_stdio(stdin: TextIO | None = None, stdout: TextIO | None = None) -> int:
    """Run blocking line-delimited JSON-RPC 2.0 loop over stdio."""
    in_stream = stdin or sys.stdin
    out_stream = stdout or sys.stdout
    guard = PolicyGuard()

    for raw_line in in_stream:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as exc:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            out_stream.write(json.dumps(err) + "\n")
            out_stream.flush()
            continue

        resp = handle_jsonrpc_request(req, guard=guard)
        if resp is not None:
            out_stream.write(json.dumps(resp) + "\n")
            out_stream.flush()
    return 0
