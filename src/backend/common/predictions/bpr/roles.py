"""Robot-role posterior: which kind of points each robot adds to an alliance (`bpr`).

Six coordinates per robot (shared total, autonomous, main task, two alternate tasks, and
individually credited points) are filtered online from the shared-score partitions in
`tasks.py`. Units freeze after the first 64 fully measured qualification alliances of a
season. Before that the role layer makes no forecast.

`RoleFilter.view()` is strictly read-only, and `RoleFilter.observe()` is the only writer.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

import numpy as np

from backend.common.models.keys import EventKey, TeamKey, Year
from backend.common.predictions.bpr.rulebook import clamp
from backend.common.predictions.bpr.tasks import AllianceCredits, AUTO_ACTIONS

ROLE_DIM = 6  # [total, auto, task, alt 1, alt 2, robot]
DESIGN_DIM = 47
_AUTO = 1
_STARTUP_ALLIANCES = 64
_HISTORY_PRIOR_N = 6.0

_CARRY_VAR = 0.82  # Rating variance kept from a team's previous event of the season
_PROCESS_VAR = 0.004
_JUMP_VAR = 0.35
_JUMP_LOG_ODDS = math.log(0.04 / 0.96)

# Exchangeable prior for (shared total, contrast, robot): the average of the per-axis
# reliabilities (0.45, 0.60, 0.50) and of the pairwise correlations (0.45, 0.30, 0.40).
_RELIABILITY = (0.45 + 0.60 + 0.50) / 3.0
_CORRELATION = (0.45 + 0.30 + 0.40) / 3.0
_ALLIANCE_SCALE = np.sqrt((3.0, 3.0, 1.0))  # Shared rows sum three robots
_AXIS_PRIOR = (
    _RELIABILITY
    * ((1.0 - _CORRELATION) * np.eye(3) + _CORRELATION)
    / np.outer(_ALLIANCE_SCALE, _ALLIANCE_SCALE)
)
_AXIS_NOISE = (1.0 - _RELIABILITY) * np.diag((1.0, 1.0, 3.0))


def _diff(pair: np.ndarray) -> float:
    return float(pair[0] - pair[1])


def _cross(a: np.ndarray, b: np.ndarray) -> float:
    """Antisymmetric matchup term: red `a` against blue `b`, minus the reverse."""
    return float(a[0] * b[1] - a[1] * b[0])


class RatingContext(NamedTuple):
    """Core-rating inputs to the matchup design, as (red, blue) pairs."""

    p_win: float
    top: np.ndarray
    bottom: np.ndarray
    strength: np.ndarray


class RoleView(NamedTuple):
    """Pre-match role projection. Index 0 of each array is red."""

    design: np.ndarray  # DESIGN_DIM antisymmetric red-minus-blue features
    means: np.ndarray  # (2, 3, ROLE_DIM) robot means in sorted-team order
    teleop: np.ndarray  # (2,) expected non-autonomous shared play


class _RoleBlock:
    """Dense Gaussian over every robot seen at one event, with teammate covariance."""

    __slots__ = ("idx", "mu", "cov")

    # Events average about 36 teams, so grow in small steps rather than doubling.
    _START_TEAMS = 24
    _GROW_TEAMS = 8

    def __init__(self) -> None:
        self.idx: Dict[TeamKey, int] = {}
        size = self._START_TEAMS * ROLE_DIM
        self.mu = np.zeros(size, dtype=float)
        self.cov = np.zeros((size, size), dtype=float)

    def add(self, team: TeamKey, mean: np.ndarray, cov: np.ndarray) -> None:
        start = ROLE_DIM * len(self.idx)
        if start == len(self.mu):
            grow = self._GROW_TEAMS * ROLE_DIM
            self.mu = np.pad(self.mu, (0, grow))
            self.cov = np.pad(self.cov, (0, grow))
        sl = slice(start, start + ROLE_DIM)
        self.idx[team] = start
        self.mu[sl], self.cov[sl, sl] = mean, cov


class _RolePosterior:
    """Event-block Kalman filter over 6D robot roles with a two-regime match jump."""

    def __init__(
        self, points: np.ndarray, prior: np.ndarray, alliance_noise: np.ndarray
    ) -> None:
        self.points = points
        self.prior = prior
        # Per alliance: five shared rows sum the robots, then three rows observe each robot.
        n_shared = ROLE_DIM - 1
        h = np.zeros((n_shared + 3, 3 * ROLE_DIM), dtype=float)
        for i in range(n_shared):
            h[i, i::ROLE_DIM] = 1.0
        h[n_shared:, n_shared::ROLE_DIM] = np.eye(3)
        # Split the summed-robot noise evenly across three exchangeable robot rows.
        noise = np.zeros((n_shared + 3, n_shared + 3), dtype=float)
        noise[:n_shared, :n_shared] = alliance_noise[:n_shared, :n_shared]
        noise[n_shared:, :n_shared] = alliance_noise[-1, :-1] / 3.0
        noise[:n_shared, n_shared:] = noise[n_shared:, :n_shared].T
        noise[n_shared:, n_shared:] = np.eye(3) * (alliance_noise[-1, -1] / 3.0)
        self._design = {n: np.kron(np.eye(n), h) for n in (1, 2)}
        self._noise = {n: np.kron(np.eye(n), noise) for n in (1, 2)}
        self._process = {n: np.kron(np.eye(3 * n), prior) for n in (1, 2)}
        self._margin_noise = 2.0 * float(points @ alliance_noise @ points)
        # Margin variance when nothing is known about any of the six robots.
        self.prior_margin_var = self._margin_noise + 6.0 * float(
            points @ prior @ points
        )
        self.events: Dict[EventKey, _RoleBlock] = {}
        self.latest: Dict[TeamKey, EventKey] = {}

    def _entry_prior(
        self, team: TeamKey, ek: EventKey
    ) -> Tuple[np.ndarray, np.ndarray]:
        previous = self.latest.get(team)
        if previous is None or previous == ek:
            return np.zeros(ROLE_DIM, dtype=float), self.prior
        block = self.events[previous]
        sl = slice(block.idx[team], block.idx[team] + ROLE_DIM)
        return (
            math.sqrt(_CARRY_VAR) * block.mu[sl],
            _CARRY_VAR * block.cov[sl, sl] + (1.0 - _CARRY_VAR) * self.prior,
        )

    def view(
        self, ek: EventKey, red: Sequence[TeamKey], blue: Sequence[TeamKey]
    ) -> Tuple[np.ndarray, float]:
        """Return (6, ROLE_DIM) robot means and the predictive score-margin variance."""
        block = self.events.get(ek)
        means = np.empty((6, ROLE_DIM), dtype=float)
        var = self._margin_noise
        idx: List[int] = []
        weights: List[np.ndarray] = []
        for i, team in enumerate((*red, *blue)):
            if block is not None and team in block.idx:
                start = block.idx[team]
                means[i] = block.mu[start : start + ROLE_DIM]
                idx.extend(range(start, start + ROLE_DIM))
                weights.append(self.points if i < 3 else -self.points)
            else:
                means[i], cov = self._entry_prior(team, ek)
                var += float(self.points @ cov @ self.points)
        if block is not None and idx:
            w = np.concatenate(weights)
            var += float(w @ block.cov[np.ix_(idx, idx)] @ w)
        return means, var

    def update(
        self, ek: EventKey, rows: Sequence[Tuple[Tuple[TeamKey, ...], np.ndarray]]
    ) -> None:
        """Condition on one or two alliances at once; nan measurements are marginalized."""
        block = self.events.get(ek)
        if block is None:
            block = self.events[ek] = _RoleBlock()
        active: List[int] = []
        for teams, _ in rows:
            for team in teams:
                if team not in block.idx:
                    block.add(team, *self._entry_prior(team, ek))
                self.latest[team] = ek
                start = block.idx[team]
                active.extend(range(start, start + ROLE_DIM))
        self._condition(
            block, np.array(active), np.concatenate([y for _, y in rows]), len(rows)
        )

    def _condition(
        self, block: _RoleBlock, active: np.ndarray, y: np.ndarray, n_sides: int
    ) -> None:
        n = len(block.idx) * ROLE_DIM
        cov, mu = block.cov[:n, :n], block.mu[:n]
        observed = np.flatnonzero(~np.isnan(y))
        h = self._design[n_sides][observed]
        noise = self._noise[n_sides][np.ix_(observed, observed)]
        process = self._process[n_sides]
        residual = y[observed] - h @ mu[active]

        def _posterior(
            cols: np.ndarray,
        ) -> Tuple[np.ndarray, np.ndarray, np.ndarray, float]:
            cross = cols @ h.T
            s = h @ cross[active] + noise
            solved = np.linalg.solve(s, np.column_stack((cross.T, residual)))
            gain = solved[:, :-1].T
            # Factored Joseph form: P - P' = gain @ half.T + half @ gain.T.
            half = cross - 0.5 * gain @ s
            deviance = float(np.linalg.slogdet(s)[1] + residual @ solved[:, -1])
            return gain, half, gain @ residual, deviance

        # Compare a steady match with one where every robot may have changed, then moment
        # match the two so that the variance between the regimes is kept.
        cols = cov[:, active]
        gain, half, step, dev = _posterior(cols)
        jump = _JUMP_VAR * process
        cols[active] += jump
        gain_j, half_j, step_j, dev_j = _posterior(cols)
        odds = clamp(_JUMP_LOG_ODDS + 0.5 * (dev - dev_j), -40.0, 40.0)
        w = 1.0 / (1.0 + math.exp(-odds))
        shift = step_j - step
        mu += step + w * shift
        # Both regimes and the spread between their means, as one low-rank product.
        left = np.column_stack(
            ((1.0 - w) * gain, w * gain_j, (-0.5 * w * (1.0 - w)) * shift)
        )
        reduction = left @ np.column_stack((half, half_j, shift)).T
        cov -= reduction
        cov -= reduction.T
        cov[np.ix_(active, active)] += w * jump + _PROCESS_VAR * process


def _complete_covariance(blocks: np.ndarray, has_auto: bool) -> np.ndarray:
    """Maximum-entropy 6x6 joint of four (total, contrast, robot) 3x3 covariance blocks."""
    first = 0 if has_auto else 1
    shared = blocks[:, ::2, ::2]
    pooled = shared[first:].mean(axis=0)
    transform = np.zeros((ROLE_DIM, 2), dtype=float)
    transform[0, 0] = transform[-1, 1] = 1.0
    noise = np.zeros(ROLE_DIM, dtype=float)
    if not has_auto:
        noise[_AUTO] = blocks[0, 1, 1]
    for i in range(first, len(blocks)):
        cross = blocks[i, ::2, 1]
        beta = np.linalg.solve(shared[i], cross)
        transform[i + 1] = beta
        noise[i + 1] = blocks[i, 1, 1] - cross @ beta
    out = transform @ pooled @ transform.T + np.diag(noise)
    return 0.5 * (out + out.T)


@dataclass(slots=True)
class _TeamHistory:
    """One team's causal season sums, always shrunk by the prior count when read."""

    n: int = 0
    own: float = 0.0  # Own score-rank surprises
    opp: float = 0.0  # Opponents' score-rank surprises
    pressure: float = 0.0  # Opponents' shortfall in non-autonomous shared play
    moves: int = 0
    move_n: int = 0


