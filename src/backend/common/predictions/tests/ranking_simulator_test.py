import datetime
import json
import time
from typing import Any, Dict, List, Optional, Sequence

import numpy as np
import pytest
from google.appengine.ext import ndb

from backend.common.consts.alliance_color import AllianceColor
from backend.common.consts.comp_level import CompLevel
from backend.common.consts.event_type import EventType
from backend.common.models.event import Event
from backend.common.models.keys import EventKey, MatchKey, TeamKey, Year
from backend.common.models.match import Match
from backend.common.predictions.bpr import BPRPredictor
from backend.common.predictions.bpr.bonus import CoherentRPJoint
from backend.common.predictions.ranking_simulator import (
    _build_copula_blocks,
    _sample_side_bonus_rps,
    simulate_ranking_predictions,
)
from backend.common.predictions.types import (
    AllianceMatchPrediction,
    BonusRPKey,
    MatchPrediction,
    RankingPrediction,
    TMatchPredictions,
)


def _make_event(
    event_key: EventKey,
    year: Year,
    event_type: EventType = EventType.REGIONAL,
) -> Event:
    return Event(
        id=event_key,
        year=year,
        event_short=event_key[4:],
        event_type_enum=event_type,
        start_date=datetime.datetime(year, 3, 1),
        end_date=datetime.datetime(year, 3, 3),
    )


def _make_match(
    event_key: EventKey,
    year: Year,
    match_number: int,
    red_teams: Sequence[TeamKey],
    blue_teams: Sequence[TeamKey],
    red_score: int = -1,
    blue_score: int = -1,
    breakdown: Optional[Dict[str, Any]] = None,
    red_surrogates: Sequence[TeamKey] = (),
    blue_surrogates: Sequence[TeamKey] = (),
    red_dqs: Sequence[TeamKey] = (),
    blue_dqs: Sequence[TeamKey] = (),
    comp_level: CompLevel = CompLevel.QM,
    set_number: int = 1,
) -> Match:
    suffix = (
        f"qm{match_number}"
        if comp_level == CompLevel.QM
        else f"{comp_level.value}{set_number}m{match_number}"
    )
    return Match(
        id=f"{event_key}_{suffix}",
        event=ndb.Key(Event, event_key),
        year=year,
        comp_level=comp_level,
        set_number=set_number,
        match_number=match_number,
        alliances_json=json.dumps(
            {
                "red": {
                    "teams": list(red_teams),
                    "score": red_score,
                    "surrogates": list(red_surrogates),
                    "dqs": list(red_dqs),
                },
                "blue": {
                    "teams": list(blue_teams),
                    "score": blue_score,
                    "surrogates": list(blue_surrogates),
                    "dqs": list(blue_dqs),
                },
            }
        ),
        score_breakdown_json=json.dumps(breakdown) if breakdown is not None else None,
        team_key_names=list(red_teams) + list(blue_teams),
    )


def _make_pred(
    p_red: float,
    tie_prob: float = 0.0,
    red_score: float = 120.0,
    blue_score: float = 100.0,
    red_var: float = 400.0,
    blue_var: float = 400.0,
    red_bonus: Optional[Dict[BonusRPKey, float]] = None,
    blue_bonus: Optional[Dict[BonusRPKey, float]] = None,
) -> MatchPrediction:
    red: AllianceMatchPrediction = {"score": red_score, "score_var": red_var}
    blue: AllianceMatchPrediction = {"score": blue_score, "score_var": blue_var}
    if red_bonus:
        if "rp_1" in red_bonus:
            red["prob_rp_1"] = red_bonus["rp_1"]
        if "rp_2" in red_bonus:
            red["prob_rp_2"] = red_bonus["rp_2"]
        if "rp_3" in red_bonus:
            red["prob_rp_3"] = red_bonus["rp_3"]
    if blue_bonus:
        if "rp_1" in blue_bonus:
            blue["prob_rp_1"] = blue_bonus["rp_1"]
        if "rp_2" in blue_bonus:
            blue["prob_rp_2"] = blue_bonus["rp_2"]
        if "rp_3" in blue_bonus:
            blue["prob_rp_3"] = blue_bonus["rp_3"]

    winning = AllianceColor.RED if p_red >= 0.5 else AllianceColor.BLUE
    prob = p_red if winning == AllianceColor.RED else (1.0 - p_red)
    return MatchPrediction(
        red=red,
        blue=blue,
        winning_alliance=winning,
        prob=prob,
        tie_prob=tie_prob,
    )


