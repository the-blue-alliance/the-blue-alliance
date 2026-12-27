"""Distribution, dispersion, calibration link, and smooth Score PMF engine for `bpr`.

Contains:
1. `PhysicalDispersion`: 6D positive log-linear aleatoric dispersion law shared coherently
   between Score PMFs and symmetric Win Margin variance.
2. `SymMarginCDF`: bit-exact palindromic empirical heavy-tail margin CDF (`prob(0.0) == 0.5`).
3. `OnlineBayesLink`: exact-ADF / damped-Laplace online Bayesian logistic link.
4. `CleanCondGmm`: 5-component online conditional Gaussian mixture (leave-bucket-out prior).
"""

from __future__ import annotations

import math
import statistics
from typing import (
    Any,
    Dict,
    NamedTuple,
    Optional,
    overload,
    Sequence,
    Set,
    Tuple,
    Union,
)

import numpy as np

from backend.common.predictions.bpr.rulebook import clamp

_INV_SQRT2 = 1.0 / math.sqrt(2.0)
_ERFC = math.erfc
_NORM_INV_CDF = statistics.NormalDist().inv_cdf


def _ndtri_scalar(p: float) -> float:
    if math.isnan(p):
        return math.nan
    if p <= 0.0:
        return -math.inf if p == 0.0 else math.nan
    if p >= 1.0:
        return math.inf if p == 1.0 else math.nan
    return _NORM_INV_CDF(p)


@overload
def ndtr(x: float | int | np.floating[Any] | np.integer[Any]) -> float: ...


@overload
def ndtr(x: np.ndarray) -> np.ndarray: ...


def ndtr(
    x: Union[float, int, np.floating[Any], np.integer[Any], np.ndarray],
) -> Union[float, np.ndarray]:
    """Standard normal CDF matching `scipy.special.ndtr` to machine precision."""
    if isinstance(x, (int, float, np.floating, np.integer)):
        return 0.5 * _ERFC(-float(x) * _INV_SQRT2)
    arr = np.asarray(x, dtype=float)
    s = -_INV_SQRT2
    if arr.size <= 64:
        return np.asarray(
            [0.5 * _ERFC(v * s) for v in arr.ravel().tolist()], dtype=float
        ).reshape(arr.shape)
    return (
        np.fromiter(
            map(_ERFC, (arr * s).ravel().tolist()), dtype=float, count=arr.size
        ).reshape(arr.shape)
        * 0.5
    )


@overload
def ndtri(p: float | int | np.floating[Any] | np.integer[Any]) -> float: ...


@overload
def ndtri(p: np.ndarray) -> np.ndarray: ...


def ndtri(
    p: Union[float, int, np.floating[Any], np.integer[Any], np.ndarray],
) -> Union[float, np.ndarray]:
    """Inverse standard normal CDF matching `scipy.special.ndtri` to ~1e-15."""
    if isinstance(p, (int, float, np.floating, np.integer)):
        return _ndtri_scalar(float(p))
    arr = np.asarray(p, dtype=float)
    return np.asarray(
        [_ndtri_scalar(v) for v in arr.ravel().tolist()], dtype=float
    ).reshape(arr.shape)


def _sigmoid(x: float) -> float:
    if x >= 0.0:
        return 1.0 / (1.0 + math.exp(-min(x, 35.0)))
    z = math.exp(max(x, -35.0))
    return z / (1.0 + z)


def _logit(p: float, eps: float = 1e-6) -> float:
    pc = clamp(p, eps, 1.0 - eps)
    return math.log(pc / (1.0 - pc))


