"""Multi-season deterministic golden regression tests for BPR."""

from __future__ import annotations

import json
from typing import Optional

import numpy as np

from backend.common.consts.alliance_color import AllianceColor
from backend.common.consts.event_type import EventType
from backend.common.predictions.bpr import BPRPredictor
from backend.common.predictions.bpr.distribution import ndtr
from backend.common.predictions.bpr.tests.golden_data import (
    build_event,
    build_match,
    load_golden,
)


def test_bpr_multi_season_golden_regression() -> None:
    """Verify BPR predictions stay within 1e-9 of the v7 golden outputs across seven seasons.

    Covers 2016 (tba_rpEarned + playoff bonus shifts), 2019 (HAB line credit + roles without a
    shared autonomous score), 2020 (GameSpecifics2020 RP alignment), 2022 (skipping empty 2021
    official season), 2024 (roles, joint score law, and bonus correction all active), 2025 (3
    bonus RPs + 3-pt win RP + Coopertition), and 2026 (nested Supercharged <= Energized +
    2-robot AUTO tower cap). `score_gmm` is checked directly against the emitted score PMF.
    """
    golden = load_golden()
    events = {ek: build_event(ev) for ek, ev in golden["events"].items()}

    predictor = BPRPredictor()
    cur_year: Optional[int] = None
    pmf_checks = 0
    role_forecasts = {2019: 0, 2024: 0}

    for rec in golden["records"]:
        year = int(rec["year"])
        if year != cur_year:
            predictor.start_season(year)
            cur_year = year

        raw_m = rec["match"]
        exp = rec["expected"]
        event = events[raw_m["event_key"]]
        match = build_match(year, raw_m)

        pred = predictor.predict_match(event, match)
        assert predictor.roles is not None
        if predictor.roles.ready:
            role_forecasts[year] += 1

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

        # Verify score mean, variance, RP summaries, and bonus probabilities (< 1e-9).
        for color in ("red", "blue"):
            got_side = pred[color]
            exp_side = exp[color]
            assert abs(got_side["score"] - exp_side["score"]) < 1e-9
            assert abs(got_side["score_var"] - exp_side["score_var"]) < 1e-9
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
            pre, _ = predictor._forecast(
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
            # Also verify the emitted score_gmm reconstructs the discrete score PMF's CDF.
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
                assert float(np.max(np.abs(cdf_gmm - np.cumsum(pmf_arr)))) < 3e-3
            pmf_checks += 1

        predictor.update(event, match)

    assert pmf_checks == 14
    assert role_forecasts == {2019: 18, 2024: 18}
