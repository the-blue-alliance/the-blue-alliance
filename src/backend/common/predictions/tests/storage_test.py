import datetime
import json
import pickle
from typing import Any, List, Tuple
from unittest.mock import patch

import pytest
from google.appengine.ext import ndb

from backend.common import storage
from backend.common.consts.comp_level import CompLevel
from backend.common.consts.event_type import EventType
from backend.common.models.event import Event
from backend.common.models.match import Match
from backend.common.predictions.bpr import BPR_MODEL_VERSION, BPRPredictor
from backend.common.predictions.storage import (
    DEFAULT_MODEL_VERSION,
    has_season_updates_since,
    PredictionStorage,
)
from backend.common.predictions.types import (
    ShadowBPRSummary,
    ShadowDeltaSummary,
    ShadowEventPredictions,
    ShadowMetricsSummary,
    ShadowSeasonSummary,
)


def _sample_summary(
    year: int = 2026,
    generated_utc: str = "2026-03-01T12:00:00Z",
    win_brier: float = 0.128,
) -> ShadowSeasonSummary:
    empty = ShadowMetricsSummary(
        num_matches=0,
        num_qual_matches=0,
        num_playoff_matches=0,
        win_accuracy=None,
        win_brier=None,
        score_mae=None,
    )
    return ShadowSeasonSummary(
        year=year,
        model_version=BPR_MODEL_VERSION,
        generated_utc=generated_utc,
        num_events=1,
        num_events_with_legacy=0,
        bpr=ShadowBPRSummary(
            num_matches=1,
            num_qual_matches=1,
            num_playoff_matches=0,
            win_accuracy=1.0,
            win_brier=win_brier,
            score_mae=10.0,
            max_payload_bytes=1234,
        ),
        bpr_matched=empty,
        legacy=empty,
        delta_bpr_minus_legacy=ShadowDeltaSummary(
            win_accuracy=None,
            win_brier=None,
            score_mae=None,
        ),
    )


def _sample_event_and_match() -> Tuple[Event, Match]:
    ev = Event(
        id="2026stor",
        year=2026,
        event_short="stor",
        event_type_enum=EventType.REGIONAL,
        start_date=datetime.datetime(2026, 3, 1),
        end_date=datetime.datetime(2026, 3, 3),
    )
    ev.put()
    m = Match(
        id="2026stor_qm1",
        event=ndb.Key(Event, "2026stor"),
        year=2026,
        comp_level=CompLevel.QM,
        set_number=1,
        match_number=1,
        alliances_json=json.dumps(
            {
                "red": {
                    "teams": ["frc1", "frc2", "frc3"],
                    "score": 130,
                    "surrogates": [],
                    "dqs": [],
                },
                "blue": {
                    "teams": ["frc4", "frc5", "frc6"],
                    "score": 90,
                    "surrogates": [],
                    "dqs": [],
                },
            }
        ),
        score_breakdown_json=json.dumps(
            {
                "red": {
                    "totalPoints": 130,
                    "energizedAchieved": True,
                    "superchargedAchieved": False,
                    "traversalAchieved": False,
                },
                "blue": {
                    "totalPoints": 90,
                    "energizedAchieved": False,
                    "superchargedAchieved": False,
                    "traversalAchieved": False,
                },
            }
        ),
        team_key_names=["frc1", "frc2", "frc3", "frc4", "frc5", "frc6"],
    )
    return ev, m


def test_default_model_version_matches_bpr() -> None:
    assert DEFAULT_MODEL_VERSION == BPR_MODEL_VERSION


def test_all_writes_pass_bytes_and_manifest_written_last() -> None:
    store = PredictionStorage()
    predictor = BPRPredictor()
    predictor.start_season(2026)

    recorded_writes: List[Tuple[str, Any]] = []
    real_write = storage.write

    def spy_write(
        file_name: str,
        content: str | bytes,
        content_type: str = "text/plain",
        bucket: str | None = None,
        metadata: dict[str, str | None] | None = None,
    ) -> None:
        assert isinstance(
            content, bytes
        ), f"Expected bytes for {file_name}, got {type(content)}"
        recorded_writes.append((file_name, content_type))
        real_write(
            file_name,
            content,
            content_type=content_type,
            bucket=bucket,
            metadata=metadata,
        )

    with patch.object(storage, "write", side_effect=spy_write):
        store.save_start_of_season(2026, predictor)
        assert [p for p, _ in recorded_writes] == [
            store.start_of_season_state_path(2026),
            store.start_of_season_manifest_path(2026),
        ]

        recorded_writes.clear()
        ev_pred = ShadowEventPredictions(
            model_version=BPR_MODEL_VERSION,
            match_predictions={"qual": {}, "playoff": {}},
            match_prediction_stats=None,
            stat_mean_vars=None,
            ranking_predictions=None,
            ranking_prediction_stats=None,
        )
        store.save_shadow_event(2026, "2026stor", ev_pred)
        store.save_shadow_summary(2026, _sample_summary(2026))
        assert [p for p, _ in recorded_writes] == [
            store.shadow_event_path(2026, "2026stor"),
            store.shadow_summary_path(2026),
        ]


