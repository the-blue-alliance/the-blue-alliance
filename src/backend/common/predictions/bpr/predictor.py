"""BPR: Bayesian Power Rating — Standalone Online FRC Match Predictor (v7).

A three-layer online architecture with zero cross-model imports and exact Red/Blue
swap and within-alliance station-permutation invariance on both `predict_match()`
and `update()`:

- **Layer 1 — Core Rating Engine** (`SeasonScale`, `MarkovFactorGraph`, governed
  by `BPRPrior`): scale-invariant variance decomposition and an online-linearized
  continuous-time OU Gaussian factor graph producing team `(s, u)` ratings and
  uncertainties from streaming match outcomes (zero stored match history).
- **Layer 2 — Online Match & RP Calibration Stack** (`RobotHealth`,
  `BradleyTerryGraph`, 14D physical match offsets + 2D saturation, 6D
  `PhysicalDispersion`, `SymMarginCDF`, 13D `OnlineBayesLink`, `CleanCondGmm`,
  `BonusModel` + `CoherentRPJoint`): online calibration/fusion heads turning core
  ratings into native win, score, and ranking-point distributions.
- **Layer 3 — Robot Roles & Joint Score Law** (`RoleFilter`, `ScoreReadout`,
  `BonusTilt`): 6D robot-role matchups tilt one joint red/blue score law anchored to
  the native forecast, and correct the native bonus probabilities. This layer only
  reads Layers 1 and 2, whose learning never sees its output.
"""

from __future__ import annotations

import functools
import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np

from backend.common.consts.alliance_color import AllianceColor
from backend.common.consts.comp_level import CompLevel
from backend.common.consts.event_type import EventType
from backend.common.models.event import Event
from backend.common.models.keys import EventKey, TeamKey, Year
from backend.common.models.match import Match
from backend.common.predictions.bpr.bonus import (
    _bivar_orthant,
    BonusDict,
    BonusModel,
    CoherentRPJoint,
    FallbackBonusModel,
)
from backend.common.predictions.bpr.bonus_tilt import BonusProposal, BonusTilt
from backend.common.predictions.bpr.distribution import (
    _logit,
    CleanCondGmm,
    ndtri,
    OnlineBayesLink,
    PhysicalDispersion,
    refit_gmm,
    SymMarginCDF,
)
from backend.common.predictions.bpr.graph import (
    BradleyTerryGraph,
    MarkovFactorGraph,
    smooth_rank_weights,
)
from backend.common.predictions.bpr.joint import (
    ScoreForecast,
    ScoreGrid,
    ScoreReadout,
)
from backend.common.predictions.bpr.priors import BPRPrior
from backend.common.predictions.bpr.roles import (
    DESIGN_DIM,
    RatingContext,
    RoleFilter,
    RoleView,
)
from backend.common.predictions.bpr.rulebook import (
    bonus_keys_for_season,
    clamp,
    dt_to_epoch,
    finite_num,
    game_for_season,
    nested_pairs_for_season,
    rp_values,
    score_evidence,
    ScoreEvidence,
    SUPPORTED_BONUS_SEASONS,
    SUPPORTED_SEASONS,
    Tier,
    tier_of,
)
from backend.common.predictions.bpr.scale import HyperParams, RobotHealth, SeasonScale
from backend.common.predictions.bpr.tasks import alliance_credits, TASKS
from backend.common.predictions.types import (
    AllianceMatchPrediction,
    BonusRPKey,
    MatchPrediction,
    ScoreGMM,
)

_PO_BONUS_SHIFTS: Dict[Year, Tuple[int, int]] = {2016: (20, 25), 2017: (20, 100)}
_BONUS_RP_KEYS: Tuple[BonusRPKey, ...] = ("rp_1", "rp_2", "rp_3")
_WIN_RANK_TAU = 0.20
_SAT_DECAY = 0.9975 * 0.9975
_SAT_RIDGE = np.diag(np.array((80.0, 400.0), dtype=float))


@dataclass(slots=True)
class _MatchContext:
    ek: EventKey
    cur_time: Optional[int]
    ev_type: EventType
    is_qm: bool
    is_finals: bool
    sig: float
    cov_j: np.ndarray
    days_map: Dict[TeamKey, float]
    tier: Tier


@dataclass(slots=True)
class _SidePreMatch:
    x_fg: float
    s_sum: float
    u_raw: float
    s_top: float
    s_bot: float
    t_top: float
    t_bot: float
    vol: float
    syn: float
    wf: np.ndarray
    pf: np.ndarray
    phys: float
    warm: float
    pm: float
    satf: np.ndarray
    sat: float
    x_clean: float
    lvl: float
    foul_pts: float
    mu_clean: float
    mu_tot: float
    dq_own: float
    po_seed: float
    po_ub: float
    v_ep: float
    ed: float
    v_ep_pmf: float
    r_al_raw: float
    vf: np.ndarray
    va: float
    sd: float
    sd_raw: float
    bonus: Dict[BonusRPKey, float] = field(default_factory=dict)
    fb_x: Optional[np.ndarray] = None
    bf: Optional[np.ndarray] = None
    pmf: Optional[np.ndarray] = None
    rp_pmf: Optional[np.ndarray] = None


@dataclass(slots=True)
class _PreMatchState:
    p_win: float
    x_win: np.ndarray
    dm_clean: float
    v_d: float
    sig: float
    h: HyperParams
    rho_opp: float
    days_map: Dict[TeamKey, float]
    v_ep_d: float
    tier: Tier
    bkeys: Tuple[BonusRPKey, ...]
    pre_rule: Optional[Tuple[BonusDict, BonusDict]]
    z_map: Optional[Dict[TeamKey, float]]
    zu_map: Optional[Dict[TeamKey, float]]
    pt_tie: float
    nested_pairs: Tuple[Tuple[BonusRPKey, BonusRPKey], ...]
    need_po_bon: bool
    mix_r: Tuple[Tuple[int, float], ...]
    mix_b: Tuple[Tuple[int, float], ...]
    red: _SidePreMatch
    blue: _SidePreMatch


@dataclass(frozen=True, slots=True)
class _JointForecast:
    """Layer 3's pre-match forecast, kept until the same match's update."""

    grid: ScoreGrid
    law: ScoreForecast
    roles: Optional[RoleView]
    bonus: Optional[BonusProposal]


def match_winner_to_y_win(match: Match) -> float:
    """Return 1.0 for red win, 0.0 for blue win, 0.5 for tie (with score fallback for 2015 playoffs)."""
    winning_alliance = match.winning_alliance
    if winning_alliance == AllianceColor.RED:
        return 1.0
    if winning_alliance == AllianceColor.BLUE:
        return 0.0
    alliances = match.alliances
    red_score = alliances[AllianceColor.RED]["score"]
    blue_score = alliances[AllianceColor.BLUE]["score"]
    if red_score > blue_score:
        return 1.0
    if blue_score > red_score:
        return 0.0
    return 0.5


def _extract_bonus_rps(
    season: Year, bd_color: Optional[Mapping[str, Any]]
) -> Dict[BonusRPKey, int]:
    """Extract canonical {'rp_1': 0|1, ...} bonus RP flags via TBA GameSpecifics.

    Keys whose breakdown field is None or absent are omitted.
    """
    if season < 2016 or not bd_color:
        return {}
    fields = game_for_season(season).ranking_bonus_rp_breakdown_fields()
    out: Dict[BonusRPKey, int] = {}
    for key, field_name in zip(_BONUS_RP_KEYS, fields):
        val = bd_color.get(field_name)
        if val is not None:
            out[key] = int(bool(val))
    return out


