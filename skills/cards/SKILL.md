---
name: cards
description: "House of Cards (`/cards`): Find the one card holding everything up. Parses YAML/JSON service topologies and Docker Compose manifests, computes Kleene 3-valued availability fixed points, finds exact Minimal Cut Sets via MOCUS, flags False Redundancy, replays cascade collapses, and ranks structural mitigations."
---

# House of Cards (`/cards`)

**Tagline:** *Find the one card holding everything up.*

## When to use

- Auditing a service topology, Docker Compose manifest, or quorum cluster for single points of failure.
- Checking whether a `k-of-n` redundant service actually survives `n - k` failures or collapses in 1 cut because of a shared cache, DB pool, auth issuer, or region.
- Replaying time-indexed cascade collapses and ranking mitigations by cut-set order gain per unit cost.

## Commands

- CLI: `cards demo`, `cards map -i topology.yaml`, `cards cutsets -i topology.yaml`, `cards collapse -i topology.yaml`, `cards fortify -i topology.yaml`, `cards export --format html -o dossier.html`, `cards mcp`.
- Slash command: `/cards` (runs the full neurosymbolic dossier or invokes the `cards_*` MCP tools).

## Workflow

1. **Load Bearing (`map`)**: Parse topology + `k-of-n` quorum gates + shared-substrate hyperedges and propagate Kleene 3-valued availability (`HEALTHY`, `FAILED`, `UNKNOWN`) to a monotone fixed point.
2. **Double Trouble & Redundancy Audit (`cutsets`)**: Compute exact bounded Minimal Cut Sets via MOCUS + prime-implicant subsumption and flag False Redundancy where nominal HA collapses in 1 cut.
3. **Collapse Replay (`collapse`)**: Simulate tick-by-tick cascade propagation from the worst joker card or a user-specified shock set.
4. **Fortify (`fortify`)**: Synthesize and rank structural mitigations by minimal cut-set order improvement per cost.
