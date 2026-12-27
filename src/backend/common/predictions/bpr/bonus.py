"""Team-deconfounded bonus channels, Spike-and-Slab hardware mixture, & fast RP copula (`bpr`).

Architecture:
1. `_EventKalmanFilter` & `ResidualSumChannel`: conjugate Gaussian centered-count channel with
   Event-1 FG-skill cold-start prior, quasi-Poisson dispersion, exact factored Joseph-form PSD
   updates, and continuous-time OU cross-event transitions.
2. `DriftingRobotChannel`: online Bayesian Spike-and-Slab (nested hardware-capability mixture
   split at `0.5 * v_max`) Dirichlet-Multinomial posterior with exact Online-EM population
   tracking and unbiased 4D `(1, z_u, z_s, warm)` Fisher-scored exponential prior tilt.
3. `DriftingBinChannel`: partner-deconfounded binary FG logistic prior + logit-scale Laplace-Kalman.
4. `_PlackettGrid`, `_BinaryCopulaRho`, `_CorrMatrix`, & `_coop_multi_tail`: precomputed 10-pt
   Plackett quadrature, regularized full pairwise correlation matrices with signed 1-factor
   principal-axis loadings, and PSD-guarded single/multi-channel Stein Coopertition coupling.
5. `BonusModel`: rulebook generative probabilities + two-sided calibration hinges (`pvar=0.10`)
   + logit-scale `synergy` updated against the calibrated pre-synergy MAP baseline.
6. `CoherentRPJoint`: exact precomputed Plackett Pass-1 `rho` updates + 9-pt GH 2-factor copula.
"""

from __future__ import annotations

import math
from typing import (
    Any,
    Callable,
    Dict,
    Iterable,
    List,
    Mapping,
    NamedTuple,
    Optional,
    Sequence,
    Set,
    Tuple,
    TypeVar,
    Union,
)

import numpy as np

from backend.common.models.keys import EventKey, TeamKey, Year
from backend.common.predictions.bpr.distribution import (
    _logit,
    _phi,
    _sigmoid,
    ndtr,
    ndtri,
    OnlineBayesLink,
)
from backend.common.predictions.bpr.priors import BPRPrior
from backend.common.predictions.bpr.rulebook import (
    BIN_DEFS,
    bin_obs,
    CHARGE_AUTO_PTS_2023,
    CHARGE_EG_PTS_2023,
    clamp,
    finite_num,
    reef_coop,
    ROBOT_DEFS,
    robot_obs,
    rule_met,
    SUM_DEFS,
    sum_obs,
    SUPPORTED_BONUS_SEASONS,
    Tier,
    TIER_THRESHOLDS,
    TOWER_AUTO_MAX_2026,
    TOWER_AUTO_PTS_2026,
    TOWER_TELEOP_PTS_2026,
)
from backend.common.predictions.types import BonusRPKey

_K = TypeVar("_K")
Teams = Sequence[TeamKey]
TeamFloatMap = Mapping[TeamKey, float]
FloatMap = Optional[TeamFloatMap]
PriorMap = Optional[Mapping[TeamKey, Tuple[float, float]]]
OptArr = Optional[np.ndarray]
NestedPairs = Sequence[Tuple[BonusRPKey, BonusRPKey]]
BonusDict = Dict[BonusRPKey, Optional[float]]


class _BonusSide(NamedTuple):
    teams: Teams
    bd: Mapping[str, Any]
    obd: Mapping[str, Any]
    flags: Mapping[BonusRPKey, int]
    x_own: np.ndarray


class _NestedBlock(NamedTuple):
    ko: BonusRPKey
    ki: BonusRPKey
    qo: float
    qi: float
    yo: bool
    yi: bool


class _BinBlock(NamedTuple):
    key: BonusRPKey
    q: float
    earned: bool


_PsiBlock = Union[_NestedBlock, _BinBlock]


class _PreparedPsi(NamedTuple):
    outcome: int
    probs: Tuple[float, float, float]
    blocks: List[_PsiBlock]


_INV_SQRT2PI, _INV_2PI = 1.0 / math.sqrt(2.0 * math.pi), 1.0 / (2.0 * math.pi)


def _gl_unit(n: int) -> Tuple[np.ndarray, np.ndarray]:
    x, w = np.polynomial.legendre.leggauss(n)
    return 0.5 * (x + 1.0), 0.5 * w


_GL10_U, _GL10_W = _gl_unit(10)
_GH7_Z, _GH7_W = np.polynomial.hermite_e.hermegauss(7)
_GH9_Z, _GH9_W = np.polynomial.hermite_e.hermegauss(9)
_GH7_W, _GH9_W = _GH7_W * _INV_SQRT2PI, _GH9_W * _INV_SQRT2PI

_KEY_TIER_FIELD: Dict[Tuple[int, str], str] = {
    (2016, "rp_2"): "tower",
    (2023, "rp_1"): "links",
    (2024, "rp_1"): "notes",
    (2025, "rp_2"): "coral",
    (2025, "rp_3"): "barge",
    (2026, "rp_1"): "energized",
    (2026, "rp_2"): "supercharged",
    (2026, "rp_3"): "traversal",
}
_CORR_GROUPS: Dict[int, Tuple[str, Tuple[str, ...], float, float]] = {
    2016: ("2016_bf", ("boulders", "faces"), 0.15, 60.0),
    2022: ("2022_at", ("acargo", "tcargo"), 0.25, 60.0),
    2025: ("2025_L", ("L1", "L2", "L3", "L4"), 0.0, 60.0),
}
_COOP_SPECS: Dict[int, Tuple[str, str, str, Optional[str], Tuple[str, ...]]] = {
    2023: ("sum", "coopertitionCriteriaMet", "2023_coop_rb", None, ("links",)),
    2024: (
        "bin",
        "coopNotePlayed",
        "2024_coop_rb",
        "coopertitionBonusAchieved",
        ("notes",),
    ),
    2025: (
        "bin",
        "coopertitionCriteriaMet",
        "2025_coop_rb",
        None,
        ("L1", "L2", "L3", "L4"),
    ),
}


def _ou_frac(dt_days: Optional[float], tau: float) -> float:
    return 1.0 - math.exp(-(14.0 if dt_days is None else max(dt_days, 0.0)) / tau)


def _forget(total: float, drift_w: float, m: int) -> float:
    eff = max(drift_w, 1e-6)
    return ((1.0 - eff) ** m) if total > (1.0 / eff) else 1.0


def _grid_mean(lp: np.ndarray, grid: np.ndarray) -> float:
    lp -= float(lp.max())
    w = np.exp(lp)
    return float((w @ grid) / w.sum())


def _poibin_tail_vec(p_mat: np.ndarray, k: int) -> np.ndarray:
    q, m = p_mat.shape
    if k <= 0 or k > m:
        return np.ones(q) if k <= 0 else np.zeros(q)
    dp = np.zeros((q, m + 1))
    dp[:, 0] = 1.0
    for j in range(m):
        pj = p_mat[:, j : j + 1]
        dp = np.hstack(
            (dp[:, :1] * (1.0 - pj), dp[:, 1:] * (1.0 - pj) + dp[:, :-1] * pj)
        )
    return dp[:, k:].sum(axis=1)


def _convolve(
    dists: Sequence[Dict[_K, float]], add: Callable[[_K, _K], _K]
) -> Dict[_K, float]:
    if not dists:
        return {}
    out: Dict[_K, float] = dict(dists[0])
    for d in dists[1:]:
        nxt: Dict[_K, float] = {}
        for a, pa in out.items():
            for b, pb in d.items():
                v = add(a, b)
                nxt[v] = nxt.get(v, 0.0) + pa * pb
        out = nxt
    return out


def _prob_2022_cargo(ma: float, va: float, mt: float, vt: float, rho: float) -> float:
    sa, st, rc = (
        math.sqrt(max(va, 1e-6)),
        math.sqrt(max(vt, 1e-6)),
        clamp(rho, -0.85, 0.85),
    )
    st_c, slope, u0, tot = (
        st * math.sqrt(max(1.0 - rc * rc, 1e-6)),
        rc * st / sa,
        float(ndtr((4.5 - ma) / sa)),
        0.0,
    )
    for wt, start, thr in ((u0, 0.0, 19.5), (1.0 - u0, u0, 17.5)):
        if wt > 1e-12:
            a = ma + sa * ndtri(np.clip(start + wt * _GL10_U, 1e-12, 1.0 - 1e-12))
            tot += wt * float(_GL10_W @ ndtr((mt + slope * (a - ma) + a - thr) / st_c))
    return clamp(tot, 0.0, 1.0)


def _orthant_bounds(
    a: float, b: float
) -> Tuple[float, float, float, float, Optional[float]]:
    pa, pb = float(ndtr(a)), float(ndtr(b))
    lo, hi = max(pa + pb - 1.0, 0.0), min(pa, pb)
    return (
        pa,
        pb,
        lo,
        hi,
        (
            0.0
            if (pa < 1e-15 or pb < 1e-15)
            else (pb if pa > 1.0 - 1e-15 else (pa if pb > 1.0 - 1e-15 else None))
        ),
    )


def _bivar_orthant(a: float, b: float, rho: float) -> float:
    """Exact P(Z1 <= a, Z2 <= b) for bivariate standard normal via 10-pt Plackett quadrature."""
    pa, pb, lo, hi, edge = _orthant_bounds(a, b)
    if edge is not None:
        return edge
    if abs(rho) < 1e-12 or abs(rho) >= 1.0 - 1e-12:
        return pa * pb if abs(rho) < 1e-12 else (hi if rho > 0.0 else lo)
    asr = math.asin(clamp(rho, -0.999999, 0.999999))
    th = asr * _GL10_U
    arg = (0.5 * (a * a + b * b) - a * b * np.sin(th)) / (np.cos(th) ** 2)
    return clamp(
        pa * pb + (asr * _INV_2PI) * float(np.exp(-np.minimum(arg, 700.0)) @ _GL10_W),
        lo,
        hi,
    )


class _PlackettGrid:
    """Precomputed 10-pt Plackett quadrature tables for a fixed 1D correlation grid."""

    __slots__ = ("grid", "_sin_th", "_inv_2cos2", "_asr_2pi")

    def __init__(self, grid: np.ndarray) -> None:
        self.grid = np.asarray(grid, dtype=float)
        asr = np.arcsin(np.clip(self.grid, -0.999999, 0.999999))
        th = asr[:, None] * _GL10_U[None, :]
        self._sin_th, self._inv_2cos2, self._asr_2pi = (
            np.sin(th),
            0.5 / (np.cos(th) ** 2),
            asr * _INV_2PI,
        )

    def eval(self, a: float, b: float, flip: bool = False) -> np.ndarray:
        pa, pb, lo, hi, edge = _orthant_bounds(a, b)
        if edge is not None:
            return np.full(len(self.grid), edge)
        arg = (
            a * a + b * b + ((2.0 * a * b) if flip else (-2.0 * a * b)) * self._sin_th
        ) * self._inv_2cos2
        delta = self._asr_2pi * (np.exp(-np.minimum(arg, 700.0)) @ _GL10_W)
        return np.clip((pa * pb - delta) if flip else (pa * pb + delta), lo, hi)


class _BinaryCopulaRho:
    """Exact 1D discrete-grid Bayesian posterior for binary-binary Gaussian copula correlation rho."""

    __slots__ = ("_grid", "_lp", "_val")
    _GRID = np.linspace(-0.75, 0.85, 33)
    _PG = _PlackettGrid(_GRID)

    def __init__(self, prior: float = 0.30, sd: float = 0.25) -> None:
        self._grid, self._lp = (
            self._GRID,
            -0.5 * ((self._GRID - prior) / sd) ** 2,
        )
        self._val = _grid_mean(self._lp, self._grid)

    @property
    def mean(self) -> float:
        return self._val

    def update(self, p_r: float, p_b: float, y_r: bool, y_b: bool) -> None:
        tr, tb = ndtri(clamp(p_r, 0.01, 0.99)), ndtri(clamp(p_b, 0.01, 0.99))
        self._lp += np.log(
            np.maximum(
                self._PG.eval(tr if y_r else -tr, tb if y_b else -tb, y_r != y_b),
                1e-12,
            )
        )
        self._val = _grid_mean(self._lp, self._grid)