def _joint_with_params(
    rhos: Dict[BonusRPKey, float],
    psi: float = 0.0,
    psi_nonneg: Optional[float] = None,
) -> CoherentRPJoint:
    joint = CoherentRPJoint()
    joint._rho_cache = dict(rhos)
    joint._psi_val = psi
    joint._psi_val_nonneg = max(psi, 0.0) if psi_nonneg is None else psi_nonneg
    return joint


def test_empty_playoff_only_and_missing_predictions() -> None:
    ev = _make_event("2026cmptx", 2026, EventType.CMP_FINALS)
    empty_preds: TMatchPredictions = {"qual": {}, "playoff": {}}

    with pytest.raises(ValueError, match="n_trials must be positive"):
        simulate_ranking_predictions(ev, [], empty_preds, n_trials=0)

    assert simulate_ranking_predictions(ev, [], empty_preds) == (None, None)

    po = _make_match(
        "2026cmptx",
        2026,
        1,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
        red_score=200,
        blue_score=150,
        comp_level=CompLevel.SF,
    )
    assert simulate_ranking_predictions(
        ev, [po], {"qual": {}, "playoff": {po.key_name: _make_pred(0.7)}}
    ) == (None, None)

    qm1 = _make_match(
        "2026cmptx", 2026, 1, ["frc1", "frc2", "frc3"], ["frc4", "frc5", "frc6"]
    )
    assert simulate_ranking_predictions(ev, [qm1], empty_preds) == (None, None)

    qm2 = _make_match(
        "2026cmptx", 2026, 2, ["frc1", "frc2", "frc3"], ["frc4", "frc5", "frc6"]
    )
    # Missing prediction for unplayed qm2 returns (None, None).
    assert simulate_ranking_predictions(
        ev, [qm1, qm2], {"qual": {qm1.key_name: _make_pred(0.6)}, "playoff": {}}
    ) == (None, None)

    # Qual match with empty alliance rosters returns (None, None).
    qm_empty = _make_match("2026cmptx", 2026, 3, [], [])
    assert simulate_ranking_predictions(
        ev, [qm_empty], {"qual": {qm_empty.key_name: _make_pred(0.5)}, "playoff": {}}
    ) == (None, None)


