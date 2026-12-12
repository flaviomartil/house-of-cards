"""Terminal, JSON, JSON-LD, Markdown, and Dark-Mode Interactive HTML Dossier formatters."""

from __future__ import annotations

import html
import json
from typing import Any

from .storage import to_jsonld


class _Colors:
    def __init__(self, enabled: bool) -> None:
        self.reset = "\033[0m" if enabled else ""
        self.bold = "\033[1m" if enabled else ""
        self.dim = "\033[2m" if enabled else ""
        self.red = "\033[91m" if enabled else ""
        self.amber = "\033[93m" if enabled else ""
        self.green = "\033[92m" if enabled else ""
        self.cyan = "\033[96m" if enabled else ""


def format_text(payload: dict[str, Any], *, no_color: bool = False) -> str:
    """Render a witty, readable terminal report."""
    c = _Colors(enabled=not no_color)
    lines: list[str] = []
    topo = payload.get("topology", "unknown-deck")
    lines.append(f"{c.bold}{c.cyan}[HOUSE OF CARDS]{c.reset} Fault-Tree & Blast-Radius Audit :: {c.bold}{topo}{c.reset}")
    lines.append(f"{c.dim}Tagline: Find the one card holding everything up.{c.reset}")
    lines.append("")

    # Map section
    if "map" in payload or "load_bearing_ranking" in payload:
        m = payload.get("map", payload)
        lines.append(f"{c.bold}1. Load-Bearing Cards (Kleene 3-Valued Fixed Point){c.reset}")
        lines.append(f"   Nodes: {m.get('node_count', 0)} | Substrates: {m.get('substrate_count', 0)} | Top Events: {', '.join(m.get('top_events', []))}")
        for item in (m.get("load_bearing_ranking") or [])[:6]:
            blast = item.get("blast_pct", 0.0)
            col = c.red if blast >= 50 else (c.amber if blast >= 25 else c.green)
            lines.append(
                f"   - {col}{item['card']:<28}{c.reset} blast={blast:>5.1f}%  top_down={item.get('top_events_down', [])}"
            )
        lines.append("")

    # Cutsets & False Redundancy
    if "cutsets" in payload or "minimal_cut_sets" in payload:
        cs = payload.get("cutsets", payload)
        min_ord = cs.get("min_cut_order", 0)
        r1 = cs.get("rank1_cut_count", 0)
        verdict_col = c.red if min_ord <= 1 else c.green
        verdict_msg = "JOKER ALERT: 1-card collapse!" if min_ord <= 1 else f"Resilient to single cuts (min order={min_ord})"
        lines.append(f"{c.bold}2. Minimal Cut Sets (MOCUS Prime Implicants){c.reset}")
        lines.append(f"   Min Cut Order: {verdict_col}{min_ord}{c.reset} | Rank-1 Cuts: {r1} -> {verdict_col}{verdict_msg}{c.reset}")
        for cut in (cs.get("minimal_cut_sets") or [])[:8]:
            cards = " & ".join(cut["cards"])
            lines.append(f"   - [order {cut['order']}] {cards:<42} blast={cut['blast_radius']:.1f}%")
        fr_list = cs.get("false_redundancies") or []
        if fr_list:
            lines.append(f"\n   {c.amber}False Redundancy Flags ({len(fr_list)}):{c.reset}")
            for fr in fr_list:
                lines.append(f"   ! {fr['explanation']}")
        lines.append("")

    # Collapse Replay
    if "collapse" in payload or "ticks" in payload:
        col_data = payload.get("collapse", payload)
        lines.append(f"{c.bold}3. Collapse Replay (Shock: {', '.join(col_data.get('initial_shock', []))}){c.reset}")
        for t in col_data.get("ticks") or []:
            lines.append(
                f"   t={t['tick']:<2} failed={t['newly_failed']}  cumulative={t['cumulative_failed_pct']:.1f}%"
            )
        lines.append(f"   Top Events Collapsed: {c.red}{col_data.get('top_events_collapsed', [])}{c.reset}")
        lines.append("")

    # Fortify
    if "fortify" in payload or "mitigations" in payload:
        fort = payload.get("fortify", payload)
        lines.append(f"{c.bold}4. Fortify (Ranked Structural Mitigations){c.reset}")
        for idx, opt in enumerate((fort.get("mitigations") or [])[:5], start=1):
            lines.append(
                f"   #{idx} [{opt['action']}] {opt['target']} | order {opt['before_min_order']}->{opt['after_min_order']} "
                f"| cost={opt['cost_points']} | score={opt['efficiency_score']:.2f}"
            )
            lines.append(f"       {c.dim}{opt['description']}{c.reset}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def format_markdown(payload: dict[str, Any]) -> str:
    """Render audit results as clean Markdown."""
    topo = payload.get("topology", "topology")
    lines = [f"# House of Cards Audit: `{topo}`", ""]
    cs = payload.get("cutsets", payload if "minimal_cut_sets" in payload else {})
    if cs:
        lines.append(f"- **Minimum Cut-Set Order:** `{cs.get('min_cut_order', 'n/a')}`")
        lines.append(f"- **Rank-1 Cuts:** `{cs.get('rank1_cut_count', 0)}`")
        lines.append("")
        lines.append("## Minimal Cut Sets")
        lines.append("| Order | Cards | Blast Radius |")
        lines.append("|---:|---|---:|")
        for c in (cs.get("minimal_cut_sets") or [])[:15]:
            lines.append(f"| {c['order']} | `{' & '.join(c['cards'])}` | {c['blast_radius']:.1f}% |")
        lines.append("")
        if cs.get("false_redundancies"):
            lines.append("## False Redundancy Findings")
            for fr in cs["false_redundancies"]:
                lines.append(f"- **{fr['service_id']}**: {fr['explanation']}")
            lines.append("")

    fort = payload.get("fortify", payload if "mitigations" in payload else {})
    if fort and fort.get("mitigations"):
        lines.append("## Ranked Mitigations")
        lines.append("| Rank | Action | Target | Order Gain | Cost | Score |")
        lines.append("|---:|---|---|---|---:|---:|")
        for i, m in enumerate(fort["mitigations"][:8], start=1):
            lines.append(
                f"| {i} | `{m['action']}` | `{m['target']}` | {m['before_min_order']} -> {m['after_min_order']} | {m['cost_points']} | {m['efficiency_score']:.2f} |"
            )
        lines.append("")
    return "\n".join(lines)


def format_html_dossier(payload: dict[str, Any]) -> str:
    """Render a dark-mode interactive HTML Fault-Tree & Blast-Radius Dossier."""
    topo = html.escape(str(payload.get("topology", "topology")))
    cs = payload.get("cutsets", payload if "minimal_cut_sets" in payload else {})
    col = payload.get("collapse", payload if "ticks" in payload else {})
    fort = payload.get("fortify", payload if "mitigations" in payload else {})
    m = payload.get("map", payload if "load_bearing_ranking" in payload else {})

    min_order = cs.get("min_cut_order", m.get("node_count", 0))
    rank1_count = cs.get("rank1_cut_count", 0)
    false_reds = cs.get("false_redundancies") or []
    cuts = cs.get("minimal_cut_sets") or []
    ticks = col.get("ticks") or []
    mitigations = fort.get("mitigations") or []
    load_cards = (m.get("load_bearing_ranking") or [])[:10]

    data_json = json.dumps(
        {
            "cuts": cuts,
            "ticks": ticks,
            "mitigations": mitigations,
            "false_redundancies": false_reds,
            "load_bearing": load_cards,
        },
        default=str,
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>House of Cards :: {topo} Fault-Tree & Blast-Radius Dossier</title>
<style>
  :root {{
    --bg: #0b0d12;
    --panel: #141822;
    --panel-alt: #1b2130;
    --border: #2a3245;
    --text: #e6ebf5;
    --muted: #93a0b8;
    --crimson: #ef4444;
    --amber: #f59e0b;
    --emerald: #10b981;
    --cyan: #38bdf8;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
    background: radial-gradient(circle at top right, #1b1322 0%, var(--bg) 55%);
    color: var(--text);
    line-height: 1.5;
    padding: 28px;
  }}
  .wrap {{ max-width: 1180px; margin: 0 auto; }}
  header {{
    display: flex; justify-content: space-between; align-items: flex-end;
    border-bottom: 1px solid var(--border); padding-bottom: 18px; margin-bottom: 24px;
  }}
  h1 {{ margin: 0; font-size: 1.75rem; letter-spacing: -0.02em; }}
  .tagline {{ color: var(--amber); font-style: italic; font-size: 0.95rem; margin-top: 4px; }}
  .badge {{
    display: inline-block; padding: 4px 10px; border-radius: 999px;
    font-size: 0.78rem; font-weight: 600; background: var(--panel-alt); border: 1px solid var(--border);
  }}
  .badge.danger {{ color: var(--crimson); border-color: rgba(239,68,68,0.45); }}
  .badge.ok {{ color: var(--emerald); border-color: rgba(16,185,129,0.45); }}
  .kpis {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
    gap: 14px; margin-bottom: 24px;
  }}
  .kpi {{
    background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 16px;
  }}
  .kpi-label {{ color: var(--muted); font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.05em; }}
  .kpi-val {{ font-size: 1.8rem; font-weight: 700; margin-top: 6px; }}
  .grid {{ display: grid; grid-template-columns: 1.1fr 0.9fr; gap: 20px; margin-bottom: 20px; }}
  @media (max-width: 900px) {{ .grid {{ grid-template-columns: 1fr; }} }}
  .card {{
    background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 18px;
  }}
  .card h2 {{ margin: 0 0 12px 0; font-size: 1.08rem; color: var(--cyan); }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.88rem; }}
  th, td {{ text-align: left; padding: 9px 8px; border-bottom: 1px solid var(--border); }}
  th {{ color: var(--muted); font-weight: 600; font-size: 0.78rem; text-transform: uppercase; }}
  code {{
    background: var(--panel-alt); padding: 2px 6px; border-radius: 5px; font-size: 0.84rem;
    color: #f8fafc;
  }}
  .bar-bg {{ background: var(--panel-alt); height: 8px; border-radius: 999px; overflow: hidden; }}
  .bar-fill {{ height: 100%; background: linear-gradient(90deg, var(--amber), var(--crimson)); }}
  .alert {{
    background: rgba(245,158,11,0.09); border-left: 3px solid var(--amber);
    padding: 10px 12px; border-radius: 6px; margin-bottom: 10px; font-size: 0.9rem;
  }}
  .controls {{ display: flex; gap: 10px; margin-bottom: 12px; align-items: center; }}
  input, select {{
    background: var(--panel-alt); color: var(--text); border: 1px solid var(--border);
    border-radius: 8px; padding: 6px 10px; font-size: 0.85rem;
  }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>House of Cards :: {topo}</h1>
      <div class="tagline">Fault-Tree &amp; Blast-Radius Dossier — Find the one card holding everything up.</div>
    </div>
    <div>
      <span class="badge {'danger' if min_order <= 1 else 'ok'}">
        {'RANK-1 JOKER DETECTED' if min_order <= 1 else f'MIN CUT ORDER: {min_order}'}
      </span>
    </div>
  </header>

  <section class="kpis">
    <div class="kpi"><div class="kpi-label">Min Cut-Set Order</div><div class="kpi-val" style="color:{'var(--crimson)' if min_order <= 1 else 'var(--emerald)'}">{min_order}</div></div>
    <div class="kpi"><div class="kpi-label">Rank-1 Joker Cuts</div><div class="kpi-val" style="color:var(--amber)">{rank1_count}</div></div>
    <div class="kpi"><div class="kpi-label">False Redundancies</div><div class="kpi-val" style="color:var(--crimson)">{len(false_reds)}</div></div>
    <div class="kpi"><div class="kpi-label">Collapse Blast Radius</div><div class="kpi-val">{col.get('final_failed_pct', 0.0):.1f}%</div></div>
  </section>

  <div class="grid">
    <section class="card">
      <h2>Minimal Cut Sets (MOCUS Prime Implicants)</h2>
      <div class="controls">
        <input id="cutFilter" type="text" placeholder="Filter cards (e.g. substrate:, auth)..." oninput="renderCuts()">
        <select id="orderFilter" onchange="renderCuts()">
          <option value="all">All orders</option>
          <option value="1">Order 1 (Single-Card Collapse)</option>
          <option value="2">Order 2</option>
          <option value="3">Order 3+</option>
        </select>
      </div>
      <table>
        <thead><tr><th>Order</th><th>Cut Set Cards</th><th>Blast Radius</th></tr></thead>
        <tbody id="cutBody"></tbody>
      </table>
    </section>

    <section class="card">
      <h2>False Redundancy &amp; Collapse Replay</h2>
      <div id="frContainer"></div>
      <h2 style="margin-top:18px;">Time-Indexed Cascade</h2>
      <table>
        <thead><tr><th>Tick</th><th>Newly Failed</th><th>Cumulative</th></tr></thead>
        <tbody id="tickBody"></tbody>
      </table>
    </section>
  </div>

  <section class="card">
    <h2>Fortify :: Ranked Structural Mitigations</h2>
    <table>
      <thead><tr><th>Action</th><th>Target</th><th>Order Gain</th><th>Cost</th><th>Score</th><th>Description</th></tr></thead>
      <tbody id="mitBody"></tbody>
    </table>
  </section>
</div>

<script>
const DATA = {data_json};

function renderCuts() {{
  const q = document.getElementById('cutFilter').value.toLowerCase();
  const ord = document.getElementById('orderFilter').value;
  const tbody = document.getElementById('cutBody');
  const rows = (DATA.cuts || []).filter(c => {{
    const text = c.cards.join(' ').toLowerCase();
    const matchQ = !q || text.includes(q);
    const matchO = ord === 'all' || (ord === '3' ? c.order >= 3 : String(c.order) === ord);
    return matchQ && matchO;
  }});
  tbody.innerHTML = rows.slice(0, 25).map(c => `
    <tr>
      <td><span class="badge ${{c.order === 1 ? 'danger' : ''}}">${{c.order}}</span></td>
      <td><code>${{c.cards.join(' &amp; ')}}</code></td>
      <td>
        <div>${{c.blast_radius.toFixed(1)}}%</div>
        <div class="bar-bg"><div class="bar-fill" style="width:${{Math.min(100, c.blast_radius)}}%"></div></div>
      </td>
    </tr>
  `).join('') || '<tr><td colspan="3" style="color:var(--muted)">No matching cut sets.</td></tr>';
}}

function renderSide() {{
  const frEl = document.getElementById('frContainer');
  const frs = DATA.false_redundancies || [];
  frEl.innerHTML = frs.length
    ? frs.map(f => `<div class="alert"><strong>${{f.service_id}}</strong>: ${{f.explanation}}</div>`).join('')
    : '<div style="color:var(--emerald)">No false-redundancy traps detected.</div>';

  const tickBody = document.getElementById('tickBody');
  tickBody.innerHTML = (DATA.ticks || []).map(t => `
    <tr>
      <td><code>t=${{t.tick}}</code></td>
      <td><code>${{t.newly_failed.join(', ') || '-'}}</code></td>
      <td>${{t.cumulative_failed_pct.toFixed(1)}}%</td>
    </tr>
  `).join('');

  const mitBody = document.getElementById('mitBody');
  mitBody.innerHTML = (DATA.mitigations || []).map(m => `
    <tr>
      <td><code>${{m.action}}</code></td>
      <td><code>${{m.target}}</code></td>
      <td><strong>${{m.before_min_order}} &rarr; ${{m.after_min_order}}</strong></td>
      <td>${{m.cost_points}}</td>
      <td style="color:var(--emerald)">${{m.efficiency_score.toFixed(2)}}</td>
      <td style="color:var(--muted)">${{m.description}}</td>
    </tr>
  `).join('') || '<tr><td colspan="6" style="color:var(--muted)">No mitigations required.</td></tr>';
}}

renderCuts();
renderSide();
</script>
</body>
</html>
"""


def render_output(
    payload: dict[str, Any],
    fmt: str = "text",
    *,
    no_color: bool = False,
) -> str:
    """Dispatch payload to the requested output format."""
    fmt_low = fmt.lower()
    if fmt_low == "json":
        return json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n"
    if fmt_low == "jsonld":
        return json.dumps(to_jsonld(payload), indent=2, sort_keys=True, default=str) + "\n"
    if fmt_low == "markdown":
        return format_markdown(payload)
    if fmt_low == "html":
        return format_html_dossier(payload)
    return format_text(payload, no_color=no_color)
