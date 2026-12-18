"""Generate the single-match Bayesian update SVGs (GitHub Light & Dark).

Illustrates how BPR splits a normal +30 pt alliance surprise across 3 teammates
at Match 1 of an event with different prior means (mu) and uncertainties (sigma),
using exact unit-area Gaussian bell curves and exact variance weighting:
  - Team A (Veteran · 2nd event): 45 +- 4  (var =  16,  3.3%) -> 46.0 +-  3.9 (+1.0)
  - Team B (Veteran · 1st event): 35 +- 8  (var =  64, 13.3%) -> 39.0 +-  7.4 (+4.0)
  - Team C (Rookie  · 1st event): 20 +- 16 (var = 256, 53.3%) -> 36.0 +- 10.9 (+16.0)
  - Match noise:                  sigma=12 (var = 144, 30.0%) -> absorbs 9.0 pts
"""

from __future__ import annotations

import math
from typing import List, Sequence

import numpy as np

from backend.common.predictions.bpr.docs.svg_common import OUT_DIR, SvgBuilder, THEMES


def _norm_pdf(x: np.ndarray, mu: float, sd: float) -> np.ndarray:
    z = (x - mu) / sd
    return np.exp(-0.5 * z * z) / (sd * math.sqrt(2.0 * math.pi))


def _poly_path(
    xs: Sequence[float], ys: Sequence[float], close_y: float | None = None
) -> str:
    pts = [f"{xs[0]:.1f},{ys[0]:.1f}"] + [
        f"{x:.1f},{y:.1f}" for x, y in zip(xs[1:], ys[1:])
    ]
    if close_y is not None:
        return (
            f"M {xs[0]:.1f},{close_y:.1f} L "
            + " L ".join(pts)
            + f" L {xs[-1]:.1f},{close_y:.1f} Z"
        )
    return "M " + " L ".join(pts)


