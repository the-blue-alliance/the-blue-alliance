import datetime
import json
import os
import subprocess
import sys
from typing import Any, Dict, Optional
from unittest.mock import patch

import pytest
import pytz
from google.appengine.api import taskqueue
from google.appengine.ext import ndb, testbed
from werkzeug.test import Client

from backend.common.consts.comp_level import CompLevel
from backend.common.consts.event_type import EventType
from backend.common.helpers.season_helper import SeasonHelper
from backend.common.models.event import Event
from backend.common.models.event_details import EventDetails
from backend.common.models.match import Match
from backend.common.predictions.bpr import BPRPredictor
from backend.common.predictions.storage import PredictionStorage


def _seed_start_of_season(year: int) -> None:
    pred = BPRPredictor()
    pred.start_season(year)
    PredictionStorage().save_start_of_season(year, pred)


@pytest.fixture(autouse=True)
def auto_use_gcs_stub(gcs_stub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "testbed-test")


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
    match_number: int,
    red_score: int = 120,
    blue_score: int = 90,
    breakdown: Optional[Dict[str, Any]] = None,
    updated: Optional[datetime.datetime] = None,
) -> Match:
    red = ["frc1", "frc2", "frc3"]
    blue = ["frc4", "frc5", "frc6"]
    m = Match(
        id=f"{event_key}_qm{match_number}",
        event=ndb.Key(Event, event_key),
        year=year,
        comp_level=CompLevel.QM,
        set_number=1,
        match_number=match_number,
        alliances_json=json.dumps(
            {
                "red": {"teams": red, "score": red_score, "surrogates": [], "dqs": []},
                "blue": {
                    "teams": blue,
                    "score": blue_score,
                    "surrogates": [],
                    "dqs": [],
                },
            }
        ),
        score_breakdown_json=json.dumps(breakdown) if breakdown is not None else None,
        team_key_names=red + blue,
    )
    m.put()
    if updated is not None:
        m.updated = updated
        Match.updated._auto_now = False
        try:
            m.put()
        finally:
            Match.updated._auto_now = True
    return m


def _bd_2026(red_pts: int, blue_pts: int) -> Dict[str, Any]:
    return {
        "red": {
            "totalPoints": red_pts,
            "energizedAchieved": True,
            "superchargedAchieved": False,
            "traversalAchieved": False,
        },
        "blue": {
            "totalPoints": blue_pts,
            "energizedAchieved": False,
            "superchargedAchieved": False,
            "traversalAchieved": False,
        },
    }


