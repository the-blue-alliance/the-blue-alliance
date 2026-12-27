"""Tests for BPR v7: corrected score evidence, robot roles, joint score law, and bonus tilt."""

from __future__ import annotations

import copy
import itertools
import math
import pickle
from typing import Any, Dict, List, Tuple

import numpy as np
import pytest

from backend.common.consts.alliance_color import AllianceColor
from backend.common.consts.event_type import EventType
from backend.common.models.event import Event
from backend.common.predictions.bpr import BPRPredictor
from backend.common.predictions.bpr.bonus_tilt import BonusTilt, FEATURE_DIM
from backend.common.predictions.bpr.distribution import ndtr, refit_gmm
from backend.common.predictions.bpr.joint import ScoreGrid, ScoreReadout
from backend.common.predictions.bpr.predictor import _alliance_comp, _soft_rank_residual
from backend.common.predictions.bpr.rulebook import (
    bin_obs,
    robot_obs,
    robot_points,
    rule_met,
    score_evidence,
    ScoreEvidence,
    Tier,
)
from backend.common.predictions.bpr.tasks import alliance_credits, TASKS
from backend.common.predictions.bpr.tests.golden_data import (
    build_event,
    build_match,
    load_golden,
)
from backend.common.predictions.types import BonusRPKey, MatchPrediction

RawMatch = Dict[str, Any]


def _raw_matches(year: int) -> Tuple[Dict[str, Dict[str, Any]], List[RawMatch]]:
    golden = load_golden()
    events = {k: e for k, e in golden["events"].items() if e["year"] == year}
    return events, [r["match"] for r in golden["records"] if r["year"] == year]


def _stream(year: int, min_matches: int) -> Tuple[Dict[str, Event], List[RawMatch]]:
    """Real matches of one season, repeated as renamed later events up to `min_matches`."""
    raw_events, raw = _raw_matches(year)
    events: Dict[str, Event] = {}
    out: List[RawMatch] = []
    for rep in itertools.count():
        if len(out) >= min_matches:
            return events, out
        for src in raw:
            m = copy.deepcopy(src)
            base = raw_events[src["event_key"]]
            ek = src["event_key"] + "abcdefgh"[rep]
            if ek not in events:
                events[ek] = build_event({**base, "key": ek, "event_short": ek[4:]})
            m["event_key"], m["key"] = ek, f"{ek}_{src['key'].split('_', 1)[1]}"
            for field in ("time", "actual_time"):
                if m[field] is not None:
                    m[field] += rep * 10 * 86400
            out.append(m)
    raise AssertionError("unreachable")


def _swap(raw: RawMatch) -> RawMatch:
    out = copy.deepcopy(raw)
    for field in ("alliances", "score_breakdown"):
        out[field] = {"red": raw[field]["blue"], "blue": raw[field]["red"]}
    out["winning_alliance"] = {"red": "blue", "blue": "red"}.get(
        raw["winning_alliance"], ""
    )
    return out


def _p_red(pred: MatchPrediction) -> float:
    won = pred["winning_alliance"] == AllianceColor.RED
    return pred["prob"] if won else 1.0 - pred["prob"]


def _layer3_state(m: BPRPredictor) -> bytes:
    return pickle.dumps((m.roles, m.readout, m.bonus_tilt))


# ---------------------------------------------------------------- score evidence
def test_2019_hab_line_gates_climb_credit() -> None:
    bd: Dict[str, Any] = {"habClimbPoints": 15, "sandStormBonusPoints": 6}
    for i, (start, line, end) in enumerate(
        (
            ("HabLevel2", "None", "HabLevel2"),
            ("HabLevel2", "CrossedHabLineInSandstorm", "HabLevel1"),
            ("HabLevel1", "CrossedHabLineInTeleop", "HabLevel3"),
        ),
        1,
    ):
        bd[f"preMatchLevelRobot{i}"] = start
        bd[f"habLineRobot{i}"] = line
        bd[f"endgameRobot{i}"] = end
    credits = robot_points(2019, bd, 3)
    assert credits == [0.0, 9.0, 12.0]
    assert sum(credits) == bd["habClimbPoints"] + bd["sandStormBonusPoints"]
    assert robot_obs(2019, bd, 3)["hab"] == [0, 1, 3]
    bd.pop("habLineRobot1")
    assert robot_points(2019, bd, 3) is None
    assert robot_obs(2019, bd, 3) == {}