def build_match_solve_svg(theme_name: str) -> str:
    t = THEMES[theme_name]
    is_dark = theme_name == "dark"

    w, h = 1100, 540
    sb = SvgBuilder(w, h, t)

    for name, col in (
        ("arr-muted", t["border_strong"]),
        ("arr-blue", t["s_stroke"]),
        ("arr-teal", t["u_stroke"]),
        ("arr-orange", t["f_anc_rookie_fill"]),
        ("arr-red", t["red"]),
    ):
        sb.add_def(
            f'<marker id="{name}" viewBox="0 0 10 10" refX="6.5" refY="5" markerWidth="10" markerHeight="10" markerUnits="userSpaceOnUse" orient="auto">'
            f'<path d="M 0 1.5 L 9.5 5 L 0 8.5 z" fill="{col}"/></marker>'
        )

    # Exact Kalman / Gaussian factor-graph math
    teams = [
        # (name, role, mu0, sd0, stroke_col, soft_col, arr_id)
        (
            "Team A",
            "Veteran · 2nd event",
            45.0,
            4.0,
            t["s_stroke"],
            t["s_fill"],
            "arr-blue",
        ),
        (
            "Team B",
            "Veteran · 1st event",
            35.0,
            8.0,
            t["u_stroke"],
            t["u_fill"],
            "arr-teal",
        ),
        (
            "Team C",
            "Rookie · 1st event",
            20.0,
            16.0,
            t["f_anc_rookie_fill"],
            t["delta_fill"],
            "arr-orange",
        ),
    ]
    noise_sd = 12.0
    noise_var = noise_sd**2  # 144.0
    surprise = 30.0

    mu_pred = sum(tm[2] for tm in teams)  # 100.0
    total_var = sum(tm[3] ** 2 for tm in teams) + noise_var  # 480.0
    sd_pred = math.sqrt(total_var)  # 21.91
    actual_score = mu_pred + surprise  # 130.0

    post = []
    for name, role, m0, s0, col, soft, arr_id in teams:
        v0 = s0 * s0
        gain = v0 / total_var
        dm = gain * surprise
        m1 = m0 + dm
        s1 = math.sqrt(v0 * (1.0 - gain))
        post.append((name, role, m0, s0, v0, gain, dm, m1, s1, col, soft, arr_id))

    noise_share = noise_var / total_var  # 0.30
    noise_abs = noise_share * surprise  # 9.0

    # ---- Header ----
    sb.text(
        24,
        30,
        "Solving One Match: How Uncertainty Splits a +30 pt Surprise",
        size=15.5,
        weight="700",
    )

    # 3-column layout: 3 identical 322px cards, 43px equal gaps, 24px outer margins (total 1100px)
    top_y = 50.0
    panel_h = 424.0
    col_w = 322.0
    col_gap = 43.0
    c1_x, c1_w = 24.0, col_w
    c2_x, c2_w = c1_x + col_w + col_gap, col_w
    c3_x, c3_w = c2_x + col_w + col_gap, col_w

    # Column panels
    for cx, cw, title, accent in (
        (c1_x, c1_w, "1. Before Match (Prior Beliefs)", t["s_stroke"]),
        (c2_x, c2_w, "2. Match Factor (+30 Surprise)", t["red"]),
        (c3_x, c3_w, "3. After Match (Updated Beliefs)", t["u_stroke"]),
    ):
        sb.rect(
            cx,
            top_y,
            cw,
            panel_h,
            fill=t["panel"],
            stroke=t["border"],
            stroke_width=1.3,
            rx=10,
            layer="panels",
        )
        sb.rect(cx, top_y, cw, 26, fill=accent, opacity=0.13, rx=9, layer="panels")
        sb.text(
            cx + cw / 2,
            top_y + 16.5,
            title,
            size=10.0,
            fill=t["text"],
            weight="700",
            anchor="middle",
        )

    # Shared row geometry for Col 1 & Col 3
    row_top = top_y + 36.0
    row_h = 112.0
    row_gap = 10.0
    row_ys = [row_top + i * (row_h + row_gap) for i in range(3)]

    # Shared team skill axis (0..70 pts) and TRUE common density scale (area = 1 across all 3 rows!)
    x_min, x_max = -5.0, 72.0
    xs_team = np.linspace(x_min, x_max, 220)
    # Max peak is Team A's updated curve (sd = 3.93 -> peak ~ 0.1015)
    y_max_team = float(_norm_pdf(np.array([46.0]), 46.0, 3.93)[0]) * 1.12

    def _draw_team_row(
        col_x: float,
        col_w: float,
        ry: float,
        name: str,
        role: str,
        m0: float,
        s0: float,
        m1: float | None,
        s1: float | None,
        dm: float | None,
        col: str,
        is_after: bool,
        show_axis_ticks: bool,
    ) -> float:
        """Draw one team bell-curve card and return vertical center of card."""
        card_x = col_x + 12.0
        card_w = col_w - 24.0
        sb.rect(
            card_x,
            ry,
            card_w,
            row_h,
            fill=t["surface"],
            stroke=t["border"],
            stroke_width=1.0,
            rx=8,
            layer="panels",
        )
        sb.rect(card_x, ry + 5, 3.2, row_h - 10, fill=col, rx=1.6, layer="panels")

        # Title + role on left, numeric badge on right
        sb.text(card_x + 11, ry + 15.5, name, size=9.2, fill=t["text"], weight="700")
        sb.text(
            card_x + 54, ry + 15.5, role, size=7.8, fill=t["text_subtle"], weight="500"
        )

        if not is_after:
            badge_txt = f"{m0:.0f} ± {s0:.0f}"
            sb.pill_badge(
                card_x + card_w - 64,
                ry + 5,
                56,
                16,
                badge_txt,
                bg=t["badge_bg"],
                fg=col,
                stroke=col,
                size=8.0,
                weight="700",
            )
        else:
            assert m1 is not None and s1 is not None and dm is not None
            badge_txt = f"{m1:.1f} ± {s1:.1f}  (+{dm:.0f})"
            sb.pill_badge(
                card_x + card_w - 108,
                ry + 5,
                100,
                16,
                badge_txt,
                bg=t["badge_bg"],
                fg=col,
                stroke=col,
                size=7.9,
                weight="700",
            )

        # Plot frame inside card
        px0 = card_x + 14.0
        px1 = card_x + card_w - 12.0
        py_base = ry + row_h - (18.0 if show_axis_ticks else 11.0)
        py_top = ry + 26.0

        def mx(v: float) -> float:
            return px0 + (v - x_min) / (x_max - x_min) * (px1 - px0)

        def my(v: float) -> float:
            return py_base - (v / y_max_team) * (py_base - py_top)

        # Subtle vertical gridlines
        for xv in (0, 20, 40, 60):
            gx = mx(xv)
            sb.line(
                gx,
                py_top,
                gx,
                py_base,
                stroke=t["border"],
                stroke_width=0.6,
                opacity=0.45,
                layer="bg",
            )
            if show_axis_ticks:
                sb.text(
                    gx,
                    py_base + 11.5,
                    str(xv),
                    size=7.5,
                    fill=t["text_subtle"],
                    anchor="middle",
                    mono=True,
                )
        sb.line(
            px0,
            py_base,
            px1,
            py_base,
            stroke=t["border_strong"],
            stroke_width=1.0,
            layer="panels",
        )

        pdf0 = _norm_pdf(xs_team, m0, s0)
        xs_px = [mx(v) for v in xs_team]
        ys0_px = [my(v) for v in pdf0]

        if not is_after:
            # Shaded +-1 sigma core + full curve
            m1s = (xs_team >= m0 - s0) & (xs_team <= m0 + s0)
            sb.path(
                _poly_path(
                    [mx(v) for v in xs_team[m1s]],
                    [my(v) for v in pdf0[m1s]],
                    close_y=py_base,
                ),
                stroke="none",
                fill=col,
                opacity=0.20 if not is_dark else 0.28,
                layer="wires_back",
            )
            sb.path(
                _poly_path(xs_px, ys0_px, close_y=py_base),
                stroke="none",
                fill=col,
                opacity=0.08 if not is_dark else 0.12,
                layer="wires_back",
            )
            sb.path(
                _poly_path(xs_px, ys0_px), stroke=col, stroke_width=2.0, layer="wires"
            )
            # Mean dashed vertical line
            x_m0 = mx(m0)
            y_m0 = my(float(_norm_pdf(np.array([m0]), m0, s0)[0]))
            sb.line(
                x_m0,
                py_base,
                x_m0,
                y_m0,
                stroke=col,
                stroke_width=1.1,
                dash="2.5,2",
                layer="wires",
            )
            # Width indicator label for clarity
            width_lbl = (
                "narrow (confident)"
                if s0 <= 5
                else ("medium" if s0 <= 10 else "wide (uncertain)")
            )
            if s0 <= 5:
                sb.text(
                    mx(16),
                    py_top + 18,
                    width_lbl,
                    size=7.6,
                    fill=t["text_subtle"],
                    weight="600",
                    anchor="middle",
                )
                sb.line(
                    mx(31),
                    py_top + 16,
                    mx(m0 - s0 - 1.5),
                    py_top + 26,
                    stroke=t["border_strong"],
                    stroke_width=0.9,
                    dash="2,2",
                    layer="labels",
                )
            elif s0 >= 15:
                sb.text(
                    mx(54),
                    py_top + 18,
                    width_lbl,
                    size=7.6,
                    fill=t["text_subtle"],
                    weight="600",
                    anchor="middle",
                )
                sb.line(
                    mx(41),
                    py_top + 21,
                    mx(m0 + s0 - 2),
                    my(float(_norm_pdf(np.array([m0 + s0 - 2]), m0, s0)[0])) - 2,
                    stroke=t["border_strong"],
                    stroke_width=0.9,
                    dash="2,2",
                    layer="labels",
                )
        else:
            assert m1 is not None and s1 is not None and dm is not None
            pdf1 = _norm_pdf(xs_team, m1, s1)
            ys1_px = [my(v) for v in pdf1]

            # Faded dashed Before curve
            sb.path(
                _poly_path(xs_px, ys0_px),
                stroke=t["border_strong"],
                stroke_width=1.4,
                dash="3,2.5",
                opacity=0.85,
                layer="wires",
            )
            x_m0 = mx(m0)
            sb.line(
                x_m0,
                py_base,
                x_m0,
                my(float(_norm_pdf(np.array([m0]), m0, s0)[0])),
                stroke=t["border_strong"],
                stroke_width=0.9,
                dash="2,2",
                opacity=0.7,
                layer="wires_back",
            )

            # Solid After curve + shaded +-1 sigma core
            m1s = (xs_team >= m1 - s1) & (xs_team <= m1 + s1)
            sb.path(
                _poly_path(
                    [mx(v) for v in xs_team[m1s]],
                    [my(v) for v in pdf1[m1s]],
                    close_y=py_base,
                ),
                stroke="none",
                fill=col,
                opacity=0.22 if not is_dark else 0.30,
                layer="wires_back",
            )
            sb.path(
                _poly_path(xs_px, ys1_px, close_y=py_base),
                stroke="none",
                fill=col,
                opacity=0.09 if not is_dark else 0.13,
                layer="wires_back",
            )
            sb.path(
                _poly_path(xs_px, ys1_px), stroke=col, stroke_width=2.2, layer="wires"
            )
            x_m1 = mx(m1)
            y_m1 = my(float(_norm_pdf(np.array([m1]), m1, s1)[0]))
            sb.line(
                x_m1,
                py_base,
                x_m1,
                y_m1,
                stroke=col,
                stroke_width=1.2,
                dash="2.5,2",
                layer="wires",
            )

            # Shift callout arrow/note
            if dm >= 10.0:
                arr_y = py_top + 14.0
                sb.line(
                    x_m0,
                    arr_y,
                    x_m1 - 3.5,
                    arr_y,
                    stroke=col,
                    stroke_width=1.8,
                    marker_end="arr-orange",
                    layer="labels",
                )
                sb.text(
                    0.5 * (x_m0 + x_m1),
                    arr_y - 4.5,
                    f"+{dm:.0f} pts · narrower",
                    size=7.8,
                    fill=col,
                    weight="700",
                    anchor="middle",
                )
            elif dm >= 3.0:
                arr_y = py_top + 22.0
                sb.line(
                    x_m0,
                    arr_y,
                    x_m1 - 3.5,
                    arr_y,
                    stroke=col,
                    stroke_width=1.6,
                    marker_end="arr-teal",
                    layer="labels",
                )
                sb.text(
                    x_m1 + 8,
                    arr_y + 3.0,
                    f"+{dm:.0f} pts",
                    size=7.8,
                    fill=col,
                    weight="700",
                )
            else:
                sb.text(
                    mx(16),
                    py_top + 18,
                    "barely moves (+1)",
                    size=7.6,
                    fill=col,
                    weight="600",
                    anchor="middle",
                )

        return ry + row_h / 2

    # Draw Col 1 & Col 3 rows
    c1_mids: List[float] = []
    c3_mids: List[float] = []
    for i, (name, role, m0, s0, v0, gain, dm, m1, s1, col, soft, arr_id) in enumerate(
        post
    ):
        ry = row_ys[i]
        c1_mids.append(
            _draw_team_row(
                c1_x,
                c1_w,
                ry,
                name,
                role,
                m0,
                s0,
                None,
                None,
                None,
                col,
                is_after=False,
                show_axis_ticks=True,
            )
        )
        c3_mids.append(
            _draw_team_row(
                c3_x,
                c3_w,
                ry,
                name,
                role,
                m0,
                s0,
                m1,
                s1,
                dm,
                col,
                is_after=True,
                show_axis_ticks=True,
            )
        )

    # Bottom footer inside Col 1 and Col 3
    sb.text(
        c1_x + c1_w / 2,
        top_y + panel_h - 10.5,
        f"Predicted alliance = {mu_pred:.0f} pts (±{sd_pred:.0f} w/ match noise)",
        size=8.0,
        fill=t["text_muted"],
        weight="600",
        anchor="middle",
    )
    new_sum = sum(p[7] for p in post)
    sb.text(
        c3_x + c3_w / 2,
        top_y + panel_h - 10.5,
        f"Updated sum = {new_sum:.0f} pts · all 6 robots update jointly",
        size=8.0,
        fill=t["text_muted"],
        weight="600",
        anchor="middle",
    )

    # =========================================================================
    # COLUMN 2: Match Observation (+30 Surprise) + Variance-Weighted Split
    # =========================================================================
    # Top Card in Col 2: Predicted Alliance Curve vs Actual 130
    m_card_x, m_card_y, m_card_w, m_card_h = (
        c2_x + 12.0,
        top_y + 36.0,
        c2_w - 24.0,
        152.0,
    )
    sb.rect(
        m_card_x,
        m_card_y,
        m_card_w,
        m_card_h,
        fill=t["surface"],
        stroke=t["border"],
        stroke_width=1.0,
        rx=8,
        layer="panels",
    )
    sb.text(
        m_card_x + 12,
        m_card_y + 16,
        "Alliance Score Observation",
        size=9.0,
        fill=t["text"],
        weight="700",
    )
    sb.pill_badge(
        m_card_x + m_card_w - 92,
        m_card_y + 5.5,
        82,
        16,
        "Actual: 130",
        bg=t["red_soft"],
        fg=t["red"],
        stroke=t["red"],
        size=8.0,
        weight="700",
    )

    ax0, ax1 = m_card_x + 16.0, m_card_x + m_card_w - 16.0
    ay_base, ay_top = m_card_y + 124.0, m_card_y + 42.0
    a_min, a_max = 35.0, 170.0

    def amx(v: float) -> float:
        return ax0 + (v - a_min) / (a_max - a_min) * (ax1 - ax0)

    xs_al = np.linspace(a_min, a_max, 180)
    pdf_al = _norm_pdf(xs_al, mu_pred, sd_pred)
    ay_max = float(pdf_al.max()) * 1.18

    def amy(v: float) -> float:
        return ay_base - (v / ay_max) * (ay_base - ay_top)

    for av in (50, 100, 150):
        gx = amx(av)
        sb.line(
            gx,
            ay_top,
            gx,
            ay_base,
            stroke=t["border"],
            stroke_width=0.6,
            opacity=0.5,
            layer="bg",
        )
        sb.text(
            gx,
            ay_base + 12.0,
            str(av),
            size=7.6,
            fill=t["text_subtle"],
            anchor="middle",
            mono=True,
        )
    sb.line(
        ax0,
        ay_base,
        ax1,
        ay_base,
        stroke=t["border_strong"],
        stroke_width=1.0,
        layer="panels",
    )

    sb.path(
        _poly_path([amx(v) for v in xs_al], [amy(v) for v in pdf_al], close_y=ay_base),
        stroke="none",
        fill=t["s_stroke"],
        opacity=0.14 if not is_dark else 0.20,
        layer="wires_back",
    )
    sb.path(
        _poly_path([amx(v) for v in xs_al], [amy(v) for v in pdf_al]),
        stroke=t["s_stroke"],
        stroke_width=1.9,
        layer="wires",
    )

    # Predicted mean pin (100) and Actual score pin (130)
    x100, x130 = amx(mu_pred), amx(actual_score)
    sb.line(
        x100,
        ay_base,
        x100,
        ay_top + 2,
        stroke=t["s_stroke"],
        stroke_width=1.2,
        dash="3,2",
        layer="wires",
    )
    sb.text(
        x100 - 7,
        ay_top + 3,
        "Pred 100",
        size=7.6,
        fill=t["s_stroke"],
        weight="700",
        anchor="end",
    )

    sb.line(
        x130,
        ay_base,
        x130,
        ay_top - 4,
        stroke=t["red"],
        stroke_width=2.2,
        layer="wires",
    )
    sb.circle(
        x130,
        amy(float(_norm_pdf(np.array([actual_score]), mu_pred, sd_pred)[0])),
        4.0,
        fill=t["red"],
        stroke=t["surface"],
        stroke_width=1.2,
        layer="nodes",
    )

    # Surprise bracket arrow 100 -> 130
    br_y = ay_top + 2.0
    sb.line(
        x100 + 2,
        br_y,
        x130 - 5.0,
        br_y,
        stroke=t["red"],
        stroke_width=1.8,
        marker_end="arr-red",
        layer="labels",
    )
    sb.pill_badge(
        0.5 * (x100 + x130) - 24,
        br_y - 18,
        48,
        15,
        "+30",
        bg=t["red"],
        fg="#ffffff",
        size=8.0,
        weight="700",
    )

    # Bottom Card in Col 2: Variance-Weighted Split (aligned bottom edge y=442 with Col 1 & Col 3)
    s_card_y = m_card_y + m_card_h + 12.0
    s_card_h = 192.0
    sb.rect(
        m_card_x,
        s_card_y,
        m_card_w,
        s_card_h,
        fill=t["surface"],
        stroke=t["border"],
        stroke_width=1.0,
        rx=8,
        layer="panels",
    )
    sb.text(
        m_card_x + 12,
        s_card_y + 16.5,
        "Credit Share by Variance (σ²)",
        size=9.0,
        fill=t["text"],
        weight="700",
    )
    sb.text(
        m_card_x + m_card_w - 12,
        s_card_y + 16.5,
        f"Σσ² = {total_var:.0f}",
        size=8.0,
        fill=t["text_subtle"],
        weight="600",
        anchor="end",
        mono=True,
    )

    split_rows = [
        (
            "Team A",
            f"σ²={16}",
            post[0][5],
            f"+{post[0][6]:.0f} pt",
            t["s_stroke"],
            False,
        ),
        (
            "Team B",
            f"σ²={64}",
            post[1][5],
            f"+{post[1][6]:.0f} pts",
            t["u_stroke"],
            False,
        ),
        (
            "Team C",
            f"σ²={256}",
            post[2][5],
            f"+{post[2][6]:.0f} pts",
            t["f_anc_rookie_fill"],
            False,
        ),
        (
            "Match noise",
            f"σ²={144}",
            noise_share,
            f"{noise_abs:.0f} pts",
            t["border_strong"],
            True,
        ),
    ]

    bar_x = m_card_x + 80.0
    bar_max_w = 144.0
    sy = s_card_y + 38.0
    split_mids: List[float] = []
    for lbl, v_txt, share, delta_txt, col, is_noise in split_rows:
        sb.text(
            m_card_x + 12,
            sy + 11,
            lbl,
            size=8.3,
            fill=t["text"] if not is_noise else t["text_muted"],
            weight="700" if not is_noise else "600",
        )
        sb.text(
            m_card_x + 12, sy + 22, v_txt, size=7.2, fill=t["text_subtle"], mono=True
        )

        # Background track (subtle full-100% scale)
        sb.rect(
            bar_x,
            sy + 4,
            bar_max_w,
            14,
            fill=t["panel_alt"],
            stroke=t["border"],
            stroke_width=0.6,
            opacity=0.75,
            rx=3.5,
            layer="bg",
        )
        bw = max(bar_max_w * share, 5.0)
        if is_noise:
            sb.rect(
                bar_x,
                sy + 4,
                bw,
                14,
                fill=t["panel"],
                stroke=t["border_strong"],
                stroke_width=1.2,
                dash="2.5,2",
                rx=3.5,
                layer="nodes",
            )
        else:
            sb.rect(bar_x, sy + 4, bw, 14, fill=col, rx=3.5, layer="nodes")

        # Share % anchored directly at the tip of the bar, exact pt shift right-aligned
        sb.text(
            bar_x + bw + 6,
            sy + 14.0,
            f"{share * 100:.0f}%",
            size=7.8,
            fill=col if not is_noise else t["text_subtle"],
            weight="700",
            mono=True,
        )
        sb.text(
            m_card_x + m_card_w - 10,
            sy + 14.0,
            delta_txt,
            size=8.4,
            fill=col if not is_noise else t["text_muted"],
            weight="700",
            anchor="end",
            mono=True,
        )
        split_mids.append(sy + 11.0)
        sy += 34.5

    sb.text(
        m_card_x + m_card_w / 2,
        s_card_y + s_card_h - 10.0,
        "21 pts update teams · 9 pts absorbed as randomness",
        size=7.7,
        fill=t["text_subtle"],
        anchor="middle",
    )

    # =========================================================================
    # CONNECTING ARROWS BETWEEN COLUMNS
    # =========================================================================
    # Col 1 -> Col 2: subtle 3-row collector bracket showing all 3 teams sum into Alliance Prediction
    brk_x = c1_x + c1_w + 14.0
    y_feed12 = m_card_y + m_card_h / 2
    for ym in c1_mids:
        sb.line(
            c1_x + c1_w + 1,
            ym,
            brk_x,
            ym,
            stroke=t["border_strong"],
            stroke_width=1.3,
            opacity=0.75,
            layer="wires",
        )
    sb.line(
        brk_x,
        c1_mids[0],
        brk_x,
        c1_mids[-1],
        stroke=t["border_strong"],
        stroke_width=1.3,
        opacity=0.75,
        layer="wires",
    )
    sb.line(
        brk_x,
        y_feed12,
        c2_x - 4.5,
        y_feed12,
        stroke=t["border_strong"],
        stroke_width=2.0,
        marker_end="arr-muted",
        layer="wires",
    )
    sb.text(
        0.5 * (brk_x + c2_x - 3.0),
        y_feed12 - 7,
        "sum",
        size=7.6,
        fill=t["text_subtle"],
        weight="700",
        anchor="middle",
    )

    # Col 2 -> Col 3: crisp rounded-orthogonal connectors with dead-straight horizontal lead-ins
    x_src = c2_x + c2_w + 1.0
    x_dst = c3_x - 4.5  # refX=6.5 -> tip sits at x_dst + 3.0 = c3_x - 1.5
    turn_xs = (x_src + 12.0, x_src + 20.0, x_src + 16.0)
    widths = (1.3, 2.2, 3.4)
    for i in range(3):
        _, _, _, _, _, _, dm, _, _, col, _, arr_id = post[i]
        ys = split_mids[i]
        yd = c3_mids[i]
        xt = turn_xs[i]
        r = min(6.0, abs(yd - ys) / 2.0)
        sgn = 1.0 if yd > ys else -1.0
        d = (
            f"M {x_src:.1f} {ys:.1f} "
            f"L {xt - r:.1f} {ys:.1f} "
            f"Q {xt:.1f} {ys:.1f} {xt:.1f} {ys + sgn * r:.1f} "
            f"L {xt:.1f} {yd - sgn * r:.1f} "
            f"Q {xt:.1f} {yd:.1f} {xt + r:.1f} {yd:.1f} "
            f"L {x_dst:.1f} {yd:.1f}"
        )
        sb.path(
            d,
            stroke=col,
            stroke_width=widths[i],
            opacity=0.92,
            marker_end=arr_id,
            layer="wires",
        )

    # ---- Single-Row Legend ----
    sb.draw_legend(
        h - 52,
        [
            ("dash", t["border_strong"], "Before match"),
            ("sq", t["s_stroke"], "Veteran · 2nd event"),
            ("sq", t["u_stroke"], "Veteran · 1st event"),
            ("sq", t["f_anc_rookie_fill"], "Rookie · 1st event"),
            ("sq", t["red"], "Actual score"),
            ("circ", t["border_strong"], "Match noise (30% absorbed)"),
        ],
    )

    return sb.render()


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for mode in ("light", "dark"):
        svg = build_match_solve_svg(mode)
        out = OUT_DIR / f"factor_graph_match_update_{mode}.svg"
        out.write_text(svg, encoding="utf-8")
        print(f"Wrote {out.name} ({len(svg):,} bytes)")


if __name__ == "__main__":
    main()