def test_season_replay_dirty_check_dedupe_and_force(
    tasks_cpu_client: Client,
    taskqueue_stub: testbed.taskqueue_stub.TaskQueueServiceStub,
) -> None:
    _seed_start_of_season(2026)
    now_utc = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    _put_event("2026rep", 2026)
    _put_match(
        "2026rep",
        2026,
        1,
        125,
        85,
        _bd_2026(125, 85),
        updated=now_utc - datetime.timedelta(hours=1),
    )

    # Before any replay exists, dirty check is True -> enqueues replay task with PT daily dedupe name.
    today_tag = datetime.datetime.now(pytz.timezone("America/Los_Angeles")).strftime(
        "%Y%m%d"
    )
    r1 = tasks_cpu_client.get(
        "/backend-tasks-b2/enqueue/math/predictions_season_replay/2026"
    )
    assert r1.status_code == 200
    tasks = taskqueue_stub.get_filtered_tasks(queue_names="predictions")
    assert len(tasks) == 1
    assert tasks[0].url == "/backend-tasks-b2/do/math/predictions_season_replay/2026"
    assert tasks[0].name == f"predictions-replay-2026-{today_tag}"

    # Duplicate non-forced enqueue on the same day is deduplicated cleanly.
    r1_dup = tasks_cpu_client.get(
        "/backend-tasks-b2/enqueue/math/predictions_season_replay/2026"
    )
    assert r1_dup.status_code == 200
    assert b"already enqueued" in r1_dup.data
    assert len(taskqueue_stub.get_filtered_tasks(queue_names="predictions")) == 1

    # Explicit TombstonedTaskError is also handled cleanly.
    with patch(
        "backend.tasks_cpu.handlers.predictions.taskqueue.add",
        side_effect=taskqueue.TombstonedTaskError,
    ):
        r1_tomb = tasks_cpu_client.get(
            "/backend-tasks-b2/enqueue/math/predictions_season_replay/2026"
        )
    assert r1_tomb.status_code == 200
    assert b"already enqueued" in r1_tomb.data
    taskqueue_stub.FlushQueue("predictions")

    # Execute the replay task: writes shadow outputs without touching Datastore EventDetails.
    do_resp = tasks_cpu_client.get(tasks[0].url)
    assert do_resp.status_code == 200
    store = PredictionStorage()
    assert store.load_shadow_event(2026, "2026rep") is not None
    assert store.load_shadow_summary(2026) is not None
    assert EventDetails.get_by_id("2026rep") is None

    # Immediately after replay (no newer matches), enqueue and do both skip cleanly!
    r_skip = tasks_cpu_client.get(
        "/backend-tasks-b2/enqueue/math/predictions_season_replay/2026"
    )
    assert r_skip.status_code == 200
    assert b"Skipped" in r_skip.data
    assert taskqueue_stub.get_filtered_tasks(queue_names="predictions") == []

    with patch(
        "backend.common.predictions.runner.PredictionRunner.run_season_replay"
    ) as mock_replay:
        r_do_skip = tasks_cpu_client.get(
            "/backend-tasks-b2/do/math/predictions_season_replay/2026"
        )
    assert r_do_skip.status_code == 200
    assert b"Skipped" in r_do_skip.data
    mock_replay.assert_not_called()

    # Taskqueue header suppresses response body.
    r_skip_tq = tasks_cpu_client.get(
        "/backend-tasks-b2/enqueue/math/predictions_season_replay/2026",
        headers={"X-Appengine-Taskname": "cron"},
    )
    assert r_skip_tq.status_code == 200
    assert r_skip_tq.data == b""

    # Updating an unrelated historical match (2019) does NOT trigger a 2026 replay.
    _put_event("2019old", 2019)
    _put_match(
        "2019old",
        2019,
        1,
        80,
        60,
        updated=now_utc + datetime.timedelta(hours=1),
    )
    r_still_skip = tasks_cpu_client.get(
        "/backend-tasks-b2/enqueue/math/predictions_season_replay/2026"
    )
    assert r_still_skip.status_code == 200
    assert taskqueue_stub.get_filtered_tasks(queue_names="predictions") == []

    # `?force=1` bypasses both dirty check and daily task-name deduplication.
    r_force1 = tasks_cpu_client.get(
        "/backend-tasks-b2/enqueue/math/predictions_season_replay/2026?force=1"
    )
    r_force2 = tasks_cpu_client.get(
        "/backend-tasks-b2/enqueue/math/predictions_season_replay/2026?force=1"
    )
    assert r_force1.status_code == 200
    assert r_force2.status_code == 200
    forced_tasks = taskqueue_stub.get_filtered_tasks(queue_names="predictions")
    assert len(forced_tasks) == 2
    assert (
        forced_tasks[0].url
        == "/backend-tasks-b2/do/math/predictions_season_replay/2026?force=1"
    )
    taskqueue_stub.FlushQueue("predictions")

    # Updating a 2026 match triggers the dirty check normally.
    _put_match(
        "2026rep",
        2026,
        2,
        140,
        100,
        _bd_2026(140, 100),
        updated=now_utc + datetime.timedelta(hours=2),
    )
    r_dirty = tasks_cpu_client.get(
        "/backend-tasks-b2/enqueue/math/predictions_season_replay/2026"
    )
    assert r_dirty.status_code == 200
    assert len(taskqueue_stub.get_filtered_tasks(queue_names="predictions")) == 1

    # Default route skips when a season has zero matches yet (Jan–Feb pre-season),
    # and enqueues using SeasonHelper.get_current_season() once a match exists.
    taskqueue_stub.FlushQueue("predictions")
    with patch.object(SeasonHelper, "get_current_season", return_value=2025):
        r_empty_def = tasks_cpu_client.get(
            "/backend-tasks-b2/enqueue/math/predictions_season_replay"
        )
    assert r_empty_def.status_code == 200
    assert b"Skipped" in r_empty_def.data
    assert taskqueue_stub.get_filtered_tasks(queue_names="predictions") == []

    _put_event("2025rep", 2025)
    _put_match("2025rep", 2025, 1, 100, 80)
    with patch.object(SeasonHelper, "get_current_season", return_value=2025):
        r_def = tasks_cpu_client.get(
            "/backend-tasks-b2/enqueue/math/predictions_season_replay"
        )
    assert r_def.status_code == 200
    tasks_def = taskqueue_stub.get_filtered_tasks(queue_names="predictions")
    assert len(tasks_def) == 1
    assert (
        tasks_def[0].url == "/backend-tasks-b2/do/math/predictions_season_replay/2025"
    )
    assert tasks_def[0].name == f"predictions-replay-2025-{today_tag}"

    # Invalid year (< 2002 or > max_season + 1) returns 400.
    for bad_year in (1999, 20260):
        assert (
            tasks_cpu_client.get(
                f"/backend-tasks-b2/enqueue/math/predictions_season_replay/{bad_year}"
            ).status_code
            == 400
        )
        assert (
            tasks_cpu_client.get(
                f"/backend-tasks-b2/do/math/predictions_season_replay/{bad_year}"
            ).status_code
            == 400
        )