def test_score_evidence_reconciles_adjustments_once() -> None:
    bd = {
        "autoPoints": 40,
        "teleopPoints": 142,
        "foulPoints": 15,
        "adjustPoints": -197,
        "totalPoints": 0,
        "breachPoints": 20,
        "capturePoints": 25,
        "robot1Auto": "Crossed",
        "robot2Auto": "None",
        "robot3Auto": "None",
    }
    # A DQ zeroes the official score, but the robots still scored 197 - 45 playoff bonus.
    assert score_evidence(2016, 0, bd, 3, False) == (152.0, [10.0, 0.0, 0.0], 15.0)
    links = {
        "autoPoints": 36,
        "teleopPoints": 98,
        "linkPoints": 35,
        "foulPoints": 0,
        "adjustPoints": -169,
        "totalPoints": 0,
    }
    assert score_evidence(2023, 0, links, 3, True).total == 169.0
    for bad in (
        {**bd, "totalPoints": 1},
        {**bd, "autoPoints": 41},
        {**bd, "teleopPoints": None},
        {**bd, "adjustPoints": math.nan},
        {**bd, "adjustPoints": 0},
    ):
        assert score_evidence(2016, 0, bad, 3, False) == ScoreEvidence(None, None, None)
    # Seasons without a rulebook keep the official score as is.
    assert score_evidence(2027, 88, None, 3, True) == ScoreEvidence(88.0, None, None)


def test_irreconcilable_score_masks_only_that_alliance() -> None:
    _, raw = _raw_matches(2024)
    events, _ = _stream(2024, 1)
    event = next(iter(events.values()))
    bad = copy.deepcopy(raw[0])
    bad["event_key"] = event.key_name
    bad["alliances"]["red"]["score"] = 0
    bad["alliances"]["red"]["dq_team_keys"] = bad["alliances"]["red"]["team_keys"]
    bad["score_breakdown"]["red"].update({"totalPoints": 0, "adjustPoints": -999})
    bad["winning_alliance"] = "blue"
    masked = bad["alliances"]["red"]["team_keys"][0]
    valid = bad["alliances"]["blue"]["team_keys"][0]

    models = (BPRPredictor(), BPRPredictor())
    for m, match in zip(models, (bad, _swap(bad))):
        m.start_season(2024)
        m.update(event, build_match(2024, match))
        assert m.scale.n == m.scale.tot.n == m.scale.sh.n == 1
        assert m.scale.rob.n == 3
        assert m.scale.tot.data_mean == bad["alliances"]["blue"]["score"]
        assert m.health.dq_sum == 3
        assert masked not in m.health.vol_sea and valid in m.health.vol_sea
        block = m.graph.events[event.key_name]
        # One shared and three robot rows, not eight with a fabricated zero score.
        assert np.linalg.matrix_rank(block.L_obs[: block.n, : block.n]) == 4
        assert m.roles is not None
        assert m.roles.history[valid].move_n == 1
        assert m.roles.history[masked].move_n == 0

    probe = {**raw[1], "event_key": event.key_name}
    a = models[0].predict_match(event, build_match(2024, probe))
    b = models[1].predict_match(event, build_match(2024, _swap(probe)))
    assert _p_red(a) + _p_red(b) == pytest.approx(1.0, abs=1e-12)
    assert a["red"]["score"] == pytest.approx(b["blue"]["score"], abs=1e-9)