def test_played_matches_exact_rps_dqs_surrogates_and_json_roundtrip() -> None:
    ev = _make_event("2026test", 2026)
    # qm1: Red wins (3 win RP + 2 bonus = 5 RP; frc3 DQ'd -> 0 RP),
    #      Blue loses (0 + 1 bonus = 1 RP; frc6 surrogate -> 0 RP).
    m1 = _make_match(
        "2026test",
        2026,
        1,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
        red_score=180,
        blue_score=110,
        breakdown={
            "red": {
                "totalPoints": 180,
                "rp": 5,
                "energizedAchieved": True,
                "superchargedAchieved": True,
                "traversalAchieved": False,
            },
            "blue": {
                "totalPoints": 110,
                "rp": 1,
                "energizedAchieved": True,
                "superchargedAchieved": False,
                "traversalAchieved": False,
            },
        },
        red_dqs=["frc3"],
        blue_surrogates=["frc6"],
    )
    # qm2: Tie (1 tie RP + 1 bonus = 2 RP each), no breakdown on qm3 fallback test below.
    m2 = _make_match(
        "2026test",
        2026,
        2,
        ["frc1", "frc4", "frc6"],
        ["frc2", "frc3", "frc5"],
        red_score=130,
        blue_score=130,
        breakdown={
            "red": {
                "totalPoints": 130,
                "energizedAchieved": True,
                "superchargedAchieved": False,
                "traversalAchieved": False,
            },
            "blue": {
                "totalPoints": 130,
                "energizedAchieved": False,
                "superchargedAchieved": False,
                "traversalAchieved": True,
            },
        },
    )
    # qm3: Played without score_breakdown -> falls back cleanly to win/tie RP + alliance score.
    m3 = _make_match(
        "2026test",
        2026,
        3,
        ["frc2", "frc5", "frc6"],
        ["frc1", "frc3", "frc4"],
        red_score=140,
        blue_score=90,
        breakdown=None,
    )

    preds: TMatchPredictions = {
        "qual": {
            m1.key_name: _make_pred(0.7),
            m2.key_name: _make_pred(0.5),
            m3.key_name: _make_pred(0.6),
        },
        "playoff": {},
    }
    rankings, stats = simulate_ranking_predictions(ev, [m3, m1, m2], preds)
    assert rankings is not None
    assert stats == {"last_played_match": "2026test_qm3"}

    # Expected exact RPs:
    # frc2: 5 (qm1) + 2 (qm2) + 3 (qm3) = 10
    # frc1: 5 (qm1) + 2 (qm2) + 0 (qm3) = 7
    # frc5: 1 (qm1) + 2 (qm2) + 3 (qm3) = 6
    # frc6: 0 (qm1 surr) + 2 (qm2) + 3 (qm3) = 5
    # frc4: 1 (qm1) + 2 (qm2) + 0 (qm3) = 3
    # frc3: 0 (qm1 DQ) + 2 (qm2) + 0 (qm3) = 2
    assert [t for t, _ in rankings] == [
        "frc2",
        "frc1",
        "frc5",
        "frc6",
        "frc4",
        "frc3",
    ]
    by_team = dict(rankings)
    assert by_team["frc2"] == RankingPrediction(1.0, 1, 1, 1, 10.0, 10, 10)
    assert by_team["frc1"] == RankingPrediction(2.0, 2, 2, 2, 7.0, 7, 7)
    assert by_team["frc5"] == RankingPrediction(3.0, 3, 3, 3, 6.0, 6, 6)
    assert by_team["frc6"] == RankingPrediction(4.0, 4, 4, 4, 5.0, 5, 5)
    assert by_team["frc4"] == RankingPrediction(5.0, 5, 5, 5, 3.0, 3, 3)
    assert by_team["frc3"] == RankingPrediction(6.0, 6, 6, 6, 2.0, 2, 2)

    # All outputs are native Python int/float and serialize cleanly with stdlib json.dumps.
    for _, pred in rankings:
        assert type(pred.avg_rank) is float
        assert type(pred.min_rank) is int
        assert type(pred.median_rank) is int
        assert type(pred.max_rank) is int
        assert type(pred.avg_rp) is float
        assert type(pred.min_rp) is int
        assert type(pred.max_rp) is int
    serialized = json.dumps(rankings, allow_nan=False)
    decoded = json.loads(serialized)
    assert decoded[0] == ["frc2", [1.0, 1, 1, 1, 10.0, 10, 10]]


def test_legacy_third_match_surrogate_fallback_and_2016_tba_rp_earned() -> None:
    ev = _make_event("2016nyny", 2016)
    # 2016: win_rp=2, tie_rp=1, tba_rpEarned synthesized by Match.score_breakdown.
    # Empty surrogates lists on an uneven schedule (min=2, frc1 & frc7..11 play 3)
    # trigger legacy 3rd-match surrogate exclusion cleanly.
    bd_red_win = {
        "red": {
            "totalPoints": 110,
            "autoPoints": 20,
            "teleopDefensesBreached": True,
            "teleopTowerCaptured": False,
        },
        "blue": {
            "totalPoints": 70,
            "autoPoints": 10,
            "teleopDefensesBreached": False,
            "teleopTowerCaptured": False,
        },
    }
    m1 = _make_match(
        "2016nyny",
        2016,
        1,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
        110,
        70,
        bd_red_win,
    )
    m2 = _make_match(
        "2016nyny",
        2016,
        2,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
        110,
        70,
        bd_red_win,
    )
    m3 = _make_match(
        "2016nyny",
        2016,
        3,
        ["frc1", "frc7", "frc8"],
        ["frc9", "frc10", "frc11"],
        110,
        70,
        bd_red_win,
    )
    m4 = _make_match(
        "2016nyny",
        2016,
        4,
        ["frc7", "frc8", "frc9"],
        ["frc10", "frc11", "frc12"],
        110,
        70,
        bd_red_win,
    )
    m5 = _make_match(
        "2016nyny",
        2016,
        5,
        ["frc12", "frc7", "frc8"],
        ["frc9", "frc10", "frc11"],
        110,
        70,
        bd_red_win,
    )
    preds: TMatchPredictions = {
        "qual": {m.key_name: _make_pred(0.7) for m in (m1, m2, m3, m4, m5)},
        "playoff": {},
    }
    rankings, stats = simulate_ranking_predictions(ev, [m1, m2, m3, m4, m5], preds)
    assert rankings is not None
    assert stats == {"last_played_match": "2016nyny_qm5"}
    by_team = dict(rankings)
    # 2016 red win + breached = 3 RP per counted match. frc1 played m1(3) + m2(3) + m3(surr=0) = 6.
    assert by_team["frc1"].avg_rp == 6.0
    assert by_team["frc2"].avg_rp == 6.0
    # frc7 played m3(3) + m4(3) + m5(surr=0) = 6 (not 9).
    assert by_team["frc7"].avg_rp == 6.0


