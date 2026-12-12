"""Neurosymbolic fault-tree, Kleene 3-valued propagation, MOCUS cut-set, and mitigation engine."""

from __future__ import annotations

import copy
import itertools
import json
import random
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class Availability(str, Enum):
    """Kleene 3-valued availability state."""

    HEALTHY = "HEALTHY"
    FAILED = "FAILED"
    UNKNOWN = "UNKNOWN"


def kleene_and(a: Availability, b: Availability) -> Availability:
    if a == Availability.FAILED or b == Availability.FAILED:
        return Availability.FAILED
    if a == Availability.HEALTHY and b == Availability.HEALTHY:
        return Availability.HEALTHY
    return Availability.UNKNOWN


def kleene_or(a: Availability, b: Availability) -> Availability:
    if a == Availability.HEALTHY or b == Availability.HEALTHY:
        return Availability.HEALTHY
    if a == Availability.FAILED and b == Availability.FAILED:
        return Availability.FAILED
    return Availability.UNKNOWN


def kleene_quorum(states: list[Availability], k: int) -> Availability:
    """Evaluate a k-of-n quorum gate under Kleene 3-valued logic."""
    n = len(states)
    if k <= 0:
        return Availability.HEALTHY
    if n < k:
        return Availability.FAILED
    healthy = sum(1 for s in states if s == Availability.HEALTHY)
    failed = sum(1 for s in states if s == Availability.FAILED)
    if healthy >= k:
        return Availability.HEALTHY
    if failed > n - k:
        return Availability.FAILED
    return Availability.UNKNOWN


@dataclass
class ServiceNode:
    """A service, gateway, quorum, or infrastructure component in the topology."""

    id: str
    kind: str = "service"
    replicas: int = 1
    quorum_k: int = 1
    quorum_members: list[str] = field(default_factory=list)
    depends_on: list[str] = field(default_factory=list)
    substrates: list[str] = field(default_factory=list)
    nominal_ha: bool = False
    critical: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class SubstrateEdge:
    """A shared-substrate hyperedge (shared DB pool, cache, auth issuer, region, secret)."""

    id: str
    kind: str = "substrate"
    members: list[str] = field(default_factory=list)
    capacity: int = 1
    description: str = ""


@dataclass
class TopologyGraph:
    """Typed dependency graph + k-of-n quorum gates + shared-substrate hyperedges."""

    name: str
    nodes: dict[str, ServiceNode] = field(default_factory=dict)
    substrates: dict[str, SubstrateEdge] = field(default_factory=dict)
    top_events: list[str] = field(default_factory=list)
    source: str = "inline"

    def clone(self) -> "TopologyGraph":
        return copy.deepcopy(self)


@dataclass(frozen=True)
class MinimalCutSet:
    """An exact minimal cut set of basic failure events."""

    cards: tuple[str, ...]
    order: int
    contains_substrate: bool
    blast_radius: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "cards": list(self.cards),
            "order": self.order,
            "contains_substrate": self.contains_substrate,
            "blast_radius": round(self.blast_radius, 4),
        }


@dataclass(frozen=True)
class FalseRedundancyFinding:
    """Flags a nominal k-of-n or multi-replica service undermined by a rank-1 cut."""

    service_id: str
    nominal_replicas: int
    nominal_quorum_k: int
    actual_cut_order: int
    joker_card: str
    explanation: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "service_id": self.service_id,
            "nominal_replicas": self.nominal_replicas,
            "nominal_quorum_k": self.nominal_quorum_k,
            "actual_cut_order": self.actual_cut_order,
            "joker_card": self.joker_card,
            "explanation": self.explanation,
        }


@dataclass(frozen=True)
class CollapseTick:
    """One time-indexed step in a cascade collapse replay."""

    tick: int
    newly_failed: tuple[str, ...]
    newly_unknown: tuple[str, ...]
    cumulative_failed_pct: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "tick": self.tick,
            "newly_failed": list(self.newly_failed),
            "newly_unknown": list(self.newly_unknown),
            "cumulative_failed_pct": round(self.cumulative_failed_pct, 2),
        }


@dataclass(frozen=True)
class MitigationOption:
    """A ranked structural mitigation to raise minimal cut-set order."""

    id: str
    action: str
    target: str
    description: str
    before_min_order: int
    after_min_order: int
    eliminated_rank1_cuts: int
    cost_points: int
    efficiency_score: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "action": self.action,
            "target": self.target,
            "description": self.description,
            "before_min_order": self.before_min_order,
            "after_min_order": self.after_min_order,
            "eliminated_rank1_cuts": self.eliminated_rank1_cuts,
            "cost_points": self.cost_points,
            "efficiency_score": round(self.efficiency_score, 3),
        }


def _strip_yaml_comment(line: str) -> str:
    in_single = False
    in_double = False
    for idx, ch in enumerate(line):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            return line[:idx]
    return line