def test_match_without_score_evidence_still_trains_the_win_link() -> None:
    events, raw = _stream(2024, 8)
    m = BPRPredictor()
    m.start_season(2024)
    for r in raw[:7]:
        m.update(events[r["event_key"]], build_match(2024, r))
    broken = copy.deepcopy(raw[7])
    for bd in broken["score_breakdown"].values():
        bd["adjustPoints"] = -999
    core = pickle.dumps((m.scale, m.graph))
    w = m.win_link.w.copy()
    m.update(events[broken["event_key"]], build_match(2024, broken))
    assert pickle.dumps((m.scale, m.graph)) == core
    assert not np.array_equal(m.win_link.w, w)


@pytest.mark.parametrize("tier,n", [("reg", 5), ("dcmp", 5), ("cmp", 7)])
def test_2025_missing_coopertition_flag_is_unknown(tier: Tier, n: int) -> None:
    def _side(count: int, top: int) -> Dict[str, Any]:
        def _row(k: int) -> Dict[str, bool]:
            return {f"node{c}": i < k for i, c in enumerate("ABCDEFGHIJKL")}

        rows = {"botRow": _row(count), "midRow": _row(count), "topRow": _row(top)}
        return {
            "autoReef": {k: _row(0) for k in rows} | {"trough": 0},
            "teleopReef": rows | {"trough": count},
            "wallAlgaeCount": 2,
            "coopertitionCriteriaMet": True,
        }

    own, other = _side(n, 0), _side(n, 0)
    other.pop("coopertitionCriteriaMet")
    # The algae count substantiates the missing flag.
    assert rule_met(2025, tier, own, other)["rp_2"] == 1
    assert bin_obs(2025, other, {})["coop"] == 1
    assert rule_met(2025, tier, own, {**other, "wallAlgaeCount": 1})["rp_2"] == 0
    other.pop("wallAlgaeCount")
    # With neither field, exactly three levels are neither an award nor a denial.
    assert "rp_2" not in rule_met(2025, tier, own, other)
    assert "rp_2" not in rule_met(2025, tier, other, own)
    assert "coop" not in bin_obs(2025, other, {})
    assert rule_met(2025, tier, _side(n - 1, 0), other)["rp_2"] == 0
    assert rule_met(2025, tier, _side(n, n), other)["rp_2"] == 1


def test_update_clock_falls_back_to_schedule_and_ignores_post_time() -> None:
    events, raw = _stream(2024, 12)
    models = [BPRPredictor() for _ in range(3)]
    for m in models:
        m.start_season(2024)
    for r in raw[:12]:
        ts = r["actual_time"] or r["time"]
        played = build_match(2024, {**r, "actual_time": ts, "time": ts - 900})
        scheduled = build_match(2024, {**r, "actual_time": None, "time": ts})
        posted = build_match(2024, {**r, "actual_time": None, "time": ts})
        assert played.actual_time is not None
        posted.post_result_time = played.actual_time.replace(year=2030)
        for m, match in zip(models, (played, scheduled, posted)):
            m.update(events[r["event_key"]], match)
    states = [pickle.dumps((m.health, m.graph.team_latest)) for m in models]
    assert states[0] == states[1] == states[2]


# -------------------------------------------------------------- soft-rank win features
def test_soft_rank_residual_is_centered_symmetric_and_neutral_on_ties() -> None:
    mu = np.array([0.12, -0.20, 0.03, 0.26, -0.03, 0.08])
    expected = _soft_rank_residual(mu, *_alliance_comp(mu, 0.05)[-2:])
    assert expected[0] < 0.0 < expected[1]
    for order in itertools.permutations(range(3)):
        for shift in (0.0, -1.0, 1.0):
            x = mu.reshape(3, 2)[list(order)].ravel() + shift
            got = _soft_rank_residual(x, *_alliance_comp(x, 0.05)[-2:])
            assert got == pytest.approx(expected, abs=1e-12)
    for n in (1, 2, 3, 4):
        x = np.zeros(6) if n == 3 else np.arange(2.0 * n)
        assert _soft_rank_residual(x, *_alliance_comp(x, 0.05)[-2:]) == (0.0, 0.0)