class _CorrMatrix:
    """Online regularized full pairwise correlation matrix over `m` standardized residual channels."""

    __slots__ = ("m", "c_sum", "n")

    def __init__(self, m: int) -> None:
        self.m, self.c_sum, self.n = m, np.zeros((m, m)), 0.0

    def update_batch(self, z_rows: Sequence[Sequence[float]]) -> None:
        if len(z_rows) > 0:
            z = np.clip(np.asarray(z_rows, dtype=float), -3.5, 3.5)
            self.c_sum, self.n = self.c_sum + z.T @ z, self.n + float(len(z))

    def corr(self, prior_off: float = 0.0, k: float = 60.0) -> np.ndarray:
        p = np.full((self.m, self.m), clamp(prior_off, -0.80, 0.80))
        np.fill_diagonal(p, 1.0)
        sig = (k * p + self.c_sum) / (k + self.n)
        sd = np.sqrt(np.maximum(np.diag(sig), 1e-6))
        r = np.clip(
            0.5 * (sig / np.outer(sd, sd) + (sig / np.outer(sd, sd)).T), -0.85, 0.85
        )
        np.fill_diagonal(r, 1.0)
        return r


def _corr_poibin_tail(
    ps: Union[Sequence[float], np.ndarray], k: int, r_mat: np.ndarray
) -> float:
    """P(sum_i 1(Z_i <= Phi^-1(p_i)) >= k) for Z ~ N(0, r_mat) via signed 1-factor PAF + GH7."""
    a_m = r_mat.copy()
    np.fill_diagonal(a_m, 0.0)
    h2 = np.max(np.abs(a_m), axis=1)
    if float(h2.max()) <= 0.01:
        return float(_poibin_tail_vec(np.asarray(ps, dtype=float)[None, :], k)[0])
    load = np.zeros(len(h2))
    for _ in range(4):
        np.fill_diagonal(a_m, h2)
        ev, ec = np.linalg.eigh(a_m)
        load = np.clip(ec[:, -1] * math.sqrt(max(float(ev[-1]), 0.0)), -0.92, 0.92)
        h2 = load * load
    a = ndtri(np.clip(np.asarray(ps, dtype=float), 1e-6, 1.0 - 1e-6))
    p_cond = ndtr(
        (a[None, :] - _GH7_Z[:, None] * load[None, :])
        / np.sqrt(np.maximum(1.0 - load * load, 1e-4))[None, :]
    )
    return clamp(float(_GH7_W @ _poibin_tail_vec(p_cond, k)), 0.0, 1.0)


def _coop_multi_tail(
    ps: Sequence[float],
    pc: float,
    k_c: int,
    k_n: int,
    r_mat: np.ndarray,
    rho_c: np.ndarray,
) -> float:
    """Joint multi-level threshold probability with Stein Coopertition coupling & full `r_mat`."""
    pc_c = clamp(pc, 1e-4, 1.0 - 1e-4)
    tc, a = float(ndtri(pc_c)), ndtri(
        np.clip(np.asarray(ps, dtype=float), 1e-6, 1.0 - 1e-6)
    )
    ph, rc, tot = (
        _INV_SQRT2PI * math.exp(-0.5 * tc * tc),
        np.clip(np.asarray(rho_c, dtype=float), -0.80, 0.80),
        0.0,
    )
    # Enforce Schur-complement PSD feasibility (rc^T R^-1 rc <= 0.95) for conditional covariance.
    quad = float(rc @ np.linalg.solve(r_mat + 1e-6 * np.eye(len(rc)), rc))
    if quad > 0.95:
        rc = rc * math.sqrt(0.95 / quad)
    for wt, mu_c, v_c, k_req in (
        (pc_c, ph / pc_c, max(1.0 - tc * ph / pc_c - (ph / pc_c) ** 2, 1e-4), k_c),
        (
            1.0 - pc_c,
            -ph / (1.0 - pc_c),
            max(1.0 + tc * ph / (1.0 - pc_c) - (ph / (1.0 - pc_c)) ** 2, 1e-4),
            k_n,
        ),
    ):
        cov_c = r_mat - max(1.0 - v_c, 0.0) * np.outer(rc, rc)
        cov_c = 0.5 * (cov_c + cov_c.T)
        sd_c = np.sqrt(np.maximum(np.diag(cov_c), 1e-4))
        r_c = np.clip(cov_c / np.outer(sd_c, sd_c), -0.85, 0.85)
        np.fill_diagonal(r_c, 1.0)
        tot += wt * _corr_poibin_tail(ndtr((a + rc * mu_c) / sd_c), k_req, r_c)
    return clamp(tot, 0.0, 1.0)


# ----------------------------------------- 1. Shared Event Kalman Filter & ResidualSumChannel
class _EvSpecState:
    """Compact dense within-event Gaussian state for orthogonal channel specialization xi_{i,e}."""

    __slots__ = ("idx", "n", "mu", "cov")

    def __init__(self, ev_var: float, cap: int = 24) -> None:
        self.idx, self.n, self.mu, self.cov = (
            {},
            1,
            np.zeros(cap + 1),
            np.zeros((cap + 1, cap + 1)),
        )
        self.cov[0, 0] = ev_var

    def add_team(self, t: str, m0: float, p0: float) -> int:
        i = self.n
        if i >= len(self.mu):
            pad = max(len(self.mu), 16)
            self.mu, self.cov = np.pad(self.mu, (0, pad)), np.pad(
                self.cov, ((0, pad), (0, pad))
            )
        self.idx[t], self.mu[i], self.cov[i, i], self.n = i, m0, p0, i + 1
        return i


class _EventKalmanFilter:
    """Within-event partner-covariance exact factored Joseph-form Kalman filter with OU transitions."""

    __slots__ = ("q_ev", "tau_ev_days", "events", "team_latest_ek")

    def __init__(self, q_ev: float = 0.18, tau_ev_days: float = 10.0) -> None:
        self.q_ev, self.tau_ev_days = q_ev, max(tau_ev_days, 1e-3)
        self.events: Dict[EventKey, _EvSpecState] = {}
        self.team_latest_ek: Dict[TeamKey, EventKey] = {}

    def team_prior(
        self,
        t: TeamKey,
        p0: float,
        ek: EventKey,
        days_map: FloatMap = None,
        cold_prior: PriorMap = None,
    ) -> Tuple[float, float]:
        prev_ek = self.team_latest_ek.get(t)
        prev_es = self.events.get(prev_ek) if prev_ek is not None else None
        pi = prev_es.idx.get(t) if prev_es is not None else None
        if prev_es is None or pi is None:
            return (
                cold_prior[t]
                if (cold_prior is not None and t in cold_prior)
                else (0.0, p0)
            )
        mp, vp = float(prev_es.mu[pi]), clamp(float(prev_es.cov[pi, pi]), 1e-6, p0)
        if ek and prev_ek != ek:
            qk = clamp(
                self.q_ev
                * _ou_frac(
                    None if days_map is None else days_map.get(t), self.tau_ev_days
                ),
                0.0,
                0.999,
            )
            return math.sqrt(1.0 - qk) * mp, (1.0 - qk) * vp + qk * p0
        return mp, vp

    def _stats(
        self,
        teams: Teams,
        p0: float,
        ev_var: float,
        ek: str,
        dm: FloatMap,
        cp: PriorMap,
        need_var: bool,
    ) -> Tuple[float, float]:
        es = self.events.get(ek) if ek else None
        idx_map, in_ev, m_out, v_out = (
            (es.idx if es is not None else None),
            [],
            0.0,
            (ev_var if es is None else 0.0),
        )
        for t in sorted(teams):
            if idx_map is not None and (ti := idx_map.get(t)) is not None:
                in_ev.append(ti)
            else:
                mt, pt = self.team_prior(t, p0, ek, dm, cp)
                m_out, v_out = m_out + mt, v_out + pt
        if es is None:
            return m_out, v_out
        sel = [0] + sorted(in_ev)
        mean = m_out + float(es.mu[sel].sum())
        return (
            (mean, max(float(es.cov[sel][:, sel].sum()), 0.0) + v_out)
            if need_var
            else (mean, 0.0)
        )

    def predict(
        self,
        teams: Teams,
        p0: float,
        ev_var: float,
        ek: str,
        days_map: FloatMap = None,
        cold_prior: PriorMap = None,
    ) -> Tuple[float, float]:
        return self._stats(teams, p0, ev_var, ek, days_map, cold_prior, True)

    def mean(
        self,
        teams: Teams,
        p0: float,
        ek: str,
        days_map: FloatMap = None,
        cold_prior: PriorMap = None,
    ) -> float:
        return self._stats(teams, p0, 0.0, ek, days_map, cold_prior, False)[0]

    def update_rows(
        self,
        rows: Sequence[Tuple[Teams, float, float, float, float]],
        ev_var: float,
        ek: str,
        dm: FloatMap,
        cp: PriorMap,
    ) -> List[Tuple[float, float, float]]:
        """Simultaneous 1- or 2-row exact factored Joseph-form PSD Kalman update."""
        es = self.events.setdefault(ek, _EvSpecState(ev_var))
        idx_map, unseen = es.idx, {}
        for teams, _, p0, _, _ in rows:
            for t in set(teams):
                if t not in idx_map:
                    unseen.setdefault(t, []).append(p0)
        for t in sorted(unseen):
            es.add_team(
                t, *self.team_prior(t, sum(unseen[t]) / len(unseen[t]), ek, dm, cp)
            )

        idxs_list, n, m = (
            [[0] + sorted(idx_map[t] for t in teams) for teams, *_ in rows],
            es.n,
            len(rows),
        )
        mu, cov = es.mu[:n], es.cov[:n, :n]
        c_mat = np.column_stack([cov[idxs].sum(axis=0) for idxs in idxs_list])
        h_mat = np.array(
            [[float(c_mat[idxs_list[i], j].sum()) for j in range(m)] for i in range(m)]
        )
        s_mat = 0.5 * (h_mat + h_mat.T) + np.diag([r[3] for r in rows])
        errs = np.array(
            [r[1] - float(mu[idxs].sum()) for r, idxs in zip(rows, idxs_list)]
        )
        if m == 1:
            k_mat = c_mat / max(float(s_mat[0, 0]), 1e-6)
        else:
            s00, s01, s11 = float(s_mat[0, 0]), float(s_mat[0, 1]), float(s_mat[1, 1])
            inv_d = 1.0 / max(s00 * s11 - s01 * s01, 1e-12)
            k_mat = c_mat @ np.array(
                ((s11 * inv_d, -s01 * inv_d), (-s01 * inv_d, s00 * inv_d))
            )
        mu += k_mat @ errs
        # Exact symmetric factored Joseph form: P - (K U^T + U K^T), U = C - 0.5 K S.
        ku = k_mat @ (c_mat - 0.5 * (k_mat @ s_mat)).T
        cov -= ku + ku.T
        for (teams, _, _, _, q), idxs in zip(rows, idxs_list):
            for ti in set(idxs[1:]):
                es.cov[ti, ti] += q
            for t in teams:
                self.team_latest_ek[t] = ek
        return [
            (float(errs[j]), float(h_mat[j, j]), float(s_mat[j, j])) for j in range(m)
        ]

    def update_logit_rows(
        self,
        items: Sequence[Tuple[Teams, float, float]],
        team_var: float,
        ev_var: float,
        clip: float,
        ek: str,
        dm: FloatMap,
    ) -> None:
        rows = []
        for teams, y, p0 in items:
            p0_v = team_var / len(teams)
            m_xi = self.mean(teams, p0_v, ek, days_map=dm)
            p_f = _sigmoid(_logit(p0, eps=1e-4) + clamp(m_xi, -clip, clip))
            w = max(p_f * (1.0 - p_f), 0.02)
            rows.append((teams, m_xi + (y - p_f) / w, p0_v, 1.0 / w, 0.02 * p0_v))
        self.update_rows(rows, ev_var, ek, dm, None)


