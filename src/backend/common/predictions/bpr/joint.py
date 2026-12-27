"""Joint red/blue score law tilted by robot-role matchups (`bpr`).

`ScoreGrid` starts from the two native integer score PMFs. An exponential tilt on the sign
of the score difference anchors them to the win link's probability, and a second tilt on
each side's own score rank moves mass between low and high scores. The win, tie, and score
marginals all come from the same joint law, so they always agree with each other.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Tuple

import numpy as np

from backend.common.predictions.bpr.rulebook import clamp

_SLOPE_PRIOR_VAR = 0.008
_SEASON_KEEP = 0.85
_MAX_TILT = 8.0
_SQRT6 = math.sqrt(6.0)


def _below(x: np.ndarray) -> np.ndarray:
    """Exclusive prefix sum, which keeps tail precision that `1 - cdf` would lose."""
    out = np.empty_like(x)
    out[0] = 0.0
    np.cumsum(x[:-1], out=out[1:])
    return out


def _integrate(
    mass: np.ndarray, w_below: float, w_equal: float, w_above: float
) -> np.ndarray:
    """At each score, the weighted sum of `mass` strictly below, equal to, and above it."""
    return w_below * _below(mass) + w_equal * mass + w_above * _below(mass[::-1])[::-1]


@dataclass(frozen=True, slots=True)
class JointLaw:
    """`Q[i, j] = left[i] * right[j] * (win, tie, loss)` by the sign of `i - j`, with marginals."""

    left: np.ndarray
    right: np.ndarray
    factors: Tuple[float, float, float]  # (win, tie, loss)
    red: np.ndarray
    blue: np.ndarray
    win: float  # Includes half of `draw`
    draw: float


@dataclass(frozen=True, slots=True)
class ScoreForecast:
    """Convex mixture of the anchored law and the role-tilted law on one score grid."""

    anchor: JointLaw
    role: JointLaw
    weight: float
    red: np.ndarray
    blue: np.ndarray
    win: float
    draw: float

    @classmethod
    def mix(cls, anchor: JointLaw, role: JointLaw, weight: float) -> "ScoreForecast":
        keep = 1.0 - weight
        return cls(
            anchor=anchor,
            role=role,
            weight=weight,
            red=keep * anchor.red + weight * role.red,
            blue=keep * anchor.blue + weight * role.blue,
            win=keep * anchor.win + weight * role.win,
            draw=keep * anchor.draw + weight * role.draw,
        )


class ScoreGrid:
    """Two independent integer score PMFs on one support, with O(N) joint tilts."""

    __slots__ = ("r", "b", "u", "v", "_above", "_under", "_equal")

    def __init__(self, red_pmf: np.ndarray, blue_pmf: np.ndarray) -> None:
        size = max(len(red_pmf), len(blue_pmf))
        self.r, self.u = self._side(red_pmf, size)
        self.b, self.v = self._side(blue_pmf, size)
        self._above = float(self.r @ _below(self.b))
        self._under = float(self.b @ _below(self.r))
        self._equal = float(self.r @ self.b)

    @staticmethod
    def _side(pmf: np.ndarray, size: int) -> Tuple[np.ndarray, np.ndarray]:
        """Return the padded PMF and its standardized mid-rank score statistic."""
        p = np.zeros(size, dtype=float)
        p[: len(pmf)] = pmf / pmf.sum()
        return p, _SQRT6 * (_below(p) + 0.5 * p - 0.5)

    def anchor(self, p_win: float) -> Optional[float]:
        """Minimum-KL sign tilt whose red win plus half draw mass equals `p_win`.

        Returns None when the two PMFs overlap too little for any finite tilt to reach it.
        """
        a = (1.0 - p_win) * self._above
        b = (0.5 - p_win) * self._equal
        c = p_win * self._under
        if a == b == c == 0.0:
            return 0.0
        if (a == 0.0 and b <= 0.0) or (c == 0.0 and b >= 0.0):
            return None
        root = math.hypot(b, 2.0 * math.sqrt(a) * math.sqrt(c))
        if b >= 0.0:
            return math.log(2.0 * c) - math.log(root + b)
        return math.log(root - b) - math.log(2.0 * a)

    def law(self, anchor: float, tilt: float = 0.0) -> JointLaw:
        """Normalize the joint law under a sign tilt and an opposing score-rank tilt."""
        left, right = self.r, self.b
        if tilt != 0.0:
            left = left * np.exp(tilt * self.u)
            right = right * np.exp(-tilt * self.v)
        shift = abs(anchor)
        loss, tie, win = (math.exp(x - shift) for x in (-anchor, 0.0, anchor))
        red = left * _integrate(right, win, tie, loss)
        blue = right * _integrate(left, loss, tie, win)
        z = float(red.sum())
        if not math.isfinite(z) or z <= 0.0:
            raise ArithmeticError(f"Joint score law has invalid normalizer {z}")
        draw = float(tie * (left @ right) / z)
        p_win = float(win * (left @ _below(right)) / z + 0.5 * draw)
        return JointLaw(
            left=left,
            right=right,
            factors=(win / z, tie / z, loss / z),
            red=red / z,
            blue=blue / z,
            win=clamp(p_win, 0.0, 1.0),
            draw=draw,
        )

    def rank_moments(self, law: JointLaw) -> Tuple[float, float]:
        """Mean and variance of the rank statistic `u - v` under `law`."""
        mean = float(law.red @ self.u - law.blue @ self.v)
        cross = float(
            (law.left * self.u) @ _integrate(law.right * self.v, *law.factors)
        )
        second = float(law.red @ self.u**2 + law.blue @ self.v**2) - 2.0 * cross
        return mean, max(second - mean**2, 0.0)

    def supported(self, red_score: int, blue_score: int) -> bool:
        return (
            0 <= red_score < len(self.r)
            and 0 <= blue_score < len(self.b)
            and self.r[red_score] > 0.0
            and self.b[blue_score] > 0.0
        )

    def surprises(self, red_score: int, blue_score: int) -> Tuple[float, float]:
        """Each side's own score rank, capped at the limit for scores off the grid."""

        def _rank(ranks: np.ndarray, score: int) -> float:
            if 0 <= score < len(ranks):
                return float(ranks[score])
            return math.copysign(0.5 * _SQRT6, score)

        return _rank(self.u, red_score), _rank(self.v, blue_score)


