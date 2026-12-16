import datetime
import json
from typing import Any, Dict, List, Optional
from unittest.mock import patch

import pytest
from google.appengine.ext import ndb

from backend.common import storage
from backend.common.consts.alliance_color import AllianceColor
from backend.common.consts.comp_level import CompLevel
from backend.common.consts.event_type import EventType
from backend.common.models.event import Event
from backend.common.models.event_details import EventDetails
from backend.common.models.match import Match
from backend.common.predictions.bpr import BPR_MODEL_VERSION, BPRPredictor
from backend.common.predictions.runner import (
    compute_match_prediction_stats,
    MissingCheckpointError,
    PredictionRunner,
    sort_matches_for_replay,
)
from backend.common.predictions.storage import (
    has_season_updates_since,
    PredictionStorage,
)
from backend.common.predictions.types import (
    MatchPrediction,
    ShadowEventPredictions,
    TMatchPredictions,
)


def _seed_start_of_season(store: PredictionStorage, year: int) -> None:
    base = BPRPredictor()
    base.start_season(year)
    store.save_start_of_season(year, base)


def _put_event(
    event_key: str,
    year: int,
    event_type: EventType = EventType.REGIONAL,
    start_date: Optional[datetime.datetime] = None,
    end_date: Optional[datetime.datetime] = None,
) -> Event:
    sd = start_date or datetime.datetime(year, 3, 1)
    ed = end_date or (sd + datetime.timedelta(days=2))
    ev = Event(
        id=event_key,
        year=year,
        event_short=event_key[4:],
        event_type_enum=event_type,
        start_date=sd,
        end_date=ed,
    )
    ev.put()
    return ev


def _put_match(
    event_key: str,
    year: int,
    comp_level: CompLevel,
    set_number: int,
    match_number: int,
    red_teams: List[str],
    blue_teams: List[str],
    red_score: int = -1,
    blue_score: int = -1,
    breakdown: Optional[Dict[str, Any]] = None,
    actual_time: Optional[datetime.datetime] = None,
    scheduled_time: Optional[datetime.datetime] = None,
    post_result_time: Optional[datetime.datetime] = None,
    updated: Optional[datetime.datetime] = None,
    red_surrogates: Optional[List[str]] = None,
    blue_surrogates: Optional[List[str]] = None,
    red_dqs: Optional[List[str]] = None,
    blue_dqs: Optional[List[str]] = None,
) -> Match:
    suffix = (
        f"qm{match_number}"
        if comp_level == CompLevel.QM
        else f"{str(comp_level)}{set_number}m{match_number}"
    )
    alliances = {
        "red": {
            "teams": red_teams,
            "score": red_score,
            "surrogates": red_surrogates or [],
            "dqs": red_dqs or [],
        },
        "blue": {
            "teams": blue_teams,
            "score": blue_score,
            "surrogates": blue_surrogates or [],
            "dqs": blue_dqs or [],
        },
    }
    m = Match(
        id=f"{event_key}_{suffix}",
        event=ndb.Key(Event, event_key),
        year=year,
        comp_level=comp_level,
        set_number=set_number,
        match_number=match_number,
        alliances_json=json.dumps(alliances),
        score_breakdown_json=json.dumps(breakdown) if breakdown is not None else None,
        team_key_names=red_teams + blue_teams,
        actual_time=actual_time,
        time=scheduled_time,
        post_result_time=post_result_time,
    )
    m.put()
    if updated is not None:
        m.updated = updated
        # Persist explicit `updated` timestamp without letting auto_now clobber it.
        Match.updated._auto_now = False
        try:
            m.put()
        finally:
            Match.updated._auto_now = True
    return m


def _bd_2026(
    red_pts: int, blue_pts: int, r_en: bool = True, b_en: bool = False
) -> Dict[str, Any]:
    return {
        "red": {
            "totalPoints": red_pts,
            "energizedAchieved": r_en,
            "superchargedAchieved": False,
            "traversalAchieved": False,
        },
        "blue": {
            "totalPoints": blue_pts,
            "energizedAchieved": b_en,
            "superchargedAchieved": False,
            "traversalAchieved": False,
        },
    }


