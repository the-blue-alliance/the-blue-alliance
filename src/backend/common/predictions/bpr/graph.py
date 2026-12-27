"""Exact Continuous-Time OU Markov Factor Graph (`MarkovFactorGraph`) and Partner-Deconfounded
Career Bradley-Terry Win Graph (`BradleyTerryGraph`) for `bpr`.

Core within-season continuous-time stationary OU Markov prior for team i across events e = 1..K:
    theta_{i,1}                 ~ N(m_{i,0}, P_{i,0})
    theta_{i,k} | theta_{i,k-1} ~ N(phi_k * theta_{i,k-1} + c_k, Q_k)
where f(dt) = 1 - exp(-dt / tau_ev), q_k = min(max(q_ev * f(dt), 0.010), 0.95),
phi_k = sqrt(1 - q_k), c_k = (1 - phi_k) * m_{i,0} + [iter_drift * f(dt), 0], and
Q_k = q_k * P_{i,0} (exact conditional stationarity: phi_k^2 P_{i,0} + Q_k == P_{i,0}).
Anchors and Markov edges store season-invariant career/gap metadata so mid-season `h` updates
keep the full season precision system coherent in `solve_global`, scaled by fixed generalized-Bayes
observation tempering `obs_temp` (`0.75`). Within-event recency uses the exact Woodbury
information-filter dual of per-team-match `q_match * S_0` diffusion.
"""

from __future__ import annotations

import math
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

import numpy as np

from backend.common.models.keys import EventKey, TeamKey, Year
from backend.common.predictions.bpr.priors import BPRPrior
from backend.common.predictions.bpr.rulebook import clamp
from backend.common.predictions.bpr.scale import HyperParams

_HAS_U_EPS = 1e-8
_ORDER3_MEAN = 3.0 / (
    2.0 * math.sqrt(math.pi)
)  # E[max(Z_1, Z_2, Z_3)] for i.i.d. N(0, 1)
_B_ATTRS = ("b_raw", "b_Ls", "b_Lu", "b_foul", "b_coff")
_BLK_VEC_ATTRS = ("mu", "mu_eff", *_B_ATTRS, "x_global")
_BLK_MAT_ATTRS = ("cov", "L_obs")


class _CanonKey(NamedTuple):
    teams: List[TeamKey]
    score: float
    has_fp: bool
    fp: float
    has_rp: bool
    rp: List[float]
    offset: float


class _EdgeInfo(NamedTuple):
    ev_id: int
    pi: int
    phi: float
    W: np.ndarray
    c: np.ndarray


class _PrevRec(NamedTuple):
    ek_prev: EventKey
    pi: int
    phi: float


class _EntryPriorRecord(NamedTuple):
    days_t: float
    m0: np.ndarray
    P0: np.ndarray
    edge_info: Optional[_EdgeInfo]
    prev_rec: Optional[_PrevRec]


class _AllianceWeights(NamedTuple):
    wt_r: np.ndarray
    wb_r: np.ndarray
    wt_b: np.ndarray
    wb_b: np.ndarray
    w_own_r: np.ndarray
    w_own_b: np.ndarray
    w_opp_r: np.ndarray
    w_opp_b: np.ndarray
    c_r: float
    c_b: float


class _ObsSide(NamedTuple):
    idxs: List[int]
    w_own: np.ndarray
    w_opp: np.ndarray
    score: Optional[float]
    rp: Optional[List[float]]
    fp: Optional[float]
    coff: float


class _PhysicsSide(NamedTuple):
    s: np.ndarray
    u: np.ndarray
    wt: np.ndarray
    wb: np.ndarray
    w_own: np.ndarray
    off: float


class _CareerRollRecord(NamedTuple):
    team: TeamKey
    m_use: float
    v_eff_T: float
    mu_p: np.ndarray
    sig_p: np.ndarray
    z0: float
    v0: float
    m0: float
    alpha: float


def _huber_weight(res: float, delta: float) -> float:
    mag = abs(res)
    return 1.0 if mag <= delta else delta / mag


def _ou_step(
    days: float, tau_ev_days: float, q_ev: float, q_min: float
) -> Tuple[float, float, float]:
    f_dt = 1.0 - math.exp(-max(days, 0.0) / max(tau_ev_days, 0.5))
    q_k = clamp(q_ev * f_dt, q_min, 0.95)
    return f_dt, q_k, math.sqrt(max(1.0 - q_k, 1e-4))


def _sym_floor2(mat: np.ndarray, has_u: bool) -> np.ndarray:
    """Symmetrize (..., 2, 2) covariance and enforce diagonal floors (zeroing u when inactive)."""
    out = 0.5 * (mat + np.swapaxes(mat, -2, -1))
    out[..., 0, 0] = np.maximum(out[..., 0, 0], 1e-4)
    if has_u:
        out[..., 1, 1] = np.maximum(out[..., 1, 1], 1e-5)
    else:
        out[..., 0, 1] = out[..., 1, 0] = out[..., 1, 1] = 0.0
    return out


def _grow_arrays(
    obj: object, old_n: int, new_n: int, attrs: Sequence[str], square: bool = False
) -> None:
    for attr in attrs:
        old = getattr(obj, attr)
        shape = (new_n, new_n) if square else (new_n, *old.shape[1:])
        nxt = np.zeros(shape, dtype=old.dtype)
        if square:
            nxt[:old_n, :old_n] = old[:old_n, :old_n]
        else:
            nxt[:old_n] = old[:old_n]
        setattr(obj, attr, nxt)


def _solve_agg(xx: np.ndarray, rhs: np.ndarray, prior_n: float) -> np.ndarray:
    return np.clip(np.linalg.solve(xx + (1.5 * prior_n) * np.eye(2), rhs), -0.75, 0.75)


def _canonicalize_alliance(
    teams: Sequence[TeamKey],
    rp: Optional[Sequence[float]],
    score: Optional[float],
    fp: Optional[float],
    offset: float,
) -> Tuple[List[int], List[TeamKey], Optional[List[float]], _CanonKey]:
    order = sorted(
        range(len(teams)),
        key=lambda k: (teams[k], rp[k] if rp is not None else 0.0),
    )
    ordered = [teams[k] for k in order]
    rp_f = [rp[k] for k in order] if rp is not None else None
    key = _CanonKey(
        teams=ordered,
        score=score if score is not None else -1.0,
        has_fp=fp is not None,
        fp=fp or 0.0,
        has_rp=rp_f is not None,
        rp=rp_f or [],
        offset=offset,
    )
    return order, ordered, rp_f, key


def smooth_rank_weights(t: np.ndarray, tau: float) -> Tuple[np.ndarray, np.ndarray]:
    """Permutation-invariant, exact tie-symmetric soft-top and soft-bottom rank weights."""
    n = len(t)
    if n == 3 and tau > 1e-9:
        t0, t1, t2 = float(t[0]), float(t[1]), float(t[2])
        inv_t = 1.0 / tau
        tm, tn = max(t0, t1, t2), min(t0, t1, t2)

        def _soft3(d0: float, d1: float, d2: float) -> np.ndarray:
            e0 = math.exp(max(d0 * inv_t, -40.0))
            e1 = math.exp(max(d1 * inv_t, -40.0))
            e2 = math.exp(max(d2 * inv_t, -40.0))
            inv_s = 1.0 / (e0 + e1 + e2)
            return np.array((e0 * inv_s, e1 * inv_s, e2 * inv_s), dtype=float)

        return _soft3(t0 - tm, t1 - tm, t2 - tm), _soft3(tn - t0, tn - t1, tn - t2)
    if n <= 1:
        ones = np.ones(n, dtype=float)
        return ones, ones
    d_top = t - float(np.max(t))
    d_bot = float(np.min(t)) - t
    if tau <= 1e-9:
        wt = (np.abs(d_top) <= 1e-12).astype(float)
        wb = (np.abs(d_bot) <= 1e-12).astype(float)
    else:
        inv_t = 1.0 / tau
        wt = np.exp(np.maximum(d_top * inv_t, -40.0))
        wb = np.exp(np.maximum(d_bot * inv_t, -40.0))
    return wt / wt.sum(), wb / wb.sum()


