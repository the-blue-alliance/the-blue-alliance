"""Generate the Zoomed-In 3-Match Closeup BPR Factor Graph SVG (GitHub Light & Dark).

Direct (collapsed) representation matching `solve_global` and `gen_mini_season.py`:
- One paired `(Team ┄ Solo)` rating pill per team per event.
- Solid Blue (`Team`) and Teal (`Solo`) parallel wire buses with clean T-junction taps
  directly into each match dot / Solo reading square (no serial chaining through matches).
- Serial purple `2w` time bridges strictly between events.
"""

from __future__ import annotations

from typing import Dict, Sequence, Tuple

from backend.common.predictions.bpr.docs.svg_common import OUT_DIR, SvgBuilder, THEMES


def _draw_callout_card(
    sb: SvgBuilder,
    theme: Dict[str, str],
    x: float,
    y: float,
    w: float,
    h: float,
    title: str,
    title_color: str,
    lines: Sequence[Tuple[str, str]],
    accent: str,
) -> None:
    """Draw a clean plain-English callout card with colored left accent bar."""
    sb.rect(
        x,
        y,
        w,
        h,
        fill=theme["surface"],
        stroke=theme["border"],
        stroke_width=1.1,
        rx=7,
        layer="panels",
    )
    sb.rect(x, y + 4, 3.2, h - 8, fill=accent, rx=1.6, layer="panels")
    sb.text(x + 11, y + 16, title, size=9.2, fill=title_color, weight="700")
    cy = y + 30.5
    for txt, col in lines:
        sb.text(
            x + 11, cy, txt, size=8.4, fill=col or theme["text_muted"], weight="500"
        )
        cy += 12.2


def _draw_closeup_pill(
    sb: SvgBuilder,
    theme: Dict[str, str],
    cx: float,
    cy: float,
) -> Tuple[float, float, float, float]:
    """Draw the zoomed-in paired (Team ┄ Solo) rating pill matching the timeline badge.

    Returns (left_x, right_x, blue_cx, teal_cx).
    """
    pw, ph = 86.0, 34.0
    left = cx - pw / 2
    right = cx + pw / 2
    blue_cx = cx - 21.5
    teal_cx = cx + 21.5
    r = 13.5

    sb.rect(
        left,
        cy - ph / 2,
        pw,
        ph,
        fill=theme["capsule_bg"],
        stroke=theme["s_stroke"],
        stroke_width=1.5,
        rx=ph / 2,
        layer="nodes",
    )
    sb.line(
        blue_cx + r,
        cy,
        teal_cx - r,
        cy,
        stroke=theme["kappa_stroke"],
        stroke_width=1.4,
        dash="2.2,2.2",
        layer="nodes",
    )
    sb.circle(
        blue_cx,
        cy,
        r,
        fill=theme["s_fill"],
        stroke=theme["s_stroke"],
        stroke_width=1.6,
        layer="nodes",
    )
    sb.text(
        blue_cx,
        cy + 3.0,
        "Team",
        size=8.3,
        fill=theme["s_stroke"],
        weight="700",
        anchor="middle",
    )
    sb.circle(
        teal_cx,
        cy,
        r,
        fill=theme["u_fill"],
        stroke=theme["u_stroke"],
        stroke_width=1.6,
        layer="nodes",
    )
    sb.text(
        teal_cx,
        cy + 3.0,
        "Solo",
        size=8.3,
        fill=theme["u_stroke"],
        weight="700",
        anchor="middle",
    )

    return left, right, blue_cx, teal_cx