def test_start_of_season_checkpoint_roundtrip() -> None:
    store = PredictionStorage()
    ev, match = _sample_event_and_match()

    predictor = BPRPredictor()
    predictor.start_season(2026)
    predictor.update(ev, match)

    start_manifest = store.save_start_of_season(2026, predictor)
    assert start_manifest.season == 2026

    reloaded_start = store.load_start_of_season(2026)
    assert reloaded_start is not None
    assert reloaded_start.predict_match(ev, match) == predictor.predict_match(ev, match)


def test_sha256_corruption_rejected_before_unpickling() -> None:
    store = PredictionStorage()
    predictor = BPRPredictor()
    predictor.start_season(2026)

    store.save_start_of_season(2026, predictor)

    path = store.start_of_season_state_path(2026)
    raw = storage.read(path)
    assert raw is not None
    tampered = bytes([raw[0] ^ 0xFF]) + raw[1:]
    storage.write(path, tampered, content_type="application/gzip")

    with patch.object(
        pickle,
        "load",
        side_effect=AssertionError("pickle.load must not be called on hash mismatch"),
    ):
        assert store.load_start_of_season(2026) is None


def test_runtime_version_mismatch_rejected_and_minor_drift_allowed() -> None:
    store = PredictionStorage()
    predictor = BPRPredictor()
    predictor.start_season(2026)

    # Hard mismatches (schema, model, major python/numpy, wrong season) are rejected before unpickling.
    for bad_field, bad_value in (
        ("schema_version", 999),
        ("model_version", "bpr_v9.9"),
        ("python_version", "4.0"),
        ("numpy_version", "99.0.0"),
        ("season", 2025),
    ):
        manifest = store.save_start_of_season(2026, predictor)
        data: dict[str, Any] = dict(manifest.to_dict())
        data[bad_field] = bad_value
        storage.write(
            store.start_of_season_manifest_path(2026),
            json.dumps(data).encode("utf-8"),
            content_type="application/json",
        )
        with patch.object(
            pickle,
            "load",
            side_effect=AssertionError(
                f"pickle.load called despite {bad_field} mismatch"
            ),
        ):
            assert store.load_start_of_season(2026) is None

    # Minor/patch Python or NumPy drift within the same major version still loads cleanly.
    for drift_field, drift_value in (
        ("python_version", "3.13"),
        ("numpy_version", "2.0.0"),
    ):
        manifest = store.save_start_of_season(2026, predictor)
        drift_data: dict[str, Any] = dict(manifest.to_dict())
        drift_data[drift_field] = drift_value
        storage.write(
            store.start_of_season_manifest_path(2026),
            json.dumps(drift_data).encode("utf-8"),
            content_type="application/json",
        )
        reloaded = store.load_start_of_season(2026)
        assert reloaded is not None
        assert reloaded.season == 2026

    # Unpickle errors (including TypeError/KeyError) return None cleanly.
    store.save_start_of_season(2026, predictor)
    for exc in (TypeError("bad"), KeyError("missing"), IndexError("oob")):
        with patch.object(pickle, "load", side_effect=exc):
            assert store.load_start_of_season(2026) is None


def test_shadow_event_summary_strict_json_and_dirty_check() -> None:
    store = PredictionStorage()
    ev_pred = ShadowEventPredictions(
        model_version=BPR_MODEL_VERSION,
        match_predictions={"qual": {}, "playoff": {}},
        match_prediction_stats=None,
        stat_mean_vars=None,
        ranking_predictions=None,
        ranking_prediction_stats=None,
    )
    path, payload_bytes = store.save_shadow_event(2026, "2026stor", ev_pred)
    assert path == "predictions/bpr_v4.5/shadow/2026/events/2026stor.json"
    assert payload_bytes > 0
    loaded_ev = store.load_shadow_event(2026, "2026stor")
    assert loaded_ev is not None
    assert loaded_ev["model_version"] == BPR_MODEL_VERSION

    # Without summary.json and with zero matches for 2026 (Jan–Feb pre-season),
    # dirty check returns False so B4_1G is not woken nightly.
    assert has_season_updates_since(store, 2026) is False

    # Once a 2026 match exists in Datastore, missing summary.json returns True.
    _, sample_match = _sample_event_and_match()
    sample_match.put()
    assert has_season_updates_since(store, 2026) is True

    future_ts = (
        datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        + datetime.timedelta(hours=1)
    ).isoformat() + "Z"
    summary = _sample_summary(2026, generated_utc=future_ts)
    s_path = store.save_shadow_summary(2026, summary)
    assert s_path == "predictions/bpr_v4.5/shadow/2026/summary.json"
    assert store.load_shadow_summary(2026) == summary

    # With a recent summary.json and no newer Match.updated, dirty check returns False.
    assert has_season_updates_since(store, 2026) is False

    # Strict RFC 8259 JSON: NaN/Inf must be rejected by storage serialization.
    with pytest.raises(ValueError):
        store.save_shadow_summary(2026, _sample_summary(2026, win_brier=float("nan")))
    with pytest.raises(ValueError):
        store.save_shadow_summary(2026, _sample_summary(2026, win_brier=float("inf")))