_NO_HISTORY = _TeamHistory()


class RoleFilter:
    """One season's robot-role posterior and its 47 antisymmetric matchup features."""

    def __init__(self, season: Year) -> None:
        self.season = season
        self.has_auto = season in AUTO_ACTIONS
        self.posterior: Optional[_RolePosterior] = None
        self.history: Dict[TeamKey, _TeamHistory] = {}
        # Season measurement moments. The mean keeps tracking the level after startup.
        self._n = 0
        self._sum = np.zeros(ROLE_DIM, dtype=float)
        self._outer = np.zeros((ROLE_DIM, ROLE_DIM), dtype=float)
        self._robot_sq = 0.0
        self._basis = np.zeros((ROLE_DIM, ROLE_DIM), dtype=float)
        # Role coordinates -> standardized (action, rest of the shared score), per partition.
        self._splits: Tuple[np.ndarray, ...] = ()

    @property
    def ready(self) -> bool:
        return self.posterior is not None

    def _freeze_startup(self) -> None:
        """Fix the units, robot prior, and noise from the first measured alliances."""
        n = self._n
        cov = self._outer / n - np.outer(self._sum, self._sum) / n**2
        contrasts = np.eye(ROLE_DIM)[1:5]
        if cov[0, 0] > 0.0:
            # Make every partition axis uncorrelated with the shared total.
            contrasts[:, 0] = -cov[1:5, 0] / cov[0, 0]
        contrasts /= np.sqrt(np.maximum(1.0, np.diag(contrasts @ cov @ contrasts.T)))[
            :, None
        ]
        n_robots = 3 * n
        robot_var = self._robot_sq / n_robots - (self._sum[5] / n_robots) ** 2
        shared_sd = math.sqrt(max(1.0, float(cov[0, 0])))
        robot_sd = math.sqrt(max(1.0, robot_var))
        basis = np.zeros((ROLE_DIM, ROLE_DIM), dtype=float)
        basis[0, 0] = 1.0 / shared_sd
        basis[1:5] = contrasts
        basis[5, 5] = 1.0 / robot_sd
        self._basis = basis

        physical = np.linalg.inv(basis)
        identity = np.eye(ROLE_DIM)
        splits = []
        for action in identity[1:3]:
            pair = np.stack((action, identity[0] - action))
            sd = np.sqrt(np.maximum(1.0, np.diag(pair @ cov @ pair.T)))
            splits.append((pair @ physical) / sd[:, None])
        self._splits = tuple(splits)

        prior_blocks, noise_blocks = [], []
        for k in range(1, 5):
            mapping = np.eye(3)
            if k != _AUTO or self.has_auto:
                v_rest = cov[0, 0] + cov[k, k] - 2.0 * cov[0, k]
                act, rest = np.sqrt(
                    np.maximum(1.0, np.array((cov[k, k], v_rest)) * n / (n - 1))
                )
                robot = math.sqrt(max(1.0, robot_var * n_robots / (n_robots - 1)))
                to_points = np.array(
                    ((act, rest, 0.0), (act, 0.0, 0.0), (0.0, 0.0, robot))
                )
                mapping = basis[np.ix_((0, k, 5), (0, k, 5))] @ to_points
            prior_blocks.append(mapping @ _AXIS_PRIOR @ mapping.T)
            noise_blocks.append(mapping @ _AXIS_NOISE @ mapping.T)
        self.posterior = _RolePosterior(
            points=np.array((shared_sd, 0.0, 0.0, 0.0, 0.0, robot_sd)),
            prior=_complete_covariance(np.stack(prior_blocks), self.has_auto),
            alliance_noise=_complete_covariance(np.stack(noise_blocks), self.has_auto),
        )

    def _history_features(self, teams: Sequence[TeamKey]) -> Tuple[np.ndarray, float]:
        """Return [move rate, worst, best, own form, suppression] and past pressure."""
        moves: List[float] = []
        own = opp = pressure = 0.0
        for team in teams:
            h = self.history.get(team, _NO_HISTORY)
            moves.append((h.moves + 0.5) / (h.move_n + 1.0))
            weight = 1.0 / (h.n + _HISTORY_PRIOR_N)
            own += weight * h.own
            opp -= weight * h.opp
            pressure += weight * h.pressure
        summary = np.array((sum(moves) / 3.0, min(moves), max(moves), own, opp))
        return summary, pressure

    def _split_features(
        self, split: int, means: np.ndarray
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Return six matchups, four weakest-link diffs, and the (sum, top, low) rest-of-score."""
        if split == 0 and not self.has_auto:
            return np.zeros(6), np.zeros(4), np.zeros((3, 2))
        view = np.concatenate((means @ self._splits[split].T, means[:, :, -1:]), axis=2)
        sums = view.sum(axis=1)
        a, t, u = sums.T
        a_top, t_top, u_top = (view.max(axis=1) - sums / 3.0).T
        a_low, t_low, u_low = (view.min(axis=1) - sums / 3.0).T
        matchups = np.array(
            (
                _cross(a, t),
                _cross(u, t),
                _cross(a, u),
                _cross(t_top, t),
                _cross(a_top, a),
                _cross(t_low, t),
            )
        )
        weakest = np.array((_diff(a_low), _diff(t_low), _diff(u_top), _diff(u_low)))
        return matchups, weakest, np.stack((t, t_top, t_low))

    def view(
        self,
        ek: EventKey,
        red: Sequence[TeamKey],
        blue: Sequence[TeamKey],
        ratings: RatingContext,
    ) -> Optional[RoleView]:
        """Read-only pre-match features, or None until the season's units are frozen."""
        if self.posterior is None:
            return None
        rosters = (sorted(red), sorted(blue))
        flat_means, margin_var = self.posterior.view(ek, *rosters)
        means = flat_means.reshape(2, 3, ROLE_DIM)
        totals, ranges = means.sum(axis=1), np.ptp(means, axis=1)
        shared = totals[:, 0]
        (r_hist, r_pressure), (b_hist, b_pressure) = (
            self._history_features(roster) for roster in rosters
        )
        logit = math.log(ratings.p_win) - math.log1p(-ratings.p_win)
        confidence = math.sqrt(self.posterior.prior_margin_var / margin_var) - 1.0

        auto_matchups, auto_weakest, (tele, tele_top, tele_low) = self._split_features(
            0, means
        )
        task_matchups, task_weakest, _ = self._split_features(1, means)
        pressure = np.array((r_pressure, b_pressure))
        hi, lo, strength = ratings.top, ratings.bottom, ratings.strength
        design = np.concatenate(
            (
                totals[0] - totals[1],
                ranges[0] - ranges[1],
                totals[0, 1:5] * shared[1] - totals[1, 1:5] * shared[0],
                r_hist - b_hist,
                (
                    _cross(np.array((r_hist[-1], b_hist[-1])), shared),
                    logit,
                    logit * confidence,
                    # Past pressure on opponents against this opponent's shared play.
                    _diff(pressure),
                    _cross(pressure, tele),
                    _cross(pressure, tele_top),
                    _cross(pressure, tele_low),
                    _diff(pressure * tele),
                    # Shape of the core ratings within each alliance.
                    _diff(hi * lo),
                    _diff(hi**2),
                    _diff(lo**2),
                    _diff(strength * (hi - lo)),
                ),
                auto_weakest,
                task_weakest,
                # The two partitions share one slope per matchup term.
                (auto_matchups + task_matchups) / math.sqrt(2.0),
            )
        )
        visible = means.copy()
        if not self.has_auto:
            visible[:, :, _AUTO] = 0.0
        return RoleView(design=design, means=visible, teleop=tele)

    def _pressure_residuals(
        self, view: Optional[RoleView], rows: Sequence[AllianceCredits], red_first: str
    ) -> Tuple[float, float]:
        """How far each side's non-autonomous shared play beat its expectation, in SDs."""
        out = [0.0, 0.0]
        if view is not None and self.has_auto:
            to_rest = self._splits[0][1, :2] @ self._basis[:2, :2]
            center = self._sum[:2] / self._n
            for row in rows:
                if math.isnan(row.shared[_AUTO]):
                    continue
                side = 0 if row.teams[0] == red_first else 1
                value = float(to_rest @ (row.shared[:2] - center))
                out[side] = clamp(value - float(view.teleop[side]), -3.0, 3.0)
        return out[0], out[1]

    def _standardize(self, row: AllianceCredits) -> np.ndarray:
        """Map one alliance's credits to five shared rows and three robot rows."""
        mean = self._sum / self._n
        delta = row.shared - mean
        missing = np.isnan(delta[:5])
        shared = self._basis[:5] @ np.where(np.isnan(delta), 0.0, delta)
        shared[missing] = math.nan
        if not self.has_auto:
            shared[_AUTO] = math.nan
        robot = (row.robot - mean[5] / 3.0) * self._basis[5, 5]
        return np.concatenate((shared, robot))

    def observe(
        self,
        ek: EventKey,
        red: Sequence[TeamKey],
        blue: Sequence[TeamKey],
        credits: Sequence[AllianceCredits],
        surprises: Tuple[float, float],
        view: Optional[RoleView],
        is_qm: bool,
    ) -> None:
        """Learn from one played match. `view` is the same match's pre-match projection."""
        rows = sorted(credits, key=lambda row: row.teams)
        residuals = self._pressure_residuals(view, rows, min(red))
        if self.posterior is not None and rows:
            self.posterior.update(
                ek, [(row.teams, self._standardize(row)) for row in rows]
            )
        for i, roster in enumerate((red, blue)):
            for team in roster:
                h = self.history.setdefault(team, _TeamHistory())
                h.n += 1
                h.own += surprises[i]
                h.opp += surprises[1 - i]
                h.pressure -= residuals[1 - i]
        for row in rows:
            for team, moved in zip(row.teams, row.moved):
                if moved is not None:
                    self.history[team].moves += int(moved)
                    self.history[team].move_n += 1
            if not is_qm or np.isnan(row.shared).any():
                continue
            self._n += 1
            self._sum += row.shared
            if self.posterior is None:
                self._outer += np.outer(row.shared, row.shared)
                self._robot_sq += float(row.robot @ row.robot)
                if self._n == _STARTUP_ALLIANCES:
                    self._freeze_startup()