def test_soft_rank_slopes_learn_and_shrink_between_seasons() -> None:
    m = BPRPredictor()
    m.start_season(2023)
    x = np.zeros(13)
    x[11:] = (0.05, -0.02)
    m.win_link.update(x, 1.0)
    before = m.win_link.w[11:].copy()
    assert before[0] > 0.0 > before[1]
    m.start_season(2024)
    np.testing.assert_allclose(m.win_link.w[11:], 0.75 * before, atol=1e-12)


# -------------------------------------------------------------------- joint score law
def test_score_grid_matches_the_dense_joint_law() -> None:
    rng = np.random.default_rng(5)
    r, b = rng.dirichlet(np.ones(7)), rng.dirichlet(np.ones(9))
    grid = ScoreGrid(r, b)
    i, j = np.indices((9, 9))
    for target, tilt in ((0.5, 0.0), (0.15, 0.7), (0.87, -1.3)):
        a = grid.anchor(target)
        assert a is not None
        dense = np.outer(grid.r, grid.b) * np.exp(a * np.sign(i - j))
        assert dense[i > j].sum() + 0.5 * np.trace(dense) == pytest.approx(
            target * dense.sum(), abs=1e-12
        )
        dense *= np.exp(tilt * (grid.u[i] - grid.v[j]))
        dense /= dense.sum()
        law = grid.law(a, tilt)
        np.testing.assert_allclose(law.red, dense.sum(axis=1), atol=1e-12)
        np.testing.assert_allclose(law.blue, dense.sum(axis=0), atol=1e-12)
        assert law.draw == pytest.approx(float(np.trace(dense)), abs=1e-12)
        assert law.win == pytest.approx(
            float(dense[i > j].sum()) + 0.5 * law.draw, abs=1e-12
        )
        rank = grid.u[i] - grid.v[j]
        mean = float((dense * rank).sum())
        var = float((dense * (rank - mean) ** 2).sum())
        assert grid.rank_moments(law) == pytest.approx((mean, var), abs=1e-12)
    assert grid.surprises(99, -1) == pytest.approx((math.sqrt(1.5), -math.sqrt(1.5)))
    assert grid.supported(2, 3) and not grid.supported(7, 3)