def _draw_match_column(
    sb: SvgBuilder,
    theme: Dict[str, str],
    mx: float,
    band_top: float,
    band_bot: float,
    m_box_y: float,
    match_label: str,
    red_pts: int,
    blue_pts: int,
    reds: Sequence[int],
    blues: Sequence[int],
    solo_scores: Dict[int, str],
    row_ys: Sequence[float],
    y_dot_off: float,
    y_solo_off: float,
    y_team_bus: float,
    y_solo_bus: float,
    solo_dx: float,
    show_sub_caption: bool = False,
) -> None:
    """Draw one zoomed-in match column with direct T-taps from each team's Team & Solo buses."""
    band_left = mx - 48.0
    band_w = 100.0
    sb.rect(
        band_left,
        band_top,
        band_w,
        band_bot - band_top,
        fill=theme["panel_alt"],
        stroke=theme["border"],
        stroke_width=0.9,
        rx=8,
        opacity=0.65,
        layer="bg",
    )

    # Vertical match rail connecting Match Score box down through all 6 participating teams
    part_ys = [row_ys[idx] + y_dot_off for idx in (*reds, *blues)]
    sb.line(
        mx,
        m_box_y + 14,
        mx,
        max(part_ys),
        stroke=theme["border_strong"],
        stroke_width=1.7,
        opacity=0.78,
        layer="wires_back",
    )

    # Split Red | Blue Match Score box
    mw, mh = 82.0, 28.0
    left = mx - mw / 2
    top = m_box_y - mh / 2
    sb.rect(left, top, mw / 2, mh, fill=theme["red"], rx=4.5, layer="nodes")
    sb.rect(mx - 2, top, 4, mh, fill=theme["red"], layer="nodes")
    sb.rect(mx, top, mw / 2, mh, fill=theme["blue"], rx=4.5, layer="nodes")
    sb.rect(mx, top, 3, mh, fill=theme["blue"], layer="nodes")
    sb.line(
        mx,
        top + 3,
        mx,
        top + mh - 3,
        stroke="#ffffff",
        stroke_width=1.1,
        dash="2,2",
        opacity=0.85,
        layer="labels",
    )
    sb.rect(
        left,
        top,
        mw,
        mh,
        fill="none",
        stroke=theme["halo"],
        stroke_width=1.3,
        rx=5.0,
        layer="labels",
    )
    sb.text(
        mx - mw / 4,
        m_box_y + 3.5,
        str(red_pts),
        size=10.5,
        fill="#ffffff",
        weight="700",
        anchor="middle",
        mono=True,
    )
    sb.text(
        mx + mw / 4,
        m_box_y + 3.5,
        str(blue_pts),
        size=10.5,
        fill="#ffffff",
        weight="700",
        anchor="middle",
        mono=True,
    )

    sb.pill_badge(
        mx - 18,
        top - 15,
        36,
        14,
        match_label,
        bg=theme["surface"],
        fg=theme["text"],
        stroke=theme["border_strong"],
        size=8.2,
        weight="700",
    )
    if show_sub_caption:
        sb.text(
            mx - 20.5,
            top + mh + 10.5,
            "Red",
            size=7.6,
            fill=theme["red"],
            weight="700",
            anchor="middle",
        )
        sb.text(
            mx + 20.5,
            top + mh + 10.5,
            "Blue",
            size=7.6,
            fill=theme["blue"],
            weight="700",
            anchor="middle",
        )

    # Draw 3 Red dots, 3 Blue dots, 6 Teal Solo squares + crisp T-taps from the horizontal buses!
    for idx in (*reds, *blues):
        ty = row_ys[idx]
        is_red = idx in reds
        dot_col = theme["red"] if is_red else theme["blue"]
        dot_y = ty + y_dot_off
        bus_t_y = ty + y_team_bus
        bus_s_y = ty + y_solo_bus
        sx = mx + solo_dx
        sy = ty + y_solo_off

        # Blue T-tap: branches cleanly downward off the Blue bus at mx-18 and turns right into the dot's left side
        tap_x = mx - 18.0
        sb.circle(tap_x, bus_t_y, 2.3, fill=theme["s_stroke"], layer="nodes")
        sb.path(
            f"M {tap_x:.1f} {bus_t_y:.1f} L {tap_x:.1f} {dot_y - 4.0:.1f} "
            f"Q {tap_x:.1f} {dot_y:.1f} {tap_x + 4.0:.1f} {dot_y:.1f} L {mx - 7.4:.1f} {dot_y:.1f}",
            stroke=theme["s_stroke"],
            stroke_width=1.45,
            opacity=0.88,
            layer="wires",
        )
        sb.circle(
            mx,
            dot_y,
            7.2,
            fill=dot_col,
            stroke=theme["halo"],
            stroke_width=1.5,
            layer="nodes",
        )

        # Teal T-tap: branches straight upward off the Teal bus into the bottom of this match's Solo square
        sb.circle(sx, bus_s_y, 2.3, fill=theme["u_stroke"], layer="nodes")
        sb.line(
            sx,
            bus_s_y,
            sx,
            sy + 8.4,
            stroke=theme["u_stroke"],
            stroke_width=1.45,
            opacity=0.90,
            layer="wires",
        )
        sb.factor_box(
            sx,
            sy,
            30.0,
            16.5,
            theme["f_u_fill"],
            solo_scores[idx],
            label_size=8.0,
            layer="nodes",
        )


