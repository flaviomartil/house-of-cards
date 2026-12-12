"""Unit tests for the House of Cards neurosymbolic engine."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from house_of_cards.engine import (
    Availability,
    audit_redundancy,
    compute_minimal_cut_sets,
    get_demo_topology,
    kleene_and,
    kleene_or,
    kleene_quorum,
    map_topology,
    parse_topology_text,
    propagate_kleene,
    rank_mitigations,
    simulate_collapse,
)


class TestKleeneAndEngine(unittest.TestCase):
    def test_kleene_three_valued_operators(self) -> None:
        self.assertEqual(kleene_and(Availability.HEALTHY, Availability.UNKNOWN), Availability.UNKNOWN)
        self.assertEqual(kleene_and(Availability.FAILED, Availability.UNKNOWN), Availability.FAILED)
        self.assertEqual(kleene_or(Availability.HEALTHY, Availability.UNKNOWN), Availability.HEALTHY)
        self.assertEqual(
            kleene_quorum([Availability.HEALTHY, Availability.HEALTHY, Availability.FAILED], 2),
            Availability.HEALTHY,
        )
        self.assertEqual(
            kleene_quorum([Availability.HEALTHY, Availability.FAILED, Availability.FAILED], 2),
            Availability.FAILED,
        )
        self.assertEqual(
            kleene_quorum([Availability.HEALTHY, Availability.UNKNOWN, Availability.FAILED], 2),
            Availability.UNKNOWN,
        )

    def test_cyclic_topology_monotone_convergence(self) -> None:
        yaml_text = """
name: cyclic-pair
top_events: [svc-a]
nodes:
  - id: svc-a
    depends_on: [svc-b]
    critical: true
  - id: svc-b
    depends_on: [svc-a]
"""
        graph = parse_topology_text(yaml_text)
        res_ok = propagate_kleene(graph)
        self.assertEqual(res_ok["top_events_status"]["svc-a"], "HEALTHY")

        res_fail = propagate_kleene(graph, failed_cards=["node:svc-b"])
        self.assertEqual(res_fail["node_states"]["svc-a"], "FAILED")
        self.assertLessEqual(res_fail["converged_steps"], 4)

    def test_docker_compose_parsing_with_shared_volume(self) -> None:
        compose = """
services:
  gateway:
    depends_on:
      - worker
    networks:
      - edge
  worker:
    deploy:
      replicas: 3
    volumes:
      - shared_tokens:/var/tokens
    networks:
      - edge
"""
        graph = parse_topology_text(compose, source_name="docker-compose.yml")
        self.assertIn("worker", graph.nodes)
        self.assertEqual(graph.nodes["worker"].replicas, 3)
        self.assertEqual(graph.nodes["worker"].quorum_k, 2)
        audit = audit_redundancy(graph)
        self.assertEqual(audit["min_cut_order"], 1)
        self.assertTrue(any("volume:shared_tokens" in f["joker_card"] or "network:edge" in f["joker_card"] for f in audit["false_redundancies"]))

    def test_demo_false_redundancy_and_fortify(self) -> None:
        demo = get_demo_topology()
        mapping = map_topology(demo, seed=42)
        self.assertGreaterEqual(mapping["node_count"], 10)

        audit = audit_redundancy(demo)
        self.assertEqual(audit["min_cut_order"], 1)
        self.assertGreaterEqual(len(audit["false_redundancies"]), 1)
        joker_cards = {f["joker_card"] for f in audit["false_redundancies"]}
        self.assertIn("substrate:cache:token-signing", joker_cards)

        mcs = compute_minimal_cut_sets(demo)
        self.assertTrue(any(c.order == 1 and "substrate:cache:token-signing" in c.cards for c in mcs))

        collapse = simulate_collapse(demo, shock_cards=["substrate:cache:token-signing"])
        self.assertIn("api-gateway", collapse["top_events_collapsed"])
        self.assertGreater(collapse["final_failed_pct"], 30.0)

        fortify = rank_mitigations(demo)
        self.assertGreaterEqual(len(fortify["mitigations"]), 2)
        best = fortify["mitigations"][0]
        self.assertGreater(best["after_min_order"], best["before_min_order"])


if __name__ == "__main__":
    unittest.main()
