"""Core physical & state-space prior specification for `bpr` (Bayesian Power Rating).

Defines the 30 physical/state-space priors governing BPR's Layer-1 core rating engine
(`SeasonScale`, `MarkovFactorGraph`) and primary interfaces to Layer-2 calibration heads.
Layer-2 calibration/copula structural defaults live in their respective modules and are
summarized in `src/backend/common/predictions/bpr/README.md`.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BPRPrior:
    """30 dimensionless / physical-unit core priors for BPR."""

    # ---- Group A: Scale & Variance Decomposition (6 priors)
    team_share: float = 0.60  # Prior team-skill share of shared score variance
    robot_share: float = 0.50  # Prior team-skill share of per-robot score variance
    su_corr: float = 0.50  # Prior correlation between shared (s) and robot (u) skill
    scale_prior_n: float = (
        30.0  # Variance shrinkage pseudo-count & early-season denominator
    )
    early_noise_c: float = (
        10.0  # Early-season epistemic scale-uncertainty inflation numerator
    )
    hyper_n: float = (
        600.0  # EB shrinkage pseudo-count for variance components & rho_opp
    )

    # ---- Group B: Continuous-Time OU Markov Factor Graph (13 priors)
    rho_robot: float = (
        0.50  # Year-over-year persistence of orthogonal fast robot/cohort component
    )
    rho_prog: float = (
        0.96  # Year-over-year persistence of orthogonal slow program component
    )
    prog_blend: float = (
        0.50  # Orthogonal slow program variance share (1-yr corr = 0.50*0.96+0.50*0.50 = 0.73)
    )
    rookie_z: float = -0.50  # Prior mean for first-year / unseen teams (team-SD units)
    q_ev: float = (
        0.18  # Stationary continuous-time OU between-event turnover fraction (1 - phi^2)
    )
    tau_ev_days: float = 10.0  # Continuous-time half-life ~7d: f(dt)=1-exp(-dt/tau)
    iter_drift: float = (
        0.20  # Saturating between-event hardware-iteration lift (sigma units)
    )
    q_match: float = (
        0.004  # Within-event per-match diffusion (fraction of prior variance)
    )
    ev_effect_var: float = (
        0.004  # Event field/referee random-effect variance (sigma^2 units)
    )
    student_t_nu: float = (
        5.0  # Student-t degrees of freedom for IRLS outlier robustness
    )
    physics_prior_n: float = (
        200.0  # Shrinkage pseudo-count for opponent defense gamma & rank agg
    )
    rank_tau: float = 0.05  # Smooth tie-symmetric rank-weight softmax temperature
    obs_temp: float = (
        0.75  # Generalized-Bayes (SafeBayes) observation tempering in global factor graph
    )

    # ---- Group C: Playoff, Warmup, Robot Health & Dispersion Physics (5 priors)
    po_syn_var: float = 0.025  # Fixed-roster playoff alliance synergy prior variance
    warm_tau: float = 2.5  # Within-event exponential robot warmup timescale (matches)
    rel_prior_n: float = (
        12.0  # EB shrinkage for robot active rate, volatility, fouls & lag
    )
    pit_tau_min: float = 45.0  # Exponential pit-turnaround repair timescale (minutes)
    effect_prior_k: float = (
        150.0  # Conjugate / Fisher prior precision for regime/health/dispersion
    )

    # ---- Group D: Coupled Career Bradley-Terry Win Model (3 priors)
    bt_var: float = 0.14  # Prior variance of 1D partner-deconfounded win strength
    bt_rho: float = 0.99  # Annual persistence of game-invariant career win strength
    bt_q_ev: float = 0.02  # Process variance fraction across events & matches

    # ---- Group E: Team-Deconfounded Residual Bonus Channels & RP Copula (3 priors)
    bon_team_share: float = (
        0.50  # Prior team-skill variance share in bonus count channels
    )
    bon_drift_w: float = (
        0.0005  # Exponential forgetting rate (1/2000) for drifting bonus baselines
    )
    copula_rho_prior: float = (
        0.30  # Gaussian copula prior correlation (margin vs bonus RP)
    )