def test_sort_matches_for_replay_bo3_vs_double_elim_and_week0() -> None:
    # Pre-2023 BO3 playoffs sort round-by-round (qf1m1, qf2m1, qf1m2, qf2m2).
    ev22 = _put_event("2022test", 2022)
    m22 = [
        _put_match("2022test", 2022, CompLevel.QF, 2, 2, ["frc1"], ["frc2"], 10, 5),
        _put_match("2022test", 2022, CompLevel.QF, 1, 2, ["frc1"], ["frc2"], 10, 5),
        _put_match("2022test", 2022, CompLevel.QF, 2, 1, ["frc1"], ["frc2"], 10, 5),
        _put_match("2022test", 2022, CompLevel.QF, 1, 1, ["frc1"], ["frc2"], 10, 5),
    ]
    ordered_22 = sort_matches_for_replay({"2022test": ev22}, m22)
    assert [m.key_name for m in ordered_22] == [
        "2022test_qf1m1",
        "2022test_qf2m1",
        "2022test_qf1m2",
        "2022test_qf2m2",
    ]

    # 2023+ double-elim playoffs sort set-by-set (sf1m1, sf1m2 replay, sf2m1, f1m1).
    ev26 = _put_event("2026test", 2026)
    ev_w0 = _put_event(
        "2026week0",
        2026,
        event_type=EventType.PRESEASON,
        start_date=datetime.datetime(2026, 2, 14),
        end_date=datetime.datetime(2026, 2, 14),
    )
    m26 = [
        _put_match(
            "2026test",
            2026,
            CompLevel.F,
            1,
            1,
            ["frc1"],
            ["frc2"],
            10,
            5,
            actual_time=datetime.datetime(2026, 3, 2, 15, 0),
        ),
        _put_match(
            "2026test",
            2026,
            CompLevel.SF,
            2,
            1,
            ["frc1"],
            ["frc2"],
            10,
            5,
            actual_time=datetime.datetime(2026, 3, 2, 14, 0),
        ),
        _put_match(
            "2026test",
            2026,
            CompLevel.SF,
            1,
            2,
            ["frc1"],
            ["frc2"],
            10,
            5,
            actual_time=datetime.datetime(2026, 3, 2, 13, 30),
        ),
        _put_match(
            "2026test",
            2026,
            CompLevel.SF,
            1,
            1,
            ["frc1"],
            ["frc2"],
            10,
            5,
            actual_time=datetime.datetime(2026, 3, 2, 13, 0),
        ),
        # Even if week0 had a later timestamp, week0_rank=0 puts it before official events.
        _put_match(
            "2026week0",
            2026,
            CompLevel.QM,
            1,
            1,
            ["frc1"],
            ["frc2"],
            10,
            5,
            actual_time=datetime.datetime(2026, 3, 5, 12, 0),
        ),
    ]
    ordered_26 = sort_matches_for_replay({"2026test": ev26, "2026week0": ev_w0}, m26)
    assert [m.key_name for m in ordered_26] == [
        "2026week0_qm1",
        "2026test_sf1m1",
        "2026test_sf1m2",
        "2026test_sf2m1",
        "2026test_f1m1",
    ]


def test_sort_matches_for_replay_timed_running_max_and_ignores_post_result_time() -> (
    None
):
    ev_a = _put_event("2026eva", 2026)
    ev_b = _put_event("2026evb", 2026)
    # Match qm2 in eva has an earlier timestamp than qm1 (clock glitch):
    # running-max must preserve qm1 -> qm2 bracket order inside eva,
    # and post_result_time must never affect sort order.
    m_a1 = _put_match(
        "2026eva",
        2026,
        CompLevel.QM,
        1,
        1,
        ["frc1"],
        ["frc2"],
        10,
        5,
        actual_time=datetime.datetime(2026, 3, 1, 10, 0),
        post_result_time=datetime.datetime(2026, 3, 1, 20, 0),
    )
    m_a2 = _put_match(
        "2026eva",
        2026,
        CompLevel.QM,
        1,
        2,
        ["frc1"],
        ["frc2"],
        10,
        5,
        actual_time=datetime.datetime(2026, 3, 1, 9, 0),
    )
    m_b1 = _put_match(
        "2026evb",
        2026,
        CompLevel.QM,
        1,
        1,
        ["frc3"],
        ["frc4"],
        10,
        5,
        scheduled_time=datetime.datetime(2026, 3, 1, 11, 0),
    )
    ordered = sort_matches_for_replay(
        {"2026eva": ev_a, "2026evb": ev_b}, [m_b1, m_a2, m_a1]
    )
    assert [m.key_name for m in ordered] == [
        "2026eva_qm1",
        "2026eva_qm2",
        "2026evb_qm1",
    ]


def test_sort_matches_for_replay_untimed_spread_across_event_window() -> None:
    ev_early = _put_event(
        "2010early",
        2010,
        start_date=datetime.datetime(2010, 3, 4),
        end_date=datetime.datetime(2010, 3, 6),
    )
    ev_late = _put_event(
        "2010late",
        2010,
        start_date=datetime.datetime(2010, 3, 11),
        end_date=datetime.datetime(2010, 3, 13),
    )
    m_e1 = _put_match("2010early", 2010, CompLevel.QM, 1, 1, ["frc1"], ["frc2"], 10, 5)
    m_e2 = _put_match("2010early", 2010, CompLevel.QM, 1, 2, ["frc1"], ["frc2"], 10, 5)
    m_l1 = _put_match("2010late", 2010, CompLevel.QM, 1, 1, ["frc3"], ["frc4"], 10, 5)
    ordered = sort_matches_for_replay(
        {"2010early": ev_early, "2010late": ev_late}, [m_l1, m_e2, m_e1]
    )
    assert [m.key_name for m in ordered] == [
        "2010early_qm1",
        "2010early_qm2",
        "2010late_qm1",
    ]