def test_unreachable_joint_law_keeps_the_native_forecast(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Red always outscores blue on this support, so no tilt can make blue the favorite.
    assert ScoreGrid(np.array([0.0, 0.0, 1.0]), np.array([1.0])).anchor(0.3) is None

    events, raw = _stream(2024, 6)
    m = BPRPredictor()
    m.start_season(2024)
    monkeypatch.setattr(ScoreGrid, "anchor", lambda self, p_win: None)
    for r in raw[:5]:
        m.update(events[r["event_key"]], build_match(2024, r))
    assert m.scale.n == 10
    match = build_match(2024, raw[5])
    pred = m.predict_match(events[raw[5]["event_key"]], match)
    assert "expected_rp" in pred["red"]
    assert 0.0 < pred["tie_prob"] < 0.1


def test_readout_starts_at_the_anchor_and_shrinks_between_seasons() -> None:
    grid = ScoreGrid(np.array([0.1, 0.3, 0.4, 0.2]), np.array([0.2, 0.4, 0.3, 0.1]))
    readout = ScoreReadout(3)
    readout.w[:] = 0.2
    x = np.array([1.0, -0.5, 2.0])
    forecast = readout.forecast(grid, 0.6, x)
    assert forecast is not None
    assert readout.trust == 0.0
    assert forecast.win == pytest.approx(0.6, abs=1e-12)
    assert forecast.role.win > forecast.anchor.win
    # The role law moved toward the observed red win, so its trust and slopes both grow.
    readout.update(grid, forecast, x, 3, 0, 1.0)
    assert 0.0 < readout.trust < 1.0
    assert float(readout.w @ x) > 0.5
    w = readout.w.copy()
    readout.next_season()
    np.testing.assert_allclose(readout.w, 0.85 * w, atol=1e-15)


def test_refit_gmm_tracks_a_tilted_pmf() -> None:
    x = np.arange(200, dtype=float)
    weights, means, stds = (
        np.array([0.5, 0.5]),
        np.array([20.0, 60.0]),
        np.full(2, 15.0),
    )
    pmf = 0.5 * np.exp(-0.5 * ((x[None, :] - means[:, None]) / 15.0) ** 2).sum(axis=0)
    # Mass below zero is folded into score 0, as in BPR's own score PMFs.
    pmf[0] += float(pmf.sum()) * 0.5 * float(ndtr((-0.5 - 20.0) / 15.0))
    pmf *= 1.0 / (1.0 + np.exp(-(x - 50.0) / 10.0))
    pmf /= pmf.sum()

    def _cdf_error(w: np.ndarray, mu: np.ndarray, sd: np.ndarray) -> float:
        z = (x[None, :] + 0.5 - mu[:, None]) / sd[:, None]
        cdf = (w[:, None] * ndtr(z)).sum(axis=0)
        return float(np.abs(cdf - np.cumsum(pmf)).max())

    w, mu, sd = refit_gmm(weights, means, stds, pmf)
    assert float(w.sum()) == pytest.approx(1.0, abs=1e-9)
    assert float(w @ mu) == pytest.approx(float(pmf @ x), abs=0.05)
    assert _cdf_error(w, mu, sd) < 0.1 * _cdf_error(weights, means, stds)
    assert _cdf_error(w, mu, sd) < 0.01

    # Tail mass beyond +9 sigma from every initial component must still be recovered.
    tail_pmf = np.zeros(200, dtype=float)
    tail_pmf[195] = 1.0
    tw, tmu, tsd = refit_gmm(
        np.array([0.5, 0.5]), np.array([10.0, 20.0]), np.array([5.0, 5.0]), tail_pmf
    )
    assert float(tw.sum()) == pytest.approx(1.0, abs=1e-9)
    assert float(tw @ tmu) == pytest.approx(195.0, abs=1e-6)
    assert np.all(tsd > 0.0)


# ------------------------------------------------------------------------- role layer
@pytest.mark.parametrize("year", [2016, 2019, 2020, 2022, 2024, 2025, 2026])
def test_official_breakdowns_yield_complete_credits(year: int) -> None:
    """Real breakdowns of each season must resolve every partition and movement field."""
    _, raw = _raw_matches(year)
    n_complete = n_sides = 0
    for m in raw:
        for color in ("red", "blue"):
            side, bd = m["alliances"][color], m["score_breakdown"][color]
            teams, is_qm = side["team_keys"], m["comp_level"] == "qm"
            evidence = score_evidence(year, side["score"], bd, 3, is_qm)
            credits = alliance_credits(year, teams, evidence, bd)
            n_sides += 1
            if credits is None or np.isnan(credits.shared).any():
                continue
            n_complete += 1
            assert credits.teams == tuple(sorted(teams))
            assert None not in credits.moved
            assert evidence.robot is not None
            assert dict(zip(credits.teams, credits.robot)) == dict(
                zip(teams, evidence.robot)
            )
            assert np.all(credits.shared[1:5] <= credits.shared[0])
    assert n_complete >= 0.95 * n_sides


def test_credits_are_masked_when_they_cannot_be_trusted() -> None:
    _, raw = _raw_matches(2024)
    side, bd = raw[0]["alliances"]["red"], raw[0]["score_breakdown"]["red"]
    evidence = score_evidence(2024, side["score"], bd, 3, True)
    teams = side["team_keys"]
    no_task = {k: v for k, v in bd.items() if k != "teleopSpeakerNoteAmplifiedCount"}
    credits = alliance_credits(2024, teams, evidence, no_task)
    assert credits is not None
    assert math.isnan(credits.shared[2]) and not math.isnan(credits.shared[1])
    assert credits.moved == (None, None, None)
    assert alliance_credits(2024, teams, ScoreEvidence(None, None, None), bd) is None
    assert alliance_credits(2024, teams, evidence, None) is None
    assert 2027 not in TASKS
    assert alliance_credits(2027, teams, evidence, bd) is None


@pytest.mark.parametrize("year", [2019, 2024, 2025, 2026])
def test_role_layer_is_symmetric_read_only_and_isolated(year: int) -> None:
    events, raw = _stream(year, 85 if year >= 2025 else 50)
    probe = raw[-1]
    for r in reversed(raw):
        if r["comp_level"] == "qm":
            probe = r
            break
    m, mirror = BPRPredictor(), BPRPredictor()
    for model in (m, mirror):
        model.start_season(year)
    for r in raw:
        event = events[r["event_key"]]
        m.update(event, build_match(year, r))
        mirror.update(event, build_match(year, _swap(r)))
    assert m.roles is not None and m.roles.posterior is not None
    assert m.readout is not None
    assert np.linalg.norm(m.readout.w) > 0.0
    assert all(link.n > 0 for link in m.bonus_tilt.links.values())
    # Real rosters are larger than the block's starting size.
    assert max(len(b.idx) for b in m.roles.posterior.events.values()) > 24
    # Force both corrections on so that the checks below exercise them.
    for model in (m, mirror):
        assert model.readout is not None
        model.readout._trust_xy = 0.5 * model.readout._trust_xx
        model.bonus_tilt._trust_xy = 0.5 * model.bonus_tilt._trust_xx

    event = events[probe["event_key"]]
    before = pickle.dumps(m)
    base = m.predict_match(event, build_match(year, probe))
    for perm in itertools.permutations(range(3)):
        shuffled = copy.deepcopy(probe)
        red = probe["alliances"]["red"]["team_keys"]
        shuffled["alliances"]["red"]["team_keys"] = [red[i] for i in perm]
        same = m.predict_match(event, build_match(year, shuffled))
        flip = mirror.predict_match(event, build_match(year, _swap(shuffled)))
        assert _p_red(same) == pytest.approx(_p_red(base), abs=1e-12)
        assert _p_red(same) + _p_red(flip) == pytest.approx(1.0, abs=1e-12)
        assert same["tie_prob"] == pytest.approx(flip["tie_prob"], abs=1e-12)
        for got, want in ((same["red"], flip["blue"]), (same["blue"], flip["red"])):
            assert got["score"] == pytest.approx(want["score"], abs=1e-9)
            assert got["expected_rp"] == pytest.approx(want["expected_rp"], abs=1e-9)
            assert got["prob_rp_1"] == pytest.approx(want["prob_rp_1"], abs=1e-9)
            assert got["prob_rp_2"] == pytest.approx(want["prob_rp_2"], abs=1e-9)
            if year == 2026:
                assert got["prob_rp_2"] <= got["prob_rp_1"]
    # Win, tie, and loss come from one law, so the three masses always sum to one.
    assert base["red"]["win_rp_prob"] + base["blue"]["win_rp_prob"] + base[
        "tie_prob"
    ] == pytest.approx(1.0, abs=1e-12)
    assert pickle.dumps(m) == before

    # The published forecast differs from the native one that Layers 1 and 2 learn from.
    match = build_match(year, probe)
    native = m._prematch(
        event.key_name,
        tuple(probe["alliances"]["red"]["team_keys"]),
        tuple(probe["alliances"]["blue"]["team_keys"]),
        match.comp_level,
        probe["actual_time"] or probe["time"],
        EventType(event.event_type_enum),
        year,
    )
    assert abs(native.p_win - _p_red(base)) > 1e-6
    assert (
        max(
            abs(native.red.bonus["rp_1"] - base["red"]["prob_rp_1"]),
            abs(native.red.bonus["rp_2"] - base["red"]["prob_rp_2"]),
        )
        > 1e-6
    )

    # Offseason matches never reach the role layer.
    state = _layer3_state(m)
    off = build_event(
        {
            "key": f"{year}off",
            "year": year,
            "event_short": "off",
            "event_type": int(EventType.OFFSEASON),
        }
    )
    m.update(off, build_match(year, {**probe, "event_key": off.key_name}))
    assert _layer3_state(m) == state

    # An unmapped future season falls back to Layers 1 and 2, and keeps the learned slopes.
    slopes = m.readout.w.copy()
    m.start_season(2027)
    assert m.roles is None and not m.bonus_tilt.links
    fut = build_event(
        {
            "key": "2027fut",
            "year": 2027,
            "event_short": "fut",
            "event_type": int(EventType.REGIONAL),
        }
    )
    future = m.predict_match(
        fut,
        build_match(2027, {**probe, "event_key": "2027fut", "score_breakdown": None}),
    )
    assert 0.5 <= future["prob"] < 1.0
    np.testing.assert_array_equal(m.readout.w, slopes)


def test_core_layers_never_learn_from_the_role_layer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import backend.common.predictions.bpr.distribution as dist

    monkeypatch.setattr(dist, "_GMM_PRIOR_CACHE", None)
    events, raw = _stream(2024, 45)
    m = BPRPredictor()
    m.start_season(2024)
    for r in raw[:45]:
        m.update(events[r["event_key"]], build_match(2024, r))
    monkeypatch.setattr(BPRPredictor, "_joint_eligible", lambda *args: False)
    core = BPRPredictor()
    core.start_season(2024)
    for r in raw[:45]:
        core.update(events[r["event_key"]], build_match(2024, r))
    for name in ("scale", "graph", "health", "bt", "win_link", "gmm", "bonus"):
        assert pickle.dumps(getattr(m, name)) == pickle.dumps(getattr(core, name))
    assert pickle.dumps(m.rp_joint) == pickle.dumps(core.rp_joint)


# ------------------------------------------------------------------------- bonus tilt
def test_bonus_tilt_skips_missing_labels_and_keeps_nesting() -> None:
    grid = ScoreGrid(np.array([0.1, 0.3, 0.4, 0.2]), np.array([0.2, 0.4, 0.3, 0.1]))
    law = ScoreReadout(1).forecast(grid, 0.6, None)
    assert law is not None
    means = np.random.default_rng(7).normal(size=(2, 3, 6))
    tilt = BonusTilt()
    assert tilt.propose({"rp_1": 0.5}, {"rp_1": 0.5}, means, law) is None
    tilt.start_season(("rp_1", "rp_2"))
    red: Dict[BonusRPKey, float] = {"rp_1": 0.4, "rp_2": 0.39}
    blue: Dict[BonusRPKey, float] = {"rp_1": 0.6, "rp_2": 0.2}
    # A native probability of exactly 0 or 1 is a rule, not an estimate to correct.
    assert tilt.propose({**red, "rp_2": 0.0}, blue, means, law) is None
    assert tilt.propose({"rp_1": 0.4}, blue, means, law) is None

    first = tilt.propose(red, blue, means, law)
    assert first is not None
    assert first.features.shape == (2, 2, FEATURE_DIM)
    np.testing.assert_allclose(first.raw, first.native, atol=1e-15)
    tilt.observe(first, {"rp_1": 1}, {})
    assert tilt.links["rp_1"].n == 1 and tilt.links["rp_2"].n == 0
    assert tilt.trust == 0.0

    for _ in range(200):
        tilt.observe(first, {"rp_1": 0, "rp_2": 1}, {"rp_1": 1, "rp_2": 0})
    learned = tilt.propose(red, blue, means, law)
    assert learned is not None
    assert learned.raw[0, 0] < 0.4 < learned.raw[1, 0]
    assert learned.raw[0, 1] > learned.raw[0, 0]
    tilt.observe(learned, {"rp_1": 0, "rp_2": 1}, {"rp_1": 1, "rp_2": 0})
    assert 0.0 < tilt.trust <= 1.0
    tilt._trust_xy = tilt._trust_xx
    issued_red, issued_blue = tilt.issue(learned, (("rp_1", "rp_2"),))
    assert issued_red["rp_2"] == issued_red["rp_1"]
    assert issued_red["rp_1"] == pytest.approx(learned.raw[0, 0], abs=1e-12)
    assert issued_blue["rp_2"] == pytest.approx(learned.raw[1, 1], abs=1e-12)
    # Tilts restart each season, but the trust weight carries over.
    tilt.start_season(("rp_1", "rp_2"))
    assert tilt.links["rp_1"].n == 0 and tilt.trust == 1.0
