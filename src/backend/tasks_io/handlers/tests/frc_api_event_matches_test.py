import datetime
import json
from typing import Dict, Optional
from unittest import mock

import pytest
from freezegun import freeze_time
from google.appengine.ext import ndb, testbed
from pyre_extensions import none_throws
from werkzeug.test import Client

from backend.common.consts.comp_level import CompLevel
from backend.common.consts.event_sync_type import EventSyncType
from backend.common.consts.event_type import EventType
from backend.common.futures import InstantFuture
from backend.common.models.event import Event
from backend.common.models.event_team import EventTeam
from backend.common.models.match import Match
from backend.common.models.team import Team
from backend.tasks_io.datafeeds.datafeed_fms_api import DatafeedFMSAPI


def create_event(
    official: bool,
    remap_teams: Optional[Dict[str, str]] = None,
    disable_sync_flags: int = 0,
    event_type: EventType = EventType.REGIONAL,
) -> None:
    Event(
        id="2020nyny",
        year=2020,
        event_short="nyny",
        event_type_enum=event_type,
        start_date=datetime.datetime(2020, 4, 1),
        end_date=datetime.datetime(2020, 4, 2),
        official=official,
        remap_teams=remap_teams,
        disable_sync_flags=disable_sync_flags,
    ).put()


def test_enqueue_bad_when(tasks_client: Client) -> None:
    resp = tasks_client.get("/tasks/enqueue/fmsapi_matches/asdf")
    assert resp.status_code == 404


@freeze_time("2020-4-1")
def test_enqueue_current(
    tasks_client: Client, taskqueue_stub: testbed.taskqueue_stub.TaskQueueServiceStub
) -> None:
    create_event(official=True)
    resp = tasks_client.get("/tasks/enqueue/fmsapi_matches/now")
    assert resp.status_code == 200
    assert len(resp.data) > 0

    tasks = taskqueue_stub.get_filtered_tasks(queue_names="datafeed")
    assert len(tasks) == 1

    expected_keys = ["2020nyny"]
    assert [f"/tasks/get/fmsapi_matches/{k}" for k in expected_keys] == [
        t.url for t in tasks
    ]


@freeze_time("2020-4-1")
def test_enqueue_current_skips_unofficial(
    tasks_client: Client, taskqueue_stub: testbed.taskqueue_stub.TaskQueueServiceStub
) -> None:
    create_event(official=False)
    resp = tasks_client.get("/tasks/enqueue/fmsapi_matches/now")
    assert resp.status_code == 200
    assert len(resp.data) > 0

    tasks = taskqueue_stub.get_filtered_tasks(queue_names="datafeed")
    assert len(tasks) == 0


@freeze_time("2020-4-1")
def test_enqueue_current_skips_sync_disabled(
    tasks_client: Client, taskqueue_stub: testbed.taskqueue_stub.TaskQueueServiceStub
) -> None:
    create_event(
        official=True,
        disable_sync_flags=(
            EventSyncType.EVENT_QUAL_MATCHES | EventSyncType.EVENT_PLAYOFF_MATCHES
        ),
    )
    resp = tasks_client.get("/tasks/enqueue/fmsapi_matches/now")
    assert resp.status_code == 200
    assert len(resp.data) > 0

    tasks = taskqueue_stub.get_filtered_tasks(queue_names="datafeed")
    assert len(tasks) == 0


@freeze_time("2020-4-1")
def test_enqueue_current_no_output_in_taskqueue(
    tasks_client: Client, taskqueue_stub: testbed.taskqueue_stub.TaskQueueServiceStub
) -> None:
    resp = tasks_client.get(
        "/tasks/enqueue/fmsapi_matches/now",
        headers={"X-Appengine-Taskname": "test"},
    )
    assert resp.status_code == 200
    assert len(resp.data) == 0

    tasks = taskqueue_stub.get_filtered_tasks(queue_names="datafeed")
    assert len(tasks) == 0


def test_enqueue_explicit_year(
    tasks_client: Client, taskqueue_stub: testbed.taskqueue_stub.TaskQueueServiceStub
) -> None:
    create_event(official=True)
    resp = tasks_client.get("/tasks/enqueue/fmsapi_matches/2020")
    assert resp.status_code == 200

    tasks = taskqueue_stub.get_filtered_tasks(queue_names="datafeed")
    assert len(tasks) == 1
    assert tasks[0].url == "/tasks/get/fmsapi_matches/2020nyny"