class ScoreReadout:
    """Shared role-matchup slopes for the rank tilt, and one trust weight across seasons."""

    def __init__(self, dim: int) -> None:
        self.w = np.zeros(dim, dtype=float)
        self.cov = _SLOPE_PRIOR_VAR * np.eye(dim)
        # Ridge regression of the win residual on the change the role law makes.
        self._trust_xy = 0.0
        self._trust_xx = 1.0

    def next_season(self) -> None:
        keep2 = _SEASON_KEEP**2
        self.w *= _SEASON_KEEP
        self.cov *= keep2
        self.cov += (1.0 - keep2) * _SLOPE_PRIOR_VAR * np.eye(len(self.w))

    @property
    def trust(self) -> float:
        return clamp(self._trust_xy / self._trust_xx, 0.0, 1.0)

    def forecast(
        self, grid: ScoreGrid, p_win: float, x: Optional[np.ndarray]
    ) -> Optional[ScoreForecast]:
        """Combine the anchored law with its role tilt; `x` is None before roles are ready."""
        a = grid.anchor(p_win)
        if a is None:
            return None
        anchor = grid.law(a)
        tilt = clamp(float(x @ self.w), -_MAX_TILT, _MAX_TILT) if x is not None else 0.0
        role = grid.law(a, tilt) if tilt != 0.0 else anchor
        return ScoreForecast.mix(anchor, role, self.trust)

    def update(
        self,
        grid: ScoreGrid,
        forecast: ScoreForecast,
        x: Optional[np.ndarray],
        red_score: int,
        blue_score: int,
        y_win: float,
    ) -> None:
        change = forecast.role.win - forecast.anchor.win
        self._trust_xy += (y_win - forecast.anchor.win) * change
        self._trust_xx += change * change
        if x is None or not grid.supported(red_score, blue_score):
            return
        mean, var = grid.rank_moments(forecast.role)
        observed = float(grid.u[red_score] - grid.v[blue_score])
        cov_x = self.cov @ x
        gain = cov_x / (1.0 + var * float(x @ cov_x))
        self.w += gain * (observed - mean)
        self.cov -= var * np.outer(gain, cov_x)