def test_compute_match_prediction_stats_empty_level_ties_and_all_errors() -> None:
    ev = _put_event("2026stat", 2026)
    # Match 1: Red wins (predicted Red at 0.8 -> correct).
    m1 = _put_match(
        "2026stat",
        2026,
        CompLevel.QM,
        1,
        1,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
        120,
        80,
        _bd_2026(120, 80, r_en=True, b_en=False),
    )
    # Match 2: Blue wins (predicted Red at 0.6 -> WRONG! Score errors must STILL be counted).
    m2 = _put_match(
        "2026stat",
        2026,
        CompLevel.QM,
        1,
        2,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
        90,
        110,
        _bd_2026(90, 110, r_en=False, b_en=True),
    )
    # Match 3: Tie (predicted Red at 0.6 -> y_win=0.5 in win_loss Brier).
    m3 = _put_match(
        "2026stat",
        2026,
        CompLevel.QM,
        1,
        3,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
        100,
        100,
        _bd_2026(100, 100, r_en=False, b_en=False),
    )
    # Unplayed playoff match -> playoff level has 0 played matches!
    m_po = _put_match(
        "2026stat",
        2026,
        CompLevel.SF,
        1,
        1,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
    )

    mp: TMatchPredictions = {
        "qual": {
            m1.key_name: MatchPrediction(
                winning_alliance=AllianceColor.RED,
                prob=0.8,
                tie_prob=0.01,
                red={
                    "score": 110.0,
                    "score_var": 50.0,
                    "prob_rp_1": 0.9,
                    "prob_rp_2": 0.1,
                    "prob_rp_3": 0.2,
                },
                blue={
                    "score": 90.0,
                    "score_var": 50.0,
                    "prob_rp_1": 0.2,
                    "prob_rp_2": 0.05,
                    "prob_rp_3": 0.1,
                },
            ),
            m2.key_name: MatchPrediction(
                winning_alliance=AllianceColor.RED,
                prob=0.6,
                tie_prob=0.02,
                red={
                    "score": 110.0,
                    "score_var": 50.0,
                    "prob_rp_1": 0.5,
                    "prob_rp_2": 0.1,
                    "prob_rp_3": 0.2,
                },
                blue={
                    "score": 90.0,
                    "score_var": 50.0,
                    "prob_rp_1": 0.5,
                    "prob_rp_2": 0.1,
                    "prob_rp_3": 0.2,
                },
            ),
            m3.key_name: MatchPrediction(
                winning_alliance=AllianceColor.RED,
                prob=0.6,
                tie_prob=0.05,
                red={
                    "score": 100.0,
                    "score_var": 50.0,
                    "prob_rp_1": 0.3,
                    "prob_rp_2": 0.1,
                    "prob_rp_3": 0.1,
                },
                blue={
                    "score": 100.0,
                    "score_var": 50.0,
                    "prob_rp_1": 0.3,
                    "prob_rp_2": 0.1,
                    "prob_rp_3": 0.1,
                },
            ),
        },
        "playoff": {
            m_po.key_name: MatchPrediction(
                winning_alliance=AllianceColor.RED,
                prob=0.7,
                tie_prob=0.0,
                red={"score": 120.0, "score_var": 50.0},
                blue={"score": 100.0, "score_var": 50.0},
            )
        },
    }

    stats = compute_match_prediction_stats(ev, [m1, m2, m3, m_po], mp)
    # Empty playoff level must have brier_scores == {} (never {"win_loss": None}).
    assert stats["playoff"]["brier_scores"] == {}
    assert stats["playoff"]["wl_accuracy"] is None
    assert stats["playoff"]["err_mean"] is None

    # Qual score differences across ALL 3 played matches:
    # m1: |120-110|=10, |80-90|=10; m2 (incorrect pick!): |90-110|=20, |110-90|=20; m3: 0, 0
    # Mean = (10 + 10 + 20 + 20 + 0 + 0) / 6 = 10.0.
    assert stats["qual"]["err_mean"] is not None
    assert abs(stats["qual"]["err_mean"] - 10.0) < 1e-9
    # Win/loss Brier uses 0.5 for tie: ((0.8-1)^2 + (0.6-0)^2 + (0.6-0.5)^2) / 3 = (0.04 + 0.36 + 0.01)/3.
    expected_wl_brier = (0.04 + 0.36 + 0.01) / 3.0
    assert abs(stats["qual"]["brier_scores"]["win_loss"] - expected_wl_brier) < 1e-9
    assert set(stats["qual"]["brier_scores"].keys()) == {
        "win_loss",
        "rp_1",
        "rp_2",
        "rp_3",
    }

    # Verify 2016 playoff bonus Brier keys are scored while 2026 playoff skips them.
    ev16 = _put_event("2016stat", 2016)
    m16_po = _put_match(
        "2016stat",
        2016,
        CompLevel.QF,
        1,
        1,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
        100,
        70,
        {
            "red": {"teleopDefensesBreached": True, "teleopTowerCaptured": False},
            "blue": {"teleopDefensesBreached": False, "teleopTowerCaptured": False},
        },
    )
    mp16: TMatchPredictions = {
        "qual": {},
        "playoff": {
            m16_po.key_name: MatchPrediction(
                winning_alliance=AllianceColor.RED,
                prob=0.8,
                tie_prob=0.0,
                red={
                    "score": 95.0,
                    "score_var": 50.0,
                    "prob_rp_1": 0.9,
                    "prob_rp_2": 0.2,
                },
                blue={
                    "score": 75.0,
                    "score_var": 50.0,
                    "prob_rp_1": 0.1,
                    "prob_rp_2": 0.1,
                },
            )
        },
    }
    stats16 = compute_match_prediction_stats(ev16, [m16_po], mp16)
    assert stats16["qual"]["brier_scores"] == {}
    assert set(stats16["playoff"]["brier_scores"].keys()) == {
        "win_loss",
        "rp_1",
        "rp_2",
    }

    m26_po_played = _put_match(
        "2026stat",
        2026,
        CompLevel.SF,
        1,
        2,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
        130,
        100,
        _bd_2026(130, 100),
    )
    mp26_po: TMatchPredictions = {
        "qual": {},
        "playoff": {
            m26_po_played.key_name: MatchPrediction(
                winning_alliance=AllianceColor.RED,
                prob=0.75,
                tie_prob=0.0,
                red={"score": 125.0, "score_var": 50.0},
                blue={"score": 105.0, "score_var": 50.0},
            )
        },
    }
    stats26_po = compute_match_prediction_stats(ev, [m26_po_played], mp26_po)
    assert set(stats26_po["playoff"]["brier_scores"].keys()) == {"win_loss"}


