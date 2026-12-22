import datetime
import json
from typing import List, Optional
from unittest import mock

import pytest
from freezegun import freeze_time
from google.appengine.ext import ndb
from werkzeug.test import Client

from backend.common.consts.alliance_color import AllianceColor
from backend.common.consts.comp_level import CompLevel
from backend.common.consts.event_sync_type import EventSyncType
from backend.common.consts.event_type import EventType
from backend.common.futures import InstantFuture
from backend.common.helpers.season_helper import SeasonHelper
from backend.common.models.event import Event
from backend.common.models.match import Match
from backend.common.sitevars.fms_api_secrets import (
    ContentType as FMSApiSecretsContentType,
    FMSApiSecrets,
)
from backend.tasks_io.datafeeds.datafeed_fms_api import DatafeedFMSAPI

EVENT_URL = "/tasks/admin/matches/stale/event/2020nyny"


@pytest.fixture(autouse=True)
def fms_api_secrets(ndb_stub) -> None:
    FMSApiSecrets.put(FMSApiSecretsContentType(username="user", authkey="authkey"))


def create_event(
    official: bool = True,
    end_date: datetime.datetime = datetime.datetime(2020, 4, 4),
    disable_sync_flags: int = 0,
) -> None:
    Event(
        id="2020nyny",
        year=2020,
        event_short="nyny",
        event_type_enum=EventType.REGIONAL if official else EventType.OFFSEASON,
        start_date=end_date - datetime.timedelta(days=2),
        end_date=end_date,
        official=official,
        disable_sync_flags=disable_sync_flags,
    ).put()


def make_match(
    comp_level: CompLevel,
    match_number: int,
    score: int = -1,
    red: Optional[List[str]] = None,
    set_number: int = 1,
) -> Match:
    key = Match.render_key_name("2020nyny", comp_level, set_number, match_number)
    return Match(
        id=key,
        event=ndb.Key(Event, "2020nyny"),
        comp_level=comp_level,
        set_number=set_number,
        match_number=match_number,
        year=2020,
        team_key_names=red or ["frc1", "frc2", "frc3"],
        alliances_json=json.dumps(
            {
                "red": {"score": score, "teams": red or ["frc1", "frc2", "frc3"]},
                "blue": {"score": score, "teams": ["frc4", "frc5", "frc6"]},
            }
        ),
    )


def put(*matches: Match) -> None:
    for m in matches:
        m.put()


def test_unauthenticated(tasks_client: Client) -> None:
    assert tasks_client.get(EVENT_URL).status_code == 401
    assert tasks_client.get("/tasks/admin/matches/stale/year/2020").status_code == 401


def test_index_unauthenticated(tasks_client: Client) -> None:
    assert tasks_client.get("/tasks/admin/matches/stale").status_code == 401


def test_index_links_every_year(tasks_client: Client, login_gae_admin) -> None:
    resp = tasks_client.get("/tasks/admin/matches/stale")
    assert resp.status_code == 200
    for year in SeasonHelper.get_valid_years():
        assert f'href="/tasks/admin/matches/stale/year/{year}"'.encode() in resp.data


def test_invalid_key(tasks_client: Client, login_gae_admin) -> None:
    resp = tasks_client.get("/tasks/admin/matches/stale/event/asdf")
    assert resp.status_code == 400


def test_missing_event(tasks_client: Client, login_gae_admin) -> None:
    assert tasks_client.get(EVENT_URL).status_code == 404


@freeze_time("2020-04-20")
@mock.patch.object(DatafeedFMSAPI, "get_event_matches")
def test_recent_event_does_nothing(
    fms_mock, tasks_client: Client, login_gae_admin
) -> None:
    create_event()
    put(make_match(CompLevel.QM, 1))

    resp = tasks_client.post(EVENT_URL)
    assert resp.status_code == 200
    assert b"Nothing to do yet" in resp.data
    fms_mock.assert_not_called()
    assert Match.get_by_id("2020nyny_qm1") is not None


@freeze_time("2020-06-01")
@mock.patch.object(DatafeedFMSAPI, "get_event_matches")
def test_preview_writes_nothing(
    fms_mock, tasks_client: Client, login_gae_admin
) -> None:
    create_event()
    put(make_match(CompLevel.QM, 1, score=10), make_match(CompLevel.QM, 2))
    fms_mock.return_value = InstantFuture([make_match(CompLevel.QM, 1, score=10)])

    resp = tasks_client.get(EVENT_URL)
    assert resp.status_code == 200
    assert b"Will delete 1 unplayed" in resp.data
    assert b"2020nyny_qm2" in resp.data
    assert Match.get_by_id("2020nyny_qm2") is not None


