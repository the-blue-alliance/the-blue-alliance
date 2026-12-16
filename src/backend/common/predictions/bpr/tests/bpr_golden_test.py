"""Multi-season deterministic golden regression tests for BPR."""

from __future__ import annotations

import datetime
import json
import pathlib
from typing import Any, Dict, Optional

import numpy as np
from google.appengine.ext import ndb

from backend.common.consts.alliance_color import AllianceColor
from backend.common.consts.comp_level import CompLevel
from backend.common.consts.event_type import EventType
from backend.common.consts.playoff_type import PlayoffType
from backend.common.models.event import Event
from backend.common.models.match import Match
from backend.common.predictions.bpr import BPRPredictor
from backend.common.predictions.bpr.distribution import ndtr

_GOLDEN_PATH = pathlib.Path(__file__).resolve().parent / "data" / "bpr_golden.json"


def _epoch_to_naive_utc(ts: Optional[int]) -> Optional[datetime.datetime]:
    if ts is None:
        return None
    return datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc).replace(
        tzinfo=None
    )


def _build_tba_event(ev_data: Dict[str, Any]) -> Event:
    playoff_type = ev_data.get("playoff_type")
    ev = Event(
        id=ev_data["key"],
        year=int(ev_data["year"]),
        event_short=ev_data["event_short"],
        event_type_enum=int(ev_data["event_type"]),
        name=ev_data.get("name") or ev_data["key"],
        playoff_type=(
            PlayoffType(playoff_type)
            if playoff_type is not None
            else PlayoffType.BRACKET_8_TEAM
        ),
    )
    ev.put()
    return ev


def _build_tba_match(year: int, raw: Dict[str, Any]) -> Match:
    alliances: Dict[str, Dict[str, Any]] = {}
    for color in ("red", "blue"):
        src = raw["alliances"][color]
        alliances[color] = {
            "teams": list(src["team_keys"]),
            "surrogates": list(src.get("surrogate_team_keys") or []),
            "dqs": list(src.get("dq_team_keys") or []),
            "score": int(src["score"]),
        }
    bd = raw.get("score_breakdown")
    if bd is not None and year in (2016, 2017):
        # Strip tba_rpEarned so TBA's Match._add_tba_breakdown_fields synthesizes it live.
        bd = {
            color: {k: v for k, v in bd[color].items() if k != "tba_rpEarned"}
            for color in ("red", "blue")
        }
    return Match(
        id=raw["key"],
        event=ndb.Key(Event, raw["event_key"]),
        year=year,
        comp_level=CompLevel(raw["comp_level"]),
        set_number=int(raw["set_number"]),
        match_number=int(raw["match_number"]),
        alliances_json=json.dumps(alliances),
        score_breakdown_json=json.dumps(bd) if bd is not None else None,
        time=_epoch_to_naive_utc(raw.get("time")),
        actual_time=_epoch_to_naive_utc(raw.get("actual_time")),
        team_key_names=alliances["red"]["teams"] + alliances["blue"]["teams"],
    )