def test_week0_scale_only_warmup() -> None:
    store = PredictionStorage()
    _seed_start_of_season(store, 2026)
    runner = PredictionRunner(storage=store)

    _put_event(
        "2026week0",
        2026,
        event_type=EventType.PRESEASON,
        start_date=datetime.datetime(2026, 2, 14),
        end_date=datetime.datetime(2026, 2, 14),
    )
    _put_event(
        "2026off",
        2026,
        event_type=EventType.OFFSEASON,
        start_date=datetime.datetime(2026, 10, 10),
        end_date=datetime.datetime(2026, 10, 12),
    )
    _put_event(
        "2026reg",
        2026,
        event_type=EventType.REGIONAL,
        start_date=datetime.datetime(2026, 3, 1),
        end_date=datetime.datetime(2026, 3, 3),
    )

    _put_match(
        "2026week0",
        2026,
        CompLevel.QM,
        1,
        1,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
        160,
        140,
        actual_time=datetime.datetime(2026, 2, 14, 15, 0),
    )
    _put_match(
        "2026reg",
        2026,
        CompLevel.QM,
        1,
        1,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
        150,
        120,
        _bd_2026(150, 120),
        actual_time=datetime.datetime(2026, 3, 1, 15, 0),
    )
    _put_match(
        "2026off",
        2026,
        CompLevel.QM,
        1,
        1,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
        180,
        100,
        _bd_2026(180, 100),
        actual_time=datetime.datetime(2026, 10, 10, 15, 0),
    )

    res = runner.run_season_replay(2026)
    assert res.week0_ingested is True
    assert res.events_emitted == 1  # Only 2026reg; never 2026week0 or 2026off.
    assert store.load_shadow_event(2026, "2026week0") is None
    assert store.load_shadow_event(2026, "2026off") is None
    ev_shadow = store.load_shadow_event(2026, "2026reg")
    assert ev_shadow is not None
    assert ev_shadow["ranking_predictions"] is not None
    assert len(ev_shadow["ranking_predictions"]) == 6
    assert ev_shadow["ranking_prediction_stats"] == {"last_played_match": "2026reg_qm1"}