def _inv2_batch(mat: np.ndarray, has_u: bool) -> np.ndarray:
    """Vectorized exact 2x2 symmetric inverse handling degenerate 1D (pre-2016) covariance."""
    out = np.zeros_like(mat, dtype=float)
    good = (mat[:, 1, 1] > _HAS_U_EPS) if has_u else np.zeros(len(mat), dtype=bool)
    if np.any(good):
        a00 = mat[good, 0, 0] + 1e-9
        a11 = mat[good, 1, 1] + 1e-9
        a01 = mat[good, 0, 1]
        inv_d = 1.0 / np.maximum(a00 * a11 - a01 * a01, 1e-12)
        out[good, 0, 0] = a11 * inv_d
        out[good, 0, 1] = out[good, 1, 0] = -a01 * inv_d
        out[good, 1, 1] = a00 * inv_d
    bad = ~good
    if np.any(bad):
        out[bad, 0, 0] = 1.0 / np.maximum(mat[bad, 0, 0], 1e-6)
        out[bad, 1, 1] = 1.0
    return out


def _inv2(mat: np.ndarray, has_u: bool) -> np.ndarray:
    return _inv2_batch(mat[None], has_u)[0]


def _woodbury_diffuse(
    blk: _EventBlock,
    n: int,
    diff_idx: List[int],
    S0: np.ndarray,
    qm: float,
    has_u: bool,
) -> None:
    """Apply exact Schur-complement random-walk diffusion to participating teams in `(L_obs, b_*)`."""
    L_sub = blk.L_obs[:n, :n]
    L_col = L_sub[:, diff_idx]
    L_AA = L_col[diff_idx, :]
    if float(np.max(L_AA.diagonal())) <= 0.0:
        return
    M_diff = L_AA.copy()
    if has_u:
        q_blk_inv = _inv2(S0, True) / qm
        for k in range(0, len(diff_idx), 2):
            M_diff[k : k + 2, k : k + 2] += q_blk_inv
    else:
        np.fill_diagonal(
            M_diff, M_diff.diagonal() + 1.0 / max(qm * float(S0[0, 0]), 1e-9)
        )
    G_diff = np.linalg.solve(M_diff, L_col.T).T
    L_sub -= G_diff @ L_col.T
    L_sub[:] = 0.5 * (L_sub + L_sub.T)
    for attr in _B_ATTRS:
        vec = getattr(blk, attr)
        vec[:n] -= G_diff @ vec[diff_idx]


class _EventBlock:
    """Dense active-event Gaussian posterior and natural precision block (1 + 2*N_e vars).

    Index 0 is the event random effect delta_e, and indices 1+2k, 2+2k store (s_{k,e}, u_{k,e}).
    `mu` stays strictly local for unbiased innovation tracking while `mu_eff` tracks the
    global-anchored state to avoid overshoot between global solves.
    """

    __slots__ = (
        "ev_id",
        "idx",
        "n",
        *_BLK_VEC_ATTRS,
        *_BLK_MAT_ATTRS,
        "ev_prec",
        "has_global",
        "g_n",
        "g_mx",
        "g_my",
    )

    mu: np.ndarray
    mu_eff: np.ndarray
    b_raw: np.ndarray
    b_Ls: np.ndarray
    b_Lu: np.ndarray
    b_foul: np.ndarray
    b_coff: np.ndarray
    x_global: np.ndarray
    cov: np.ndarray
    L_obs: np.ndarray

    def __init__(self, ev_var: float, ev_id: int = -1, cap: int = 16) -> None:
        self.ev_id = ev_id
        self.idx: Dict[str, int] = {}
        self.n = 1
        dim = 1 + 2 * max(cap, 16)
        for attr in _BLK_VEC_ATTRS:
            setattr(self, attr, np.zeros(dim, dtype=float))
        for attr in _BLK_MAT_ATTRS:
            setattr(self, attr, np.zeros((dim, dim), dtype=float))
        self.cov[0, 0] = ev_var
        self.ev_prec = 1.0 / max(ev_var, 1e-6)
        self.has_global = False
        self.g_n = self.g_mx = self.g_my = 0.0

    def add_team(self, team: str, m0: np.ndarray, P0: np.ndarray) -> int:
        i = self.n
        if i + 2 > len(self.mu):
            new_dim = max(len(self.mu) * 2, i + 18)
            _grow_arrays(self, i, new_dim, _BLK_VEC_ATTRS)
            _grow_arrays(self, i, new_dim, _BLK_MAT_ATTRS, square=True)
        self.idx[team] = i
        self.mu[i : i + 2] = self.mu_eff[i : i + 2] = self.x_global[i : i + 2] = m0
        self.cov[i : i + 2, i : i + 2] = P0
        self.n = i + 2
        return i


