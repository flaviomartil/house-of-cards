# Worked Examples

## Example 1: Three-Replica False Redundancy

Input: `assets/sample_cluster.yaml` (`token-mesh-ha-cluster`)

- `auth-quorum` claims `2-of-3` redundancy across `auth-worker-1`, `auth-worker-2`, `auth-worker-3`.
- All three workers share `substrate:cache:token-signing` and `substrate:db:primary-pool`.
- `cards cutsets` reports:
  - `min_cut_order: 1`
  - `FalseRedundancy`: `Service 'auth-quorum' claims 2-of-3 redundancy, but collapses in 1 cut via 'substrate:cache:token-signing'.`
- `cards fortify` ranks `split-substrate` on `cache:token-signing` and `db:primary-pool`, lifting `min_cut_order` from `1` to `2` once all rank-1 shared substrates are decoupled.

## Example 2: JSON-LD Export

```bash
cards demo --format jsonld -o dossier.jsonld
```

Produces a canonical JSON-LD document with `@context`, `@type: TopologyAudit`, `digestSha256`, and deterministic `graph`.