class ResidualSumChannel:
    """Conjugate Gaussian bonus count channel anchored by an Event-1 FG skill cold-start prior."""

    _DISP_LAM0 = 40.0

    def __init__(
        self,
        team_share: float = 0.50,
        drift_w: float = 0.0005,
        q_ev: float = 0.18,
        tau_ev_days: float = 10.0,
    ) -> None:
        self.team_share, self.drift_w = team_share, drift_w
        self._kf = _EventKalmanFilter(q_ev=q_ev, tau_ev_days=tau_ev_days)
        self.events, self.n, self._disp_H = self._kf.events, 0, self._DISP_LAM0
        self.w_sum = self.my = self.syy = self._sz_sum = self._sz2 = 0.0
        self._szy = self.r_sum = self.r_n = self._disp_w = 0.0

    def ready(self) -> bool:
        return self.n >= 2

    def _var_y(self) -> float:
        v = self.syy / max(self.w_sum, 1.0) if self.w_sum >= 1.5 else 1.0
        return max(v, 0.25 * max(self.my, 1.0), 1e-3) if self.n < 10 else max(v, 1e-3)

    def _noise(self, v_res: float) -> float:
        base = (1.0 - self.team_share) * v_res
        w = self.r_n / (self.r_n + 20.0) if self.r_n > 0.0 else 0.0
        return max(
            (1.0 - w) * base
            + (w * max(self.r_sum / self.r_n, 0.35 * base) if w > 0.0 else 0.0),
            1e-3,
        )

    def _disp_g(self, mu_hat: float) -> float:
        return clamp(
            math.log((max(mu_hat, 0.0) + 1.0) / (max(self.my, 0.0) + 1.0)), -1.5, 1.5
        )

    def _cold_prior(
        self, groups: Sequence[Tuple[Teams, float]], z_map: FloatMap, ek: str = ""
    ) -> PriorMap:
        es = self._kf.events.get(ek) if ek else None
        if z_map is None or (
            es is not None and all(t in es.idx for teams, _ in groups for t in teams)
        ):
            return None
        b_z = r_sq = 0.0
        if self.w_sum >= 1.5:
            z_cov = self._szy - self._sz_sum * self.my
            b_z = z_cov / (max(self._sz2 - (self._sz_sum**2) / self.w_sum, 0.0) + 6.0)
            r_sq = clamp((b_z * z_cov) / max(self.syy, 1e-6), 0.0, 0.90)
        v_mult, out = max(1.0 - r_sq, 0.25), {}
        for teams, p0 in groups:
            for t in sorted(teams):
                cand, prev = (b_z * z_map.get(t, 0.0), v_mult * p0), out.get(t)
                out[t] = (
                    (0.5 * (prev[0] + cand[0]), 0.5 * (prev[1] + cand[1]))
                    if prev is not None
                    else cand
                )
        return out

    def predict(
        self,
        teams: Teams,
        ek: str = "",
        days_map: FloatMap = None,
        z_map: FloatMap = None,
        cold_prior: PriorMap = None,
    ) -> Tuple[float, float]:
        v_y = self._var_y()
        p0 = self.team_share * v_y / len(teams)
        m_xi, v_xi = self._kf.predict(
            teams,
            p0,
            0.05 * v_y,
            ek,
            days_map,
            (
                cold_prior
                if cold_prior is not None
                else self._cold_prior(((teams, p0),), z_map, ek)
            ),
        )
        mu = self.my + m_xi
        return mu, max(
            v_xi
            + self._noise(v_y)
            * (
                math.exp(clamp(self._disp_w * self._disp_g(mu), -1.2, 1.2))
                if self.n >= 10
                else 1.0
            ),
            0.10 * v_y,
        )

    def _update_sides(
        self,
        sides: Sequence[Tuple[Teams, float]],
        ek: str,
        dm: FloatMap,
        zm: FloatMap,
        cp: PriorMap,
    ) -> None:
        m = len(sides)
        if self.ready() and ek:
            v_res = self._var_y()
            r_noise, v_floor, use_d = self._noise(v_res), 0.10 * v_res, self.n >= 10
            groups = [
                (teams, self.team_share * v_res / len(teams)) for teams, _ in sides
            ]
            cold, meta, rows = (
                (cp if cp is not None else self._cold_prior(groups, zm, ek)),
                [],
                [],
            )
            for (teams, y), (_, p0) in zip(sides, groups):
                g_j = (
                    self._disp_g(self.my + self._kf.mean(teams, p0, ek, dm, cold))
                    if use_d
                    else 0.0
                )
                va_j = (
                    r_noise * math.exp(clamp(self._disp_w * g_j, -1.2, 1.2))
                    if use_d
                    else r_noise
                )
                r_var = max(va_j, v_floor, 1e-3)
                meta.append((g_j, va_j, r_var - r_noise))
                rows.append((teams, y - self.my, p0, r_var, 0.02 * p0))
            res = self._kf.update_rows(rows, 0.05 * v_res, ek, dm, cold)
            if use_d:
                dec, grad, info = 0.999**m, 0.0, 0.0
                sp = (1.0 - dec) * self._DISP_LAM0
                for (g_j, va_j, _), (e_j, h_j, _) in zip(meta, res):
                    vt = max(max(h_j, 0.0) + va_j, 1e-4)
                    sh = va_j / vt
                    grad, info = (
                        grad + 0.5 * sh * (min((e_j * e_j) / vt, 36.0) - 1.0) * g_j,
                        info + 0.5 * sh * sh * g_j * g_j,
                    )
                self._disp_H = dec * self._disp_H + sp + info
                self._disp_w = clamp(
                    self._disp_w
                    + clamp(
                        (grad - sp * self._disp_w) / max(self._disp_H, 10.0),
                        -0.15,
                        0.15,
                    ),
                    -1.5,
                    1.5,
                )
            kr = (0.998**m) if self.r_n > 600.0 else 1.0
            self.r_sum = self.r_sum * kr + sum(
                min(e * e, 25.0 * max(s, 1e-4)) - h - vp
                for (_, _, vp), (e, h, s) in zip(meta, res)
            )
            self.r_n = self.r_n * kr + float(m)

        k = _forget(self.w_sum, self.drift_w, m)
        self.w_sum, self.syy = self.w_sum * k, self.syy * k
        self._sz_sum, self._sz2, self._szy = (
            self._sz_sum * k,
            self._sz2 * k,
            self._szy * k,
        )
        w_old, w_new = self.w_sum, self.w_sum + float(m)
        if m == 2:
            yr, yb = sides[0][1], sides[1][1]
            delta = 0.5 * (yr + yb) - self.my
            self.my, self.syy = self.my + (2.0 / w_new) * delta, self.syy + 0.5 * (
                (yr - yb) ** 2
            ) + (delta**2) * (2.0 * w_old / w_new)
        else:
            dy = sides[0][1] - self.my
            self.my += dy / w_new
            self.syy += dy * (sides[0][1] - self.my)
        if zm is not None:
            zts = [sum(zm.get(t, 0.0) for t in sorted(teams)) for teams, _ in sides]
            self._sz_sum += sum(zts)
            self._sz2 += sum(zt * zt for zt in zts)
            self._szy += sum(zt * y for zt, (_, y) in zip(zts, sides))
        self.w_sum, self.n = w_new, self.n + m

    def update(
        self,
        teams: Teams,
        y: float,
        ek: str = "",
        days_map: FloatMap = None,
        z_map: FloatMap = None,
        cold_prior: PriorMap = None,
    ) -> None:
        self._update_sides(((teams, y),), ek, days_map, z_map, cold_prior)

    def update_pair(
        self,
        teams_r: Teams,
        y_r: float,
        teams_b: Teams,
        y_b: float,
        ek: str = "",
        days_map: FloatMap = None,
        z_map: FloatMap = None,
        cold_prior: PriorMap = None,
    ) -> None:
        self._update_sides(
            ((teams_r, y_r), (teams_b, y_b)),
            ek,
            days_map,
            z_map,
            cold_prior,
        )