class MarkovFactorGraph:
    """Unified single-solve continuous-time drifting Markov factor graph (zero root variables)."""

    _ANC_SPEC = (
        ("_a_ec", (), np.int64, 0),
        ("_a_ic", (), np.int64, 0),
        ("_a_P", (2, 2), float, 0.0),
        ("_a_Pm", (2,), float, 0.0),
        ("_a_z", (), float, 0.0),
        ("_a_v", (), float, 1.0),
    )
    _EDGE_SPEC = (
        ("_e_ec", (), np.int64, 0),
        ("_e_ic", (), np.int64, 0),
        ("_e_ep", (), np.int64, 0),
        ("_e_ip", (), np.int64, 0),
        ("_e_phi", (), float, 1.0),
        ("_e_W", (2, 2), float, 0.0),
        ("_e_qd", (2,), float, 0.0),
        ("_e_fdt", (), float, 0.0),
        ("_e_q", (), float, 0.0),
        ("_e_z", (), float, 0.0),
        ("_e_v", (), float, 1.0),
    )
    _ANC_ATTRS = tuple(s[0] for s in _ANC_SPEC)
    _EDGE_ATTRS = tuple(s[0] for s in _EDGE_SPEC)

    _a_ec: np.ndarray
    _a_ic: np.ndarray
    _a_P: np.ndarray
    _a_Pm: np.ndarray
    _a_z: np.ndarray
    _a_v: np.ndarray
    _e_ec: np.ndarray
    _e_ic: np.ndarray
    _e_ep: np.ndarray
    _e_ip: np.ndarray
    _e_phi: np.ndarray
    _e_W: np.ndarray
    _e_qd: np.ndarray
    _e_fdt: np.ndarray
    _e_q: np.ndarray
    _e_z: np.ndarray
    _e_v: np.ndarray

    def __init__(
        self, prior: BPRPrior, global_step: int = 40, cg_iters: int = 35
    ) -> None:
        self.pr = prior
        self.global_step = global_step
        self.cg_iters = cg_iters
        self.obs_temp = clamp(prior.obs_temp, 0.05, 1.0)
        self.career: Dict[TeamKey, Tuple[np.ndarray, np.ndarray, Year]] = {}
        self.agg_prior = np.zeros(2, dtype=float)
        self.agg_pool_xx = np.zeros((2, 2), dtype=float)
        self.agg_pool_xe = np.zeros(2, dtype=float)
        self.season: Optional[Year] = None
        self.reset_season(None)

    def reset_season(self, season: Optional[Year]) -> None:
        """Clear all within-season event blocks, OU factors, and online physics accumulators."""
        self.season = season
        self.events: Dict[EventKey, _EventBlock] = {}
        self.ev_order: List[EventKey] = []
        self.offseason_events: Dict[EventKey, _EventBlock] = {}
        self.team_latest: Dict[TeamKey, EventKey] = {}
        self._last_h: Optional[HyperParams] = None
        self._priors_h_key: Optional[Tuple[float, float, float]] = None
        self._priors_dirty = False
        self._anc_cap, self._anc_n = 128, 0
        self._edge_cap, self._edge_n = 256, 0
        for cap, spec in (
            (self._anc_cap, self._ANC_SPEC),
            (self._edge_cap, self._EDGE_SPEC),
        ):
            for name, tail, dtype, fill in spec:
                setattr(self, name, np.full((cap, *tail), fill, dtype=dtype))
        self.po_syn: Dict[Tuple[Year, Tuple[TeamKey, ...]], Tuple[float, float]] = {}
        self.g_xy = self.g_xx = self.g_po_xy = self.g_po_xx = 0.0
        self.agg_xx = np.zeros((2, 2), dtype=float)
        self.agg_xe = np.zeros(2, dtype=float)
        e3 = _ORDER3_MEAN * math.sqrt(max(self.pr.team_share / 3.0, 1e-6))
        self.r_own_mean = np.array([e3, -e3], dtype=float)
        self._r_own_init = False
        self.r_own_n = 0.25 * self.pr.physics_prior_n
        self._agg_c = self._compute_agg()
        self.match_count = self.global_solves = 0

    def prior_cov(self, h: HyperParams) -> np.ndarray:
        """Construct the 2x2 unconditional team `(s, u)` prior covariance from `h`."""
        ts2, tu2 = h.ts2, h.tu2
        cov_su = h.kap * math.sqrt(max(ts2, 1e-9)) * math.sqrt(max(tu2, 1e-9))
        return np.array([[ts2, cov_su], [cov_su, tu2]], dtype=float)

    def gamma(self, is_qm: bool = True) -> float:
        """Posterior opponent-defense coupling coefficient for qualification or playoff play."""
        k = self.pr.physics_prior_n
        gam_qm = clamp(self.g_xy / (self.g_xx + k), -0.35, 0.70)
        return (
            gam_qm
            if is_qm
            else clamp(gam_qm + self.g_po_xy / (self.g_po_xx + k), -0.35, 0.70)
        )

    def _compute_agg(self) -> np.ndarray:
        rhs = self.agg_xe + (1.5 * self.pr.physics_prior_n) * self.agg_prior
        return _solve_agg(self.agg_xx, rhs, self.pr.physics_prior_n)

    def _career_c(self) -> np.ndarray:
        wp = clamp(self.pr.prog_blend, 0.0, 1.0)
        return np.array([math.sqrt(wp), math.sqrt(1.0 - wp)], dtype=float)

    def _predict_career(
        self, team: TeamKey, cur_s: Year, has_history: Optional[bool] = None
    ) -> Tuple[np.ndarray, np.ndarray]:
        c = self._career_c()
        st = self.career.get(team)
        if st is None:
            hist = bool(self.career) if has_history is None else has_history
            return (self.pr.rookie_z * c if hist else np.zeros(2, dtype=float)), np.eye(
                2, dtype=float
            )
        mu_l, sig_l, last_s = st
        gap = max(1, cur_s - last_s)
        fp, fr = self.pr.rho_prog**gap, self.pr.rho_robot**gap
        F = np.array([fp, fr], dtype=float)
        sig_p = (F[:, None] * sig_l) * F[None, :]
        sig_p[0, 0] += 1.0 - fp * fp
        sig_p[1, 1] += 1.0 - fr * fr
        return F * mu_l, 0.5 * (sig_p + sig_p.T)

    @staticmethod
    def _career_proj(
        mu_p: np.ndarray, sig_p: np.ndarray, c: np.ndarray, v_min: float
    ) -> Tuple[float, float]:
        return float(c @ mu_p), clamp(float(c @ sig_p @ c), v_min, 1.0)

    def _career_zv(self, team: TeamKey) -> Tuple[float, float]:
        c = self._career_c()
        mu_p, sig_p = self._predict_career(team, self.season or 0)
        return self._career_proj(mu_p, sig_p, c, 1e-3)

    @staticmethod
    def _prior_batch_from_zv(
        S0: np.ndarray, zT: np.ndarray, vT: np.ndarray, has_u: bool
    ) -> Tuple[np.ndarray, np.ndarray]:
        g = S0 @ np.ones(2)
        tT2 = float(g.sum())
        if tT2 <= 1e-9:
            return (
                np.zeros((len(zT), 2), dtype=float),
                np.broadcast_to(S0, (len(zT), 2, 2)).copy(),
            )
        mu0 = ((zT * math.sqrt(tT2)) / tT2)[:, None] * g[None, :]
        P0 = S0[None] - ((1.0 - vT) / tT2)[:, None, None] * np.outer(g, g)[None]
        return mu0, _sym_floor2(P0, has_u)

    def new_season_prior(
        self, team: TeamKey, h: HyperParams
    ) -> Tuple[np.ndarray, np.ndarray]:
        """Return unconditional Event-1 Gaussian prior `(m0, P0)` for `team` at hyperparameters `h`."""
        S0 = self.prior_cov(h)
        zT, vT = self._career_zv(team)
        mu0, P0 = self._prior_batch_from_zv(
            S0,
            np.array([zT], dtype=float),
            np.array([vT], dtype=float),
            bool(S0[1, 1] > _HAS_U_EPS),
        )
        return mu0[0], P0[0]

    def event_entry_prior(
        self, team: TeamKey, ek: EventKey, days_since: float, h: HyperParams
    ) -> Tuple[np.ndarray, np.ndarray, bool, Optional[_EdgeInfo]]:
        """Compute exact stationary OU prior `(m_entry, P_entry, is_first, edge_info)`. Read-only."""
        ek_prev = self.team_latest.get(team)
        if ek_prev is None or ek_prev == ek:
            m0, P0 = self.new_season_prior(team, h)
            return m0, P0, True, None
        pblk = self.events[ek_prev]
        pi = pblk.idx[team]
        m_out = (pblk.mu_eff if self.global_step > 0 else pblk.mu)[pi : pi + 2]
        P_out = pblk.cov[pi : pi + 2, pi : pi + 2]
        m_prior, P_prior = self.new_season_prior(team, h)
        has_u = bool(P_prior[1, 1] > _HAS_U_EPS)
        f_dt, q_k, phi_k = _ou_step(
            days_since, self.pr.tau_ev_days, self.pr.q_ev, 0.010
        )
        c_k = (1.0 - phi_k) * m_prior + np.array(
            [self.pr.iter_drift * f_dt, 0.0], dtype=float
        )
        Q_k = q_k * P_prior
        P_entry = _sym_floor2((phi_k * phi_k) * P_out + Q_k, has_u)
        return (
            phi_k * m_out + c_k,
            P_entry,
            False,
            _EdgeInfo(pblk.ev_id, pi, phi_k, _inv2(Q_k, has_u), c_k),
        )

    def _current_eta(self) -> float:
        """Fixed observation temperature `obs_temp` for generalized-Bayes global solve."""
        return self.obs_temp

    def _entry_prior_record(
        self,
        team: TeamKey,
        ek: EventKey,
        days_map: Dict[TeamKey, float],
        h: HyperParams,
    ) -> _EntryPriorRecord:
        ek_prev = self.team_latest.get(team)
        days_t = days_map.get(team, 14.0)
        m0, P0, _, edge_info = self.event_entry_prior(team, ek, days_t, h)
        prev_rec = (
            _PrevRec(ek_prev, edge_info.pi, edge_info.phi)
            if (edge_info is not None and ek_prev is not None)
            else None
        )
        return _EntryPriorRecord(days_t, m0, P0, edge_info, prev_rec)

    def _add_anchor(
        self, ec: int, ic: int, m0: np.ndarray, P0: np.ndarray, zT: float, vT: float
    ) -> None:
        n = self._anc_n
        if n >= self._anc_cap:
            self._anc_cap *= 2
            _grow_arrays(self, n, self._anc_cap, self._ANC_ATTRS)
        P_inv = _inv2(P0, bool(P0[1, 1] > _HAS_U_EPS))
        self._a_ec[n], self._a_ic[n], self._a_P[n], self._a_Pm[n] = (
            ec,
            ic,
            P_inv,
            P_inv @ m0,
        )
        self._a_z[n], self._a_v[n] = zT, vT
        self._anc_n = n + 1

    def _add_markov_edge(
        self,
        ec: int,
        ic: int,
        edge_info: _EdgeInfo,
        f_dt: float,
        q_k: float,
        zT: float,
        vT: float,
    ) -> None:
        ep, ip, phi, W, c = edge_info
        n = self._edge_n
        if n >= self._edge_cap:
            self._edge_cap *= 2
            _grow_arrays(self, n, self._edge_cap, self._EDGE_ATTRS)
        self._e_ec[n], self._e_ic[n], self._e_ep[n], self._e_ip[n] = ec, ic, ep, ip
        self._e_phi[n], self._e_W[n], self._e_qd[n] = phi, W, W @ c
        self._e_fdt[n], self._e_q[n] = f_dt, q_k
        self._e_z[n], self._e_v[n] = zT, vT
        self._edge_n = n + 1

    def _refresh_priors(self, h: HyperParams) -> None:
        S0 = self.prior_cov(h)
        has_u = bool(S0[1, 1] > _HAS_U_EPS)
        na, ne = self._anc_n, self._edge_n
        if na > 0:
            m0_a, P0_a = self._prior_batch_from_zv(
                S0, self._a_z[:na], self._a_v[:na], has_u
            )
            P_inv_a = _inv2_batch(P0_a, has_u)
            self._a_P[:na] = P_inv_a
            self._a_Pm[:na] = np.einsum("mij,mj->mi", P_inv_a, m0_a)
        if ne > 0:
            d_e = np.zeros((ne, 2), dtype=float)
            d_e[:, 0] = self.pr.iter_drift * self._e_fdt[:ne]
            m0_e, P0_e = self._prior_batch_from_zv(
                S0, self._e_z[:ne], self._e_v[:ne], has_u
            )
            c_e = (1.0 - self._e_phi[:ne])[:, None] * m0_e + d_e
            W_e = _inv2_batch(self._e_q[:ne, None, None] * P0_e, has_u)
            self._e_W[:ne] = W_e
            self._e_qd[:ne] = np.einsum("mij,mj->mi", W_e, c_e)
        self._priors_h_key = (h.ts2, h.tu2, h.kap)
        self._priors_dirty = False

    def _fill_entry_cross_cov(
        self,
        cov: np.ndarray,
        entries: List[Tuple[int, EventKey, int, float]],
        has_u: bool,
    ) -> None:
        for a, (ia, eka, pia, phia) in enumerate(entries):
            pblk = self.events[eka]
            for ib, ekb, pib, phib in entries[a + 1 :]:
                if eka != ekb:
                    continue
                if pia == pib:
                    cc = cov[ia : ia + 2, ia : ia + 2].copy()
                else:
                    cc = (phia * phib) * pblk.cov[pia : pia + 2, pib : pib + 2]
                    if not has_u:
                        cc = cc.copy()
                        cc[0, 1] = cc[1, 0] = cc[1, 1] = 0.0
                cov[ia : ia + 2, ib : ib + 2] = cc
                cov[ib : ib + 2, ia : ia + 2] = cc.T

    def view_joint(
        self,
        ek: EventKey,
        teams: Sequence[TeamKey],
        days_map: Dict[TeamKey, float],
        h: HyperParams,
        is_offseason: bool = False,
    ) -> Tuple[np.ndarray, np.ndarray]:
        """Return `(mu_joint, cov_joint)` over `[delta_e, (s_1, u_1), ..., (s_K, u_K)]`. Read-only."""
        dim = 1 + 2 * len(teams)
        mu = np.zeros(dim, dtype=float)
        cov = np.zeros((dim, dim), dtype=float)
        cov[0, 0] = self.pr.ev_effect_var
        blk = (self.offseason_events if is_offseason else self.events).get(ek)
        sel, dst = [0], [0]
        unseen_prev: List[Tuple[int, EventKey, int, float]] = []
        for a, t in enumerate(teams):
            i = 1 + 2 * a
            bi = blk.idx.get(t) if blk is not None else None
            if bi is not None:
                sel.extend((bi, bi + 1))
                dst.extend((i, i + 1))
            else:
                rec = self._entry_prior_record(t, ek, days_map, h)
                mu[i : i + 2], cov[i : i + 2, i : i + 2] = rec.m0, rec.P0
                if rec.prev_rec is not None:
                    unseen_prev.append((i, *rec.prev_rec))
        if blk is not None:
            src_mu = (
                blk.mu_eff if (not is_offseason and self.global_step > 0) else blk.mu
            )
            mu[dst] = src_mu[sel]
            cov[np.ix_(dst, dst)] = blk.cov[np.ix_(sel, sel)]
        if len(unseen_prev) >= 2:
            self._fill_entry_cross_cov(cov, unseen_prev, h.tu2 > _HAS_U_EPS)
        return mu, cov

    def _alliance_weights(
        self, tr: np.ndarray, tb: np.ndarray, gam: float
    ) -> _AllianceWeights:
        nr, nb = len(tr), len(tb)
        wt_r, wb_r = smooth_rank_weights(tr, self.pr.rank_tau)
        wt_b, wb_b = smooth_rank_weights(tb, self.pr.rank_tau)
        ac = self._agg_c
        a_opp = -gam * ac
        own_c, opp_c = float(ac @ self.r_own_mean), float(a_opp @ self.r_own_mean)

        def _side(
            n: int, wt: np.ndarray, wb: np.ndarray
        ) -> Tuple[np.ndarray, np.ndarray]:
            w_own = np.ones(n, dtype=float)
            w_opp = np.full(n, -gam, dtype=float)
            if n >= 2:
                dt, db = wt - 1.0 / n, wb - 1.0 / n
                w_own = w_own + ac[0] * dt + ac[1] * db
                w_opp = w_opp + a_opp[0] * dt + a_opp[1] * db
            return w_own, w_opp

        w_own_r, w_opp_b = _side(nr, wt_r, wb_r)
        w_own_b, w_opp_r = _side(nb, wt_b, wb_b)
        c_r = (own_c if nr >= 2 else 0.0) + (opp_c if nb >= 2 else 0.0)
        c_b = (opp_c if nr >= 2 else 0.0) + (own_c if nb >= 2 else 0.0)
        return _AllianceWeights(
            wt_r, wb_r, wt_b, wb_b, w_own_r, w_own_b, w_opp_r, w_opp_b, c_r, c_b
        )

    def alliance_rows(
        self, mu: np.ndarray, nr: int, nb: int, gam: float, has_u: bool = True
    ) -> Tuple[np.ndarray, np.ndarray, float, float]:
        """Build exact tie-symmetric, permutation-invariant alliance score rows `(wr, wb)` and offsets."""
        tr = mu[0 : 2 * nr : 2] + mu[1 : 2 * nr : 2]
        tb = mu[2 * nr :: 2] + mu[2 * nr + 1 :: 2]
        aw = self._alliance_weights(tr, tb, gam)
        wr, wb = np.zeros(2 * (nr + nb), dtype=float), np.zeros(
            2 * (nr + nb), dtype=float
        )
        u_w = 1.0 if has_u else 0.0
        wr[0 : 2 * nr : 2], wr[1 : 2 * nr : 2], wr[2 * nr :: 2] = (
            aw.w_own_r,
            u_w,
            aw.w_opp_r,
        )
        wb[2 * nr :: 2], wb[2 * nr + 1 :: 2], wb[0 : 2 * nr : 2] = (
            aw.w_own_b,
            u_w,
            aw.w_opp_b,
        )
        return wr, wb, aw.c_r, aw.c_b

    def po_synergy(
        self,
        red: Sequence[TeamKey],
        blue: Sequence[TeamKey],
        is_qm: bool,
        r_al: float,
    ) -> Tuple[float, float, float, float]:
        """Exact conjugate posterior mean `(syn_r, syn_b)` and match counts `(nr, nb)` for PO rosters."""
        if is_qm or self.season is None:
            return 0.0, 0.0, 0.0, 0.0
        k_syn = max(max(r_al, 1e-4) / max(self.pr.po_syn_var, 1e-4), 1.0)
        sr, nr = self.po_syn.get((self.season, tuple(sorted(red))), (0.0, 0.0))
        sb, nb = self.po_syn.get((self.season, tuple(sorted(blue))), (0.0, 0.0))
        return (
            (sr / (nr + k_syn) if nr > 0.0 else 0.0),
            (sb / (nb + k_syn) if nb > 0.0 else 0.0),
            nr,
            nb,
        )

    def update_po_synergy(
        self,
        red: Sequence[TeamKey],
        blue: Sequence[TeamKey],
        res_r: float,
        res_b: float,
    ) -> None:
        """Accumulate Huber-weighted fixed-roster playoff alliance residuals."""
        if self.season is None:
            return
        for teams, res in ((red, res_r), (blue, res_b)):
            key = (self.season, tuple(sorted(teams)))
            sm, cnt = self.po_syn.get(key, (0.0, 0.0))
            w = _huber_weight(res, 2.5)
            self.po_syn[key] = (sm + w * res, cnt + w)

    def _ensure_teams(
        self,
        blk: _EventBlock,
        ek: EventKey,
        teams: Sequence[TeamKey],
        days_map: Dict[TeamKey, float],
        h: HyperParams,
        has_u: bool,
        is_offseason: bool,
    ) -> None:
        added_prev: List[Tuple[int, EventKey, int, float]] = []
        for t in sorted(set(teams)):
            if t in blk.idx:
                continue
            rec = self._entry_prior_record(t, ek, days_map, h)
            bi = blk.add_team(t, rec.m0, rec.P0)
            if rec.prev_rec is not None:
                added_prev.append((bi, *rec.prev_rec))
            if not is_offseason:
                zT, vT = self._career_zv(t)
                if rec.edge_info is None:
                    self._add_anchor(blk.ev_id, bi, rec.m0, rec.P0, zT, vT)
                else:
                    f_dt, q_k, _ = _ou_step(
                        rec.days_t, self.pr.tau_ev_days, self.pr.q_ev, 0.010
                    )
                    self._add_markov_edge(
                        blk.ev_id, bi, rec.edge_info, f_dt, q_k, zT, vT
                    )
                self.team_latest[t] = ek
        if len(added_prev) >= 2:
            self._fill_entry_cross_cov(blk.cov, added_prev, has_u)

    @staticmethod
    def _build_obs_rows(
        sides: Tuple[_ObsSide, _ObsSide],
        sig: float,
        Ls: float,
        Lu: float,
        foul_mean: float,
        comp: bool,
        use_comp: bool,
        has_u: bool,
    ) -> Tuple[List[int], List[int], np.ndarray, np.ndarray, Tuple[np.ndarray, ...]]:
        uniq_idx = sorted({i for s in sides for i in s.idxs})
        active = [0, *(j for i in uniq_idx for j in (i, i + 1))]
        pos = {vi: k for k, vi in enumerate(active)}
        m_rows = 2 + (
            sum(len(s.idxs) for s in sides if s.score is not None) if use_comp else 0
        )
        H = np.zeros((m_rows, len(active)), dtype=float)
        y_vec, raw_y, c_Ls, c_Lu, c_foul, c_off = (
            np.zeros(m_rows, dtype=float) for _ in range(6)
        )
        H[:2, 0] = c_Ls[:2] = 1.0
        row = 2
        for r_own, side in enumerate(sides):
            r_opp = 1 - r_own
            for a, i in enumerate(side.idxs):
                H[r_own, pos[i]] += side.w_own[a]
                H[r_opp, pos[i]] += side.w_opp[a]
                if not use_comp and has_u:
                    H[r_own, pos[i + 1]] += 1.0
            if side.score is None:
                # Keep this lineup's defensive columns in the opponent's row. The vacant
                # shared row is removed before conditioning.
                continue
            c_off[r_own] = side.coff
            if use_comp:
                assert side.rp is not None and side.fp is not None
                raw_y[r_own] = side.score - sum(side.rp) - side.fp
                y_vec[r_own] = (raw_y[r_own] - Ls) / sig + side.coff
                for i, pts in zip(side.idxs, side.rp):
                    H[row, pos[i + 1]] = c_Lu[row] = 1.0
                    raw_y[row] = pts
                    y_vec[row] = (pts - Lu) / sig
                    row += 1
            else:
                raw_y[r_own] = side.score
                if comp:
                    c_Lu[r_own], c_foul[r_own] = len(side.idxs), 1.0
                lvl = Ls + (len(side.idxs) * Lu + foul_mean if comp else 0.0)
                y_vec[r_own] = (side.score - lvl) / sig + side.coff
        return uniq_idx, active, H, y_vec, (raw_y, c_Ls, c_Lu, c_foul, c_off)

    def _update_online_physics(
        self,
        blk: _EventBlock,
        is_qm: bool,
        use_comp: bool,
        has_u: bool,
        gam_qm: float,
        gam: float,
        mw0: float,
        y_vec: np.ndarray,
        red_s: _PhysicsSide,
        blue_s: _PhysicsSide,
    ) -> None:
        sr, ur, wt_r, wb_r, w_own_r, off_r = red_s
        sb, ub, wt_b, wb_b, w_own_b, off_b = blue_s
        sr_sum, sb_sum = float(sr.sum()), float(sb.sum())
        ur_sum = float(ur.sum()) if (not use_comp and has_u) else 0.0
        ub_sum = float(ub.sum()) if (not use_comp and has_u) else 0.0
        e_ng_r = float(y_vec[0] - off_r - mw0 - sr_sum - ur_sum)
        e_ng_b = float(y_vec[1] - off_b - mw0 - sb_sum - ub_sum)
        if not is_qm:
            ds = float(w_own_r @ sr - w_own_b @ sb)
            dy = float((y_vec[0] - off_r - ur_sum) - (y_vec[1] - off_b - ub_sum))
            w_po = _huber_weight(dy - (1.0 + gam) * ds, 3.5)
            ds_c = clamp(ds, -4.0, 4.0)
            self.g_po_xy += w_po * (ds_c * (dy - (1.0 + gam_qm) * ds))
            self.g_po_xx += w_po * (ds_c * ds_c)
            return
        # Strictly pre-update symmetric within-event centering across Red and Blue.
        mx_pre, my_pre = blk.g_mx, blk.g_my
        if blk.g_n >= 4.0:
            for xo, yo in ((sb_sum, e_ng_r), (sr_sum, e_ng_b)):
                xc, yc = clamp(xo - mx_pre, -4.0, 4.0), yo - my_pre
                w_g = _huber_weight(yc + gam_qm * xc, 2.5)
                self.g_xy += w_g * (-xc * yc)
                self.g_xx += w_g * (xc * xc)
        ref_y = my_pre if blk.g_n >= 2.0 else 0.0
        yr_c = ref_y + clamp(e_ng_r - ref_y, -4.0, 4.0)
        yb_c = ref_y + clamp(e_ng_b - ref_y, -4.0, 4.0)
        blk.g_n += 2.0
        w_gn = 2.0 / blk.g_n
        blk.g_mx += w_gn * (0.5 * (sb_sum + sr_sum) - blk.g_mx)
        blk.g_my += w_gn * (0.5 * (yr_c + yb_c) - blk.g_my)
        # Red-minus-Blue difference regression cancels Ls drift and event level identically.
        dsr, dsb = sr - sr_sum / 3.0, sb - sb_sum / 3.0
        rx_r = np.array([float(wt_r @ dsr), float(wb_r @ dsr)], dtype=float)
        rx_b = np.array([float(wt_b @ dsb), float(wb_b @ dsb)], dtype=float)
        dr = (1.0 + gam) * (rx_r - rx_b)
        de = (e_ng_r + gam * sb_sum) - (e_ng_b + gam * sr_sum)
        w_a = _huber_weight(de - float(dr @ self._agg_c), 3.5)
        self.agg_xx += w_a * np.outer(dr, dr)
        self.agg_xe += w_a * (dr * de)
        self._agg_c = self._compute_agg()
        self.r_own_n += 2.0
        w_m = max(2.0 / self.r_own_n, 2.0 / max(10.0 * self.pr.physics_prior_n, 1.0))
        self.r_own_mean += w_m * (0.5 * (rx_r + rx_b) - self.r_own_mean)

    def _obs_noise_matrix(
        self,
        m_rows: int,
        nr: int,
        nb: int,
        comp: bool,
        use_comp: bool,
        h: HyperParams,
        rs: float,
        ru: float,
        rho_opp: float,
        e_eff: np.ndarray,
        HCH: np.ndarray,
    ) -> np.ndarray:
        rho_c = clamp(rho_opp, -0.75, 0.75)
        R = np.zeros((m_rows, m_rows), dtype=float)
        if use_comp:
            R[0, 0] = R[1, 1] = rs
            R[0, 1] = R[1, 0] = rho_c * rs
            np.fill_diagonal(R[2:, 2:], ru)
        else:
            r0, r1 = (
                max((h.rs + k * h.ru + h.rf) if comp else rs, 1e-4) for k in (nr, nb)
            )
            R[0, 0], R[1, 1] = r0, r1
            R[0, 1] = R[1, 0] = rho_c * math.sqrt(r0 * r1)
        nu, c2 = max(self.pr.student_t_nu, 2.0), 2.2 * 2.2
        scale_inv = np.ones(m_rows, dtype=float)
        for r in (0, 1):
            rj2 = (float(e_eff[r]) ** 2) / max(float(HCH[r, r] + R[r, r]), 1e-6)
            if rj2 > c2:
                scale_inv[r] = 1.0 / math.sqrt(max((nu + c2) / (nu + rj2), 0.05))
        return (
            R * np.outer(scale_inv, scale_inv)
            if (scale_inv[0] > 1.0 or scale_inv[1] > 1.0)
            else R
        )

    def update_match(
        self,
        ek: EventKey,
        red: Sequence[TeamKey],
        blue: Sequence[TeamKey],
        rsc_clean: Optional[float],
        bsc_clean: Optional[float],
        rp_r: Optional[Sequence[float]],
        rp_b: Optional[Sequence[float]],
        fp_r: Optional[float],
        fp_b: Optional[float],
        days_map: Dict[TeamKey, float],
        h: HyperParams,
        sig: float,
        Ls: float,
        Lu: float,
        foul_mean: float,
        comp: bool,
        is_qm: bool,
        obs_offset_r: float = 0.0,
        obs_offset_b: float = 0.0,
        is_offseason: bool = False,
        rho_opp: float = 0.0,
    ) -> Tuple[
        List[float], List[float], List[float], List[float], List[float], List[float]
    ]:
        """Ingest one match into the active event block and continuous-time OU Markov factor graph.

        Returns unbiased pre-IRLS `(es_pts, v_ep_s_pts2, s_diag_s_pts2, eu_pts, v_ep_u_pts2, s_diag_u_pts2)`.
        Shared-score innovation lists are empty when `comp` is true without score breakdowns.
        A `None` score masks that alliance's rows while keeping its lineup in the opponent's row.
        """
        if rsc_clean is None and bsc_clean is None:
            return [], [], [], [], [], []
        r_ord, red_c, rp_r_c, key_r = _canonicalize_alliance(
            red, rp_r, rsc_clean, fp_r, obs_offset_r
        )
        b_ord, blue_c, rp_b_c, key_b = _canonicalize_alliance(
            blue, rp_b, bsc_clean, fp_b, obs_offset_b
        )
        swapped = key_r > key_b
        if swapped:
            red_c, blue_c = blue_c, red_c
            rsc_clean, bsc_clean = bsc_clean, rsc_clean
            rp_r_c, rp_b_c = rp_b_c, rp_r_c
            fp_r, fp_b = fp_b, fp_r
            obs_offset_r, obs_offset_b = obs_offset_b, obs_offset_r

        pool = self.offseason_events if is_offseason else self.events
        blk = pool.get(ek)
        if blk is None:
            blk = _EventBlock(
                self.pr.ev_effect_var, ev_id=-1 if is_offseason else len(self.ev_order)
            )
            pool[ek] = blk
            if not is_offseason:
                self.ev_order.append(ek)

        has_u = h.tu2 > _HAS_U_EPS
        if not is_offseason:
            if not self._r_own_init:
                e3 = _ORDER3_MEAN * math.sqrt(max(h.ts2, 1e-6))
                self.r_own_mean[:] = (e3, -e3)
                self._r_own_init = True
            self._last_h = h
            h_key = (h.ts2, h.tu2, h.kap)
            if self._priors_h_key is not None and h_key != self._priors_h_key:
                self._priors_dirty = True

        self._ensure_teams(blk, ek, (*red_c, *blue_c), days_map, h, has_u, is_offseason)
        nr, nb, n = len(red_c), len(blue_c), blk.n
        mu_loc, cov = blk.mu[:n], blk.cov[:n, :n]
        use_eff = (not is_offseason) and (self.global_step > 0)
        mu_work = blk.mu_eff[:n] if use_eff else mu_loc
        gam_qm = self.gamma(is_qm=True)
        gam = gam_qm if is_qm else self.gamma(is_qm=False)

        idx_r = [blk.idx[t] for t in red_c]
        idx_b = [blk.idx[t] for t in blue_c]
        ir, ib = np.asarray(idx_r, dtype=int), np.asarray(idx_b, dtype=int)
        sr, ur = mu_work[ir], mu_work[ir + 1]
        sb, ub = mu_work[ib], mu_work[ib + 1]
        aw = self._alliance_weights(sr + ur, sb + ub, gam)
        paired = rsc_clean is not None and bsc_clean is not None
        use_comp = (
            comp
            and (rsc_clean is None or (rp_r_c is not None and fp_r is not None))
            and (bsc_clean is None or (rp_b_c is not None and fp_b is not None))
        )
        sides = (
            _ObsSide(
                idx_r,
                aw.w_own_r,
                aw.w_opp_b,
                rsc_clean,
                rp_r_c,
                fp_r,
                aw.c_r - obs_offset_r,
            ),
            _ObsSide(
                idx_b,
                aw.w_own_b,
                aw.w_opp_r,
                bsc_clean,
                rp_b_c,
                fp_b,
                aw.c_b - obs_offset_b,
            ),
        )
        uniq_idx, active, H, y_vec, b_vecs = self._build_obs_rows(
            sides, sig, Ls, Lu, foul_mean, comp, use_comp, has_u
        )

        C_act = cov[:, active]
        cov_a = C_act[active, :]
        e_loc = y_vec - H @ mu_loc[active]
        e_eff = (y_vec - H @ mu_work[active]) if use_eff else e_loc
        HCH = H @ cov_a @ H.T
        sig2, rs = sig * sig, max(h.rs, 1e-4)
        ru = max(h.ru, 1e-4) if use_comp else 1.0

        def _innov(
            rows: Sequence[int], r_var: float
        ) -> Tuple[List[float], List[float], List[float]]:
            return (
                [float(e_loc[r] * sig) for r in rows],
                [float(max(HCH[r, r], 0.0) * sig2) for r in rows],
                [float(max(HCH[r, r] + r_var, 1e-4) * sig2) for r in rows],
            )

        shared_rows = (0, 1) if paired else ((0,) if rsc_clean is not None else (1,))
        es_pts, v_ep_s_pts2, s_diag_s_pts2 = (
            ([], [], []) if (comp and not use_comp) else _innov(shared_rows, rs)
        )
        eu_pts, v_ep_u_pts2, s_diag_u_pts2 = _innov(range(2, len(y_vec)), ru)

        if paired and not is_offseason and nr == 3 and nb == 3:
            self._update_online_physics(
                blk,
                is_qm,
                use_comp,
                has_u,
                gam_qm,
                gam,
                float(mu_work[0]),
                y_vec,
                _PhysicsSide(sr, ur, aw.wt_r, aw.wb_r, aw.w_own_r, aw.c_r),
                _PhysicsSide(sb, ub, aw.wt_b, aw.wb_b, aw.w_own_b, aw.c_b),
            )

        R = self._obs_noise_matrix(
            len(y_vec), nr, nb, comp, use_comp, h, rs, ru, rho_opp, e_eff, HCH
        )
        if not paired:
            # Marginalize the missing alliance in both the local Kalman system and the
            # global sufficient statistics. Never fit a zero target.
            rows = [*shared_rows, *range(2, len(y_vec))]
            H, HCH, R = H[rows], HCH[np.ix_(rows, rows)], R[np.ix_(rows, rows)]
            e_loc, e_eff = e_loc[rows], e_eff[rows]
            b_vecs = tuple(v[rows] for v in b_vecs)
        # Exact PSD-preserving low-rank Joseph-form covariance update on the active block.
        CHt = C_act @ H.T
        K_gain = np.linalg.solve(HCH + R, CHt.T).T
        mu_loc += K_gain @ e_loc
        blk.mu_eff[:n] = blk.mu_eff[:n] + K_gain @ e_eff if use_eff else mu_loc
        M_cov = cov - K_gain @ CHt.T
        cov_new = M_cov - (M_cov[:, active] @ H.T) @ K_gain.T + (K_gain @ R) @ K_gain.T
        blk.cov[:n, :n] = 0.5 * (cov_new + cov_new.T)

        qm = self.pr.q_match
        if qm > 0.0 and uniq_idx:
            S0 = self.prior_cov(h)
            q_mat = qm * S0
            for i in uniq_idx:
                blk.cov[i : i + 2, i : i + 2] += q_mat
            if not is_offseason:
                _woodbury_diffuse(
                    blk, n, active[1:] if has_u else uniq_idx, S0, qm, has_u
                )

        HtR = H.T @ np.linalg.inv(R)
        blk.L_obs[np.ix_(active, active)] += HtR @ H
        for attr, vec in zip(_B_ATTRS, b_vecs):
            getattr(blk, attr)[active] += HtR @ vec

        if not is_offseason:
            self.match_count += 1
            if self.global_step > 0 and self.match_count % self.global_step == 0:
                self.solve_global(Ls=Ls, Lu=Lu, foul_mean=foul_mean, sig=sig, h=h)

        if swapped and es_pts:
            es_pts, v_ep_s_pts2, s_diag_s_pts2 = (
                es_pts[::-1],
                v_ep_s_pts2[::-1],
                s_diag_s_pts2[::-1],
            )
        if eu_pts:

            def _restore_u(vals: List[float]) -> List[float]:
                if not paired:
                    order = r_ord if (rsc_clean is not None) != swapped else b_ord
                    return [vals[i] for i in np.argsort(order)]
                ur_c, ub_c = (
                    (vals[nr:], vals[:nr]) if swapped else (vals[:nr], vals[nr:])
                )
                out = [0.0] * len(vals)
                for offset, order, chunk in (
                    (0, r_ord, ur_c),
                    (len(r_ord), b_ord, ub_c),
                ):
                    for c_pos, o_pos in enumerate(order):
                        out[offset + o_pos] = chunk[c_pos]
                return out

            eu_pts, v_ep_u_pts2, s_diag_u_pts2 = (
                _restore_u(eu_pts),
                _restore_u(v_ep_u_pts2),
                _restore_u(s_diag_u_pts2),
            )
        return es_pts, v_ep_s_pts2, s_diag_s_pts2, eu_pts, v_ep_u_pts2, s_diag_u_pts2

    def solve_global(
        self,
        Ls: float,
        Lu: float,
        foul_mean: float,
        sig: float,
        max_iters: Optional[int] = None,
        tol: float = 1e-8,
        h: Optional[HyperParams] = None,
    ) -> None:
        """Solve the exact unified continuous-time Markov season precision system via Block-Jacobi CG."""
        if not self.ev_order:
            return
        target_h = h if h is not None else self._last_h
        if target_h is not None:
            if h is not None:
                self._last_h = h
            h_key = (target_h.ts2, target_h.tu2, target_h.kap)
            if self._priors_dirty or self._priors_h_key != h_key:
                self._refresh_priors(target_h)

        ev_blks = [self.events[ek] for ek in self.ev_order]
        ev_offs = np.cumsum([0, *(blk.n for blk in ev_blks[:-1])], dtype=np.int64)
        spans = [(int(s0), int(s0) + blk.n, blk) for s0, blk in zip(ev_offs, ev_blks)]
        ev_dim = spans[-1][1]
        inv_sig = 1.0 / sig

        eta = self._current_eta()
        b, x, d00, d01, d11 = (np.zeros(ev_dim, dtype=float) for _ in range(5))
        is_pair = np.zeros(ev_dim, dtype=bool)
        for s0, s1, blk in spans:
            n = s1 - s0
            b_obs = (
                blk.b_raw[:n]
                - Ls * blk.b_Ls[:n]
                - Lu * blk.b_Lu[:n]
                - foul_mean * blk.b_foul[:n]
            ) * inv_sig + blk.b_coff[:n]
            b[s0:s1] = eta * b_obs
            x[s0:s1] = blk.mu_eff[:n] if blk.has_global else blk.mu[:n]
            d00[s0] = blk.ev_prec + eta * blk.L_obs[0, 0]
            if n > 1:
                L, li0 = blk.L_obs[:n, :n], np.arange(1, n, 2)
                idx0 = s0 + li0
                is_pair[idx0] = True
                d00[idx0] = eta * L[li0, li0]
                d01[idx0] = eta * L[li0, li0 + 1]
                d11[idx0] = eta * L[li0 + 1, li0 + 1]

        def _add_diag(
            idx: np.ndarray, mat: np.ndarray, scale: Optional[np.ndarray] = None
        ) -> None:
            for diag, r_i, c_i in ((d00, 0, 0), (d01, 0, 1), (d11, 1, 1)):
                vals = mat[:, r_i, c_i]
                diag[idx] += vals if scale is None else scale * vals

        # Direct indexed `+=` is exact because a0, ec0, and ep0 are each strictly duplicate-free.
        na, ne = self._anc_n, self._edge_n
        if na > 0:
            a0 = ev_offs[self._a_ec[:na]] + self._a_ic[:na]
            a_2, aP = np.column_stack((a0, a0 + 1)), self._a_P[:na]
            b[a_2] += self._a_Pm[:na]
            _add_diag(a0, aP)
        if ne > 0:
            ec0 = ev_offs[self._e_ec[:ne]] + self._e_ic[:ne]
            ep0 = ev_offs[self._e_ep[:ne]] + self._e_ip[:ne]
            ec_2, ep_2 = np.column_stack((ec0, ec0 + 1)), np.column_stack(
                (ep0, ep0 + 1)
            )
            phi, W, qd = self._e_phi[:ne], self._e_W[:ne], self._e_qd[:ne]
            b[ec_2] += qd
            b[ep_2] += -phi[:, None] * qd
            _add_diag(ec0, W)
            _add_diag(ep0, W, phi * phi)

        inv_ev0 = 1.0 / np.maximum(d00[ev_offs], 1e-9)
        p_idx = np.flatnonzero(is_pair)
        p00, p01, p11 = d00[p_idx] + 1e-9, d01[p_idx], d11[p_idx] + 1e-9
        p_det = np.maximum(p00 * p11 - p01 * p01, 1e-12)
        inv_p00, inv_p01, inv_p11 = p11 / p_det, -p01 / p_det, p00 / p_det

        def apply_A(v: np.ndarray) -> np.ndarray:
            out = np.empty(ev_dim, dtype=float)
            for s0, s1, blk in spans:
                vs = v[s0:s1]
                lv = blk.L_obs[: s1 - s0, : s1 - s0] @ vs
                out[s0:s1] = eta * lv
                out[s0] += blk.ev_prec * vs[0]
            if na > 0:
                out[a_2] += np.einsum("mij,mj->mi", aP, v[a_2])
            if ne > 0:
                z = np.einsum("mij,mj->mi", W, v[ec_2] - phi[:, None] * v[ep_2])
                out[ec_2] += z
                out[ep_2] += -phi[:, None] * z
            return out

        def apply_M(r_vec: np.ndarray) -> np.ndarray:
            z = np.empty(ev_dim, dtype=float)
            z[ev_offs] = r_vec[ev_offs] * inv_ev0
            r0, r1 = r_vec[p_idx], r_vec[p_idx + 1]
            z[p_idx] = inv_p00 * r0 + inv_p01 * r1
            z[p_idx + 1] = inv_p01 * r0 + inv_p11 * r1
            return z

        r = b - apply_A(x)
        thresh = tol * max(float(np.linalg.norm(b)), 1.0)
        iters = self.cg_iters if max_iters is None else max_iters
        if float(np.linalg.norm(r)) > thresh:
            z = apply_M(r)
            p_dir, rz = z.copy(), float(r @ z)
            for _ in range(iters):
                Ap = apply_A(p_dir)
                denom = float(p_dir @ Ap)
                if denom <= 1e-30:
                    break
                alpha = rz / denom
                x += alpha * p_dir
                r -= alpha * Ap
                if float(np.linalg.norm(r)) <= thresh:
                    break
                z = apply_M(r)
                rz_new = float(r @ z)
                p_dir = z + (rz_new / max(rz, 1e-30)) * p_dir
                rz = rz_new

        for s0, s1, blk in spans:
            blk.x_global[: s1 - s0] = blk.mu_eff[: s1 - s0] = x[s0:s1]
            blk.has_global = True
        self.global_solves += 1

    def end_season(
        self,
        season: Year,
        Ls: float,
        Lu: float,
        foul_mean: float,
        sig: float,
        h: HyperParams,
    ) -> None:
        """Finalize global MAP solve and roll standardized posteriors into cross-season priors."""
        if self.ev_order:
            self.solve_global(
                Ls=Ls, Lu=Lu, foul_mean=foul_mean, sig=sig, max_iters=60, tol=1e-9, h=h
            )
        if not self.team_latest:
            return
        ev_sum: Dict[TeamKey, float] = {}
        ev_cnt: Dict[TeamKey, int] = {}
        for ek_e in self.ev_order:
            blk_e = self.events[ek_e]
            for tm, bi in blk_e.idx.items():
                ev_sum[tm] = ev_sum.get(tm, 0.0) + float(
                    blk_e.x_global[bi] + blk_e.x_global[bi + 1]
                )
                ev_cnt[tm] = ev_cnt.get(tm, 0) + 1

        tT2 = float(max(self.prior_cov(h).sum(), 0.05))
        sd_T, q_between, c, has_hist = (
            math.sqrt(tT2),
            0.5 * self.pr.q_ev * tT2,
            self._career_c(),
            bool(self.career),
        )
        records: List[_CareerRollRecord] = []
        sum_diff = sum_alpha = 0.0
        for t, ek in self.team_latest.items():
            pblk = self.events[ek]
            pi, cnt = pblk.idx[t], ev_cnt[t]
            m_use = 0.5 * float(pblk.x_global[pi] + pblk.x_global[pi + 1]) + 0.5 * (
                ev_sum[t] / cnt
            )
            v_use = float(max(pblk.cov[pi : pi + 2, pi : pi + 2].sum(), 1e-4)) + (
                q_between if cnt > 1 else 0.0
            )
            mu_p, sig_p = self._predict_career(t, season, has_history=has_hist)
            z0, v0 = self._career_proj(mu_p, sig_p, c, 1e-4)
            m0, v0_T = z0 * sd_T, v0 * tT2
            v_eff_T = min(v_use, v0_T)
            alpha = max(0.0, 1.0 - v_eff_T / max(v0_T, 1e-6))
            sum_diff += m_use - m0
            sum_alpha += alpha
            records.append(
                _CareerRollRecord(t, m_use, v_eff_T, mu_p, sig_p, z0, v0, m0, alpha)
            )

        drift_T = (sum_diff / sum_alpha) if sum_alpha > 1e-6 else 0.0
        m_debs = np.array(
            [rec.m_use - rec.alpha * drift_T for rec in records], dtype=float
        )
        sd_pop = math.sqrt(
            max(
                float(m_debs.var()) + float(np.mean([rec.v_eff_T for rec in records])),
                tT2,
            )
        )
        for m_deb, rec in zip(m_debs, records):
            zc = (1.0 - rec.alpha) * rec.z0 + (
                float(m_deb) - (1.0 - rec.alpha) * rec.m0
            ) / sd_pop
            vz_eff = clamp((1.0 - rec.alpha) * rec.v0, 1e-3, rec.v0)
            g_vec = (rec.sig_p @ c) / rec.v0
            sig_post = rec.sig_p - (rec.v0 - vz_eff) * np.outer(g_vec, g_vec)
            self.career[rec.team] = (
                rec.mu_p + g_vec * (zc - rec.z0),
                0.5 * (sig_post + sig_post.T),
                season,
            )

        if self.agg_xx.trace() > 10.0:
            self.agg_pool_xx = 0.85 * self.agg_pool_xx + self.agg_xx
            self.agg_pool_xe = 0.85 * self.agg_pool_xe + self.agg_xe
            tr = float(self.agg_pool_xx.trace())
            if tr > 4000.0:
                sc = 4000.0 / tr
                self.agg_pool_xx *= sc
                self.agg_pool_xe *= sc
            self.agg_prior = _solve_agg(
                self.agg_pool_xx, self.agg_pool_xe, self.pr.physics_prior_n
            )


