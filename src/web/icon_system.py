"""ChargeMap Unified SVG Iconography & Brand Identity System.

Design specification:
- Style       : Technical geometric line-art (Lucide-aligned proportions)
- Grid        : 24x24 viewBox, 1.75px uniform stroke, round caps & joins
- Coloring    : currentColor by default (brand mark uses ChargeMap Cyan #00D9FF & Teal #00E5B5)
- Palette     : Deep Obsidian #080D12 · Charcoal #101820 · Slate #1B2933 · Cyan #00D9FF · Teal #00E5B5 · Soft White #F4F8FA
- Accessibility: Decorative icons set aria-hidden="true"; labelled icons set role="img" + aria-label.

Zero emojis. Zero mixed icon libraries.
"""

from __future__ import annotations

import html
from typing import Any

CHARGEMAP_PALETTE: dict[str, str] = {
    "charcoal_bg": "#0D110E",
    "charcoal_surface": "#141916",
    "charcoal_elevated": "#1B221D",
    "kelly_green": "#4CBB17",
    "lime_green": "#C0FF01",
    "chartreuse": "#D0CF4E",
    "forest_green": "#228B22",
    "soft_white": "#F3F6F3",
    "muted_neutral": "#94A298",
    "coral_alert": "#E06C75",
}

# Every icon is defined as inner SVG primitives on a 24x24 coordinate grid
# with uniform stroke-width="1.75", stroke-linecap="round", stroke-linejoin="round".
ICON_DEFINITIONS: dict[str, dict[str, str]] = {
    # ---------------- NAVIGATION (6) ----------------
    "nav-overview": {
        "category": "Navigation",
        "label": "Overview",
        "body": (
            '<rect x="3" y="3" width="7.5" height="7.5" rx="1.5"/>'
            '<rect x="13.5" y="3" width="7.5" height="7.5" rx="1.5"/>'
            '<rect x="3" y="13.5" width="7.5" height="7.5" rx="1.5"/>'
            '<rect x="13.5" y="13.5" width="7.5" height="7.5" rx="1.5"/>'
        ),
    },
    "nav-map": {
        "category": "Navigation",
        "label": "Explore Map",
        "body": (
            '<polygon points="3 6.5 9 4 15 6.5 21 4 21 17.5 15 20 9 17.5 3 20 3 6.5"/>'
            '<line x1="9" y1="4" x2="9" y2="17.5"/>'
            '<line x1="15" y1="6.5" x2="15" y2="20"/>'
        ),
    },
    "nav-analyze": {
        "category": "Navigation",
        "label": "Analyze",
        "body": (
            '<line x1="4" y1="20" x2="20" y2="20"/>'
            '<rect x="5.5" y="12" width="3" height="8" rx="0.8"/>'
            '<rect x="10.5" y="7" width="3" height="13" rx="0.8"/>'
            '<rect x="15.5" y="4" width="3" height="16" rx="0.8"/>'
        ),
    },
    "nav-optimize": {
        "category": "Navigation",
        "label": "Optimize",
        "body": (
            '<circle cx="12" cy="12" r="8"/>'
            '<circle cx="12" cy="12" r="4"/>'
            '<circle cx="12" cy="12" r="1.2" fill="currentColor" stroke="none"/>'
            '<line x1="12" y1="2" x2="12" y2="5"/>'
            '<line x1="12" y1="19" x2="12" y2="22"/>'
            '<line x1="2" y1="12" x2="5" y2="12"/>'
            '<line x1="19" y1="12" x2="22" y2="12"/>'
        ),
    },
    "nav-presentation": {
        "category": "Navigation",
        "label": "Presentation Mode",
        "body": (
            '<rect x="3" y="4" width="18" height="12" rx="2"/>'
            '<polygon points="10.2 8 15 10 10.2 12 10.2 8" fill="currentColor" stroke="none"/>'
            '<line x1="12" y1="16" x2="12" y2="20"/>'
            '<line x1="8" y1="20" x2="16" y2="20"/>'
        ),
    },
    "nav-settings": {
        "category": "Navigation",
        "label": "Advanced Settings",
        "body": (
            '<line x1="4" y1="7" x2="20" y2="7"/>'
            '<circle cx="9" cy="7" r="2" fill="#080D12"/>'
            '<line x1="4" y1="12" x2="20" y2="12"/>'
            '<circle cx="15" cy="12" r="2" fill="#080D12"/>'
            '<line x1="4" y1="17" x2="20" y2="17"/>'
            '<circle cx="11" cy="17" r="2" fill="#080D12"/>'
        ),
    },
    # ---------------- EV INFRASTRUCTURE (7) ----------------
    "ev-station-existing": {
        "category": "EV Infrastructure",
        "label": "Existing EV Charging Station",
        "body": (
            '<rect x="4" y="4" width="10" height="16" rx="2"/>'
            '<rect x="6.2" y="6.5" width="5.6" height="3.2" rx="0.6"/>'
            '<path d="M9.6 11.4 L7.6 14.5 H9.4 L8.8 17.4 L11 14 H9.2 Z" fill="currentColor" stroke="none"/>'
            '<path d="M14 8 H16.5 C17.6 8 18.5 8.9 18.5 10 V15.5 C18.5 16.6 19.3 17.4 20.2 17.4"/>'
            '<line x1="3" y1="20" x2="15" y2="20"/>'
        ),
    },
    "ev-station-proposed": {
        "category": "EV Infrastructure",
        "label": "Proposed Charging Location",
        "body": (
            '<circle cx="12" cy="12" r="9" stroke-dasharray="3 2.5"/>'
            '<rect x="8.2" y="7" width="6" height="9.5" rx="1.2"/>'
            '<path d="M11.6 10.2 L10.2 12.6 H11.4 L11 14.8 L12.6 12.2 H11.4 Z" fill="currentColor" stroke="none"/>'
            '<path d="M14.2 9.5 H15.8 V14.2"/>'
        ),
    },
    "ev-station-selected": {
        "category": "EV Infrastructure",
        "label": "Selected Charging Station",
        "body": (
            '<circle cx="12" cy="12" r="9.5"/>'
            '<rect x="7.8" y="6.8" width="6.4" height="10.2" rx="1.3"/>'
            '<path d="M11.5 9.8 L9.9 12.5 H11.3 L10.8 15 L12.6 12.1 H11.2 Z" fill="currentColor" stroke="none"/>'
            '<path d="M14.2 9.6 H16 V14.5"/>'
        ),
    },
    "ev-status-unknown": {
        "category": "EV Infrastructure",
        "label": "Unknown Operational Status",
        "body": (
            '<circle cx="12" cy="12" r="9" stroke-dasharray="3 2.5"/>'
            '<path d="M9.6 9.5 A2.4 2.4 0 1 1 13.4 11.4 C12.5 12 12 12.6 12 13.6"/>'
            '<circle cx="12" cy="16.8" r="1" fill="currentColor" stroke="none"/>'
        ),
    },
    "ev-connector": {
        "category": "EV Infrastructure",
        "label": "Charging Connector",
        "body": (
            '<path d="M9 3 V7"/>'
            '<path d="M15 3 V7"/>'
            '<path d="M7 7 H17 V11 A5 5 0 0 1 7 11 Z"/>'
            '<path d="M12 16 V21"/>'
        ),
    },
    "ev-capacity": {
        "category": "EV Infrastructure",
        "label": "Charging Capacity",
        "body": (
            '<polygon points="13 2.5 5.5 13 11.5 13 10.5 21.5 18.5 11 12.5 11 13 2.5"/>'
        ),
    },
    "ev-network": {
        "category": "EV Infrastructure",
        "label": "Charging Infrastructure Network",
        "body": (
            '<circle cx="12" cy="5" r="2.2"/>'
            '<circle cx="5" cy="18" r="2.2"/>'
            '<circle cx="19" cy="18" r="2.2"/>'
            '<line x1="10.8" y1="6.9" x2="6.2" y2="16.1"/>'
            '<line x1="13.2" y1="6.9" x2="17.8" y2="16.1"/>'
            '<line x1="7.2" y1="18" x2="16.8" y2="18"/>'
        ),
    },
    # ---------------- GEOSPATIAL ANALYSIS (10) ----------------
    "geo-boundary": {
        "category": "Geospatial Analysis",
        "label": "Study-Area Boundary",
        "body": (
            '<polygon points="5 7 12 3 19 6 20 15 13 21 4 17 5 7"/>'
            '<circle cx="12" cy="12" r="1.4" fill="currentColor" stroke="none"/>'
        ),
    },
    "geo-grid-cell": {
        "category": "Geospatial Analysis",
        "label": "Grid Cell",
        "body": (
            '<rect x="3.5" y="3.5" width="17" height="17" rx="2"/>'
            '<line x1="9.2" y1="3.5" x2="9.2" y2="20.5"/>'
            '<line x1="14.8" y1="3.5" x2="14.8" y2="20.5"/>'
            '<line x1="3.5" y1="9.2" x2="20.5" y2="9.2"/>'
            '<line x1="3.5" y1="14.8" x2="20.5" y2="14.8"/>'
        ),
    },
    "geo-roads": {
        "category": "Geospatial Analysis",
        "label": "Road Network",
        "body": (
            '<path d="M5 20 L9 4"/>'
            '<path d="M19 20 L15 4"/>'
            '<line x1="12" y1="6" x2="12" y2="9"/>'
            '<line x1="12" y1="12" x2="12" y2="15"/>'
            '<line x1="12" y1="18" x2="12" y2="20"/>'
        ),
    },
    "geo-population": {
        "category": "Geospatial Analysis",
        "label": "Population Density",
        "body": (
            '<circle cx="9" cy="8.5" r="2.8"/>'
            '<path d="M3.5 19 C3.5 15.8 5.9 14 9 14 C12.1 14 14.5 15.8 14.5 19"/>'
            '<circle cx="16.5" cy="9.5" r="2.2"/>'
            '<path d="M15.2 14.2 C17.7 14.4 20 15.9 20.5 19"/>'
        ),
    },
    "geo-demand": {
        "category": "Geospatial Analysis",
        "label": "Demand Intensity",
        "body": (
            '<path d="M3 16 L8.5 10.5 L12.5 14 L20.5 6"/>'
            '<polyline points="15.5 6 20.5 6 20.5 11"/>'
            '<line x1="3" y1="20" x2="21" y2="20"/>'
        ),
    },
    "geo-distance": {
        "category": "Geospatial Analysis",
        "label": "Geographic Distance",
        "body": (
            '<circle cx="5.5" cy="18.5" r="2.5"/>'
            '<circle cx="18.5" cy="5.5" r="2.5"/>'
            '<line x1="7.4" y1="16.6" x2="16.6" y2="7.4" stroke-dasharray="2.5 2"/>'
        ),
    },
    "geo-nearby": {
        "category": "Geospatial Analysis",
        "label": "Nearby Station",
        "body": (
            '<circle cx="12" cy="12" r="2.5"/>'
            '<path d="M16.2 7.8 A6 6 0 0 1 16.2 16.2"/>'
            '<path d="M7.8 16.2 A6 6 0 0 1 7.8 7.8"/>'
            '<path d="M19 5 A10 10 0 0 1 19 19"/>'
            '<path d="M5 19 A10 10 0 0 1 5 5"/>'
        ),
    },
    "geo-cluster": {
        "category": "Geospatial Analysis",
        "label": "Spatial Cluster",
        "body": (
            '<circle cx="7.5" cy="8.5" r="2.3"/>'
            '<circle cx="15.5" cy="7.5" r="2.3"/>'
            '<circle cx="11.5" cy="15.8" r="2.3"/>'
            '<circle cx="12" cy="12" r="9.2" stroke-dasharray="3 3"/>'
        ),
    },
    "geo-coverage": {
        "category": "Geospatial Analysis",
        "label": "Coverage Area",
        "body": (
            '<circle cx="12" cy="12" r="9"/>'
            '<circle cx="12" cy="12" r="4.8" stroke-dasharray="2.5 2"/>'
            '<circle cx="12" cy="12" r="1.5" fill="currentColor" stroke="none"/>'
        ),
    },
    "geo-underserved": {
        "category": "Geospatial Analysis",
        "label": "Underserved Region",
        "body": (
            '<circle cx="12" cy="12" r="9" stroke-dasharray="3 2.5"/>'
            '<line x1="12" y1="7.5" x2="12" y2="13"/>'
            '<circle cx="12" cy="16.2" r="1" fill="currentColor" stroke="none"/>'
        ),
    },
    # ---------------- OPTIMIZATION (6) ----------------
    "opt-candidate": {
        "category": "Optimization",
        "label": "Candidate Location",
        "body": (
            '<polygon points="12 3 20 12 12 21 4 12 12 3"/>'
            '<circle cx="12" cy="12" r="2"/>'
        ),
    },
    "opt-selected": {
        "category": "Optimization",
        "label": "Selected Candidate",
        "body": (
            '<polygon points="12 3 20 12 12 21 4 12 12 3"/>'
            '<polyline points="9 12.2 11.2 14.4 15.2 9.8"/>'
        ),
    },
    "opt-budget": {
        "category": "Optimization",
        "label": "Station Budget",
        "body": (
            '<rect x="3.5" y="6" width="17" height="12" rx="2"/>'
            '<line x1="3.5" y1="10" x2="20.5" y2="10"/>'
            '<circle cx="15.5" cy="14" r="1.4"/>'
        ),
    },
    "opt-max-coverage": {
        "category": "Optimization",
        "label": "Maximum Coverage",
        "body": (
            '<path d="M4 9 V4 H9"/>'
            '<path d="M15 4 H20 V9"/>'
            '<path d="M20 15 V20 H15"/>'
            '<path d="M9 20 H4 V15"/>'
            '<circle cx="12" cy="12" r="3.5"/>'
        ),
    },
    "opt-execute": {
        "category": "Optimization",
        "label": "Execute Optimization",
        "body": (
            '<polygon points="6.5 4.5 19.5 12 6.5 19.5 6.5 4.5"/>'
        ),
    },
    "opt-result": {
        "category": "Optimization",
        "label": "Optimization Result",
        "body": (
            '<path d="M12 3 L19 6 V11.5 C19 16 16 19.5 12 21 C8 19.5 5 16 5 11.5 V6 L12 3 Z"/>'
            '<polyline points="9 12 11.2 14.2 15.4 9.8"/>'
        ),
    },
    # ---------------- APPLICATION STATUS (8) ----------------
    "status-success": {
        "category": "Application Status",
        "label": "Success",
        "body": (
            '<circle cx="12" cy="12" r="9"/>'
            '<polyline points="8.5 12.3 11 14.8 15.8 9.6"/>'
        ),
    },
    "status-warning": {
        "category": "Application Status",
        "label": "Warning",
        "body": (
            '<path d="M12 3.5 L21 19.5 H3 L12 3.5 Z"/>'
            '<line x1="12" y1="9.5" x2="12" y2="14"/>'
            '<circle cx="12" cy="16.8" r="1" fill="currentColor" stroke="none"/>'
        ),
    },
    "status-error": {
        "category": "Application Status",
        "label": "Error",
        "body": (
            '<circle cx="12" cy="12" r="9"/>'
            '<line x1="9" y1="9" x2="15" y2="15"/>'
            '<line x1="15" y1="9" x2="9" y2="15"/>'
        ),
    },
    "status-info": {
        "category": "Application Status",
        "label": "Information",
        "body": (
            '<circle cx="12" cy="12" r="9"/>'
            '<line x1="12" y1="11" x2="12" y2="16"/>'
            '<circle cx="12" cy="8" r="1" fill="currentColor" stroke="none"/>'
        ),
    },
    "status-loading": {
        "category": "Application Status",
        "label": "Loading",
        "body": (
            '<path d="M12 3 A9 9 0 1 1 5.6 18.4"/>'
        ),
    },
    "status-unavailable": {
        "category": "Application Status",
        "label": "Data Unavailable",
        "body": (
            '<circle cx="12" cy="12" r="9"/>'
            '<line x1="5.8" y1="18.2" x2="18.2" y2="5.8"/>'
        ),
    },
    "status-synthetic": {
        "category": "Application Status",
        "label": "Synthetic Demonstration Data",
        "body": (
            '<path d="M9 3 H15"/>'
            '<path d="M10 3 V8.5 L4.8 18.2 A1.8 1.8 0 0 0 6.4 20.8 H17.6 A1.8 1.8 0 0 0 19.2 18.2 L14 8.5 V3"/>'
            '<line x1="7.5" y1="15" x2="16.5" y2="15"/>'
        ),
    },
    "status-verified": {
        "category": "Application Status",
        "label": "Verified Data",
        "body": (
            '<path d="M12 2.8 L19.5 6 V11.8 C19.5 16.4 16.3 19.9 12 21.2 C7.7 19.9 4.5 16.4 4.5 11.8 V6 L12 2.8 Z"/>'
            '<polyline points="8.8 12.2 11 14.4 15.5 9.8"/>'
        ),
    },
    # ---------------- UI CONTROLS (9) ----------------
    "ui-arrow-right": {
        "category": "UI Controls",
        "label": "Next / Forward",
        "body": '<line x1="5" y1="12" x2="19" y2="12"/><polyline points="13 6 19 12 13 18"/>',
    },
    "ui-arrow-left": {
        "category": "UI Controls",
        "label": "Previous / Back",
        "body": '<line x1="19" y1="12" x2="5" y2="12"/><polyline points="11 6 5 12 11 18"/>',
    },
    "ui-reset": {
        "category": "UI Controls",
        "label": "Reset",
        "body": (
            '<path d="M3.5 12 A8.5 8.5 0 1 1 6 18"/>'
            '<polyline points="3.5 7 3.5 12 8.5 12"/>'
        ),
    },
    "ui-download": {
        "category": "UI Controls",
        "label": "Export CSV",
        "body": (
            '<path d="M12 4 V15"/>'
            '<polyline points="7.5 10.8 12 15.3 16.5 10.8"/>'
            '<path d="M4 17.5 V19.5 H20 V17.5"/>'
        ),
    },
    "ui-layers": {
        "category": "UI Controls",
        "label": "Map Layers",
        "body": (
            '<polygon points="12 3.5 21 8 12 12.5 3 8 12 3.5"/>'
            '<polyline points="3 12.2 12 16.7 21 12.2"/>'
            '<polyline points="3 16.4 12 20.9 21 16.4"/>'
        ),
    },
    "ui-eye": {
        "category": "UI Controls",
        "label": "Show",
        "body": (
            '<path d="M2.5 12 C4.8 7.5 8.2 5.5 12 5.5 C15.8 5.5 19.2 7.5 21.5 12 C19.2 16.5 15.8 18.5 12 18.5 C8.2 18.5 4.8 16.5 2.5 12 Z"/>'
            '<circle cx="12" cy="12" r="2.8"/>'
        ),
    },
    "ui-eye-off": {
        "category": "UI Controls",
        "label": "Hide",
        "body": (
            '<path d="M3 3 L21 21"/>'
            '<path d="M10.5 6 C11 5.8 11.5 5.8 12 5.8 C15.8 5.8 19.2 7.8 21.5 12 C20.5 13.8 19.2 15.3 17.8 16.3"/>'
            '<path d="M6.2 7.7 C4.7 8.8 3.5 10.3 2.5 12 C4.8 16.2 8.2 18.2 12 18.2 C13.2 18.2 14.3 18 15.4 17.5"/>'
        ),
    },
    "ui-exit": {
        "category": "UI Controls",
        "label": "Exit",
        "body": (
            '<path d="M10 4 H5.5 A1.5 1.5 0 0 0 4 5.5 V18.5 A1.5 1.5 0 0 0 5.5 20 H10"/>'
            '<polyline points="15 8 20 12 15 16"/>'
            '<line x1="20" y1="12" x2="9.5" y2="12"/>'
        ),
    },
    "ui-clock": {
        "category": "UI Controls",
        "label": "Duration",
        "body": (
            '<circle cx="12" cy="12" r="9"/>'
            '<polyline points="12 7 12 12 15.5 14"/>'
        ),
    },
}