# ----------------------------------------- 2. Spike-and-Slab Robot & Binary Channels
class DriftingRobotChannel:
    """Per-robot categorical state with online Bayesian Spike-and-Slab hardware mixture & 4D tilt."""

    def __init__(
        self,
        values: Sequence[int],
        drift_w: float = 0.0005,
        prior_n: float = 2.5,
        tau_ev_days: float = 10.0,
    ) -> None:
        self.k, self.prior_n, self.drift_w, self.tau_ev_days = (
            len(values),
            prior_n,
            drift_w / 3.0,
            max(tau_ev_days, 1e-3),
        )
        vals = np.asarray(values, dtype=float)
        sd_v = float(np.std(vals))
        self._v_list = tuple(
            float(x)
            for x in (
                (vals - float(np.mean(vals))) / sd_v
                if sd_v > 1e-9
                else np.zeros(self.k)
            )
        )
        self._tilt_prior, self._tilt_lam0 = np.array((0.0, 0.35, 0.20, 0.0)), np.array(
            (5.0, 15.0, 15.0, 15.0)
        )
        self._tilt_w, self._tilt_H = self._tilt_prior.copy(), np.diag(self._tilt_lam0)
        self.teams: Dict[str, List[float]] = {}
        self.team_ev: Dict[str, str] = {}

        # Generic nested hardware-capability ceilings split at exact midpoint 0.5 * v_max.
        v_max = float(vals.max()) if self.k > 0 else 0.0
        base = vals < 0.5 * v_max if v_max > 0.0 else np.ones(self.k, dtype=bool)
        hi_vals = (
            sorted({float(v) for v in vals if v >= 0.5 * v_max}) if v_max > 0.0 else []
        )
        masks = (
            [np.ones(self.k, dtype=bool)]
            if (self.k <= 1 or not hi_vals or not np.any(base))
            else (
                [base]
                + (
                    [vals <= hv for hv in hi_vals]
                    if len(hi_vals) <= 3
                    else [np.ones(self.k, dtype=bool)]
                )
            )
        )
        self._masks, self._n_comp = tuple(
            tuple(bool(x) for x in msk) for msk in masks
        ), len(masks)
        self._comp_c = np.zeros((self._n_comp, self.k))
        for i, msk in enumerate(masks):
            self._comp_c[i, msk] = (float(self.k) / self._n_comp) / float(msk.sum())
        self._refresh_pop()

    def _refresh_pop(self) -> None:
        row_s = self._comp_c.sum(axis=1)
        tot = max(float(row_s.sum()), 1e-9)
        self._pi = tuple(float(x / tot) for x in row_s)
        self._f_comp = tuple(
            tuple(float(v / max(float(row_s[i]), 1e-9)) for v in self._comp_c[i])
            for i in range(self._n_comp)
        )
        self.season = self._comp_c.sum(axis=0)
        self._f_list = tuple(float(x / tot) for x in self.season)
        self._log_f = tuple(math.log(max(x, 1e-9)) for x in self._f_list)

    def _tilt(
        self, base: Sequence[float], eta: float, log_b: Optional[Sequence[float]] = None
    ) -> List[float]:
        if abs(eta) < 1e-4 or self.k <= 1:
            return list(base)
        ec, vl = clamp(eta, -4.0, 4.0), self._v_list
        lw = [
            (log_b[j] if log_b is not None else math.log(max(base[j], 1e-9)))
            + ec * vl[j]
            for j in range(self.k)
        ]
        mx = max(lw)
        ex = [math.exp(x - mx) for x in lw]
        inv_s = 1.0 / sum(ex)
        return [x * inv_s for x in ex]

    def _ev_mult(self, team: str, ek: str, dt: Optional[float]) -> float:
        return (
            math.exp(-0.5 * _ou_frac(dt, self.tau_ev_days))
            if (ek and self.team_ev.get(team, ek) != ek)
            else 1.0
        )

    def _comp_weights(
        self, c: Sequence[float], pi: Sequence[float], f_comp: Sequence[Sequence[float]]
    ) -> List[float]:
        """Exact closed-form Dirichlet-Multinomial posterior P(L_i = m | c) over hardware ceilings."""
        nz = [j for j in range(self.k) if c[j] > 1e-12]
        if self._n_comp == 1 or not nz:
            return [1.0] if self._n_comp == 1 else list(pi)
        alpha, lg, ll = self.prior_n, math.lgamma, [-1e30] * self._n_comp
        for i, msk in enumerate(self._masks):
            if all(msk[j] for j in nz):
                fm = f_comp[i]
                ll[i] = math.log(max(pi[i], 1e-12)) + sum(
                    lg(max(alpha * fm[j], 1e-9) + c[j]) - lg(max(alpha * fm[j], 1e-9))
                    for j in nz
                )
        mx = max(ll)
        w = [math.exp(x - mx) if x - mx > -50.0 else 0.0 for x in ll]
        s = sum(w)
        return [x / s for x in w] if s > 0.0 else list(pi)

    def probs(
        self,
        team: TeamKey,
        ek: EventKey = "",
        zu: float = 0.0,
        zs: float = 0.0,
        warm10: float = 0.0,
        dt_days: Optional[float] = None,
    ) -> np.ndarray:
        zuc, zsc, wc, wt = (
            clamp(zu, -2.5, 2.5),
            clamp(zs, -2.5, 2.5),
            clamp(warm10, -6.0, 6.0),
            self._tilt_w,
        )
        eta0, c = float(wt[0]) + float(wt[1]) * zuc + float(
            wt[2]
        ) * zsc, self.teams.get(team)
        if c is None or self.k <= 1:
            p = self._tilt(self._f_list, eta0, self._log_f)
        else:
            km = self._ev_mult(team, ek, dt_days)
            c_e = [x * km for x in c] if km < 1.0 else c
            if abs(eta0) < 1e-4:
                pi_t, f_t = self._pi, self._f_comp
            else:
                eb = [math.exp(clamp(eta0, -4.0, 4.0) * v) for v in self._v_list]
                uns = [[fm[j] * eb[j] for j in range(self.k)] for fm in self._f_comp]
                zms = [max(sum(u), 1e-12) for u in uns]
                f_t = [[u / zms[i] for u in uns[i]] for i in range(self._n_comp)]
                pw = [self._pi[i] * zms[i] for i in range(self._n_comp)]
                pi_t = [x / max(sum(pw), 1e-12) for x in pw]
            wp, alpha = self._comp_weights(c_e, pi_t, f_t), self.prior_n
            inv_d = 1.0 / (sum(c_e) + alpha)
            p = [
                (c_e[j] + alpha * sum(wp[i] * f_t[i][j] for i in range(self._n_comp)))
                * inv_d
                for j in range(self.k)
            ]
        return np.array(
            self._tilt(p, float(wt[3]) * wc) if abs(wc * float(wt[3])) > 1e-4 else p,
            dtype=float,
        )

    def update(
        self,
        team: TeamKey,
        state: int,
        ek: EventKey = "",
        zu: float = 0.0,
        zs: float = 0.0,
        warm10: float = 0.0,
        dt_days: Optional[float] = None,
    ) -> None:
        self.update_batch(
            ((team, state, zu, zs, warm10),),
            ek,
            ({team: dt_days} if dt_days is not None else None),
        )

    def update_batch(
        self,
        obs_list: Sequence[Tuple[TeamKey, int, float, float, float]],
        event_key: EventKey = "",
        days_map: FloatMap = None,
    ) -> None:
        if not obs_list:
            return
        ordered, m, ss = (
            sorted(obs_list, key=lambda x: x[0]),
            len(obs_list),
            float(self.season.sum()),
        )
        if self.k > 1 and ss >= 20.0:
            dec, gs, ha, vl = 0.999**m, np.zeros(4), np.zeros((4, 4)), self._v_list
            sp, (w0, w1, w2, w3) = (1.0 - dec) * self._tilt_lam0, (
                float(x) for x in self._tilt_w
            )
            for _, st, zu, zs, w10 in ordered:
                zuc, zsc, wc = (
                    clamp(zu, -2.5, 2.5),
                    clamp(zs, -2.5, 2.5),
                    clamp(w10, -6.0, 6.0),
                )
                pt = self._tilt(
                    self._f_list, w0 + w1 * zuc + w2 * zsc + w3 * wc, self._log_f
                )
                mv = sum(pt[j] * vl[j] for j in range(self.k))
                vv = max(sum(pt[j] * ((vl[j] - mv) ** 2) for j in range(self.k)), 1e-4)
                zv = np.array((1.0, zuc, zsc, wc))
                gs, ha = gs + (vl[st] - mv) * zv, ha + vv * np.outer(zv, zv)
            self._tilt_H = dec * self._tilt_H + np.diag(sp) + ha
            step = np.linalg.solve(
                self._tilt_H, gs - sp * (self._tilt_w - self._tilt_prior)
            )
            self._tilt_w = np.clip(self._tilt_w + np.clip(step, -0.25, 0.25), -2.5, 3.0)

        pi_pre, f_pre, comp_inc = self._pi, self._f_comp, np.zeros_like(self._comp_c)
        for team, st, _, _, _ in ordered:
            mult = 0.96 * self._ev_mult(
                team, event_key, None if days_map is None else days_map.get(team)
            )
            c = (
                [0.0] * self.k
                if team not in self.teams
                else [x * mult for x in self.teams[team]]
            )
            c[st] += 1.0
            self.teams[team] = c
            if event_key:
                self.team_ev[team] = event_key
            comp_inc[:, st] += self._comp_weights(c, pi_pre, f_pre)
        self._comp_c = self._comp_c * _forget(ss, self.drift_w, m) + comp_inc
        self._refresh_pop()


class DriftingBinChannel:
    """Partner-deconfounded alliance binary channel: FG logistic prior + logit-scale Laplace-Kalman."""

    _TEAM_VAR_LOGIT, _EV_VAR_LOGIT = 1.4, 0.15

    def __init__(
        self, drift_w: float = 0.0005, q_ev: float = 0.18, tau_ev_days: float = 10.0
    ) -> None:
        self.drift_w, self.s, self.n = drift_w, 1.0, 2.0
        self.fg_link: Optional[OnlineBayesLink] = None
        self._kf = _EventKalmanFilter(q_ev=q_ev, tau_ev_days=tau_ev_days)
        self.events = self._kf.events

    def ready(self) -> bool:
        return self.n >= 4.0

    def prob(
        self,
        teams: Teams,
        ek: EventKey,
        x_fg: np.ndarray,
        days_map: TeamFloatMap,
    ) -> float:
        if not self.ready():
            return clamp(self.s / self.n, 1e-4, 1.0 - 1e-4)
        p0 = self.fg_link.prob(x_fg) if self.fg_link is not None else (self.s / self.n)
        m_xi = self._kf.mean(teams, self._TEAM_VAR_LOGIT / len(teams), ek, days_map)
        return clamp(
            _sigmoid(_logit(p0, eps=1e-4) + clamp(m_xi, -3.5, 3.5)), 1e-4, 1.0 - 1e-4
        )

    def _update_sides(
        self,
        sides: Sequence[Tuple[Teams, int, np.ndarray]],
        ek: EventKey,
        dm: TeamFloatMap,
    ) -> None:
        m = len(sides)
        phis = [x for _, _, x in sides]
        vals = [1.0 if y else 0.0 for _, y, _ in sides]
        if self.fg_link is None:
            d = len(phis[0])
            self.fg_link = OnlineBayesLink(
                d,
                [2.0] + [0.20] * (d - 1),
                q=5e-5,
                prior_mean=[0.0] * d,
                exact_adf=False,
            )
        lm, ready = self.fg_link, self.ready()
        p0s = [lm.prob(phi) if ready else (self.s / self.n) for phi in phis]
        lm.update_batch(phis, vals) if m == 2 else lm.update(phis[0], vals[0])
        if ready:
            self._kf.update_logit_rows(
                [(t, v, p0) for (t, _, _), v, p0 in zip(sides, vals, p0s)],
                self._TEAM_VAR_LOGIT,
                self._EV_VAR_LOGIT,
                3.5,
                ek,
                dm,
            )
        k = _forget(self.n, self.drift_w, m)
        self.s, self.n = self.s * k + sum(vals), self.n * k + float(m)

    def update(
        self,
        teams: Teams,
        y: int,
        ek: EventKey,
        x_fg: np.ndarray,
        days_map: TeamFloatMap,
    ) -> None:
        self._update_sides(((teams, y, x_fg),), ek, days_map)

    def update_pair(
        self,
        teams_r: Teams,
        y_r: int,
        teams_b: Teams,
        y_b: int,
        ek: EventKey,
        x_fg_r: np.ndarray,
        x_fg_b: np.ndarray,
        days_map: TeamFloatMap,
    ) -> None:
        self._update_sides(
            ((teams_r, y_r, x_fg_r), (teams_b, y_b, x_fg_b)), ek, days_map
        )