def _parse_yaml_scalar(raw: str) -> Any:
    val = raw.strip()
    if not val:
        return ""
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        return val[1:-1]
    low = val.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low in ("null", "~"):
        return None
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        return [_parse_yaml_scalar(part) for part in inner.split(",")]
    try:
        return int(val)
    except ValueError:
        pass
    try:
        return float(val)
    except ValueError:
        pass
    return val


def parse_simple_yaml(text: str) -> dict[str, Any]:
    """Zero-dependency safe YAML subset parser for service topologies and Docker Compose."""
    raw_lines = []
    for line in text.splitlines():
        cleaned = _strip_yaml_comment(line).rstrip()
        if cleaned.strip():
            indent = len(cleaned) - len(cleaned.lstrip(" "))
            raw_lines.append((indent, cleaned.strip()))

    if not raw_lines:
        return {}

    def parse_block(idx: int, min_indent: int) -> tuple[Any, int]:
        if idx >= len(raw_lines):
            return {}, idx
        indent, content = raw_lines[idx]
        if content.startswith("- "):
            items: list[Any] = []
            while idx < len(raw_lines):
                cur_indent, cur_content = raw_lines[idx]
                if cur_indent < min_indent or not cur_content.startswith("- "):
                    break
                rest = cur_content[2:].strip()
                if ":" in rest and not rest.startswith(('"', "'")):
                    k, v = rest.split(":", 1)
                    obj: dict[str, Any] = {k.strip(): _parse_yaml_scalar(v) if v.strip() else {}}
                    idx += 1
                    if idx < len(raw_lines) and raw_lines[idx][0] > cur_indent:
                        sub, idx = parse_block(idx, raw_lines[idx][0])
                        if isinstance(sub, dict):
                            obj.update(sub)
                    items.append(obj)
                elif rest:
                    items.append(_parse_yaml_scalar(rest))
                    idx += 1
                else:
                    idx += 1
                    if idx < len(raw_lines) and raw_lines[idx][0] > cur_indent:
                        sub, idx = parse_block(idx, raw_lines[idx][0])
                        items.append(sub)
                    else:
                        items.append(None)
            return items, idx

        mapping: dict[str, Any] = {}
        while idx < len(raw_lines):
            cur_indent, cur_content = raw_lines[idx]
            if cur_indent < min_indent or cur_content.startswith("- "):
                break
            if ":" not in cur_content:
                idx += 1
                continue
            k, v = cur_content.split(":", 1)
            key = k.strip().strip('"').strip("'")
            val_str = v.strip()
            idx += 1
            if val_str:
                mapping[key] = _parse_yaml_scalar(val_str)
            else:
                if idx < len(raw_lines) and raw_lines[idx][0] > cur_indent:
                    sub, idx = parse_block(idx, raw_lines[idx][0])
                    mapping[key] = sub
                else:
                    mapping[key] = {}
        return mapping, idx

    parsed, _ = parse_block(0, raw_lines[0][0])
    return parsed if isinstance(parsed, dict) else {"root": parsed}


