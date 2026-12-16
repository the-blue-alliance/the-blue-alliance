"""Vectorized Monte Carlo qualification ranking simulator backed by BPR's RP copula.

Replaces legacy independent per-trial Python loops with vectorized NumPy draws over
BPR's learned 2-factor Gaussian copula (`CoherentRPJoint`):
- Exact match-level Red/Tie/Blue win-RP complementarity from a single `Z_match ~ N(0, 1)`.
- Correlated alliance bonus RPs conditioned on `+Z_match` (Red) and `-Z_match` (Blue)
  with independent within-alliance shared bonus factors (`psi`).
- Exact structural nesting (e.g., 2026 `Supercharged <= Energized`) enforced by sharing
  one latent normal per nested block so impossible bonus combinations never occur.
- Real FMS `surrogates` and `dqs` exclusion (with legacy 3rd-match surrogate fallback
  only when explicit `surrogates` lists are empty on uneven schedules).
"""

from __future__ import annotations

import hashlib
import math
from collections import defaultdict
from typing import Dict, List, Mapping, Optional, Sequence, Set, Tuple

import numpy as np

from backend.common.consts.alliance_color import ALLIANCE_COLORS, AllianceColor
from backend.common.consts.comp_level import CompLevel
from backend.common.models.event import Event
from backend.common.models.event_predictions import TRankingPredictionStats
from backend.common.models.keys import TeamKey, Year
from backend.common.models.match import Match
from backend.common.predictions.bpr.bonus import CoherentRPJoint
from backend.common.predictions.bpr.distribution import ndtri
from backend.common.predictions.bpr.predictor import match_winner_to_y_win
from backend.common.predictions.bpr.rulebook import (
    bonus_keys_for_season,
    clamp,
    finite_num,
    game_for_season,
    nested_pairs_for_season,
    rp_values,
)
from backend.common.predictions.types import (
    AllianceMatchPrediction,
    BonusRPKey,
    RankingPrediction,
    TMatchPredictions,
    TRankingPredictionsList,
)

DEFAULT_NUM_TRIALS = 1000
_INV_SQRT2 = 1.0 / math.sqrt(2.0)

_CopulaCacheEntry = Tuple[
    Dict[BonusRPKey, float],
    float,
    Tuple[Tuple[BonusRPKey, ...], ...],
]


def _team_sort_key(team_key: TeamKey) -> Tuple[int, str]:
    suffix = team_key[3:] if team_key.startswith("frc") else team_key
    digits = "".join(ch for ch in suffix if ch.isdigit())
    return (int(digits) if digits else 0, team_key)


def _prob_threshold(p: float) -> float:
    """Return Phi^-1(p) handling exact 0.0 and 1.0 boundaries without NaN."""
    if p <= 0.0:
        return -math.inf
    if p >= 1.0:
        return math.inf
    return ndtri(p)


def _extract_side_bonus_probs(
    side: AllianceMatchPrediction,
    bkeys: Tuple[BonusRPKey, ...],
) -> Dict[BonusRPKey, float]:
    out: Dict[BonusRPKey, float] = {}
    for key in bkeys:
        if key == "rp_1":
            val = side.get("prob_rp_1")
        elif key == "rp_2":
            val = side.get("prob_rp_2")
        else:
            val = side.get("prob_rp_3")
        if val is not None and math.isfinite(val):
            out[key] = clamp(val, 0.0, 1.0)
    return out


def _deterministic_rng(
    event_key: str, last_played_match: Optional[str], num_quals: int
) -> np.random.Generator:
    digest = hashlib.sha256(
        f"{event_key}:{last_played_match or ''}:{num_quals}".encode("utf-8")
    ).digest()
    seed = int.from_bytes(digest[:8], "little")
    return np.random.default_rng(seed)


def _build_copula_blocks(
    joint: CoherentRPJoint,
    keys: Tuple[BonusRPKey, ...],
    nested_season: Tuple[Tuple[BonusRPKey, BonusRPKey], ...],
) -> _CopulaCacheEntry:
    rhos, psi, active_pairs = joint.copula_params(keys, nested_season)
    paired: Set[BonusRPKey] = {k for pair in active_pairs for k in pair}
    blocks: List[Tuple[BonusRPKey, ...]] = [(ko, ki) for ko, ki in active_pairs] + [
        (k,) for k in keys if k not in paired
    ]
    return rhos, psi, tuple(blocks)


