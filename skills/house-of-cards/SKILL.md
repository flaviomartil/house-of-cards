---
name: house-of-cards
description: "House of Cards (`/cards`): Find the one card holding everything up. Parses YAML/JSON service topologies and Docker Compose manifests, computes Kleene 3-valued availability fixed points, finds exact Minimal Cut Sets via MOCUS, flags False Redundancy, replays cascade collapses, and ranks structural mitigations."
---

# House of Cards (`/cards`)

**Tagline:** *Find the one card holding everything up.*

## Commands

- CLI: `cards demo`, `cards map -i topology.yaml`, `cards cutsets -i topology.yaml`, `cards collapse -i topology.yaml`, `cards fortify -i topology.yaml`, `cards export --format html -o dossier.html`, `cards mcp`.
- Slash command: `/cards`
