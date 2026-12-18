"""Generate the Left-to-Right Chronological Full-Connectivity Mini-Season Timeline SVGs.

Targets a high-school FRC audience: plain English, strict left-to-right flow of time,
zero diagonal crossing spaghetti, 100% full connectivity across 5 events in 4 weeks
(10 teams/event, 5 real 3v3 matches/event), including 2 simultaneous events in Week 1:
  - Week 1 (2 simultaneous events): Event 1A (Regional A) & Event 1B (Regional B)
  - Week 3: Event 2 (Regional C — bridges 5 teams from 1A + 5 teams from 1B)
  - Week 6: Event 3 (District Champs — mixes 3w and 5w returning teams)
  - Week 7: Event 4 (World Champs — mixes 1w tight links and 6w direct jumps)
"""

from __future__ import annotations

from typing import Dict, List, Sequence, Tuple

from backend.common.predictions.bpr.docs.svg_common import OUT_DIR, SvgBuilder, THEMES

# Balanced 5-match 3v3 schedule on 10 local team indices 0..9 (every team plays 3 matches)
SCHEDULE_3V3: List[Tuple[Tuple[int, int, int], Tuple[int, int, int]]] = [
    ((0, 1, 2), (3, 4, 5)),
    ((6, 7, 8), (9, 0, 1)),
    ((2, 3, 6), (4, 7, 9)),
    ((0, 5, 8), (1, 2, 7)),
    ((3, 5, 9), (4, 6, 8)),
]


