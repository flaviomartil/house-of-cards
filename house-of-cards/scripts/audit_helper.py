"""Reusable helper script for quick topology auditing from skills."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def run_quick_audit(topology_path: str | None = None) -> dict:
    repo_root = Path(__file__).resolve().parents[2]
    src_dir = repo_root / "src"
    if str(src_dir) not in sys.path:
        sys.path.insert(0, str(src_dir))

    from house_of_cards.engine import get_demo_topology, load_topology_file, run_full_dossier

    graph = load_topology_file(topology_path) if topology_path else get_demo_topology()
    return run_full_dossier(graph)


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else None
    print(json.dumps(run_quick_audit(target), indent=2))