def test_enqueue_explicit_year_skips_unofficial(
    tasks_client: Client, taskqueue_stub: testbed.taskqueue_stub.TaskQueueServiceStub
) -> None:
    create_event(official=False)
    resp = tasks_client.get("/tasks/enqueue/fmsapi_matches/2020")
    assert resp.status_code == 200

    tasks = taskqueue_stub.get_filtered_tasks(queue_names="datafeed")
    assert len(tasks) == 0


def test_get_bad_key(tasks_client: Client) -> None:
    resp = tasks_client.get("/tasks/get/fmsapi_matches/asdf")
    assert resp.status_code == 404


@pytest.mark.filterwarnings("ignore::ResourceWarning")
def test_get_no_event(tasks_client: Client) -> None:
    resp = tasks_client.get("/tasks/get/fmsapi_matches/2020nyny")
    assert resp.status_code == 404


@mock.patch.object(DatafeedFMSAPI, "get_event_matches")
def test_get_no_matches(fmsapi_matches_mock, tasks_client: Client) -> None:
    create_event(official=True)
    fmsapi_matches_mock.return_value = InstantFuture([])

    resp = tasks_client.get("/tasks/get/fmsapi_matches/2020nyny")
    assert resp.status_code == 200
    assert len(resp.data) > 0


@mock.patch.object(DatafeedFMSAPI, "get_event_matches")
def test_get_no_matches_no_output_in_taskqueue(
    fmsapi_matches_mock, tasks_client: Client
) -> None:
    create_event(official=True)
    fmsapi_matches_mock.return_value = InstantFuture([])

    resp = tasks_client.get(
        "/tasks/get/fmsapi_matches/2020nyny",
        headers={"X-Appengine-Taskname": "test"},
    )
    assert resp.status_code == 200
    assert len(resp.data) == 0


@mock.patch.object(DatafeedFMSAPI, "get_event_matches")
def test_get(
    fmsapi_matches_mock,
    tasks_client: Client,
) -> None:
    create_event(official=True)
    matches = [
        Match(
            id="2020nyny_qm1",
            event=ndb.Key(Event, "2020nyny"),
            comp_level=CompLevel.QM,
            set_number=1,
            match_number=1,
            year=2020,
            alliances_json=json.dumps({"red": {"score": "-1"}, "blue": {"score": -1}}),
        )
    ]

    fmsapi_matches_mock.return_value = InstantFuture(matches)

    resp = tasks_client.get("/tasks/get/fmsapi_matches/2020nyny")
    assert resp.status_code == 200
    assert len(resp.data) > 0

    # Make sure we write objects
    assert Match.get_by_id("2020nyny_qm1") is not None


@pytest.mark.filterwarnings("ignore:divide by zero")
@mock.patch.object(DatafeedFMSAPI, "get_event_matches")
def test_get_remap_teams(
    fmsapi_matches_mock,
    tasks_client: Client,
    taskqueue_stub: testbed.taskqueue_stub.TaskQueueServiceStub,
) -> None:
    create_event(official=True, remap_teams={"frc254": "frc9000"})
    matches = [
        Match(
            id="2020nyny_qm1",
            event=ndb.Key(Event, "2020nyny"),
            comp_level=CompLevel.QM,
            set_number=1,
            match_number=1,
            year=2020,
            alliances_json=json.dumps(
                {
                    "red": {"score": "-1", "teams": ["frc254"]},
                    "blue": {"score": -1, "teams": []},
                }
            ),
            team_key_names=["frc254"],
        )
    ]

    fmsapi_matches_mock.return_value = InstantFuture(matches)

    resp = tasks_client.get("/tasks/get/fmsapi_matches/2020nyny")
    assert resp.status_code == 200
    assert len(resp.data) > 0

    # Make sure we write objects
    m = Match.get_by_id("2020nyny_qm1")
    assert m is not None
    assert m.team_key_names == ["frc9000"]


