"""Mathematical, symmetry, exact-solver, OOD, and TBA-boundary invariant tests for BPR v7."""

from __future__ import annotations

import dataclasses
import datetime
import inspect
import itertools
import json
import math
import pickle
from typing import Any, Dict, Optional, Sequence

import numpy as np
import pytest
from google.appengine.ext import ndb

from backend.common.consts.alliance_color import AllianceColor
from backend.common.consts.comp_level import CompLevel
from backend.common.consts.event_type import EventType
from backend.common.game_specific.registry import get_game
from backend.common.models.event import Event
from backend.common.models.match import Match
from backend.common.predictions.bpr import BPR_MODEL_VERSION, BPRPredictor, BPRPrior
from backend.common.predictions.bpr.bonus import (
    _BinaryCopulaRho,
    _bivar_orthant,
    _EventKalmanFilter,
    BonusModel,
    CoherentRPJoint,
    ResidualSumChannel,
)
from backend.common.predictions.bpr.graph import (
    BradleyTerryGraph,
    MarkovFactorGraph,
    smooth_rank_weights,
)
from backend.common.predictions.bpr.rulebook import robot_points, rule_met
from backend.common.predictions.types import MatchPrediction, ScoreGMM


def _utc_dt(ts: Optional[int]) -> Optional[datetime.datetime]:
    if ts is None:
        return None
    return datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc).replace(
        tzinfo=None
    )


def _event(
    ek: str,
    year: int = 2024,
    ev_type: int = int(EventType.REGIONAL),
) -> Event:
    ev = Event(
        id=ek,
        year=year,
        event_short=ek[4:],
        event_type_enum=ev_type,
        name=ek,
    )
    ev.put()
    return ev


def _match(
    mk: str,
    ek: str,
    red: Sequence[str],
    blue: Sequence[str],
    red_score: int = -1,
    blue_score: int = -1,
    comp_level: CompLevel = CompLevel.QM,
    set_number: int = 1,
    match_number: int = 1,
    year: int = 2024,
    scheduled_ts: Optional[int] = 1710000000,
    actual_ts: Optional[int] = 1710000000,
    post_result_ts: Optional[int] = None,
    bd_r: Optional[Dict[str, Any]] = None,
    bd_b: Optional[Dict[str, Any]] = None,
    red_dqs: Sequence[str] = (),
    blue_dqs: Sequence[str] = (),
) -> Match:
    alliances = {
        "red": {
            "teams": list(red),
            "surrogates": [],
            "dqs": list(red_dqs),
            "score": red_score,
        },
        "blue": {
            "teams": list(blue),
            "surrogates": [],
            "dqs": list(blue_dqs),
            "score": blue_score,
        },
    }
    bd = {"red": bd_r, "blue": bd_b} if (bd_r is not None or bd_b is not None) else None
    return Match(
        id=mk,
        event=ndb.Key(Event, ek),
        year=year,
        comp_level=comp_level,
        set_number=set_number,
        match_number=match_number,
        alliances_json=json.dumps(alliances),
        score_breakdown_json=json.dumps(bd) if bd is not None else None,
        time=_utc_dt(scheduled_ts),
        actual_time=_utc_dt(actual_ts),
        post_result_time=_utc_dt(post_result_ts),
        team_key_names=list(red) + list(blue),
    )


def _bd_2024(
    notes: int = 16,
    stage: str = "StageLeft",
    auto_line: str = "Yes",
    fouls: int = 5,
    melody: Optional[bool] = None,
    ensemble: Optional[bool] = None,
) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "autoLineRobot1": auto_line,
        "autoLineRobot2": auto_line,
        "autoLineRobot3": auto_line,
        "endGameRobot1": stage,
        "endGameRobot2": stage,
        "endGameRobot3": "Parked",
        "endGameTotalStagePoints": 7 if stage != "Parked" else 3,
        "autoAmpNoteCount": 2,
        "autoSpeakerNoteCount": 2,
        "teleopAmpNoteCount": 2,
        "teleopSpeakerNoteCount": max(notes - 6, 0),
        "teleopSpeakerNoteAmplifiedCount": 0,
        "coopNotePlayed": True,
        "coopertitionBonusAchieved": False,
        "foulPoints": fouls,
        "totalPoints": notes * 3 + 13 + fouls,
    }
    if melody is not None:
        out["melodyBonusAchieved"] = melody
    if ensemble is not None:
        out["ensembleBonusAchieved"] = ensemble
    return out


def _red_win_prob(pred: MatchPrediction) -> float:
    return (
        float(pred["prob"])
        if pred["winning_alliance"] == AllianceColor.RED
        else 1.0 - float(pred["prob"])
    )


