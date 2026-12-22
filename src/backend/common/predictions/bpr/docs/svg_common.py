"""Shared SVG builder and GitHub Light / Dark themes for BPR factor graph diagrams."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

OUT_DIR = Path(__file__).parent

THEMES: Dict[str, Dict[str, str]] = {
    "light": {
        "bg": "#ffffff",
        "panel": "#f8fafc",
        "panel_alt": "#f1f5f9",
        "border": "#cbd5e1",
        "border_strong": "#94a3b8",
        "text": "#0f172a",
        "text_muted": "#475569",
        "text_subtle": "#64748b",
        "surface": "#ffffff",
        "s_stroke": "#1d4ed8",
        "s_fill": "#eff6ff",
        "u_stroke": "#0f766e",
        "u_fill": "#f0fdfa",
        "capsule_bg": "#ffffff",
        "capsule_stroke": "#94a3b8",
        "kappa_stroke": "#94a3b8",
        "delta_stroke": "#b45309",
        "delta_fill": "#fffbeb",
        "f_delta_fill": "#d97706",
        "f_anc_fill": "#2563eb",
        "f_anc_rookie_fill": "#ea580c",
        "f_u_fill": "#0d9488",
        "f_diff_fill": "#64748b",
        "f_ou_fill": "#7c3aed",
        "f_bt_fill": "#4f46e5",
        "bt_stroke": "#4f46e5",
        "bt_fill": "#eef2ff",
        "red": "#dc2626",
        "red_soft": "#fee2e2",
        "blue": "#2563eb",
        "blue_soft": "#dbeafe",
        "wire": "#64748b",
        "halo": "#ffffff",
        "layer2_bg": "#f8fafc",
        "layer2_stroke": "#64748b",
        "badge_bg": "#f1f5f9",
        "badge_text": "#334155",
    },
    "dark": {
        "bg": "#0d1117",
        "panel": "#161b22",
        "panel_alt": "#1c2330",
        "border": "#30363d",
        "border_strong": "#484f58",
        "text": "#e6edf3",
        "text_muted": "#9ca3af",
        "text_subtle": "#8b949e",
        "surface": "#0d1117",
        "s_stroke": "#60a5fa",
        "s_fill": "#172554",
        "u_stroke": "#2dd4bf",
        "u_fill": "#134e4a",
        "capsule_bg": "#161b22",
        "capsule_stroke": "#484f58",
        "kappa_stroke": "#6e7681",
        "delta_stroke": "#fbbf24",
        "delta_fill": "#451a03",
        "f_delta_fill": "#f59e0b",
        "f_anc_fill": "#3b82f6",
        "f_anc_rookie_fill": "#f97316",
        "f_u_fill": "#14b8a6",
        "f_diff_fill": "#8b949e",
        "f_ou_fill": "#a855f7",
        "f_bt_fill": "#818cf8",
        "bt_stroke": "#818cf8",
        "bt_fill": "#1e1b4b",
        "red": "#f87171",
        "red_soft": "#450a0a",
        "blue": "#60a5fa",
        "blue_soft": "#172554",
        "wire": "#8b949e",
        "halo": "#161b22",
        "layer2_bg": "#161b22",
        "layer2_stroke": "#6e7681",
        "badge_bg": "#21262d",
        "badge_text": "#c9d1d9",
    },
}

FONT_SANS = (
    '-apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif'
)
FONT_MONO = '"SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace'


class SvgBuilder:
    def __init__(self, width: int, height: int, theme: Dict[str, str]) -> None:
        self.w = width
        self.h = height
        self.t = theme
        self.defs: List[str] = []
        self.layers: Dict[str, List[str]] = {
            "bg": [],
            "panels": [],
            "wires_back": [],
            "wires": [],
            "nodes": [],
            "labels": [],
        }

    def add(self, elem: str, layer: str = "nodes") -> None:
        self.layers[layer].append(elem)

    def add_def(self, elem: str) -> None:
        self.defs.append(elem)

    def rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        fill: str = "none",
        stroke: str = "none",
        stroke_width: float = 1.0,
        rx: float = 0,
        dash: str = "",
        opacity: float = 1.0,
        layer: str = "nodes",
    ) -> None:
        attrs = [
            f'x="{x:.1f}"',
            f'y="{y:.1f}"',
            f'width="{w:.1f}"',
            f'height="{h:.1f}"',
            f'fill="{fill}"',
        ]
        if stroke != "none":
            attrs.append(f'stroke="{stroke}"')
            attrs.append(f'stroke-width="{stroke_width:.2f}"')
        if rx > 0:
            attrs.append(f'rx="{rx:.1f}"')
        if dash:
            attrs.append(f'stroke-dasharray="{dash}"')
        if opacity < 1.0:
            attrs.append(f'opacity="{opacity:.2f}"')
        self.add(f"<rect {' '.join(attrs)}/>", layer)

    def circle(
        self,
        cx: float,
        cy: float,
        r: float,
        fill: str,
        stroke: str = "none",
        stroke_width: float = 1.5,
        dash: str = "",
        layer: str = "nodes",
    ) -> None:
        attrs = [
            f'cx="{cx:.1f}"',
            f'cy="{cy:.1f}"',
            f'r="{r:.1f}"',
            f'fill="{fill}"',
        ]
        if stroke != "none":
            attrs.append(f'stroke="{stroke}"')
            attrs.append(f'stroke-width="{stroke_width:.2f}"')
        if dash:
            attrs.append(f'stroke-dasharray="{dash}"')
        self.add(f"<circle {' '.join(attrs)}/>", layer)

    def line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        stroke: str,
        stroke_width: float = 1.5,
        dash: str = "",
        opacity: float = 1.0,
        marker_end: str = "",
        layer: str = "wires",
    ) -> None:
        attrs = [
            f'x1="{x1:.1f}"',
            f'y1="{y1:.1f}"',
            f'x2="{x2:.1f}"',
            f'y2="{y2:.1f}"',
            f'stroke="{stroke}"',
            f'stroke-width="{stroke_width:.2f}"',
            'stroke-linecap="round"',
        ]
        if dash:
            attrs.append(f'stroke-dasharray="{dash}"')
        if opacity < 1.0:
            attrs.append(f'opacity="{opacity:.2f}"')
        if marker_end:
            attrs.append(f'marker-end="url(#{marker_end})"')
        self.add(f"<line {' '.join(attrs)}/>", layer)

    def path(
        self,
        d: str,
        stroke: str,
        stroke_width: float = 1.5,
        fill: str = "none",
        dash: str = "",
        opacity: float = 1.0,
        marker_end: str = "",
        layer: str = "wires",
    ) -> None:
        attrs = [f'd="{d}"', f'fill="{fill}"']
        if stroke != "none":
            attrs.append(f'stroke="{stroke}"')
            attrs.append(f'stroke-width="{stroke_width:.2f}"')
            attrs.append('stroke-linecap="round"')
            attrs.append('stroke-linejoin="round"')
        if dash:
            attrs.append(f'stroke-dasharray="{dash}"')
        if opacity < 1.0:
            attrs.append(f'opacity="{opacity:.2f}"')
        if marker_end:
            attrs.append(f'marker-end="url(#{marker_end})"')
        self.add(f"<path {' '.join(attrs)}/>", layer)

    def text(
        self,
        x: float,
        y: float,
        txt: str,
        size: float = 12,
        fill: str = "",
        weight: str = "400",
        anchor: str = "start",
        mono: bool = False,
        italic: bool = False,
        layer: str = "labels",
    ) -> None:
        color = fill or self.t["text"]
        font = FONT_MONO if mono else FONT_SANS
        style = ' font-style="italic"' if italic else ""
        esc = html.escape(txt)
        self.add(
            f'<text x="{x:.1f}" y="{y:.1f}" font-family=\'{font}\' font-size="{size:.1f}" '
            f'font-weight="{weight}" fill="{color}" text-anchor="{anchor}"{style}>{esc}</text>',
            layer,
        )

    def pill_badge(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        txt: str,
        bg: str,
        fg: str,
        stroke: str = "none",
        size: float = 9.2,
        weight: str = "600",
        layer: str = "labels",
    ) -> None:
        self.rect(
            x, y, w, h, fill=bg, stroke=stroke, stroke_width=1.0, rx=h / 2, layer=layer
        )
        self.text(
            x + w / 2,
            y + h / 2 + size * 0.35,
            txt,
            size=size,
            fill=fg,
            weight=weight,
            anchor="middle",
            layer=layer,
        )

    def factor_box(
        self,
        cx: float,
        cy: float,
        w: float,
        h: float,
        fill: str,
        label: str,
        label_color: str = "#ffffff",
        label_size: float = 8.8,
        sublabel: str = "",
        sub_dy: float = 11,
        layer: str = "nodes",
    ) -> None:
        """Rounded square/rectangle representing a factor (clue or rule)."""
        self.rect(cx - w / 2, cy - h / 2, w, h, fill=fill, rx=4.0, layer=layer)
        self.text(
            cx,
            cy + label_size * 0.35,
            label,
            size=label_size,
            fill=label_color,
            weight="700",
            anchor="middle",
            layer="labels",
        )
        if sublabel:
            self.text(
                cx,
                cy + h / 2 + sub_dy,
                sublabel,
                size=8.2,
                fill=self.t["text_subtle"],
                anchor="middle",
                layer="labels",
            )

    def draw_legend(
        self, y: float, items: Sequence[Tuple[str, str, str]], extra_note: str = ""
    ) -> None:
        self.rect(
            20,
            y,
            self.w - 40,
            58 if extra_note else 38,
            fill=self.t["panel"],
            stroke=self.t["border"],
            stroke_width=1.0,
            rx=8,
            layer="panels",
        )
        est_widths = [
            (34 if kind == "pill" else 24) + len(lbl) * 5.6 for kind, _, lbl in items
        ]
        total_w = sum(est_widths)
        avail = self.w - 72
        gap = (
            max((avail - total_w) / max(len(items) - 1, 1), 6.0)
            if len(items) > 1
            else 0.0
        )
        scale = min(1.0, avail / max(total_w + gap * max(len(items) - 1, 0), 1.0))
        x = 38.0
        cy = y + 19.0
        for (kind, color, label), ew in zip(items, est_widths):
            if kind == "sq":
                self.rect(x - 6, cy - 6, 12, 12, fill=color, rx=2.5, layer="nodes")
            elif kind == "fs":
                self.rect(
                    x - 7, cy - 5.5, 7, 11, fill=self.t["red"], rx=1.5, layer="nodes"
                )
                self.rect(
                    x, cy - 5.5, 7, 11, fill=self.t["blue"], rx=1.5, layer="nodes"
                )
            elif kind == "circ":
                self.circle(
                    x,
                    cy,
                    6.2,
                    fill=self.t["surface"],
                    stroke=color,
                    stroke_width=1.8,
                    layer="nodes",
                )
            elif kind == "pill":
                self.rect(
                    x - 10,
                    cy - 6.8,
                    20,
                    13.6,
                    fill=self.t["capsule_bg"],
                    stroke=self.t["s_stroke"],
                    stroke_width=1.25,
                    rx=6.8,
                    layer="nodes",
                )
                self.circle(
                    x - 4.2,
                    cy,
                    3.4,
                    fill=self.t["s_fill"],
                    stroke=self.t["s_stroke"],
                    stroke_width=1.1,
                    layer="nodes",
                )
                self.circle(
                    x + 4.2,
                    cy,
                    3.4,
                    fill=self.t["u_fill"],
                    stroke=self.t["u_stroke"],
                    stroke_width=1.1,
                    layer="nodes",
                )
            elif kind == "dash":
                self.line(
                    x - 8,
                    cy,
                    x + 8,
                    cy,
                    stroke=color,
                    stroke_width=2.0,
                    dash="3,2",
                    layer="nodes",
                )
            lbl_offset = 14 if kind == "pill" else 11
            self.text(
                x + lbl_offset,
                cy + 3.4,
                label,
                size=9.2 * scale,
                fill=self.t["text_muted"],
                weight="500",
            )
            x += (ew + gap) * scale
        if extra_note:
            self.text(32, y + 45, extra_note, size=9.2, fill=self.t["text_subtle"])

    def render(self) -> str:
        parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" '
            f'width="{self.w}" height="{self.h}" role="img">',
        ]
        if self.defs:
            parts.append("<defs>" + "".join(self.defs) + "</defs>")
        parts.append(
            f'<rect width="{self.w}" height="{self.h}" fill="{self.t["bg"]}"/>'
        )
        for key in ("bg", "panels", "wires_back", "wires", "nodes", "labels"):
            if self.layers[key]:
                parts.append(
                    f'<g id="layer-{key}">' + "".join(self.layers[key]) + "</g>"
                )
        parts.append("</svg>")
        return "\n".join(parts)