def icon(name: str, size: int = 16, cls: str = "", label: str | None = None) -> str:
    """Render a crisp inline SVG icon from the ChargeMap Icon System."""
    defn = ICON_DEFINITIONS.get(name)
    if defn is None:
        raise KeyError(f"Unknown ChargeMap icon: {name!r}")
    classes = f"cm-ico {cls}".strip()
    if label:
        aria = f'role="img" aria-label="{html.escape(label)}"'
    else:
        aria = 'aria-hidden="true"'
    return (
        f'<svg class="{html.escape(classes)}" width="{int(size)}" height="{int(size)}" '
        f'viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" '
        f'stroke-linecap="round" stroke-linejoin="round" {aria}>'
        f"{defn['body']}</svg>"
    )


def brand_mark(size: int = 26, cls: str = "") -> str:
    """Render the custom ChargeMap brand emblem (Kelly Green #4CBB17 primary + Lime Green #C0FF01 highlight)."""
    classes = f"cm-brand-svg {cls}".strip()
    return (
        f'<svg class="{html.escape(classes)}" width="{int(size)}" height="{int(size)}" '
        f'viewBox="0 0 32 32" fill="none" role="img" aria-label="ChargeMap brand symbol">'
        # Hexagonal geospatial frame in Kelly Green
        '<path d="M16 2.5 L27.5 9 V23 L16 29.5 L4.5 23 V9 L16 2.5 Z" '
        'fill="#0D110E" stroke="#4CBB17" stroke-width="1.9" stroke-linejoin="round"/>'
        # Supporting Chartreuse coverage ring
        '<circle cx="16" cy="16" r="9.2" stroke="#D0CF4E" stroke-width="1" stroke-dasharray="2.6 2.4" opacity="0.65"/>'
        # Prominent Lime Green electric charging bolt
        '<path d="M17.6 8.2 L11.4 16.8 H15.8 L14.4 23.8 L20.6 15.2 H16.2 Z" fill="#C0FF01"/>'
        # Connected infrastructure nodes (Kelly primary, Lime top highlight, Forest subtle anchor)
        '<circle cx="16" cy="2.5" r="1.7" fill="#C0FF01"/>'
        '<circle cx="27.5" cy="9" r="1.5" fill="#4CBB17"/>'
        '<circle cx="4.5" cy="23" r="1.5" fill="#228B22"/>'
        "</svg>"
    )


def get_icon_catalog() -> list[dict[str, Any]]:
    """Return structured metadata for all icons in the ChargeMap Icon Design System."""
    return [
        {"name": name, "category": meta["category"], "label": meta["label"]}
        for name, meta in ICON_DEFINITIONS.items()
    ]