def test_rebuild_skips_empty_2021_without_double_decay() -> None:
    store = PredictionStorage()
    _seed_start_of_season(store, 2020)
    runner = PredictionRunner(storage=store)

    ev20 = _put_event("2020reg", 2020)
    # 2021 has only an empty REMOTE event (0 matches).
    _put_event("2021rem", 2021, event_type=EventType.REMOTE)
    ev22 = _put_event("2022reg", 2022)

    m20 = _put_match(
        "2020reg",
        2020,
        CompLevel.QM,
        1,
        1,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
        110,
        85,
        {
            "red": {
                "totalPoints": 110,
                "shieldEnergizedRankingPoint": True,
                "shieldOperationalRankingPoint": False,
                "stage3Activated": True,
            },
            "blue": {
                "totalPoints": 85,
                "shieldEnergizedRankingPoint": False,
                "shieldOperationalRankingPoint": False,
                "stage3Activated": False,
            },
        },
    )
    m22 = _put_match(
        "2022reg",
        2022,
        CompLevel.QM,
        1,
        1,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
        95,
        70,
        {
            "red": {
                "totalPoints": 95,
                "cargoBonusRankingPoint": True,
                "hangarBonusRankingPoint": False,
            },
            "blue": {
                "totalPoints": 70,
                "cargoBonusRankingPoint": False,
                "hangarBonusRankingPoint": False,
            },
        },
    )

    assert runner.find_next_nonempty_season(2020, 2022) == 2022

    # Run rebuild for 2020 advancing directly to 2022 (skipping empty 2021).
    res20 = runner.run_rebuild_season(2020, next_year=2022)
    assert res20.skipped_empty is False
    assert res20.next_checkpoint_year == 2022

    # Verify start_of_2022 matches direct 2020 -> 2022 transition with ZERO 2021 double-decay!
    ref = BPRPredictor()
    ref.start_season(2020)
    ref.update(ev20, m20)
    ref.end_season(2020)
    ref.start_season(2022)

    loaded_2022 = store.load_start_of_season(2022)
    assert loaded_2022 is not None
    assert loaded_2022.predict_match(ev22, m22) == ref.predict_match(ev22, m22)

    # Calling run_rebuild_season(2021, next_year=2022) skips cleanly without overwriting start_of_2022.
    res21 = runner.run_rebuild_season(2021, next_year=2022)
    assert res21.skipped_empty is True
    assert res21.next_checkpoint_year is None

    # Rebuilding 2022 -> 2023 writes start_of_2023 directly.
    res22 = runner.run_rebuild_season(2022, next_year=2023)
    assert res22.next_checkpoint_year == 2023
    assert store.load_start_of_season(2023) is not None


def test_shadow_summary_compares_legacy_and_payload_under_1mib() -> None:
    store = PredictionStorage()
    _seed_start_of_season(store, 2026)
    runner = PredictionRunner(storage=store)
    _put_event("2026big", 2026)

    # Seed 120 matches (typical regional/district event) and legacy EventDetails.predictions.
    legacy_qual: Dict[str, Any] = {}
    teams = [f"frc{100 + i}" for i in range(40)]
    for i in range(1, 121):
        r = [teams[(3 * i + j) % 40] for j in range(3)]
        b = [teams[(3 * i + j + 10) % 40] for j in range(3)]
        r_score = 130 if i % 2 == 1 else 90
        b_score = 90 if i % 2 == 1 else 130
        m = _put_match(
            "2026big",
            2026,
            CompLevel.QM,
            1,
            i,
            r,
            b,
            r_score,
            b_score,
            _bd_2026(r_score, b_score),
            actual_time=datetime.datetime(2026, 3, 1, 9, 0)
            + datetime.timedelta(minutes=7 * i),
        )
        legacy_qual[m.key_name] = {
            "winning_alliance": "red",
            "prob": 0.55,
            "red": {"score": 100.0, "score_var": 400.0},
            "blue": {"score": 100.0, "score_var": 400.0},
        }
    EventDetails(
        id="2026big",
        predictions={
            "match_predictions": {"qual": legacy_qual, "playoff": {}},
        },
    ).put()

    res = runner.run_season_replay(2026)
    assert res.events_emitted == 1
    assert (
        0 < res.max_payload_bytes < 512_000
    )  # Well under Datastore's 1 MiB entity limit!
    assert res.summary_path == store.shadow_summary_path(2026)

    summary = store.load_shadow_summary(2026)
    assert summary is not None
    assert summary["year"] == 2026
    assert summary["model_version"] == BPR_MODEL_VERSION
    assert summary["num_events"] == 1
    assert summary["num_events_with_legacy"] == 1
    assert summary["bpr"]["num_qual_matches"] == 120
    assert summary["legacy"]["num_qual_matches"] == 120
    assert summary["delta_bpr_minus_legacy"]["win_brier"] is not None

    # Nightly dirty check uses summary.json generated_utc: False right after replay, True after newer update.
    assert has_season_updates_since(store, 2026) is False
    _put_match(
        "2026big",
        2026,
        CompLevel.QM,
        1,
        121,
        teams[:3],
        teams[3:6],
        updated=datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        + datetime.timedelta(minutes=5),
    )
    assert has_season_updates_since(store, 2026) is True


