"""Generate Prototype #2: Real 2026 REBUILT Whole-Season Connectivity Web (GitHub Light & Dark).

Breaks the FRC world into every individual District (14 lanes) and Regionals by Country (7 lanes):
  - X-axis (strictly left-to-right): Start (Hist/Rookie) -> Wk 1..Wk 7 -> 8 World Divisions
    -> Einstein (0-day gap) -> Next-Year Carryover.
  - Y-axis: 14 Districts + 7 Regional Countries with proportional lane heights so every single
    event dot is separated cleanly without wasting vertical space.
  - Exact Union-Find connected-component % computed directly from real 2026 TBA team rosters.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import os
import ssl
import urllib.request
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from backend.common.predictions.bpr.docs.svg_common import OUT_DIR, SvgBuilder, THEMES

# 16 lanes: 14 individual Districts (grouping the SE/IN pre-Worlds island together) + 2 Regional lanes (USA + Intl)
# Tuple: (code, label, sublabel, group, height_px)
LANES: List[Tuple[str, str, str, str, float]] = [
    # ---- DISTRICTS (14) ----
    ("fim", "Michigan (FIM)", "", "district", 64.0),
    ("ca", "California (CA)", "", "district", 50.0),
    ("ne", "New England (NE)", "", "district", 42.0),
    ("tx", "Texas (TX)", "", "district", 42.0),
    ("fma", "Mid-Atlantic (FMA)", "", "district", 32.0),
    ("ont", "Ontario (ONT)", "", "district", 32.0),
    ("pnw", "Pacific NW (PNW)", "", "district", 32.0),
    ("fch", "Chesapeake (FCH)", "", "district", 32.0),
    ("win", "Wisconsin (WIN)", "", "district", 22.0),
    # Real 2026 pre-Worlds island: Indiana + North Carolina + Peachtree + South Carolina
    ("fin", "Indiana (FIN)", "", "district", 22.0),
    ("fnc", "N. Carolina (FNC)", "", "district", 30.0),
    ("pch", "Peachtree (PCH)", "", "district", 22.0),
    ("fsc", "S. Carolina (FSC)", "", "district", 22.0),
    # Real 2026 pre-Worlds island: Israel
    ("isr", "Israel (ISR)", "", "district", 22.0),
    # ---- REGIONALS (2: USA + Non-US) ----
    ("reg_USA", "USA Regionals", "", "regional", 94.0),
    ("reg_INTL", "Non-US Regionals", "TR · CA · MX · BR · AU · CN", "regional", 56.0),
]
LANE_IDX = {code: i for i, (code, _, _, _, _) in enumerate(LANES)}


@dataclass
class SeasonEvent:
    key: str
    name: str
    week: int  # 1..7 pre-Worlds weeks, 8 Worlds Divisions, 9 Einstein
    lane: int  # 0..20 for regular/DCMP; 0..7 division index for Worlds; -1 Einstein
    kind: str  # "reg", "dcmp", "div", "einstein"
    teams: List[str]
    start_date: str = ""


def _build_ssl_context() -> ssl.SSLContext:
    for ca_candidate in ("/etc/ssl/cert.pem", "/private/etc/ssl/cert.pem"):
        if Path(ca_candidate).exists():
            return ssl.create_default_context(cafile=ca_candidate)
    return ssl.create_default_context()


def _map_tba_event_to_lane(ev: dict) -> int:
    dist = (ev.get("district") or {}).get("abbreviation", "").lower()
    if dist:
        if dist in LANE_IDX:
            return LANE_IDX[dist]
        # Aliases for older seasons (fit -> tx, chs -> fch)
        alias = {"fit": "tx", "chs": "fch"}.get(dist)
        if alias and alias in LANE_IDX:
            return LANE_IDX[alias]

    country = (ev.get("country") or "USA").strip()
    if country.lower() in ("united states", "us", "usa", ""):
        return LANE_IDX["reg_USA"]
    return LANE_IDX["reg_INTL"]


def load_real_tba_season(
    year: int,
    cache_path: Optional[Path] = None,
    key_file: Optional[Path] = None,
) -> Tuple[List[SeasonEvent], int, int, str]:
    """Load official TBA API v3 season events through Einstein (rolling up multi-div DCMPs)."""
    if cache_path is not None and cache_path.exists():
        raw: List[Dict[str, Any]] = json.loads(cache_path.read_text(encoding="utf-8"))
    else:
        api_key = ""
        if key_file is not None and key_file.exists():
            api_key = key_file.read_text(encoding="utf-8").strip()
        else:
            api_key = os.environ.get("TBA_AUTH_KEY", "").strip()
        if not api_key:
            raise ValueError(
                "Provide --cache-json (existing file), --tba-key-file, or TBA_AUTH_KEY env var."
            )
        headers = {"X-TBA-Auth-Key": api_key, "User-Agent": "tba-bpr-docs/1.0"}
        ctx = _build_ssl_context()

        def _get(url: str) -> object:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=20, context=ctx) as resp:
                return json.loads(resp.read().decode("utf-8"))

        evs_raw = _get(f"https://www.thebluealliance.com/api/v3/events/{year}")
        assert isinstance(evs_raw, list)
        official = [e for e in evs_raw if e.get("event_type") in (0, 1, 2, 3, 4, 5)]

        def _fetch_teams(ev: Dict[str, Any]) -> Dict[str, Any]:
            return {
                "event": ev,
                "teams": _get(
                    f"https://www.thebluealliance.com/api/v3/event/{ev['key']}/teams/keys"
                ),
            }

        raw = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
            for rec in pool.map(_fetch_teams, official):
                raw.append(rec)
        if cache_path is not None:
            cache_path.write_text(json.dumps(raw), encoding="utf-8")

    dcmp_div_teams: Dict[str, Set[str]] = defaultdict(set)
    for item in raw:
        e = item["event"]
        if e.get("event_type") == 5 and e.get("parent_event_key"):
            dcmp_div_teams[e["parent_event_key"]].update(item["teams"])

    events: List[SeasonEvent] = []
    div_events: List[Tuple[str, str, List[str], str]] = []
    raw_in_season = 0
    post_worlds_count = 0

    for item in raw:
        e = item["event"]
        et = e.get("event_type")
        tlist = list(item["teams"])
        if not tlist:
            continue
        wk_raw = e.get("week")
        if et in (0, 1, 2, 5) and wk_raw is not None and wk_raw > 7:
            post_worlds_count += 1
            continue

        raw_in_season += 1

        if et == 5:
            continue
        if et == 4:
            events.append(
                SeasonEvent(
                    e["key"],
                    e.get("short_name") or "Einstein",
                    9,
                    -1,
                    "einstein",
                    tlist,
                    e.get("start_date") or "",
                )
            )
        elif et == 3:
            div_events.append(
                (
                    e["key"],
                    (e.get("short_name") or e["name"]).replace(" Division", ""),
                    tlist,
                    e.get("start_date") or "",
                )
            )
        elif et == 2:
            merged = sorted(set(tlist) | dcmp_div_teams.get(e["key"], set()))
            wk = min(max(int(wk_raw or 5) + 1, 1), 7)
            events.append(
                SeasonEvent(
                    e["key"],
                    e.get("short_name") or e["name"],
                    wk,
                    _map_tba_event_to_lane(e),
                    "dcmp",
                    merged,
                    e.get("start_date") or "",
                )
            )
        else:
            wk = min(max(int(wk_raw or 0) + 1, 1), 7)
            events.append(
                SeasonEvent(
                    e["key"],
                    e.get("short_name") or e["name"],
                    wk,
                    _map_tba_event_to_lane(e),
                    "reg",
                    tlist,
                    e.get("start_date") or "",
                )
            )

    # Filter Einstein roster to teams advancing from the 8 World Divisions (exclude award-only entries)
    div_team_set: Set[str] = {t for _, _, tl, _ in div_events for t in tl}
    for ev in events:
        if ev.kind == "einstein" and div_team_set:
            ev.teams = [t for t in ev.teams if t in div_team_set]

    for di, (k, nm, tl, sd) in enumerate(sorted(div_events, key=lambda x: x[1])):
        events.append(SeasonEvent(k, nm, 8, di, "div", tl, sd))

    return events, raw_in_season, post_worlds_count, f"{year}"


def compute_season_edges_and_stats(
    events: Sequence[SeasonEvent],
) -> Tuple[
    Dict[Tuple[str, str], int],
    Dict[int, Tuple[int, float]],
    int,
]:
    ev_by_key = {e.key: e for e in events}
    ordered = sorted(events, key=lambda e: (e.week, e.start_date, e.key))

    last_ev: Dict[str, str] = {}
    edge_weights: Dict[Tuple[str, str], int] = defaultdict(int)
    all_teams: Set[str] = set()
    for ev in ordered:
        for t in ev.teams:
            all_teams.add(t)
            if t in last_ev and last_ev[t] != ev.key:
                prev_k = last_ev[t]
                if ev_by_key[prev_k].week < ev.week:
                    edge_weights[(prev_k, ev.key)] += 1
            last_ev[t] = ev.key

    parent: Dict[str, str] = {}
    size: Dict[str, int] = {}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra == rb:
            return
        if size[ra] < size[rb]:
            ra, rb = rb, ra
        parent[rb] = ra
        size[ra] += size[rb]

    weekly_stats: Dict[int, Tuple[int, float]] = {}
    for wk in range(1, 10):
        for ev in ordered:
            if ev.week != wk:
                continue
            tlist = ev.teams
            for t in tlist:
                if t not in parent:
                    parent[t] = t
                    size[t] = 1
            if len(tlist) >= 2:
                first = tlist[0]
                for t in tlist[1:]:
                    union(first, t)
        if parent:
            roots = {find(t) for t in parent}
            max_sz = max(size[r] for r in roots)
            pct = 100.0 * max_sz / len(parent)
            weekly_stats[wk] = (len(roots), pct)
        else:
            weekly_stats[wk] = (0, 0.0)

    return edge_weights, weekly_stats, len(all_teams)


def build_season_web_svg(
    events: Sequence[SeasonEvent],
    raw_in_season: int,
    post_worlds_count: int,
    subtitle_tag: str,
    theme: Dict[str, str],
) -> str:
    edge_weights, weekly_stats, n_unique_teams = compute_season_edges_and_stats(events)
    ev_by_key = {e.key: e for e in events}

    # Compute exact y bounds for all 16 lanes across 2 crisp sections (DISTRICTS & REGIONALS)
    grid_top = 78.0
    dist_hdr_y = grid_top
    cur_y = grid_top + 18.0
    lane_bounds: List[Tuple[float, float]] = []
    reg_hdr_y = 0.0
    for li, (_, _, _, grp, lh) in enumerate(LANES):
        if li > 0 and grp == "regional" and LANES[li - 1][3] == "district":
            cur_y += 6.0
            reg_hdr_y = cur_y
            cur_y += 18.0
        lane_bounds.append((cur_y, cur_y + lh))
        cur_y += lh
    grid_bot = cur_y

    w = 1280
    h = int(grid_bot + 124)
    sb = SvgBuilder(w, h, theme)

    sb.add_def(
        f'<marker id="arr-time" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">'
        f'<path d="M 0 1 L 10 5 L 0 9 z" fill="{theme["border_strong"]}"/></marker>'
    )
    sb.add_def(
        f'<marker id="arr-blue" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5.5" markerHeight="5.5" orient="auto">'
        f'<path d="M 0 1.2 L 9.5 5 L 0 8.8 z" fill="{theme["s_stroke"]}"/></marker>'
    )

    sb.text(
        24,
        30,
        f"{subtitle_tag} Season Connectivity Web ({raw_in_season} Events · {n_unique_teams:,} Teams)",
        size=15.5,
        weight="700",
    )

    sb.line(
        146,
        54,
        w - 28,
        54,
        stroke=theme["border_strong"],
        stroke_width=1.8,
        marker_end="arr-time",
        layer="panels",
    )
    sb.text(
        84,
        57.5,
        "TIME →",
        size=9.2,
        fill=theme["text_subtle"],
        weight="700",
        anchor="middle",
    )

    # 10 columns: Wk 1..Wk 7 | Worlds | Einstein | Next Year
    col_x = {
        1: 196.0,  # Wk 1
        2: 292.0,  # Wk 2
        3: 388.0,  # Wk 3
        4: 484.0,  # Wk 4
        5: 580.0,  # Wk 5
        6: 676.0,  # Wk 6
        7: 774.0,  # Wk 7
        8: 948.0,  # Worlds (8 Divisions: pill 909..987)
        9: 1092.0,  # Einstein
        10: 1204.0,  # Next Year Rollover (1166..1242)
    }

    milestones = [
        (1, "Wk 1", 52, theme["s_stroke"]),
        (2, "Wk 2", 52, theme["s_stroke"]),
        (3, "Wk 3", 52, theme["s_stroke"]),
        (4, "Wk 4", 52, theme["s_stroke"]),
        (5, "Wk 5", 52, theme["s_stroke"]),
        (6, "Wk 6", 52, theme["s_stroke"]),
        (7, "Wk 7", 52, theme["s_stroke"]),
        (8, "Worlds", 68, theme["delta_stroke"]),
        (9, "Einstein", 66, theme["delta_stroke"]),
        (10, "Next Year", 72, theme["f_anc_fill"]),
    ]
    for ci, lbl, bw, col in milestones:
        sb.pill_badge(
            col_x[ci] - bw / 2,
            45,
            bw,
            18,
            lbl,
            bg=theme["surface"],
            fg=col,
            stroke=col,
            size=8.0,
            weight="700",
        )

    lanes_right = col_x[7] + 44.0

    # Section headers for DISTRICTS (14) and REGIONALS BY COUNTRY (7)
    sb.rect(
        18,
        dist_hdr_y,
        lanes_right - 18,
        16,
        fill=theme["s_fill"],
        rx=4,
        opacity=0.75,
        layer="bg",
    )
    sb.text(
        26,
        dist_hdr_y + 11.2,
        "DISTRICTS (14)",
        size=7.8,
        fill=theme["s_stroke"],
        weight="700",
    )

    sb.rect(
        18,
        reg_hdr_y,
        lanes_right - 18,
        16,
        fill=theme["u_fill"],
        rx=4,
        opacity=0.75,
        layer="bg",
    )
    sb.text(
        26,
        reg_hdr_y + 11.2,
        "REGIONALS",
        size=7.8,
        fill=theme["u_stroke"],
        weight="700",
    )

    for wk in range(1, 8):
        sb.line(
            col_x[wk],
            grid_top + 16,
            col_x[wk],
            grid_bot + 4,
            stroke=theme["border"],
            stroke_width=0.9,
            dash="3,3",
            opacity=0.60,
            layer="bg",
        )

    # Alternating lane backgrounds + crisp left labels
    for li, (_, label, sublabel, _, _) in enumerate(LANES):
        y0, y1 = lane_bounds[li]
        lh = y1 - y0
        if li % 2 == 0:
            sb.rect(
                18,
                y0,
                lanes_right - 18,
                lh,
                fill=theme["panel"],
                opacity=0.72,
                rx=4,
                layer="bg",
            )
        else:
            sb.rect(
                18,
                y0,
                lanes_right - 18,
                lh,
                fill=theme["panel_alt"],
                opacity=0.35,
                rx=4,
                layer="bg",
            )
        sb.line(
            18,
            y1,
            lanes_right,
            y1,
            stroke=theme["border"],
            stroke_width=0.5,
            opacity=0.45,
            layer="bg",
        )
        ymid = 0.5 * (y0 + y1)
        if sublabel:
            sb.text(26, ymid - 2.0, label, size=8.4, fill=theme["text"], weight="700")
            sb.text(
                26,
                ymid + 10.0,
                sublabel,
                size=7.0,
                fill=theme["text_subtle"],
                weight="500",
            )
        else:
            sb.text(26, ymid + 3.0, label, size=8.3, fill=theme["text"], weight="600")

    # Worlds + Einstein panel spanning full height
    champ_left = col_x[8] - 58.0
    champ_right = col_x[9] + 46.0
    sb.rect(
        champ_left,
        grid_top,
        champ_right - champ_left,
        grid_bot - grid_top,
        fill=theme["delta_fill"],
        stroke=theme["delta_stroke"],
        stroke_width=1.2,
        rx=10,
        opacity=0.45,
        layer="bg",
    )
    sb.text(
        col_x[8],
        grid_top + 15,
        "8 DIVISIONS",
        size=8.0,
        fill=theme["delta_stroke"],
        weight="700",
        anchor="middle",
    )
    sb.text(
        col_x[9],
        grid_top + 15,
        "FINALS",
        size=8.0,
        fill=theme["delta_stroke"],
        weight="700",
        anchor="middle",
    )

    # Column 10: Compact End-of-Season Rollover card (centered vertically)
    ein_y = 0.5 * (grid_top + grid_bot)
    roll_x = col_x[10] - 42.0
    roll_y = ein_y - 36.0
    sb.rect(
        roll_x,
        roll_y,
        84,
        72,
        fill=theme["s_fill"],
        stroke=theme["f_anc_fill"],
        stroke_width=1.4,
        rx=9,
        layer="panels",
    )
    sb.text(
        col_x[10],
        roll_y + 22,
        "Season End",
        size=9.0,
        fill=theme["f_anc_fill"],
        weight="700",
        anchor="middle",
    )
    sb.text(
        col_x[10],
        roll_y + 39,
        "Ratings saved",
        size=8.0,
        fill=theme["text"],
        weight="600",
        anchor="middle",
    )
    sb.text(
        col_x[10],
        roll_y + 52,
        "for next year",
        size=8.0,
        fill=theme["text"],
        weight="600",
        anchor="middle",
    )

    # Compute exact (x, y) coordinates for every plotted event
    ev_pos: Dict[str, Tuple[float, float]] = {}
    cell_groups: Dict[Tuple[int, int], List[SeasonEvent]] = defaultdict(list)
    for ev in events:
        if ev.week <= 7:
            cell_groups[(ev.week, ev.lane)].append(ev)

    for (wk, li), grp in cell_groups.items():
        grp_sorted = sorted(grp, key=lambda e: (0 if e.kind == "reg" else 1, e.key))
        n = len(grp_sorted)
        y0, y1 = lane_bounds[li]
        pad = 6.5 if (y1 - y0) <= 26 else 8.5
        ly_top = y0 + pad
        ly_bot = y1 - pad
        cx_base = col_x[wk]
        for k, ev in enumerate(grp_sorted):
            if n == 1:
                ey = 0.5 * (y0 + y1)
                ex = cx_base
            else:
                ey = ly_top + (ly_bot - ly_top) * (k / (n - 1))
                if n >= 7:
                    # 3-column micro-stagger for USA Wk 3 (11 events) & Wk 6 (8 events)!
                    stagger = (-13.0, 0.0, 13.0)[k % 3]
                elif n >= 4:
                    stagger = -9.5 if k % 2 == 0 else 9.5
                elif n == 3:
                    stagger = -6.0 if k % 2 == 0 else 6.0
                else:
                    stagger = 0.0
                ex = cx_base + stagger
            ev_pos[ev.key] = (ex, ey)

    divs = sorted([e for e in events if e.kind == "div"], key=lambda e: e.lane)
    div_top = grid_top + 46.0
    div_bot = grid_bot - 26.0
    div_pill_w = 78.0
    for di, ev in enumerate(divs):
        ey = div_top + (div_bot - div_top) * (di / max(len(divs) - 1, 1))
        ev_pos[ev.key] = (col_x[8], ey)

    einstein_ev = next(e for e in events if e.kind == "einstein")
    ev_pos[einstein_ev.key] = (col_x[9], ein_y)

    # Layered returning-team curves from REAL 2026 TBA attendance!
    n_edges_drawn = 0
    n_cross_lane = 0
    intl_lane = LANE_IDX["reg_INTL"]

    for (k1, k2), weight in sorted(edge_weights.items(), key=lambda kv: kv[1]):
        e1, e2 = ev_by_key[k1], ev_by_key[k2]
        x1, y1 = ev_pos[k1]
        x2, y2 = ev_pos[k2]

        if e2.kind == "einstein":
            sx = x1 + div_pill_w / 2
            ex = x2 - 15.0
            dx = ex - sx
            d = f"M {sx:.1f} {y1:.1f} C {sx + dx * 0.45:.1f} {y1:.1f}, {ex - dx * 0.45:.1f} {y2:.1f}, {ex:.1f} {y2:.1f}"
            sb.path(
                d,
                stroke=theme["delta_stroke"],
                stroke_width=2.3,
                opacity=0.92,
                layer="wires",
            )
            n_edges_drawn += 1
            continue

        if e2.kind == "div":
            tx = x2 - div_pill_w / 2
            dx = tx - x1
            if e1.kind == "dcmp" and weight >= 2:
                sw = min(2.0, 0.55 + 0.14 * weight)
                op = min(0.58, 0.18 + 0.04 * weight)
                d = f"M {x1 + 6:.1f} {y1:.1f} C {x1 + dx * 0.48:.1f} {y1:.1f}, {tx - dx * 0.45:.1f} {y2:.1f}, {tx:.1f} {y2:.1f}"
                sb.path(
                    d,
                    stroke=theme["delta_stroke"],
                    stroke_width=sw,
                    opacity=op,
                    layer="wires_back",
                )
                n_edges_drawn += 1
            elif e1.kind == "reg" and (
                weight >= 2 or e1.lane in (intl_lane, LANE_IDX["isr"])
            ):
                sw = min(1.3, 0.48 + 0.11 * weight)
                op = min(0.36, 0.14 + 0.03 * weight)
                d = f"M {x1 + 4:.1f} {y1:.1f} C {x1 + dx * 0.48:.1f} {y1:.1f}, {tx - dx * 0.45:.1f} {y2:.1f}, {tx:.1f} {y2:.1f}"
                sb.path(
                    d,
                    stroke=theme["f_ou_fill"],
                    stroke_width=sw,
                    opacity=op,
                    layer="wires_back",
                )
                n_edges_drawn += 1
            continue

        same_lane = e1.lane == e2.lane
        dx = x2 - x1
        if same_lane:
            min_w = (
                2
                if (e2.kind == "dcmp" or e1.lane in (intl_lane, LANE_IDX["isr"]))
                else 3
            )
            if weight < min_w:
                continue
            sw = min(2.4, 0.45 + 0.36 * math.log1p(weight))
            op = min(0.58, 0.14 + 0.11 * math.log1p(weight))
            d = f"M {x1:.1f} {y1:.1f} C {x1 + dx * 0.42:.1f} {y1:.1f}, {x2 - dx * 0.42:.1f} {y2:.1f}, {x2:.1f} {y2:.1f}"
            sb.path(
                d,
                stroke=theme["f_ou_fill"],
                stroke_width=sw,
                opacity=op,
                layer="wires_back",
            )
            n_edges_drawn += 1
        else:
            if weight < 2:
                continue
            sw = min(1.85, 0.60 + 0.28 * math.log1p(weight))
            op = min(0.58, 0.20 + 0.10 * math.log1p(weight))
            d = f"M {x1:.1f} {y1:.1f} C {x1 + dx * 0.42:.1f} {y1:.1f}, {x2 - dx * 0.42:.1f} {y2:.1f}, {x2:.1f} {y2:.1f}"
            sb.path(
                d,
                stroke=theme["u_stroke"],
                stroke_width=sw,
                opacity=op,
                layer="wires_back",
            )
            n_edges_drawn += 1
            n_cross_lane += 1

    # Clean single rollover arrow from the right edge of the season panel into Season End
    sb.line(
        champ_right + 2,
        ein_y,
        roll_x - 3,
        ein_y,
        stroke=theme["s_stroke"],
        stroke_width=2.0,
        marker_end="arr-blue",
        layer="wires",
    )

    # Clean "0d gap" amber badge sitting right inside the widest open wedge between upper 4 and lower 4 Einstein curves
    wedge_x = 0.5 * (col_x[8] + div_pill_w / 2 + col_x[9] - 17.0)
    sb.factor_box(
        wedge_x - 20, ein_y, 44, 16, theme["f_delta_fill"], "0d gap", label_size=7.2
    )

    # Draw Event Nodes
    for ev in events:
        ex, ey = ev_pos[ev.key]
        if ev.kind == "reg":
            r = min(4.6, max(2.9, 2.0 + 0.042 * len(ev.teams)))
            sb.circle(
                ex,
                ey,
                r,
                fill=theme["s_fill"],
                stroke=theme["s_stroke"],
                stroke_width=1.15,
                layer="nodes",
            )
            sb.circle(ex, ey, 1.2, fill=theme["f_delta_fill"], layer="nodes")
        elif ev.kind == "dcmp":
            r = min(6.6, max(4.8, 3.8 + 0.017 * len(ev.teams)))
            sb.circle(
                ex,
                ey,
                r,
                fill=theme["u_fill"],
                stroke=theme["u_stroke"],
                stroke_width=1.55,
                layer="nodes",
            )
            sb.circle(ex, ey, 1.8, fill=theme["f_delta_fill"], layer="nodes")
        elif ev.kind == "div":
            sb.rect(
                ex - div_pill_w / 2,
                ey - 9.5,
                div_pill_w,
                19,
                fill=theme["surface"],
                stroke=theme["delta_stroke"],
                stroke_width=1.5,
                rx=9.5,
                layer="nodes",
            )
            sb.circle(
                ex - div_pill_w / 2 + 10.5,
                ey,
                3.0,
                fill=theme["f_delta_fill"],
                layer="nodes",
            )
            sb.text(
                ex + 5.0,
                ey + 2.9,
                ev.name,
                size=7.7,
                fill=theme["text"],
                weight="700",
                anchor="middle",
            )
        elif ev.kind == "einstein":
            sb.circle(
                ex,
                ey,
                14.5,
                fill=theme["delta_fill"],
                stroke=theme["delta_stroke"],
                stroke_width=2.4,
                layer="nodes",
            )
            sb.circle(ex, ey, 4.8, fill=theme["f_delta_fill"], layer="nodes")
            sb.text(
                ex,
                ey + 27.0,
                "Einstein",
                size=8.8,
                fill=theme["delta_stroke"],
                weight="700",
                anchor="middle",
            )

    # Weekly Computed Connectivity Strip directly below Wk 1..7 + Worlds + Einstein
    strip_y = grid_bot + 14.0
    sb.rect(
        18,
        strip_y,
        w - 36,
        44,
        fill=theme["panel"],
        stroke=theme["border"],
        stroke_width=1.0,
        rx=8,
        layer="panels",
    )
    sb.text(
        28, strip_y + 18, "CONNECTED", size=7.8, fill=theme["text_subtle"], weight="700"
    )
    sb.text(
        28,
        strip_y + 30.5,
        "WEB SIZE",
        size=7.8,
        fill=theme["text_subtle"],
        weight="700",
    )

    for wk in range(1, 9):
        n_comp, pct = weekly_stats[wk]
        cx = col_x[wk]
        col = theme["delta_stroke"] if wk == 8 else theme["s_stroke"]
        top_txt = (
            f"{pct:.0f}% linked" if (wk == 1 or pct >= 99.95) else f"{pct:.1f}% linked"
        )
        bot_txt = "1 global web" if n_comp == 1 else f"{n_comp} groups"
        sb.text(
            cx,
            strip_y + 18.5,
            top_txt,
            size=8.3,
            fill=col,
            weight="700",
            anchor="middle",
        )
        sb.text(
            cx,
            strip_y + 32.0,
            bot_txt,
            size=7.3,
            fill=theme["text_subtle"],
            anchor="middle",
        )

    sb.text(
        col_x[9],
        strip_y + 18.5,
        "100% linked",
        size=8.3,
        fill=theme["delta_stroke"],
        weight="700",
        anchor="middle",
    )
    sb.text(
        col_x[9],
        strip_y + 32.0,
        "8 divisions",
        size=7.3,
        fill=theme["text_subtle"],
        anchor="middle",
    )

    sb.text(
        col_x[10],
        strip_y + 18.5,
        f"{n_unique_teams:,} teams",
        size=8.3,
        fill=theme["f_anc_fill"],
        weight="700",
        anchor="middle",
    )
    sb.text(
        col_x[10],
        strip_y + 32.0,
        "carry over",
        size=7.3,
        fill=theme["text_subtle"],
        anchor="middle",
    )

    # Single-row legend strip
    sb.draw_legend(
        strip_y + 54,
        [
            ("circ", theme["s_stroke"], "Regular event"),
            ("circ", theme["u_stroke"], "District Champs"),
            ("circ", theme["delta_stroke"], "Worlds / Einstein"),
            ("sq", theme["f_ou_fill"], "Same-lane teams"),
            ("sq", theme["u_stroke"], "Cross-lane travel"),
            ("sq", theme["f_delta_fill"], "DCMP → Worlds / 0d Einstein"),
        ],
    )
    return sb.render()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate BPR Whole-Season Connectivity Web SVGs from real TBA API data."
    )
    parser.add_argument(
        "--tba-year", type=int, default=2026, help="Official TBA season year."
    )
    parser.add_argument(
        "--tba-key-file",
        type=str,
        default="",
        help="Path to file containing TBA API v3 Read Auth Key (or set TBA_AUTH_KEY).",
    )
    parser.add_argument(
        "--cache-json",
        type=str,
        default="",
        help="Optional path to read/write cached TBA event JSON.",
    )
    args = parser.parse_args()

    cache = Path(args.cache_json) if args.cache_json else None
    key_file = Path(args.tba_key_file) if args.tba_key_file else None
    events, raw_cnt, post_cnt, tag = load_real_tba_season(
        args.tba_year, cache, key_file
    )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for mode, theme in THEMES.items():
        svg = build_season_web_svg(events, raw_cnt, post_cnt, tag, theme)
        p = OUT_DIR / f"factor_graph_season_{args.tba_year}_{mode}.svg"
        p.write_text(svg, encoding="utf-8")
        print(f"Wrote {p.name} ({len(svg):,} bytes)")


if __name__ == "__main__":
    main()