def test_correlated_copula_signs_ties_psi_and_2026_nesting() -> None:
    rng = np.random.default_rng(12345)
    n_trials = 25_000

    # 1. Verify exact 2026 nesting (Supercharged <= Energized) + exact marginals.
    joint_2026 = _joint_with_params(
        {"rp_1": 0.65, "rp_2": 0.65, "rp_3": 0.25}, psi=0.35
    )
    entry_2026 = _build_copula_blocks(
        joint_2026, ("rp_1", "rp_2", "rp_3"), (("rp_1", "rp_2"),)
    )
    z_match = rng.standard_normal(n_trials)
    # Set rp_3 = 0.0 so total bonus RP directly reveals nested (rp_1, rp_2):
    # 0 -> neither, 1 -> rp_1 only, 2 -> both.
    q1, q2 = 0.60, 0.22
    bon_nested = _sample_side_bonus_rps(
        {"rp_1": q1, "rp_2": q2, "rp_3": 0.0}, z_match, entry_2026, rng
    )
    assert set(np.unique(bon_nested).tolist()).issubset({0, 1, 2})
    # Exact nested distribution: P(2) == q2, P(1) == q1 - q2, P(0) == 1 - q1.
    assert abs(float(np.mean(bon_nested == 2)) - q2) < 0.015
    assert abs(float(np.mean(bon_nested == 1)) - (q1 - q2)) < 0.015
    assert abs(float(np.mean(bon_nested == 0)) - (1.0 - q1)) < 0.015

    # Also verify impossible inversion (q2 > q1 input) is safely clamped to q1.
    bon_clamped = _sample_side_bonus_rps(
        {"rp_1": 0.20, "rp_2": 0.80, "rp_3": 0.0}, z_match, entry_2026, rng
    )
    assert float(np.mean(bon_clamped == 1)) == 0.0
    assert abs(float(np.mean(bon_clamped == 2)) - 0.20) < 0.015

    # 2. Verify Red (+Z_match) vs Blue (-Z_match) correlation signs & cross-alliance independence of psi.
    joint_corr = _joint_with_params({"rp_1": 0.75, "rp_2": 0.75}, psi=0.0)
    entry_corr = _build_copula_blocks(joint_corr, ("rp_1", "rp_2"), ())
    red_bon = _sample_side_bonus_rps(
        {"rp_1": 0.5, "rp_2": 0.5}, z_match, entry_corr, rng
    )
    blue_bon = _sample_side_bonus_rps(
        {"rp_1": 0.5, "rp_2": 0.5}, -z_match, entry_corr, rng
    )
    red_win_mask = z_match >= 0.0
    assert (
        float(red_bon[red_win_mask].mean())
        > float(red_bon[~red_win_mask].mean()) + 0.45
    )
    assert (
        float(blue_bon[~red_win_mask].mean())
        > float(blue_bon[red_win_mask].mean()) + 0.45
    )

    # 3. Verify positive within-alliance psi increases sum variance while Red & Blue stay independent.
    joint_psi = _joint_with_params({"rp_1": 0.0, "rp_2": 0.0}, psi=0.80)
    entry_psi = _build_copula_blocks(joint_psi, ("rp_1", "rp_2"), ())
    r_psi = _sample_side_bonus_rps({"rp_1": 0.5, "rp_2": 0.5}, z_match, entry_psi, rng)
    b_psi = _sample_side_bonus_rps({"rp_1": 0.5, "rp_2": 0.5}, -z_match, entry_psi, rng)
    # Independent Var(rp1 + rp2) = 0.25 + 0.25 = 0.50; positive psi=0.80 pushes Var > 0.75.
    assert float(np.var(r_psi)) > 0.75
    cross_corr = float(np.corrcoef(r_psi, b_psi)[0, 1])
    assert abs(cross_corr) < 0.03

    # 4. Verify negative psi (2-block season like 2022) decreases sum variance below 0.50.
    joint_neg = _joint_with_params({"rp_1": 0.0, "rp_2": 0.0}, psi=-0.80)
    entry_neg = _build_copula_blocks(joint_neg, ("rp_1", "rp_2"), ())
    r_neg = _sample_side_bonus_rps({"rp_1": 0.5, "rp_2": 0.5}, z_match, entry_neg, rng)
    assert float(np.var(r_neg)) < 0.25

    # 5. Verify 3-block season (2025) uses nonneg psi cleanly.
    joint_2025 = _joint_with_params(
        {"rp_1": 0.2, "rp_2": 0.3, "rp_3": 0.2}, psi=-0.4, psi_nonneg=0.50
    )
    entry_2025 = _build_copula_blocks(joint_2025, ("rp_1", "rp_2", "rp_3"), ())
    assert entry_2025[1] == pytest.approx(0.50)
    r_25 = _sample_side_bonus_rps(
        {"rp_1": 0.5, "rp_2": 0.5, "rp_3": 0.5}, z_match, entry_2025, rng
    )
    assert abs(float(np.mean(r_25)) - 1.5) < 0.03


