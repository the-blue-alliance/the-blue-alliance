from unittest import mock

import pytest
from freezegun import freeze_time
from google.appengine.ext import testbed
from werkzeug.test import Client

from backend.common.consts.event_type import EventType
from backend.common.futures import InstantFuture
from backend.common.models.district import District
from backend.common.models.district_advancement import (
    ApiDistrictRankingTeamData,
    TeamDistrictAdvancement,
)
from backend.common.models.district_team import DistrictTeam
from backend.common.models.event import Event
from backend.common.models.team import Team
from backend.tasks_io.datafeeds.datafeed_fms_api import DatafeedFMSAPI
from backend.tasks_io.datafeeds.parsers.fms_api.fms_api_district_rankings_parser import (
    TParsedDistrictRankings,
)


def test_district_list_bad_year(tasks_client: Client) -> None:
    resp = tasks_client.get("/backend-tasks/get/district_list/asdf")
    assert resp.status_code == 404


@mock.patch.object(DatafeedFMSAPI, "get_district_list")
def test_district_list_get_year(api_mock, tasks_client: Client) -> None:
    api_mock.return_value = InstantFuture(
        [District(id="2020ne", year=2020, abbreviation="ne")]
    )

    resp = tasks_client.get("/backend-tasks/get/district_list/2020")
    assert resp.status_code == 200
    assert len(resp.data) > 0

    # Ensure we created models
    assert District.get_by_id("2020ne") is not None


@mock.patch.object(DatafeedFMSAPI, "get_district_list")
def test_district_list_get_year_no_output_in_taskqueue(
    api_mock, tasks_client: Client
) -> None:
    api_mock.return_value = InstantFuture(
        [District(id="2020ne", year=2020, abbreviation="ne")]
    )

    resp = tasks_client.get(
        "/backend-tasks/get/district_list/2020",
        headers={"X-Appengine-Taskname": "test"},
    )
    assert resp.status_code == 200
    assert len(resp.data) == 0

    # Ensure we created models
    assert District.get_by_id("2020ne") is not None


def test_district_rankings_bad_key(tasks_client: Client) -> None:
    resp = tasks_client.get("/backend-tasks/get/district_rankings/asdf")
    assert resp.status_code == 404


def test_district_rankings_no_district(tasks_client: Client) -> None:
    resp = tasks_client.get("/backend-tasks/get/district_rankings/2020ne")
    assert resp.status_code == 404


@mock.patch.object(DatafeedFMSAPI, "get_district_rankings")
def test_district_rankings(api_mock, tasks_client: Client) -> None:
    District(id="2020ne", year=2020, abbreviation="ne").put()
    advancement = {"frc254": TeamDistrictAdvancement(dcmp=True, cmp=True)}
    adjustments = {"frc254": 5}
    api_mock.return_value = InstantFuture(
        TParsedDistrictRankings(
            advancement=advancement, adjustments=adjustments, api_district_rankings={}
        )
    )

    resp = tasks_client.get(
        "/backend-tasks/get/district_rankings/2020ne",
    )
    assert resp.status_code == 200
    assert len(resp.data) > 0

    # Advancement was saved; adjustments were not touched by this endpoint
    d = District.get_by_id("2020ne")
    assert d is not None
    assert d.advancement == advancement
    assert d.adjustments is None


@mock.patch.object(DatafeedFMSAPI, "get_district_rankings")
def test_district_rankings_no_output_in_taskqueue(
    api_mock, tasks_client: Client
) -> None:
    District(id="2020ne", year=2020, abbreviation="ne").put()
    advancement = {"frc254": TeamDistrictAdvancement(dcmp=True, cmp=True)}
    adjustments = {"frc254": 5}
    api_mock.return_value = InstantFuture(
        TParsedDistrictRankings(
            advancement=advancement, adjustments=adjustments, api_district_rankings={}
        )
    )

    resp = tasks_client.get(
        "/backend-tasks/get/district_rankings/2020ne",
        headers={"X-Appengine-Taskname": "test"},
    )
    assert resp.status_code == 200
    assert len(resp.data) == 0

    d = District.get_by_id("2020ne")
    assert d is not None
    assert d.advancement == advancement
    assert d.adjustments is None


