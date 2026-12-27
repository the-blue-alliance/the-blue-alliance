"""Online correction of bonus ranking-point probabilities from robot roles (`bpr`).

Each bonus slot gets one regularized Fisher step around the native `BonusModel` logit, using
how the alliance's robots complement each other and the match's joint score law. A single
trust weight, learned across slots and seasons, scales the correction toward zero.
"""

from __future__ import annotations

import math
from typing import Dict, List, Mapping, NamedTuple, Optional, Sequence, Tuple

import numpy as np

from backend.common.predictions.bpr.joint import ScoreForecast
from backend.common.predictions.bpr.roles import ROLE_DIM
from backend.common.predictions.bpr.rulebook import clamp
from backend.common.predictions.types import BonusRPKey

_PAIRS = np.triu_indices(ROLE_DIM, 1)
FEATURE_DIM = 1 + 3 * ROLE_DIM + len(_PAIRS[0]) + 5  # 39
_INTERCEPT_RIDGE, _SLOPE_RIDGE = 64.0, 256.0
_MIN_FEATURE_VAR = 1e-4
_MAX_FEATURE_Z = 5.0


def _composition(means: np.ndarray) -> np.ndarray:
    """Orthonormal level, range, and curvature of each coordinate's sorted robot means."""
    low, mid, high = np.moveaxis(np.sort(means, axis=1), 1, 0)
    return np.concatenate(
        (
            (low + mid + high) / math.sqrt(3.0),
            (high - low) / math.sqrt(2.0),
            (low - 2.0 * mid + high) / math.sqrt(6.0),
        ),
        axis=1,
    )


def _associations(means: np.ndarray) -> np.ndarray:
    """Within-alliance covariances: does the same robot lead in both coordinates?"""
    z = means - means.mean(axis=1, keepdims=True)
    gram = (z.swapaxes(1, 2) @ z) / 3.0
    return gram[:, _PAIRS[0], _PAIRS[1]]


def _score_context(forecast: ScoreForecast) -> np.ndarray:
    """Per side: own mean, opponent mean, win logit, closeness, and own score SD."""
    support = np.arange(len(forecast.red), dtype=float)
    pmfs = (forecast.red, forecast.blue)
    mu = [float(pmf @ support) for pmf in pmfs]
    out = np.empty((2, 5), dtype=float)
    for i, p in enumerate((forecast.win, 1.0 - forecast.win)):
        p_c = clamp(p, 1e-6, 1.0 - 1e-6)
        out[i] = (
            mu[i],
            mu[1 - i],
            math.log(p_c) - math.log1p(-p_c),
            4.0 * p * (1.0 - p),
            math.sqrt(float(pmfs[i] @ (support - mu[i]) ** 2)),
        )
    return out


class _FisherTilt:
    """One Fisher step around each native probability, in running standardized units."""

    __slots__ = ("n", "total", "square", "score", "info")

    def __init__(self) -> None:
        self.n = 0
        self.total = np.zeros(FEATURE_DIM, dtype=float)
        self.square = np.zeros(FEATURE_DIM, dtype=float)
        self.score = np.zeros(FEATURE_DIM + 1, dtype=float)
        self.info = np.zeros((FEATURE_DIM + 1, FEATURE_DIM + 1), dtype=float)

    def correction(self, x: np.ndarray) -> np.ndarray:
        """Return the logit correction for each row of `x`."""
        if self.n == 0:
            return np.zeros(len(x), dtype=float)
        center = self.total / self.n
        sd = np.sqrt(np.maximum(self.square / self.n - center**2, _MIN_FEATURE_VAR))
        # Raw sufficient statistics -> [intercept, standardized slopes].
        transform = np.diag(np.concatenate(((1.0,), 1.0 / sd)))
        transform[0, 1:] = -center / sd
        normal = transform.T @ self.info @ transform
        ridge = np.full(FEATURE_DIM + 1, _SLOPE_RIDGE)
        ridge[0] = _INTERCEPT_RIDGE
        normal[np.diag_indices_from(normal)] += ridge
        beta = np.linalg.solve(normal, transform.T @ self.score)
        z = np.clip((x - center) / sd, -_MAX_FEATURE_Z, _MAX_FEATURE_Z)
        return beta[0] + z @ beta[1:]

    def observe(self, x: np.ndarray, q: np.ndarray, y: np.ndarray) -> None:
        """Add both sides at once. Rows with a nan label are skipped."""
        keep = ~np.isnan(y)
        if not keep.any():
            return
        x, q, y = x[keep], q[keep], y[keep]
        z = np.column_stack((np.ones(len(x)), x))
        self.n += len(x)
        self.total += x.sum(axis=0)
        self.square += (x * x).sum(axis=0)
        self.score += (y - q) @ z
        self.info += (z.T * (q * (1.0 - q))) @ z


