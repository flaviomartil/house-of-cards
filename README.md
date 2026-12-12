<p align="center">
  <img src="assets/logo.png" alt="House of Cards mascot" width="220">
</p>

<h1 align="center">House of Cards</h1>

<p align="center"><em>Find the one card holding everything up.</em></p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="MIT License"></a>
  <a href="https://github.com/himanshu5trpth/house-of-cards/releases"><img src="https://img.shields.io/badge/release-v1.0.0-brightgreen.svg" alt="Release v1.0.0"></a>
  <a href="plugin.json"><img src="https://img.shields.io/badge/platforms-Claude%20%7C%20Antigravity%20%7C%20Codex%20%7C%20CLI-purple.svg" alt="Platforms"></a>
  <a href=".github/workflows/ci.yml"><img src="https://github.com/himanshu5trpth/house-of-cards/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
</p>

**House of Cards** (`cards` / `/cards`) is a zero-dependency neurosymbolic fault-tree and redundancy auditor for service topologies and Docker Compose manifests. It parses service graphs, `k-of-n` quorum gates, and shared-substrate hyperedges (shared databases, token caches, auth issuers, regions, and secret mounts), then finds exact minimal cut sets and exposes **False Redundancy** before a single joker card brings the whole stack down.

## Why it matters and who benefits

Modern microservices often look resilient on paper: three auth workers behind a `2-of-3` quorum, two database nodes, and an API gateway. Yet one shared Redis token-signing cache or one shared PgBouncer pool quietly turns a `2-of-3` cluster into a single point of failure.

- **Platform and SRE teams** spot rank-1 common-cause substrates in Docker Compose and service manifests before production outages.
- **Backend engineers** verify whether adding replicas actually raises the minimal cut-set order or just adds more cards on top of the same joker.
- **Reliability researchers and students** get deterministic Kleene 3-valued fixed-point propagation, MOCUS minimal cut sets, time-indexed collapse replays, and canonical JSON-LD exports with zero external dependencies.

## How it works

![House of Cards Quick Overview](assets/overview.png)

## See it run

![House of Cards terminal and HTML Dossier walkthrough](assets/demo.gif)

Full terminal transcript: [assets/demo-transcript.txt](assets/demo-transcript.txt)

## Platform packages

| Platform | Entry Point | Discovery Manifest |
|---|---|---|
| Claude | `/cards` | `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json` |
| Antigravity | `/cards` | `.agents/plugins/marketplace.json`, `plugin.json` |
| ChatGPT / Codex | `cards` / MCP | `plugin.json`, `skills/cards/SKILL.md` |
| Local CLI / Python | `cards` (`cards.cmd`) | `pyproject.toml`, `src/house_of_cards/cli.py` |

## Install

### Claude

```bash
claude plugin marketplace add https://github.com/himanshu5trpth/house-of-cards
claude plugin install house-of-cards
```

### Antigravity

```bash
git clone https://github.com/himanshu5trpth/house-of-cards.git
# Point Antigravity to the cloned directory or .agents/plugins/marketplace.json
```

### ChatGPT / Codex

```bash
git clone https://github.com/himanshu5trpth/house-of-cards.git
cd house-of-cards
python -m pip install -e .
cards mcp
```

### Local pip install

```bash
pip install git+https://github.com/himanshu5trpth/house-of-cards.git
```

### Direct ZIP download

Download the repository ZIP from GitHub, extract it, and run `./cards --help` (Linux/macOS) or `cards.cmd --help` (Windows).

## Quick start

```bash
# 1. Verify environment and policy defaults
cards --no-color doctor

# 2. Run the built-in 3-replica false-redundancy cluster audit
cards demo

# 3. Audit your own Docker Compose or YAML topology
cards cutsets -i assets/sample_cluster.yaml

# 4. Generate an interactive dark-mode Fault-Tree & Blast-Radius Dossier
cards demo --format html -o dossier.html
```

## Detailed workflow

![House of Cards Full Component Architecture](assets/architecture.png)

1. **Load Bearing (`map`)**: Parses YAML/JSON service topologies and Docker Compose manifests into typed dependency graphs, `k-of-n` quorum gates, and shared-substrate hyperedges. Propagates Kleene 3-valued availability (`HEALTHY`, `FAILED`, `UNKNOWN`) to a monotone fixed point even across cyclic topologies.
2. **Double Trouble & Redundancy Audit (`cutsets`)**: Runs MOCUS expansion with cycle-breaking and exact subset-minimality prime-implicant reduction to compute bounded Minimal Cut Sets (MCS). Flags **False Redundancy** whenever a nominal `k-of-n` quorum collapses in 1 cut due to a shared substrate.
3. **Collapse Replay (`collapse`)**: Simulates tick-by-tick cascade propagation from a shock set (or the worst rank-1 joker card) and reports time-to-collapse and blast radius.
4. **Fortify (`fortify`)**: Synthesizes structural mitigations (substrate sharding, active-standby replication, multi-region decoupling), re-evaluates MOCUS, and ranks options by minimal cut-set order gain per unit cost.

## Commands and options

Global flags: `--help`, `--version`, `--config`, `--output` (`-o`), `--format` (`-f` `{text,json,jsonld,markdown,html}`), `--verbose` (`-v`), `--quiet` (`-q`), `--dry-run`, `--no-color`.

| Subcommand | Purpose |
|---|---|
| `doctor` | Environment, engine, and read-only policy self-check |
| `demo` | Run full 4-stage audit on the built-in 3-replica cluster |
| `inspect` | Inspect parsed nodes, quorums, and shared substrates |
| `map` | Compute Kleene 3-valued load-bearing ranking |
| `cutsets` | Compute Minimal Cut Sets (MOCUS) and False Redundancy flags |
| `collapse` | Replay time-indexed cascade collapse (`--shock`) |
| `fortify` | Rank structural mitigations by cut-set order gain per cost |
| `verify` | Verify SQLite WAL audit log SHA-256 integrity |
| `export` | Export full dossier to HTML, JSON-LD, JSON, or Markdown |
| `mcp` | Start stdio MCP 2026 JSON-RPC 2.0 server |
| `install-host` | Emit MCP config for `claude`, `antigravity`, or `codex` |

## Testing

```bash
python -m unittest discover -s tests -v
```

## License

MIT License (c) 2026 Himanshu Tripathi. See [LICENSE](LICENSE).