def test_district_adjustments_bad_key(tasks_client: Client) -> None:
    resp = tasks_client.get("/backend-tasks/get/district_adjustments/asdf")
    assert resp.status_code == 404


def test_district_adjustments_no_district(tasks_client: Client) -> None:
    resp = tasks_client.get("/backend-tasks/get/district_adjustments/2020ne")
    assert resp.status_code == 404


@mock.patch.object(DatafeedFMSAPI, "get_district_rankings")
def test_district_adjustments(api_mock, tasks_client: Client) -> None:
    District(id="2020ne", year=2020, abbreviation="ne").put()
    advancement = {"frc254": TeamDistrictAdvancement(dcmp=True, cmp=True)}
    adjustments = {"frc254": 5}
    api_mock.return_value = InstantFuture(
        TParsedDistrictRankings(
            advancement=advancement, adjustments=adjustments, api_district_rankings={}
        )
    )

    resp = tasks_client.get(
        "/backend-tasks/get/district_adjustments/2020ne",
    )
    assert resp.status_code == 200
    assert len(resp.data) > 0

    # Adjustments were saved; advancement was not touched by this endpoint
    d = District.get_by_id("2020ne")
    assert d is not None
    assert d.adjustments == adjustments
    assert d.advancement is None


@mock.patch.object(DatafeedFMSAPI, "get_district_rankings")
def test_district_adjustments_no_output_in_taskqueue(
    api_mock, tasks_client: Client
) -> None:
    District(id="2020ne", year=2020, abbreviation="ne").put()
    advancement = {"frc254": TeamDistrictAdvancement(dcmp=True, cmp=True)}
    adjustments = {"frc254": 5}
    api_mock.return_value = InstantFuture(
        TParsedDistrictRankings(
            advancement=advancement, adjustments=adjustments, api_district_rankings={}
        )
    )

    resp = tasks_client.get(
        "/backend-tasks/get/district_adjustments/2020ne",
        headers={"X-Appengine-Taskname": "test"},
    )
    assert resp.status_code == 200
    assert len(resp.data) == 0

    d = District.get_by_id("2020ne")
    assert d is not None
    assert d.adjustments == adjustments
    assert d.advancement is None


def test_refresh_and_event_recalculations_share_last_complete_rankings(
    tasks_client: Client, taskqueue_stub: testbed.taskqueue_stub.TaskQueueServiceStub
) -> None:
    # 2026 CA: both teams registered but earned no points; FIRST lists 9202 first.
    district_key = District(id="2026ca", year=2026, abbreviation="ca").put()
    evidence = {}
    for number, rank in [(2489, 296), (9202, 295)]:
        team = Team(id=f"frc{number}", team_number=number).put()
        DistrictTeam(
            id=f"2026ca_frc{number}", district_key=district_key, team=team, year=2026
        ).put()
        evidence[f"frc{number}"] = ApiDistrictRankingTeamData(
            rank=rank,
            total_points=0,
            team_age_points=0,
            event1_code=None,
            event1_points=0,
            event2_code=None,
            event2_points=0,
            district_cmp_code=None,
            district_cmp_points=0,
        )
    Event(
        id="2026catest",
        event_short="catest",
        year=2026,
        event_type_enum=EventType.DISTRICT,
        district_key=district_key,
    ).put()
    snapshot = TParsedDistrictRankings(
        advancement={}, adjustments={}, api_district_rankings=evidence
    )
    refresh = "/backend-tasks/get/district_adjustments/2026ca"
    headers = {"X-Appengine-Taskname": "test"}
    with mock.patch.object(
        DatafeedFMSAPI,
        "get_district_rankings",
        side_effect=[InstantFuture(snapshot), InstantFuture(None)],
    ) as fetch:
        for path in (
            refresh,
            "/tasks/math/do/district_points_calc/2026catest",
            refresh,
        ):
            assert tasks_client.get(path, headers=headers).status_code == 200
            [task] = taskqueue_stub.get_filtered_tasks(queue_names="default")
            taskqueue_stub.FlushQueue("default")
            assert task.url == "/tasks/math/do/district_rankings_calc/2026ca"
            assert tasks_client.get(task.url, headers=headers).status_code == 200
            district = District.get_by_id("2026ca")
            assert district is not None
            assert district.first_rankings == evidence
            assert [
                (r["team_key"], r["rank"], r["point_total"], r["event_points"])
                for r in district.rankings
            ] == [("frc9202", 1, 0, []), ("frc2489", 2, 0, [])]
    assert fetch.call_args_list == [mock.call("2026ca"), mock.call("2026ca")]


