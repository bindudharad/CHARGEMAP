"""Unified ChargeMap application shell for Analyze, Optimize, and Seminar Presentation routes."""

from __future__ import annotations

import html


def _shell_head(title: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(title)} — ChargeMap</title>
  <style>
    :root {{
      --bg: #04070d;
      --surface: #0a111d;
      --border: rgba(255, 255, 255, 0.12);
      --cyan: #00e5ff;
      --teal: #14b8a6;
      --text: #f1f5f9;
      --muted: #94a3b8;
      --sans: "Inter", "Segoe UI", system-ui, -apple-system, sans-serif;
      --mono: "JetBrains Mono", "Fira Code", ui-monospace, monospace;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    html, body {{ height: 100%; background: var(--bg); color: var(--text); font-family: var(--sans); overflow: hidden; }}
    .cm-shell {{ display: flex; flex-direction: column; height: 100vh; width: 100vw; }}
    .cm-header {{
      display: flex; align-items: center; justify-content: space-between;
      padding: 0 24px; height: 60px; flex-shrink: 0;
      background: rgba(4, 7, 13, 0.94); border-bottom: 1px solid var(--border);
      backdrop-filter: blur(12px); z-index: 20;
    }}
    .cm-brand {{
      display: flex; align-items: center; gap: 10px; text-decoration: none; color: #fff;
      font-weight: 700; font-size: 16px; letter-spacing: 0.04em;
    }}
    .cm-brand-dot {{
      width: 10px; height: 10px; border-radius: 50%;
      background: linear-gradient(135deg, var(--cyan), var(--teal));
      box-shadow: 0 0 12px var(--cyan);
    }}
    .cm-nav {{ display: flex; align-items: center; gap: 6px; }}
    .cm-nav a {{
      text-decoration: none; color: var(--muted); font-size: 13px; font-weight: 500;
      padding: 8px 14px; border-radius: 999px; transition: all 0.2s ease;
    }}
    .cm-nav a:hover {{ color: #fff; background: rgba(255, 255, 255, 0.06); }}
    .cm-nav a.active {{
      color: #04070d; background: var(--cyan); font-weight: 600;
    }}
    .cm-demo-btn {{
      text-decoration: none; color: var(--cyan); border: 1px solid rgba(0, 229, 255, 0.35);
      font-family: var(--mono); font-size: 11px; letter-spacing: 0.08em; text-transform: uppercase;
      padding: 7px 14px; border-radius: 999px; transition: all 0.2s ease;
    }}
    .cm-demo-btn:hover, .cm-demo-btn.active {{
      background: rgba(0, 229, 255, 0.14); border-color: var(--cyan); color: #fff;
    }}
    .cm-subnav {{
      display: flex; align-items: center; gap: 8px; padding: 10px 24px; flex-shrink: 0;
      background: var(--surface); border-bottom: 1px solid var(--border); overflow-x: auto;
    }}
    .cm-tab {{
      background: transparent; color: var(--muted); border: 1px solid var(--border);
      padding: 7px 14px; border-radius: 8px; font-size: 13px; font-weight: 500;
      cursor: pointer; white-space: nowrap; transition: all 0.2s ease;
    }}
    .cm-tab:hover {{ color: #fff; border-color: rgba(255,255,255,0.28); }}
    .cm-tab.active {{
      color: #fff; border-color: var(--cyan); background: rgba(0, 229, 255, 0.12);
    }}
    .cm-frame-wrap {{ flex: 1; position: relative; background: var(--bg); }}
    .cm-frame {{ width: 100%; height: 100%; border: none; display: block; }}
    @media (max-width: 768px) {{
      .cm-header {{ padding: 6px 12px; height: auto; min-height: 52px; flex-wrap: wrap; gap: 6px; }}
      .cm-nav {{ gap: 4px; flex-wrap: wrap; }}
      .cm-nav a {{ padding: 5px 9px; font-size: 11px; }}
      .cm-subnav {{ padding: 8px 12px; flex-wrap: wrap; }}
      .cm-demo-btn {{ display: none; }}
    }}
  </style>
</head>"""


def _shell_header(active_section: str) -> str:
    def _cls(name: str) -> str:
        return "active" if active_section == name else ""

    return f"""
  <header class="cm-header">
    <a class="cm-brand" href="/">
      <span class="cm-brand-dot"></span>
      <span>CHARGEMAP</span>
    </a>
    <nav class="cm-nav" aria-label="Main navigation">
      <a href="/" class="{_cls('overview')}">Overview</a>
      <a href="/map" class="{_cls('map')}">Explore Map</a>
      <a href="/analyze" class="{_cls('analyze')}">Analyze</a>
      <a href="/optimize" class="{_cls('optimize')}">Optimize</a>
    </nav>
    <a class="cm-demo-btn {_cls('presentation')}" href="/presentation">Seminar Demo</a>
  </header>"""


def build_workspace_shell_html(
    *,
    title: str,
    active_section: str,
    tabs: list[tuple[str, str]],
    default_src: str,
) -> str:
    """Build a unified ChargeMap shell page with sub-navigation tabs and a same-origin /workspace iframe."""
    tab_buttons = "\n".join(
        f'<button type="button" class="cm-tab{" active" if i == 0 else ""}" data-src="{html.escape(src)}">{html.escape(label)}</button>'
        for i, (label, src) in enumerate(tabs)
    )
    return f"""{_shell_head(title)}
<body>
<div class="cm-shell">
  {_shell_header(active_section)}
  <div class="cm-subnav" role="tablist">
    {tab_buttons}
  </div>
  <div class="cm-frame-wrap">
    <iframe id="cmWorkspaceFrame" class="cm-frame" src="{html.escape(default_src)}" title="{html.escape(title)}"></iframe>
  </div>
</div>
<script>
  const tabs = document.querySelectorAll('.cm-tab');
  const frame = document.getElementById('cmWorkspaceFrame');
  tabs.forEach(tab => {{
    tab.addEventListener('click', () => {{
      tabs.forEach(t => t.classList.remove('active'));
      tab.classList.add('active');
      const target = tab.getAttribute('data-src');
      if (target && frame.getAttribute('src') !== target) {{
        frame.setAttribute('src', target);
      }}
    }});
  }});
</script>
</body>
</html>"""


def build_presentation_html() -> str:
    """Build the 7-scene 10-minute Seminar Presentation Mode within the unified port 8500 shell."""
    scenes = [
        ("1. Problem", "Why Tumakuru needs spatial EV charging planning", "/", "Open Overview"),
        ("2. Tumakuru Study Area", "Official KGIS City Corporation boundary (64.12 km²) & 315-cell grid", "/map?mode=real_locations", "Explore 3D Boundary"),
        ("3. Existing EV Infrastructure", "18 BEE-listed municipal locations (status unverified) vs 12 synthetic demo stations", "/map?mode=real_locations", "Inspect Stations"),
        ("4. Demand Analysis", "Spatial EV demand scoring across Tumakuru grid cells", "/workspace/EV_Demand_Analysis?embed=true", "Interactive Demand"),
        ("5. Coverage Gaps", "2 km service-radius coverage and underserved demand corridors", "/workspace/Charging_Coverage_Analysis?embed=true", "Interactive Coverage"),
        ("6. Location Optimization", "P-Median / Max-Coverage solver selecting optimal candidate sites", "/workspace/Optimal_Charging_Location?embed=true", "Run Optimization"),
        ("7. Final Results", "Baseline vs optimized coverage & integrated decision summary", "/workspace/Integrated_Analysis?embed=true", "View Final Results"),
    ]
    import json
    scenes_json = json.dumps(scenes)
    return f"""{_shell_head("Seminar Presentation")}
<body>
<div class="cm-shell">
  {_shell_header("presentation")}
  <div class="cm-subnav" style="justify-content: space-between; gap: 16px;">
    <div style="display:flex;align-items:center;gap:12px;">
      <span id="sceneBadge" style="font-family:var(--mono);font-size:11px;color:var(--cyan);letter-spacing:0.08em;">SCENE 1 / 7</span>
      <strong id="sceneTitle" style="font-size:14px;color:#fff;">1. Problem</strong>
      <span id="sceneDesc" style="font-size:12px;color:var(--muted);">Why Tumakuru needs spatial EV charging planning</span>
    </div>
    <div style="display:flex;align-items:center;gap:8px;">
      <button type="button" class="cm-tab" id="prevSceneBtn">Previous</button>
      <button type="button" class="cm-tab active" id="nextSceneBtn">Next</button>
      <a href="/" class="cm-tab" style="text-decoration:none;">Exit</a>
    </div>
  </div>
  <div class="cm-frame-wrap">
    <iframe id="seminarFrame" class="cm-frame" src="/" title="Seminar Presentation"></iframe>
  </div>
</div>
<script>
  const scenes = {scenes_json};
  let idx = 0;
  const badge = document.getElementById('sceneBadge');
  const title = document.getElementById('sceneTitle');
  const desc = document.getElementById('sceneDesc');
  const frame = document.getElementById('seminarFrame');
  const prevBtn = document.getElementById('prevSceneBtn');
  const nextBtn = document.getElementById('nextSceneBtn');

  function renderScene(i) {{
    idx = Math.max(0, Math.min(scenes.length - 1, i));
    const [t, d, url] = scenes[idx];
    badge.textContent = `SCENE ${{idx + 1}} / ${{scenes.length}}`;
    title.textContent = t;
    desc.textContent = d;
    frame.setAttribute('src', url);
    prevBtn.disabled = idx === 0;
    nextBtn.textContent = idx === scenes.length - 1 ? 'Finish' : 'Next';
  }}

  prevBtn.addEventListener('click', () => renderScene(idx - 1));
  nextBtn.addEventListener('click', () => {{
    if (idx < scenes.length - 1) renderScene(idx + 1);
    else window.location.href = '/';
  }});
  renderScene(0);
</script>
</body>
</html>"""