def test_missing_or_incompatible_start_of_season_fails_loudly_without_overwriting() -> (
    None
):
    store = PredictionStorage()
    runner = PredictionRunner(storage=store)
    _put_event("2026chk", 2026)
    _put_match(
        "2026chk",
        2026,
        CompLevel.QM,
        1,
        1,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
        120,
        90,
        _bd_2026(120, 90),
    )

    # Missing start_of_2026 must fail loudly and NOT emit shadow outputs.
    with pytest.raises(MissingCheckpointError):
        runner.run_season_replay(2026)
    assert store.load_shadow_summary(2026) is None

    # Major NumPy mismatch on start_of_2026 also fails loudly.
    _seed_start_of_season(store, 2026)
    m_path = store.start_of_season_manifest_path(2026)
    raw_m = storage.read(m_path)
    assert raw_m is not None
    data = json.loads(raw_m.decode("utf-8"))
    data["numpy_version"] = "99.0.0"
    storage.write(
        m_path, json.dumps(data).encode("utf-8"), content_type="application/json"
    )
    with pytest.raises(MissingCheckpointError):
        runner.run_season_replay(2026)
    assert store.load_shadow_summary(2026) is None

    # Minor NumPy drift within same major version still loads and succeeds.
    data["numpy_version"] = "2.0.0"
    storage.write(
        m_path, json.dumps(data).encode("utf-8"), content_type="application/json"
    )
    res = runner.run_season_replay(2026)
    assert res.matches_ingested == 1
    assert res.error_count == 0
    assert store.load_shadow_summary(2026) is not None

    # Base year 2002 is allowed to cold-start and loads start_of_2002 at most once.
    _put_event("2002base", 2002)
    _put_match(
        "2002base",
        2002,
        CompLevel.QM,
        1,
        1,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
        50,
        40,
    )
    with patch.object(
        store, "load_start_of_season", wraps=store.load_start_of_season
    ) as spy_load:
        res02 = runner.run_rebuild_season(2002, next_year=2003)
    assert res02.matches_ingested == 1
    assert spy_load.call_count == 1


def test_poison_match_isolated_and_nan_rejected() -> None:
    store = PredictionStorage()
    _seed_start_of_season(store, 2026)
    runner = PredictionRunner(storage=store)
    _put_event("2026pois", 2026)
    t0 = datetime.datetime(2026, 3, 8, 12, 0, 0)
    for i in (1, 2, 3):
        _put_match(
            "2026pois",
            2026,
            CompLevel.QM,
            1,
            i,
            ["frc1", "frc2", "frc3"],
            ["frc4", "frc5", "frc6"],
            120 + i,
            90,
            _bd_2026(120 + i, 90),
            actual_time=t0 + datetime.timedelta(minutes=5 * i),
            updated=t0 + datetime.timedelta(minutes=5 * i),
        )

    real_predict = BPRPredictor.predict_match

    def flaky_predict(
        self_pred: BPRPredictor, event: Event, match: Match
    ) -> MatchPrediction:
        if match.key_name == "2026pois_qm2":
            raise ValueError("simulated malformed match")
        return real_predict(self_pred, event, match)

    with patch.object(BPRPredictor, "predict_match", flaky_predict):
        replay_res = runner.run_season_replay(
            2026, now_utc=t0 + datetime.timedelta(hours=1)
        )

    # Replay isolates qm2's read-only prediction failure (without leaking end-of-season
    # state in _build_event_predictions), still ingests all 3 matches, and refreshes start_of_2027.
    assert replay_res.matches_ingested == 3
    assert replay_res.events_emitted == 1
    assert replay_res.error_count == 1
    assert replay_res.next_checkpoint_year == 2027
    assert store.load_start_of_season(2027) is not None
    ev_shadow = store.load_shadow_event(2026, "2026pois")
    assert ev_shadow is not None
    assert "2026pois_qm2" not in ev_shadow["match_predictions"]["qual"]

    # An exception inside update() must fail fast instead of persisting torn/half-mutated state.
    store_fail = PredictionStorage(model_version="bpr_test_update_fail")
    _seed_start_of_season(store_fail, 2026)
    runner_fail = PredictionRunner(
        storage=store_fail, model_version="bpr_test_update_fail"
    )
    real_update = BPRPredictor.update

    def flaky_update(self_pred: BPRPredictor, event: Event, match: Match) -> None:
        if match.key_name == "2026pois_qm2":
            raise ValueError("simulated update failure")
        real_update(self_pred, event, match)

    with (
        patch.object(BPRPredictor, "update", flaky_update),
        pytest.raises(ValueError, match="simulated update failure"),
    ):
        runner_fail.run_season_replay(2026, now_utc=t0 + datetime.timedelta(hours=1))
    assert store_fail.load_shadow_summary(2026) is None
    assert store_fail.load_start_of_season(2027) is None

    # _emit_event_predictions rejects synthetic NaN loudly via strict allow_nan=False JSON
    # (never rewriting NaN to 0.0).
    bad_ev = ShadowEventPredictions(
        model_version=BPR_MODEL_VERSION,
        match_predictions={
            "qual": {
                "2026pois_qm1": MatchPrediction(
                    winning_alliance=AllianceColor.RED,
                    prob=float("nan"),
                    tie_prob=0.0,
                    red={"score": 100.0, "score_var": 50.0},
                    blue={"score": 90.0, "score_var": 50.0},
                )
            },
            "playoff": {},
        },
        match_prediction_stats=None,
        stat_mean_vars=None,
        ranking_predictions=None,
        ranking_prediction_stats=None,
    )
    with pytest.raises(ValueError):
        runner._emit_event_predictions(2026, "2026nan", bad_ev)

    # End-to-end check: a NaN returned by predict_match is dropped (not rewritten to 0.0)
    # and counted as an error, while valid matches remain intact.
    def nan_predict(
        self_pred: BPRPredictor, event: Event, match: Match
    ) -> MatchPrediction:
        p = real_predict(self_pred, event, match)
        if match.key_name == "2026pois_qm1":
            p["red"]["score_var"] = float("nan")
        return p

    with patch.object(BPRPredictor, "predict_match", nan_predict):
        nan_replay = runner.run_season_replay(
            2026, now_utc=t0 + datetime.timedelta(hours=3)
        )
    assert nan_replay.error_count == 1
    assert store.load_shadow_summary(2026) is not None
    nan_ev = store.load_shadow_event(2026, "2026pois")
    assert nan_ev is not None
    assert "2026pois_qm1" not in nan_ev["match_predictions"]["qual"]
    assert "2026pois_qm2" in nan_ev["match_predictions"]["qual"]
    assert "2026pois_qm3" in nan_ev["match_predictions"]["qual"]