def _draw_event_column(
    sb: SvgBuilder,
    theme: Dict[str, str],
    ev_x: float,
    ev_w: float,
    bot_y: float,
    title: str,
    subtitle: str,
    accent: str,
    active_rows: Sequence[int],
    row_ys: Sequence[float],
    header_y: float,
) -> Tuple[float, float, Dict[int, Tuple[float, float]]]:
    """Draw one chronological event box with Field Shift + 5 vertical match rails M1..M5."""
    panel_top = header_y
    panel_h = bot_y - panel_top
    sb.rect(
        ev_x,
        panel_top,
        ev_w,
        panel_h,
        fill=theme["panel"],
        stroke=accent,
        stroke_width=1.35,
        rx=10,
        layer="panels",
    )
    sb.rect(ev_x, panel_top, ev_w, 23, fill=accent, opacity=0.13, rx=9, layer="panels")
    sb.text(
        ev_x + ev_w / 2,
        panel_top + 15.0,
        title,
        size=9.4,
        fill=theme["text"],
        weight="700",
        anchor="middle",
    )

    # Event Field Shift oval + Near 0 badge right under header
    fs_y = panel_top + 38.0
    fs_cx = ev_x + ev_w / 2 + 20.0
    sb.rect(
        fs_cx - 37,
        fs_y - 9.0,
        74,
        18,
        fill=theme["delta_fill"],
        stroke=theme["delta_stroke"],
        stroke_width=1.4,
        rx=9.0,
        layer="nodes",
    )
    sb.text(
        fs_cx,
        fs_y + 2.9,
        "Field Shift",
        size=7.7,
        fill=theme["delta_stroke"],
        weight="700",
        anchor="middle",
    )
    sb.line(
        fs_cx - 55,
        fs_y,
        fs_cx - 37,
        fs_y,
        stroke=theme["delta_stroke"],
        stroke_width=1.3,
    )
    sb.factor_box(
        fs_cx - 73, fs_y, 38, 14.5, theme["f_delta_fill"], "Near 0", label_size=6.8
    )

    # 5 Match column x positions inside the event box
    pill_x = ev_x + 17.5
    m_start = ev_x + 49.0
    m_step = (ev_w - 65.0) / 4.0
    match_xs = [m_start + m * m_step for m in range(5)]
    m_box_y = panel_top + 69.0

    # Amber horizontal rail connecting Field Shift to all 5 Match Score boxes
    sb.line(
        fs_cx,
        fs_y + 9.0,
        fs_cx,
        m_box_y - 15.5,
        stroke=theme["delta_stroke"],
        stroke_width=1.3,
    )
    sb.line(
        match_xs[0],
        m_box_y - 15.5,
        match_xs[-1],
        m_box_y - 15.5,
        stroke=theme["delta_stroke"],
        stroke_width=1.3,
    )

    team_matches: Dict[int, List[Tuple[int, bool]]] = {i: [] for i in range(10)}
    for mi, (reds, blues) in enumerate(SCHEDULE_3V3):
        for r in reds:
            team_matches[r].append((mi, True))
        for b in blues:
            team_matches[b].append((mi, False))

    for mi, (reds, blues) in enumerate(SCHEDULE_3V3):
        mx = match_xs[mi]
        sb.line(
            mx,
            m_box_y - 15.5,
            mx,
            m_box_y - 8.5,
            stroke=theme["delta_stroke"],
            stroke_width=1.3,
        )
        part_ys = [row_ys[active_rows[idx]] for idx in (*reds, *blues)]
        max_y = max(part_ys)
        sb.line(
            mx,
            m_box_y + 8.5,
            mx,
            max_y,
            stroke=theme["border_strong"],
            stroke_width=1.25,
            opacity=0.72,
            layer="wires_back",
        )

        mw, mh = 22.0, 16.5
        sb.rect(
            mx - mw / 2,
            m_box_y - mh / 2,
            mw / 2,
            mh,
            fill=theme["red"],
            rx=3.0,
            layer="nodes",
        )
        sb.rect(mx - 1.5, m_box_y - mh / 2, 3, mh, fill=theme["red"], layer="nodes")
        sb.rect(
            mx, m_box_y - mh / 2, mw / 2, mh, fill=theme["blue"], rx=3.0, layer="nodes"
        )
        sb.rect(mx, m_box_y - mh / 2, 2, mh, fill=theme["blue"], layer="nodes")
        sb.rect(
            mx - mw / 2,
            m_box_y - mh / 2,
            mw,
            mh,
            fill="none",
            stroke=theme["halo"],
            stroke_width=1.1,
            rx=3.2,
            layer="labels",
        )
        sb.text(
            mx,
            m_box_y + 2.7,
            f"M{mi + 1}",
            size=7.3,
            fill="#ffffff",
            weight="700",
            anchor="middle",
        )

    ports: Dict[int, Tuple[float, float]] = {}
    for local_i, r_idx in enumerate(active_rows):
        ty = row_ys[r_idx]
        # Solid within-event wire bus: one (Team | Solo) rating per event connected directly to each match played
        sb.line(
            pill_x + 11,
            ty,
            match_xs[-1] + 10,
            ty,
            stroke=theme["border_strong"],
            stroke_width=1.45,
            opacity=0.72,
            layer="wires_back",
        )
        sb.rect(
            pill_x - 11,
            ty - 7.5,
            22,
            15,
            fill=theme["capsule_bg"],
            stroke=theme["s_stroke"],
            stroke_width=1.3,
            rx=7.5,
            layer="nodes",
        )
        sb.circle(
            pill_x - 4.4,
            ty,
            3.4,
            fill=theme["s_fill"],
            stroke=theme["s_stroke"],
            stroke_width=1.1,
            layer="nodes",
        )
        sb.circle(
            pill_x + 4.4,
            ty,
            3.4,
            fill=theme["u_fill"],
            stroke=theme["u_stroke"],
            stroke_width=1.1,
            layer="nodes",
        )

        for mi, is_red in team_matches[local_i]:
            mx = match_xs[mi]
            col = theme["red"] if is_red else theme["blue"]
            sb.circle(
                mx,
                ty,
                5.0,
                fill=col,
                stroke=theme["halo"],
                stroke_width=1.15,
                layer="nodes",
            )
            sb.rect(
                mx + 4.0,
                ty + 2.2,
                5.4,
                5.4,
                fill=theme["f_u_fill"],
                stroke=theme["halo"],
                stroke_width=0.7,
                rx=1.1,
                layer="labels",
            )

        ports[r_idx] = (pill_x - 11, match_xs[-1] + 10)

    if subtitle:
        sb.text(
            ev_x + ev_w / 2,
            bot_y - 7.0,
            subtitle,
            size=7.7,
            fill=theme["text_subtle"],
            anchor="middle",
        )

    return ev_x, ev_x + ev_w, ports