def _extract_qual_rp(
    season: Year,
    is_qm: bool,
    bd_color: Optional[Mapping[str, Any]],
    won: bool,
    is_tie: bool,
    bonus_rps: Mapping[BonusRPKey, int],
) -> Optional[int]:
    if not is_qm or not bd_color:
        return None
    raw_rp = finite_num(bd_color.get("rp"))
    if raw_rp is not None:
        return int(raw_rp)
    tba_rp = finite_num(bd_color.get("tba_rpEarned"))
    if tba_rp is not None:
        return int(tba_rp)
    if bonus_rps:
        win_v, tie_v = rp_values(season)
        return win_v * int(won) + tie_v * int(is_tie) + sum(bonus_rps.values())
    return None


def _side_prediction(
    side: _SidePreMatch,
    score_gmm: ScoreGMM,
    is_qm: bool,
    win_prob: float,
    pt_tie: float,
    season: Year,
    rp_joint: CoherentRPJoint,
    emit_po_bonus: bool,
) -> AllianceMatchPrediction:
    pmf = side.pmf
    assert pmf is not None
    support = np.arange(len(pmf), dtype=float)
    score = float(pmf @ support)
    diff = support - score
    score_var = float(pmf @ (diff * diff))
    out: AllianceMatchPrediction = {
        "score": score,
        "score_var": score_var,
        "score_gmm": score_gmm,
    }
    if is_qm and side.rp_pmf is not None:
        win_v, tie_v = rp_values(season)
        win_rp_p = max(win_prob - 0.5 * pt_tie, 0.0)
        out["expected_rp"] = (
            win_v * win_rp_p + tie_v * pt_tie + sum(side.bonus.values())
        )
        out["median_rp"] = rp_joint.median(side.rp_pmf)
        out["win_rp_prob"] = win_rp_p
    if is_qm or emit_po_bonus:
        if "rp_1" in side.bonus:
            out["prob_rp_1"] = side.bonus["rp_1"]
        if "rp_2" in side.bonus:
            out["prob_rp_2"] = side.bonus["rp_2"]
        if "rp_3" in side.bonus:
            out["prob_rp_3"] = side.bonus["rp_3"]
    return out


def _alliance_comp(mu_slice: np.ndarray, rank_tau: float) -> Tuple[float, ...]:
    """Tie-symmetric carry/weak-partner alliance composition features from interleaved (s, u) means."""
    s_vals, u_vals = mu_slice[0::2], mu_slice[1::2]
    s_sum, u_sum = float(s_vals.sum()), float(u_vals.sum())
    if len(s_vals) != 3:
        return (s_sum, u_sum, 0.0, 0.0, 0.0, 0.0, 0.0)
    tot = s_vals + u_vals
    w_top, w_bot = smooth_rank_weights(tot, rank_tau)
    s1, s3 = float(w_top @ s_vals), float(w_bot @ s_vals)
    s2 = s_sum - s1 - s3
    s_bar, t_bar = s_sum / 3.0, float(tot.mean())
    return (
        s_sum,
        u_sum,
        s1 - s_bar,
        s3 - s_bar,
        max(s1, 0.0) * max(s2, 0.0),
        float(w_top @ tot) - t_bar,
        float(w_bot @ tot) - t_bar,
    )


def _soft_rank_residual(
    mu_slice: np.ndarray, top: float, bottom: float
) -> Tuple[float, float]:
    """How much the centered best/worst robot ratings change under a softer ranking."""
    if len(mu_slice) != 6:
        return 0.0, 0.0
    totals = mu_slice[0::2] + mu_slice[1::2]
    high, low = smooth_rank_weights(totals, _WIN_RANK_TAU)
    mean = float(totals.mean())
    return float(high @ totals) - mean - top, float(low @ totals) - mean - bottom