def test_empty_start_year_carries_checkpoint_forward() -> None:
    # Rebuilding from an empty 2002 still persists start_of_2003 so 2003 can proceed.
    store = PredictionStorage()
    runner = PredictionRunner(storage=store)
    res02 = runner.run_rebuild_season(2002, next_year=2003)
    assert res02.skipped_empty is True
    assert res02.next_checkpoint_year == 2003
    assert store.load_start_of_season(2003) is not None

    _put_event("2003reg", 2003)
    _put_match(
        "2003reg",
        2003,
        CompLevel.QM,
        1,
        1,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
        60,
        40,
    )
    res03 = runner.run_rebuild_season(2003, next_year=2004)
    assert res03.matches_ingested == 1
    assert store.load_start_of_season(2004) is not None

    # Pre-2016 warmup seasons must never waste CPU calling predict_match().
    with patch.object(
        BPRPredictor,
        "predict_match",
        side_effect=AssertionError("predict_match must not run for warmup years"),
    ):
        res03_again = runner.run_rebuild_season(2003, next_year=2004)
    assert res03_again.matches_ingested == 1


def test_systemic_failure_gcs_error_and_corrupt_legacy_handling() -> None:
    store = PredictionStorage()
    _seed_start_of_season(store, 2026)
    runner = PredictionRunner(storage=store)
    _put_event("2026saf", 2026)
    _put_match(
        "2026saf",
        2026,
        CompLevel.QM,
        1,
        1,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
        130,
        90,
        _bd_2026(130, 90),
    )
    _put_match(
        "2026saf",
        2026,
        CompLevel.QM,
        1,
        2,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
        110,
        100,
        _bd_2026(110, 100),
    )

    # 1. Systemic failures (update() exception OR all predict_match() failing) abort loudly
    #    and write neither summary nor start_of_2027.
    with (
        patch.object(BPRPredictor, "update", side_effect=RuntimeError("broken state")),
        pytest.raises(RuntimeError, match="broken state"),
    ):
        runner.run_season_replay(2026)
    assert store.load_shadow_summary(2026) is None
    assert store.load_start_of_season(2027) is None

    with (
        patch.object(
            BPRPredictor, "predict_match", side_effect=RuntimeError("broken predict")
        ),
        pytest.raises(RuntimeError, match="systemic prediction errors"),
    ):
        runner.run_season_replay(2026)
    assert store.load_shadow_summary(2026) is None
    assert store.load_start_of_season(2027) is None

    # 2. Transient GCS write failure on shadow event OR next-season checkpoint propagates
    #    without writing summary.json, so Cloud Tasks retry sees the season as still dirty.
    with (
        patch.object(
            store, "save_shadow_event", side_effect=OSError("simulated GCS 503")
        ),
        pytest.raises(OSError, match="simulated GCS 503"),
    ):
        runner.run_season_replay(2026)
    assert store.load_shadow_summary(2026) is None

    with (
        patch.object(
            store,
            "save_start_of_season",
            side_effect=OSError("simulated checkpoint GCS 503"),
        ),
        pytest.raises(OSError, match="simulated checkpoint GCS 503"),
    ):
        runner.run_season_replay(2026)
    assert store.load_shadow_summary(2026) is None
    assert has_season_updates_since(store, 2026) is True

    # Missing start_of_{year} during run_season_replay fails fast before querying events/matches.
    runner_no_fetch = PredictionRunner(
        storage=store,
        fetch_season_events_fn=lambda _y: (_ for _ in ()).throw(
            AssertionError("should fail fast before fetching season events")
        ),
    )
    with pytest.raises(MissingCheckpointError):
        runner_no_fetch.run_season_replay(2025)

    # 3. Corrupt historical legacy EventDetails (None/NaN/missing prob) never crashes replay
    #    and keeps bpr_matched and legacy evaluated on the exact same valid match subset.
    EventDetails(
        id="2026saf",
        predictions={
            "match_predictions": {
                "qual": {
                    "2026saf_qm1": {
                        "winning_alliance": "red",
                        "prob": None,
                        "red": {"score": float("nan")},
                        "blue": {"score": None},
                    },
                    "2026saf_qm2": {
                        "winning_alliance": "red",
                        "prob": 0.6,
                        "red": {"score": 100.0},
                        "blue": {"score": 95.0},
                    },
                },
                "playoff": {},
            }
        },
    ).put()

    ok_res = runner.run_season_replay(2026)
    assert ok_res.events_emitted == 1
    assert ok_res.next_checkpoint_year == 2027
    summary = store.load_shadow_summary(2026)
    assert summary is not None
    assert summary["bpr"]["num_matches"] == 2
    assert summary["bpr_matched"]["num_matches"] == 1
    assert summary["legacy"]["num_matches"] == 1
    assert (
        summary["legacy"]["win_brier"] is not None
        and summary["legacy"]["win_brier"] > 0.0
    )
    assert (
        summary["legacy"]["score_mae"] is not None
        and summary["legacy"]["score_mae"] > 0.0
    )