def build_meso_timeline_4col(theme: Dict[str, str]) -> str:
    # 20 recognizable 2024-2026 top-EPA FRC teams (5-digit numbers = rookies)
    # Rows 0..9 play Week 1 Regional A; rows 10..19 play Week 1 Regional B simultaneously!
    teams = [
        # Week 1 Event 1A (Regional A)
        "581",
        "604",
        "4414",
        "1690",
        "2056",
        "1323",
        "254",
        "1678",
        "10501",
        "2910",
        # Week 1 Event 1B (Regional B — simultaneous!)
        "6328",
        "1114",
        "10642",
        "125",
        "2767",
        "2337",
        "5687",
        "2539",
        "10819",
        "180",
    ]
    rookies = {"10501", "10642", "10819"}

    row_h = 26.5
    top_row_y = 166.0
    # Clean header band between row 9 and row 10 so Regional B's header sits cleanly between the two Week-1 groups
    split_gap = 108.0
    row_ys = [
        (top_row_y + i * row_h) if i < 10 else (top_row_y + i * row_h + split_gap)
        for i in range(20)
    ]

    # 5 events across 4 competition weeks (Week 1 has 2 simultaneous events)
    # Each tuple: (col_idx, title, subtitle, wk, active_rows, accent, header_y)
    e1b_header_y = row_ys[9] + 41.0
    events_spec = [
        (0, "Regional A", "", 0, list(range(0, 10)), theme["s_stroke"], 72.0),
        (0, "Regional B", "", 0, list(range(10, 20)), theme["u_stroke"], e1b_header_y),
        (1, "Regional C", "", 2, list(range(5, 15)), theme["s_stroke"], 72.0),
        (
            2,
            "District Champs",
            "",
            5,
            [3, 4, 6, 7, 8, 9, 10, 11, 15, 16],
            theme["u_stroke"],
            72.0,
        ),
        (
            3,
            "World Champs",
            "",
            6,
            [1, 3, 4, 6, 7, 9, 10, 11, 15, 17],
            theme["delta_stroke"],
            72.0,
        ),
    ]

    w = 1136
    h = int(row_ys[-1] + 84)
    sb = SvgBuilder(w, h, theme)

    sb.add_def(
        f'<marker id="arr-time" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">'
        f'<path d="M 0 1 L 10 5 L 0 9 z" fill="{theme["border_strong"]}"/></marker>'
    )

    sb.text(
        24, 30, "Mini-Season Factor Graph (5 Events, 20 Teams)", size=15.5, weight="700"
    )

    sb.line(
        112,
        54,
        w - 34,
        54,
        stroke=theme["border_strong"],
        stroke_width=1.8,
        marker_end="arr-time",
        layer="panels",
    )
    sb.text(
        64,
        57.5,
        "TIME →",
        size=9.2,
        fill=theme["text_subtle"],
        weight="700",
        anchor="middle",
    )

    sb.text(
        58,
        row_ys[0] - 18,
        "TEAM",
        size=7.8,
        fill=theme["text_subtle"],
        weight="700",
        anchor="end",
    )
    for i, tname in enumerate(teams):
        ty = row_ys[i]
        if i % 2 == 0:
            sb.rect(
                20,
                ty - row_h / 2,
                w - 40,
                row_h,
                fill=theme["panel_alt"],
                opacity=0.38,
                rx=4,
                layer="bg",
            )
        sb.text(
            58,
            ty + 3.2,
            tname,
            size=8.8,
            fill=theme["text"],
            weight="700",
            anchor="end",
            mono=True,
        )

    # 4 chronological columns
    ev_w = 202.0
    col_xs = [124.0, 388.0, 652.0, 916.0]

    # Top timeline milestone badges
    milestones = [
        (0, "Week 1", 72, theme["s_stroke"]),
        (1, "Week 3", 72, theme["s_stroke"]),
        (2, "Week 6", 72, theme["u_stroke"]),
        (3, "Week 7", 72, theme["delta_stroke"]),
    ]
    for col_i, lbl, bw, col in milestones:
        cx = col_xs[col_i] + ev_w / 2
        sb.pill_badge(
            cx - bw / 2,
            45,
            bw,
            18,
            lbl,
            bg=theme["surface"],
            fg=col,
            stroke=col,
            size=8.3,
            weight="700",
        )

    # Clean pill badge centered inside the gap between Regional A and Regional B
    sb.pill_badge(
        col_xs[0] + ev_w / 2 - 46,
        row_ys[9] + 21.0,
        92,
        14,
        "same weekend",
        bg=theme["badge_bg"],
        fg=theme["text_subtle"],
        stroke=theme["border"],
        size=7.4,
        weight="700",
    )

    all_ports: List[Dict[int, Tuple[float, float]]] = []
    for col_i, title, sub, wk, rows, accent, hdr_y in events_spec:
        ex = col_xs[col_i]
        bot_y = row_ys[rows[-1]] + 15.0
        _, _, ports = _draw_event_column(
            sb, theme, ex, ev_w, bot_y, title, sub, accent, rows, row_ys, header_y=hdr_y
        )
        all_ports.append(ports)

    # Draw Debut Hist/Rookie badges + Straight Horizontal Returning-Team Time Bridges!
    last_seen: Dict[int, Tuple[int, int]] = {}  # row_idx -> (ev_idx, wk)
    n_starts = 0
    n_bridges = 0
    for ei, (col_i, _, _, wk, rows, _, _) in enumerate(events_spec):
        for r_idx in rows:
            ty = row_ys[r_idx]
            ent_x, _ = all_ports[ei][r_idx]
            if r_idx not in last_seen:
                n_starts += 1
                is_rook = teams[r_idx] in rookies
                col = theme["f_anc_rookie_fill"] if is_rook else theme["f_anc_fill"]
                lbl = "Rookie" if is_rook else "Hist"
                bx = ent_x - 32
                sb.line(bx + 18, ty, ent_x, ty, stroke=col, stroke_width=1.5)
                sb.factor_box(
                    bx, ty, 36 if is_rook else 30, 14.5, col, lbl, label_size=6.9
                )
            else:
                n_bridges += 1
                prev_ei, prev_wk = last_seen[r_idx]
                _, prev_exit_x = all_ports[prev_ei][r_idx]
                gap_wks = wk - prev_wk
                is_tight = gap_wks <= 1
                is_long = gap_wks >= 4
                col = theme["delta_stroke"] if is_tight else theme["f_ou_fill"]
                sw = 2.4 if is_tight else (1.45 if is_long else 1.95)
                dash = "4,3" if is_long else ""
                sb.line(
                    prev_exit_x,
                    ty,
                    ent_x,
                    ty,
                    stroke=theme["halo"],
                    stroke_width=sw + 2.4,
                    opacity=0.85,
                    layer="wires_back",
                )
                sb.line(
                    prev_exit_x,
                    ty,
                    ent_x,
                    ty,
                    stroke=col,
                    stroke_width=sw,
                    dash=dash,
                    opacity=0.92,
                    layer="wires",
                )
                gap_mid_x = col_xs[col_i] - 31.0
                sb.factor_box(
                    gap_mid_x, ty, 28, 14.5, col, f"{gap_wks}w", label_size=7.1
                )
            last_seen[r_idx] = (ei, wk)

    sb.draw_legend(
        h - 54,
        [
            ("pill", theme["s_stroke"], "Team (s) + Solo (u)"),
            ("fs", theme["red"], "Match Score"),
            ("sq", theme["f_u_fill"], "Solo reading"),
            ("sq", theme["f_delta_fill"], "Field Shift"),
            ("sq", theme["f_anc_fill"], "Hist / Rookie prior"),
            ("sq", theme["f_ou_fill"], "2w–6w bridge (dashed ≥ 5w)"),
            ("sq", theme["delta_stroke"], "1w bridge"),
        ],
    )
    return sb.render()


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for mode, theme in THEMES.items():
        svg = build_meso_timeline_4col(theme)
        p = OUT_DIR / f"factor_graph_mini_season_{mode}.svg"
        p.write_text(svg, encoding="utf-8")
        print(f"Wrote {p.name} ({len(svg):,} bytes)")


if __name__ == "__main__":
    main()