def _build_graph_from_dict(data: dict[str, Any], source_name: str = "inline") -> TopologyGraph:
    """Convert either native House-of-Cards dict or Docker Compose dict into TopologyGraph."""
    name = str(data.get("name") or Path(source_name).stem or "topology")
    graph = TopologyGraph(name=name, source=source_name)

    # Detect Docker Compose format
    services_raw = data.get("services")
    is_compose = isinstance(services_raw, dict) and "nodes" not in data

    if is_compose:
        for svc_id, svc_cfg in services_raw.items():
            cfg = svc_cfg if isinstance(svc_cfg, dict) else {}
            deps_raw = cfg.get("depends_on", [])
            if isinstance(deps_raw, dict):
                deps = list(deps_raw.keys())
            elif isinstance(deps_raw, list):
                deps = [str(d) for d in deps_raw]
            else:
                deps = []

            deploy = cfg.get("deploy", {}) if isinstance(cfg.get("deploy"), dict) else {}
            replicas = int(deploy.get("replicas", 1) or 1)
            substrates: list[str] = []

            for vol in cfg.get("volumes", []) or []:
                vol_name = str(vol).split(":")[0].strip()
                if vol_name:
                    sub_id = f"volume:{vol_name}"
                    substrates.append(sub_id)
                    edge = graph.substrates.setdefault(
                        sub_id, SubstrateEdge(id=sub_id, kind="volume", description=f"Shared volume {vol_name}")
                    )
                    if svc_id not in edge.members:
                        edge.members.append(svc_id)

            for net in cfg.get("networks", []) or []:
                net_id = f"network:{net}"
                substrates.append(net_id)
                edge = graph.substrates.setdefault(
                    net_id, SubstrateEdge(id=net_id, kind="network", description=f"Shared network {net}")
                )
                if svc_id not in edge.members:
                    edge.members.append(svc_id)

            if replicas > 1:
                member_ids = [f"{svc_id}-r{i+1}" for i in range(replicas)]
                quorum_k = max(1, (replicas // 2) + 1)
                graph.nodes[svc_id] = ServiceNode(
                    id=svc_id,
                    kind="quorum",
                    replicas=replicas,
                    quorum_k=quorum_k,
                    quorum_members=member_ids,
                    depends_on=deps,
                    substrates=substrates,
                    nominal_ha=True,
                    critical=(len(deps) == 0 or svc_id in ("api", "gateway", "web", "ingress")),
                )
                for mid in member_ids:
                    graph.nodes[mid] = ServiceNode(
                        id=mid,
                        kind="replica",
                        replicas=1,
                        quorum_k=1,
                        depends_on=deps,
                        substrates=list(substrates),
                    )
            else:
                graph.nodes[svc_id] = ServiceNode(
                    id=svc_id,
                    kind="service",
                    replicas=1,
                    quorum_k=1,
                    depends_on=deps,
                    substrates=substrates,
                    nominal_ha=False,
                    critical=(svc_id in ("api", "gateway", "web", "ingress")),
                )
    else:
        nodes_raw = data.get("nodes") or data.get("services") or []
        if isinstance(nodes_raw, dict):
            node_items = [{"id": k, **(v if isinstance(v, dict) else {})} for k, v in nodes_raw.items()]
        else:
            node_items = list(nodes_raw)

        for item in node_items:
            nid = str(item["id"])
            node = ServiceNode(
                id=nid,
                kind=str(item.get("kind", "service")),
                replicas=int(item.get("replicas", 1) or 1),
                quorum_k=int(item.get("quorum_k", 1) or 1),
                quorum_members=[str(x) for x in (item.get("quorum_members") or [])],
                depends_on=[str(x) for x in (item.get("depends_on") or [])],
                substrates=[str(x) for x in (item.get("substrates") or [])],
                nominal_ha=bool(item.get("nominal_ha", False)),
                critical=bool(item.get("critical", False)),
                metadata=dict(item.get("metadata") or {}),
            )
            graph.nodes[nid] = node
            for sub_id in node.substrates:
                kind = sub_id.split(":", 1)[0] if ":" in sub_id else "substrate"
                edge = graph.substrates.setdefault(
                    sub_id, SubstrateEdge(id=sub_id, kind=kind, description=f"Shared {kind} substrate {sub_id}")
                )
                if nid not in edge.members:
                    edge.members.append(nid)

        subs_raw = data.get("substrates") or data.get("shared_substrates") or []
        if isinstance(subs_raw, dict):
            sub_items = [{"id": k, **(v if isinstance(v, dict) else {})} for k, v in subs_raw.items()]
        else:
            sub_items = list(subs_raw)

        for sitem in sub_items:
            sid = str(sitem["id"])
            edge = graph.substrates.setdefault(
                sid,
                SubstrateEdge(
                    id=sid,
                    kind=str(sitem.get("kind", sid.split(":", 1)[0] if ":" in sid else "substrate")),
                    members=[str(m) for m in (sitem.get("members") or [])],
                    capacity=int(sitem.get("capacity", 1) or 1),
                    description=str(sitem.get("description", "")),
                ),
            )
            for m in edge.members:
                if m in graph.nodes and sid not in graph.nodes[m].substrates:
                    graph.nodes[m].substrates.append(sid)

    explicit_tops = [str(t) for t in (data.get("top_events") or []) if str(t) in graph.nodes]
    if explicit_tops:
        graph.top_events = explicit_tops
    else:
        critical_nodes = [nid for nid, n in graph.nodes.items() if n.critical]
        if critical_nodes:
            graph.top_events = critical_nodes
        elif graph.nodes:
            # Default to nodes with no incoming dependencies (roots)
            depended_on = {d for n in graph.nodes.values() for d in (n.depends_on + n.quorum_members)}
            roots = [nid for nid in graph.nodes if nid not in depended_on]
            graph.top_events = roots or [next(iter(graph.nodes))]
    return graph


def parse_topology_text(text: str, source_name: str = "inline") -> TopologyGraph:
    """Parse JSON or YAML topology text into a TopologyGraph without eval."""
    stripped = text.strip()
    if not stripped:
        raise ValueError("Topology input is empty.")
    if stripped.startswith("{"):
        data = json.loads(stripped)
    else:
        data = parse_simple_yaml(stripped)
    if not isinstance(data, dict):
        raise ValueError("Topology root must be a JSON/YAML object.")
    return _build_graph_from_dict(data, source_name=source_name)


def load_topology_file(path: str | Path) -> TopologyGraph:
    """Load and parse a topology file from disk."""
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    return parse_topology_text(text, source_name=str(p))


def get_demo_topology() -> TopologyGraph:
    """Return the built-in 3-replica false-redundancy demo cluster."""
    demo_dict = {
        "name": "token-mesh-ha-cluster",
        "top_events": ["api-gateway"],
        "nodes": [
            {
                "id": "api-gateway",
                "kind": "quorum",
                "replicas": 2,
                "quorum_k": 1,
                "quorum_members": ["api-gw-1", "api-gw-2"],
                "depends_on": ["auth-quorum", "billing-api"],
                "nominal_ha": True,
                "critical": True,
            },
            {
                "id": "api-gw-1",
                "kind": "replica",
                "substrates": ["region:us-east-1a"],
            },
            {
                "id": "api-gw-2",
                "kind": "replica",
                "substrates": ["region:us-east-1b"],
            },
            {
                "id": "auth-quorum",
                "kind": "quorum",
                "replicas": 3,
                "quorum_k": 2,
                "quorum_members": ["auth-worker-1", "auth-worker-2", "auth-worker-3"],
                "nominal_ha": True,
            },
            {
                "id": "auth-worker-1",
                "kind": "replica",
                "depends_on": ["session-store"],
                "substrates": ["cache:token-signing", "db:primary-pool", "region:us-east-1a"],
            },
            {
                "id": "auth-worker-2",
                "kind": "replica",
                "depends_on": ["session-store"],
                "substrates": ["cache:token-signing", "db:primary-pool", "region:us-east-1a"],
            },
            {
                "id": "auth-worker-3",
                "kind": "replica",
                "depends_on": ["session-store"],
                "substrates": ["cache:token-signing", "db:primary-pool", "region:us-east-1a"],
            },
            {
                "id": "session-store",
                "kind": "database",
                "replicas": 2,
                "quorum_k": 1,
                "quorum_members": ["pg-primary", "pg-standby"],
                "nominal_ha": True,
            },
            {
                "id": "pg-primary",
                "kind": "database",
                "substrates": ["db:primary-pool", "region:us-east-1a"],
            },
            {
                "id": "pg-standby",
                "kind": "database",
                "substrates": ["db:primary-pool", "region:us-east-1a"],
            },
            {
                "id": "billing-api",
                "kind": "service",
                "replicas": 2,
                "quorum_k": 1,
                "quorum_members": ["billing-1", "billing-2"],
                "nominal_ha": True,
            },
            {
                "id": "billing-1",
                "kind": "replica",
                "substrates": ["region:us-east-1a"],
            },
            {
                "id": "billing-2",
                "kind": "replica",
                "substrates": ["region:us-east-1b"],
            },
        ],
        "substrates": [
            {
                "id": "cache:token-signing",
                "kind": "cache",
                "description": "Single Redis token-signing cache shared by all 3 auth workers",
            },
            {
                "id": "db:primary-pool",
                "kind": "database",
                "description": "Shared PgBouncer connection pool saturation point",
            },
            {
                "id": "region:us-east-1a",
                "kind": "region",
                "description": "Single availability zone us-east-1a",
            },
            {
                "id": "region:us-east-1b",
                "kind": "region",
                "description": "Secondary availability zone us-east-1b",
            },
        ],
    }
    return _build_graph_from_dict(demo_dict, source_name="builtin://demo-cluster")


def propagate_kleene(
    graph: TopologyGraph,
    failed_cards: set[str] | list[str] | tuple[str, ...] = (),
    unknown_cards: set[str] | list[str] | tuple[str, ...] = (),
    max_steps: int = 64,
) -> dict[str, Any]:
    """Propagate Kleene 3-valued availability to a monotone fixed point across cyclic topologies."""
    failed_set = set(failed_cards)
    unknown_set = set(unknown_cards)

    # Initial states
    sub_states: dict[str, Availability] = {}
    for sid in graph.substrates:
        if sid in failed_set or f"substrate:{sid}" in failed_set:
            sub_states[sid] = Availability.FAILED
        elif sid in unknown_set or f"substrate:{sid}" in unknown_set:
            sub_states[sid] = Availability.UNKNOWN
        else:
            sub_states[sid] = Availability.HEALTHY

    node_states: dict[str, Availability] = {}
    for nid in graph.nodes:
        if nid in failed_set or f"node:{nid}" in failed_set:
            node_states[nid] = Availability.FAILED
        elif nid in unknown_set or f"node:{nid}" in unknown_set:
            node_states[nid] = Availability.UNKNOWN
        else:
            node_states[nid] = Availability.HEALTHY

    steps = 0
    for step in range(1, max_steps + 1):
        steps = step
        next_states: dict[str, Availability] = {}
        for nid, node in graph.nodes.items():
            if nid in failed_set or f"node:{nid}" in failed_set:
                next_states[nid] = Availability.FAILED
                continue
            if nid in unknown_set or f"node:{nid}" in unknown_set:
                next_states[nid] = Availability.UNKNOWN
                continue

            cur = Availability.HEALTHY
            for sid in node.substrates:
                cur = kleene_and(cur, sub_states.get(sid, Availability.HEALTHY))
            for dep in node.depends_on:
                cur = kleene_and(cur, node_states.get(dep, Availability.UNKNOWN))
            if node.quorum_members:
                q_states = [node_states.get(m, Availability.UNKNOWN) for m in node.quorum_members]
                cur = kleene_and(cur, kleene_quorum(q_states, node.quorum_k))
            next_states[nid] = cur

        if next_states == node_states:
            break
        node_states = next_states

    return {
        "converged_steps": steps,
        "node_states": {k: v.value for k, v in sorted(node_states.items())},
        "substrate_states": {k: v.value for k, v in sorted(sub_states.items())},
        "top_events_status": {t: node_states.get(t, Availability.UNKNOWN).value for t in graph.top_events},
    }


def _minimize_cut_sets(raw_sets: list[frozenset[str]], max_order: int, max_cuts: int) -> list[frozenset[str]]:
    """Exact subset-minimality subsumption (prime-implicant reduction)."""
    filtered = sorted({cs for cs in raw_sets if 0 < len(cs) <= max_order}, key=lambda s: (len(s), sorted(s)))
    minimal: list[frozenset[str]] = []
    for candidate in filtered:
        if any(m.issubset(candidate) for m in minimal):
            continue
        minimal.append(candidate)
        if len(minimal) >= max_cuts:
            break
    return minimal


def _mocus_node(
    graph: TopologyGraph,
    node_id: str,
    visiting: frozenset[str],
    max_order: int,
    max_cuts: int,
) -> list[frozenset[str]]:
    """Recursive MOCUS expansion for a single service node, breaking cycles safely."""
    if node_id in visiting or node_id not in graph.nodes:
        return []
    node = graph.nodes[node_id]
    next_visiting = visiting | {node_id}

    # OR-gate over: own basic event (if not a logical quorum gate), substrates, dependencies, and quorum failure gate
    cuts: list[frozenset[str]] = [] if node.quorum_members else [frozenset({f"node:{node_id}"})]
    for sid in node.substrates:
        cuts.append(frozenset({f"substrate:{sid}"}))

    for dep in node.depends_on:
        cuts.extend(_mocus_node(graph, dep, next_visiting, max_order, max_cuts))

    if node.quorum_members:
        n = len(node.quorum_members)
        k = node.quorum_k
        fail_threshold = max(1, n - k + 1)
        member_cuts = [
            _minimize_cut_sets(_mocus_node(graph, m, next_visiting, max_order, max_cuts), max_order, max_cuts)
            for m in node.quorum_members
        ]
        # Quorum fails if any `fail_threshold` members fail simultaneously (AND of their cut sets)
        for combo in itertools.combinations(range(n), fail_threshold):
            combo_products: list[frozenset[str]] = [frozenset()]
            for idx in combo:
                new_products: list[frozenset[str]] = []
                for prefix in combo_products:
                    for mc in member_cuts[idx]:
                        merged = prefix | mc
                        if len(merged) <= max_order:
                            new_products.append(merged)
                combo_products = _minimize_cut_sets(new_products, max_order, max_cuts)
                if not combo_products:
                    break
            cuts.extend(combo_products)

    return _minimize_cut_sets(cuts, max_order, max_cuts)


def compute_minimal_cut_sets(
    graph: TopologyGraph,
    target_node: str | None = None,
    max_order: int = 4,
    max_cuts: int = 128,
) -> list[MinimalCutSet]:
    """Compute exact bounded Minimal Cut Sets (MCS) via MOCUS and prime-implicant reduction."""
    targets = [target_node] if target_node else (graph.top_events or list(graph.nodes.keys())[:1])
    raw_cuts: list[frozenset[str]] = []
    for t in targets:
        if t in graph.nodes:
            raw_cuts.extend(_mocus_node(graph, t, frozenset(), max_order, max_cuts))

    minimal = _minimize_cut_sets(raw_cuts, max_order=max_order, max_cuts=max_cuts)
    total_nodes = max(1, len(graph.nodes))
    results: list[MinimalCutSet] = []
    for cs in minimal:
        prop = propagate_kleene(graph, failed_cards=cs)
        failed_count = sum(1 for v in prop["node_states"].values() if v == Availability.FAILED.value)
        blast = (failed_count / total_nodes) * 100.0
        results.append(
            MinimalCutSet(
                cards=tuple(sorted(cs)),
                order=len(cs),
                contains_substrate=any(c.startswith("substrate:") for c in cs),
                blast_radius=blast,
            )
        )
    results.sort(key=lambda c: (c.order, -c.blast_radius, c.cards))
    return results


def audit_redundancy(graph: TopologyGraph, max_order: int = 4) -> dict[str, Any]:
    """Audit topology for minimal cut sets and False Redundancy (rank-1 common-cause cuts)."""
    mcs = compute_minimal_cut_sets(graph, max_order=max_order)
    false_redundancies: list[FalseRedundancyFinding] = []

    for nid, node in sorted(graph.nodes.items()):
        if not (node.nominal_ha or node.replicas >= 2 or len(node.quorum_members) >= 2):
            continue
        node_cuts = compute_minimal_cut_sets(graph, target_node=nid, max_order=max_order)
        rank1 = [c for c in node_cuts if c.order == 1]
        for r1 in rank1:
            joker = r1.cards[0]
            if joker == f"node:{nid}":
                continue
            false_redundancies.append(
                FalseRedundancyFinding(
                    service_id=nid,
                    nominal_replicas=max(node.replicas, len(node.quorum_members)),
                    nominal_quorum_k=node.quorum_k,
                    actual_cut_order=1,
                    joker_card=joker,
                    explanation=(
                        f"Service '{nid}' claims {node.quorum_k}-of-{max(node.replicas, len(node.quorum_members))} "
                        f"redundancy, but collapses in 1 cut via '{joker}'."
                    ),
                )
            )

    min_order = min((c.order for c in mcs), default=0)
    return {
        "topology": graph.name,
        "node_count": len(graph.nodes),
        "substrate_count": len(graph.substrates),
        "top_events": list(graph.top_events),
        "min_cut_order": min_order,
        "rank1_cut_count": sum(1 for c in mcs if c.order == 1),
        "minimal_cut_sets": [c.to_dict() for c in mcs],
        "false_redundancies": [f.to_dict() for f in false_redundancies],
    }


def map_topology(graph: TopologyGraph, seed: int = 42) -> dict[str, Any]:
    """Compute Load Bearing index and baseline Kleene fixed-point map for the topology."""
    rng = random.Random(seed)
    baseline = propagate_kleene(graph)
    total_nodes = max(1, len(graph.nodes))

    load_bearing: list[dict[str, Any]] = []
    for sid in sorted(graph.substrates):
        res = propagate_kleene(graph, failed_cards=[f"substrate:{sid}"])
        failed_nodes = [k for k, v in res["node_states"].items() if v == Availability.FAILED.value]
        top_down = [t for t in graph.top_events if res["node_states"].get(t) == Availability.FAILED.value]
        load_bearing.append(
            {
                "card": f"substrate:{sid}",
                "kind": graph.substrates[sid].kind,
                "blast_pct": round((len(failed_nodes) / total_nodes) * 100.0, 2),
                "failed_nodes": len(failed_nodes),
                "top_events_down": top_down,
                "tie_break": round(rng.random(), 6),
            }
        )

    for nid in sorted(graph.nodes):
        res = propagate_kleene(graph, failed_cards=[f"node:{nid}"])
        failed_nodes = [k for k, v in res["node_states"].items() if v == Availability.FAILED.value]
        top_down = [t for t in graph.top_events if res["node_states"].get(t) == Availability.FAILED.value]
        load_bearing.append(
            {
                "card": f"node:{nid}",
                "kind": graph.nodes[nid].kind,
                "blast_pct": round((len(failed_nodes) / total_nodes) * 100.0, 2),
                "failed_nodes": len(failed_nodes),
                "top_events_down": top_down,
                "tie_break": round(rng.random(), 6),
            }
        )

    load_bearing.sort(key=lambda item: (-len(item["top_events_down"]), -item["blast_pct"], item["card"]))
    return {
        "topology": graph.name,
        "source": graph.source,
        "seed": seed,
        "node_count": len(graph.nodes),
        "substrate_count": len(graph.substrates),
        "top_events": list(graph.top_events),
        "baseline_fixed_point": baseline,
        "load_bearing_ranking": load_bearing,
    }


def simulate_collapse(
    graph: TopologyGraph,
    shock_cards: list[str] | tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Simulate time-indexed cascade propagation from an initial shock set."""
    if not shock_cards:
        mcs = compute_minimal_cut_sets(graph, max_order=2)
        if mcs:
            shock = list(mcs[0].cards)
        elif graph.substrates:
            shock = [f"substrate:{next(iter(graph.substrates))}"]
        else:
            shock = [f"node:{next(iter(graph.nodes))}"] if graph.nodes else []
    else:
        shock = list(shock_cards)

    failed_subs = {c.split(":", 1)[1] if c.startswith("substrate:") else c for c in shock if c.startswith("substrate:") or c in graph.substrates}
    node_states: dict[str, Availability] = {}
    for nid in graph.nodes:
        if nid in shock or f"node:{nid}" in shock:
            node_states[nid] = Availability.FAILED
        else:
            node_states[nid] = Availability.HEALTHY

    total_nodes = max(1, len(graph.nodes))
    ticks: list[CollapseTick] = []

    # Tick 0: initial shock + direct substrate hits
    t0_failed: list[str] = []
    for nid, node in graph.nodes.items():
        if node_states[nid] == Availability.FAILED:
            t0_failed.append(nid)
        elif any(sid in failed_subs for sid in node.substrates):
            node_states[nid] = Availability.FAILED
            t0_failed.append(nid)

    ticks.append(
        CollapseTick(
            tick=0,
            newly_failed=tuple(sorted(t0_failed)),
            newly_unknown=(),
            cumulative_failed_pct=(sum(1 for v in node_states.values() if v == Availability.FAILED) / total_nodes) * 100.0,
        )
    )

    # Subsequent cascade ticks
    for tick in range(1, 32):
        newly_failed: list[str] = []
        newly_unknown: list[str] = []
        next_states = dict(node_states)
        for nid, node in graph.nodes.items():
            if node_states[nid] == Availability.FAILED:
                continue
            cur = Availability.HEALTHY
            for sid in node.substrates:
                if sid in failed_subs:
                    cur = Availability.FAILED
            for dep in node.depends_on:
                cur = kleene_and(cur, node_states.get(dep, Availability.UNKNOWN))
            if node.quorum_members:
                q_states = [node_states.get(m, Availability.UNKNOWN) for m in node.quorum_members]
                cur = kleene_and(cur, kleene_quorum(q_states, node.quorum_k))
            if cur != node_states[nid]:
                next_states[nid] = cur
                if cur == Availability.FAILED:
                    newly_failed.append(nid)
                elif cur == Availability.UNKNOWN:
                    newly_unknown.append(nid)

        node_states = next_states
        if not newly_failed and not newly_unknown:
            break
        ticks.append(
            CollapseTick(
                tick=tick,
                newly_failed=tuple(sorted(newly_failed)),
                newly_unknown=tuple(sorted(newly_unknown)),
                cumulative_failed_pct=(sum(1 for v in node_states.values() if v == Availability.FAILED) / total_nodes) * 100.0,
            )
        )

    top_collapsed = [t for t in graph.top_events if node_states.get(t) == Availability.FAILED]
    return {
        "topology": graph.name,
        "initial_shock": shock,
        "ticks": [t.to_dict() for t in ticks],
        "time_to_collapse_ticks": len(ticks) - 1,
        "final_failed_pct": round((sum(1 for v in node_states.values() if v == Availability.FAILED) / total_nodes) * 100.0, 2),
        "top_events_collapsed": top_collapsed,
    }


def _apply_split_substrate(graph: TopologyGraph, substrate_id: str) -> TopologyGraph:
    """Split a shared substrate hyperedge into isolated per-member substrates."""
    mitigated = graph.clone()
    edge = mitigated.substrates.pop(substrate_id, None)
    if edge is None:
        return mitigated
    for idx, member_id in enumerate(edge.members):
        if member_id not in mitigated.nodes:
            continue
        node = mitigated.nodes[member_id]
        if substrate_id in node.substrates:
            node.substrates.remove(substrate_id)
        new_sub_id = f"{substrate_id}-shard-{idx + 1}"
        node.substrates.append(new_sub_id)
        mitigated.substrates[new_sub_id] = SubstrateEdge(
            id=new_sub_id,
            kind=edge.kind,
            members=[member_id],
            capacity=edge.capacity,
            description=f"Isolated shard {idx + 1} of {substrate_id}",
        )
    return mitigated


def _apply_add_replica(graph: TopologyGraph, node_id: str) -> TopologyGraph:
    """Convert a single-instance node into a 1-of-2 redundant quorum."""
    mitigated = graph.clone()
    if node_id not in mitigated.nodes:
        return mitigated
    orig = mitigated.nodes[node_id]
    r1 = f"{node_id}-a"
    r2 = f"{node_id}-b"
    mitigated.nodes[r1] = ServiceNode(
        id=r1,
        kind="replica",
        depends_on=list(orig.depends_on),
        substrates=[s if not s.startswith("region:") else f"{s}-az1" for s in orig.substrates],
    )
    mitigated.nodes[r2] = ServiceNode(
        id=r2,
        kind="replica",
        depends_on=list(orig.depends_on),
        substrates=[s if not s.startswith("region:") else f"{s}-az2" for s in orig.substrates],
    )
    for r in (r1, r2):
        for s in mitigated.nodes[r].substrates:
            if s not in mitigated.substrates:
                mitigated.substrates[s] = SubstrateEdge(id=s, kind=s.split(":", 1)[0], members=[r])
    orig.kind = "quorum"
    orig.replicas = 2
    orig.quorum_k = 1
    orig.quorum_members = [r1, r2]
    orig.depends_on = []
    orig.substrates = []
    orig.nominal_ha = True
    return mitigated


def rank_mitigations(graph: TopologyGraph) -> dict[str, Any]:
    """Synthesize and rank structural mitigations by cut-set order improvement per cost."""
    before_mcs = compute_minimal_cut_sets(graph, max_order=3)
    before_min_order = min((c.order for c in before_mcs), default=0)
    before_rank1 = sum(1 for c in before_mcs if c.order == 1)

    options: list[MitigationOption] = []
    seen_targets: set[str] = set()

    # Candidate 1: split each shared substrate that appears in rank-1 cuts
    for sid, edge in sorted(graph.substrates.items()):
        if len(edge.members) < 2:
            continue
        card_key = f"substrate:{sid}"
        if card_key in seen_targets:
            continue
        seen_targets.add(card_key)

        mitigated = _apply_split_substrate(graph, sid)
        after_mcs = compute_minimal_cut_sets(mitigated, max_order=3)
        after_min_order = min((c.order for c in after_mcs), default=0)
        after_rank1 = sum(1 for c in after_mcs if c.order == 1)
        eliminated = max(0, before_rank1 - after_rank1)
        order_gain = max(0, after_min_order - before_min_order)
        cost = 3 if edge.kind in ("cache", "network", "secret") else 5
        score = ((order_gain * 10.0) + (eliminated * 5.0) + 1.0) / float(cost)
        options.append(
            MitigationOption(
                id=f"split-{sid}",
                action="split-substrate",
                target=card_key,
                description=f"Shard/decouple shared substrate '{sid}' across {len(edge.members)} members.",
                before_min_order=before_min_order,
                after_min_order=after_min_order,
                eliminated_rank1_cuts=eliminated,
                cost_points=cost,
                efficiency_score=score,
            )
        )

    # Candidate 2: replicate single-point critical nodes in rank-1 cuts
    for cut in before_mcs:
        if cut.order != 1:
            continue
        card = cut.cards[0]
        if not card.startswith("node:") or card in seen_targets:
            continue
        seen_targets.add(card)
        nid = card.split(":", 1)[1]
        node = graph.nodes.get(nid)
        if node is None or node.quorum_members:
            continue
        mitigated = _apply_add_replica(graph, nid)
        after_mcs = compute_minimal_cut_sets(mitigated, max_order=3)
        after_min_order = min((c.order for c in after_mcs), default=0)
        after_rank1 = sum(1 for c in after_mcs if c.order == 1)
        eliminated = max(0, before_rank1 - after_rank1)
        order_gain = max(0, after_min_order - before_min_order)
        cost = 6
        score = ((order_gain * 10.0) + (eliminated * 5.0) + 1.0) / float(cost)
        options.append(
            MitigationOption(
                id=f"replicate-{nid}",
                action="add-replica",
                target=card,
                description=f"Add active-standby 1-of-2 quorum for single-instance node '{nid}'.",
                before_min_order=before_min_order,
                after_min_order=after_min_order,
                eliminated_rank1_cuts=eliminated,
                cost_points=cost,
                efficiency_score=score,
            )
        )

    # Candidate 3: combined fortification of all rank-1 shared substrates
    rank1_subs = [
        c.cards[0].split(":", 1)[1]
        for c in before_mcs
        if c.order == 1 and c.cards[0].startswith("substrate:")
    ]
    if len(rank1_subs) >= 2:
        combined = graph.clone()
        for sid in rank1_subs:
            combined = _apply_split_substrate(combined, sid)
        after_mcs = compute_minimal_cut_sets(combined, max_order=3)
        after_min_order = min((c.order for c in after_mcs), default=0)
        after_rank1 = sum(1 for c in after_mcs if c.order == 1)
        eliminated = max(0, before_rank1 - after_rank1)
        order_gain = max(0, after_min_order - before_min_order)
        cost = 3 * len(rank1_subs)
        score = ((order_gain * 12.0) + (eliminated * 5.0) + 2.0) / float(cost)
        options.append(
            MitigationOption(
                id="fortify-all-substrates",
                action="split-all-rank1-substrates",
                target=",".join(f"substrate:{s}" for s in rank1_subs),
                description=f"Decouple all {len(rank1_subs)} rank-1 shared substrates ({', '.join(rank1_subs)}).",
                before_min_order=before_min_order,
                after_min_order=after_min_order,
                eliminated_rank1_cuts=eliminated,
                cost_points=cost,
                efficiency_score=score,
            )
        )

    options.sort(key=lambda o: (-o.after_min_order, -o.efficiency_score, o.cost_points, o.id))
    return {
        "topology": graph.name,
        "before_min_cut_order": before_min_order,
        "before_rank1_cuts": before_rank1,
        "mitigations": [o.to_dict() for o in options],
    }


def run_full_dossier(graph: TopologyGraph, seed: int = 42) -> dict[str, Any]:
    """Run all 4 neurosymbolic stages (map, cutsets, collapse, fortify) into one dossier."""
    mapping = map_topology(graph, seed=seed)
    audit = audit_redundancy(graph)
    collapse = simulate_collapse(graph)
    fortify = rank_mitigations(graph)
    return {
        "topology": graph.name,
        "source": graph.source,
        "map": mapping,
        "cutsets": audit,
        "collapse": collapse,
        "fortify": fortify,
    }