def _assert_native_json_scalars(obj: Any) -> None:
    assert not isinstance(obj, np.generic), f"Leaked NumPy scalar: {type(obj)}"
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert isinstance(k, str)
            _assert_native_json_scalars(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _assert_native_json_scalars(v)


def test_prior_budget_and_purity() -> None:
    assert BPR_MODEL_VERSION == "bpr_v7"
    fields = dataclasses.fields(BPRPrior)
    assert len(fields) == 30, f"Expected canonical 30 priors, got {len(fields)}"
    pr = BPRPrior()
    assert pr.obs_temp == pytest.approx(0.75)
    for f in fields:
        v = getattr(pr, f.name)
        assert isinstance(v, float) and math.isfinite(v)
    assert list(inspect.signature(BPRPredictor.__init__).parameters) == [
        "self",
        "prior",
        "global_step",
        "cg_iters",
    ]

    ch = ResidualSumChannel(team_share=pr.bon_team_share, drift_w=pr.bon_drift_w)
    for _ in range(1000):
        ch.update(("frc1", "frc2", "frc3"), 12.0, "")
    assert ch.w_sum > 950.0

    pr_custom = BPRPrior(copula_rho_prior=0.42)
    bm = BonusModel(pr_custom)
    for yr, tag in (
        (2023, "2023_coop_rb"),
        (2024, "2024_coop_rb"),
        (2025, "2025_coop_rb"),
    ):
        bm.reset_season(yr)
        assert abs(bm._coop_rho(tag) - 0.42) < 1e-12


def test_predict_match_strictly_read_only_and_reset_exact() -> None:
    m = BPRPredictor(global_step=2)
    m.start_season(2024)
    ev1 = _event("2024ca1", year=2024)
    ev2 = _event("2024ca2", year=2024)
    for idx, (ev, r, b, rs, bs, ts) in enumerate(
        [
            (
                ev1,
                ("frc1", "frc2", "frc3"),
                ("frc4", "frc5", "frc6"),
                80,
                55,
                1710000000,
            ),
            (
                ev1,
                ("frc1", "frc4", "frc5"),
                ("frc2", "frc3", "frc6"),
                72,
                64,
                1710001200,
            ),
            (
                ev2,
                ("frc1", "frc7", "frc8"),
                ("frc4", "frc9", "frc10"),
                90,
                50,
                1711200000,
            ),
        ]
    ):
        m.update(
            ev,
            _match(
                f"{ev.key_name}_qm{idx + 1}",
                ev.key_name,
                r,
                b,
                rs,
                bs,
                match_number=idx + 1,
                actual_ts=ts,
                bd_r=_bd_2024(18, melody=True, ensemble=False),
                bd_b=_bd_2024(12, melody=False, ensemble=False),
            ),
        )

    before = pickle.dumps(m)
    p1 = m.predict_match(
        ev2,
        _match(
            "2024ca2_qm5",
            "2024ca2",
            ("frc1", "frc2", "frc99"),
            ("frc4", "frc7", "frc100"),
            match_number=5,
            scheduled_ts=1711203600,
            actual_ts=None,
        ),
    )
    p2 = m.predict_match(
        ev2,
        _match(
            "2024ca2_f1m1",
            "2024ca2",
            ("frc1", "frc2", "frc3"),
            ("frc4", "frc5", "frc6"),
            comp_level=CompLevel.F,
            match_number=1,
            scheduled_ts=1711207200,
            actual_ts=None,
        ),
    )
    after = pickle.dumps(m)
    assert before == after, "predict_match mutated BPRPredictor internal state!"
    assert 0.5 <= p1["prob"] < 1.0
    assert 0.5 <= p2["prob"] < 1.0
    assert "expected_rp" in p1["red"] and "expected_rp" not in p2["red"]
    # Playoff matches can still end tied, so the joint score law reports a small draw mass.
    assert 0.0 < p2["tie_prob"] < 0.05

    m.reset()
    fresh = BPRPredictor(global_step=2)
    assert pickle.dumps(m) == pickle.dumps(fresh)


def test_exact_swap_symmetry_and_station_permutation_invariance() -> None:
    def _perm_bd_2024(bd: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(bd)
        out["autoLineRobot1"], out["autoLineRobot3"] = (
            bd["autoLineRobot3"],
            bd["autoLineRobot1"],
        )
        out["endGameRobot1"], out["endGameRobot3"] = (
            bd["endGameRobot3"],
            bd["endGameRobot1"],
        )
        return out

    ev_w0 = _event("2024w0", year=2024, ev_type=int(EventType.PRESEASON))
    ev1 = _event("2024ca1", year=2024, ev_type=int(EventType.REGIONAL))
    ev2 = _event("2024ca2", year=2024, ev_type=int(EventType.REGIONAL))
    ev_off = _event("2024off", year=2024, ev_type=int(EventType.OFFSEASON))

    stream = [
        (
            ev_w0,
            CompLevel.QM,
            ("frc1", "frc2", "frc3"),
            ("frc4", "frc5", "frc6"),
            65,
            50,
            1709000000,
            _bd_2024(14, "StageLeft", "Yes", 5),
            _bd_2024(10, "Parked", "Yes", 3),
        ),
        (
            ev1,
            CompLevel.QM,
            ("frc1", "frc2", "frc3"),
            ("frc4", "frc5", "frc6"),
            95,
            52,
            1710000000,
            _bd_2024(20, "StageLeft", "Yes", 8, melody=True, ensemble=True),
            _bd_2024(10, "Parked", "Yes", 2, melody=False, ensemble=False),
        ),
        (
            ev1,
            CompLevel.QM,
            ("frc1", "frc5", "frc6"),
            ("frc2", "frc3", "frc4"),
            74,
            68,
            1710000900,
            _bd_2024(15, "StageLeft", "Yes", 4, melody=False, ensemble=True),
            _bd_2024(14, "Parked", "Yes", 6, melody=False, ensemble=False),
        ),
        (
            ev1,
            CompLevel.QM,
            ("frc2", "frc4", "frc6"),
            ("frc1", "frc3", "frc5"),
            60,
            88,
            1710001800,
            _bd_2024(11, "Parked", "No", 5, melody=False, ensemble=False),
            _bd_2024(19, "StageLeft", "Yes", 3, melody=True, ensemble=True),
        ),
        (
            ev1,
            CompLevel.QM,
            ("frc1", "frc2", "frc4"),
            ("frc3", "frc5", "frc6"),
            102,
            65,
            1710002700,
            _bd_2024(22, "StageLeft", "Yes", 10, melody=True, ensemble=True),
            _bd_2024(12, "Parked", "Yes", 0, melody=False, ensemble=False),
        ),
        (
            ev1,
            CompLevel.QM,
            ("frc1", "frc3", "frc6"),
            ("frc2", "frc4", "frc5"),
            81,
            81,
            1710003600,
            _bd_2024(17, "StageLeft", "Yes", 5, melody=False, ensemble=True),
            _bd_2024(17, "StageLeft", "Yes", 5, melody=False, ensemble=True),
        ),
        (
            ev1,
            CompLevel.F,
            ("frc1", "frc2", "frc3"),
            ("frc4", "frc5", "frc6"),
            115,
            70,
            1710005000,
            _bd_2024(24, "StageLeft", "Yes", 6),
            _bd_2024(13, "Parked", "Yes", 4),
        ),
        (
            ev2,
            CompLevel.QM,
            ("frc1", "frc2", "frc7"),
            ("frc4", "frc5", "frc8"),
            98,
            54,
            1711000000,
            _bd_2024(21, "StageLeft", "Yes", 7, melody=True, ensemble=True),
            _bd_2024(11, "Parked", "Yes", 2, melody=False, ensemble=False),
        ),
        (
            ev_off,
            CompLevel.QM,
            ("frc1", "frc2", "frc3"),
            ("frc4", "frc5", "frc6"),
            90,
            30,
            1715000000,
            _bd_2024(20),
            _bd_2024(8),
        ),
    ]

    m_rb = BPRPredictor(global_step=3)
    m_br = BPRPredictor(global_step=3)
    m_pm = BPRPredictor(global_step=3)
    for m in (m_rb, m_br, m_pm):
        m.start_season(2024)

    for i, (ev, cl, r, b, rs, bs, ts, bdr, bdb) in enumerate(stream):
        mk = f"{ev.key_name}_{cl}{i + 1}"
        m_rb.update(
            ev,
            _match(
                mk,
                ev.key_name,
                r,
                b,
                rs,
                bs,
                comp_level=cl,
                match_number=i + 1,
                actual_ts=ts,
                bd_r=bdr,
                bd_b=bdb,
            ),
        )
        m_br.update(
            ev,
            _match(
                mk,
                ev.key_name,
                b,
                r,
                bs,
                rs,
                comp_level=cl,
                match_number=i + 1,
                actual_ts=ts,
                bd_r=bdb,
                bd_b=bdr,
            ),
        )
        m_pm.update(
            ev,
            _match(
                mk,
                ev.key_name,
                r[::-1],
                b[::-1],
                rs,
                bs,
                comp_level=cl,
                match_number=i + 1,
                actual_ts=ts,
                bd_r=_perm_bd_2024(bdr),
                bd_b=_perm_bd_2024(bdb),
            ),
        )

    assert np.allclose(m_rb._sat_w, m_br._sat_w, atol=1e-12)
    assert np.allclose(m_rb._phys_w, m_br._phys_w, atol=1e-12)
    assert np.allclose(m_rb.disp.w, m_br.disp.w, atol=1e-12)
    assert abs(m_rb.scale.Ls - m_br.scale.Ls) < 1e-12
    assert abs(m_rb.scale.Lu - m_br.scale.Lu) < 1e-12
    assert abs(m_rb.scale.Lu - m_pm.scale.Lu) < 1e-12

    query_m = _match(
        "2024ca2_qm9",
        "2024ca2",
        ("frc1", "frc3", "frc7"),
        ("frc4", "frc5", "frc8"),
        match_number=9,
        scheduled_ts=1711001200,
        actual_ts=None,
    )
    p_rb = m_rb.predict_match(ev2, query_m)
    p_br = m_br.predict_match(ev2, query_m)
    p_pm = m_pm.predict_match(ev2, query_m)
    for other in (p_br, p_pm):
        assert abs(_red_win_prob(p_rb) - _red_win_prob(other)) < 1e-12
        assert abs(p_rb["tie_prob"] - other["tie_prob"]) < 1e-12
        for side in ("red", "blue"):
            assert abs(p_rb[side]["score"] - other[side]["score"]) < 1e-12
            assert abs(p_rb[side]["score_var"] - other[side]["score_var"]) < 1e-12
            assert p_rb[side]["score_gmm"] == other[side]["score_gmm"]
            assert abs(p_rb[side]["expected_rp"] - other[side]["expected_rp"]) < 1e-12
            assert abs(p_rb[side]["prob_rp_1"] - other[side]["prob_rp_1"]) < 1e-12
            assert abs(p_rb[side]["prob_rp_2"] - other[side]["prob_rp_2"]) < 1e-12

    # Direct Red/Blue swap symmetry on predict_match().
    swapped_m = _match(
        "2024ca2_qm9",
        "2024ca2",
        ("frc4", "frc5", "frc8"),
        ("frc1", "frc3", "frc7"),
        match_number=9,
        scheduled_ts=1711001200,
        actual_ts=None,
    )
    p_swap = m_rb.predict_match(ev2, swapped_m)
    assert abs((_red_win_prob(p_rb) + _red_win_prob(p_swap)) - 1.0) < 1e-12
    assert abs(p_rb["tie_prob"] - p_swap["tie_prob"]) < 1e-12
    assert abs(p_rb["red"]["score"] - p_swap["blue"]["score"]) < 1e-12
    assert abs(p_rb["blue"]["score"] - p_swap["red"]["score"]) < 1e-12
    assert p_rb["red"]["score_gmm"] == p_swap["blue"]["score_gmm"]

    # Within-alliance station permutation invariance across distinct & rookie-tie alliances.
    for r_base, b_base in (
        (("frc1", "frc2", "frc3"), ("frc4", "frc5", "frc6")),
        (("frc801", "frc802", "frc803"), ("frc804", "frc805", "frc806")),
    ):
        ref = m_rb.predict_match(
            ev2,
            _match(
                "2024ca2_qm10",
                "2024ca2",
                r_base,
                b_base,
                match_number=10,
                scheduled_ts=1711001500,
                actual_ts=None,
            ),
        )
        for rp in itertools.permutations(r_base):
            cur = m_rb.predict_match(
                ev2,
                _match(
                    "2024ca2_qm10",
                    "2024ca2",
                    rp,
                    b_base,
                    match_number=10,
                    scheduled_ts=1711001500,
                    actual_ts=None,
                ),
            )
            assert abs(_red_win_prob(cur) - _red_win_prob(ref)) < 1e-12
            assert abs(cur["red"]["score"] - ref["red"]["score"]) < 1e-12
            assert abs(cur["blue"]["score"] - ref["blue"]["score"]) < 1e-12

    wt, wb = smooth_rank_weights(np.array([0.5, 0.5, 0.5]), tau=0.05)
    assert np.allclose(wt, [1 / 3, 1 / 3, 1 / 3], atol=1e-15)
    assert np.allclose(wb, [1 / 3, 1 / 3, 1 / 3], atol=1e-15)

    # Offseason Blue wins (y_win == 0.0) must not be mislabeled as ties (0.5).
    ma, mb = BPRPredictor(), BPRPredictor()
    ma.start_season(2024)
    mb.start_season(2024)
    for i in range(10):
        ma.update(
            ev_off,
            _match(
                f"2024off_qm{i + 1}",
                "2024off",
                ("frc1", "frc2", "frc3"),
                ("frc4", "frc5", "frc6"),
                90,
                30,
                match_number=i + 1,
                actual_ts=1715000000 + 600 * i,
            ),
        )
        mb.update(
            ev_off,
            _match(
                f"2024off_qm{i + 1}",
                "2024off",
                ("frc4", "frc5", "frc6"),
                ("frc1", "frc2", "frc3"),
                30,
                90,
                match_number=i + 1,
                actual_ts=1715000000 + 600 * i,
            ),
        )
    sr_a, sb_a = ma.bt.side_sums(
        "2024off",
        ("frc1", "frc2", "frc3"),
        ("frc4", "frc5", "frc6"),
        {},
        is_offseason=True,
    )
    sr_b, sb_b = mb.bt.side_sums(
        "2024off",
        ("frc4", "frc5", "frc6"),
        ("frc1", "frc2", "frc3"),
        {},
        is_offseason=True,
    )
    assert sr_a > 0.30 and sr_b < -0.30
    assert abs(sr_a + sr_b) < 1e-12 and abs(sb_a + sb_b) < 1e-12


def test_global_cg_matches_exact_dense_markov_system() -> None:
    m = BPRPredictor(global_step=0)
    m.start_season(2024)
    ev1 = _event("2024e1", year=2024, ev_type=0)
    ev2 = _event("2024e2", year=2024, ev_type=0)
    ev3 = _event("2024e3", year=2024, ev_type=3)
    ev4 = _event("2024cmptx", year=2024, ev_type=4)
    stream = [
        (ev1, ("frc1", "frc2", "frc3"), ("frc4", "frc5", "frc6"), 95, 45, 1710000000),
        (ev1, ("frc1", "frc5", "frc6"), ("frc2", "frc3", "frc4"), 75, 65, 1710001000),
        (
            ev2,
            ("frc1", "frc7", "frc8"),
            ("frc9", "frc10", "frc11"),
            110,
            50,
            1711200000,
        ),
        (
            ev2,
            ("frc4", "frc9", "frc10"),
            ("frc7", "frc8", "frc11"),
            85,
            60,
            1711201000,
        ),
        (
            ev3,
            ("frc1", "frc4", "frc7"),
            ("frc2", "frc9", "frc11"),
            102,
            58,
            1712500000,
        ),
        (
            ev4,
            ("frc1", "frc4", "frc7"),
            ("frc2", "frc5", "frc8"),
            108,
            92,
            1712505000,
        ),
    ]
    for i, (ev, r, b, rs, bs, ts) in enumerate(stream):
        m.update(
            ev,
            _match(
                f"{ev.key_name}_qm{i + 1}",
                ev.key_name,
                r,
                b,
                rs,
                bs,
                match_number=i + 1,
                actual_ts=ts,
                bd_r=_bd_2024(18),
                bd_b=_bd_2024(12),
            ),
        )

    g: MarkovFactorGraph = m.graph
    Ls, Lu, fm, sig = m.scale.Ls, m.scale.Lu, m.scale.foul.mean, m.scale.sigma()
    g.solve_global(Ls=Ls, Lu=Lu, foul_mean=fm, sig=sig, max_iters=400, tol=1e-14)

    offs = {}
    ev_dim = 0
    for ek in g.ev_order:
        offs[ek] = ev_dim
        ev_dim += g.events[ek].n
    L = np.zeros((ev_dim, ev_dim), dtype=float)
    b_vec = np.zeros(ev_dim, dtype=float)
    x_cg = np.zeros(ev_dim, dtype=float)

    eta = g._current_eta()
    for ek in g.ev_order:
        blk = g.events[ek]
        s0, s1 = offs[ek], offs[ek] + blk.n
        L[s0:s1, s0:s1] += eta * blk.L_obs[: blk.n, : blk.n]
        L[s0, s0] += blk.ev_prec
        b_vec[s0:s1] += eta * (
            (
                blk.b_raw[: blk.n]
                - Ls * blk.b_Ls[: blk.n]
                - Lu * blk.b_Lu[: blk.n]
                - fm * blk.b_foul[: blk.n]
            )
            / sig
            + blk.b_coff[: blk.n]
        )
        x_cg[s0:s1] = blk.x_global[: blk.n]

    for a in range(g._anc_n):
        ci = offs[g.ev_order[int(g._a_ec[a])]] + int(g._a_ic[a])
        L[ci : ci + 2, ci : ci + 2] += g._a_P[a]
        b_vec[ci : ci + 2] += g._a_Pm[a]

    for e in range(g._edge_n):
        ci = offs[g.ev_order[int(g._e_ec[e])]] + int(g._e_ic[e])
        pi = offs[g.ev_order[int(g._e_ep[e])]] + int(g._e_ip[e])
        phi = float(g._e_phi[e])
        W = g._e_W[e]
        qd = g._e_qd[e]
        L[ci : ci + 2, ci : ci + 2] += W
        L[pi : pi + 2, pi : pi + 2] += (phi * phi) * W
        L[ci : ci + 2, pi : pi + 2] -= phi * W
        L[pi : pi + 2, ci : ci + 2] -= phi * W
        b_vec[ci : ci + 2] += qd
        b_vec[pi : pi + 2] -= phi * qd

    x_exact = np.linalg.solve(L, b_vec)
    assert np.max(np.abs(x_cg - x_exact)) < 1e-10

    # Pre-2016 (comp=False, tu2=0.0): global solve must keep phantom u strictly 0.0.
    m15 = BPRPredictor(global_step=1)
    m15.start_season(2015)
    ev15 = _event("2015e1", year=2015)
    for i in range(6):
        m15.update(
            ev15,
            _match(
                f"2015e1_qm{i + 1}",
                "2015e1",
                ("frc1", "frc2", "frc3"),
                ("frc4", "frc5", "frc6"),
                85 + i,
                45,
                match_number=i + 1,
                year=2015,
                actual_ts=1425000000 + 600 * i,
            ),
        )
    blk15 = m15.graph.events["2015e1"]
    assert np.max(np.abs(blk15.x_global[2 : blk15.n : 2])) < 1e-12


def test_markov_event_entry_and_einstein_continuity() -> None:
    m = BPRPredictor(global_step=1)
    m.start_season(2024)
    ev1 = _event("2024e1", year=2024)
    for i in range(6):
        m.update(
            ev1,
            _match(
                f"2024e1_qm{i + 1}",
                "2024e1",
                ("frc1", "frc2", "frc3"),
                ("frc4", "frc5", "frc6"),
                115,
                40,
                match_number=i + 1,
                actual_ts=1710000000 + 600 * i,
                bd_r=_bd_2024(24),
                bd_b=_bd_2024(8),
            ),
        )
    h = m.scale.hyper(m.graph.gamma())
    blk1 = m.graph.events["2024e1"]
    i1 = blk1.idx["frc1"]
    m_ev1 = blk1.mu_eff[i1 : i1 + 2]
    m_ein, P_ein, _, _ = m.graph.event_entry_prior("frc1", "2024cmptx", 0.05, h)
    m_28d, P_28d, _, _ = m.graph.event_entry_prior("frc1", "2024e2", 28.0, h)
    assert P_ein[0, 0] < P_28d[0, 0]
    assert np.all(np.linalg.eigvalsh(P_ein) > 0.0)
    assert np.all(np.linalg.eigvalsh(P_28d) > 0.0)
    assert abs(m_ein[0] - m_ev1[0]) < 0.01
    assert m_28d[0] > m_ein[0]

    m.end_season(2024)
    c_vec = m.graph._career_c()
    career_z = [float(c_vec @ st[0]) for st in m.graph.career.values()]
    assert float(np.std(career_z)) < 1.0
    for _, sig2, _ in m.graph.career.values():
        assert np.all(np.linalg.eigvalsh(sig2) > 0.0)


def test_residual_sum_channel_berkson_eb_and_early_floor() -> None:
    from backend.common.predictions.bpr.distribution import ndtri

    assert abs(_bivar_orthant(0.0, 0.0, 0.5) - (1.0 / 3.0)) < 1e-4
    assert abs(_bivar_orthant(0.0, 0.0, 0.0) - 0.25) < 1e-12

    ch0 = ResidualSumChannel()
    ch0.update(("frc1", "frc2", "frc3"), 0.0, "2024e1")
    ch0.update(("frc4", "frc5", "frc6"), 0.0, "2024e1")
    _, v0 = ch0.predict(("frc1", "frc2", "frc3"), "2024e1")
    assert v0 >= 0.25

    rng = np.random.default_rng(1234)
    ch = ResidualSumChannel(team_share=0.50, drift_w=0.002)
    beta_true = 4.5
    teams = [f"frc{i}" for i in range(60)]
    z_map = {t: float(rng.standard_normal()) for t in teams}
    for _ in range(400):
        a = list(rng.choice(teams, size=3, replace=False))
        y = (
            14.0
            + beta_true * sum(z_map[t] for t in a)
            + 2.5 * float(rng.standard_normal())
        )
        ch.update(a, y, "2024sim", z_map=z_map)
    z_cold = {"cold1": 1.0, "cold2": 0.5, "cold3": -0.5}
    mu_cold, v_cold = ch.predict(("cold1", "cold2", "cold3"), "2024new", z_map=z_cold)
    mu_zero, _ = ch.predict(("cold1", "cold2", "cold3"), "2024new", z_map={})
    slope_est = (mu_cold - mu_zero) / sum(z_cold.values())
    assert abs(slope_est - beta_true) < 0.65
    _, v_uninf = ch.predict(("cold1", "cold2", "cold3"), "2024new")
    assert v_cold < v_uninf

    cop = _BinaryCopulaRho(prior=0.0, sd=0.35)
    rho_true = 0.55
    thr_p = float(ndtri(0.80))
    zs = rng.multivariate_normal(
        [0.0, 0.0], [[1.0, rho_true], [rho_true, 1.0]], size=1500
    )
    for z1, z2 in zs:
        cop.update(0.80, 0.80, bool(z1 <= thr_p), bool(z2 <= thr_p))
    assert abs(cop.mean - rho_true) < 0.08


def test_week0_shock_stub_match_and_offseason_isolation() -> None:
    m = BPRPredictor()
    m.start_season(2024)
    ev_w0 = _event("2024week0", year=2024, ev_type=int(EventType.PRESEASON))
    ev1 = _event("2024ca1", year=2024, ev_type=int(EventType.REGIONAL))
    ev_off = _event("2024off", year=2024, ev_type=int(EventType.OFFSEASON))

    for i in range(5):
        m.update(
            ev_w0,
            _match(
                f"2024week0_qm{i + 1}",
                "2024week0",
                ("frc1", "frc2", "frc3"),
                ("frc4", "frc5", "frc6"),
                40,
                40,
                match_number=i + 1,
                bd_r=_bd_2024(10),
                bd_b=_bd_2024(10),
            ),
        )
    assert m.scale.w0_n == 10
    assert m.scale.n == 0
    assert len(m.graph.events) == 0
    assert len(m.health.ev_count) == 0

    # Severe 2.5x Week-0 -> Week-1 shock re-snaps BEFORE first update_match.
    m.update(
        ev1,
        _match(
            "2024ca1_qm1",
            "2024ca1",
            ("frc1", "frc2", "frc3"),
            ("frc4", "frc5", "frc6"),
            100,
            100,
            bd_r=_bd_2024(24),
            bd_b=_bd_2024(24),
        ),
    )
    assert m.scale.w0_n == 0
    assert abs(m.scale.tot.mean - 100.0) < 15.0
    blk_w1 = m.graph.events["2024ca1"]
    assert float(np.max(np.abs(blk_w1.mu[: blk_w1.n]))) < 0.5

    # Offseason match never mutates official graph events or team_latest.
    tl_before = dict(m.graph.team_latest)
    m.update(
        ev_off,
        _match(
            "2024off_qm1",
            "2024off",
            ("frc1", "frc2", "frc3"),
            ("frc4", "frc5", "frc6"),
            250,
            10,
        ),
    )
    assert "2024off" not in m.graph.events
    assert set(m.graph.team_latest.keys()) == set(tl_before.keys())

    # 0-0 Match-1 stub skipped cleanly, whereas 2-2 2010 Breakaway snaps cleanly.
    m_stub = BPRPredictor()
    m_stub.start_season(2024)
    m_stub.update(
        ev1,
        _match(
            "2024ca1_qm1",
            "2024ca1",
            ("frc1", "frc2", "frc3"),
            ("frc4", "frc5", "frc6"),
            0,
            0,
        ),
    )
    assert not m_stub.scale._snapped and m_stub.scale.n == 0

    m_low = BPRPredictor()
    m_low.start_season(2010)
    ev10 = _event("2010e1", year=2010)
    m_low.update(
        ev10,
        _match(
            "2010e1_qm1",
            "2010e1",
            ("frc1", "frc2", "frc3"),
            ("frc4", "frc5", "frc6"),
            2,
            2,
            year=2010,
        ),
    )
    assert m_low.scale._snapped and m_low.scale.n == 2


def test_synthetic_2025_reefscape_and_2026_climb_only_ood() -> None:
    # 1. Synthetic 2025 REEFSCAPE (3 bonus RPs, 3-pt win RP, DCMP -> CMP tier jump).
    m25 = BPRPredictor()
    m25.start_season(2025)
    ev25_reg = _event("2025reg", year=2025, ev_type=int(EventType.REGIONAL))
    ev25_cmp = _event("2025gal", year=2025, ev_type=int(EventType.CMP_DIVISION))

    def bd25(
        coral_n: int, barge: str = "DeepCage", coop: bool = True
    ) -> Dict[str, Any]:
        row = {f"node{i}": (i < coral_n) for i in range(12)}
        pts_b = {"None": 0, "Parked": 2, "ShallowCage": 6, "DeepCage": 12}[barge]
        return {
            "autoLineRobot1": "Yes",
            "autoLineRobot2": "Yes",
            "autoLineRobot3": "Yes",
            "endGameRobot1": barge,
            "endGameRobot2": "ShallowCage",
            "endGameRobot3": "Parked",
            "autoCoralCount": 2,
            "autoReef": {
                "trough": 1,
                "botRow": {"node0": True},
                "midRow": {},
                "topRow": {},
            },
            "teleopReef": {
                "trough": coral_n,
                "botRow": row,
                "midRow": row,
                "topRow": row,
            },
            "endGameBargePoints": pts_b + 8,
            "coopertitionCriteriaMet": coop,
            "foulPoints": 4,
            "autoBonusAchieved": True,
            "coralBonusAchieved": coral_n >= 5,
            "bargeBonusAchieved": (pts_b + 8) >= 14,
            "rp": 5,
        }

    for i in range(12):
        ev = ev25_reg if i < 8 else ev25_cmp
        m25.update(
            ev,
            _match(
                f"{ev.key_name}_qm{i + 1}",
                ev.key_name,
                ("frc1", "frc2", "frc3"),
                ("frc4", "frc5", "frc6"),
                140,
                80,
                match_number=i + 1,
                year=2025,
                bd_r=bd25(6),
                bd_b=bd25(4, "Parked", False),
            ),
        )
    p25 = m25.predict_match(
        ev25_cmp,
        _match(
            "2025gal_qm20",
            "2025gal",
            ("frc1", "frc2", "frc3"),
            ("frc4", "frc5", "frc6"),
            match_number=20,
            year=2025,
            actual_ts=None,
        ),
    )
    assert 0.0 <= p25["red"]["prob_rp_1"] <= 1.0
    assert 0.0 <= p25["red"]["prob_rp_2"] <= 1.0
    assert 0.0 <= p25["red"]["prob_rp_3"] <= 1.0
    assert 0.0 <= p25["red"]["expected_rp"] <= 6.0

    # 2. Synthetic 2026 REBUILT (2-robot AUTO cap, climb-only semantic gate, nested P(rp_2) <= P(rp_1)).
    m26 = BPRPredictor()
    m26.start_season(2026)
    ev26_reg = _event("2026e1", year=2026, ev_type=int(EventType.REGIONAL))
    ev26_dcmp = _event("2026dcmp", year=2026, ev_type=int(EventType.DISTRICT_CMP))
    ev26_cmp = _event("2026gal", year=2026, ev_type=int(EventType.CMP_DIVISION))

    def bd26(
        fuel: int,
        a1: str,
        e1: str,
        a2: str = "None",
        e2: str = "None",
        a3: str = "None",
        e3: str = "None",
    ) -> Dict[str, Any]:
        pts_t = {"None": 0, "Level1": 10, "Level2": 20, "Level3": 30}
        na = sum(1 for a in (a1, a2, a3) if a == "Level1")
        tot_t = 15 * min(na, 2) + pts_t[e1] + pts_t[e2] + pts_t[e3]
        return {
            "autoTowerRobot1": a1,
            "endGameTowerRobot1": e1,
            "autoTowerRobot2": a2,
            "endGameTowerRobot2": e2,
            "autoTowerRobot3": a3,
            "endGameTowerRobot3": e3,
            "totalTowerPoints": tot_t,
            "hubScore": {"totalPoints": fuel, "totalCount": fuel + 25},
            "foulPoints": 5,
            "energizedAchieved": fuel >= 100,
            "superchargedAchieved": fuel >= 360,
            "traversalAchieved": tot_t >= 50,
            "rp": 3 + int(fuel >= 100) + int(fuel >= 360) + int(tot_t >= 50),
        }

    # Verify 2-robot AUTO cap on 3 Level1 robots -> 30/3 = 10 pts each.
    rp26 = robot_points(
        2026, bd26(200, "Level1", "None", "Level1", "None", "Level1", "None"), 3
    )
    assert rp26 is not None and abs(sum(rp26) - 30.0) < 1e-9

    for i in range(25):
        m26.update(
            ev26_reg,
            _match(
                f"2026e1_qm{i + 1}",
                "2026e1",
                ("frc1", "frc2", "frc3"),
                ("frc4", "frc5", "frc6"),
                310,
                165,
                match_number=i + 1,
                year=2026,
                actual_ts=1770000000 + 600 * i,
                bd_r=bd26(260, "Level1", "Level3"),
                bd_b=bd26(140, "None", "Level2"),
            ),
        )

    assert m26.health.semantic_gate() == 0.0
    m26.update(
        ev26_reg,
        _match(
            "2026e1_qm26",
            "2026e1",
            ("frc1", "frc2", "frc3"),
            ("frc4", "frc5", "frc6"),
            185,
            165,
            match_number=26,
            year=2026,
            actual_ts=1770020000,
            bd_r=bd26(180, "None", "None"),
            bd_b=bd26(140, "None", "Level2"),
        ),
    )
    rel_d, dead_h, _ = m26.health.alliance_health(
        ("frc1", "frc2", "frc3"), "2026e1", 1770020600, True
    )
    assert rel_d == 0.0
    assert dead_h > 0.35

    for ev in (ev26_reg, ev26_dcmp, ev26_cmp):
        p26 = m26.predict_match(
            ev,
            _match(
                f"{ev.key_name}_qm30",
                ev.key_name,
                ("frc1", "frc2", "frc3"),
                ("frc4", "frc5", "frc6"),
                match_number=30,
                year=2026,
                actual_ts=None,
            ),
        )
        assert p26["red"]["prob_rp_2"] <= p26["red"]["prob_rp_1"] + 1e-12


def test_2023_auto_charge_station_cap() -> None:
    bd23 = {
        "mobilityRobot1": "Yes",
        "mobilityRobot2": "Yes",
        "mobilityRobot3": "Yes",
        "autoChargeStationRobot1": "Docked",
        "autoChargeStationRobot2": "Docked",
        "autoChargeStationRobot3": "Docked",
        "autoBridgeState": "Level",
        "endGameChargeStationRobot1": "None",
        "endGameChargeStationRobot2": "None",
        "endGameChargeStationRobot3": "None",
        "endGameBridgeState": "NotLevel",
        "linkPoints": 25,
        "coopGamePieceCount": 3,
        "coopertitionCriteriaMet": True,
        "totalChargeStationPoints": 12,
        "foulPoints": 0,
    }
    # 3 robots docked in auto share the single 12-pt auto charge station credit (4 pts each + 3 mobility).
    rp23 = robot_points(2023, bd23, 3)
    assert rp23 is not None and abs(sum(rp23) - (9.0 + 12.0)) < 1e-9


def test_coherent_rp_joint_nested_marginals_and_copula_params() -> None:
    j = CoherentRPJoint(rho_prior=0.30)
    pmf = j.pmf(
        0.65,
        {"rp_1": 0.70, "rp_2": 0.30, "rp_3": 0.50},
        win_val=3,
        tie_val=1,
        nested_pairs=(("rp_1", "rp_2"),),
    )
    assert abs(float(pmf.sum()) - 1.0) < 1e-12
    assert float(np.dot(np.arange(len(pmf)), pmf)) == pytest.approx(
        3.0 * (0.65 - 0.5 * j.tie_prob(0.65))
        + 1.0 * j.tie_prob(0.65)
        + 0.70
        + 0.30
        + 0.50,
        abs=1e-3,
    )

    # Verify copula_params() matches CoherentRPJoint's internal rho/psi conventions.
    j._rho_cache["rp_1"] = 0.55
    j._rho_cache["rp_2"] = 0.20
    j._rho_cache["rp_3"] = 0.15
    j._psi_val = -0.10
    j._psi_val_nonneg = 0.22

    # 2024 (2 non-nested keys -> uses _psi_val)
    rhos_2, psi_2, pairs_2 = j.copula_params(("rp_1", "rp_2"))
    assert rhos_2 == {"rp_1": 0.55, "rp_2": 0.20}
    assert psi_2 == pytest.approx(-0.10)
    assert pairs_2 == ()

    # 2025 (3 non-nested blocks -> uses _psi_val_nonneg)
    rhos_3, psi_3, pairs_3 = j.copula_params(("rp_1", "rp_2", "rp_3"))
    assert rhos_3 == {"rp_1": 0.55, "rp_2": 0.20, "rp_3": 0.15}
    assert psi_3 == pytest.approx(0.22)
    assert pairs_3 == ()

    # 2026 (3 keys with ("rp_1", "rp_2") nested -> 2 blocks, uses _psi_val, inner shares outer rho)
    rhos_n, psi_n, pairs_n = j.copula_params(
        ("rp_1", "rp_2", "rp_3"), nested_pairs=(("rp_1", "rp_2"),)
    )
    assert rhos_n == {"rp_1": 0.55, "rp_2": 0.55, "rp_3": 0.15}
    assert psi_n == pytest.approx(-0.10)
    assert pairs_n == (("rp_1", "rp_2"),)


def test_joseph_psd_recency_missing_timestamps_and_bonus_links() -> None:
    m = BPRPredictor(global_step=4)
    m.start_season(2024)
    ev = _event("2024ca1", year=2024)
    for i in range(16):
        ts = 1710000000 + 600 * i if i < 12 else None
        m.update(
            ev,
            _match(
                f"2024ca1_qm{i + 1}",
                "2024ca1",
                ("frc1", "frc2", "frc3"),
                ("frc4", "frc5", "frc6"),
                90 + (i % 5) * 4,
                55,
                match_number=i + 1,
                actual_ts=ts,
                bd_r=_bd_2024(
                    20 if i % 2 == 0 else 15,
                    stage="StageLeft",
                    melody=(i % 2 == 0),
                    ensemble=(i % 3 == 0),
                ),
                bd_b=_bd_2024(12, stage="Parked", melody=False, ensemble=False),
            ),
        )
    blk = m.graph.events["2024ca1"]
    assert np.all(np.linalg.eigvalsh(blk.cov[: blk.n, : blk.n]) >= -1e-12)
    assert np.all(np.linalg.eigvalsh(blk.L_obs[: blk.n, : blk.n]) >= -1e-12)
    bt_blk = m.bt.events["2024ca1"]
    assert np.all(np.linalg.eigvalsh(bt_blk.cov[: bt_blk.n, : bt_blk.n]) >= -1e-12)
    for bk in ("rp_1", "rp_2"):
        assert len(m.bonus.links[bk].w) == 8
        assert isinstance(m.bonus.synergy[bk], _EventKalmanFilter)

    # Missing-timestamp smooth decay for RobotHealth.
    m_ts = BPRPredictor()
    m_ts.start_season(2024)
    ev_ts = _event("2024e1", year=2024)
    for i in range(6):
        m_ts.update(
            ev_ts,
            _match(
                f"2024e1_qm{i + 1}",
                "2024e1",
                ("frc1", "frc2", "frc3"),
                ("frc4", "frc5", "frc6"),
                80,
                60,
                match_number=i + 1,
                actual_ts=1710000000 + 600 * i,
                bd_r=_bd_2024(18),
                bd_b=_bd_2024(12),
            ),
        )
    bd_dead = _bd_2024(6, stage="None", auto_line="No")
    bd_dead["endGameRobot1"] = bd_dead["endGameRobot2"] = bd_dead["endGameRobot3"] = (
        "None"
    )
    m_ts.update(
        ev_ts,
        _match(
            "2024e1_qm7",
            "2024e1",
            ("frc1", "frc2", "frc3"),
            ("frc4", "frc5", "frc6"),
            20,
            60,
            match_number=7,
            actual_ts=None,
            bd_r=bd_dead,
            bd_b=_bd_2024(12),
        ),
    )
    _, dead_imm, _ = m_ts.health.alliance_health(
        ("frc1", "frc2", "frc3"), "2024e1", None, True
    )
    for j in range(5):
        m_ts.update(
            ev_ts,
            _match(
                f"2024e1_qm{8 + j}",
                "2024e1",
                ("frc7", "frc8", "frc9"),
                ("frc10", "frc11", "frc12"),
                70,
                65,
                match_number=8 + j,
                actual_ts=None,
                bd_r=_bd_2024(15),
                bd_b=_bd_2024(14),
            ),
        )
    _, dead_later, _ = m_ts.health.alliance_health(
        ("frc1", "frc2", "frc3"), "2024e1", None, True
    )
    assert dead_imm > dead_later > 0.0
    _, dead_ooo, _ = m_ts.health.alliance_health(
        ("frc1", "frc2", "frc3"), "2024e1", 1700000000, True
    )
    assert math.isfinite(dead_ooo) and dead_ooo >= 0.0


def test_multiseason_pre2016_phys_conditioning_2yr_gap_and_bt_invariants(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    m = BPRPredictor(global_step=10)
    # Skip 14 redundant toy-season GMM EM refits on the _phys_A conditioning loop;
    # full gmm.roll() is exercised directly on `mg` below and in bpr_parity_test.py.
    monkeypatch.setattr(m.gmm, "roll", lambda: None)
    for yr in range(2002, 2016):
        m.start_season(yr)
        ev = _event(f"{yr}e1", year=yr)
        for i in range(20):
            cl = CompLevel.QM if i < 15 else CompLevel.F
            m.update(
                ev,
                _match(
                    f"{yr}e1_{cl}{i + 1}",
                    f"{yr}e1",
                    ("frc1", "frc2", "frc3"),
                    ("frc4", "frc5", "frc6"),
                    60 + (i % 7) * 5,
                    40 + (i % 5) * 4,
                    comp_level=cl,
                    match_number=i + 1,
                    year=yr,
                    actual_ts=1000000000 + yr * 30000000 + i * 600,
                ),
            )
    m.start_season(2016)
    kp = m.pr.effect_prior_k
    assert np.allclose(np.diag(m._phys_A)[10:12], [kp, kp], atol=1e-9)
    assert np.allclose(m._phys_w, np.linalg.solve(m._phys_A, m._phys_b), atol=1e-12)

    # 2020 -> 2022 2-year gap (skipping 0-match 2021 official season).
    pr = BPRPrior()
    mg = BPRPredictor(prior=pr)
    mg.start_season(2020)
    ev20 = _event("2020e1", year=2020)
    for i in range(8):
        mg.update(
            ev20,
            _match(
                f"2020e1_qm{i + 1}",
                "2020e1",
                ("frc1", "frc2", "frc3"),
                ("frc4", "frc5", "frc6"),
                105,
                50,
                match_number=i + 1,
                year=2020,
                actual_ts=1583000000 + 600 * i,
            ),
        )
    mg.end_season(2020)
    c20_mu, _, c20_s = mg.graph.career["frc1"]
    bt20_m, bt20_v, bt20_s = mg.bt.prog_w["frc1"]
    assert c20_s == 2020 and bt20_s == 2020

    mg.start_season(2022)
    mu_p22, sig_p22 = mg.graph._predict_career("frc1", 2022)
    assert abs(mu_p22[0] - (pr.rho_prog**2) * c20_mu[0]) < 1e-12
    assert abs(mu_p22[1] - (pr.rho_robot**2) * c20_mu[1]) < 1e-12
    assert np.all(np.linalg.eigvalsh(sig_p22) > 0.0)
    bt_m22, bt_v22 = mg.bt._prior("frc1", "2022e1", 14.0)
    rho2 = pr.bt_rho**2
    assert abs(bt_m22 - rho2 * bt20_m) < 1e-12
    assert abs(bt_v22 - ((rho2**2) * bt20_v + (1.0 - rho2**2) * pr.bt_var)) < 1e-12

    # BradleyTerryGraph zero career-prior double-counting.
    dm = {f"frc{i}": 14.0 for i in range(1, 15)}
    bt = BradleyTerryGraph(pr)
    bt.reset_season(2023)
    bt.prog_w["frc1"] = (0.0, 0.08, 2023)
    bt.reset_season(2024)
    _, v_prior = bt._prior("frc1", "2024e1", 14.0)
    bt.update("2024e1", ("frc1", "frc2", "frc3"), ("frc4", "frc5", "frc6"), 0.5, dm)
    bt.end_season(2024)
    _, v_after, _ = bt.prog_w["frc1"]
    assert v_after > 0.85 * v_prior


def test_dynamic_2027_plus_bonus_key_discovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend.common.game_specific.seasons.default import DefaultGame

    class _MockGame2027(DefaultGame):
        def ranking_bonus_rp_breakdown_fields(self) -> tuple[str, ...]:
            return ("customRp1Achieved", "customRp2Achieved")

    m = BPRPredictor()
    m.start_season(2027)
    ev = _event("2027test", year=2027)

    # Without GameSpecifics fields for 2027, no phantom bonus RP keys are emitted.
    p0 = m.predict_match(
        ev,
        _match(
            "2027test_qm1",
            "2027test",
            ("frc1", "frc2", "frc3"),
            ("frc4", "frc5", "frc6"),
            year=2027,
            actual_ts=None,
        ),
    )
    assert "prob_rp_1" not in p0["red"]
    assert "prob_rp_3" not in p0["red"]

    # Once 2027 GameSpecifics declares 2 bonus RP fields, FallbackBonusModel discovers rp_1 and rp_2.
    monkeypatch.setattr(
        "backend.common.predictions.bpr.predictor.game_for_season",
        lambda _s: _MockGame2027(),
    )
    for i in range(6):
        m.update(
            ev,
            _match(
                f"2027test_qm{i + 1}",
                "2027test",
                ("frc1", "frc2", "frc3"),
                ("frc4", "frc5", "frc6"),
                120,
                90,
                match_number=i + 1,
                year=2027,
                bd_r={"customRp1Achieved": True, "customRp2Achieved": False, "rp": 4},
                bd_b={"customRp1Achieved": False, "customRp2Achieved": True, "rp": 1},
            ),
        )
    p1 = m.predict_match(
        ev,
        _match(
            "2027test_qm7",
            "2027test",
            ("frc1", "frc2", "frc3"),
            ("frc4", "frc5", "frc6"),
            match_number=7,
            year=2027,
            actual_ts=None,
        ),
    )
    assert "prob_rp_1" in p1["red"] and "prob_rp_2" in p1["red"]
    assert "prob_rp_3" not in p1["red"]


def test_tba_boundary_tz_independence_errors_and_gamespecifics_alignment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Naive UTC datetime conversion must be 100% independent of host TZ and ignore post_result_time.
    ev = _event("2024tz", year=2024)
    m_hist = _match(
        "2024tz_qm1",
        "2024tz",
        ("frc1", "frc2", "frc3"),
        ("frc4", "frc5", "frc6"),
        95,
        55,
        actual_ts=1710000000,
        post_result_ts=1710000900,
        bd_r=_bd_2024(20, melody=True, ensemble=True),
        bd_b=_bd_2024(10, melody=False, ensemble=False),
    )
    m_query_a = _match(
        "2024tz_qm2",
        "2024tz",
        ("frc1", "frc2", "frc3"),
        ("frc4", "frc5", "frc6"),
        match_number=2,
        scheduled_ts=1710001200,
        actual_ts=None,
        post_result_ts=1710099999,
    )
    m_query_b = _match(
        "2024tz_qm2",
        "2024tz",
        ("frc1", "frc2", "frc3"),
        ("frc4", "frc5", "frc6"),
        match_number=2,
        scheduled_ts=1710001200,
        actual_ts=None,
        post_result_ts=None,
    )

    preds_by_tz = []
    for tz in ("UTC", "America/Los_Angeles"):
        monkeypatch.setenv("TZ", tz)
        p = BPRPredictor()
        p.start_season(2024)
        p.update(ev, m_hist)
        pa = p.predict_match(ev, m_query_a)
        pb = p.predict_match(ev, m_query_b)
        assert pa == pb, "post_result_time leaked into predict_match!"
        preds_by_tz.append(pa)
    assert preds_by_tz[0] == preds_by_tz[1]

    # 2. Native Python JSON scalars and well-formed score_gmm.
    _assert_native_json_scalars(preds_by_tz[0])
    json.dumps(preds_by_tz[0])
    gmm = preds_by_tz[0]["red"]["score_gmm"]
    assert len(gmm["weights"]) == len(gmm["means"]) == len(gmm["stds"]) >= 1
    assert sum(gmm["weights"]) == pytest.approx(1.0, abs=1e-12)
    assert all(w > 0.0 for w in gmm["weights"])
    assert all(s > 0.0 for s in gmm["stds"])
    assert gmm["means"] == sorted(gmm["means"])

    # 3. Empty alliance teams and unplayed update() raise ValueError safely.
    p_err = BPRPredictor()
    p_err.start_season(2024)
    empty_match = _match("2024tz_sf1m1", "2024tz", (), ("frc4", "frc5", "frc6"))
    with pytest.raises(ValueError, match="missing red or blue alliance teams"):
        p_err.predict_match(ev, empty_match)
    with pytest.raises(ValueError, match="unplayed match"):
        p_err.update(ev, m_query_a)

    # 4. GameSpecifics2016..2026 + 2021 Infinite Recharge fallback alignment + 2016/2017 PO bonuses.
    for year in range(2016, 2027):
        ev_yr = _event(
            f"{year}chk",
            year=year,
            ev_type=int(EventType.OFFSEASON if year == 2021 else EventType.REGIONAL),
        )
        m_qm = _match(
            f"{year}chk_qm1",
            ev_yr.key_name,
            ("frc1", "frc2", "frc3"),
            ("frc4", "frc5", "frc6"),
            year=year,
            actual_ts=None,
        )
        m_po = _match(
            f"{year}chk_f1m1",
            ev_yr.key_name,
            ("frc1", "frc2", "frc3"),
            ("frc4", "frc5", "frc6"),
            comp_level=CompLevel.F,
            year=year,
            actual_ts=None,
        )
        pred_model = BPRPredictor()
        pred_model.start_season(year)
        pq = pred_model.predict_match(ev_yr, m_qm)
        pp = pred_model.predict_match(ev_yr, m_po)

        n_bonus = len(
            get_game(2020 if year == 2021 else year).ranking_bonus_rp_breakdown_fields()
        )
        expected_fields = tuple(f"prob_rp_{idx + 1}" for idx in range(n_bonus))
        absent_fields = tuple(f"prob_rp_{idx + 1}" for idx in range(n_bonus, 3))
        for field in expected_fields:
            assert field in pq["red"] and field in pq["blue"]
            if year in (2016, 2017):
                assert field in pp["red"] and field in pp["blue"]
            else:
                assert field not in pp["red"] and field not in pp["blue"]
        for field in absent_fields:
            assert field not in pq["red"] and field not in pq["blue"]
            assert field not in pp["red"] and field not in pp["blue"]

    # 5. 2020 and 2021 rule_met aligns rp_1=Energized (stage3Activated), rp_2=Operational (endgame>=65).
    for yr in (2020, 2021):
        rm = rule_met(yr, "reg", {"stage3Activated": True, "endgamePoints": 40}, {})
        assert rm == {"rp_1": 1, "rp_2": 0}
        rm2 = rule_met(yr, "reg", {"stage3Activated": False, "endgamePoints": 65}, {})
        assert rm2 == {"rp_1": 0, "rp_2": 1}

    # 6. 2015 non-finals playoff matches (winning_alliance == "" despite unequal scores) resolve from scores.
    ev15 = _event("2015casj", year=2015)
    m15_qf = _match(
        "2015casj_qf1m1",
        "2015casj",
        ("frc1", "frc2", "frc3"),
        ("frc4", "frc5", "frc6"),
        120,
        80,
        comp_level=CompLevel.QF,
        year=2015,
    )
    assert m15_qf.winning_alliance == ""
    p15 = BPRPredictor()
    p15.start_season(2015)
    p15.update(ev15, m15_qf)
    sr, sb = p15.bt.side_sums(
        "2015casj", ("frc1", "frc2", "frc3"), ("frc4", "frc5", "frc6"), {}
    )
    assert sr > 0.0 and sb < 0.0


def test_score_gmm_reconstructs_exact_score_pmf() -> None:
    """Verify score_gmm matches the issued score PMF's CDF across early, blended, steady, and 2016 PO regimes."""
    from backend.common.predictions.bpr.distribution import ndtr

    def _reconstruct_cdf(score_gmm: ScoreGMM, n_bins: int) -> np.ndarray:
        edges = np.arange(n_bins, dtype=float) + 0.5
        w = np.asarray(score_gmm["weights"], dtype=float)
        mu = np.asarray(score_gmm["means"], dtype=float)
        sd = np.asarray(score_gmm["stds"], dtype=float)
        cdf = (w[:, None] * ndtr((edges[None, :] - mu[:, None]) / sd[:, None])).sum(
            axis=0
        )
        cdf[-1] = 1.0
        return cdf

    m = BPRPredictor()
    m.start_season(2024)
    ev = _event("2024gmm", year=2024)
    for i in range(10):
        m.update(
            ev,
            _match(
                f"2024gmm_qm{i + 1}",
                "2024gmm",
                ("frc1", "frc2", "frc3"),
                ("frc4", "frc5", "frc6"),
                95 + (i % 4) * 5,
                65 + (i % 3) * 4,
                match_number=i + 1,
                bd_r=_bd_2024(20),
                bd_b=_bd_2024(14),
            ),
        )

    query = _match(
        "2024gmm_qm11",
        "2024gmm",
        ("frc1", "frc2", "frc3"),
        ("frc4", "frc5", "frc6"),
        match_number=11,
        actual_ts=None,
    )

    # 1. Early season (n_m <= 200): 5 global components.
    p_early = m.predict_match(ev, query)
    pre_early, _ = m._forecast(
        ev.key_name,
        ("frc1", "frc2", "frc3"),
        ("frc4", "frc5", "frc6"),
        CompLevel.QM,
        1710000000,
        EventType.REGIONAL,
        2024,
    )
    assert pre_early.red.pmf is not None
    assert len(p_early["red"]["score_gmm"]["weights"]) <= 5
    cdf_gmm = _reconstruct_cdf(p_early["red"]["score_gmm"], len(pre_early.red.pmf))
    cdf_pmf = np.cumsum(pre_early.red.pmf)
    assert float(np.max(np.abs(cdf_gmm - cdf_pmf))) < 3e-3

    # 2. Mid-season global<->bucket blend (200 < n_m < 600 with fitted bucket): up to 10 components.
    bk_key = m.gmm._key(pre_early.red.x_clean, True)
    bk = m.gmm.buckets[bk_key]
    bk.cur[:] = bk.norm * 100.0
    bk.cur_n = 100.0
    bk._fit(20, m.gmm._bucket_mass(bk), cur=True)
    m.scale.n = 800  # n_m = 400 -> blend weight w = 0.5
    p_blend = m.predict_match(ev, query)
    pre_blend, _ = m._forecast(
        ev.key_name,
        ("frc1", "frc2", "frc3"),
        ("frc4", "frc5", "frc6"),
        CompLevel.QM,
        1710000000,
        EventType.REGIONAL,
        2024,
    )
    assert pre_blend.red.pmf is not None
    assert 5 < len(p_blend["red"]["score_gmm"]["weights"]) <= 10
    assert sum(p_blend["red"]["score_gmm"]["weights"]) == pytest.approx(1.0, abs=1e-12)
    cdf_blend = _reconstruct_cdf(p_blend["red"]["score_gmm"], len(pre_blend.red.pmf))
    assert float(np.max(np.abs(cdf_blend - np.cumsum(pre_blend.red.pmf)))) < 3e-3

    # 3. Steady state (n_m >= 600, full bucket weight w = 1.0): back to <= 5 components.
    m.scale.n = 1600  # n_m = 800
    bk.cur_n = 300.0
    p_steady = m.predict_match(ev, query)
    pre_steady, _ = m._forecast(
        ev.key_name,
        ("frc1", "frc2", "frc3"),
        ("frc4", "frc5", "frc6"),
        CompLevel.QM,
        1710000000,
        EventType.REGIONAL,
        2024,
    )
    assert pre_steady.red.pmf is not None
    assert len(p_steady["red"]["score_gmm"]["weights"]) <= 5
    cdf_steady = _reconstruct_cdf(p_steady["red"]["score_gmm"], len(pre_steady.red.pmf))
    assert float(np.max(np.abs(cdf_steady - np.cumsum(pre_steady.red.pmf)))) < 3e-3

    # 4. 2016 playoff bonus-shift mixture: matches shifted PMF CDF accurately.
    m16 = BPRPredictor()
    m16.start_season(2016)
    ev16 = _event("2016po", year=2016)
    for i in range(6):
        m16.update(
            ev16,
            _match(
                f"2016po_qm{i + 1}",
                "2016po",
                ("frc1", "frc2", "frc3"),
                ("frc4", "frc5", "frc6"),
                110,
                85,
                match_number=i + 1,
                year=2016,
            ),
        )
    po16 = _match(
        "2016po_f1m1",
        "2016po",
        ("frc1", "frc2", "frc3"),
        ("frc4", "frc5", "frc6"),
        comp_level=CompLevel.F,
        year=2016,
        actual_ts=None,
    )
    p16 = m16.predict_match(ev16, po16)
    pre16, _ = m16._forecast(
        ev16.key_name,
        ("frc1", "frc2", "frc3"),
        ("frc4", "frc5", "frc6"),
        CompLevel.F,
        1710000000,
        EventType.REGIONAL,
        2016,
    )
    assert pre16.red.pmf is not None
    assert sum(p16["red"]["score_gmm"]["weights"]) == pytest.approx(1.0, abs=1e-12)
    cdf_po16 = _reconstruct_cdf(p16["red"]["score_gmm"], len(pre16.red.pmf))
    assert float(np.max(np.abs(cdf_po16 - np.cumsum(pre16.red.pmf)))) < 3e-3


def test_ndtr_ndtri_accuracy_edges_and_rp_values_sync() -> None:
    """Verify stdlib ndtr/ndtri round-trip, symmetry, shapes, edges, and GameSpecifics rp_values."""
    from backend.common.game_specific.registry import get_game
    from backend.common.predictions.bpr.distribution import ndtr, ndtri
    from backend.common.predictions.bpr.rulebook import rp_values

    assert ndtr(0.0) == pytest.approx(0.5, abs=1e-15)
    assert ndtri(0.5) == 0.0
    assert ndtri(0.0) == -math.inf
    assert ndtri(1.0) == math.inf
    assert math.isnan(ndtri(-0.1))
    assert math.isnan(ndtri(1.1))
    assert math.isnan(ndtri(math.nan))

    ps = np.array(
        [1e-12, 1e-6, 0.01, 0.25, 0.5, 0.75, 0.99, 1.0 - 1e-6, 1.0 - 1e-12], dtype=float
    )
    zs = ndtri(ps)
    assert zs.shape == ps.shape
    roundtrip = ndtr(zs)
    assert roundtrip.shape == ps.shape
    assert np.allclose(roundtrip, ps, atol=1e-14)
    # Exact dyadic complements avoid float64 cancellation near 1.0.
    sym_ps = np.array(
        [2.0**-10, 2.0**-4, 0.25, 0.5, 0.75, 1.0 - 2.0**-4, 1.0 - 2.0**-10]
    )
    sym_zs = ndtri(sym_ps)
    assert np.allclose(sym_zs + sym_zs[::-1], 0.0, atol=1e-14)

    # Large array path (> 64 elements) matches scalar path to machine precision.
    grid = np.linspace(-8.0, 8.0, 250).reshape(5, 50)
    grid_cdf = ndtr(grid)
    assert grid_cdf.shape == (5, 50)
    assert np.allclose(grid_cdf + ndtr(-grid), 1.0, atol=1e-14)

    # rulebook.rp_values stays aligned with GameSpecifics.ranking_win_points().
    for year in range(2016, 2028):
        game = get_game(2020 if year == 2021 else year)
        assert rp_values(year) == (game.ranking_win_points(), 1)

    # Non-numeric 2024 endGameTotalStagePoints and malformed rp fields are safely ignored.
    m24 = BPRPredictor()
    m24.start_season(2024)
    ev24 = _event("2024bad", year=2024)
    bd_bad = {
        "endGameRobot1": "StageLeft",
        "endGameRobot2": "StageRight",
        "endGameRobot3": "None",
        "endGameTotalStagePoints": "bad",
        "rp": "x",
        "tba_rpEarned": float("nan"),
    }
    m24.update(
        ev24,
        _match(
            "2024bad_qm1",
            "2024bad",
            ("frc1", "frc2", "frc3"),
            ("frc4", "frc5", "frc6"),
            80,
            60,
            year=2024,
            bd_r=bd_bad,
            bd_b=bd_bad,
        ),
    )


def test_nan_clamp_and_season_mismatch_fail_loudly() -> None:
    """NaN must propagate out of clamp() and predict_match(), and mismatched season must raise."""
    from backend.common.predictions.bpr.rulebook import clamp

    assert math.isnan(clamp(math.nan, 0.0, 1.0))

    m = BPRPredictor()
    ev24 = _event("2024err", year=2024)
    qm24 = _match(
        "2024err_qm1",
        "2024err",
        ("frc1", "frc2", "frc3"),
        ("frc4", "frc5", "frc6"),
        year=2024,
        actual_ts=None,
    )
    # Calling predict_match before start_season (or for wrong season) raises loudly.
    with pytest.raises(ValueError, match="does not match event year"):
        m.predict_match(ev24, qm24)
    m.start_season(2023)
    with pytest.raises(ValueError, match="does not match event year"):
        m.predict_match(ev24, qm24)

    # Corrupting win_link weights with NaN must raise instead of silently clamping to 0.999999.
    m.start_season(2024)
    m.win_link.w[0] = math.nan
    with pytest.raises(ValueError, match="Non-finite win probability"):
        m.predict_match(ev24, qm24)