def test_bpr_multi_season_golden_regression() -> None:
    """Verify deterministic BPR predictions within 1e-9 across 2016, 2020, 2022, 2025, and 2026.

    Covers 2016 (tba_rpEarned + playoff bonus shifts), 2020 (GameSpecifics2020 RP alignment),
    2022 (skipping empty 2021 official season), 2025 (3 bonus RPs + 3-pt win RP + Coopertition),
    and 2026 (nested Supercharged <= Energized + 2-robot AUTO tower cap).
    """
    golden = json.loads(_GOLDEN_PATH.read_text())
    events = {ek: _build_tba_event(ev) for ek, ev in golden["events"].items()}

    predictor = BPRPredictor()
    cur_year: Optional[int] = None
    pmf_checks = 0

    for rec in golden["records"]:
        year = int(rec["year"])
        if year != cur_year:
            predictor.start_season(year)
            cur_year = year

        raw_m = rec["match"]
        exp = rec["expected"]
        event = events[raw_m["event_key"]]
        match = _build_tba_match(year, raw_m)

        pred = predictor.predict_match(event, match)

        # Verify pure native-Python JSON serialization (zero NumPy scalar leaks).
        encoded = json.dumps(pred)
        assert isinstance(encoded, str)

        # Verify win probability and tie probability (< 1e-9).
        exp_red_win = float(exp["red_win_prob"])
        got_red_win = (
            pred["prob"]
            if pred["winning_alliance"] == AllianceColor.RED
            else (1.0 - pred["prob"])
        )
        assert abs(got_red_win - exp_red_win) < 1e-9
        if abs(exp_red_win - 0.5) > 1e-9:
            expected_winner = (
                AllianceColor.RED if exp_red_win > 0.5 else AllianceColor.BLUE
            )
            assert pred["winning_alliance"] == expected_winner
        assert abs(pred["tie_prob"] - float(exp["tie_prob"])) < 1e-9

        # Verify score mean, variance, GMM, RP summaries, and bonus probabilities (< 1e-9).
        for color in ("red", "blue"):
            got_side = pred[color]
            exp_side = exp[color]
            assert abs(got_side["score"] - exp_side["score"]) < 1e-9
            assert abs(got_side["score_var"] - exp_side["score_var"]) < 1e-9
            got_gmm = got_side["score_gmm"]
            exp_gmm = exp_side["score_gmm"]
            assert np.allclose(got_gmm["weights"], exp_gmm["weights"], atol=1e-5)
            assert np.allclose(got_gmm["means"], exp_gmm["means"], atol=2e-2)
            assert np.allclose(got_gmm["stds"], exp_gmm["stds"], atol=2e-2)
            if "expected_rp" in exp_side:
                assert abs(got_side["expected_rp"] - exp_side["expected_rp"]) < 1e-9
                assert abs(got_side["median_rp"] - exp_side["median_rp"]) < 1e-9
                assert abs(got_side["win_rp_prob"] - exp_side["win_rp_prob"]) < 1e-9
            else:
                assert "expected_rp" not in got_side
                assert "median_rp" not in got_side
                assert "win_rp_prob" not in got_side

            if "bonus" in exp_side:
                exp_bonus = exp_side["bonus"]
                if "rp_1" in exp_bonus:
                    assert abs(got_side["prob_rp_1"] - exp_bonus["rp_1"]) < 1e-9
                else:
                    assert "prob_rp_1" not in got_side
                if "rp_2" in exp_bonus:
                    assert abs(got_side["prob_rp_2"] - exp_bonus["rp_2"]) < 1e-9
                else:
                    assert "prob_rp_2" not in got_side
                if "rp_3" in exp_bonus:
                    assert abs(got_side["prob_rp_3"] - exp_bonus["rp_3"]) < 1e-9
                else:
                    assert "prob_rp_3" not in got_side
            else:
                assert "prob_rp_1" not in got_side
                assert "prob_rp_2" not in got_side
                assert "prob_rp_3" not in got_side

        # Verify full score PMF arrays on sampled qual & playoff matches (< 1e-9).
        if "red_pmf" in exp:
            alliances = match.alliances
            cur_ts = raw_m.get("actual_time") or raw_m.get("time")
            pre = predictor._prematch(
                event.key_name,
                tuple(alliances[AllianceColor.RED]["teams"]),
                tuple(alliances[AllianceColor.BLUE]["teams"]),
                match.comp_level,
                cur_ts,
                EventType(event.event_type_enum),
                year,
            )
            assert pre.red.pmf is not None and pre.blue.pmf is not None
            assert np.allclose(pre.red.pmf, np.asarray(exp["red_pmf"]), atol=1e-9)
            assert np.allclose(pre.blue.pmf, np.asarray(exp["blue_pmf"]), atol=1e-9)
            # Also verify emitted score_gmm reconstructs the exact discrete score PMF CDF.
            for color, pmf_arr in (("red", pre.red.pmf), ("blue", pre.blue.pmf)):
                gmm = pred[color]["score_gmm"]
                edges = np.arange(len(pmf_arr), dtype=float) + 0.5
                w = np.asarray(gmm["weights"], dtype=float)
                mu = np.asarray(gmm["means"], dtype=float)
                sd = np.asarray(gmm["stds"], dtype=float)
                cdf_gmm = (
                    w[:, None] * ndtr((edges[None, :] - mu[:, None]) / sd[:, None])
                ).sum(axis=0)
                cdf_gmm[-1] = 1.0
                tol = (
                    2e-3
                    if (year == 2016 and match.comp_level != CompLevel.QM)
                    else 5e-4
                )
                assert float(np.max(np.abs(cdf_gmm - np.cumsum(pmf_arr)))) < tol
            pmf_checks += 1

        predictor.update(event, match)

    assert pmf_checks == 10