class _BTBlock:
    __slots__ = ("idx", "n", "mu", "cov")

    def __init__(self, cap: int = 32) -> None:
        self.idx: Dict[str, int] = {}
        self.n = 0
        self.mu = np.zeros(cap, dtype=float)
        self.cov = np.zeros((cap, cap), dtype=float)

    def add_team(self, team: str, m0: float, v0: float) -> int:
        i = self.n
        if i >= len(self.mu):
            nc = max(len(self.mu) * 2, i + 16)
            _grow_arrays(self, i, nc, ("mu",))
            _grow_arrays(self, i, nc, ("cov",), square=True)
        self.idx[team] = i
        self.mu[i], self.cov[i, i] = m0, v0
        self.n = i + 1
        return i


class BradleyTerryGraph:
    """1D partner-deconfounded career Bradley-Terry win factor graph (Laplace updates)."""

    def __init__(self, prior: BPRPrior) -> None:
        self.pr = prior
        self.prog_w: Dict[TeamKey, Tuple[float, float, Year]] = {}
        self.season: Optional[Year] = None
        self.reset_season(None)

    def reset_season(self, season: Optional[Year]) -> None:
        """Clear all within-season event blocks and live team event pointers."""
        self.season = season
        self.events: Dict[EventKey, _BTBlock] = {}
        self.offseason_events: Dict[EventKey, _BTBlock] = {}
        self.team_latest: Dict[TeamKey, EventKey] = {}

    def _prior(
        self, team: TeamKey, ek: EventKey, days_since: float
    ) -> Tuple[float, float]:
        v0 = self.pr.bt_var
        pek = self.team_latest.get(team)
        if pek is not None and pek != ek:
            pblk = self.events[pek]
            pi = pblk.idx[team]
            m, v = float(pblk.mu[pi]), float(pblk.cov[pi, pi])
            _, q, scale = _ou_step(
                days_since, self.pr.tau_ev_days, self.pr.bt_q_ev, 0.0
            )
        else:
            pg = self.prog_w.get(team)
            if pg is None:
                return 0.0, v0
            m, v = pg[0], pg[1]
            scale = self.pr.bt_rho ** max(1, (self.season or 0) - pg[2])
            q = 1.0 - scale * scale
        return scale * m, clamp((scale * scale) * v + q * v0, 1e-4, v0)

    def side_sums(
        self,
        ek: str,
        red: Sequence[str],
        blue: Sequence[str],
        days_map: Dict[str, float],
        is_offseason: bool = False,
    ) -> Tuple[float, float]:
        """Return `(sum_R w, sum_B w)`. Strictly read-only and allocation-free."""
        blk = (self.offseason_events if is_offseason else self.events).get(ek)

        def _side_sum(teams: Sequence[str]) -> float:
            total = 0.0
            for t in teams:
                bi = blk.idx.get(t) if blk is not None else None
                total += (
                    float(blk.mu[bi])
                    if (blk is not None and bi is not None)
                    else self._prior(t, ek, days_map.get(t, 14.0))[0]
                )
            return total

        return _side_sum(red), _side_sum(blue)

    def update(
        self,
        ek: str,
        red: Sequence[str],
        blue: Sequence[str],
        y_win: float,
        days_map: Dict[str, float],
        is_offseason: bool = False,
    ) -> None:
        """Apply one rank-1 Joseph-form Laplace update and per-team diffusion step."""
        pool = self.offseason_events if is_offseason else self.events
        blk = pool.get(ek)
        if blk is None:
            blk = _BTBlock()
            pool[ek] = blk
        uniq_teams = sorted(set(red) | set(blue))
        for t in uniq_teams:
            if t not in blk.idx:
                blk.add_team(t, *self._prior(t, ek, days_map.get(t, 14.0)))
        n = blk.n
        mu, cov = blk.mu[:n], blk.cov[:n, :n]
        h = np.zeros(n, dtype=float)
        for teams, sign in ((red, 1.0), (blue, -1.0)):
            for t in teams:
                h[blk.idx[t]] += sign
        Sh = cov @ h
        p = 1.0 / (1.0 + math.exp(-clamp(float(h @ mu), -12.0, 12.0)))
        r_var = 1.0 / max(p * (1.0 - p), 1e-4)
        gain = Sh / (max(float(h @ Sh), 0.0) + r_var)
        mu += gain * ((y_win - p) * r_var)
        M_cov = cov - np.outer(gain, Sh)
        cov_new = M_cov - np.outer(M_cov @ h, gain) + r_var * np.outer(gain, gain)
        blk.cov[:n, :n] = 0.5 * (cov_new + cov_new.T)
        qw = self.pr.q_match * self.pr.bt_var
        for t in uniq_teams:
            blk.cov[blk.idx[t], blk.idx[t]] += qw
            if not is_offseason:
                self.team_latest[t] = ek

    def end_season(self, season: Year) -> None:
        """Store centered filtered 1D season posteriors for cross-season carryover."""
        if not self.team_latest:
            return
        v0 = self.pr.bt_var
        live: Dict[TeamKey, Tuple[float, float]] = {}
        for t, ek in self.team_latest.items():
            blk = self.events[ek]
            i = blk.idx[t]
            live[t] = (float(blk.mu[i]), clamp(float(blk.cov[i, i]), 1e-4, v0))
        mean_w = float(np.mean([mv[0] for mv in live.values()]))
        for t, (m, v) in live.items():
            self.prog_w[t] = (m - mean_w, v, season)