@freeze_time("2020-06-01")
@mock.patch.object(DatafeedFMSAPI, "get_event_matches")
def test_post_updates_then_drops_unplayed_missing_from_frc(
    fms_mock, tasks_client: Client, login_gae_admin
) -> None:
    create_event()
    put(
        make_match(CompLevel.QM, 1, score=10, red=["frc1", "frc2", "frc7"]),
        make_match(CompLevel.QM, 2),  # unplayed, FRC dropped it
        make_match(CompLevel.QM, 3, score=5),  # played, FRC doesn't list it
        make_match(CompLevel.QM, 4),  # unplayed, FRC still lists it
        make_match(CompLevel.F, 1, score=20),
        make_match(CompLevel.F, 3),  # unplayed tiebreaker FRC doesn't list
        make_match(CompLevel.PM, 1),  # practice matches are left alone
    )
    fms_mock.return_value = InstantFuture(
        [
            make_match(CompLevel.QM, 1, score=10, red=["frc1", "frc2", "frc3"]),
            make_match(CompLevel.QM, 4),
            make_match(CompLevel.F, 1, score=20),
        ]
    )

    resp = tasks_client.post(EVENT_URL)
    assert resp.status_code == 200
    assert b"deleted 2 stale matches" in resp.data

    assert Match.get_by_id("2020nyny_qm2") is None
    assert Match.get_by_id("2020nyny_f1m3") is None
    assert Match.get_by_id("2020nyny_qm3") is not None
    assert Match.get_by_id("2020nyny_qm4") is not None
    assert Match.get_by_id("2020nyny_pm1") is not None
    # FRC's lineup replaced the stale one
    assert red_teams("2020nyny_qm1") == ["frc1", "frc2", "frc3"]


def red_teams(key: str) -> List[str]:
    match = Match.get_by_id(key)
    assert match is not None
    return match.alliances[AllianceColor.RED]["teams"]


@freeze_time("2020-06-01")
@mock.patch.object(DatafeedFMSAPI, "get_event_matches")
def test_official_empty_fetch_prunes_nothing(
    fms_mock, tasks_client: Client, login_gae_admin
) -> None:
    create_event()
    put(make_match(CompLevel.QM, 1), make_match(CompLevel.F, 1))
    fms_mock.return_value = InstantFuture([])

    resp = tasks_client.post(EVENT_URL)
    assert resp.status_code == 200
    assert b"not pruning qualifications" in resp.data
    assert Match.get_by_id("2020nyny_qm1") is not None
    assert Match.get_by_id("2020nyny_f1m1") is not None


@freeze_time("2020-06-01")
@mock.patch.object(DatafeedFMSAPI, "get_event_matches")
def test_official_sync_disabled_level_not_pruned(
    fms_mock, tasks_client: Client, login_gae_admin
) -> None:
    create_event(disable_sync_flags=EventSyncType.EVENT_PLAYOFF_MATCHES)
    put(make_match(CompLevel.QM, 2), make_match(CompLevel.F, 1))
    fms_mock.return_value = InstantFuture([make_match(CompLevel.QM, 1, score=3)])

    resp = tasks_client.post(EVENT_URL)
    assert resp.status_code == 200
    assert Match.get_by_id("2020nyny_qm2") is None
    assert Match.get_by_id("2020nyny_f1m1") is not None


@freeze_time("2020-06-01")
@mock.patch.object(DatafeedFMSAPI, "get_event_matches")
def test_unofficial_drops_all_unplayed(
    fms_mock, tasks_client: Client, login_gae_admin
) -> None:
    create_event(official=False)
    put(make_match(CompLevel.QM, 1, score=4), make_match(CompLevel.QM, 2))
    fms_mock.return_value = InstantFuture([])

    resp = tasks_client.post(EVENT_URL)
    assert resp.status_code == 200
    assert Match.get_by_id("2020nyny_qm1") is not None
    assert Match.get_by_id("2020nyny_qm2") is None


@pytest.mark.filterwarnings("ignore::ResourceWarning")
@freeze_time("2020-06-01")
def test_year_lists_ended_events_with_unplayed(
    tasks_client: Client, login_gae_admin
) -> None:
    create_event()
    put(make_match(CompLevel.QM, 1, score=4), make_match(CompLevel.QM, 2))
    Event(
        id="2020recent",
        year=2020,
        event_short="recent",
        event_type_enum=EventType.OFFSEASON,
        start_date=datetime.datetime(2020, 5, 20),
        end_date=datetime.datetime(2020, 5, 21),
    ).put()
    Match(
        id="2020recent_qm1",
        event=ndb.Key(Event, "2020recent"),
        comp_level=CompLevel.QM,
        set_number=1,
        match_number=1,
        year=2020,
        alliances_json=json.dumps({"red": {"score": -1}, "blue": {"score": -1}}),
    ).put()

    resp = tasks_client.get("/tasks/admin/matches/stale/year/2020")
    assert resp.status_code == 200
    assert b"matches/stale/event/2020nyny" in resp.data
    assert b"qm2" in resp.data
    assert b"2020recent" not in resp.data
