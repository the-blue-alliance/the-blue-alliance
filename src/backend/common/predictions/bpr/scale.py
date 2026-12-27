"""Scale-invariant season normalizer (`SeasonScale`) and physical robot health (`RobotHealth`)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, Optional, Sequence, Set, Tuple, TypeVar

from backend.common.consts.event_type import EventType
from backend.common.models.keys import EventKey, TeamKey, Year
from backend.common.predictions.bpr.priors import BPRPrior
from backend.common.predictions.bpr.rulebook import clamp

_K = TypeVar("_K")


@dataclass(frozen=True, slots=True)
class HyperParams:
    """Dimensionless variance decomposition (in sigma^2 units) for the factor graph."""

    ts2: float
    tu2: float
    rs: float
    ru: float
    rs_raw: float
    ru_raw: float
    rf: float
    kap: float


def _ewma_add(
    store: Dict[TeamKey, Tuple[float, float]],
    key: TeamKey,
    val: float,
    weight: float = 1.0,
    decay: float = 1.0,
) -> None:
    s, n = store.get(key, (0.0, 0.0))
    store[key] = (decay * s + val, decay * n + weight)


def _shrink(k_w: float, prior_v: float, total: float, count: float) -> float:
    return (k_w * prior_v + total) / (k_w + count)


def _record_latest(store: Dict[_K, int], key: _K, cur_time: int) -> None:
    prev = store.get(key)
    if prev is None or cur_time >= prev:
        store[key] = cur_time


def _noise_sum(
    errs: Sequence[float], v_ep: Sequence[float], s_diag: Sequence[float]
) -> float:
    return sum(
        min(ep * ep, 25.0 * max(sd, 1.0)) - ve for ep, ve, sd in zip(errs, v_ep, s_diag)
    )


def _level_step(
    pts: Sequence[float], count: int, prior_n: float, sig_cap: float
) -> float:
    w = max(1.0 / (count + prior_n), 1.0 / 3000.0)
    return w * sum(clamp(ep, -sig_cap, sig_cap) for ep in pts)


class CenteredRun:
    """Online mean and exact centered Welford variance."""

    __slots__ = ("mean", "data_mean", "m2", "n")

    def __init__(self, mean: float = 0.0) -> None:
        self.mean = mean
        self.data_mean = 0.0
        self.m2 = 0.0
        self.n = 0

    def add(self, x: float, prior_n: float = 5.0, min_w: float = 1.0 / 3000.0) -> None:
        self.n += 1
        w = max(1.0 / (self.n + prior_n), min_w)
        self.mean += w * (x - self.mean)
        d = x - self.data_mean
        self.data_mean += d / self.n
        self.m2 += d * (x - self.data_mean)

    def add_many(
        self, xs: Sequence[float], prior_n: float = 5.0, min_w: float = 1.0 / 3000.0
    ) -> None:
        """Exact permutation-invariant batch Welford variance and symmetric mean update."""
        m = len(xs)
        if m == 0:
            return
        if m == 1:
            self.add(xs[0], prior_n=prior_n, min_w=min_w)
            return
        mean_b = sum(xs) / m
        m2_b = sum((x - mean_b) ** 2 for x in xs)
        n_old = self.n
        n_new = n_old + m
        w_batch = max(m / (n_new + prior_n), 1.0 - (1.0 - min_w) ** m)
        self.mean += w_batch * (mean_b - self.mean)
        if n_old == 0:
            self.data_mean = mean_b
            self.m2 = m2_b
        else:
            delta = mean_b - self.data_mean
            self.data_mean += delta * (m / n_new)
            self.m2 += m2_b + delta * delta * (n_old * m / n_new)
        self.n = n_new

    def clamp_n(self, max_n: int) -> None:
        """Clamp effective sample count while preserving the exact Welford variance invariant."""
        if self.n > max_n:
            self.m2 = (
                self.m2 * ((max_n - 1) / (self.n - 1))
                if max_n > 1 and self.n > 1
                else 0.0
            )
            self.n = max_n

    @property
    def data_var(self) -> float:
        return (self.m2 / (self.n - 1)) if self.n > 1 else 0.0


def _observed_mean(red: Optional[float], blue: Optional[float]) -> float:
    """Mean of the alliance totals with trustworthy score evidence (0 when neither has any)."""
    if red is None or blue is None:
        return red if red is not None else (blue if blue is not None else 0.0)
    return 0.5 * (red + blue)


class SeasonScale:
    """Centered online season scale, team-deconfounded baselines, and unbiased variance decomposition."""

    def __init__(self, prior: BPRPrior) -> None:
        self.pr = prior
        self.prev_mean: Optional[float] = None
        self.prev_cv: float = 0.35
        self.season: Optional[Year] = None
        self.n: int = 0
        self.reset_season(None, has_components=False)

    def _clear_runs(self) -> None:
        self.tot = CenteredRun()
        self.sh = CenteredRun()
        self.foul = CenteredRun()
        self.rob = CenteredRun()

    def reset_season(self, season: Optional[Year], has_components: bool) -> None:
        if self.season is not None and self.n > 20:
            m = self.tot.data_mean
            sd = math.sqrt(max(self.tot.data_var, 1e-6))
            if m > 1.0:
                self.prev_mean = m
                self.prev_cv = clamp(sd / m, 0.15, 0.70)
        self.season = season
        self.comp = has_components
        m0 = self.prev_mean if self.prev_mean is not None else 40.0
        self.tot = CenteredRun(m0)
        self.sh = CenteredRun(0.80 * m0)
        self.rob = CenteredRun(0.05 * m0)
        self.foul = CenteredRun(0.05 * m0)
        self.Ls = 0.80 * m0 if self.comp else m0
        self.Lu = 0.05 * m0 if self.comp else 0.0
        self.n = 0
        self.nu = 0
        self.w0_n = 0
        self._snapped = False
        self._snapped_offseason = False
        # Unbiased unclamped pts^2 noise residual accumulators.
        self.rs_sum = 0.0
        self.rs_n = 0.0
        self.ru_sum = 0.0
        self.ru_n = 0.0
        # Online causal cross-alliance standardized residual correlation rho_opp.
        self.corr_xy = 0.0
        self.corr_xx = 0.0

    def mean_total(self) -> float:
        if not self._snapped and self.n == 0 and self.w0_n == 0:
            return self.prev_mean if self.prev_mean is not None else 40.0
        return self.tot.mean

    def level_parts(self, n_robots: int) -> float:
        if self.comp:
            return self.Ls + n_robots * self.Lu + self.foul.mean
        return self.Ls if (self._snapped or self.n > 0) else self.mean_total()

    def sigma(self) -> float:
        """Centered season alliance-score standard deviation."""
        if self.tot.n < 2:
            return max(self.prev_cv * max(self.mean_total(), 1.0), 1.0)
        prior_var = (self.prev_cv * max(self.tot.mean, 1.0)) ** 2
        v = _shrink(self.pr.scale_prior_n, prior_var, self.tot.m2, self.tot.n - 1)
        return math.sqrt(max(v, 1.0))

    def early_noise_mult(self) -> float:
        """Epistemic scale-uncertainty inflation during early-season matches."""
        n_eff = self.n + 0.5 * self.w0_n
        return 1.0 + self.pr.early_noise_c / (n_eff + self.pr.scale_prior_n)

    def noise_corr(self) -> float:
        """Online causal cross-alliance noise correlation rho_opp."""
        k = 0.20 * self.pr.hyper_n
        return clamp(_shrink(k, -0.05, self.corr_xy, self.corr_xx), -0.60, 0.45)

    def record_corr(
        self, zr: float, zb: float, r_ep: float = 0.0, s_m: float = 1.0
    ) -> None:
        """Gauss-Markov inverse-variance-weighted online aleatoric correlation update."""
        if self.n < 4:
            return
        cr, cb = clamp(zr, -3.5, 3.5), clamp(zb, -3.5, 3.5)
        sm, rep = clamp(s_m, 0.0, 1.0), clamp(r_ep, -0.99, 0.99)
        self.corr_xy = 0.999 * self.corr_xy + sm * (cr * cb - rep)
        self.corr_xx = 0.999 * self.corr_xx + sm * sm

    def record_noise(
        self,
        es_pts: Sequence[float],
        v_ep_s_pts2: Sequence[float],
        s_diag_s_pts2: Sequence[float],
        eu_pts: Sequence[float],
        v_ep_u_pts2: Sequence[float],
        s_diag_u_pts2: Sequence[float],
    ) -> None:
        """Accumulate unbiased pts^2 residual noise (guarded against 5-sigma total-SD outliers)."""
        if es_pts:
            self.rs_sum += _noise_sum(es_pts, v_ep_s_pts2, s_diag_s_pts2)
            self.rs_n += len(es_pts)
        if eu_pts:
            self.ru_sum += _noise_sum(eu_pts, v_ep_u_pts2, s_diag_u_pts2)
            self.ru_n += len(eu_pts)

    def hyper(self, gamma: float = 0.0) -> HyperParams:
        """Dimensionless variance decomposition (in sigma^2 units) for the factor graph."""
        pr = self.pr
        f, k, ev_v = pr.team_share, pr.hyper_n, pr.ev_effect_var
        em = self.early_noise_mult()
        denom_ts = 3.0 * (1.0 + gamma * gamma)
        sig2 = self.sigma() ** 2

        if not self.comp:
            rs_clean = clamp(
                _shrink(k, 1.0 - f, self.rs_sum / sig2, self.rs_n), 0.10, 0.92
            )
            ts2 = max((1.0 - rs_clean - ev_v) / denom_ts, 1e-4)
            tu2 = ru_clean = rf = kap = 0.0
        else:
            ku = 0.25 * k
            prior_sh, prior_rob, prior_foul = 0.70, 0.20 / 3.0, 0.10
            v_s = _shrink(k, prior_sh, self.sh.m2 / sig2, max(self.sh.n - 1, 0))
            v_u = _shrink(ku, prior_rob, self.rob.m2 / sig2, max(self.rob.n - 1, 0))
            v_f = _shrink(k, prior_foul, self.foul.m2 / sig2, max(self.foul.n - 1, 0))
            rs_clean = clamp(
                _shrink(k, (1.0 - f) * prior_sh, self.rs_sum / sig2, self.rs_n),
                0.10 * v_s,
                0.92 * v_s,
            )
            ru_clean = clamp(
                _shrink(
                    ku,
                    (1.0 - pr.robot_share) * prior_rob,
                    self.ru_sum / sig2,
                    self.ru_n,
                ),
                0.10 * v_u,
                0.92 * v_u,
            )
            ts2 = max((v_s - rs_clean - ev_v) / denom_ts, 1e-4)
            tu2 = max(v_u - ru_clean, 1e-4)
            rf, kap = max(v_f, 1e-4), pr.su_corr
        return HyperParams(
            ts2=ts2,
            tu2=tu2,
            rs=rs_clean * em,
            ru=ru_clean * em,
            rs_raw=rs_clean,
            ru_raw=ru_clean,
            rf=rf,
            kap=kap,
        )

    def snap_initial(
        self,
        total_r: Optional[float],
        total_b: Optional[float],
        rp_r: Optional[Sequence[float]],
        rp_b: Optional[Sequence[float]],
        fp_r: Optional[float],
        fp_b: Optional[float],
        is_offseason: bool = False,
    ) -> None:
        """Snap baselines immediately on Match 1 (guarding < 1.0 pt 0-0 stubs)."""
        m_init = _observed_mean(total_r, total_b)
        if m_init < 1.0:
            return
        self.tot.mean = m_init
        # A lone valid side initializes the level, not two samples of evidence.
        if total_r is None:
            total_r, rp_r, fp_r = total_b, rp_b, fp_b
        if total_b is None:
            total_b, rp_b, fp_b = total_r, rp_r, fp_r
        if (
            self.comp
            and total_r is not None
            and total_b is not None
            and rp_r is not None
            and rp_b is not None
            and fp_r is not None
            and fp_b is not None
        ):
            all_u = list(rp_r) + list(rp_b)
            self.Lu = self.rob.mean = sum(all_u) / max(len(all_u), 1)
            self.foul.mean = 0.5 * (fp_r + fp_b)
            self.Ls = self.sh.mean = 0.5 * (
                (total_r - sum(rp_r) - fp_r) + (total_b - sum(rp_b) - fp_b)
            )
        elif self.comp:
            self.Lu = self.rob.mean = 0.05 * m_init
            self.foul.mean = 0.05 * m_init
            self.Ls = self.sh.mean = m_init - 3.0 * self.Lu - self.foul.mean
        else:
            self.Ls = self.sh.mean = m_init
        self._snapped = True
        self._snapped_offseason = is_offseason

    def check_initial_snap(
        self,
        total_r: Optional[float],
        total_b: Optional[float],
        rp_r: Optional[Sequence[float]],
        rp_b: Optional[Sequence[float]],
        fp_r: Optional[float],
        fp_b: Optional[float],
    ) -> None:
        """Snap or re-snap scale BEFORE official Match-1 inference (handles Week-0 -> Week-1 shocks)."""
        m_off = _observed_mean(total_r, total_b)
        if self.n > 0 or m_off < 1.0:
            return
        if not self._snapped or self._snapped_offseason:
            if self._snapped_offseason:
                self._clear_runs()
            self.snap_initial(
                total_r, total_b, rp_r, rp_b, fp_r, fp_b, is_offseason=False
            )
        elif self.w0_n > 0:
            ratio = m_off / max(self.tot.mean, 1.0)
            if ratio > 1.5 or ratio < (1.0 / 1.5):
                self.w0_n = 0
                self._clear_runs()
                self.snap_initial(
                    total_r, total_b, rp_r, rp_b, fp_r, fp_b, is_offseason=False
                )
            else:
                self.w0_n = min(self.w0_n, 6)
                for run, cap in (
                    (self.tot, 6),
                    (self.sh, 6),
                    (self.foul, 6),
                    (self.rob, 18),
                ):
                    run.clamp_n(cap)

    def _add_components(
        self,
        total_r: Optional[float],
        total_b: Optional[float],
        rp_r: Optional[Sequence[float]],
        rp_b: Optional[Sequence[float]],
        fp_r: Optional[float],
        fp_b: Optional[float],
        prior_n: float,
    ) -> bool:
        sh_vals, foul_vals, rob_vals = [], [], []
        for total, rp, fp in ((total_r, rp_r, fp_r), (total_b, rp_b, fp_b)):
            if total is not None and rp is not None and fp is not None:
                sh_vals.append(total - sum(rp) - fp)
                foul_vals.append(fp)
                rob_vals.extend(rp)
        if sh_vals:
            self.sh.add_many(sh_vals, prior_n)
            self.foul.add_many(foul_vals, prior_n)
        if rob_vals:
            self.rob.add_many(rob_vals, prior_n)
        return bool(sh_vals)

    def update_totals(
        self,
        total_r: Optional[float],
        total_b: Optional[float],
        rp_r: Optional[Sequence[float]],
        rp_b: Optional[Sequence[float]],
        fp_r: Optional[float],
        fp_b: Optional[float],
        es_pts: Optional[Sequence[float]] = None,
        eu_pts: Optional[Sequence[float]] = None,
        is_w0: bool = False,
    ) -> None:
        """Update centered season means, variances, and team-deconfounded (Ls, Lu)."""
        totals = [v for v in (total_r, total_b) if v is not None]
        if not totals:
            return
        pn = 5.0
        if is_w0:
            if self.n > 0 or _observed_mean(total_r, total_b) < 1.0:
                return
            if (not self._snapped or self._snapped_offseason) and self.w0_n == 0:
                if self._snapped_offseason:
                    self._clear_runs()
                self.snap_initial(
                    total_r, total_b, rp_r, rp_b, fp_r, fp_b, is_offseason=False
                )
            if self.w0_n >= 24:
                return
            self.w0_n += len(totals)
            self.tot.add_many(totals, pn)
            if self.comp:
                if self._add_components(total_r, total_b, rp_r, rp_b, fp_r, fp_b, pn):
                    self.Ls, self.Lu = self.sh.mean, self.rob.mean
                elif self.sh.n == 0:
                    self.Ls = self.sh.mean = (
                        self.tot.mean - 3.0 * self.Lu - self.foul.mean
                    )
            else:
                self.Ls = self.tot.mean
            return

        if self.n == 0 and _observed_mean(total_r, total_b) < 1.0:
            return
        self.check_initial_snap(total_r, total_b, rp_r, rp_b, fp_r, fp_b)
        self.n += len(totals)
        self.tot.add_many(totals, pn)
        if self.comp:
            self._add_components(total_r, total_b, rp_r, rp_b, fp_r, fp_b, pn)

        if self.n > 2 or self.w0_n > 0:
            sig_cap = 4.0 * self.sigma()
            if es_pts:
                self.Ls += _level_step(es_pts, self.n, pn, sig_cap)
            elif not self.comp:
                self.Ls = self.tot.mean
            if self.comp and eu_pts:
                self.nu += len(eu_pts)
                self.Lu += _level_step(eu_pts, self.nu, pn, sig_cap)


class RobotHealth:
    """Strictly causal physical robot reliability, breakdown hazard, volatility, and foul state.

    All query methods are strictly read-only. Updated only in `update()` after outcomes arrive.
    """

    def __init__(self, prior: BPRPrior) -> None:
        self.pr = prior
        self.vol_car: Dict[str, Tuple[float, float]] = {}
        self.vol_sea: Dict[str, Tuple[float, float]] = {}
        self.u_dev_car: Dict[str, Tuple[float, float]] = {}
        self.u_dev_sea: Dict[str, Tuple[float, float]] = {}
        self.reset_season()

    def reset_season(self) -> None:
        dec = 0.60
        zero = (0.0, 0.0)
        # Merge finished season volatility and u-zero deviation into prior-season career state
        # (no within-season double-counting in team_vol or active_prob).
        self.vol_car = {
            t: ((sc + ss) * dec, (nc + ns) * dec)
            for t in set(self.vol_car) | set(self.vol_sea)
            for sc, nc in (self.vol_car.get(t, zero),)
            for ss, ns in (self.vol_sea.get(t, zero),)
        }
        self.u_dev_car = {
            t: ((sc + ss) * dec, (nc + ns) * dec)
            for t in set(self.u_dev_car) | set(self.u_dev_sea)
            for sc, nc in (self.u_dev_car.get(t, zero),)
            for ss, ns in (self.u_dev_sea.get(t, zero),)
        }
        self.vol_sea = {}
        self.u_dev_sea = {}
        self.u_zero_sea: Dict[str, Tuple[float, float]] = {}
        self.u_zero_sum = 0.0
        self.u_zero_n = 0.0
        self.u_pos_cnt: Dict[str, int] = {}
        self.prev_dead_zi: Dict[Tuple[str, str], float] = {}
        self.prev_z: Dict[Tuple[str, str], float] = {}
        self.foul_giv: Dict[str, Tuple[float, float]] = {}
        self.dq_sea: Dict[str, Tuple[float, float]] = {}
        self.dq_sum = 0.0
        self.dq_n = 0.0
        self.qm_rp_sum: Dict[Tuple[str, str], float] = {}
        self.qm_n: Dict[Tuple[str, str], int] = {}
        self.ev_qm_teams: Dict[str, Set[str]] = {}
        self.po_l: Dict[Tuple[str, str], float] = {}
        self.po_n_ev: Dict[Tuple[str, str], int] = {}
        self.ev_count: Dict[Tuple[str, str], int] = {}
        self.ev_seq: Dict[str, int] = {}
        self.ev_last_seq: Dict[Tuple[str, str], int] = {}
        self.ev_last_time: Dict[Tuple[str, str], int] = {}
        self.team_last_time: Dict[str, int] = {}
        self.team_events: Dict[str, Set[str]] = {}

    def within_event_count(self, team: str, ek: str) -> int:
        return self.ev_count.get((ek, team), 0)

    def n_prev_events(self, team: str, ek: str) -> int:
        evs = self.team_events.get(team)
        return 0 if not evs else len(evs) - (ek in evs)

    def days_since_last(
        self, team: TeamKey, ek: EventKey, cur_time: Optional[int], ev_type: EventType
    ) -> float:
        if ev_type == EventType.CMP_FINALS:
            return 0.05
        lt = self.team_last_time.get(team)
        if lt is not None and cur_time is not None and cur_time >= lt:
            return clamp((cur_time - lt) / 86400.0, 0.0, 60.0)
        return 14.0

    def _base_zero(self) -> float:
        return (self.u_zero_sum + 2.0) / (self.u_zero_n + 20.0)

    def semantic_gate(self) -> float:
        """Continuous gate in [0, 1] suppressing u==0 disability semantics on climb-only games."""
        if self.u_zero_n < 30.0:
            return 1.0
        b0 = self._base_zero()
        return 1.0 if b0 <= 0.25 else (0.0 if b0 >= 0.35 else (0.35 - b0) / 0.10)

    def active_prob(self, team: TeamKey) -> float:
        """Posterior probability P(U_i > 0) for team i."""
        k = self.pr.rel_prior_n
        base0 = self._base_zero()
        ss, ns = self.u_zero_sea.get(team, (0.0, 0.0))
        sd, nd = self.u_dev_car.get(team, (0.0, 0.0))
        prior_dev = self.semantic_gate() * (sd / (nd + k)) if nd > 0.0 else 0.0
        p0_t = clamp(base0 + prior_dev, 0.01, 0.99)
        return clamp(1.0 - (ss + k * p0_t) / (ns + k), 0.01, 0.99)

    def team_vol(self, team: TeamKey) -> float:
        """Shrunk symmetric log-volatility log(E[z_raw^2]) for team."""
        k = self.pr.rel_prior_n
        sc, nc = self.vol_car.get(team, (0.0, 0.0))
        ss, ns = self.vol_sea.get(team, (0.0, 0.0))
        return math.log(clamp((ss + 0.5 * sc + k) / (ns + 0.5 * nc + k), 0.4, 2.5))

    def foul_adj(self, opp_teams: Sequence[TeamKey], comp: bool) -> float:
        """Expected shrunk excess foul points received from opponent alliance (k=80, clipped)."""
        if not comp:
            return 0.0
        return sum(
            s / (n + 80.0)
            for t in opp_teams
            for s, n in (self.foul_giv.get(t, (0.0, 0.0)),)
            if n > 0.0
        )

    def alliance_dq(self, teams: Sequence[TeamKey], is_qm: bool) -> float:
        """Zero-centered shrunk prior DQ-rate excess for QM (k=50, scaled /0.05). Strictly read-only."""
        if not is_qm:
            return 0.0
        k = 50.0
        r0 = (self.dq_sum + 0.15) / (self.dq_n + 20.0)
        tot = 0.0
        for t in sorted(teams):
            ds, dn = self.dq_sea.get(t, (0.0, 0.0))
            if dn > 0.0:
                tot += (ds + k * r0) / (dn + k) - r0
        return 20.0 * tot

    def alliance_po_bracket(
        self, teams: Sequence[TeamKey], ek: EventKey
    ) -> Tuple[float, float]:
        """Swap- and permutation-invariant causal Playoff (qm_rp_max_z, po_ub_adv). Strictly read-only."""
        qm_max_z = 0.0
        tms_ek = self.ev_qm_teams.get(ek)
        if tms_ek and len(tms_ek) >= 6:
            rp_avgs = [
                self.qm_rp_sum[(ek, t)] / self.qm_n[(ek, t)]
                for t in sorted(tms_ek)
                if self.qm_n.get((ek, t), 0) > 0
            ]
            if len(rp_avgs) >= 6:
                mu_rp = sum(rp_avgs) / len(rp_avgs)
                sd_rp = max(
                    math.sqrt(sum((v - mu_rp) ** 2 for v in rp_avgs) / len(rp_avgs)),
                    0.15,
                )
                zs = [
                    (self.qm_rp_sum[(ek, t)] / self.qm_n[(ek, t)] - mu_rp) / sd_rp
                    for t in sorted(teams)
                    if self.qm_n.get((ek, t), 0) > 0
                ]
                if zs:
                    qm_max_z = clamp(max(zs), -3.0, 3.0)
        nt = len(teams)
        l_avg = sum(self.po_l.get((ek, t), 0.0) for t in sorted(teams)) / nt
        n_avg = sum(self.po_n_ev.get((ek, t), 0) for t in sorted(teams)) / nt
        unb = 1.0 if (n_avg > 0.5 and l_avg < 0.5) else 0.0
        has_l = 1.0 if l_avg >= 0.5 else 0.0
        return qm_max_z, unb - has_l

    def _pit_weight(
        self, ek: EventKey, team: TeamKey, cur_time: Optional[int], tau_min: float
    ) -> float:
        key = (ek, team)
        if cur_time is not None and (lt := self.ev_last_time.get(key)) is not None:
            return math.exp(-max((cur_time - lt) / 60.0, 0.0) / tau_min)
        lseq = self.ev_last_seq.get(key)
        if lseq is not None:
            dt_est = 8.0 * max(self.ev_seq.get(ek, lseq) - lseq + 1, 1)
            return math.exp(-dt_est / tau_min)
        return 0.0

    def alliance_prev_z(self, teams: Sequence[TeamKey], ek: EventKey) -> float:
        """Mean of undecayed same-event clipped previous scoring residuals. Strictly read-only."""
        tot = 0.0
        for t in sorted(teams):
            pz = self.prev_z.get((ek, t), 0.0)
            if abs(pz) > 1e-12:
                tot += pz
        return tot / len(teams)

    def alliance_health(
        self, teams: Sequence[str], ek: str, cur_time: Optional[int], is_qm: bool
    ) -> Tuple[float, float, float]:
        """Return (rel_deficit, acute_dead, vol_sum). Strictly read-only."""
        pi_bar = 1.0 - self._base_zero()
        g_sem = self.semantic_gate()
        tau_min = max(self.pr.pit_tau_min, 1.0)
        rel_def = dead_h = vol_s = 0.0
        for t in teams:
            if is_qm:
                rel_def += g_sem * (pi_bar - self.active_prob(t)) * pi_bar
            dead_h += self.prev_dead_zi.get((ek, t), 0.0) * self._pit_weight(
                ek, t, cur_time, tau_min
            )
            vol_s += self.team_vol(t)
        return rel_def, dead_h, vol_s

    def update(
        self,
        ek: str,
        red: Sequence[str],
        blue: Sequence[str],
        rp_r: Optional[Sequence[float]],
        rp_b: Optional[Sequence[float]],
        fp_r: Optional[float],
        fp_b: Optional[float],
        foul_mean: float,
        zr: Optional[float],
        zb: Optional[float],
        cur_time: Optional[int],
        is_offseason: bool = False,
        red_dqs: Sequence[str] = (),
        blue_dqs: Sequence[str] = (),
        is_qm: bool = True,
        y_win: Optional[float] = None,
        red_rp: Optional[float] = None,
        blue_rp: Optional[float] = None,
    ) -> None:
        """Strictly post-match causal update of robot health, DQ, and event bracket state."""
        # Snapshot pre-update active_prob and semantic gate symmetrically for Red & Blue.
        pre_u_zero_n = self.u_zero_n
        pre_base0 = self._base_zero()
        pre_sem = self.semantic_gate()
        pre_pi = {t: self.active_prob(t) for grp in (red, blue) for t in grp}
        tau_min = max(self.pr.pit_tau_min, 1.0)
        upd_dev = pre_u_zero_n >= 30.0 and pre_sem > 0.0
        dec_u = 1.0 - 0.02 * pre_sem
        seq_now = self.ev_seq.get(ek, 0) + 1
        self.ev_seq[ek] = seq_now

        for teams, rps, fp_opp_gave, z, dqs in (
            (red, rp_r, fp_b, zr, red_dqs),
            (blue, rp_b, fp_r, zb, blue_dqs),
        ):
            dq_set = set(dqs)
            for idx_t, t in enumerate(teams):
                key = (ek, t)
                prev_lt = self.ev_last_time.get(key)
                prev_lseq = self.ev_last_seq.get(key)
                self.ev_count[key] = self.ev_count.get(key, 0) + 1
                self.ev_last_seq[key] = seq_now
                if z is None:
                    self.prev_z.pop(key, None)
                else:
                    self.prev_z[key] = clamp(z, -2.5, 2.5)
                if cur_time is not None:
                    _record_latest(self.ev_last_time, key, cur_time)
                else:
                    self.ev_last_time.pop(key, None)
                if not is_offseason:
                    if cur_time is not None:
                        _record_latest(self.team_last_time, t, cur_time)
                    self.team_events.setdefault(t, set()).add(ek)
                    if z is not None:
                        _ewma_add(self.vol_sea, t, min(z * z, 9.0), decay=0.94)
                    is_dq = 1.0 if t in dq_set else 0.0
                    _ewma_add(self.dq_sea, t, is_dq, decay=1.0)
                    self.dq_sum += is_dq
                    self.dq_n += 1.0
                if rps is not None and idx_t < len(rps):
                    is_zero = rps[idx_t] <= 0.0
                    is_zero_f = 1.0 if is_zero else 0.0
                    pos_before = self.u_pos_cnt.get(t, 0)
                    pi_pre = pre_pi[t]
                    self.prev_dead_zi[key] = (
                        pi_pre * pi_pre if is_zero and pos_before >= 1 else 0.0
                    )
                    if not is_offseason:
                        if not is_zero:
                            self.u_pos_cnt[t] = pos_before + 1
                        _ewma_add(self.u_zero_sea, t, is_zero_f, decay=0.95)
                        self.u_zero_sum += is_zero_f
                        self.u_zero_n += 1.0
                        if upd_dev:
                            _ewma_add(
                                self.u_dev_sea,
                                t,
                                pre_sem * (is_zero_f - pre_base0),
                                pre_sem,
                                dec_u,
                            )
                else:
                    # Missing breakdown: decay any prior acute breakdown over elapsed pit time
                    # rather than leaving dt reset to 0 on a stale prev_dead_zi.
                    old_dead = self.prev_dead_zi.get(key, 0.0)
                    if old_dead > 0.0:
                        if (
                            prev_lt is not None
                            and cur_time is not None
                            and cur_time > prev_lt
                        ):
                            dt_el = (cur_time - prev_lt) / 60.0
                        elif prev_lseq is not None:
                            dt_el = 8.0 * max(seq_now - prev_lseq, 1)
                        else:
                            dt_el = 8.0
                        decayed = old_dead * math.exp(-dt_el / tau_min)
                        self.prev_dead_zi[key] = decayed if decayed >= 1e-9 else 0.0
            # Excess foul points given by `teams` to `opp`, clipped to +-2*mean (shrunk k=80).
            if not is_offseason and fp_opp_gave is not None:
                cap = 2.0 * max(foul_mean, 5.0)
                excess = clamp(fp_opp_gave - foul_mean, -cap, cap) / len(teams)
                for t in teams:
                    _ewma_add(self.foul_giv, t, excess)

        if not is_offseason and y_win is not None:
            if is_qm:
                rrp = float(red_rp) if red_rp is not None else (2.0 * y_win)
                brp = float(blue_rp) if blue_rp is not None else (2.0 * (1.0 - y_win))
                ev_set = self.ev_qm_teams.setdefault(ek, set())
                for teams, rp_v in ((red, rrp), (blue, brp)):
                    for t in teams:
                        key = (ek, t)
                        self.qm_rp_sum[key] = self.qm_rp_sum.get(key, 0.0) + rp_v
                        self.qm_n[key] = self.qm_n.get(key, 0) + 1
                        ev_set.add(t)
            else:
                for teams, y_v in ((red, y_win), (blue, 1.0 - y_win)):
                    for t in teams:
                        key = (ek, t)
                        self.po_l[key] = self.po_l.get(key, 0.0) + (1.0 - y_v)
                        self.po_n_ev[key] = self.po_n_ev.get(key, 0) + 1