def _phi(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _normal_bin_mass(bound: float, nb: int) -> np.ndarray:
    cdf = ndtr(np.linspace(-bound, bound, nb + 1))
    cdf[0], cdf[-1] = 0.0, 1.0
    return np.diff(cdf)


def _hist_bin(val: float, bound: float, bw: float, nb: int) -> int:
    clipped = clamp(val, -bound + 1e-9, bound - 1e-9)
    return min(max(int((clipped + bound) / bw), 0), nb - 1)


def _blend_hist(
    k_prior: float,
    prior: np.ndarray,
    cur: np.ndarray,
    pool: np.ndarray,
    pool_n: float,
    k_pool: float,
) -> np.ndarray:
    mass = k_prior * prior + cur
    if pool_n > 0.0:
        mass = mass + (pool if pool_n <= k_pool else (k_pool / pool_n) * pool)
    return mass


# ------------------------------------------------ 1. Physical Dispersion
class PhysicalDispersion:
    """Strictly positive log-linear physical aleatoric variance model.

        v_al(f) = r_al * exp(w @ f)

    Shared coherently between alliance score PMFs and symmetric win-margin variance.
    """

    def __init__(
        self, prior_k: float = 150.0, decay: float = 0.999, dim: int = 6
    ) -> None:
        d = max(dim, 1)
        self.dim = d
        self.k = prior_k
        self.decay = decay

        def _vec(
            base: Tuple[float, ...], fill: float, scale: float = 1.0
        ) -> np.ndarray:
            return np.array(
                [scale * (base[i] if i < 4 else fill) for i in range(d)], dtype=float
            )

        # Pooled prior: [intercept, score-level scaling, playoff regime, team volatility, dead_h, warmup]
        self.pool_w = _vec((0.0, 0.20, 0.17, 0.16), 0.0)
        self._lambda0 = _vec((2.0, 10.0, 8.0, 8.0), 4.0)
        self._h_floor = _vec((25.0, 25.0, 35.0, 35.0), 35.0)
        self._h_init_diag = _vec((1.0, 1.0, 1.5, 1.5), 1.0, scale=self.k)
        self.w = self.pool_w.copy()
        self.H = np.diag(self._h_init_diag)
        self.season_n = 0.0

    def reset_season(self) -> None:
        if self.season_n > 200.0:
            self.pool_w[1:] = 0.65 * self.pool_w[1:] + 0.35 * self.w[1:]
            self.pool_w[0] = 0.0
        self.w = self.pool_w.copy()
        self.H = np.diag(self._h_init_diag)
        self.season_n = 0.0

    def mult(self, f: np.ndarray) -> float:
        return math.exp(clamp(float(self.w @ f), -1.1, 1.3))

    def _update_sides(
        self, sides: Sequence[Tuple[float, float, float, np.ndarray]]
    ) -> None:
        m = len(sides)
        if m == 0:
            return
        grad_sum = np.zeros(self.dim, dtype=float)
        info_mat = np.zeros((self.dim, self.dim), dtype=float)
        for v_epist, r_al, err, f in sides:
            va = r_al * self.mult(f)
            vt = max(v_epist + va, 1e-6)
            share = va / vt
            z2 = min((err * err) / vt, 36.0)
            grad_sum += share * (z2 - 1.0) * f
            info_mat += (0.5 * share * share) * np.outer(f, f)
        dec_m = self.decay**m
        step_prior = (1.0 - dec_m) * self._lambda0
        grad = 0.5 * grad_sum - step_prior * (self.w - self.pool_w)
        self.H = dec_m * self.H + info_mat
        self.H.flat[:: self.dim + 1] += step_prior
        if m > 1:
            self.H = 0.5 * (self.H + self.H.T)
        step = np.linalg.solve(self.H + np.diag(self._h_floor), grad)
        self.w = np.clip(self.w + np.clip(step, -0.08, 0.08), -1.1, 1.3)
        self.season_n += float(m)

    def update_pair(
        self,
        v_ep_r: float,
        r_al_r: float,
        err_r: float,
        f_r: np.ndarray,
        v_ep_b: float,
        r_al_b: float,
        err_b: float,
        f_b: np.ndarray,
    ) -> None:
        """Simultaneous Red/Blue swap-symmetric Fisher-scoring update at pre-update `w`."""
        self._update_sides(((v_ep_r, r_al_r, err_r, f_r), (v_ep_b, r_al_b, err_b, f_b)))


# ----------------------------------------- 2. Palindromic Empirical Margin CDF
class SymMarginCDF:
    """Online palindromic empirical CDF of standardized margins d / sqrt(v)."""

    def __init__(
        self,
        bound: float = 6.0,
        bw: float = 0.05,
        kn: float = 2000.0,
        kp: float = 2000.0,
    ) -> None:
        self.B = bound
        self.bw = bw
        self.kn = kn
        self.kp = kp
        nb = round(2.0 * self.B / self.bw)
        self.norm = _normal_bin_mass(self.B, nb)
        self.pool = np.zeros(nb, dtype=float)
        self.pool_n = 0.0
        self.cur = np.zeros(nb, dtype=float)
        self.cur_n = 0.0
        self.mass = self.norm.copy()
        self.cum = np.concatenate(([0.0], np.cumsum(self.mass)))

    def _refresh(self) -> None:
        mass = _blend_hist(
            self.kn, self.norm, self.cur, self.pool, self.pool_n, self.kp
        )
        self.mass = mass / mass.sum()
        self.cum = np.concatenate(([0.0], np.cumsum(self.mass)))

    def add(self, z: float) -> None:
        nb = len(self.cur)
        i = _hist_bin(z, self.B, self.bw, nb)
        self.cur[i] += 0.5
        self.cur[nb - 1 - i] += 0.5
        self.cur_n += 1.0
        self._refresh()

    def roll_season(self) -> None:
        if self.cur_n > 0.0:
            self.pool += self.cur
            self.pool_n += self.cur_n
        self.cur[:] = 0.0
        self.cur_n = 0.0
        self._refresh()

    def prob(self, x: float) -> float:
        if x > 0.0:
            return 1.0 - self.prob(-x)
        if x <= -self.B:
            return 0.0
        pos = (x + self.B) / self.bw
        i = min(int(pos), len(self.mass) - 1)
        return float(self.cum[i] + (pos - i) * self.mass[i])


# ----------------------------------------- 3. Online Bayesian Logistic Link
class OnlineBayesLink:
    """Exact-ADF / damped-Laplace online Bayesian logistic link with masked process noise."""

    __slots__ = ("w", "S", "prior_mean", "prior_var", "q", "exact_adf", "_eye")

    def __init__(
        self,
        dim: int,
        prior_var: Sequence[float],
        q: float = 0.0,
        prior_mean: Optional[Sequence[float]] = None,
        exact_adf: bool = True,
    ) -> None:
        self.prior_mean = (
            np.zeros(dim, dtype=float)
            if prior_mean is None
            else np.asarray(prior_mean, dtype=float).copy()
        )
        self.prior_var = np.asarray(prior_var, dtype=float).copy()
        self.w = self.prior_mean.copy()
        self.S = np.diag(self.prior_var)
        self.q = q
        self.exact_adf = exact_adf
        self._eye = np.eye(dim, dtype=float)

    def prob(self, x: np.ndarray) -> float:
        m = float(self.w @ x)
        v = max(float(x @ self.S @ x), 0.0)
        return _sigmoid(m / math.sqrt(1.0 + math.pi * v / 8.0))

    def update(self, x: np.ndarray, y: float) -> None:
        if self.q > 0.0:
            nz = np.flatnonzero(np.abs(x) > 1e-12)
            self.S[nz, nz] += self.q
        Sx = self.S @ x
        v = max(float(x @ Sx), 0.0)
        m = float(self.w @ x)
        inv_k = 1.0 / math.sqrt(1.0 + math.pi * v / 8.0)
        p = _sigmoid(m * inv_k)
        c = max(p * (1.0 - p), 1e-6) * (inv_k * inv_k)
        if self.exact_adf:
            alpha = c
            self.w = self.w + Sx * ((y - p) * inv_k)
        else:
            denom = 1.0 + c * v
            alpha = c / denom
            self.w = self.w + (Sx / denom) * ((y - p) * inv_k)
        # Exact Joseph-form covariance update guaranteeing PSD in finite precision.
        I_Kx = self._eye - np.outer(alpha * Sx, x)
        r_wt = alpha * max(1.0 - alpha * v, 0.0)
        S_new = I_Kx @ self.S @ I_Kx.T + r_wt * np.outer(Sx, Sx)
        self.S = 0.5 * (S_new + S_new.T)

    def update_batch(self, xs: Sequence[np.ndarray], ys: Sequence[float]) -> None:
        """Simultaneous permutation-invariant multi-row Joseph-form Bayesian logistic update."""
        m = len(xs)
        if m == 0:
            return
        if m == 1:
            self.update(xs[0], ys[0])
            return
        X = np.asarray(xs, dtype=float)
        y_arr = np.asarray(ys, dtype=float)
        if self.q > 0.0:
            self.S.flat[:: len(self.w) + 1] += (
                np.count_nonzero(np.abs(X) > 1e-12, axis=0) * self.q
            )
        SX = self.S @ X.T
        v = np.maximum((X * SX.T).sum(axis=1), 0.0)
        inv_k = 1.0 / np.sqrt(1.0 + (math.pi / 8.0) * v)
        z = np.clip((X @ self.w) * inv_k, -35.0, 35.0)
        p = 1.0 / (1.0 + np.exp(-z))
        c = np.maximum(p * (1.0 - p), 1e-6) * (inv_k * inv_k)
        g = (y_arr - p) * inv_k
        if self.exact_adf:
            denom = np.maximum(1.0 - c * v, 1e-3)
            c = c / denom
            g = g / denom
        s_c = np.sqrt(c)
        SXC = SX * s_c[None, :]
        G = (s_c[:, None] * (X @ SX)) * s_c[None, :]
        G.flat[:: m + 1] += 1.0
        G = 0.5 * (G + G.T)
        U = np.linalg.solve(G, SXC.T).T
        I_KX = self._eye - (U * s_c[None, :]) @ X
        S_new = I_KX @ self.S @ I_KX.T + U @ U.T
        self.S = 0.5 * (S_new + S_new.T)
        self.w = self.w + self.S @ (X.T @ g)

    def shrink_season(
        self, factor: float, indices: Optional[Sequence[int]] = None
    ) -> None:
        """Exact OU-congruent season-boundary shrink toward prior_mean (keeps S PSD)."""
        f = min(factor, 1.0)
        if f <= 0.0:
            return
        dim = len(self.w)
        idxs = list(range(dim)) if indices is None else sorted(set(indices))
        if not idxs:
            return
        keep = 1.0 - f
        sc = np.ones(dim, dtype=float)
        sc[idxs] = keep
        self.w = sc * self.w + (1.0 - sc) * self.prior_mean
        self.S = (sc[:, None] * self.S) * sc[None, :]
        self.S[idxs, idxs] += (1.0 - keep * keep) * self.prior_var[idxs]
        self.S = 0.5 * (self.S + self.S.T)


# ----------------------------------------- 4. Conditional Residual GMM Shape
class _GmmPriorCache(NamedTuple):
    norm: np.ndarray
    x: np.ndarray
    w: np.ndarray
    mu: np.ndarray
    sd: np.ndarray
    shift: float


_GMM_PRIOR_CACHE: Optional[_GmmPriorCache] = None
_LUT_B = 8.5
_LUT_DZ = 0.002
_LUT_N = round(2.0 * _LUT_B / _LUT_DZ) + 1
_LUT_Z = np.linspace(-_LUT_B, _LUT_B, _LUT_N, dtype=float)
_LUT_INV_DZ = 1.0 / _LUT_DZ


class _GmmShape:
    def __init__(
        self, kn: float = 500.0, sdscale: float = 1.01, pool_decay: float = 0.75
    ) -> None:
        global _GMM_PRIOR_CACHE
        self.B, self.bw, self.K, self.kp, self.refit = 8.0, 0.01, 5, 500.0, 25
        self.kn = kn
        self.sdscale = sdscale
        self.pool_decay = pool_decay
        self.nb = round(2.0 * self.B / self.bw)
        self.cur = np.zeros(self.nb, dtype=float)
        self.cur_n = 0.0
        self.pool = np.zeros(self.nb, dtype=float)
        self.pool_n = 0.0
        self.since = 0
        self._fitted = False
        self._cur_fitted = False

        if _GMM_PRIOR_CACHE is None:
            self.norm = _normal_bin_mass(self.B, self.nb)
            self.x = -self.B + self.bw * (np.arange(self.nb) + 0.5)
            self.w = np.full(self.K, 1.0 / self.K)
            self.mu = np.linspace(-1.0, 1.0, self.K)
            self.sd = np.ones(self.K)
            self._fit(200, self.norm, fitted=False)
            _GMM_PRIOR_CACHE = _GmmPriorCache(
                self.norm,
                self.x,
                self.w.copy(),
                self.mu.copy(),
                self.sd.copy(),
                self.shift,
            )
        else:
            self.norm, self.x, w0, mu0, sd0, shift = _GMM_PRIOR_CACHE
            self.w, self.mu, self.sd = w0.copy(), mu0.copy(), sd0.copy()
            self.shift = shift
            self._rebuild_lut()

    def _rebuild_lut(self) -> None:
        self.inv_sd_r = 1.0 / (self.sd * self.sdscale)
        arg_lut = ((_LUT_Z[None, :] + self.shift) - self.mu[:, None]) * self.inv_sd_r[
            :, None
        ]
        self._lut = (self.w[:, None] * ndtr(arg_lut)).sum(axis=0)

    def _mass(self) -> np.ndarray:
        mass = _blend_hist(
            self.kn, self.norm, self.cur, self.pool, self.pool_n, self.kp
        )
        total = float(mass.sum())
        return (mass / total) if total > 0.0 else self.norm

    def _fit(
        self, iters: int, m: np.ndarray, *, fitted: bool = True, cur: bool = False
    ) -> None:
        x = self.x
        sd_floor2 = 0.15**2 + self.bw**2 / 12.0
        w, mu, sd = self.w, self.mu, self.sd
        for it in range(iters):
            prev = (w, mu, sd) if (it > 0 and it % 5 == 0) else None
            inv_sd = 1.0 / sd
            z = (x[None, :] - mu[:, None]) * inv_sd[:, None]
            dens = (w * inv_sd)[:, None] * np.exp(-0.5 * (z * z))
            rm = (dens / np.maximum(dens.sum(axis=0, keepdims=True), 1e-300)) * m[
                None, :
            ]
            nk = rm.sum(axis=1) + 1e-12
            w = nk / nk.sum()
            mu = (rm @ x) / nk
            diff = x[None, :] - mu[:, None]
            sd = np.sqrt(np.maximum((rm * (diff * diff)).sum(axis=1) / nk, sd_floor2))
            if (
                prev is not None
                and max(float(np.max(np.abs(a - b))) for a, b in zip((w, mu, sd), prev))
                < 1e-7
            ):
                break
        self.w, self.mu, self.sd = w, mu, sd
        self.shift = float(w @ mu)
        self._rebuild_lut()
        self.since = 0
        if fitted:
            self._fitted = True
        if cur:
            self._cur_fitted = True

    def _bump(self, t: float) -> None:
        self.cur[_hist_bin(t, self.B, self.bw, self.nb)] += 1.0
        self.cur_n += 1.0
        self.since += 1

    def _roll_counts(self) -> bool:
        if self.pool_n > 0.0 and self.pool_decay < 1.0:
            self.pool *= self.pool_decay
            self.pool_n *= self.pool_decay
        if self.cur_n > 0.0:
            self.pool += self.cur
            self.pool_n += self.cur_n
        self.cur[:] = 0.0
        self.cur_n = 0.0
        self._cur_fitted = False
        if self.pool_n > 0.0:
            return True
        self.since = 0
        self._fitted = False
        return False

    def cdf(self, z: np.ndarray) -> np.ndarray:
        pos = np.clip((z + _LUT_B) * _LUT_INV_DZ, 0.0, _LUT_N - 1.000001)
        idx = pos.astype(np.intp)
        out = self._lut[idx] + (pos - idx) * (self._lut[idx + 1] - self._lut[idx])
        oob = (z < -_LUT_B) | (z > _LUT_B)
        if np.any(oob):
            z_oob = z[oob]
            arg = ((z_oob[None, :] + self.shift) - self.mu[:, None]) * self.inv_sd_r[
                :, None
            ]
            out[oob] = (self.w[:, None] * ndtr(arg)).sum(axis=0)
        return out


class CleanCondGmm:
    """Conditional (QM/PO x 3 score-level) GMM with leave-bucket-out global prior."""

    def __init__(
        self,
        kg: float = 600.0,
        guard: float = 400.0,
        sdscale: float = 1.01,
        pool_decay: float = 0.75,
    ) -> None:
        self.kg = kg
        self.guard = guard
        self.glob = _GmmShape(sdscale=sdscale, pool_decay=pool_decay)
        self.buckets: Dict[Tuple[int, bool], _GmmShape] = {
            (xk, is_qm): _GmmShape(kn=0.0, sdscale=sdscale, pool_decay=pool_decay)
            for xk in (0, 1, 2)
            for is_qm in (True, False)
        }

    @staticmethod
    def _key(x: float, is_qm: bool) -> Tuple[int, bool]:
        return (0 if x < 0.0 else (2 if x > 0.75 else 1), is_qm)

    def _bucket_mass(self, bk: _GmmShape) -> np.ndarray:
        g = self.glob
        g_out = _blend_hist(
            g.kn,
            g.norm,
            np.maximum(g.cur - bk.cur, 0.0),
            np.maximum(g.pool - bk.pool, 0.0),
            max(g.pool_n - bk.pool_n, 0.0),
            g.kp,
        )
        g_out = g_out / max(float(g_out.sum()), 1e-12)
        mass = _blend_hist(self.kg, g_out, bk.cur, bk.pool, bk.pool_n, bk.kp)
        return mass / mass.sum()

    def _add_sides(self, items: Sequence[Tuple[float, float]], is_qm: bool) -> None:
        keys: Set[Tuple[int, bool]] = set()
        for t, x in items:
            self.glob._bump(t)
            key = self._key(x, is_qm)
            keys.add(key)
            self.buckets[key]._bump(t)
        if self.glob.since >= self.glob.refit:
            self.glob._fit(10, self.glob._mass(), cur=True)
        for key in sorted(keys):
            bk = self.buckets[key]
            if bk.since >= bk.refit:
                bk._fit(10, self._bucket_mass(bk), cur=True)

    def add_pair(
        self, t_r: float, x_r: float, t_b: float, x_b: float, is_qm: bool
    ) -> None:
        """Symmetrically ingest both Red & Blue residuals before triggering any EM refit."""
        self._add_sides(((t_r, x_r), (t_b, x_b)), is_qm)

    def roll(self) -> None:
        if self.glob._roll_counts():
            self.glob._fit(1500, self.glob._mass())
        for bk in self.buckets.values():
            if bk._roll_counts():
                bk._fit(1500, self._bucket_mass(bk))

    def cdf(
        self, z: np.ndarray, x: float, is_qm: bool, season_alliances: int
    ) -> np.ndarray:
        cg = self.glob.cdf(z)
        n_m = 0.5 * season_alliances
        lo, hi = 0.5 * self.guard, 1.5 * self.guard
        if n_m <= lo:
            return cg
        bk = self.buckets[self._key(x, is_qm)]
        bk_eff = bk.cur_n + min(bk.kp, bk.pool_n)
        if not bk._fitted or bk_eff <= 0.0:
            return cg
        w_glob = 1.0 if (hi <= lo or n_m >= hi) else (n_m - lo) / (hi - lo)
        w = w_glob * min(bk_eff / max(lo, 50.0), 1.0) * (1.0 if bk._cur_fitted else 0.5)
        cb = bk.cdf(z)
        return cb if w >= 1.0 else (1.0 - w) * cg + w * cb

    def components(
        self, x: float, is_qm: bool, season_alliances: int
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Return standardized (weights, means, stds) of the active Gaussian mixture."""
        wg = self.glob.w
        mg = self.glob.mu - self.glob.shift
        sg = self.glob.sd * self.glob.sdscale
        n_m = 0.5 * season_alliances
        lo, hi = 0.5 * self.guard, 1.5 * self.guard
        if n_m <= lo:
            return wg.copy(), mg.copy(), sg.copy()
        bk = self.buckets[self._key(x, is_qm)]
        bk_eff = bk.cur_n + min(bk.kp, bk.pool_n)
        if not bk._fitted or bk_eff <= 0.0:
            return wg.copy(), mg.copy(), sg.copy()
        w_glob = 1.0 if (hi <= lo or n_m >= hi) else (n_m - lo) / (hi - lo)
        w = w_glob * min(bk_eff / max(lo, 50.0), 1.0) * (1.0 if bk._cur_fitted else 0.5)
        if w <= 0.0:
            return wg.copy(), mg.copy(), sg.copy()
        wb = bk.w
        mb = bk.mu - bk.shift
        sb = bk.sd * bk.sdscale
        if w >= 1.0:
            return wb.copy(), mb.copy(), sb.copy()
        return (
            np.concatenate(((1.0 - w) * wg, w * wb)),
            np.concatenate((mg, mb)),
            np.concatenate((sg, sb)),
        )


# Interpolating this table is accurate to 3e-6 and far cheaper than `ndtr` on every score.
_REFIT_Z = np.linspace(-9.0, 9.0, 1801)
_REFIT_CDF = ndtr(_REFIT_Z)
_REFIT_STEPS = 5
_REFIT_MIN_VAR = 0.01


def refit_gmm(
    weights: np.ndarray, means: np.ndarray, stds: np.ndarray, pmf: np.ndarray
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Refit Gaussian components to an integer score PMF with a few binned EM steps.

    Score 0 holds all mass below 0.5, so its posterior ratio also applies to the part of
    each component below zero, keeping the censored-at-0 CDF close to the PMF's.
    """
    lo = min(0, math.floor(float((means - 8.0 * stds).min())))
    grid = np.arange(lo, len(pmf), dtype=float)
    edges = grid[:-1] + 0.5
    cdf = np.zeros((len(means), len(grid) + 1), dtype=float)
    cdf[:, -1] = 1.0
    ratio = np.empty(len(grid), dtype=float)
    pmf_total = float(pmf.sum())
    for _ in range(_REFIT_STEPS):
        cdf[:, 1:-1] = np.interp(
            (edges[None, :] - means[:, None]) / stds[:, None], _REFIT_Z, _REFIT_CDF
        )
        mass = weights[:, None] * np.diff(cdf, axis=1)
        fitted = mass.sum(axis=0)
        fitted[-lo] = fitted[: 1 - lo].sum()
        ratio[-lo:] = np.divide(
            pmf, fitted[-lo:], out=np.zeros(len(pmf)), where=fitted[-lo:] > 0.0
        )
        ratio[:-lo] = ratio[-lo]
        mass *= ratio
        prev_weights = weights
        weights = mass.sum(axis=1)
        if float(weights.sum()) < pmf_total - 1e-6:
            # Assign bins outside the lookup table's support to the highest log-density
            # component so extreme tail tilts never lose mass or drop every component.
            miss = np.flatnonzero((fitted[-lo:] <= 0.0) & (pmf > 0.0))
            if len(miss):
                log_p = (
                    np.log(np.maximum(prev_weights, 1e-300))[:, None]
                    - np.log(stds)[:, None]
                    - 0.5 * ((miss[None, :] - means[:, None]) / stds[:, None]) ** 2
                )
                np.add.at(mass, (np.argmax(log_p, axis=0), miss - lo), pmf[miss])
                weights = mass.sum(axis=1)
        keep = weights > 1e-9
        if not np.any(keep):
            return prev_weights, means, stds
        weights, mass, cdf = weights[keep], mass[keep], cdf[keep]
        means = (mass @ grid) / weights
        second = (mass @ grid**2) / weights - means**2
        # Integer bins add 1/12 to a component's variance (Sheppard's correction).
        stds = np.sqrt(np.maximum(second - 1.0 / 12.0, _REFIT_MIN_VAR))
    return weights, means, stds