def _huber_ridge_pair(
    mat_a: np.ndarray,
    vec_b: np.ndarray,
    items: Sequence[Tuple[np.ndarray, float, float]],
    seen: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Apply simultaneous symmetric Huber-weighted ridge updates and solve for weights."""
    delta_a = np.zeros_like(mat_a)
    delta_b = np.zeros_like(vec_b)
    for feat, pred, target in items:
        if float(feat @ feat) <= 1e-8:
            continue
        err = abs(target - pred)
        weight = 1.0 if err <= 1.5 else (1.5 / err)
        delta_a += weight * np.outer(feat, feat)
        delta_b += weight * feat * target
        if seen is not None:
            seen |= np.abs(feat) > 1e-12
    mat_a += delta_a
    vec_b += delta_b
    return np.linalg.solve(mat_a, vec_b)


def _bonus_feat(side: _SidePreMatch, s_opp_sum: float) -> np.ndarray:
    """Build 9D bonus-model context vector for one alliance."""
    return np.array(
        (
            1.0,
            clamp(side.x_fg - side.u_raw, -4.0, 5.0),
            clamp(side.u_raw, -3.0, 3.0),
            clamp(s_opp_sum, -4.0, 5.0),
            clamp(10.0 * side.warm, -6.0, 6.0),
            clamp(side.s_top, -2.5, 2.5),
            clamp(side.s_bot, -2.5, 2.5),
            float(side.pf[11]),
            float(side.pf[10]),
        ),
        dtype=float,
    )


class BPRPredictor:
    """Pure-online, standalone Bayesian Power Rating FRC match predictor."""

    def __init__(
        self,
        prior: Optional[BPRPrior] = None,
        global_step: int = 40,
        cg_iters: int = 35,
    ) -> None:
        self.pr = prior if prior is not None else BPRPrior()
        self.global_step = global_step
        self.cg_iters = cg_iters
        self.reset()

    def _reset_season_stats(self) -> None:
        self._wf_mean = np.array([0.20, 0.10, 0.40, 0.20], dtype=float)
        self._wf_n = 20.0
        self._z_pop_mean = 0.0
        self._zu_pop_mean = 0.0
        self._z_pop_n = 12.0
        # Within-season 2D asymmetric-ridge physical level/slope saturation curve (decaying, reset each season).
        self._sat_A = _SAT_RIDGE.copy()
        self._sat_b = np.zeros(2, dtype=float)
        self._sat_w = np.zeros(2, dtype=float)
        self._seen_bkeys: List[BonusRPKey] = []

    def reset(self) -> None:
        pr = self.pr
        self.scale = SeasonScale(pr)
        self.health = RobotHealth(pr)
        self.graph = MarkovFactorGraph(
            pr, global_step=self.global_step, cg_iters=self.cg_iters
        )
        self.bt = BradleyTerryGraph(pr)
        self.disp = PhysicalDispersion(prior_k=pr.effect_prior_k, dim=6)
        self.margin_cdf = SymMarginCDF()
        # 13D zero-intercept antisymmetric exact-ADF logistic link: 8 base slots + QM dq_diff
        # + 2D PO bracket + 2D soft-rank residuals.
        self.win_link = OnlineBayesLink(
            13,
            [0.10, 0.10] + [0.08] * 6 + [0.02] + [0.08] * 4,
            q=3e-6,
            prior_mean=[1.0] + [0.0] * 12,
            exact_adf=True,
        )
        self.gmm = CleanCondGmm(kg=600.0, guard=400.0, sdscale=1.01, pool_decay=0.75)
        self.bonus = BonusModel(pr, use_synergy=True)
        self.fb_bonus = FallbackBonusModel()
        self.rp_joint = CoherentRPJoint(rho_prior=pr.copula_rho_prior)

        # Layer 3. The slopes and both trust weights carry across seasons; roles do not.
        self.readout: Optional[ScoreReadout] = None
        self.roles: Optional[RoleFilter] = None
        self.bonus_tilt = BonusTilt()

        # 14D physical match-level offset (simultaneous Huber ridge; decoupled is_finals + QM dq_own):
        # [wf_fast_ev0, wf_fast_ev1, wf_slow_ev0, wf_slow_ev1, is_po, is_finals,
        #  po_opp, po_fat, ev0_frac, s12, dead_h, rel_def, prev_z, dq_own].
        self._phys_A = pr.effect_prior_k * np.eye(14, dtype=float)
        self._phys_b = np.zeros(14, dtype=float)
        self._phys_w = np.zeros(14, dtype=float)
        self._phys_season_seen = np.zeros(14, dtype=bool)
        self._reset_season_stats()
        self.season: Optional[Year] = None
        self._season_closed = False

    def start_season(self, season: Year) -> None:
        if self.season is not None and not self._season_closed:
            self.end_season(self.season)
        self.season = season
        self._season_closed = False
        self.scale.reset_season(season, has_components=(season in SUPPORTED_SEASONS))
        self.health.reset_season()
        self.graph.reset_season(season)
        self.bt.reset_season(season)
        self.win_link.shrink_season(0.25, indices=(2, 3, 6, 7, 11, 12))
        self.disp.reset_season()
        self.bonus.reset_season(season)
        self.fb_bonus.reset_season()
        self.rp_joint.reset_season()
        self._reset_season_stats()
        self._start_role_season(season)
        # Cap cross-season precision via congruent scaling across coordinates active in the finished
        # season so dormant features never erode geometrically across inactive seasons, while
        # enforcing a minimum SPD ridge floor on every coordinate.
        if np.any(self._phys_season_seen):
            idx = np.flatnonzero(self._phys_season_seen)
            tr_seen = float(np.trace(self._phys_A[np.ix_(idx, idx)]))
            if tr_seen > 1500.0:
                sc = 1500.0 / tr_seen
                w_old = self._phys_w.copy()
                s_vec = np.ones(len(w_old), dtype=float)
                s_vec[idx] = math.sqrt(sc)
                self._phys_A = (s_vec[:, None] * self._phys_A) * s_vec[None, :]
                self._phys_A = 0.5 * (self._phys_A + self._phys_A.T)
                self._phys_b = self._phys_A @ w_old
                diag_min = 0.1 * self.pr.effect_prior_k
                pad = np.maximum(diag_min - np.diag(self._phys_A), 0.0)
                if np.any(pad > 0.0):
                    self._phys_A[np.diag_indices_from(self._phys_A)] += pad
                self._phys_w = np.linalg.solve(self._phys_A, self._phys_b)
        self._phys_season_seen[:] = False

    def _start_role_season(self, season: Year) -> None:
        if season not in TASKS:
            self.roles = None
            self.bonus_tilt.start_season(())
            return
        if self.readout is None:
            self.readout = ScoreReadout(DESIGN_DIM)
        else:
            self.readout.next_season()
        self.roles = RoleFilter(season)
        self.bonus_tilt.start_season(bonus_keys_for_season(season))

    def end_season(self, season: Year) -> None:
        if self._season_closed:
            return
        self._season_closed = True
        sig = self.scale.sigma()
        h = self.scale.hyper(self.graph.gamma())
        self.graph.end_season(
            season, self.scale.Ls, self.scale.Lu, self.scale.foul.mean, sig, h
        )
        self.bt.end_season(season)
        self.margin_cdf.roll_season()
        self.gmm.roll()

    # ---- read-only physical feature helpers
    def _warmup_feat(
        self, teams: Sequence[TeamKey], ek: EventKey, ev_type: EventType
    ) -> np.ndarray:
        tau = max(self.pr.warm_tau, 0.5)
        tau_slow = 4.0 * tau
        if ev_type == EventType.CMP_FINALS:
            # Continuous end-of-division warmup (m=12, returning slot 1); avoids +14.5 pt tau_slow cliff vs CMP_PO.
            return (
                np.array(
                    (0.0, math.exp(-12.0 / tau), 0.0, math.exp(-12.0 / tau_slow)),
                    dtype=float,
                )
                - self._wf_mean
            )
        acc = np.zeros(4, dtype=float)
        for team in sorted(teams):
            matches = self.health.within_event_count(team, ek)
            slot = 0 if self.health.n_prev_events(team, ek) == 0 else 1
            acc[slot] += math.exp(-matches / tau)
            acc[slot + 2] += math.exp(-matches / tau_slow)
        return acc * (1.0 / len(teams)) - self._wf_mean

    @staticmethod
    def _phys_feat(
        wf: np.ndarray,
        is_po: bool,
        is_finals: bool,
        x_opp_fg: float,
        po_n: float,
        ev0_frac: float,
        s12: float,
        dead_h: float,
        rel_def: float,
        prev_z: float,
        dq_own: float,
    ) -> np.ndarray:
        return np.array(
            (
                float(wf[0]),
                float(wf[1]),
                float(wf[2]),
                float(wf[3]),
                1.0 if is_po else 0.0,
                1.0 if is_finals else 0.0,
                clamp(x_opp_fg, 0.0, 4.0) if is_po else 0.0,
                (min(po_n, 6.0) / 6.0) if is_po else 0.0,
                ev0_frac,
                clamp(s12, 0.0, 3.0),
                clamp(dead_h, 0.0, 3.0),
                clamp(rel_def, -1.5, 1.5),
                clamp(prev_z, -2.5, 2.5),
                clamp(dq_own, -1.5, 4.0),
            ),
            dtype=float,
        )

    @staticmethod
    def _po_bonus_mix(
        season: Year, bp: Mapping[BonusRPKey, float], psi: float = 0.0
    ) -> Tuple[Tuple[int, float], ...]:
        shifts = _PO_BONUS_SHIFTS.get(season)
        if shifts is None:
            return ((0, 1.0),)
        s1, s2 = shifts
        p1 = clamp(bp.get("rp_1", 0.0), 0.0, 1.0)
        p2 = clamp(bp.get("rp_2", 0.0), 0.0, 1.0)
        if abs(psi) > 1e-9 and 0.0 < p1 < 1.0 and 0.0 < p2 < 1.0:
            a1 = ndtri(clamp(p1, 1e-6, 1.0 - 1e-6))
            a2 = ndtri(clamp(p2, 1e-6, 1.0 - 1e-6))
            p11 = clamp(
                _bivar_orthant(a1, a2, psi),
                max(p1 + p2 - 1.0, 0.0),
                min(p1, p2),
            )
        else:
            p11 = p1 * p2
        p10, p01 = max(p1 - p11, 0.0), max(p2 - p11, 0.0)
        return (
            (0, max(1.0 - p11 - p10 - p01, 0.0)),
            (s1, p10),
            (s2, p01),
            (s1 + s2, p11),
        )

    @staticmethod
    def _shift_mix(arr: np.ndarray, mix: Tuple[Tuple[int, float], ...]) -> np.ndarray:
        out = np.zeros(len(arr) + max(sh for sh, _ in mix), dtype=float)
        for sh, wt in mix:
            if wt > 0.0:
                out[sh : sh + len(arr)] += wt * arr
        return out

    def _active_bkeys(self, season: Year) -> Tuple[BonusRPKey, ...]:
        """Known bonus keys for supported seasons, or dynamically discovered keys on 2027+ seasons."""
        if season < 2016:
            return ()
        if season in SUPPORTED_BONUS_SEASONS:
            return bonus_keys_for_season(season)
        return tuple(self._seen_bkeys)

    def _build_score_pmf(
        self, m_sc: float, sd_sc: float, x_sc: float, is_qm_gmm: bool
    ) -> np.ndarray:
        sd_c = max(sd_sc, 1.0)
        top = int(clamp(math.ceil(max(m_sc, 0.0) + 6.5 * sd_c) + 16, 64, 4000))
        z = (np.arange(top + 2, dtype=float) - 0.5 - m_sc) / sd_c
        cdf = self.gmm.cdf(z, x_sc, is_qm_gmm, self.scale.n)
        cdf[0], cdf[-1] = 0.0, 1.0
        pe = np.maximum(cdf[1:] - cdf[:-1], 0.0)
        s_pe = float(pe.sum())
        if s_pe <= 0.0:
            pe = np.zeros(top + 1, dtype=float)
            pe[int(clamp(round(max(m_sc, 0.0)), 0, top))] = 1.0
            return pe
        return pe / s_pe

    def _build_score_gmm(
        self,
        side: _SidePreMatch,
        is_qm: bool,
        mix: Tuple[Tuple[int, float], ...],
        refit: bool,
    ) -> ScoreGMM:
        """Build the mixture behind the native PMF; `refit` moves it to the issued PMF."""
        sd_c = max(side.sd, 1.0)
        w_z, mu_z, sd_z = self.gmm.components(side.x_clean, is_qm, self.scale.n)
        base_means = side.mu_clean + sd_c * mu_z
        base_stds = sd_c * sd_z

        weights_parts: List[np.ndarray] = []
        means_parts: List[np.ndarray] = []
        stds_parts: List[np.ndarray] = []
        for shift, wt in mix:
            if wt <= 1e-6:
                continue
            weights_parts.append(wt * w_z)
            means_parts.append(base_means + float(shift))
            stds_parts.append(base_stds)

        weights_arr = np.concatenate(weights_parts)
        means_arr = np.concatenate(means_parts)
        stds_arr = np.concatenate(stds_parts)
        if refit and side.pmf is not None:
            weights_arr, means_arr, stds_arr = refit_gmm(
                weights_arr, means_arr, stds_arr, side.pmf
            )

        keep = weights_arr > 1e-6
        weights_arr = weights_arr[keep]
        means_arr = means_arr[keep]
        stds_arr = stds_arr[keep]
        weights_arr = weights_arr / float(weights_arr.sum())

        order = np.argsort(means_arr, kind="stable")
        weights_arr = weights_arr[order]
        means_arr = means_arr[order]
        stds_arr = stds_arr[order]

        w_list = [round(float(v), 6) for v in weights_arr]
        max_i = max(range(len(w_list)), key=lambda i: w_list[i])
        w_list[max_i] = round(w_list[max_i] + (1.0 - sum(w_list)), 6)
        return ScoreGMM(
            weights=w_list,
            means=[round(float(v), 2) for v in means_arr],
            stds=[round(float(v), 2) for v in stds_arr],
        )

    def _side_prematch(
        self,
        ctx: _MatchContext,
        teams: Sequence[TeamKey],
        opp: Sequence[TeamKey],
        r_al_base: float,
        r_al_raw: float,
        w_j: np.ndarray,
        mu_slice: np.ndarray,
        x_fg: float,
        x_opp_fg: float,
        syn: float,
        po_n: float,
    ) -> _SidePreMatch:
        n_teams = len(teams)
        wf = self._warmup_feat(teams, ctx.ek, ctx.ev_type)
        ev0 = (
            sum(self.health.n_prev_events(t, ctx.ek) == 0 for t in teams) / n_teams
        ) - 0.5
        s_sum, u_raw, s_top, s_bot, s12, t_top, t_bot = _alliance_comp(
            mu_slice, self.pr.rank_tau
        )
        rel, dead, vol = self.health.alliance_health(
            teams, ctx.ek, ctx.cur_time, ctx.is_qm
        )
        prev_z = self.health.alliance_prev_z(teams, ctx.ek)
        dq_own = self.health.alliance_dq(teams, ctx.is_qm)
        pf = self._phys_feat(
            wf,
            not ctx.is_qm,
            ctx.is_finals,
            x_opp_fg,
            po_n,
            ev0,
            s12,
            dead,
            rel,
            prev_z,
            dq_own,
        )
        pw = self._phys_w
        phys, warm = float(pw @ pf), float(pw[:4] @ wf)
        # Margin excludes saturation, playoff damping, foul transfer, and dq (carried directly in win_link).
        pm = float(
            warm + pw[8] * ev0 + pw[10] * pf[10] + pw[11] * pf[11] + pw[12] * pf[12]
        )
        x_base = x_fg + phys + syn
        satf = np.array((1.0, clamp(x_base, -3.5, 4.5)), dtype=float)
        sat = float(self._sat_w @ satf)
        x_clean = x_base + sat
        lvl = self.scale.level_parts(n_teams)
        foul_pts = self.health.foul_adj(opp, self.scale.comp)
        mu_clean = lvl + ctx.sig * x_clean + foul_pts
        v_ep = max(float(w_j @ ctx.cov_j @ w_j), 0.0)
        ed = max(r_al_base - r_al_raw, 0.0)
        v_ep_pmf = v_ep + ed
        vf = np.array(
            (
                1.0,
                clamp(x_clean, -3.0, 4.0),
                0.0 if ctx.is_qm else 1.0,
                clamp(vol, -1.5, 2.0),
                float(pf[10]),
                clamp(float(wf[0] + wf[1]), -1.0, 1.5),
            ),
            dtype=float,
        )
        va = r_al_raw * self.disp.mult(vf)
        sd = ctx.sig * math.sqrt(max(v_ep_pmf + va, 1e-6))
        sd_raw = ctx.sig * math.sqrt(max(v_ep_pmf + r_al_raw, 1e-4))
        po_seed, po_ub = (
            (0.0, 0.0) if ctx.is_qm else self.health.alliance_po_bracket(teams, ctx.ek)
        )
        return _SidePreMatch(
            x_fg=x_fg,
            s_sum=s_sum,
            u_raw=u_raw,
            s_top=s_top,
            s_bot=s_bot,
            t_top=t_top,
            t_bot=t_bot,
            vol=vol,
            syn=syn,
            wf=wf,
            pf=pf,
            phys=phys,
            warm=warm,
            pm=pm,
            satf=satf,
            sat=sat,
            x_clean=x_clean,
            lvl=lvl,
            foul_pts=foul_pts,
            mu_clean=mu_clean,
            mu_tot=mu_clean,
            dq_own=dq_own,
            po_seed=po_seed,
            po_ub=po_ub,
            v_ep=v_ep,
            ed=ed,
            v_ep_pmf=v_ep_pmf,
            r_al_raw=r_al_raw,
            vf=vf,
            va=va,
            sd=sd,
            sd_raw=sd_raw,
        )

    def _populate_bonuses(
        self,
        ctx: _MatchContext,
        bkeys: Tuple[BonusRPKey, ...],
        nested_pairs: Tuple[Tuple[BonusRPKey, BonusRPKey], ...],
        red: Sequence[TeamKey],
        blue: Sequence[TeamKey],
        red_s: _SidePreMatch,
        blue_s: _SidePreMatch,
        mu_t: np.ndarray,
        h: HyperParams,
    ) -> Tuple[
        Optional[Tuple[BonusDict, BonusDict]],
        Dict[TeamKey, float],
        Dict[TeamKey, float],
    ]:
        teams_all = (*red, *blue)
        sd_s, sd_u = math.sqrt(max(h.ts2, 1e-4)), math.sqrt(max(h.tu2, 1e-4))
        z_map = {
            t: float(mu_t[2 * i]) / sd_s - self._z_pop_mean
            for i, t in enumerate(teams_all)
        }
        zu_map = {
            t: float(mu_t[2 * i + 1]) / sd_u - self._zu_pop_mean
            for i, t in enumerate(teams_all)
        }
        hi_tier = 1.0 if ctx.tier != "reg" else 0.0
        for side in (red_s, blue_s):
            side.fb_x = np.array(
                (1.0, clamp(side.x_clean, -3.5, 4.5), hi_tier), dtype=float
            )
        pre_rule: Optional[Tuple[BonusDict, BonusDict]] = None
        raw_maps: Tuple[BonusDict, BonusDict] = ({}, {})
        if self.bonus.supported():
            red_bf = _bonus_feat(red_s, blue_s.s_sum)
            blue_bf = _bonus_feat(blue_s, red_s.s_sum)
            red_s.bf = red_bf
            blue_s.bf = blue_bf
            res = [
                self.bonus.probs_with_rule(
                    bkeys,
                    ctx.tier,
                    tms,
                    opp,
                    own_bf,
                    other_bf,
                    z_map,
                    zu_map,
                    ctx.ek,
                    is_qm=ctx.is_qm,
                    days_map=ctx.days_map,
                )
                for tms, opp, own_bf, other_bf in (
                    (red, blue, red_bf, blue_bf),
                    (blue, red, blue_bf, red_bf),
                )
            ]
            raw_maps = (res[0][0], res[1][0])
            pre_rule = (res[0][1], res[1][1])
        for side, raw_map in zip((red_s, blue_s), raw_maps):
            assert side.fb_x is not None
            for key in bkeys:
                val = raw_map.get(key)
                side.bonus[key] = (
                    val if val is not None else self.fb_bonus.prob(key, side.fb_x)
                )
            # Enforce nested bonus monotonicity (e.g. 2026 P(rp_2) <= P(rp_1)) after fallback merge.
            for outer, inner in nested_pairs:
                if (
                    outer in side.bonus
                    and inner in side.bonus
                    and side.bonus[inner] > side.bonus[outer]
                ):
                    side.bonus[inner] = side.bonus[outer]
        return pre_rule, z_map, zu_map

    def _prematch(
        self,
        ek: EventKey,
        red: Sequence[TeamKey],
        blue: Sequence[TeamKey],
        comp_level: CompLevel,
        cur_time: Optional[int],
        ev_type: EventType,
        season: Year,
        need_pmf: bool = True,
        need_bonus: bool = True,
    ) -> _PreMatchState:
        is_qm, is_finals, is_offseason = (
            comp_level == CompLevel.QM,
            comp_level == CompLevel.F,
            ev_type == EventType.OFFSEASON,
        )
        nr, nb = len(red), len(blue)
        teams_all = (*red, *blue)
        sig = self.scale.sigma()
        gam = self.graph.gamma()
        gam_row = gam if is_qm else self.graph.gamma(is_qm=False)
        h = self.scale.hyper(gam)
        rho_opp = self.scale.noise_corr()
        days_map = {
            t: self.health.days_since_last(t, ek, cur_time, ev_type) for t in teams_all
        }
        mu_j, cov_j = self.graph.view_joint(
            ek, teams_all, days_map, h, is_offseason=is_offseason
        )
        mu_t = mu_j[1:]
        wr_t, wb_t, c_r, c_b = self.graph.alliance_rows(
            mu_t, nr, nb, gam_row, has_u=(h.tu2 > 0.0)
        )
        wr_j, wb_j = np.concatenate(([1.0], wr_t)), np.concatenate(([1.0], wb_t))
        xr_fg, xb_fg = float(wr_j @ mu_j) - c_r, float(wb_j @ mu_j) - c_b

        def _r_al(count: int, rs_val: float, ru_val: float) -> float:
            return max(
                ((rs_val + count * ru_val + h.rf) if self.scale.comp else rs_val),
                1e-4,
            )

        r_base_r, r_base_b = _r_al(nr, h.rs, h.ru), _r_al(nb, h.rs, h.ru)
        r_raw_r, r_raw_b = _r_al(nr, h.rs_raw, h.ru_raw), _r_al(nb, h.rs_raw, h.ru_raw)
        syn_r, syn_b, po_nr, po_nb = self.graph.po_synergy(
            red, blue, is_qm, 0.5 * (r_base_r + r_base_b)
        )
        tier = tier_of(ek, ev_type)
        ctx = _MatchContext(
            ek=ek,
            cur_time=cur_time,
            ev_type=ev_type,
            is_qm=is_qm,
            is_finals=is_finals,
            sig=sig,
            cov_j=cov_j,
            days_map=days_map,
            tier=tier,
        )
        red_s = self._side_prematch(
            ctx,
            red,
            blue,
            r_base_r,
            r_raw_r,
            wr_j,
            mu_t[: 2 * nr],
            xr_fg,
            xb_fg,
            syn_r,
            po_nr,
        )
        blue_s = self._side_prematch(
            ctx,
            blue,
            red,
            r_base_b,
            r_raw_b,
            wb_j,
            mu_t[2 * nr :],
            xb_fg,
            xr_fg,
            syn_b,
            po_nb,
        )

        d_row = wr_j - wb_j
        v_ep_d = max(float(d_row @ cov_j @ d_row), 0.0)
        rho_mc = clamp(rho_opp, -0.95, 0.95)
        va_r_m, va_b_m = red_s.va, blue_s.va
        if not is_qm:
            vf_r_m, vf_b_m = red_s.vf.copy(), blue_s.vf.copy()
            vf_r_m[2] = vf_b_m[2] = 0.0
            va_r_m = red_s.r_al_raw * self.disp.mult(vf_r_m)
            va_b_m = blue_s.r_al_raw * self.disp.mult(vf_b_m)
        v_al_d = max(va_r_m + va_b_m - 2.0 * rho_mc * math.sqrt(va_r_m * va_b_m), 1e-6)
        v_d = max(v_ep_d + v_al_d + (1.0 - rho_mc) * (red_s.ed + blue_s.ed), 1e-4)

        need_po_bon = (not is_qm) and (season in _PO_BONUS_SHIFTS)
        bkeys = (
            self._active_bkeys(season)
            if ((is_qm and need_bonus) or need_po_bon)
            else ()
        )
        nested_pairs = nested_pairs_for_season(season)
        pre_rule = z_map = zu_map = None
        if bkeys:
            pre_rule, z_map, zu_map = self._populate_bonuses(
                ctx, bkeys, nested_pairs, red, blue, red_s, blue_s, mu_t, h
            )

        dm_lvl = (red_s.lvl - blue_s.lvl) / sig
        dm_clean = (
            (red_s.x_fg - blue_s.x_fg)
            + (red_s.syn - blue_s.syn)
            + (red_s.pm - blue_s.pm)
            + dm_lvl
        )
        inv_sd_d = 1.0 / math.sqrt(v_d)
        mix_r: Tuple[Tuple[int, float], ...] = ((0, 1.0),)
        mix_b: Tuple[Tuple[int, float], ...] = ((0, 1.0),)
        if need_po_bon:
            po_corr = self.rp_joint.marginal_pair_corr("rp_1", "rp_2")
            mix_r = self._po_bonus_mix(season, red_s.bonus, psi=po_corr)
            mix_b = self._po_bonus_mix(season, blue_s.bonus, psi=po_corr)
            red_s.mu_tot = red_s.mu_clean + sum(sh * wt for sh, wt in mix_r)
            blue_s.mu_tot = blue_s.mu_clean + sum(sh * wt for sh, wt in mix_b)
            p_raw = sum(
                (wr_m * wb_m)
                * self.margin_cdf.prob((dm_clean + (dr - db) / sig) * inv_sd_d)
                for dr, wr_m in mix_r
                if wr_m > 0.0
                for db, wb_m in mix_b
                if wb_m > 0.0
            )
            p_score = clamp(p_raw, 1e-6, 1.0 - 1e-6)
        else:
            p_score = self.margin_cdf.prob(dm_clean * inv_sd_d)

        po_f = 0.0 if is_qm else 1.0
        w_bt_r, w_bt_b = self.bt.side_sums(
            ek, red, blue, days_map, is_offseason=is_offseason
        )
        tb_diff = red_s.t_bot - blue_s.t_bot
        # A second temperature separates close substitutes from a clear first or last robot.
        hi_r, lo_r = _soft_rank_residual(mu_t[: 2 * nr], red_s.t_top, red_s.t_bot)
        hi_b, lo_b = _soft_rank_residual(mu_t[2 * nr :], blue_s.t_top, blue_s.t_bot)
        x_win = np.array(
            (
                _logit(p_score),
                w_bt_r - w_bt_b,
                red_s.t_top - blue_s.t_top,
                tb_diff,
                red_s.vol - blue_s.vol,
                5.0 * (red_s.v_ep - blue_s.v_ep),
                po_f * tb_diff,
                po_f * (red_s.u_raw - blue_s.u_raw),
                clamp(red_s.dq_own - blue_s.dq_own, -4.0, 4.0),
                po_f * (red_s.po_seed - blue_s.po_seed),
                po_f * (0.5 * (red_s.po_ub - blue_s.po_ub)),
                hi_r - hi_b,
                lo_r - lo_b,
            ),
            dtype=float,
        )
        p_win = clamp(self.win_link.prob(x_win), 1e-6, 1.0 - 1e-6)

        if need_pmf:
            for side, mix in ((red_s, mix_r), (blue_s, mix_b)):
                if need_po_bon:
                    side.pmf = self._shift_mix(
                        self._build_score_pmf(
                            side.mu_clean, side.sd, side.x_clean, False
                        ),
                        mix,
                    )
                else:
                    side.pmf = self._build_score_pmf(
                        side.mu_tot, side.sd, side.x_clean, is_qm
                    )

        pt_tie = (
            self.rp_joint.tie_prob(p_win, red_s.pmf, blue_s.pmf, rho_opp)
            if is_qm and need_pmf
            else 0.0
        )

        return _PreMatchState(
            p_win=p_win,
            x_win=x_win,
            dm_clean=dm_clean,
            v_d=v_d,
            sig=sig,
            h=h,
            rho_opp=rho_opp,
            days_map=days_map,
            v_ep_d=v_ep_d,
            tier=tier,
            bkeys=bkeys,
            pre_rule=pre_rule,
            z_map=z_map,
            zu_map=zu_map,
            pt_tie=pt_tie,
            nested_pairs=nested_pairs,
            need_po_bon=need_po_bon,
            mix_r=mix_r,
            mix_b=mix_b,
            red=red_s,
            blue=blue_s,
        )

    # ---- Layer 3: robot roles, joint score law, and bonus correction
    def _joint_eligible(
        self, red: Sequence[TeamKey], blue: Sequence[TeamKey], ev_type: EventType
    ) -> bool:
        """Official 3v3 matches of a season with a measured scoring partition."""
        return (
            self.roles is not None
            and ev_type not in (EventType.OFFSEASON, EventType.PRESEASON)
            and len(red) == len(blue) == 3
            and len({*red, *blue}) == 6
        )

    def _joint_forecast(
        self,
        ek: EventKey,
        red: Sequence[TeamKey],
        blue: Sequence[TeamKey],
        is_qm: bool,
        pre: _PreMatchState,
    ) -> Optional[_JointForecast]:
        """Read-only joint score law and bonus correction on top of the native forecast.

        Returns None, leaving the native forecast in place, only if the two score PMFs are
        too far apart for any joint law to match the native win probability.
        """
        if not math.isfinite(pre.p_win):
            raise ValueError(f"Non-finite win probability at event {ek}")
        red_s, blue_s = pre.red, pre.blue
        assert (
            self.roles is not None
            and self.readout is not None
            and red_s.pmf is not None
            and blue_s.pmf is not None
        )
        grid = ScoreGrid(red_s.pmf, blue_s.pmf)
        view = self.roles.view(
            ek,
            red,
            blue,
            RatingContext(
                p_win=pre.p_win,
                top=np.array((red_s.t_top, blue_s.t_top)),
                bottom=np.array((red_s.t_bot, blue_s.t_bot)),
                strength=np.array((red_s.x_fg, blue_s.x_fg)),
            ),
        )
        law = self.readout.forecast(
            grid, pre.p_win, view.design if view is not None else None
        )
        if law is None:
            return None
        proposal = (
            self.bonus_tilt.propose(red_s.bonus, blue_s.bonus, view.means, law)
            if is_qm and view is not None
            else None
        )
        return _JointForecast(grid=grid, law=law, roles=view, bonus=proposal)

    def _observe_joint(
        self,
        pre: _PreMatchState,
        ek: EventKey,
        season: Year,
        red: Sequence[TeamKey],
        blue: Sequence[TeamKey],
        is_qm: bool,
        y_win: float,
        scores: Tuple[int, int],
        evidence: Tuple[ScoreEvidence, ScoreEvidence],
        breakdowns: Tuple[Optional[Mapping[str, Any]], Optional[Mapping[str, Any]]],
        flags: Tuple[Mapping[BonusRPKey, int], Mapping[BonusRPKey, int]],
    ) -> None:
        """Learn from the official result, scored against the forecast `pre` implies."""
        joint = self._joint_forecast(ek, red, blue, is_qm, pre)
        if joint is None:
            return
        assert self.roles is not None and self.readout is not None
        if joint.bonus is not None:
            self.bonus_tilt.observe(joint.bonus, *flags)
        design = joint.roles.design if joint.roles is not None else None
        self.readout.update(joint.grid, joint.law, design, *scores, y_win)
        measured = (
            alliance_credits(season, teams, side_evidence, bd)
            for teams, side_evidence, bd in zip((red, blue), evidence, breakdowns)
        )
        self.roles.observe(
            ek,
            red,
            blue,
            [credits for credits in measured if credits is not None],
            joint.grid.surprises(*scores),
            joint.roles,
            is_qm,
        )

    def _forecast(
        self,
        ek: EventKey,
        red: Sequence[TeamKey],
        blue: Sequence[TeamKey],
        comp_level: CompLevel,
        cur_time: Optional[int],
        ev_type: EventType,
        season: Year,
    ) -> Tuple[_PreMatchState, bool]:
        """Return the forecast to publish and whether Layer 3 replaced the native one."""
        pre = self._prematch(ek, red, blue, comp_level, cur_time, ev_type, season)
        is_qm = comp_level == CompLevel.QM
        joint = (
            self._joint_forecast(ek, red, blue, is_qm, pre)
            if self._joint_eligible(red, blue, ev_type)
            else None
        )
        if joint is not None:
            pre.p_win, pre.pt_tie = joint.law.win, joint.law.draw
            pre.red.pmf, pre.blue.pmf = joint.law.red, joint.law.blue
            if joint.bonus is not None:
                pre.red.bonus, pre.blue.bonus = self.bonus_tilt.issue(
                    joint.bonus, pre.nested_pairs
                )
        if is_qm:
            self._set_rp_pmfs(pre, season)
        return pre, joint is not None

    def _set_rp_pmfs(self, pre: _PreMatchState, season: Year) -> None:
        """Build both ranking-point PMFs from the win, tie, and bonus marginals in `pre`."""
        win_v, tie_v = rp_values(season)
        for side, p_side in ((pre.red, pre.p_win), (pre.blue, 1.0 - pre.p_win)):
            side.rp_pmf = self.rp_joint.pmf(
                p_side,
                side.bonus,
                win_v,
                tie_v,
                pre.nested_pairs,
                pt_override=pre.pt_tie,
            )

    def predict_match(self, event: Event, match: Match) -> MatchPrediction:
        """Strictly read-only pre-match prediction directly from TBA Event & Match."""
        ek = event.key_name
        season = event.year
        if self.season != season:
            raise ValueError(
                f"BPRPredictor season {self.season} does not match event year {season}; "
                f"call start_season({season}) first"
            )
        ev_type = EventType(event.event_type_enum)
        comp_level = match.comp_level
        alliances = match.alliances
        red = tuple(alliances[AllianceColor.RED]["teams"])
        blue = tuple(alliances[AllianceColor.BLUE]["teams"])
        if not red or not blue:
            raise ValueError(
                f"Match {match.key_name} is missing red or blue alliance teams"
            )
        # Unplayed matches lack actual_time, so fall back to scheduled time for hazard decay.
        cur_time = dt_to_epoch(match.actual_time or match.time)
        pre, tilted = self._forecast(
            ek, red, blue, comp_level, cur_time, ev_type, season
        )

        p_win = pre.p_win
        if not math.isfinite(p_win):
            raise ValueError(f"Non-finite win probability for match {match.key_name}")
        if p_win >= 0.5:
            winning_alliance = AllianceColor.RED
            prob = p_win
        else:
            winning_alliance = AllianceColor.BLUE
            prob = 1.0 - p_win

        is_qm = comp_level == CompLevel.QM
        red_gmm = self._build_score_gmm(pre.red, is_qm, pre.mix_r, tilted)
        blue_gmm = self._build_score_gmm(pre.blue, is_qm, pre.mix_b, tilted)
        return MatchPrediction(
            winning_alliance=winning_alliance,
            prob=prob,
            tie_prob=pre.pt_tie,
            red=_side_prediction(
                pre.red,
                red_gmm,
                is_qm,
                p_win,
                pre.pt_tie,
                season,
                self.rp_joint,
                pre.need_po_bon,
            ),
            blue=_side_prediction(
                pre.blue,
                blue_gmm,
                is_qm,
                1.0 - p_win,
                pre.pt_tie,
                season,
                self.rp_joint,
                pre.need_po_bon,
            ),
        )

    def _update_offseason(
        self,
        ek: EventKey,
        red: Sequence[TeamKey],
        blue: Sequence[TeamKey],
        is_qm: bool,
        cur_time: Optional[int],
        y_win: float,
        rsc_clean: Optional[float],
        bsc_clean: Optional[float],
        rp_r: Optional[Sequence[float]],
        rp_b: Optional[Sequence[float]],
        fp_r: Optional[float],
        fp_b: Optional[float],
    ) -> None:
        if not self.scale._snapped and self.scale.n == 0:
            self.scale.snap_initial(
                rsc_clean, bsc_clean, rp_r, rp_b, fp_r, fp_b, is_offseason=True
            )
        sig = self.scale.sigma()
        h = self.scale.hyper(self.graph.gamma())
        days_map = {
            t: self.health.days_since_last(t, ek, cur_time, EventType.OFFSEASON)
            for t in (*red, *blue)
        }
        self.graph.update_match(
            ek,
            red,
            blue,
            rsc_clean,
            bsc_clean,
            rp_r,
            rp_b,
            fp_r,
            fp_b,
            days_map,
            h,
            sig,
            self.scale.Ls,
            self.scale.Lu,
            self.scale.foul.mean,
            self.scale.comp,
            is_qm,
            is_offseason=True,
            rho_opp=(self.scale.noise_corr() if is_qm else 0.0),
        )
        self.bt.update(ek, red, blue, y_win, days_map, is_offseason=True)
        self.health.update(
            ek,
            red,
            blue,
            rp_r,
            rp_b,
            fp_r,
            fp_b,
            self.scale.foul.mean,
            0.0,
            0.0,
            cur_time,
            is_offseason=True,
        )

    def _update_offsets(
        self,
        pre: _PreMatchState,
        red: Sequence[TeamKey],
        blue: Sequence[TeamKey],
        rsc_clean: float,
        bsc_clean: float,
        sig: float,
        is_qm: bool,
    ) -> None:
        red_s, blue_s = pre.red, pre.blue
        y_res_r = (rsc_clean - red_s.lvl - red_s.foul_pts) / sig - red_s.x_fg
        y_res_b = (bsc_clean - blue_s.lvl - blue_s.foul_pts) / sig - blue_s.x_fg
        if is_qm:
            self._wf_n += 1.0
            self._wf_mean += (1.0 / self._wf_n) * (0.5 * (red_s.wf + blue_s.wf))
        self._sat_A = _SAT_DECAY * self._sat_A + (1.0 - _SAT_DECAY) * _SAT_RIDGE
        self._sat_b = _SAT_DECAY * self._sat_b
        self._phys_w = _huber_ridge_pair(
            self._phys_A,
            self._phys_b,
            (
                (red_s.pf, red_s.phys, y_res_r - red_s.syn - red_s.sat),
                (blue_s.pf, blue_s.phys, y_res_b - blue_s.syn - blue_s.sat),
            ),
            seen=self._phys_season_seen,
        )
        self._sat_w = _huber_ridge_pair(
            self._sat_A,
            self._sat_b,
            (
                (red_s.satf, red_s.sat, y_res_r - red_s.phys - red_s.syn),
                (blue_s.satf, blue_s.sat, y_res_b - blue_s.phys - blue_s.syn),
            ),
        )
        if not is_qm:
            self.graph.update_po_synergy(
                red,
                blue,
                y_res_r - red_s.phys - red_s.sat,
                y_res_b - blue_s.phys - blue_s.sat,
            )

    def _update_bonuses(
        self,
        pre: _PreMatchState,
        red: Sequence[TeamKey],
        blue: Sequence[TeamKey],
        flags_r: Mapping[BonusRPKey, int],
        flags_b: Mapping[BonusRPKey, int],
        ek: EventKey,
        is_qm: bool,
        bd_r: Optional[Mapping[str, Any]],
        bd_b: Optional[Mapping[str, Any]],
        y_win: float,
    ) -> None:
        red_s, blue_s = pre.red, pre.blue
        if is_qm:
            r_out = 2 if y_win > 0.75 else (0 if y_win < 0.25 else 1)
            if flags_r or flags_b:
                self.rp_joint.update_bonus_pair(
                    pre.p_win,
                    r_out,
                    red_s.bonus,
                    flags_r,
                    blue_s.bonus,
                    flags_b,
                    red_s.pmf,
                    blue_s.pmf,
                    pre.rho_opp,
                    nested_pairs=pre.nested_pairs,
                    pt_override=pre.pt_tie,
                )
            self.rp_joint.update_tie(
                pre.p_win,
                is_tie=(r_out == 1),
                p_red=red_s.pmf,
                p_blue=blue_s.pmf,
                rho_opp=pre.rho_opp,
            )
        if self.bonus.supported() and bd_r is not None and bd_b is not None:
            assert (
                red_s.bf is not None
                and blue_s.bf is not None
                and pre.z_map is not None
                and pre.zu_map is not None
                and pre.pre_rule is not None
            )
            self.bonus.update(
                pre.tier,
                red,
                blue,
                bd_r,
                bd_b,
                flags_r,
                flags_b,
                red_s.bf,
                blue_s.bf,
                pre.z_map,
                pre.zu_map,
                pre.pre_rule,
                ek,
                is_qm=is_qm,
                days_map=pre.days_map,
            )
        if is_qm:
            assert red_s.fb_x is not None and blue_s.fb_x is not None
            for key in pre.bkeys:
                obs: List[Tuple[np.ndarray, float]] = [
                    (fb_x, float(fl[key]))
                    for fb_x, fl in ((red_s.fb_x, flags_r), (blue_s.fb_x, flags_b))
                    if key in fl
                ]
                if len(obs) == 2:
                    self.fb_bonus.update_pair(key, *obs[0], *obs[1])
                elif obs:
                    self.fb_bonus.update(key, *obs[0])

    def update(self, event: Event, match: Match) -> None:
        """Strictly causal post-match update directly from TBA Event & Match."""
        if not match.has_been_played:
            raise ValueError(
                f"Cannot update BPRPredictor with unplayed match {match.key_name}"
            )
        ek = event.key_name
        season = event.year
        ev_type = EventType(event.event_type_enum)
        comp_level = match.comp_level
        is_qm = comp_level == CompLevel.QM

        alliances = match.alliances
        red = tuple(alliances[AllianceColor.RED]["teams"])
        blue = tuple(alliances[AllianceColor.BLUE]["teams"])
        if not red or not blue:
            raise ValueError(
                f"Match {match.key_name} is missing red or blue alliance teams"
            )
        red_score = alliances[AllianceColor.RED]["score"]
        blue_score = alliances[AllianceColor.BLUE]["score"]
        red_dqs = tuple(alliances[AllianceColor.RED].get("dqs", ()))
        blue_dqs = tuple(alliances[AllianceColor.BLUE].get("dqs", ()))
        y_win = match_winner_to_y_win(match)

        if season != self.season:
            self.start_season(season)

        # The same start-time clock as predict_match(); post_result_time is never a start time.
        cur_time = dt_to_epoch(match.actual_time or match.time)
        bd = match.score_breakdown
        bd_r, bd_b = (
            (bd[AllianceColor.RED], bd[AllianceColor.BLUE])
            if bd is not None
            else (None, None)
        )
        ev_r = score_evidence(season, red_score, bd_r, len(red), is_qm)
        ev_b = score_evidence(season, blue_score, bd_b, len(blue), is_qm)
        rsc_clean, rp_r, fp_r = ev_r
        bsc_clean, rp_b, fp_b = ev_b
        flags_r = _extract_bonus_rps(season, bd_r)
        flags_b = _extract_bonus_rps(season, bd_b)

        # Layer 3 learns from the forecast as issued, so before Layers 1 and 2 learn anything.
        # On a season's first match, that also means before the scale snaps to the new game.
        observe_joint = functools.partial(
            self._observe_joint,
            ek=ek,
            season=season,
            red=red,
            blue=blue,
            is_qm=is_qm,
            y_win=y_win,
            scores=(red_score, blue_score),
            evidence=(ev_r, ev_b),
            breakdowns=(bd_r, bd_b),
            flags=(flags_r, flags_b),
        )
        joint_pending = self._joint_eligible(red, blue, ev_type)
        if joint_pending and self.scale.n == 0:
            observe_joint(
                self._prematch(ek, red, blue, comp_level, cur_time, ev_type, season)
            )
            joint_pending = False

        # Week-0 updates scale only; Match-1 skips 0-0 stubs; offseason stays isolated.
        if ev_type == EventType.PRESEASON:
            self.scale.update_totals(
                rsc_clean, bsc_clean, rp_r, rp_b, fp_r, fp_b, is_w0=True
            )
            return
        if (
            self.scale.n == 0
            and rsc_clean is not None
            and bsc_clean is not None
            and 0.5 * (rsc_clean + bsc_clean) < 1.0
        ):
            return
        if ev_type == EventType.OFFSEASON:
            self._update_offseason(
                ek,
                red,
                blue,
                is_qm,
                cur_time,
                y_win,
                rsc_clean,
                bsc_clean,
                rp_r,
                rp_b,
                fp_r,
                fp_b,
            )
            return
        if self.scale.n == 0:
            self.scale.check_initial_snap(rsc_clean, bsc_clean, rp_r, rp_b, fp_r, fp_b)

        red_rp = _extract_qual_rp(
            season, is_qm, bd_r, y_win > 0.75, y_win == 0.5, flags_r
        )
        blue_rp = _extract_qual_rp(
            season, is_qm, bd_b, y_win < 0.25, y_win == 0.5, flags_b
        )

        if is_qm and season >= 2016 and season not in SUPPORTED_BONUS_SEASONS:
            seen_obs = flags_r.keys() | flags_b.keys()
            if seen_obs:
                self._seen_bkeys = sorted(set(self._seen_bkeys) | seen_obs)

        n_ge_4 = self.scale.n >= 4
        need_pmf = joint_pending or (is_qm and bool(self._active_bkeys(season)))
        pre = self._prematch(
            ek,
            red,
            blue,
            comp_level,
            cur_time,
            ev_type,
            season,
            need_pmf=need_pmf,
        )
        if joint_pending:
            observe_joint(pre)
        red_s, blue_s = pre.red, pre.blue
        sig = pre.sig
        err_r_pts = rsc_clean - red_s.mu_clean if rsc_clean is not None else None
        err_b_pts = bsc_clean - blue_s.mu_clean if bsc_clean is not None else None
        sd_r_c, sd_b_c = max(red_s.sd, 1.0), max(blue_s.sd, 1.0)

        if n_ge_4:
            # Official outcomes remain valid labels, including a DQ or other adjustment.
            self.win_link.update(pre.x_win, y_win)
        if (
            n_ge_4
            and rsc_clean is not None
            and bsc_clean is not None
            and err_r_pts is not None
            and err_b_pts is not None
        ):
            if not pre.need_po_bon:
                self.margin_cdf.add(
                    ((rsc_clean - bsc_clean) / sig - pre.dm_clean) / math.sqrt(pre.v_d)
                )
            self.disp.update_pair(
                red_s.v_ep_pmf,
                red_s.r_al_raw,
                err_r_pts / sig,
                red_s.vf,
                blue_s.v_ep_pmf,
                blue_s.r_al_raw,
                err_b_pts / sig,
                blue_s.vf,
            )
            self.gmm.add_pair(
                err_r_pts / sd_r_c,
                red_s.x_clean,
                err_b_pts / sd_b_c,
                blue_s.x_clean,
                is_qm,
            )
            self._update_offsets(pre, red, blue, rsc_clean, bsc_clean, sig, is_qm)

        self.bt.update(ek, red, blue, y_win, pre.days_map, is_offseason=False)
        if pre.bkeys:
            self._update_bonuses(
                pre, red, blue, flags_r, flags_b, ek, is_qm, bd_r, bd_b, y_win
            )

        (
            es_pts,
            v_ep_s_pts2,
            s_diag_s_pts2,
            eu_pts,
            v_ep_u_pts2,
            s_diag_u_pts2,
        ) = self.graph.update_match(
            ek,
            red,
            blue,
            rsc_clean,
            bsc_clean,
            rp_r,
            rp_b,
            fp_r,
            fp_b,
            pre.days_map,
            pre.h,
            pre.sig,
            self.scale.Ls,
            self.scale.Lu,
            self.scale.foul.mean,
            self.scale.comp,
            is_qm,
            obs_offset_r=(red_s.warm if is_qm else 0.0),
            obs_offset_b=(blue_s.warm if is_qm else 0.0),
            is_offseason=False,
            rho_opp=(pre.rho_opp if is_qm else 0.0),
        )
        self.scale.record_noise(
            es_pts, v_ep_s_pts2, s_diag_s_pts2, eu_pts, v_ep_u_pts2, s_diag_u_pts2
        )
        self.scale.update_totals(
            rsc_clean,
            bsc_clean,
            rp_r,
            rp_b,
            fp_r,
            fp_b,
            es_pts=es_pts,
            eu_pts=eu_pts,
            is_w0=False,
        )
        if pre.z_map and pre.zu_map:
            keys_z = sorted(pre.z_map)
            self._z_pop_n += 1.0
            w_z = max(1.0 / self._z_pop_n, 0.005)
            self._z_pop_mean += w_z * float(np.mean([pre.z_map[t] for t in keys_z]))
            self._zu_pop_mean += w_z * float(np.mean([pre.zu_map[t] for t in keys_z]))

        if err_r_pts is not None and err_b_pts is not None:
            v_al_r, v_al_b = max(red_s.va, 1e-4), max(blue_s.va, 1e-4)
            denom = math.sqrt(
                max(red_s.v_ep_pmf + v_al_r, 1e-4) * max(blue_s.v_ep_pmf + v_al_b, 1e-4)
            )
            c_ep_rb = 0.5 * (red_s.v_ep + blue_s.v_ep - pre.v_ep_d)
            self.scale.record_corr(
                err_r_pts / sd_r_c,
                err_b_pts / sd_b_c,
                r_ep=c_ep_rb / denom,
                s_m=math.sqrt(v_al_r * v_al_b) / denom,
            )
        self.health.update(
            ek,
            red,
            blue,
            rp_r,
            rp_b,
            fp_r,
            fp_b,
            self.scale.foul.mean,
            err_r_pts / max(red_s.sd_raw, 1.0) if err_r_pts is not None else None,
            err_b_pts / max(blue_s.sd_raw, 1.0) if err_b_pts is not None else None,
            cur_time,
            is_offseason=False,
            red_dqs=red_dqs,
            blue_dqs=blue_dqs,
            is_qm=is_qm,
            y_win=y_win,
            red_rp=red_rp,
            blue_rp=blue_rp,
        )