class BonusProposal(NamedTuple):
    """Pre-match native and fully corrected probabilities, with rows (red, blue)."""

    slots: Tuple[BonusRPKey, ...]
    native: np.ndarray  # (2, n_slots)
    raw: np.ndarray  # (2, n_slots)
    features: np.ndarray  # (n_slots, 2, FEATURE_DIM)


class BonusTilt:
    """Per-slot season tilts and the cross-season trust weight that attenuates them."""

    def __init__(self) -> None:
        self._trust_xy = 0.0
        self._trust_xx = 1.0
        self.links: Dict[BonusRPKey, _FisherTilt] = {}

    def start_season(self, slots: Sequence[BonusRPKey]) -> None:
        self.links = {slot: _FisherTilt() for slot in slots}

    @property
    def trust(self) -> float:
        return clamp(self._trust_xy / self._trust_xx, 0.0, 1.0)

    def propose(
        self,
        red_bonus: Mapping[BonusRPKey, float],
        blue_bonus: Mapping[BonusRPKey, float],
        means: np.ndarray,
        forecast: ScoreForecast,
    ) -> Optional[BonusProposal]:
        """Read-only correction, or None when a slot has no usable native probability."""
        slots = tuple(self.links)
        if not slots or any(k not in red_bonus or k not in blue_bonus for k in slots):
            return None
        native = np.array(
            [[side[k] for k in slots] for side in (red_bonus, blue_bonus)], dtype=float
        )
        if not np.all((native > 0.0) & (native < 1.0)):
            return None
        logits = np.log(native) - np.log1p(-native)
        common = np.concatenate(
            (_composition(means), _associations(means), _score_context(forecast)),
            axis=1,
        )
        features = np.stack(
            [np.column_stack((logits[:, j], common)) for j in range(len(slots))]
        )
        delta = np.column_stack(
            [link.correction(x) for link, x in zip(self.links.values(), features)]
        )
        shifted = logits + delta
        pos = shifted >= 0.0
        raw = np.empty_like(shifted)
        raw[pos] = 1.0 / (1.0 + np.exp(-shifted[pos]))
        ez = np.exp(shifted[~pos])
        raw[~pos] = ez / (1.0 + ez)
        return BonusProposal(slots, native, raw, features)

    def issue(
        self,
        proposal: BonusProposal,
        nested_pairs: Sequence[Tuple[BonusRPKey, BonusRPKey]],
    ) -> Tuple[Dict[BonusRPKey, float], Dict[BonusRPKey, float]]:
        """Blend toward the correction and keep P(inner) <= P(outer) for nested bonuses."""
        issued = proposal.native + self.trust * (proposal.raw - proposal.native)
        sides: List[Dict[BonusRPKey, float]] = []
        for row in issued:
            probs = {slot: float(p) for slot, p in zip(proposal.slots, row)}
            for outer, inner in nested_pairs:
                if outer in probs and inner in probs:
                    probs[inner] = min(probs[inner], probs[outer])
            sides.append(probs)
        return sides[0], sides[1]

    def observe(
        self,
        proposal: BonusProposal,
        red_flags: Mapping[BonusRPKey, int],
        blue_flags: Mapping[BonusRPKey, int],
    ) -> None:
        """Learn from the official flags; a bonus missing from the breakdown is skipped."""
        y = np.array(
            [
                [float(flags.get(slot, math.nan)) for slot in proposal.slots]
                for flags in (red_flags, blue_flags)
            ]
        )
        for j, slot in enumerate(proposal.slots):
            self.links[slot].observe(
                proposal.features[j], proposal.native[:, j], y[:, j]
            )
        known = ~np.isnan(y)
        change = (proposal.raw - proposal.native)[known]
        self._trust_xy += float(change @ (y - proposal.native)[known])
        self._trust_xx += float(change @ change)