def _sample_side_bonus_rps(
    bonus_probs: Mapping[BonusRPKey, float],
    z_own: np.ndarray,
    copula_entry: _CopulaCacheEntry,
    rng: np.random.Generator,
) -> np.ndarray:
    """Sample total bonus RPs per trial for one alliance from BPR's 2-factor Gaussian copula."""
    n_trials = z_own.shape[0]
    bonus_rp = np.zeros(n_trials, dtype=np.int64)
    rhos, psi, blocks = copula_entry
    n_blk = len(blocks)
    use_psi = n_blk >= 2 and abs(psi) >= 1e-4
    z_bon = rng.standard_normal(n_trials) if use_psi else None
    a_psi = math.sqrt(abs(psi)) if use_psi else 0.0
    sd_psi = math.sqrt(max(1.0 - abs(psi), 1e-6)) if use_psi else 1.0
    u_blocks = rng.standard_normal((n_blk, n_trials))

    for bi, block_keys in enumerate(blocks):
        if z_bon is not None:
            sign = 1.0 if (bi == 0 or n_blk >= 3 or psi >= 0.0) else -1.0
            e_blk = (sign * a_psi) * z_bon + sd_psi * u_blocks[bi]
        else:
            e_blk = u_blocks[bi]

        rho = clamp(rhos[block_keys[0]], -0.999, 0.999)
        sd_rho = math.sqrt(max(1.0 - rho * rho, 1e-12))
        latent = rho * z_own + sd_rho * e_blk

        if len(block_keys) == 2:
            ko, ki = block_keys
            qo = clamp(bonus_probs[ko], 0.0, 1.0)
            qi = clamp(bonus_probs[ki], 0.0, qo)
            # Same latent + thr_i >= thr_o guarantees earned_i implies earned_o on every trial.
            thr_o = -_prob_threshold(qo)
            thr_i = -_prob_threshold(qi)
            bonus_rp += (latent > thr_o).astype(np.int64) + (latent > thr_i).astype(
                np.int64
            )
        else:
            qk = clamp(bonus_probs[block_keys[0]], 0.0, 1.0)
            thr_k = -_prob_threshold(qk)
            bonus_rp += (latent > thr_k).astype(np.int64)

    return bonus_rp


def _credited_teams_per_match(
    qual_matches: Sequence[Match],
    team_to_idx: Mapping[TeamKey, int],
) -> List[Tuple[List[int], List[int]]]:
    """Return `(red_idxs, blue_idxs)` credited with RPs/tiebreakers for each qual match.

    Uses real FMS `surrogates` and `dqs` arrays when present; falls back to legacy
    3rd-match surrogate exclusion only when explicit `surrogates` are absent on an
    uneven schedule.
    """
    has_explicit_surrogates = any(
        bool(m.alliances[color].get("surrogates"))
        for m in qual_matches
        for color in ALLIANCE_COLORS
    )
    legacy_surrogate_teams: Set[TeamKey] = set()
    if not has_explicit_surrogates:
        counts: Dict[TeamKey, int] = defaultdict(int)
        for match in qual_matches:
            for color in ALLIANCE_COLORS:
                for team in match.alliances[color]["teams"]:
                    counts[team] += 1
        min_matches = min(counts.values())
        legacy_surrogate_teams = {
            team for team, cnt in counts.items() if cnt > min_matches
        }

    seen_count: Dict[TeamKey, int] = defaultdict(int)
    credited: List[Tuple[List[int], List[int]]] = []
    for match in qual_matches:
        side_idxs: Dict[AllianceColor, List[int]] = {
            AllianceColor.RED: [],
            AllianceColor.BLUE: [],
        }
        for color in ALLIANCE_COLORS:
            alliance = match.alliances[color]
            explicit_surrogates = set(alliance.get("surrogates") or ())
            dqs = set(alliance.get("dqs") or ()) if match.has_been_played else set()
            for team in alliance["teams"]:
                seen_count[team] += 1
                is_surrogate = (
                    team in explicit_surrogates
                    if has_explicit_surrogates
                    else (team in legacy_surrogate_teams and seen_count[team] == 3)
                )
                if is_surrogate or team in dqs:
                    continue
                side_idxs[color].append(team_to_idx[team])
        credited.append((side_idxs[AllianceColor.RED], side_idxs[AllianceColor.BLUE]))
    return credited