def test_week0_only_preseason_skips_cleanly_without_writing_checkpoint() -> None:
    store = PredictionStorage()
    _seed_start_of_season(store, 2026)
    runner = PredictionRunner(storage=store)
    _put_event(
        "2026week0",
        2026,
        event_type=EventType.PRESEASON,
        start_date=datetime.datetime(2026, 2, 14),
        end_date=datetime.datetime(2026, 2, 14),
    )
    _put_match(
        "2026week0",
        2026,
        CompLevel.QM,
        1,
        1,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
        140,
        120,
    )
    res = runner.run_season_replay(2026)
    assert res.skipped_empty is True
    assert res.next_checkpoint_year is None
    assert store.load_start_of_season(2027) is None


def test_replay_populates_ranking_predictions_for_mixed_and_omits_for_playoff_only() -> (
    None
):
    store = PredictionStorage()
    _seed_start_of_season(store, 2026)
    runner = PredictionRunner(storage=store)

    _put_event("2026mix", 2026, start_date=datetime.datetime(2026, 3, 1))
    _put_event(
        "2026cmptx",
        2026,
        event_type=EventType.CMP_FINALS,
        start_date=datetime.datetime(2026, 4, 18),
    )

    # 2026mix: qm1 played, qm2 unplayed -> stochastic ranking simulation.
    _put_match(
        "2026mix",
        2026,
        CompLevel.QM,
        1,
        1,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
        160,
        100,
        _bd_2026(160, 100),
        actual_time=datetime.datetime(2026, 3, 1, 15, 0),
    )
    _put_match(
        "2026mix",
        2026,
        CompLevel.QM,
        1,
        2,
        ["frc1", "frc4", "frc5"],
        ["frc2", "frc3", "frc6"],
        -1,
        -1,
        scheduled_time=datetime.datetime(2026, 3, 1, 16, 0),
    )
    # 2026cmptx: playoff-only Einstein event -> no qual ranking predictions.
    _put_match(
        "2026cmptx",
        2026,
        CompLevel.F,
        1,
        1,
        ["frc1", "frc2", "frc3"],
        ["frc4", "frc5", "frc6"],
        200,
        175,
        _bd_2026(200, 175),
        actual_time=datetime.datetime(2026, 4, 18, 19, 0),
    )

    res = runner.run_season_replay(2026)
    assert res.events_emitted == 2
    assert res.error_count == 0

    mix_shadow = store.load_shadow_event(2026, "2026mix")
    assert mix_shadow is not None
    assert mix_shadow["ranking_prediction_stats"] == {
        "last_played_match": "2026mix_qm1"
    }
    rp_list = mix_shadow["ranking_predictions"]
    assert rp_list is not None
    assert len(rp_list) == 6
    # Round-tripped through JSON as [team_key, [avg_rank, min_rank, median_rank, max_rank, avg_rp, min_rp, max_rp]].
    for team_key, stats in rp_list:
        assert team_key.startswith("frc")
        assert len(stats) == 7
        assert 1 <= stats[1] <= stats[2] <= stats[3] <= 6
        assert stats[5] <= stats[4] <= stats[6]
    # frc1..frc3 won qm1 (4 RP from win+energized) so their min_rp >= 4.
    by_team = {team: stats for team, stats in rp_list}
    assert by_team["frc1"][5] >= 4
    assert by_team["frc4"][5] >= 0

    cmp_shadow = store.load_shadow_event(2026, "2026cmptx")
    assert cmp_shadow is not None
    assert cmp_shadow["ranking_predictions"] is None
    assert cmp_shadow["ranking_prediction_stats"] is None
