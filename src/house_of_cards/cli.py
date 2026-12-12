"""Command-line interface for House of Cards (`cards`)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from . import __alias__, __tagline__, __version__
from .engine import (
    audit_redundancy,
    get_demo_topology,
    load_topology_file,
    map_topology,
    rank_mitigations,
    run_full_dossier,
    simulate_collapse,
)
from .mcp_server import serve_stdio
from .policy import ActionIntent, PolicyGuard
from .reports import render_output
from .storage import AuditEventStore, to_jsonld


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=__alias__,
        description=f"House of Cards ({__version__}) — {__tagline__}",
    )
    parser.add_argument("--version", action="version", version=f"house-of-cards {__version__}")
    parser.add_argument("--config", type=str, default=None, help="Optional JSON config file path.")
    parser.add_argument("--output", "-o", type=str, default=None, help="Write rendered output to file.")
    parser.add_argument(
        "--format",
        "-f",
        dest="fmt",
        choices=["text", "json", "jsonld", "markdown", "html"],
        default="text",
        help="Output format (default: text).",
    )
    parser.add_argument("--verbose", "-v", action="store_true", help="Enable verbose diagnostics.")
    parser.add_argument("--quiet", "-q", action="store_true", help="Suppress non-essential output.")
    parser.add_argument("--dry-run", action="store_true", help="Preview actions without mutating disk state.")
    parser.add_argument("--no-color", action="store_true", help="Disable ANSI terminal colors.")

    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    sub.add_parser("doctor", help="Run environment, engine, and policy self-checks.")

    p_demo = sub.add_parser("demo", help="Audit the built-in 3-replica false-redundancy cluster.")
    p_demo.add_argument("--seed", type=int, default=42, help="Deterministic PRNG seed.")

    for name, help_text in [
        ("inspect", "Inspect parsed nodes, quorum gates, and shared substrates."),
        ("map", "Compute Load Bearing index via Kleene 3-valued fixed-point propagation."),
        ("cutsets", "Compute exact bounded Minimal Cut Sets and flag False Redundancy."),
        ("fortify", "Rank structural mitigations by cut-set order improvement per cost."),
        ("export", "Export full audit dossier in the requested format."),
    ]:
        sp = sub.add_parser(name, help=help_text)
        sp.add_argument("--input", "-i", type=str, default=None, help="Topology YAML/JSON or Docker Compose path.")
        sp.add_argument("--seed", type=int, default=42, help="Deterministic seed.")
        if name == "cutsets":
            sp.add_argument("--max-order", type=int, default=4, help="Maximum cut-set order (default: 4).")

    p_col = sub.add_parser("collapse", help="Simulate time-indexed cascade collapse replay.")
    p_col.add_argument("--input", "-i", type=str, default=None, help="Topology YAML/JSON or Docker Compose path.")
    p_col.add_argument("--shock", action="append", default=None, help="Card to fail at t=0 (repeatable).")

    p_ver = sub.add_parser("verify", help="Verify SQLite WAL audit event store SHA-256 integrity.")
    p_ver.add_argument("--db", type=str, default=".house_of_cards/audit.sqlite", help="SQLite WAL store path.")

    sub.add_parser("mcp", help="Start stdio MCP 2026 JSON-RPC 2.0 server.")

    p_host = sub.add_parser("install-host", help="Print or write host MCP configuration.")
    p_host.add_argument("host", choices=["claude", "antigravity", "codex"], help="Target host platform.")
    p_host.add_argument("--apply", action="store_true", help="Write host snippet to local .house_of_cards/ directory.")

    return parser


def _load_graph(input_path: str | None, guard: PolicyGuard):
    if input_path:
        safe = guard.contain_path(input_path)
        return load_topology_file(safe)
    return get_demo_topology()


def _emit(
    text: str,
    *,
    output_path: str | None,
    dry_run: bool,
    quiet: bool,
    guard: PolicyGuard,
) -> None:
    if output_path:
        target = guard.contain_path(output_path, allow_outside_for_explicit_output=True)
        intent = ActionIntent.create(
            action="write_report",
            target_path=target,
            payload=text,
            dry_run=dry_run,
            approved_by_flag=True,
        )
        guard.authorize_mutation(intent, text)
        if dry_run:
            if not quiet:
                sys.stdout.write(f"[dry-run] Would write {len(text)} bytes to {target} (sha256={intent.payload_digest[:12]})\n")
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        if not quiet:
            sys.stdout.write(f"Wrote dossier to {target}\n")
        return

    if not quiet:
        sys.stdout.write(text)


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    if not args.command:
        parser.print_help()
        return 0

    guard = PolicyGuard(read_only=True)

    try:
        if args.config:
            cfg_path = guard.contain_path(args.config)
            _ = json.loads(cfg_path.read_text(encoding="utf-8"))

        if args.command == "mcp":
            return serve_stdio()

        if args.command == "doctor":
            demo = get_demo_topology()
            audit = audit_redundancy(demo)
            payload = {
                "topology": "doctor-self-check",
                "status": "OK",
                "version": __version__,
                "python": sys.version.split()[0],
                "demo_nodes": len(demo.nodes),
                "demo_min_cut_order": audit["min_cut_order"],
                "false_redundancies_caught": len(audit["false_redundancies"]),
                "policy_read_only_default": guard.read_only,
            }
            out = render_output(payload, fmt=args.fmt if args.fmt != "text" else "json", no_color=args.no_color)
            if args.fmt == "text":
                out = (
                    f"[HOUSE OF CARDS] Doctor Check: ALL SYSTEMS NOMINAL (v{__version__})\n"
                    f"  Python      : {payload['python']}\n"
                    f"  Demo Deck   : {payload['demo_nodes']} cards, min cut order={payload['demo_min_cut_order']}, "
                    f"false redundancies caught={payload['false_redundancies_caught']}\n"
                    f"  Policy      : read-only default = {payload['policy_read_only_default']}\n"
                )
            _emit(out, output_path=args.output, dry_run=args.dry_run, quiet=args.quiet, guard=guard)
            return 0

        if args.command == "verify":
            db_path = guard.contain_path(args.db)
            if not db_path.exists():
                payload = {"topology": "audit-store", "verified": True, "total_events": 0, "note": "No audit DB yet."}
            else:
                store = AuditEventStore(db_path)
                payload = {"topology": "audit-store", **store.verify_integrity()}
            out = json.dumps(payload, indent=2) + "\n" if args.fmt != "text" else (
                f"[HOUSE OF CARDS] Store Integrity: verified={payload['verified']} events={payload['total_events']}\n"
            )
            _emit(out, output_path=args.output, dry_run=args.dry_run, quiet=args.quiet, guard=guard)
            return 0

        if args.command == "install-host":
            snippet = {
                "mcpServers": {
                    "house-of-cards": {
                        "command": "python",
                        "args": ["-m", "house_of_cards.cli", "mcp"],
                    }
                }
            }
            host_payload = {
                "host": args.host,
                "config": snippet,
                "slash_command": "/cards",
            }
            text = json.dumps(host_payload, indent=2) + "\n"
            if args.apply and not args.dry_run:
                target = guard.contain_path(f".house_of_cards/host-{args.host}.json")
                intent = ActionIntent.create("install-host", target, text, dry_run=False, approved_by_flag=True)
                guard.authorize_mutation(intent, text)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")
                if not args.quiet:
                    sys.stdout.write(f"Wrote {args.host} MCP config snippet to {target}\n")
            else:
                _emit(text, output_path=args.output, dry_run=args.dry_run, quiet=args.quiet, guard=guard)
            return 0

        graph = _load_graph(getattr(args, "input", None), guard)
        seed = int(getattr(args, "seed", 42))

        if args.command in ("demo", "export"):
            payload = run_full_dossier(graph, seed=seed)
        elif args.command == "inspect":
            payload = {
                "topology": graph.name,
                "source": graph.source,
                "top_events": graph.top_events,
                "nodes": {nid: vars(n) for nid, n in sorted(graph.nodes.items())},
                "substrates": {sid: vars(s) for sid, s in sorted(graph.substrates.items())},
            }
        elif args.command == "map":
            payload = map_topology(graph, seed=seed)
        elif args.command == "cutsets":
            payload = audit_redundancy(graph, max_order=int(getattr(args, "max_order", 4)))
        elif args.command == "collapse":
            payload = simulate_collapse(graph, shock_cards=getattr(args, "shock", None))
        elif args.command == "fortify":
            payload = rank_mitigations(graph)
        else:
            parser.print_help()
            return 2

        if args.command == "inspect" and args.fmt == "text":
            rendered = (
                f"[HOUSE OF CARDS] Inspect :: {graph.name} ({len(graph.nodes)} nodes, {len(graph.substrates)} substrates)\n"
                f"  Top Events : {', '.join(graph.top_events)}\n"
                f"  Substrates : {', '.join(sorted(graph.substrates))}\n"
            )
        else:
            rendered = render_output(payload, fmt=args.fmt, no_color=args.no_color)

        _emit(rendered, output_path=args.output, dry_run=args.dry_run, quiet=args.quiet, guard=guard)
        return 0
    except Exception as exc:
        sys.stderr.write(f"[house-of-cards] error: {exc}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