def test_rebuild_chains_seasons_and_skips_empty_2021(
    tasks_cpu_client: Client,
    taskqueue_stub: testbed.taskqueue_stub.TaskQueueServiceStub,
) -> None:
    # Invalid bounds or run_id return 400.
    assert (
        tasks_cpu_client.get(
            "/backend-tasks-b2/enqueue/math/predictions_rebuild/2001/2022"
        ).status_code
        == 400
    )
    assert (
        tasks_cpu_client.get(
            "/backend-tasks-b2/enqueue/math/predictions_rebuild/2025/2020"
        ).status_code
        == 400
    )
    assert (
        tasks_cpu_client.get(
            "/backend-tasks-b2/enqueue/math/predictions_rebuild/2002/20260"
        ).status_code
        == 400
    )
    assert (
        tasks_cpu_client.get(
            "/backend-tasks-b2/do/math/predictions_rebuild/2002/20260"
        ).status_code
        == 400
    )
    assert (
        tasks_cpu_client.get(
            "/backend-tasks-b2/enqueue/math/predictions_rebuild/2020/2022?run_id=bad/id"
        ).status_code
        == 400
    )

    _seed_start_of_season(2020)
    _put_event("2020reg", 2020)
    _put_event("2021rem", 2021, event_type=EventType.REMOTE)  # Empty 2021
    _put_event("2022reg", 2022)
    _put_match(
        "2020reg",
        2020,
        1,
        115,
        80,
        {
            "red": {
                "totalPoints": 115,
                "shieldEnergizedRankingPoint": True,
                "shieldOperationalRankingPoint": False,
                "stage3Activated": True,
            },
            "blue": {
                "totalPoints": 80,
                "shieldEnergizedRankingPoint": False,
                "shieldOperationalRankingPoint": False,
                "stage3Activated": False,
            },
        },
    )
    _put_match(
        "2022reg",
        2022,
        1,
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

    # Enqueue start of rebuild 2020..2022 with explicit run_id for deterministic chain naming.
    r_enq = tasks_cpu_client.get(
        "/backend-tasks-b2/enqueue/math/predictions_rebuild/2020/2022?run_id=run42"
    )
    assert r_enq.status_code == 200
    tasks = taskqueue_stub.get_filtered_tasks(queue_names="predictions")
    assert [t.url for t in tasks] == [
        "/backend-tasks-b2/do/math/predictions_rebuild/2020/2022?run_id=run42"
    ]
    assert [t.name for t in tasks] == ["predictions-rebuild-2020-2022-run42"]

    # Duplicate enqueue with the same run_id is deduplicated cleanly.
    r_enq_dup = tasks_cpu_client.get(
        "/backend-tasks-b2/enqueue/math/predictions_rebuild/2020/2022?run_id=run42"
    )
    assert r_enq_dup.status_code == 200
    assert b"already enqueued" in r_enq_dup.data
    assert len(taskqueue_stub.get_filtered_tasks(queue_names="predictions")) == 1
    taskqueue_stub.FlushQueue("predictions")

    # Step 1 (2020): saves start_of_2022 directly and chains 2022 with deterministic name!
    r_2020 = tasks_cpu_client.get(
        "/backend-tasks-b2/do/math/predictions_rebuild/2020/2022?run_id=run42"
    )
    assert r_2020.status_code == 200
    store = PredictionStorage()
    assert store.load_start_of_season(2022) is not None
    assert store.load_start_of_season(2021) is None

    chained = taskqueue_stub.get_filtered_tasks(queue_names="predictions")
    assert [t.url for t in chained] == [
        "/backend-tasks-b2/do/math/predictions_rebuild/2022/2022?run_id=run42"
    ]
    assert [t.name for t in chained] == ["predictions-rebuild-2022-2022-run42"]

    # Simulated task retry for 2020 must NOT fork a duplicate 2022 rebuild chain!
    r_2020_retry = tasks_cpu_client.get(
        "/backend-tasks-b2/do/math/predictions_rebuild/2020/2022?run_id=run42"
    )
    assert r_2020_retry.status_code == 200
    assert len(taskqueue_stub.get_filtered_tasks(queue_names="predictions")) == 1
    taskqueue_stub.FlushQueue("predictions")

    # Step 2 (2022 final season): writes shadow summary, start_of_2023, and stops chaining.
    r_2022 = tasks_cpu_client.get(
        "/backend-tasks-b2/do/math/predictions_rebuild/2022/2022?run_id=run42"
    )
    assert r_2022.status_code == 200
    assert store.load_shadow_summary(2022) is not None
    assert store.load_start_of_season(2023) is not None
    assert taskqueue_stub.get_filtered_tasks(queue_names="predictions") == []


def test_missing_checkpoint_returns_200_without_retries(
    tasks_cpu_client: Client,
) -> None:
    """Missing start_of_{year} is deterministic; handlers return 200 to prevent 500 retry storms."""
    _put_event("2026miss", 2026)
    _put_match("2026miss", 2026, 1, 130, 90, _bd_2026(130, 90))

    r_rep = tasks_cpu_client.get(
        "/backend-tasks-b2/do/math/predictions_season_replay/2026?force=1"
    )
    assert r_rep.status_code == 200
    assert b"missing checkpoint" in r_rep.data

    r_reb = tasks_cpu_client.get(
        "/backend-tasks-b2/do/math/predictions_rebuild/2026/2026"
    )
    assert r_reb.status_code == 200
    assert b"missing checkpoint" in r_reb.data
    assert PredictionStorage().load_shadow_summary(2026) is None


def test_response_escapes_html() -> None:
    from backend.tasks_cpu.handlers.predictions import _response
    from backend.tasks_cpu.main import app

    with app.test_request_context("/"):
        resp = _response("<script>alert(1)</script>")
    assert resp.data == b"&lt;script&gt;alert(1)&lt;/script&gt;"


def test_tasks_cpu_startup_never_imports_bpr_or_runner() -> None:
    """F1 `py3-tasks-cpu-enqueue` shares `backend.tasks_cpu.main:app` and must stay lightweight."""
    code = (
        "import sys; "
        "import backend.tasks_cpu.main; "
        "assert 'scipy' not in sys.modules, 'scipy imported on tasks_cpu startup!'; "
        "assert 'backend.common.predictions.bpr' not in sys.modules, 'bpr imported on startup!'; "
        "assert 'backend.common.predictions.runner' not in sys.modules, 'runner imported on startup!'"
    )
    env = {**os.environ, "PYTHONPATH": "src"}
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