def test_simulated_expected_rp_matches_coherent_rp_joint_pmf() -> None:
    """Simulated single-match mean RP matches CoherentRPJoint.pmf() expected value."""
    ev = _make_event("2026sim", 2026)
    m1 = _make_match(
        "2026sim", 2026, 1, ["frc1", "frc2", "frc3"], ["frc4", "frc5", "frc6"]
    )
    p_red = 0.68
    tie_prob = 0.06
    red_bonus: Dict[BonusRPKey, float] = {"rp_1": 0.72, "rp_2": 0.31, "rp_3": 0.44}
    blue_bonus: Dict[BonusRPKey, float] = {"rp_1": 0.48, "rp_2": 0.14, "rp_3": 0.29}

    joint = _joint_with_params({"rp_1": 0.45, "rp_2": 0.45, "rp_3": 0.20}, psi=0.25)
    red_pmf = joint.pmf(
        p_red,
        red_bonus,
        win_val=3,
        tie_val=1,
        nested_pairs=(("rp_1", "rp_2"),),
        pt_override=tie_prob,
    )
    blue_pmf = joint.pmf(
        1.0 - p_red,
        blue_bonus,
        win_val=3,
        tie_val=1,
        nested_pairs=(("rp_1", "rp_2"),),
        pt_override=tie_prob,
    )
    exp_red = float(red_pmf @ np.arange(len(red_pmf)))
    exp_blue = float(blue_pmf @ np.arange(len(blue_pmf)))

    preds: TMatchPredictions = {
        "qual": {
            m1.key_name: _make_pred(
                p_red=p_red,
                tie_prob=tie_prob,
                red_bonus=red_bonus,
                blue_bonus=blue_bonus,
            )
        },
        "playoff": {},
    }
    rankings, stats = simulate_ranking_predictions(
        ev,
        [m1],
        preds,
        rp_joint=joint,
        n_trials=20_000,
        rng=np.random.default_rng(7),
    )
    assert rankings is not None
    assert stats == {"last_played_match": None}
    by_team = dict(rankings)
    assert abs(by_team["frc1"].avg_rp - exp_red) < 0.05
    assert abs(by_team["frc4"].avg_rp - exp_blue) < 0.05
    # Exact tie probability creates trials with RP=1 (tie, 0 bonus) and max possible is 6.
    assert by_team["frc1"].min_rp == 0
    assert by_team["frc1"].max_rp == 6