@pytest.mark.parametrize("endpoint", ["district_adjustments", "district_rankings"])
def test_incomplete_refresh_preserves_district_data(
    endpoint: str, tasks_client: Client
) -> None:
    adjustments = {"frc254": 5}
    advancement = {"frc254": TeamDistrictAdvancement(dcmp=True, cmp=False)}
    District(
        id="2020ne",
        year=2020,
        abbreviation="ne",
        adjustments=adjustments,
        advancement=advancement,
    ).put()
    with mock.patch.object(
        DatafeedFMSAPI, "get_district_rankings", return_value=InstantFuture(None)
    ):
        resp = tasks_client.get(f"/backend-tasks/get/{endpoint}/2020ne")
    assert resp.status_code == 502
    assert b"2020ne" not in resp.data
    district = District.get_by_id("2020ne")
    assert district is not None
    assert district.adjustments == adjustments
    assert district.advancement == advancement


@freeze_time("2020-4-1")
def test_enqueue_district_advancement_no_districts(
    tasks_client: Client, taskqueue_stub: testbed.taskqueue_stub.TaskQueueServiceStub
) -> None:
    resp = tasks_client.get("/tasks/enqueue/district_advancement/2020")
    assert resp.status_code == 200
    assert resp.data == b"Enqueued for: []"

    tasks = taskqueue_stub.get_filtered_tasks(queue_names="default")
    assert len(tasks) == 0


@freeze_time("2020-4-1")
def test_enqueue_district_advancement_with_districts(
    tasks_client: Client,
    taskqueue_stub: testbed.taskqueue_stub.TaskQueueServiceStub,
    ndb_stub,
) -> None:
    District(id="2020ne", year=2020, abbreviation="ne").put()
    District(id="2020fim", year=2020, abbreviation="fim").put()

    resp = tasks_client.get("/tasks/enqueue/district_advancement/2020")
    assert resp.status_code == 200

    tasks = taskqueue_stub.get_filtered_tasks(queue_names="default")
    assert len(tasks) == 2
    urls = sorted(task.url for task in tasks)
    assert urls == [
        "/backend-tasks/get/district_rankings/2020fim",
        "/backend-tasks/get/district_rankings/2020ne",
    ]
    taskqueue_stub.Clear()


@freeze_time("2020-4-1")
def test_enqueue_district_advancement_default_year(
    tasks_client: Client,
    taskqueue_stub: testbed.taskqueue_stub.TaskQueueServiceStub,
    ndb_stub,
) -> None:
    District(id="2020ne", year=2020, abbreviation="ne").put()

    resp = tasks_client.get("/tasks/enqueue/district_advancement")
    assert resp.status_code == 200

    tasks = taskqueue_stub.get_filtered_tasks(queue_names="default")
    assert len(tasks) == 1
    taskqueue_stub.Clear()


@freeze_time("2020-4-1")
def test_enqueue_district_advancement_no_output_in_taskqueue(
    tasks_client: Client, taskqueue_stub: testbed.taskqueue_stub.TaskQueueServiceStub
) -> None:
    resp = tasks_client.get(
        "/tasks/enqueue/district_advancement/2020",
        headers={"X-Appengine-Taskname": "test"},
    )
    assert resp.status_code == 200
    assert resp.data == b""