# ----------------------------------------- 3. Generative Bonus Model
class BonusModel:
    """Generative rule-based bonus RP model with calibrated synergy, full group correlations & Coop copula."""

    _SYN_TEAM_VAR_LOGIT, _SYN_EV_VAR_LOGIT, _SYN_IDX = 0.60, 0.06, 4

    def __init__(self, prior: BPRPrior, use_synergy: bool = True) -> None:
        self.pr = prior
        self.use_synergy = use_synergy
        self.season: Year = 0
        self.reset_season(0)

    def reset_season(self, season: Year) -> None:
        self.season = season
        dw, q_ev, tau = self.pr.bon_drift_w, self.pr.q_ev, self.pr.tau_ev_days
        self.sums: Dict[str, ResidualSumChannel] = {
            n: ResidualSumChannel(self.pr.bon_team_share, dw, q_ev, tau)
            for n in SUM_DEFS.get(season, ())
        }
        self.robots: Dict[str, DriftingRobotChannel] = {
            n: DriftingRobotChannel(vals, dw, tau_ev_days=tau)
            for n, (_, _, vals) in ROBOT_DEFS.get(season, {}).items()
        }
        self.bins: Dict[str, DriftingBinChannel] = {
            n: DriftingBinChannel(dw, q_ev, tau) for n in BIN_DEFS.get(season, ())
        }
        self.extra24_link = OnlineBayesLink(
            4,
            [1.0, 0.5, 0.5, 0.5],
            q=1e-5,
            prior_mean=[-0.5, 0.0, 0.0, -0.3],
            exact_adf=False,
        )
        self.extra24_n = 0
        self.corr_groups: Dict[str, _CorrMatrix] = {}
        self.stein_corr: Dict[str, Tuple[float, float]] = {}
        self.coop_rb: Dict[str, _BinaryCopulaRho] = {}
        self.synergy: Dict[BonusRPKey, _EventKalmanFilter] = {}
        self.links: Dict[BonusRPKey, OnlineBayesLink] = {}
        self.po_links: Dict[BonusRPKey, OnlineBayesLink] = {}
        self._tiers_seen: Dict[BonusRPKey, Set[Tier]] = {}
        self.award: Dict[BonusRPKey, Tuple[float, float]] = {}
        self.deny: Dict[BonusRPKey, Tuple[float, float]] = {}

    def supported(self) -> bool:
        return self.season in SUPPORTED_BONUS_SEASONS

    def _coop_rho(self, tag: str, prior: Optional[float] = None) -> float:
        st = self.coop_rb.get(tag)
        return (
            st.mean
            if st is not None
            else (self.pr.copula_rho_prior if prior is None else prior)
        )

    def _tier_changed(self, k: BonusRPKey, tier: Tier) -> bool:
        s = self.season
        field, tmap = _KEY_TIER_FIELD.get((s, k)), TIER_THRESHOLDS.get(s, {})
        return (
            field is not None
            and tier != "reg"
            and tier in tmap
            and tmap[tier].get(field) != tmap.get("reg", {}).get(field)
        )

    def _sum_tail(
        self,
        name: str,
        teams: Teams,
        thr: float,
        ek: EventKey,
        dm: TeamFloatMap,
        zm: TeamFloatMap,
    ) -> Optional[float]:
        ch = self.sums.get(name)
        if ch is None or not ch.ready():
            return None
        m, v = ch.predict(teams, ek, dm, zm)
        return 1.0 - _phi((thr - 0.5 - m) / math.sqrt(max(v, 1e-6)))

    def _rprobs(
        self,
        name: str,
        teams: Teams,
        w10: float,
        ek: EventKey,
        dm: TeamFloatMap,
        zm: TeamFloatMap,
        zum: TeamFloatMap,
    ) -> List[np.ndarray]:
        ch = self.robots[name]
        return [
            ch.probs(t, ek, zum.get(t, 0.0), zm.get(t, 0.0), w10, dm.get(t))
            for t in teams
        ]

    def _rconv(
        self,
        name: str,
        teams: Teams,
        min_n: float,
        w10: float,
        key_fn: Callable[[int], _K],
        add_fn: Callable[[_K, _K], _K],
        ek: EventKey,
        dm: TeamFloatMap,
        zm: TeamFloatMap,
        zum: TeamFloatMap,
    ) -> Optional[Dict[_K, float]]:
        if float(self.robots[name].season.sum()) <= min_n:
            return None
        return _convolve(
            [
                {key_fn(i): float(p) for i, p in enumerate(ps)}
                for ps in self._rprobs(name, teams, w10, ek, dm, zm, zum)
            ],
            add_fn,
        )

    def _coop_pair(
        self,
        kind: str,
        red: Teams,
        blue: Teams,
        xr: np.ndarray,
        xb: np.ndarray,
        ek: EventKey,
        dm: TeamFloatMap,
        zm: TeamFloatMap,
    ) -> Optional[Tuple[float, float]]:
        if kind == "bin":
            cp = self.bins["coop"]
            return (
                (cp.prob(red, ek, xr, dm), cp.prob(blue, ek, xb, dm))
                if cp.ready()
                else None
            )
        pr, pb = self._sum_tail("coopgp", red, 3, ek, dm, zm), self._sum_tail(
            "coopgp", blue, 3, ek, dm, zm
        )
        return None if (pr is None or pb is None) else (pr, pb)

    def _group_corr(self, season: Year) -> np.ndarray:
        tag, names, prior_off, k = _CORR_GROUPS[season]
        return (
            self.corr_groups[tag].corr(prior_off, k)
            if tag in self.corr_groups
            else _CorrMatrix(len(names)).corr(prior_off, k)
        )

    def rule_probs(
        self,
        tier: Tier,
        teams: Teams,
        opp: Teams,
        x_own: np.ndarray,
        x_opp: np.ndarray,
        z_map: TeamFloatMap,
        zu_map: TeamFloatMap,
        ek: EventKey,
        days_map: TeamFloatMap,
    ) -> BonusDict:
        s, dm, zm, zum = self.season, days_map, z_map, zu_map
        thr = TIER_THRESHOLDS.get(s, {}).get(tier) or TIER_THRESHOLDS.get(s, {}).get(
            "reg", {}
        )
        w10 = float(x_own[4])

        def st(n: str, t: float) -> Optional[float]:
            return self._sum_tail(n, teams, t, ek, dm, zm)

        def rp(n: str) -> List[np.ndarray]:
            return self._rprobs(n, teams, w10, ek, dm, zm, zum)

        def rt(n: str, t: float, mn: float) -> Optional[float]:
            vs = ROBOT_DEFS[s][n][2]
            jt = self._rconv(
                n,
                teams,
                mn,
                w10,
                lambda i, _vs=vs: _vs[i],
                lambda a, b: a + b,
                ek,
                dm,
                zm,
                zum,
            )
            return None if jt is None else sum(p for v, p in jt.items() if v >= t)

        def _coop_t(
            kind: str, sname: str, thi: float, tlo: float, tag: str
        ) -> Optional[float]:
            pair, ch = (
                self._coop_pair(kind, teams, opp, x_own, x_opp, ek, dm, zm),
                self.sums[sname],
            )
            if pair is None or not ch.ready():
                return None
            pc = _bivar_orthant(
                ndtri(clamp(pair[0], 1e-4, 1.0 - 1e-4)),
                ndtri(clamp(pair[1], 1e-4, 1.0 - 1e-4)),
                self._coop_rho(tag),
            )
            m, v = ch.predict(teams, ek, dm, zm)
            sd, num, den = math.sqrt(max(v, 1e-6)), *self.stein_corr.get(
                f"{tag}:{sname}", (0.0, 0.0)
            )
            zh, zl, tc, rho = (
                (m - (thi - 0.5)) / sd,
                (m - (tlo - 0.5)) / sd,
                ndtri(clamp(pc, 1e-4, 1.0 - 1e-4)),
                clamp((2.4 + num) / (12.0 + den), -0.80, 0.80),
            )
            return ndtr(zh) + max(
                _bivar_orthant(zl, tc, rho) - _bivar_orthant(zh, tc, rho), 0.0
            )

        if s == 2016:
            cb, cf, p2 = self.sums["boulders"], self.sums["faces"], None
            if cb.ready() and cf.ready():
                mb, vb = cb.predict(teams, ek, dm, zm)
                mf, vf = cf.predict(teams, ek, dm, zm)
                p2 = _bivar_orthant(
                    (mb - (thr["tower"] - 0.5)) / math.sqrt(max(vb, 1e-6)),
                    (mf - 2.5) / math.sqrt(max(vf, 1e-6)),
                    float(self._group_corr(2016)[0, 1]),
                )
            return {"rp_1": st("damaged", 4), "rp_2": p2}
        if s == 2017:
            return {"rp_1": st("kpa", 40), "rp_2": st("rotors", 4)}
        if s == 2018:
            sw, lv = self.bins["switch0"], self.bins["lev"]
            if not sw.ready():
                return {"rp_1": None, "rp_2": None}
            p_runs = (
                0.0
                if len(teams) < 3
                else math.prod(float(ps[1]) for ps in rp("autorun"))
            )
            p_cl, p_lv = np.array([[float(ps[1]) for ps in rp("climb")]]), lv.prob(
                teams, ek, x_own, dm
            )
            return {
                "rp_1": p_runs * sw.prob(teams, ek, x_own, dm),
                "rp_2": p_lv * float(_poibin_tail_vec(p_cl, 2)[0])
                + (1.0 - p_lv) * float(_poibin_tail_vec(p_cl, 3)[0]),
            }
        if s == 2019:
            return {"rp_1": st("rocket", 12), "rp_2": rt("hab", 15, 10)}
        if s in (2020, 2021):
            vals = ROBOT_DEFS[s]["eg"][2]
            jt = self._rconv(
                "eg",
                teams,
                10,
                w10,
                lambda i: (vals[i], int(i == 2)),
                lambda a, b: (a[0] + b[0], a[1] + b[1]),
                ek,
                dm,
                zm,
                zum,
            )
            p_lv = (
                self.bins["level"].prob(teams, ek, x_own, dm)
                if self.bins["level"].ready()
                else 0.5
            )
            p1 = (
                None
                if jt is None
                else sum(
                    p
                    * (
                        1.0
                        if pts >= 65
                        else (p_lv if h > 0 and pts + 15 >= 65 else 0.0)
                    )
                    for (pts, h), p in jt.items()
                )
            )
            # 2020/2021: rp_1=Energized, rp_2=Operational (matches GameSpecifics2020).
            return {"rp_1": st("cells", 49), "rp_2": p1}
        if s == 2022:
            ca, ct = self.sums["acargo"], self.sums["tcargo"]
            return {
                "rp_1": (
                    _prob_2022_cargo(
                        *ca.predict(teams, ek, dm, zm),
                        *ct.predict(teams, ek, dm, zm),
                        float(self._group_corr(2022)[0, 1]),
                    )
                    if (ca.ready() and ct.ready())
                    else None
                ),
                "rp_2": rt("hang", 16, 10),
            }
        if s == 2023:
            jt = self._rconv(
                "charge",
                teams,
                20,
                w10,
                lambda i: (CHARGE_AUTO_PTS_2023[i // 3], CHARGE_EG_PTS_2023[i % 3]),
                lambda a, b: (max(a[0], b[0]), a[1] + b[1]),
                ek,
                dm,
                zm,
                zum,
            )
            p2 = (
                None
                if jt is None
                else sum(p for (ap, ep), p in jt.items() if ap + ep >= 26)
            )
            return {
                "rp_1": _coop_t(
                    "sum", "links", thr["links"], thr["links"] - 1, "2023_coop_rb"
                ),
                "rp_2": p2,
            }
        if s == 2024:
            p1, p2 = (
                _coop_t(
                    "bin", "notes", thr["notes"], thr["notes_coop"], "2024_coop_rb"
                ),
                None,
            )
            if float(self.robots["stage"].season.sum()) > 10:
                pr, seff = rp("stage"), clamp(float(x_own[1]), -3.5, 4.5)
                if len(pr) == 3:
                    q0, q1, q2 = pr
                    outs: Tuple[Tuple[int, int, float], ...] = (
                        (3, 1, float(q0[2] * q1[2] * q2[2])),
                        (
                            2,
                            3,
                            float(
                                q0[2] * q1[2] * q2[1]
                                + q0[2] * q1[1] * q2[2]
                                + q0[1] * q1[2] * q2[2]
                            ),
                        ),
                        (
                            2,
                            4,
                            float(
                                q0[2] * q1[2] * q2[0]
                                + q0[2] * q1[0] * q2[2]
                                + q0[0] * q1[2] * q2[2]
                            ),
                        ),
                    )
                else:
                    vals = ROBOT_DEFS[2024]["stage"][2]
                    jt = _convolve(
                        [
                            {(vals[i], int(i == 2)): float(p) for i, p in enumerate(ps)}
                            for ps in pr
                        ],
                        lambda a, b: (a[0] + b[0], a[1] + b[1]),
                    )
                    outs = tuple(
                        (ons, max(10 - pts, 0), p)
                        for (pts, ons), p in jt.items()
                        if ons >= 2
                    )
                p2 = sum(
                    p
                    * (
                        1.0
                        if nd == 0
                        else (
                            self.extra24_link.prob(
                                np.array((1.0, seff, float(ons >= 3), float(nd)))
                            )
                            if self.extra24_n >= 10
                            else (0.65 if ons >= 3 else 0.25)
                        )
                    )
                    for ons, nd, p in outs
                    if p > 0.0
                )
            return {"rp_1": p1, "rp_2": p2}
        if s == 2025:
            ac_p, l_names = st("acoral", 1), ("L1", "L2", "L3", "L4")
            p1 = (
                (
                    0.0
                    if len(teams) < 3
                    else math.prod(float(ps[1]) for ps in rp("leave"))
                )
                * ac_p
                if (float(self.robots["leave"].season.sum()) > 10 and ac_p is not None)
                else None
            )
            lps, pair, p2 = (
                [st(n, thr["coral"]) for n in l_names],
                self._coop_pair("bin", teams, opp, x_own, x_opp, ek, dm, zm),
                None,
            )
            if pair is not None and all(x is not None for x in lps):
                pc = _bivar_orthant(
                    ndtri(clamp(pair[0], 1e-4, 1.0 - 1e-4)),
                    ndtri(clamp(pair[1], 1e-4, 1.0 - 1e-4)),
                    self._coop_rho("2025_coop_rb"),
                )
                rc = np.array(
                    [
                        clamp(
                            self.stein_corr.get(f"2025_coop_rb:{n}", (0.0, 0.0))[0]
                            / (
                                20.0
                                + self.stein_corr.get(f"2025_coop_rb:{n}", (0.0, 0.0))[
                                    1
                                ]
                            ),
                            -0.80,
                            0.80,
                        )
                        for n in l_names
                    ]
                )
                p2 = _coop_multi_tail(
                    [x for x in lps if x is not None],
                    pc,
                    3,
                    4,
                    self._group_corr(2025),
                    rc,
                )
            return {"rp_1": p1, "rp_2": p2, "rp_3": rt("barge", thr["barge"], 10)}
        if s == 2026:
            p1, p2 = st("fuel", thr["energized"]), st("fuel", thr["supercharged"])
            jt = self._rconv(
                "tower",
                teams,
                15,
                w10,
                lambda i: (i // 4, TOWER_TELEOP_PTS_2026[i % 4]),
                lambda a, b: (a[0] + b[0], a[1] + b[1]),
                ek,
                dm,
                zm,
                zum,
            )
            p3 = (
                None
                if jt is None
                else sum(
                    p
                    for (na, tp), p in jt.items()
                    if TOWER_AUTO_PTS_2026 * min(na, TOWER_AUTO_MAX_2026) + tp
                    >= thr["traversal"]
                )
            )
            return {
                "rp_1": p1,
                "rp_2": (min(p1, p2) if (p1 is not None and p2 is not None) else p2),
                "rp_3": p3,
            }
        return {}

    def _get_link(
        self, k: BonusRPKey, is_qm: bool, create: bool = False
    ) -> OnlineBayesLink:
        store = self.links if is_qm else self.po_links
        if (lm := store.get(k)) is None:
            d = (8 if self.use_synergy else 7) if is_qm else 2
            pvar = (
                ([0.5, 0.25, 0.10, 0.10] + [0.25] * (d - 4)) if is_qm else [0.5, 0.25]
            )
            lm = OnlineBayesLink(
                d,
                pvar,
                q=1e-5,
                prior_mean=[0.0, 1.0] + [0.0] * (d - 2),
                exact_adf=False,
            )
            if create:
                store[k] = lm
        return lm

    def _link_x(
        self,
        k: BonusRPKey,
        tier: Tier,
        teams: Teams,
        ek: EventKey,
        p_rule: float,
        x_own: np.ndarray,
        dm: TeamFloatMap,
    ) -> np.ndarray:
        lr = _logit(p_rule, eps=1e-4)
        feats = [
            1.0,
            lr,
            max(lr - 0.5, 0.0),
            min(lr + 0.5, 0.0),
            clamp(float(x_own[1]), -4.0, 5.0),
            clamp(float(x_own[2]), -3.0, 3.0),
            clamp(float(x_own[4]), -6.0, 6.0),
        ]
        if self.use_synergy:
            ch = None if self._tier_changed(k, tier) else self.synergy.get(k)
            feats.insert(
                self._SYN_IDX,
                (
                    0.0
                    if ch is None
                    else clamp(
                        ch.mean(teams, self._SYN_TEAM_VAR_LOGIT / len(teams), ek, dm),
                        -3.0,
                        3.0,
                    )
                ),
            )
        return np.array(feats)

    def probs_with_rule(
        self,
        keys: Sequence[BonusRPKey],
        tier: Tier,
        teams: Teams,
        opp: Teams,
        x_own: np.ndarray,
        x_opp: np.ndarray,
        z_map: TeamFloatMap,
        zu_map: TeamFloatMap,
        ek: EventKey,
        is_qm: bool,
        days_map: TeamFloatMap,
    ) -> Tuple[BonusDict, BonusDict]:
        pr = self.rule_probs(
            tier, teams, opp, x_own, x_opp, z_map, zu_map, ek, days_map
        )
        out: BonusDict = {}
        for k in keys:
            if (p_rule := pr.get(k)) is None:
                out[k] = None
                continue
            pm = self._get_link(k, True).prob(
                self._link_x(k, tier, teams, ek, p_rule, x_own, days_map)
            )
            if not is_qm:
                pm = self._get_link(k, False).prob(
                    np.array((1.0, _logit(pm, eps=1e-4)))
                )
            else:
                aa, ab = self.award.get(k, (0.0, 0.0))
                da, db = self.deny.get(k, (0.0, 0.0))
                pm = pm * (1.0 - (da + 0.25) / (da + db + 30.25)) + (1.0 - pm) * (
                    (aa + 0.25) / (aa + ab + 30.25)
                )
            out[k] = clamp(pm, 1e-4, 1.0 - 1e-4)
        return out, pr

    def _update_links_and_synergy(
        self,
        s_yr: Year,
        tier: Tier,
        sides: Tuple[_BonusSide, _BonusSide],
        pre: Tuple[BonusDict, BonusDict],
        ek: EventKey,
        is_qm: bool,
        dm: TeamFloatMap,
    ) -> None:
        link_k: Dict[BonusRPKey, Tuple[List[np.ndarray], List[float]]] = {}
        syn_k: Dict[BonusRPKey, List[Tuple[Teams, float, float]]] = {}
        aw_i: Dict[BonusRPKey, List[float]] = {}
        dn_i: Dict[BonusRPKey, List[float]] = {}
        for side, pr in zip(sides, pre):
            for k, m in rule_met(s_yr, tier, side.bd, side.obd).items():
                if (p_rule := pr.get(k)) is not None:
                    x, lm_q = self._link_x(
                        k, tier, side.teams, ek, p_rule, side.x_own, dm
                    ), self._get_link(k, True)
                    if self.use_synergy and is_qm and not self._tier_changed(k, tier):
                        p0 = clamp(
                            _sigmoid(
                                float(lm_q.w @ x)
                                - float(lm_q.w[self._SYN_IDX] * x[self._SYN_IDX])
                            ),
                            1e-4,
                            1.0 - 1e-4,
                        )
                        syn_k.setdefault(k, []).append((side.teams, float(m), p0))
                    xs, ys = link_k.setdefault(k, ([], []))
                    xs.append(
                        x if is_qm else np.array((1.0, _logit(lm_q.prob(x), eps=1e-4)))
                    )
                    ys.append(float(m))
                if (f := side.flags.get(k)) is not None and is_qm:
                    hit = float(bool(f)) if m == 0 else float(not f)
                    inc = (aw_i if m == 0 else dn_i).setdefault(k, [0.0, 0.0])
                    inc[0], inc[1] = inc[0] + hit, inc[1] + 1.0 - hit

        for incs, store in ((aw_i, self.award), (dn_i, self.deny)):
            for k, (da, db) in incs.items():
                a, b = store.get(k, (0.0, 0.0))
                store[k] = (a + da, b + db)
        for k, (xs, ys) in link_k.items():
            lm = self._get_link(k, is_qm, create=True)
            if (
                is_qm
                and self._tier_changed(k, tier)
                and tier not in self._tiers_seen.setdefault(k, set())
            ):
                self._tiers_seen[k].add(tier)
                lm.S[0, 0] = min(lm.S[0, 0] + 0.15, 0.5)
            lm.update_batch(xs, ys)
        for k, items in syn_k.items():
            self.synergy.setdefault(
                k, _EventKalmanFilter(self.pr.q_ev, self.pr.tau_ev_days)
            ).update_logit_rows(
                items, self._SYN_TEAM_VAR_LOGIT, self._SYN_EV_VAR_LOGIT, 3.0, ek, dm
            )

    def _update_correlations(
        self,
        s_yr: Year,
        red: Teams,
        blue: Teams,
        bd_r: Mapping[str, Any],
        bd_b: Mapping[str, Any],
        s_r: Mapping[str, float],
        s_b: Mapping[str, float],
        xr: np.ndarray,
        xb: np.ndarray,
        ek: EventKey,
        dm: TeamFloatMap,
        zm: TeamFloatMap,
    ) -> None:
        coop_spec, grp_spec = _COOP_SPECS.get(s_yr), _CORR_GROUPS.get(s_yr)
        if coop_spec is None and grp_spec is None:
            return
        pre_z = [
            {
                n: (yv - (mv := self.sums[n].predict(tms, ek, dm, zm))[0])
                / math.sqrt(max(mv[1], 1e-4))
                for n, yv in so.items()
                if n in self.sums and self.sums[n].ready()
            }
            for tms, so in ((red, s_r), (blue, s_b))
        ]
        if coop_spec is not None and bd_r and bd_b:
            kind, field, tag, bfield, skeys = coop_spec
            coop_r, coop_b = (
                reef_coop(bd) if s_yr == 2025 else bd.get(field) for bd in (bd_r, bd_b)
            )
            pair = (
                self._coop_pair(kind, red, blue, xr, xb, ek, dm, zm)
                if coop_r is not None and coop_b is not None
                else None
            )
            if pair is not None:
                p_r, p_b, yr_b, yb_b = (
                    clamp(pair[0], 0.02, 0.98),
                    clamp(pair[1], 0.02, 0.98),
                    bool(coop_r),
                    bool(coop_b),
                )
                pc = clamp(
                    _bivar_orthant(ndtri(p_r), ndtri(p_b), self._coop_rho(tag)),
                    0.02,
                    0.98,
                )
                self.coop_rb.setdefault(
                    tag, _BinaryCopulaRho(prior=self.pr.copula_rho_prior)
                ).update(p_r, p_b, yr_b, yb_b)
                if skeys and (bfield is None or bfield in bd_r or bfield in bd_b):
                    ph_c = _INV_SQRT2PI * math.exp(-0.5 * ndtri(pc) ** 2)
                    cb = (
                        float(bool(bd_r.get(bfield) or bd_b.get(bfield)))
                        if bfield is not None
                        else float(yr_b and yb_b)
                    )
                    for sk in skeys:
                        zs = [clamp(zd[sk], -3.5, 3.5) for zd in pre_z if sk in zd]
                        if ph_c * len(zs) > 1e-6:
                            num, den = self.stein_corr.get(f"{tag}:{sk}", (0.0, 0.0))
                            self.stein_corr[f"{tag}:{sk}"] = (
                                num + sum((cb - pc) * z for z in zs),
                                den + ph_c * len(zs),
                            )
        if grp_spec is not None:
            tag, names, _, _ = grp_spec
            if z_rows := [
                [zd[n] for n in names]
                for bd, zd in zip((bd_r, bd_b), pre_z)
                if bd and all(n in zd for n in names)
            ]:
                self.corr_groups.setdefault(tag, _CorrMatrix(len(names))).update_batch(
                    z_rows
                )

    def update(
        self,
        tier: Tier,
        red: Teams,
        blue: Teams,
        bd_red: Mapping[str, Any],
        bd_blue: Mapping[str, Any],
        flags_red: Mapping[BonusRPKey, int],
        flags_blue: Mapping[BonusRPKey, int],
        x_red: np.ndarray,
        x_blue: np.ndarray,
        z_map: TeamFloatMap,
        zu_map: TeamFloatMap,
        pre_rule: Tuple[BonusDict, BonusDict],
        ek: EventKey,
        is_qm: bool,
        days_map: TeamFloatMap,
    ) -> None:
        s_yr = self.season
        sides = (
            _BonusSide(red, bd_red, bd_blue, flags_red, x_red),
            _BonusSide(blue, bd_blue, bd_red, flags_blue, x_blue),
        )
        self._update_links_and_synergy(s_yr, tier, sides, pre_rule, ek, is_qm, days_map)
        s_r, s_b = sum_obs(s_yr, bd_red), sum_obs(s_yr, bd_blue)
        self._update_correlations(
            s_yr,
            red,
            blue,
            bd_red,
            bd_blue,
            s_r,
            s_b,
            x_red,
            x_blue,
            ek,
            days_map,
            z_map,
        )
        for name in sorted(s_r.keys() | s_b.keys()):
            if (ch := self.sums.get(name)) is not None:
                (
                    ch.update_pair(red, s_r[name], blue, s_b[name], ek, days_map, z_map)
                    if (name in s_r and name in s_b)
                    else ch.update(
                        *((red, s_r[name]) if name in s_r else (blue, s_b[name])),
                        ek,
                        days_map,
                        z_map,
                    )
                )
        rob_r, rob_b = robot_obs(s_yr, bd_red, len(red)), robot_obs(
            s_yr, bd_blue, len(blue)
        )
        w10_r, w10_b = float(x_red[4]), float(x_blue[4])
        for name in sorted(rob_r.keys() | rob_b.keys()):
            if (ch := self.robots.get(name)) is not None:
                ch.update_batch(
                    [
                        (t, st, zu_map.get(t, 0.0), z_map.get(t, 0.0), w10)
                        for tms, rob, w10 in ((red, rob_r, w10_r), (blue, rob_b, w10_b))
                        if name in rob
                        for t, st in zip(tms, rob[name])
                    ],
                    ek,
                    days_map,
                )
        b_r, b_b = bin_obs(s_yr, bd_red, rob_r), bin_obs(s_yr, bd_blue, rob_b)
        for name in sorted(b_r.keys() | b_b.keys()):
            if (ch := self.bins.get(name)) is not None:
                (
                    ch.update_pair(
                        red, b_r[name], blue, b_b[name], ek, x_red, x_blue, days_map
                    )
                    if (name in b_r and name in b_b)
                    else ch.update(
                        *(
                            (red, b_r[name], ek, x_red, days_map)
                            if name in b_r
                            else (blue, b_b[name], ek, x_blue, days_map)
                        )
                    )
                )
        if self.season == 2024:
            vals, ex_xs, ex_ys = ROBOT_DEFS[2024]["stage"][2], [], []
            for bd, rob, xo in ((bd_red, rob_r, x_red), (bd_blue, rob_b, x_blue)):
                if (
                    bd
                    and "stage" in rob
                    and (sp := finite_num(bd.get("endGameTotalStagePoints")))
                    is not None
                ):
                    sts = rob["stage"]
                    k_on, need = sum(st == 2 for st in sts), max(
                        10 - sum(vals[st] for st in sts), 0
                    )
                    if k_on >= 2 and need > 0:
                        ex_xs.append(
                            np.array(
                                (
                                    1.0,
                                    clamp(float(xo[1]), -3.5, 4.5),
                                    float(k_on >= 3),
                                    float(need),
                                )
                            )
                        )
                        ex_ys.append(float(sp >= 10.0))
            if ex_xs:
                self.extra24_link.update_batch(ex_xs, ex_ys)
                self.extra24_n += len(ex_ys)


class FallbackBonusModel:
    """Minimal 3D online logistic fallback `[1, z_own, is_high_tier]` for unsupported/early bonus RPs."""

    def __init__(self) -> None:
        self.models: Dict[str, OnlineBayesLink] = {}

    def reset_season(self) -> None:
        self.models = {}

    def prob(self, key: str, x: np.ndarray) -> float:
        return (
            0.5
            if key not in self.models
            else clamp(self.models[key].prob(x), 1e-4, 1.0 - 1e-4)
        )

    def update(self, key: str, x: np.ndarray, y: float) -> None:
        self.models.setdefault(
            key, OnlineBayesLink(len(x), [4.0] * len(x), q=1e-4, exact_adf=True)
        ).update(x, y)

    def update_pair(
        self, key: str, x_r: np.ndarray, y_r: float, x_b: np.ndarray, y_b: float
    ) -> None:
        self.models.setdefault(
            key, OnlineBayesLink(len(x_r), [4.0] * len(x_r), q=1e-4, exact_adf=True)
        ).update_batch((x_r, x_b), (y_r, y_b))


# ----------------------------------------- 4. Fast Exact-Plackett & 9-pt GH 2-Factor RP Copula
class CoherentRPJoint:
    """Joint RP PMF from Score-PMF tie probability + exact Plackett Pass-1 + 9-pt GH 2-Factor copula."""

    _GRID = np.linspace(-0.95, 0.95, 39)
    _PG = _PlackettGrid(_GRID)
    _PSI_GRID = np.linspace(-0.90, 0.90, 19)
    _PSI_Z0 = 9
    _PSI_AZ0 = np.sqrt(np.abs(_PSI_GRID))[:, None, None] * _GH9_Z[None, None, :]
    _PSI_AZ1 = (np.where(_PSI_GRID >= 0.0, 1.0, -1.0) * np.sqrt(np.abs(_PSI_GRID)))[
        :, None, None
    ] * _GH9_Z[None, None, :]
    _PSI_INV_S = (1.0 / np.sqrt(np.maximum(1.0 - np.abs(_PSI_GRID), 1e-6)))[
        :, None, None
    ]

    def __init__(self, rho_prior: float = 0.30, nodes: int = 5) -> None:
        self.rho_prior, self.psi_prior, self.nodes = rho_prior, 0.15, nodes
        self._u, self._uw = _gl_unit(self.nodes)
        self._grid, self._psi_grid = self._GRID, self._PSI_GRID
        self._prior_lp = -0.5 * ((self._grid - self.rho_prior) / 0.20) ** 2
        self._psi_prior_lp = -0.5 * ((self._psi_grid - self.psi_prior) / 0.30) ** 2
        self._psi_nonneg_prior = _grid_mean(
            self._psi_prior_lp[self._PSI_Z0 :].copy(), self._psi_grid[self._PSI_Z0 :]
        )
        self.reset_season()

    def reset_season(self) -> None:
        self._rho_lp: Dict[BonusRPKey, np.ndarray] = {}
        self._rho_cache: Dict[BonusRPKey, float] = {}
        self._psi_lp: Optional[np.ndarray] = None
        self._psi_lp_nn: Optional[np.ndarray] = None
        self._psi_val, self._psi_val_nonneg = self.psi_prior, self._psi_nonneg_prior
        self.tie_obs = self.tie_n = self.tie_pmf_pred = 0.0

    def marginal_pair_corr(self, key_1: BonusRPKey, key_2: BonusRPKey) -> float:
        """Unconditional tetrachoric correlation rho1*rho2 + psi*sqrt((1-rho1^2)*(1-rho2^2))."""
        r1 = self._rho_cache.get(key_1, self.rho_prior)
        r2 = self._rho_cache.get(key_2, self.rho_prior)
        psi = self._psi_val
        corr = r1 * r2 + psi * math.sqrt(max((1.0 - r1 * r1) * (1.0 - r2 * r2), 0.0))
        return clamp(corr, -0.95, 0.95)

    def copula_params(
        self,
        keys: Sequence[BonusRPKey],
        nested_pairs: NestedPairs = (),
    ) -> Tuple[
        Dict[BonusRPKey, float], float, Tuple[Tuple[BonusRPKey, BonusRPKey], ...]
    ]:
        """Read-only accessor returning learned (rhos, psi, active_nested_pairs)."""
        active_pairs, paired = self._nested_split(nested_pairs, keys)
        rhos: Dict[BonusRPKey, float] = {
            k: self._rho_cache.get(k, self.rho_prior) for k in keys
        }
        for ko, ki in active_pairs:
            r_nest = self._rho_cache.get(ko, self._rho_cache.get(ki, self.rho_prior))
            rhos[ko] = r_nest
            rhos[ki] = r_nest
        n_blk = len(active_pairs) + sum(1 for k in keys if k not in paired)
        psi = self._psi_val_nonneg if n_blk >= 3 else self._psi_val
        return rhos, psi, tuple(active_pairs)

    @staticmethod
    def _nested_split(
        nested_pairs: NestedPairs, avail: Iterable[BonusRPKey]
    ) -> Tuple[List[Tuple[BonusRPKey, BonusRPKey]], Set[BonusRPKey]]:
        av, active, paired = set(avail), [], set()
        for ko, ki in nested_pairs:
            if (
                ko != ki
                and ko in av
                and ki in av
                and ko not in paired
                and ki not in paired
            ):
                active.append((ko, ki))
                paired.update((ko, ki))
        return active, paired

    @staticmethod
    def _upd_lp(
        lp: OptArr, prior: np.ndarray, ll: np.ndarray, grid: np.ndarray
    ) -> Tuple[np.ndarray, float]:
        out = (prior.copy() if lp is None else lp) + ll
        return out, _grid_mean(out, grid)

    @staticmethod
    def _raw_pmf_tie(
        p: float, p_red: np.ndarray, p_blue: np.ndarray, rho_opp: float
    ) -> float:
        pc, n, rc = (
            clamp(p, 1e-6, 1.0 - 1e-6),
            min(len(p_red), len(p_blue)),
            clamp(rho_opp, -0.60, 0.60),
        )
        return float(p_red[:n] @ p_blue[:n]) * clamp(
            math.exp(-0.5 * clamp(ndtri(pc), -4.0, 4.0) ** 2 * rc)
            / math.sqrt(1.0 - rc),
            0.25,
            3.0,
        )

    def tie_prob(
        self,
        p: float,
        p_red: OptArr = None,
        p_blue: OptArr = None,
        rho_opp: float = 0.0,
    ) -> float:
        pc = clamp(p, 1e-6, 1.0 - 1e-6)
        pt = (
            (
                self._raw_pmf_tie(pc, p_red, p_blue, rho_opp)
                * clamp(
                    (self.tie_obs + 2.75) / max(self.tie_pmf_pred + 2.75, 1e-6),
                    0.5,
                    1.8,
                )
            )
            if (p_red is not None and p_blue is not None)
            else (
                ((self.tie_obs + 2.0) / (self.tie_n + 102.0))
                * math.exp(-0.5 * ndtri(pc) ** 2)
            )
        )
        return clamp(pt, 0.0, 2.0 * min(pc, 1.0 - pc))

    def _outcome_probs(
        self,
        p: float,
        p_red: OptArr,
        p_blue: OptArr,
        rho_opp: float,
        pt_override: Optional[float],
    ) -> Tuple[float, float, float]:
        pc = clamp(p, 1e-6, 1.0 - 1e-6)
        pt = (
            pt_override
            if pt_override is not None
            else self.tie_prob(pc, p_red, p_blue, rho_opp)
        )
        return max(1.0 - pc - 0.5 * pt, 0.0), pt, max(pc - 0.5 * pt, 0.0)

    def pmf(
        self,
        p: float,
        bonus: Mapping[BonusRPKey, float],
        win_val: int,
        tie_val: int = 1,
        nested_pairs: NestedPairs = (),
        p_red: OptArr = None,
        p_blue: OptArr = None,
        rho_opp: float = 0.0,
        pt_override: Optional[float] = None,
    ) -> np.ndarray:
        """Compute discrete alliance RP PMF coherently matching `p` and each marginal in `bonus`."""
        keys, probs_r, base = (
            sorted(bonus),
            self._outcome_probs(p, p_red, p_blue, rho_opp, pt_override),
            (0, tie_val, win_val),
        )
        k_cnt = len(keys)
        out = np.zeros(win_val + k_cnt + 1)
        if k_cnt == 0:
            for b0, mass in zip(base, probs_r):
                out[b0] += mass
            return np.maximum(out, 0.0) / max(float(np.maximum(out, 0.0).sum()), 1e-12)

        pl, pt, pw = probs_r
        starts, lens = np.array(((0.0,), (pl,), (pl + pt,))), np.array(
            ((pl,), (pt,), (pw,))
        )
        zs, ws = ndtri(
            np.clip(starts + lens * self._u[None, :], 1e-12, 1.0 - 1e-12)
        ), np.where(lens <= 1e-12, 0.0, lens * self._uw[None, :])
        kidx = {k: i for i, k in enumerate(keys)}
        pnames, paired = self._nested_split(nested_pairs, kidx)
        active_pairs, unpaired = [(kidx[ko], kidx[ki]) for ko, ki in pnames], [
            i for i, k in enumerate(keys) if k not in paired
        ]
        qs = np.clip(np.array([bonus[k] for k in keys], dtype=float), 1e-9, 1.0 - 1e-9)
        rhos = np.array([self._rho_cache.get(k, self.rho_prior) for k in keys])
        for io, ii in active_pairs:
            rhos[io] = rhos[ii] = self._rho_cache.get(
                keys[io], self._rho_cache.get(keys[ii], self.rho_prior)
            )
            qs[ii] = min(qs[ii], qs[io])
        inv_sr = 1.0 / np.sqrt(np.maximum(1.0 - rhos * rhos, 1e-12))

        z_f, w_f = zs.ravel(), ws.ravel()
        rz_s, t_thr = (z_f[:, None] * rhos[None, :]) * inv_sr[None, :], -ndtri(qs)
        x = rz_s - t_thr[None, :] * inv_sr[None, :]
        pmat = ndtr(x)
        f = w_f @ pmat - qs
        if float(np.max(np.abs(f))) >= 2e-4:
            df = -(w_f @ np.exp(-0.5 * np.minimum(x * x, 1e4))) * (
                _INV_SQRT2PI * inv_sr
            )
            t_thr = np.clip(
                t_thr
                - np.clip(
                    np.divide(f, df, out=np.zeros_like(df), where=np.abs(df) > 1e-12),
                    -2.0,
                    2.0,
                ),
                -40.0,
                40.0,
            )
            x = rz_s - t_thr[None, :] * inv_sr[None, :]
            pmat = ndtr(x)

        n_blk = len(active_pairs) + len(unpaired)
        psi_val = self._psi_val_nonneg if n_blk >= 3 else self._psi_val
        if n_blk >= 2 and abs(psi_val) >= 1e-4:
            a_psi, inv_sp, c_vec = (
                math.sqrt(abs(psi_val)),
                1.0 / math.sqrt(max(1.0 - abs(psi_val), 1e-6)),
                np.zeros(k_cnt),
            )
            for bi, cols in enumerate(list(active_pairs) + [(j,) for j in unpaired]):
                c_vec[list(cols)] = (
                    1.0 if (bi == 0 or n_blk >= 3 or psi_val >= 0.0) else -1.0
                ) * a_psi
            m_gh = self.nodes * len(_GH9_Z)
            p_all = ndtr(
                (
                    x.reshape(3, self.nodes, 1, k_cnt)
                    + c_vec[None, None, None, :] * _GH9_Z[None, None, :, None]
                )
                * inv_sp
            ).reshape(3, m_gh, k_cnt)
            w_all = (ws[:, :, None] * _GH9_W[None, None, :]).reshape(3, m_gh)
        else:
            p_all, w_all = pmat.reshape(3, self.nodes, k_cnt), ws

        dp = np.zeros((3, p_all.shape[1], k_cnt + 1))
        dp[:, :, 0] = 1.0
        for io, ii in active_pairs:
            po, pi = p_all[:, :, io : io + 1], np.minimum(
                p_all[:, :, ii : ii + 1], p_all[:, :, io : io + 1]
            )
            nxt = dp * (1.0 - po)
            nxt[:, :, 1:] += dp[:, :, :-1] * (po - pi)
            nxt[:, :, 2:] += dp[:, :, :-2] * pi
            dp = nxt
        for j in unpaired:
            pj = p_all[:, :, j : j + 1]
            dp = np.concatenate(
                (
                    dp[:, :, :1] * (1.0 - pj),
                    dp[:, :, 1:] * (1.0 - pj) + dp[:, :, :-1] * pj,
                ),
                axis=2,
            )
        reg_m = (w_all[:, None, :] @ dp)[:, 0, :]
        for r, b0 in enumerate(base):
            out[b0 : b0 + k_cnt + 1] += reg_m[r]
        out = np.maximum(out, 0.0)
        return (out / float(out.sum())) if float(out.sum()) > 0.0 else out

    @staticmethod
    def median(pmf: np.ndarray) -> float:
        acc = 0.0
        for i, v in enumerate(pmf):
            if (acc := acc + float(v)) >= 0.5:
                return float(i)
        return float(len(pmf) - 1)

    def update_tie(
        self,
        p: float,
        is_tie: bool,
        p_red: OptArr = None,
        p_blue: OptArr = None,
        rho_opp: float = 0.0,
    ) -> None:
        if p_red is not None and p_blue is not None:
            self.tie_pmf_pred += self._raw_pmf_tie(p, p_red, p_blue, rho_opp)
        self.tie_obs, self.tie_n = self.tie_obs + float(is_tie), self.tie_n + 1.0

    @classmethod
    def _reg_cond_vec(
        cls,
        oc: int,
        pr: Tuple[float, float, float],
        a0: float,
        a1: float,
        q: float,
        earned: bool,
    ) -> np.ndarray:
        b, pg = (
            ndtri(clamp(q, 1e-6, 1.0 - 1e-6)) * (1.0 if earned else -1.0),
            cls._PG,
        )
        return (
            (pg.eval(a0, b, flip=earned) / pr[0])
            if oc == 0
            else (
                (pg.eval(-a1, b, flip=(not earned)) / pr[2])
                if oc == 2
                else np.maximum(
                    pg.eval(a1, b, flip=earned) - pg.eval(a0, b, flip=earned), 0.0
                )
                / pr[1]
            )
        )

    def _update_psi(self, prepared: Sequence[_PreparedPsi]) -> None:
        z0, psi_f, psi_nn = self._PSI_Z0, None, None
        for oc, pr, blocks in prepared:
            start, nonneg = (
                0.0 if oc == 0 else (pr[0] if oc == 1 else pr[0] + pr[1])
            ), len(blocks) >= 3
            z_obs = ndtri(np.clip(start + pr[oc] * self._u, 1e-12, 1.0 - 1e-12))
            q_l = [
                v
                for blk in blocks
                for v in (
                    (blk.qo, blk.qi) if isinstance(blk, _NestedBlock) else (blk.q,)
                )
            ]
            rh = np.array(
                [
                    self._rho_cache.get(
                        blk.ko if isinstance(blk, _NestedBlock) else blk.key,
                        self.rho_prior,
                    )
                    for blk in blocks
                    for _ in ((0, 1) if isinstance(blk, _NestedBlock) else (0,))
                ]
            )
            u_r = (
                z_obs[:, None] * rh[None, :]
                + ndtri(np.clip(np.array(q_l), 1e-6, 1.0 - 1e-6))[None, :]
            ) / np.sqrt(np.maximum(1.0 - rh * rh, 1e-12))[None, :]
            sl = slice(z0, None) if nonneg else slice(None)
            az0, az1, inv_p, lik, col = (
                self._PSI_AZ0[sl],
                (self._PSI_AZ0[sl] if nonneg else self._PSI_AZ1[sl]),
                self._PSI_INV_S[sl],
                None,
                0,
            )
            for bi, blk in enumerate(blocks):
                az = az0 if bi == 0 else az1
                if isinstance(blk, _NestedBlock):
                    po = ndtr((u_r[None, :, col : col + 1] + az) * inv_p)
                    pi = np.minimum(
                        ndtr((u_r[None, :, col + 1 : col + 2] + az) * inv_p), po
                    )
                    term, col = (
                        (1.0 - po)
                        if not blk.yo
                        else (pi if blk.yi else np.maximum(po - pi, 0.0))
                    ), col + 2
                else:
                    pj = ndtr((u_r[None, :, col : col + 1] + az) * inv_p)
                    term, col = (pj if blk.earned else (1.0 - pj)), col + 1
                lik = term if lik is None else (lik * term)
            assert lik is not None
            ll = np.log(np.maximum((lik @ _GH9_W) @ self._uw, 1e-12))
            if not nonneg:
                psi_f, ll = (ll if psi_f is None else psi_f + ll), ll[z0:]
            psi_nn = ll if psi_nn is None else (psi_nn + ll)
        if psi_f is not None:
            self._psi_lp, self._psi_val = self._upd_lp(
                self._psi_lp, self._psi_prior_lp, psi_f, self._psi_grid
            )
        if psi_nn is not None:
            self._psi_lp_nn, self._psi_val_nonneg = self._upd_lp(
                self._psi_lp_nn, self._psi_prior_lp[z0:], psi_nn, self._psi_grid[z0:]
            )

    def _update_bonus_sides(
        self,
        side_list: Sequence[
            Tuple[
                float,
                int,
                Mapping[BonusRPKey, float],
                Mapping[BonusRPKey, int],
                OptArr,
                OptArr,
            ]
        ],
        rho_opp: float = 0.0,
        nested_pairs: NestedPairs = (),
        pt_override: Optional[float] = None,
    ) -> None:
        prepared: List[_PreparedPsi] = []
        rho_ll: Dict[BonusRPKey, np.ndarray] = {}
        nested_partner: Dict[BonusRPKey, BonusRPKey] = {}
        for p, oc, bonus, earned, p_own, p_opp in side_list:
            if (
                not earned
                or not bonus
                or (pr := self._outcome_probs(p, p_own, p_opp, rho_opp, pt_override))[
                    oc
                ]
                <= 1e-12
            ):
                continue
            a0, a1 = ndtri(clamp(pr[0], 1e-12, 1.0 - 1e-12)), ndtri(
                clamp(pr[0] + pr[1], 1e-12, 1.0 - 1e-12)
            )
            common = bonus.keys() & earned.keys()
            active_nested, paired = self._nested_split(nested_pairs, common)
            blocks: List[_PsiBlock] = []
            for ko, ki in active_nested:
                qo = clamp(bonus[ko], 1e-6, 1.0 - 1e-6)
                qi = clamp(bonus[ki], 1e-6, qo)
                yo = bool(earned[ko])
                yi = yo and bool(earned[ki])
                blocks.append(_NestedBlock(ko, ki, qo, qi, yo, yi))
                pv = (
                    self._reg_cond_vec(oc, pr, a0, a1, qo, False)
                    if not yo
                    else (
                        self._reg_cond_vec(oc, pr, a0, a1, qi, True)
                        if yi
                        else np.maximum(
                            self._reg_cond_vec(oc, pr, a0, a1, qo, True)
                            - self._reg_cond_vec(oc, pr, a0, a1, qi, True),
                            0.0,
                        )
                    )
                )
                ll_nest = np.log(np.maximum(pv, 1e-12))
                rho_ll[ko] = ll_nest + rho_ll[ko] if ko in rho_ll else ll_nest
                nested_partner[ko] = ki
            for k in sorted(common - paired):
                qv, yv = clamp(bonus[k], 1e-6, 1.0 - 1e-6), bool(earned[k])
                blocks.append(_BinBlock(k, qv, yv))
                ll_bin = np.log(
                    np.maximum(self._reg_cond_vec(oc, pr, a0, a1, qv, yv), 1e-12)
                )
                rho_ll[k] = ll_bin + rho_ll[k] if k in rho_ll else ll_bin
            if len(blocks) >= 2:
                prepared.append(_PreparedPsi(oc, pr, blocks))
        for k, ll_k in rho_ll.items():
            self._rho_lp[k], r_hat = self._upd_lp(
                self._rho_lp.get(k), self._prior_lp, ll_k, self._grid
            )
            self._rho_cache[k] = r_hat
            if k in nested_partner:
                self._rho_cache[nested_partner[k]] = r_hat
        if prepared:
            self._update_psi(prepared)

    def update_bonus_pair(
        self,
        p_red_win: float,
        r_outcome: int,
        bonus_r: Mapping[BonusRPKey, float],
        earned_r: Mapping[BonusRPKey, int],
        bonus_b: Mapping[BonusRPKey, float],
        earned_b: Mapping[BonusRPKey, int],
        p_red: OptArr = None,
        p_blue: OptArr = None,
        rho_opp: float = 0.0,
        nested_pairs: NestedPairs = (),
        pt_override: Optional[float] = None,
    ) -> None:
        self._update_bonus_sides(
            (
                (p_red_win, r_outcome, bonus_r, earned_r, p_red, p_blue),
                (1.0 - p_red_win, 2 - r_outcome, bonus_b, earned_b, p_blue, p_red),
            ),
            rho_opp,
            nested_pairs,
            pt_override,
        )