@mock.patch.object(DatafeedFMSAPI, "get_event_matches")
def test_get_creates_event_teams(
    fmsapi_matches_mock,
    tasks_client: Client,
) -> None:
    create_event(official=True)
    matches = [
        Match(
            id="2020nyny_sf1m1",
            event=ndb.Key(Event, "2020nyny"),
            comp_level=CompLevel.SF,
            set_number=1,
            match_number=1,
            year=2020,
            alliances_json=json.dumps(
                {
                    "red": {
                        "score": 100,
                        "teams": ["frc2337", "frc7166", "frc8280"],
                    },
                    "blue": {
                        "score": 90,
                        "teams": ["frc27", "frc3668", "frc7769"],
                    },
                }
            ),
            team_key_names=[
                "frc2337",
                "frc7166",
                "frc8280",
                "frc27",
                "frc3668",
                "frc7769",
            ],
        )
    ]

    fmsapi_matches_mock.return_value = InstantFuture(matches)

    resp = tasks_client.get("/tasks/get/fmsapi_matches/2020nyny")
    assert resp.status_code == 200

    # Every team that played a match gets bound to the event, even without
    # an award or pre-registered roster.
    et_team_ids = {
        et.team.id()
        for et in EventTeam.query(EventTeam.event == ndb.Key(Event, "2020nyny")).fetch()
    }
    assert et_team_ids == {
        "frc2337",
        "frc7166",
        "frc8280",
        "frc27",
        "frc3668",
        "frc7769",
    }

    # Stub Teams are created for any we haven't seen before.
    team = Team.get_by_id("frc2337")
    assert team is not None
    assert team.team_number == 2337


@mock.patch.object(DatafeedFMSAPI, "get_event_matches")
def test_get_strips_b_team_suffix_when_creating_event_teams(
    fmsapi_matches_mock,
    tasks_client: Client,
) -> None:
    create_event(official=True)
    matches = [
        Match(
            id="2020nyny_qm1",
            event=ndb.Key(Event, "2020nyny"),
            comp_level=CompLevel.QM,
            set_number=1,
            match_number=1,
            year=2020,
            alliances_json=json.dumps(
                {
                    "red": {"score": 10, "teams": ["frc254B"]},
                    "blue": {"score": 20, "teams": []},
                }
            ),
            team_key_names=["frc254B"],
        )
    ]

    fmsapi_matches_mock.return_value = InstantFuture(matches)

    resp = tasks_client.get("/tasks/get/fmsapi_matches/2020nyny")
    assert resp.status_code == 200

    # B-team suffixes are collapsed to the parent team number.
    et_team_ids = {
        et.team.id()
        for et in EventTeam.query(EventTeam.event == ndb.Key(Event, "2020nyny")).fetch()
    }
    assert et_team_ids == {"frc254"}


@mock.patch.object(DatafeedFMSAPI, "get_event_matches")
def test_delete_invalid(
    fmsapi_matches_mock,
    tasks_client: Client,
) -> None:
    create_event(official=True)
    # Red wins both matches, the third match is invalid
    matches = [
        Match(
            id="2020nyny_f1m1",
            event=ndb.Key(Event, "2020nyny"),
            comp_level=CompLevel.F,
            set_number=1,
            match_number=1,
            year=2020,
            alliances_json=json.dumps({"red": {"score": 20}, "blue": {"score": 10}}),
        ),
        Match(
            id="2020nyny_f1m2",
            event=ndb.Key(Event, "2020nyny"),
            comp_level=CompLevel.F,
            set_number=1,
            match_number=2,
            year=2020,
            alliances_json=json.dumps({"red": {"score": 20}, "blue": {"score": 10}}),
        ),
    ]

    fmsapi_matches_mock.return_value = InstantFuture(matches)

    # Add existing matches
    [m.put() for m in matches]
    Match(
        id="2020nyny_f1m3",
        event=ndb.Key(Event, "2020nyny"),
        comp_level=CompLevel.F,
        set_number=1,
        match_number=3,
        year=2020,
        alliances_json=json.dumps({"red": {"score": "-1"}, "blue": {"score": -1}}),
    ).put()

    resp = tasks_client.get("/tasks/get/fmsapi_matches/2020nyny")
    assert resp.status_code == 200
    assert len(resp.data) > 0

    # Make sure we write objects
    assert Match.get_by_id("2020nyny_f1m1") is not None
    assert Match.get_by_id("2020nyny_f1m2") is not None
    # Make sure we delete objects
    assert Match.get_by_id("2020nyny_f1m3") is None