def test_tie_boundaries_tiebreaker_ordering_and_deterministic_seeding() -> None:
    ev = _make_event("2027future", 2027)
    # 100% tie match with deterministic zero-variance scores breaks tie strictly by score.
    m1 = _make_match(
        "2027future", 2027, 1, ["frc10", "frc20", "frc30"], ["frc40", "frc50", "frc60"]
    )
    preds_tie: TMatchPredictions = {
        "qual": {
            m1.key_name: _make_pred(
                p_red=0.5,
                tie_prob=1.0,
                red_score=150.0,
                blue_score=100.0,
                red_var=0.0,
                blue_var=0.0,
                red_bonus={"rp_1": 1.0, "rp_2": 0.0, "rp_3": 0.0},
                blue_bonus={"rp_1": 1.0, "rp_2": 0.0, "rp_3": 0.0},
            )
        },
        "playoff": {},
    }
    rankings, _ = simulate_ranking_predictions(ev, [m1], preds_tie, n_trials=200)
    assert rankings is not None
    # Both sides get tie_rp(1) + rp_1(1) = 2 RP, but Red has higher tiebreaker score (150 > 100).
    assert [t for t, _ in rankings[:3]] == ["frc10", "frc20", "frc30"]
    assert [t for t, _ in rankings[3:]] == ["frc40", "frc50", "frc60"]
    for _, rp_pred in rankings:
        assert rp_pred.avg_rp == 2.0
        assert rp_pred.min_rp == 2
        assert rp_pred.max_rp == 2

    # Deterministic default seeding produces bit-exact results across repeated calls.
    preds_stoch: TMatchPredictions = {
        "qual": {
            m1.key_name: _make_pred(
                p_red=0.58,
                tie_prob=0.04,
                red_score=140.0,
                blue_score=125.0,
                red_bonus={"rp_1": 0.6, "rp_2": 0.3, "rp_3": 0.2},
                blue_bonus={"rp_1": 0.5, "rp_2": 0.2, "rp_3": 0.1},
            )
        },
        "playoff": {},
    }
    r_a, s_a = simulate_ranking_predictions(ev, [m1], preds_stoch, n_trials=500)
    r_b, s_b = simulate_ranking_predictions(ev, [m1], preds_stoch, n_trials=500)
    assert r_a == r_b
    assert s_a == s_b
    assert r_a is not None
    # Sum of avg_rank across T teams always equals T*(T+1)/2.
    assert sum(p.avg_rank for _, p in r_a) == pytest.approx(6 * 7 / 2)


def test_2021_offseason_fallback_and_full_event_performance() -> None:
    # 2021 maps cleanly via game_for_season -> 2020 (win_rp=2, 2 bonus RPs).
    ev21 = _make_event("2021off", 2021, EventType.OFFSEASON)
    m21 = _make_match(
        "2021off", 2021, 1, ["frc1", "frc2", "frc3"], ["frc4", "frc5", "frc6"]
    )
    preds21: TMatchPredictions = {
        "qual": {
            m21.key_name: _make_pred(
                p_red=1.0,
                tie_prob=0.0,
                red_bonus={"rp_1": 1.0, "rp_2": 1.0},
                blue_bonus={"rp_1": 0.0, "rp_2": 0.0},
            )
        },
        "playoff": {},
    }
    r21, _ = simulate_ranking_predictions(ev21, [m21], preds21, n_trials=100)
    assert r21 is not None
    by_team = dict(r21)
    assert by_team["frc1"].avg_rp == 4.0  # 2 win + 2 bonus
    assert by_team["frc4"].avg_rp == 0.0

    # Performance & invariance check: 42-team, 84-match unplayed 2026 event at 1000 trials.
    ev26 = _make_event("2026perf", 2026)
    all_teams = [f"frc{100 + i}" for i in range(42)]
    predictor = BPRPredictor()
    predictor.start_season(2026)
    matches: List[Match] = []
    qual_preds: Dict[MatchKey, MatchPrediction] = {}
    for m_num in range(1, 85):
        offset = (m_num * 6) % 42
        picks = [all_teams[(offset + k) % 42] for k in range(6)]
        m = _make_match("2026perf", 2026, m_num, picks[:3], picks[3:])
        matches.append(m)
        qual_preds[m.key_name] = predictor.predict_match(ev26, m)

    t0 = time.monotonic()
    rankings, stats = simulate_ranking_predictions(
        ev26,
        matches,
        {"qual": qual_preds, "playoff": {}},
        rp_joint=predictor.rp_joint,
        n_trials=1000,
    )
    elapsed = time.monotonic() - t0
    assert rankings is not None
    assert stats == {"last_played_match": None}
    assert len(rankings) == 42
    assert elapsed < 1.0  # Typically ~5-15 ms.
    assert sum(p.avg_rank for _, p in rankings) == pytest.approx(42 * 43 / 2)
    for _, pred in rankings:
        assert 1 <= pred.min_rank <= pred.median_rank <= pred.max_rank <= 42
        assert pred.min_rank <= pred.avg_rank <= pred.max_rank
        assert pred.min_rp <= pred.avg_rp <= pred.max_rp