def build_closeup_3matches(theme: Dict[str, str]) -> str:
    teams = ["2056", "1323", "254", "1678", "10501", "2910", "6328", "1114"]
    rookies = {"10501"}

    e1_rows = [0, 1, 2, 3, 4, 5]
    returning_rows = [2, 3, 4, 5]
    e2_rows = [2, 3, 4, 5, 6, 7]

    m1_red, m1_blue = (0, 2, 4), (1, 3, 5)
    m2_red, m2_blue = (1, 2, 3), (0, 4, 5)
    m3_red, m3_blue = (2, 4, 6), (3, 5, 7)

    m1_solo = {0: "+15", 1: "+12", 2: "+15", 3: "+15", 4: "+3", 5: "+12"}
    m2_solo = {0: "+12", 1: "+15", 2: "+15", 3: "+12", 4: "+6", 5: "+15"}
    m3_solo = {2: "+15", 3: "+15", 4: "+15", 5: "+12", 6: "+15", 7: "+12"}

    row_h = 68.0
    top_row_y = 250.0
    row_ys = [top_row_y + i * row_h for i in range(len(teams))]
    y_team_bus = -23.0
    y_dot_off = -8.0
    y_solo_off = 9.0
    y_solo_bus = 23.0
    solo_dx = 32.0

    w = 1036
    h = int(row_ys[-1] + 108)
    sb = SvgBuilder(w, h, theme)

    sb.add_def(
        f'<marker id="arr-time" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">'
        f'<path d="M 0 1 L 10 5 L 0 9 z" fill="{theme["border_strong"]}"/></marker>'
    )
    for name, col in (
        ("arr-blue", theme["s_stroke"]),
        ("arr-teal", theme["u_stroke"]),
        ("arr-amber", theme["delta_stroke"]),
        ("arr-purple", theme["f_ou_fill"]),
        ("arr-red", theme["red"]),
        ("arr-orange", theme["f_anc_rookie_fill"]),
        ("arr-muted", theme["border_strong"]),
    ):
        sb.add_def(
            f'<marker id="{name}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5.5" markerHeight="5.5" orient="auto">'
            f'<path d="M 0 1.2 L 9.5 5 L 0 8.8 z" fill="{col}"/></marker>'
        )

    sb.text(24, 30, "Factor Graph: 3 Matches Across 2 Events", size=15.5, weight="700")

    sb.line(
        110,
        54,
        1016,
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
        64,
        row_ys[0] - 28,
        "TEAM",
        size=8.0,
        fill=theme["text_subtle"],
        weight="700",
        anchor="end",
    )
    for i, tname in enumerate(teams):
        ty = row_ys[i]
        if i % 2 == 0:
            sb.rect(
                20,
                ty - row_h / 2 + 2,
                996,
                row_h - 4,
                fill=theme["panel_alt"],
                opacity=0.36,
                rx=5,
                layer="bg",
            )
        sb.text(
            64,
            ty + 4.0,
            tname,
            size=10.5,
            fill=theme["text"],
            weight="700",
            anchor="end",
            mono=True,
        )

    panel_top = 74.0
    ev1_x, ev1_w = 148.0, 412.0  # 148..560
    ev2_x, ev2_w = 744.0, 272.0  # 744..1016
    ev1_bot = row_ys[5] + 38.0
    ev2_bot = row_ys[7] + 38.0

    sb.pill_badge(
        ev1_x + ev1_w / 2 - 38,
        45,
        76,
        18,
        "Week 1",
        bg=theme["surface"],
        fg=theme["s_stroke"],
        stroke=theme["s_stroke"],
        size=8.6,
        weight="700",
    )
    sb.pill_badge(
        ev2_x + ev2_w / 2 - 38,
        45,
        76,
        18,
        "Week 3",
        bg=theme["surface"],
        fg=theme["s_stroke"],
        stroke=theme["s_stroke"],
        size=8.6,
        weight="700",
    )

    for ex, ew, ebot, title in (
        (ev1_x, ev1_w, ev1_bot, "Event 1 · Regional A"),
        (ev2_x, ev2_w, ev2_bot, "Event 2 · Regional B"),
    ):
        sb.rect(
            ex,
            panel_top,
            ew,
            ebot - panel_top,
            fill=theme["panel"],
            stroke=theme["s_stroke"],
            stroke_width=1.4,
            rx=10,
            layer="panels",
        )
        sb.rect(
            ex,
            panel_top,
            ew,
            26,
            fill=theme["s_stroke"],
            opacity=0.13,
            rx=9,
            layer="panels",
        )
        sb.text(
            ex + ew / 2,
            panel_top + 16.5,
            title,
            size=10.2,
            fill=theme["text"],
            weight="700",
            anchor="middle",
        )

    fs_y = panel_top + 46.0
    m_box_y = panel_top + 100.0
    m1_x, m2_x = 328.0, 490.0
    m3_x = 946.0

    # Event 1 Field Shift centered over M1..M2
    fs1_cx = 0.5 * (m1_x + m2_x)
    sb.rect(
        fs1_cx - 46,
        fs_y - 11,
        92,
        22,
        fill=theme["delta_fill"],
        stroke=theme["delta_stroke"],
        stroke_width=1.6,
        rx=11,
        layer="nodes",
    )
    sb.text(
        fs1_cx,
        fs_y + 3.4,
        "Field Shift",
        size=8.8,
        fill=theme["delta_stroke"],
        weight="700",
        anchor="middle",
    )
    sb.line(
        fs1_cx - 66,
        fs_y,
        fs1_cx - 46,
        fs_y,
        stroke=theme["delta_stroke"],
        stroke_width=1.5,
    )
    sb.factor_box(
        fs1_cx - 88, fs_y, 46, 18, theme["f_delta_fill"], "Near 0", label_size=7.6
    )
    rail1_y = m_box_y - 35.0
    sb.line(
        fs1_cx,
        fs_y + 11,
        fs1_cx,
        rail1_y,
        stroke=theme["delta_stroke"],
        stroke_width=1.5,
    )
    sb.line(
        m1_x, rail1_y, m2_x, rail1_y, stroke=theme["delta_stroke"], stroke_width=1.5
    )
    sb.line(
        m1_x,
        rail1_y,
        m1_x,
        m_box_y - 29,
        stroke=theme["delta_stroke"],
        stroke_width=1.5,
    )
    sb.line(
        m2_x,
        rail1_y,
        m2_x,
        m_box_y - 29,
        stroke=theme["delta_stroke"],
        stroke_width=1.5,
    )

    # Event 2 Field Shift centered directly over M3
    fs2_cx = m3_x
    sb.rect(
        fs2_cx - 46,
        fs_y - 11,
        92,
        22,
        fill=theme["delta_fill"],
        stroke=theme["delta_stroke"],
        stroke_width=1.6,
        rx=11,
        layer="nodes",
    )
    sb.text(
        fs2_cx,
        fs_y + 3.4,
        "Field Shift",
        size=8.8,
        fill=theme["delta_stroke"],
        weight="700",
        anchor="middle",
    )
    sb.line(
        fs2_cx - 66,
        fs_y,
        fs2_cx - 46,
        fs_y,
        stroke=theme["delta_stroke"],
        stroke_width=1.5,
    )
    sb.factor_box(
        fs2_cx - 88, fs_y, 46, 18, theme["f_delta_fill"], "Near 0", label_size=7.6
    )
    sb.line(
        fs2_cx,
        fs_y + 11,
        fs2_cx,
        m_box_y - 29,
        stroke=theme["delta_stroke"],
        stroke_width=1.5,
    )

    band1_top = m_box_y - 32.0
    band1_bot = row_ys[5] + 31.0
    band2_bot = row_ys[7] + 31.0

    _draw_match_column(
        sb,
        theme,
        m1_x,
        band1_top,
        band1_bot,
        m_box_y,
        "M1",
        129,
        115,
        m1_red,
        m1_blue,
        m1_solo,
        row_ys,
        y_dot_off,
        y_solo_off,
        y_team_bus,
        y_solo_bus,
        solo_dx,
        show_sub_caption=True,
    )
    _draw_match_column(
        sb,
        theme,
        m2_x,
        band1_top,
        band1_bot,
        m_box_y,
        "M2",
        141,
        112,
        m2_red,
        m2_blue,
        m2_solo,
        row_ys,
        y_dot_off,
        y_solo_off,
        y_team_bus,
        y_solo_bus,
        solo_dx,
    )
    _draw_match_column(
        sb,
        theme,
        m3_x,
        band1_top,
        band2_bot,
        m_box_y,
        "M3",
        148,
        134,
        m3_red,
        m3_blue,
        m3_solo,
        row_ys,
        y_dot_off,
        y_solo_off,
        y_team_bus,
        y_solo_bus,
        solo_dx,
    )

    pill1_x = 204.0
    pill2_x = 804.0

    # Event 1 pills + starting priors + solid parallel Team (top) & Solo (bottom) buses!
    for idx in e1_rows:
        ty = row_ys[idx]
        is_rook = teams[idx] in rookies
        p_col = theme["f_anc_rookie_fill"] if is_rook else theme["f_anc_fill"]
        p_lbl = "Rookie" if is_rook else "Hist"
        p_w = 50.0 if is_rook else 42.0

        bx = 104.0
        p_left, _, blue_cx, teal_cx = _draw_closeup_pill(sb, theme, pill1_x, ty)
        sb.line(bx + p_w / 2, ty, p_left, ty, stroke=p_col, stroke_width=1.7)
        sb.factor_box(bx, ty, p_w, 19.0, p_col, p_lbl, label_size=8.0)

        bus_t_y = ty + y_team_bus
        bus_s_y = ty + y_solo_bus
        end_t = m2_x + 48.0 if idx in returning_rows else m2_x - 18.0
        end_s = m2_x + 48.0 if idx in returning_rows else m2_x + solo_dx

        # Solid Blue Team bus: exits top of Blue circle -> turns right cleanly at ty - 23
        d_team = (
            f"M {blue_cx:.1f} {ty - 13.5:.1f} L {blue_cx:.1f} {bus_t_y + 4.5:.1f} "
            f"Q {blue_cx:.1f} {bus_t_y:.1f} {blue_cx + 4.5:.1f} {bus_t_y:.1f} L {end_t:.1f} {bus_t_y:.1f}"
        )
        sb.path(
            d_team,
            stroke=theme["s_stroke"],
            stroke_width=1.5,
            opacity=0.80,
            layer="wires",
        )

        # Solid Teal Solo bus: exits bottom of Teal circle -> turns right cleanly at ty + 23
        d_solo = (
            f"M {teal_cx:.1f} {ty + 13.5:.1f} L {teal_cx:.1f} {bus_s_y - 4.5:.1f} "
            f"Q {teal_cx:.1f} {bus_s_y:.1f} {teal_cx + 4.5:.1f} {bus_s_y:.1f} L {end_s:.1f} {bus_s_y:.1f}"
        )
        sb.path(
            d_solo,
            stroke=theme["u_stroke"],
            stroke_width=1.5,
            opacity=0.84,
            layer="wires",
        )

    # Event 2 pills + solid parallel buses + returning-team purple 2w bridges + debut Hist priors
    for idx in e2_rows:
        ty = row_ys[idx]
        p_left, _, blue_cx, teal_cx = _draw_closeup_pill(sb, theme, pill2_x, ty)
        bus_t_y = ty + y_team_bus
        bus_s_y = ty + y_solo_bus

        # Solid Blue Team bus inside Event 2 (to M3 T-tap)
        d_team = (
            f"M {blue_cx:.1f} {ty - 13.5:.1f} L {blue_cx:.1f} {bus_t_y + 4.5:.1f} "
            f"Q {blue_cx:.1f} {bus_t_y:.1f} {blue_cx + 4.5:.1f} {bus_t_y:.1f} L {m3_x - 18.0:.1f} {bus_t_y:.1f}"
        )
        sb.path(
            d_team,
            stroke=theme["s_stroke"],
            stroke_width=1.5,
            opacity=0.80,
            layer="wires",
        )

        # Solid Teal Solo bus inside Event 2 (to M3 Solo T-tap)
        d_solo = (
            f"M {teal_cx:.1f} {ty + 13.5:.1f} L {teal_cx:.1f} {bus_s_y - 4.5:.1f} "
            f"Q {teal_cx:.1f} {bus_s_y:.1f} {teal_cx + 4.5:.1f} {bus_s_y:.1f} L {m3_x + solo_dx:.1f} {bus_s_y:.1f}"
        )
        sb.path(
            d_solo,
            stroke=theme["u_stroke"],
            stroke_width=1.5,
            opacity=0.84,
            layer="wires",
        )

        if idx in returning_rows:
            # Smooth merge of Event 1's Team & Solo buses right at Event 1's border into the purple 2w bridge
            merge_x = ev1_x + ev1_w + 6.0
            sb.path(
                f"M {m2_x + 48.0:.1f} {bus_t_y:.1f} C {merge_x - 8:.1f} {bus_t_y:.1f}, {merge_x - 12:.1f} {ty:.1f}, {merge_x:.1f} {ty:.1f}",
                stroke=theme["s_stroke"],
                stroke_width=1.5,
                opacity=0.80,
                layer="wires",
            )
            sb.path(
                f"M {m2_x + 48.0:.1f} {bus_s_y:.1f} C {merge_x - 8:.1f} {bus_s_y:.1f}, {merge_x - 12:.1f} {ty:.1f}, {merge_x:.1f} {ty:.1f}",
                stroke=theme["u_stroke"],
                stroke_width=1.5,
                opacity=0.84,
                layer="wires",
            )
            sb.line(
                merge_x,
                ty,
                p_left,
                ty,
                stroke=theme["f_ou_fill"],
                stroke_width=2.4,
                opacity=0.92,
                layer="wires",
            )
            sb.factor_box(
                656.0, ty, 38.0, 19.0, theme["f_ou_fill"], "2w", label_size=8.4
            )
        else:
            bx = 700.0
            sb.line(
                74.0,
                ty,
                bx - 24.0,
                ty,
                stroke=theme["border"],
                stroke_width=1.1,
                dash="3,3",
                opacity=0.8,
                layer="wires_back",
            )
            sb.line(
                bx + 21.0, ty, p_left, ty, stroke=theme["f_anc_fill"], stroke_width=1.7
            )
            sb.factor_box(
                bx, ty, 42.0, 19.0, theme["f_anc_fill"], "Hist", label_size=8.0
            )

    # -----------------------------------------------------------------------
    # Concise In-Gap Callouts (only where open space clarifies key symbols)
    # -----------------------------------------------------------------------
    # 1. Above Event 1 pills: 2-Part Team Rating
    _draw_callout_card(
        sb,
        theme,
        x=154.0,
        y=112.0,
        w=122.0,
        h=56.0,
        title="2-Part Rating",
        title_color=theme["s_stroke"],
        lines=[
            ("Team: shared (s)", theme["s_stroke"]),
            ("Solo: climb/auto (u)", theme["u_stroke"]),
        ],
        accent=theme["s_stroke"],
    )
    sb.path(
        f"M 176.0 168.0 L 176.0 202.0 Q 176.0 212.0 172.0 218.0 L 168.0 {row_ys[0] - 19.0:.1f}",
        stroke=theme["s_stroke"],
        stroke_width=1.35,
        marker_end="arr-blue",
    )

    # 2. Between Event 1 & Event 2: Time Bridge
    _draw_callout_card(
        sb,
        theme,
        x=574.0,
        y=260.0,
        w=160.0,
        h=56.0,
        title="Time Bridge (2w)",
        title_color=theme["f_ou_fill"],
        lines=[
            ("Links team across events;", theme["text_muted"]),
            ("wider gap allows more drift.", theme["text_muted"]),
        ],
        accent=theme["f_ou_fill"],
    )
    sb.line(
        656.0,
        316.0,
        656.0,
        row_ys[2] - 13.0,
        stroke=theme["f_ou_fill"],
        stroke_width=1.45,
        marker_end="arr-purple",
    )

    # Single-row legend strip
    sb.draw_legend(
        h - 54,
        [
            ("pill", theme["s_stroke"], "Team (s) + Solo (u)"),
            ("fs", theme["red"], "Match Score"),
            ("sq", theme["f_u_fill"], "Solo reading"),
            ("sq", theme["f_delta_fill"], "Field Shift (event offset)"),
            ("sq", theme["f_anc_fill"], "Hist / Rookie prior"),
            ("sq", theme["f_ou_fill"], "Time bridge"),
        ],
    )
    return sb.render()


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for mode, theme in THEMES.items():
        svg = build_closeup_3matches(theme)
        p = OUT_DIR / f"factor_graph_closeup_{mode}.svg"
        p.write_text(svg, encoding="utf-8")
        print(f"Wrote {p.name} ({len(svg):,} bytes)")


if __name__ == "__main__":
    main()