@mock.patch.object(DatafeedFMSAPI, "get_event_matches")
def test_no_delete_invalid(
    fmsapi_matches_mock,
    tasks_client: Client,
) -> None:
    create_event(official=True)
    # Red and blue win one match each, we need to keep the third match
    matches = [
        Match(
            id="2020nyny_f1m1",
            event=ndb.Key(Event, "2020nyny"),
            comp_level=CompLevel.F,
            set_number=1,
            match_number=1,
            year=2020,
            alliances_json=json.dumps({"red": {"score": 20}, "blue": {"score": 10}}),
        ),
        Match(
            id="2020nyny_f1m2",
            event=ndb.Key(Event, "2020nyny"),
            comp_level=CompLevel.F,
            set_number=1,
            match_number=2,
            year=2020,
            alliances_json=json.dumps({"red": {"score": 10}, "blue": {"score": 20}}),
        ),
    ]

    fmsapi_matches_mock.return_value = InstantFuture(matches)

    # Add existing matches
    [m.put() for m in matches]
    Match(
        id="2020nyny_f1m3",
        event=ndb.Key(Event, "2020nyny"),
        comp_level=CompLevel.F,
        set_number=1,
        match_number=3,
        year=2020,
        alliances_json=json.dumps({"red": {"score": "-1"}, "blue": {"score": -1}}),
    ).put()

    resp = tasks_client.get("/tasks/get/fmsapi_matches/2020nyny")
    assert resp.status_code == 200
    assert len(resp.data) > 0

    # Make sure we write objects
    assert Match.get_by_id("2020nyny_f1m1") is not None
    assert Match.get_by_id("2020nyny_f1m2") is not None
    assert Match.get_by_id("2020nyny_f1m3") is not None


def create_match(team_keys: list[str]) -> Match:
    return Match(
        id="2020nyny_qm1",
        event=ndb.Key(Event, "2020nyny"),
        comp_level=CompLevel.QM,
        set_number=1,
        match_number=1,
        year=2020,
        alliances_json=json.dumps(
            {
                "red": {"score": -1, "teams": team_keys},
                "blue": {"score": -1, "teams": []},
            }
        ),
        team_key_names=team_keys,
    )


def event_team_ids() -> set[str]:
    return {
        et.team.id()
        for et in EventTeam.query(EventTeam.event == ndb.Key(Event, "2020nyny")).fetch()
    }


@pytest.mark.parametrize(
    "official, event_type",
    [
        (True, EventType.OFFSEASON),
        (True, EventType.PRESEASON),
        (False, EventType.OFFSEASON),
        (False, EventType.REGIONAL),
    ],
)
@mock.patch.object(DatafeedFMSAPI, "get_event_matches")
def test_get_only_links_existing_teams_unless_official_and_in_season(
    fmsapi_matches_mock,
    tasks_client: Client,
    official: bool,
    event_type: EventType,
) -> None:
    create_event(official=official, event_type=event_type)
    Team(id="frc254", team_number=254, nickname="The Cheesy Poofs").put()
    fmsapi_matches_mock.return_value = InstantFuture(
        [create_match(["frc254", "frc9930"])]
    )

    resp = tasks_client.get("/tasks/get/fmsapi_matches/2020nyny")
    assert resp.status_code == 200

    assert Team.get_by_id("frc9930") is None
    assert event_team_ids() == {"frc254"}
    assert none_throws(Team.get_by_id("frc254")).nickname == "The Cheesy Poofs"


@mock.patch.object(DatafeedFMSAPI, "get_event_matches")
def test_get_stored_offseason_matches_do_not_create_teams(
    fmsapi_matches_mock,
    tasks_client: Client,
) -> None:
    create_event(official=True, event_type=EventType.OFFSEASON)
    create_match(["frc0", "frc9930"]).put()
    # FRC returns nothing, so only the stored match is processed
    fmsapi_matches_mock.return_value = InstantFuture([])

    for _ in range(2):
        resp = tasks_client.get("/tasks/get/fmsapi_matches/2020nyny")
        assert resp.status_code == 200

    assert Match.get_by_id("2020nyny_qm1") is not None
    assert Team.query().count() == 0
    assert event_team_ids() == set()


@mock.patch.object(DatafeedFMSAPI, "get_event_matches")
def test_get_ignores_team_zero(
    fmsapi_matches_mock,
    tasks_client: Client,
) -> None:
    create_event(official=True)
    fmsapi_matches_mock.return_value = InstantFuture([create_match(["frc0", "frc254"])])

    resp = tasks_client.get("/tasks/get/fmsapi_matches/2020nyny")
    assert resp.status_code == 200

    assert Team.get_by_id("frc0") is None
    assert event_team_ids() == {"frc254"}