def simulate_ranking_predictions(
    event: Event,
    matches: Sequence[Match],
    match_predictions: TMatchPredictions,
    rp_joint: Optional[CoherentRPJoint] = None,
    n_trials: int = DEFAULT_NUM_TRIALS,
    rng: Optional[np.random.Generator] = None,
) -> Tuple[Optional[TRankingPredictionsList], Optional[TRankingPredictionStats]]:
    """Simulate qualification rankings for `event` using correlated BPR match predictions."""
    if n_trials <= 0:
        raise ValueError(f"n_trials must be positive, got {n_trials}")

    qual_matches = sorted(
        (m for m in matches if m.comp_level == CompLevel.QM),
        key=lambda m: (m.match_number, m.key_name),
    )
    if not qual_matches:
        return None, None

    qual_preds = match_predictions.get("qual")
    if not qual_preds:
        return None, None

    unplayed_indices: List[int] = []
    last_played_match: Optional[str] = None
    team_set: Set[TeamKey] = set()
    for idx, match in enumerate(qual_matches):
        for color in ALLIANCE_COLORS:
            team_set.update(match.alliances[color]["teams"])
        if match.has_been_played:
            last_played_match = match.key_name
        else:
            if match.key_name not in qual_preds:
                return None, None
            unplayed_indices.append(idx)

    if not team_set:
        return None, None

    teams = sorted(team_set, key=_team_sort_key)
    n_teams = len(teams)
    team_to_idx: Dict[TeamKey, int] = {team: i for i, team in enumerate(teams)}
    credited = _credited_teams_per_match(qual_matches, team_to_idx)

    year: Year = event.year
    game = game_for_season(year)
    win_rp, tie_rp = rp_values(year)
    rp_bd_fields = game.ranking_bonus_rp_breakdown_fields()
    tb_bd_field = game.ranking_tiebreaker_breakdown_field()
    tb_pred_field = game.ranking_tiebreaker_prediction_field()
    # Keep played and unplayed tiebreakers in consistent total-score units:
    # 2017-2026 use ("totalPoints", "score"); 2016 ("autoPoints"/"auto_points") and
    # unconfigured 2027+ safely fall back to totalPoints / alliance score.
    tb_key = (
        tb_bd_field
        if (tb_bd_field is not None and tb_pred_field == "score")
        else "totalPoints"
    )

    base_rp = np.zeros(n_teams, dtype=np.int64)
    base_tb = np.zeros(n_teams, dtype=np.float64)

    for idx, match in enumerate(qual_matches):
        if not match.has_been_played:
            continue
        red_idxs, blue_idxs = credited[idx]
        y_win = match_winner_to_y_win(match)
        bd = match.score_breakdown
        for color, team_idxs in (
            (AllianceColor.RED, red_idxs),
            (AllianceColor.BLUE, blue_idxs),
        ):
            if not team_idxs:
                continue
            won = (y_win == 1.0) if color == AllianceColor.RED else (y_win == 0.0)
            is_tie = y_win == 0.5
            bd_color = bd[color] if bd is not None else None

            alliance_rp: Optional[int] = None
            if bd_color is not None:
                raw_rp = finite_num(bd_color.get("rp"))
                if raw_rp is not None:
                    alliance_rp = round(raw_rp)
                else:
                    tba_rp = finite_num(bd_color.get("tba_rpEarned"))
                    if tba_rp is not None:
                        alliance_rp = round(tba_rp)
                    else:
                        bonus_sum = sum(
                            int(bool(bd_color.get(field, False)))
                            for field in rp_bd_fields
                        )
                        alliance_rp = (
                            win_rp * int(won) + tie_rp * int(is_tie) + bonus_sum
                        )
            if alliance_rp is None:
                alliance_rp = win_rp * int(won) + tie_rp * int(is_tie)

            tb_raw = finite_num(bd_color.get(tb_key)) if bd_color is not None else None
            alliance_tb = (
                tb_raw if tb_raw is not None else float(match.alliances[color]["score"])
            )
            for t_idx in team_idxs:
                base_rp[t_idx] += alliance_rp
                base_tb[t_idx] += alliance_tb

    if not unplayed_indices:
        n_eff = 1
        rp_trials = base_rp[:, None]
        tb_trials = base_tb[:, None]
    else:
        n_eff = n_trials
        rp_trials = np.broadcast_to(base_rp[:, None], (n_teams, n_eff)).copy()
        tb_trials = np.broadcast_to(base_tb[:, None], (n_teams, n_eff)).copy()

        sim_rng = (
            rng
            if rng is not None
            else _deterministic_rng(
                event.key_name, last_played_match, len(qual_matches)
            )
        )
        joint = rp_joint if rp_joint is not None else CoherentRPJoint()
        bkeys = bonus_keys_for_season(year)
        nested_season = nested_pairs_for_season(year)
        copula_cache: Dict[Tuple[BonusRPKey, ...], _CopulaCacheEntry] = {}

        for idx in unplayed_indices:
            match = qual_matches[idx]
            red_idxs, blue_idxs = credited[idx]
            pred = qual_preds[match.key_name]

            p_red = (
                pred["prob"]
                if pred["winning_alliance"] == AllianceColor.RED
                else (1.0 - pred["prob"])
            )
            p_red = clamp(p_red, 0.0, 1.0)
            p_tie = clamp(
                pred.get("tie_prob", 0.0),
                0.0,
                2.0 * min(p_red, 1.0 - p_red),
            )
            p_blue_win = max(1.0 - p_red - 0.5 * p_tie, 0.0)
            p_not_red_win = min(p_blue_win + p_tie, 1.0)
            a0 = _prob_threshold(p_blue_win)
            a1 = _prob_threshold(p_not_red_win)

            z_match = sim_rng.standard_normal(n_eff)
            blue_wins = z_match < a0
            red_wins = z_match >= a1
            ties = ~(blue_wins | red_wins)

            red_rp = np.where(red_wins, win_rp, np.where(ties, tie_rp, 0))
            blue_rp = np.where(blue_wins, win_rp, np.where(ties, tie_rp, 0))

            if bkeys:

                def _side_bonus(
                    side_pred: AllianceMatchPrediction, z_own: np.ndarray
                ) -> Optional[np.ndarray]:
                    bonus = _extract_side_bonus_probs(side_pred, bkeys)
                    if not bonus:
                        return None
                    cache_key = tuple(bonus.keys())
                    entry = copula_cache.get(cache_key)
                    if entry is None:
                        entry = _build_copula_blocks(joint, cache_key, nested_season)
                        copula_cache[cache_key] = entry
                    return _sample_side_bonus_rps(bonus, z_own, entry, sim_rng)

                red_bon = _side_bonus(pred["red"], z_match)
                if red_bon is not None:
                    red_rp = red_rp + red_bon
                blue_bon = _side_bonus(pred["blue"], -z_match)
                if blue_bon is not None:
                    blue_rp = blue_rp + blue_bon

            w_tb = sim_rng.standard_normal((2, n_eff))
            z_tb_red = _INV_SQRT2 * z_match + _INV_SQRT2 * w_tb[0]
            z_tb_blue = -_INV_SQRT2 * z_match + _INV_SQRT2 * w_tb[1]
            red_sd = math.sqrt(max(pred["red"]["score_var"], 0.0))
            blue_sd = math.sqrt(max(pred["blue"]["score_var"], 0.0))
            red_tb = np.maximum(0.0, pred["red"]["score"] + red_sd * z_tb_red)
            blue_tb = np.maximum(0.0, pred["blue"]["score"] + blue_sd * z_tb_blue)

            for t_idx in red_idxs:
                rp_trials[t_idx] += red_rp
                tb_trials[t_idx] += red_tb
            for t_idx in blue_idxs:
                rp_trials[t_idx] += blue_rp
                tb_trials[t_idx] += blue_tb

    team_order_tiebreak = np.broadcast_to(
        np.arange(n_teams, dtype=np.int32)[:, None], (n_teams, n_eff)
    )
    order = np.lexsort((team_order_tiebreak, -tb_trials, -rp_trials), axis=0)
    ranks = np.empty((n_teams, n_eff), dtype=np.int32)
    ranks[order, np.arange(n_eff)[None, :]] = np.arange(1, n_teams + 1, dtype=np.int32)[
        :, None
    ]

    avg_ranks = ranks.mean(axis=1)
    min_ranks = ranks.min(axis=1)
    median_ranks = np.median(ranks, axis=1)
    max_ranks = ranks.max(axis=1)
    avg_rps = rp_trials.mean(axis=1)
    min_rps = rp_trials.min(axis=1)
    max_rps = rp_trials.max(axis=1)

    ranking_predictions: TRankingPredictionsList = [
        (
            teams[i],
            RankingPrediction(
                avg_rank=float(avg_ranks[i]),
                min_rank=int(min_ranks[i]),
                median_rank=int(median_ranks[i]),
                max_rank=int(max_ranks[i]),
                avg_rp=float(avg_rps[i]),
                min_rp=int(min_rps[i]),
                max_rp=int(max_rps[i]),
            ),
        )
        for i in range(n_teams)
    ]
    ranking_predictions.sort(
        key=lambda item: (item[1].avg_rank, -item[1].avg_rp, _team_sort_key(item[0]))
    )
    ranking_stats = TRankingPredictionStats(last_played_match=last_played_match)
    return ranking_predictions, ranking_stats
