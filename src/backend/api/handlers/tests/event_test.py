import json
import os

from google.appengine.ext import ndb
from werkzeug.test import Client

from backend.api.handlers.helpers.add_alliance_status import add_alliance_status
from backend.api.handlers.tests.api_spec import response_schema_errors
from backend.api.handlers.tests.helpers import (
    validate_nominal_event_keys,
    validate_nominal_match_keys,
    validate_nominal_team_keys,
    validate_simple_event_keys,
    validate_simple_match_keys,
    validate_simple_team_keys,
)
from backend.common.consts.auth_type import AuthType
from backend.common.consts.award_type import AwardType
from backend.common.consts.event_type import EventType
from backend.common.consts.media_type import MediaType
from backend.common.consts.playoff_type import PlayoffType
from backend.common.helpers.event_insights_helper import EventInsightsHelper
from backend.common.memcache_models.event_nexus_queue_status_memcache import (
    EventNexusQueueStatusMemcache,
)
from backend.common.models.alliance import EventAlliance
from backend.common.models.api_auth_access import ApiAuthAccess
from backend.common.models.award import Award
from backend.common.models.event import Event
from backend.common.models.event_details import EventDetails
from backend.common.models.event_district_points import (
    EventDistrictPoints,
    EventRegionalChampsPoolPoints,
    TeamAtEventDistrictPoints,
)
from backend.common.models.event_queue_status import (
    EventQueueStatus,
    NexusCurrentlyQueueing,
    NexusMatch,
    NexusMatchStatus,
    NexusMatchTiming,
)
from backend.common.models.event_team import EventTeam
from backend.common.models.match import Match
from backend.common.models.media import Media
from backend.common.models.nexus_event_details import NexusEventDetails
from backend.common.models.team import Team


def test_event(ndb_stub, api_client: Client) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()
    Event(
        id="2019casj",
        year=2019,
        event_short="casj",
        event_type_enum=EventType.REGIONAL,
    ).put()

    # Nominal response
    resp = api_client.get(
        "/api/v3/event/2019casj", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )
    assert resp.status_code == 200
    assert resp.get_json()["key"] == "2019casj"
    validate_nominal_event_keys(resp.get_json())

    # Simple response
    resp = api_client.get(
        "/api/v3/event/2019casj/simple", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )
    assert resp.status_code == 200
    assert resp.get_json()["key"] == "2019casj"
    validate_simple_event_keys(resp.get_json())

    # Keys response
    resp = api_client.get(
        "/api/v3/event/2019casj/keys", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )
    assert resp.status_code == 404


def test_event_remap_teams(ndb_stub, api_client: Client) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()

    # Create an event with remap_teams data
    remap_teams = {"frc9999": "frc254B", "frc9998": "frc118"}
    Event(
        id="2019casj",
        year=2019,
        event_short="casj",
        event_type_enum=EventType.REGIONAL,
        remap_teams=remap_teams,
    ).put()

    # Test that remap_teams is included in nominal response
    resp = api_client.get(
        "/api/v3/event/2019casj", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )
    assert resp.status_code == 200
    assert resp.get_json()["key"] == "2019casj"
    assert "remap_teams" in resp.get_json()
    assert resp.get_json()["remap_teams"] == remap_teams
    validate_nominal_event_keys(resp.get_json())

    # Test that remap_teams is NOT included in simple response
    resp = api_client.get(
        "/api/v3/event/2019casj/simple", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )
    assert resp.status_code == 200
    assert resp.get_json()["key"] == "2019casj"
    assert "remap_teams" not in resp.get_json()
    validate_simple_event_keys(resp.get_json())

    # Test event with null remap_teams
    Event(
        id="2020casj",
        year=2020,
        event_short="casj",
        event_type_enum=EventType.REGIONAL,
        remap_teams=None,
    ).put()

    resp = api_client.get(
        "/api/v3/event/2020casj", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )
    assert resp.status_code == 200
    assert resp.get_json()["key"] == "2020casj"
    assert "remap_teams" in resp.get_json()
    assert resp.get_json()["remap_teams"] is None


def test_event_list_all(ndb_stub, api_client: Client) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()
    Event(
        id="2019casj",
        year=2019,
        event_short="casj",
        event_type_enum=EventType.REGIONAL,
    ).put()
    Event(
        id="2020casj",
        year=2020,
        event_short="casj",
        event_type_enum=EventType.REGIONAL,
    ).put()

    # Nominal response
    resp = api_client.get(
        "/api/v3/events/all", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )
    assert resp.status_code == 200
    assert resp.headers.get("Content-Type") == "application/json"
    assert resp.data.startswith(b"[") and resp.data.endswith(b"]")
    assert json.loads(resp.data) == resp.json
    assert len(resp.get_json()) == 2
    for event in resp.get_json():
        validate_nominal_event_keys(event)
    keys = set([event["key"] for event in resp.get_json()])
    assert "2019casj" in keys
    assert "2020casj" in keys

    # Simple response
    resp = api_client.get(
        "/api/v3/events/all/simple", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )
    assert resp.status_code == 200
    assert len(resp.get_json()) == 2
    for event in resp.get_json():
        validate_simple_event_keys(event)
    keys = set([event["key"] for event in resp.get_json()])
    assert "2019casj" in keys
    assert "2020casj" in keys

    # Keys response
    resp = api_client.get(
        "/api/v3/events/all/keys", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )
    assert len(resp.get_json()) == 2
    assert "2019casj" in resp.get_json()
    assert "2020casj" in resp.get_json()


def test_event_list_all_empty(ndb_stub, api_client: Client) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()

    resp = api_client.get(
        "/api/v3/events/all", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )
    assert resp.status_code == 200
    assert resp.headers.get("Content-Type") == "application/json"
    assert resp.data == b"[]"
    assert json.loads(resp.data) == []


def test_event_list_year(ndb_stub, api_client: Client) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()
    Event(
        id="2019casj",
        year=2019,
        event_short="casj",
        event_type_enum=EventType.REGIONAL,
    ).put()
    Event(
        id="2020casj",
        year=2020,
        event_short="casj",
        event_type_enum=EventType.REGIONAL,
    ).put()
    Event(
        id="2020casf",
        year=2020,
        event_short="casf",
        event_type_enum=EventType.REGIONAL,
    ).put()

    # Nominal response
    resp = api_client.get(
        "/api/v3/events/2019", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )
    assert resp.status_code == 200
    assert len(resp.get_json()) == 1
    for event in resp.get_json():
        validate_nominal_event_keys(event)
    assert resp.get_json()[0]["key"] == "2019casj"

    resp = api_client.get(
        "/api/v3/events/2020", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )
    assert resp.status_code == 200
    assert len(resp.get_json()) == 2
    for event in resp.get_json():
        validate_nominal_event_keys(event)
    keys = set([event["key"] for event in resp.get_json()])
    assert "2020casf" in keys
    assert "2020casj" in keys

    # Simple response
    resp = api_client.get(
        "/api/v3/events/2019/simple", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )
    assert resp.status_code == 200
    assert len(resp.get_json()) == 1
    for event in resp.get_json():
        validate_simple_event_keys(event)
    assert resp.get_json()[0]["key"] == "2019casj"

    resp = api_client.get(
        "/api/v3/events/2020/simple", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )
    assert resp.status_code == 200
    assert len(resp.get_json()) == 2
    for event in resp.get_json():
        validate_simple_event_keys(event)
    keys = set([event["key"] for event in resp.get_json()])
    assert "2020casf" in keys
    assert "2020casj" in keys

    # Keys response
    resp = api_client.get(
        "/api/v3/events/2019/keys", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )
    assert resp.status_code == 200
    assert len(resp.get_json()) == 1
    assert "2019casj" in resp.get_json()

    resp = api_client.get(
        "/api/v3/events/2020/keys", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )
    assert resp.status_code == 200
    assert len(resp.get_json()) == 2
    assert "2020casf" in resp.get_json()
    assert "2020casj" in resp.get_json()


def test_event_details(ndb_stub, api_client: Client) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()
    Event(
        id="2019casj",
        year=2019,
        event_short="casj",
        event_type_enum=EventType.REGIONAL,
    ).put()
    Event(
        id="2020casj",
        year=2020,
        event_short="casj",
        event_type_enum=EventType.REGIONAL,
    ).put()
    alliances = [
        EventAlliance(picks=["frc1", "frc2", "frc3"]),
        EventAlliance(picks=["frc4", "frc5", "frc6"]),
        EventAlliance(picks=["frc7", "frc8", "frc9"]),
        EventAlliance(picks=["frc10", "frc11", "frc12"]),
    ]
    district_points = EventDistrictPoints(
        points={
            "frc254": TeamAtEventDistrictPoints(
                event_key="2019casj",
                district_cmp=False,
                qual_points=10,
                elim_points=20,
                alliance_points=10,
                award_points=5,
                total=45,
            )
        },
        tiebreakers={},
    )
    EventDetails(
        id="2019casj",
        alliance_selections=alliances,
        district_points=district_points,
    ).put()

    # No event details
    alliances_resp = api_client.get(
        "/api/v3/event/2020casj/alliances", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )
    assert alliances_resp.status_code == 200
    assert alliances_resp.json is None

    # Alliances response
    alliances_resp = api_client.get(
        "/api/v3/event/2019casj/alliances", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )
    assert alliances_resp.status_code == 200
    add_alliance_status("2019casj", alliances)
    assert alliances_resp.json == alliances

    # District points response
    district_points_resp = api_client.get(
        "/api/v3/event/2019casj/district_points",
        headers={"X-TBA-Auth-Key": "test_auth_key"},
    )
    assert district_points_resp.status_code == 200
    assert district_points_resp.json == district_points


def test_event_teams(ndb_stub, api_client: Client) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()
    Event(
        id="2019casj",
        year=2019,
        event_short="casj",
        event_type_enum=EventType.REGIONAL,
    ).put()
    Team(id="frc254", team_number=254).put()
    Team(id="frc604", team_number=604).put()
    EventTeam(
        id="2019casj_frc254",
        event=ndb.Key("Event", "2019casj"),
        team=ndb.Key("Team", "frc254"),
        year=2019,
    ).put()
    EventTeam(
        id="2019casj_frc604",
        event=ndb.Key("Event", "2019casj"),
        team=ndb.Key("Team", "frc604"),
        year=2019,
    ).put()

    # Nominal response
    resp = api_client.get(
        "/api/v3/event/2019casj/teams", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )
    assert resp.status_code == 200
    assert len(resp.get_json()) == 2
    for team in resp.get_json():
        validate_nominal_team_keys(team)
    keys = set([team["key"] for team in resp.get_json()])
    assert "frc254" in keys
    assert "frc604" in keys

    # Simple response
    resp = api_client.get(
        "/api/v3/event/2019casj/teams/simple",
        headers={"X-TBA-Auth-Key": "test_auth_key"},
    )
    assert resp.status_code == 200
    assert len(resp.get_json()) == 2
    for team in resp.get_json():
        validate_simple_team_keys(team)
    keys = set([team["key"] for team in resp.get_json()])
    assert "frc254" in keys
    assert "frc604" in keys

    # Keys response
    resp = api_client.get(
        "/api/v3/event/2019casj/teams/keys", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )
    assert len(resp.get_json()) == 2
    assert "frc254" in keys
    assert "frc604" in keys


def test_event_teams_statuses(ndb_stub, api_client: Client) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()
    Event(
        id="2020casj",
        year=2020,
        event_short="casj",
        event_type_enum=EventType.REGIONAL,
    ).put()
    EventTeam(
        id="2020casj_frc254",
        event=ndb.Key("Event", "2020casj"),
        team=ndb.Key("Team", "frc254"),
        year=2020,
    ).put()
    EventTeam(
        id="2020casj_frc604",
        event=ndb.Key("Event", "2020casj"),
        team=ndb.Key("Team", "frc604"),
        year=2020,
        status={},
    ).put()

    resp = api_client.get(
        "/api/v3/event/2020casj/teams/statuses",
        headers={"X-TBA-Auth-Key": "test_auth_key"},
    )
    assert resp.status_code == 200
    assert len(resp.get_json()) == 2
    assert resp.get_json().get("frc254") is None
    assert (
        resp.get_json().get("frc604")["overall_status_str"]
        == "Team 604 is waiting for the event to begin."
    )


def test_event_teams_statuses_pit_location(ndb_stub, api_client: Client) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()
    Event(
        id="2020casj",
        year=2020,
        event_short="casj",
        event_type_enum=EventType.REGIONAL,
    ).put()
    EventTeam(
        id="2020casj_frc254",
        event=ndb.Key("Event", "2020casj"),
        team=ndb.Key("Team", "frc254"),
        year=2020,
        pit_location={"location": "A1"},
    ).put()
    EventTeam(
        id="2020casj_frc604",
        event=ndb.Key("Event", "2020casj"),
        team=ndb.Key("Team", "frc604"),
        year=2020,
        status={},
        pit_location={"location": "B3"},
    ).put()

    resp = api_client.get(
        "/api/v3/event/2020casj/teams/statuses",
        headers={"X-TBA-Auth-Key": "test_auth_key"},
    )
    assert resp.status_code == 200
    assert resp.get_json().get("frc254") == {"pit_location": "A1"}
    assert resp.get_json().get("frc604")["pit_location"] == "B3"


def test_event_matches(ndb_stub, api_client: Client) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()
    Event(
        id="2019casj",
        year=2019,
        event_short="casj",
        event_type_enum=EventType.REGIONAL,
    ).put()
    Match(
        id="2019casj_qm1",
        comp_level="qm",
        match_number=1,
        year=2019,
        set_number=1,
        event=ndb.Key("Event", "2019casj"),
        alliances_json=json.dumps(
            {
                "red": {"score": 0, "teams": []},
                "blue": {"score": 0, "teams": []},
            }
        ),
    ).put()
    Match(
        id="2019casj_qm2",
        comp_level="qm",
        match_number=2,
        year=2019,
        set_number=1,
        event=ndb.Key("Event", "2019casj"),
        alliances_json=json.dumps(
            {
                "red": {"score": 0, "teams": []},
                "blue": {"score": 0, "teams": []},
            }
        ),
    ).put()

    # Nominal response
    resp = api_client.get(
        "/api/v3/event/2019casj/matches", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )
    assert resp.status_code == 200
    assert len(resp.get_json()) == 2
    for match in resp.get_json():
        validate_nominal_match_keys(match)
    keys = set([match["key"] for match in resp.get_json()])
    assert "2019casj_qm1" in keys
    assert "2019casj_qm2" in keys

    # Simple response
    resp = api_client.get(
        "/api/v3/event/2019casj/matches/simple",
        headers={"X-TBA-Auth-Key": "test_auth_key"},
    )
    assert resp.status_code == 200
    assert len(resp.get_json()) == 2
    for match in resp.get_json():
        validate_simple_match_keys(match)
    keys = set([match["key"] for match in resp.get_json()])
    assert "2019casj_qm1" in keys
    assert "2019casj_qm2" in keys

    # Keys response
    resp = api_client.get(
        "/api/v3/event/2019casj/matches/keys",
        headers={"X-TBA-Auth-Key": "test_auth_key"},
    )
    assert len(resp.get_json()) == 2
    assert "2019casj_qm1" in keys
    assert "2019casj_qm2" in keys


def test_event_practice_matches(ndb_stub, api_client: Client) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()
    Event(
        id="2019casj",
        year=2019,
        event_short="casj",
        event_type_enum=EventType.REGIONAL,
    ).put()
    for comp_level in ("qm", "pm"):
        Match(
            id=f"2019casj_{comp_level}1",
            comp_level=comp_level,
            match_number=1,
            year=2019,
            set_number=1,
            event=ndb.Key("Event", "2019casj"),
            alliances_json=json.dumps(
                {
                    "red": {"score": None, "teams": ["frc254"]},
                    "blue": {"score": None, "teams": ["frc604"]},
                }
            ),
        ).put()
    headers = {"X-TBA-Auth-Key": "test_auth_key"}

    resp = api_client.get("/api/v3/event/2019casj/matches/practice", headers=headers)
    assert resp.status_code == 200
    assert len(resp.get_json()) == 1
    validate_nominal_match_keys(resp.get_json()[0])
    assert resp.get_json()[0]["key"] == "2019casj_pm1"
    assert resp.get_json()[0]["comp_level"] == "pm"

    resp = api_client.get(
        "/api/v3/event/2019casj/matches/practice/simple", headers=headers
    )
    assert resp.status_code == 200
    assert len(resp.get_json()) == 1
    validate_simple_match_keys(resp.get_json()[0])
    assert resp.get_json()[0]["key"] == "2019casj_pm1"

    resp = api_client.get(
        "/api/v3/event/2019casj/matches/practice/keys", headers=headers
    )
    assert resp.status_code == 200
    assert resp.json == ["2019casj_pm1"]

    resp = api_client.get("/api/v3/event/2019casj/matches/keys", headers=headers)
    assert resp.json == ["2019casj_qm1"]

    resp = api_client.get("/api/v3/match/2019casj_pm1", headers=headers)
    assert resp.status_code == 200
    assert resp.get_json()["key"] == "2019casj_pm1"


def test_event_awards(ndb_stub, api_client: Client) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()
    Event(
        id="2019casj",
        year=2019,
        event_short="casj",
        event_type_enum=EventType.REGIONAL,
    ).put()
    Award(
        id="2019casj_1",
        year=2019,
        award_type_enum=AwardType.WINNER,
        event_type_enum=EventType.REGIONAL,
        event=ndb.Key(Event, "2019casj"),
        name_str="Winner",
    ).put()
    Award(
        id="2019casj_2",
        year=2019,
        award_type_enum=AwardType.FINALIST,
        event_type_enum=EventType.REGIONAL,
        event=ndb.Key(Event, "2019casj"),
        name_str="Finalist",
    ).put()

    # Nominal response
    resp = api_client.get(
        "/api/v3/event/2019casj/awards", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )
    assert resp.status_code == 200
    assert len(resp.get_json()) == 2
    names = set([award["name"] for award in resp.get_json()])
    assert "Winner" in names
    assert "Finalist" in names


def test_event_nexus_info(
    ndb_stub, api_client: Client, memcache_stub, taskqueue_stub
) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()
    Event(
        id="2019casj",
        year=2019,
        event_short="casj",
        event_type_enum=EventType.REGIONAL,
    ).put()

    status = EventQueueStatus(
        data_as_of_ms=1721000000000,
        now_queueing=NexusCurrentlyQueueing(
            match_key="2019casj_qm5",
            match_name="Qualification 5",
        ),
        matches={
            "2019casj_qm5": NexusMatch(
                label="Qualification 5",
                status=NexusMatchStatus.NOW_QUEUING,
                played=False,
                times=NexusMatchTiming(
                    estimated_queue_time_ms=1721000060000,
                    estimated_start_time_ms=1721000300000,
                ),
            ),
        },
    )
    EventNexusQueueStatusMemcache("2019casj").put(status)

    resp = api_client.get(
        "/api/v3/event/2019casj/nexus_info",
        headers={"X-TBA-Auth-Key": "test_auth_key"},
    )
    assert resp.status_code == 200
    assert resp.get_json()["data_as_of_ms"] == 1721000000000
    assert resp.get_json()["now_queueing"] == {
        "match_key": "2019casj_qm5",
        "match_name": "Qualification 5",
    }
    assert resp.get_json()["matches"]["2019casj_qm5"]["status"] == "Now queuing"


def test_event_nexus_info_without_pit_map_has_null_pit_map(
    ndb_stub, api_client: Client, memcache_stub, taskqueue_stub
) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()
    Event(
        id="2019casj",
        year=2019,
        event_short="casj",
        event_type_enum=EventType.REGIONAL,
    ).put()
    EventNexusQueueStatusMemcache("2019casj").put(
        EventQueueStatus(data_as_of_ms=1721000000000, now_queueing=None, matches={})
    )

    resp = api_client.get(
        "/api/v3/event/2019casj/nexus_info",
        headers={"X-TBA-Auth-Key": "test_auth_key"},
    )
    assert resp.get_json()["pit_map"] is None


def test_event_nexus_info_pit_map_only(
    ndb_stub, api_client: Client, memcache_stub, taskqueue_stub
) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()
    Event(
        id="2019casj",
        year=2019,
        event_short="casj",
        event_type_enum=EventType.REGIONAL,
    ).put()
    NexusEventDetails(
        id="2019casj",
        pitmap_json={
            "size": {"x": 100, "y": 100},
            "pits": {
                "A1": {
                    "position": {"x": 50, "y": 50},
                    "size": {"x": 40, "y": 40},
                    "team": "1678",
                }
            },
        },
    ).put()

    resp = api_client.get(
        "/api/v3/event/2019casj/nexus_info",
        headers={"X-TBA-Auth-Key": "test_auth_key"},
    )
    assert resp.status_code == 200
    assert resp.json == {
        "data_as_of_ms": None,
        "now_queueing": None,
        "matches": {},
        "nexus_event_key": "2019casj",
        "pit_map": {
            "size": {"x": 100, "y": 100},
            "pits": {
                "A1": {
                    "position": {"x": 50, "y": 50},
                    "size": {"x": 40, "y": 40},
                    "team_key": "frc1678",
                }
            },
            "areas": {},
            "labels": {},
            "arrows": {},
            "walls": {},
        },
    }


def test_event_nexus_info_offseason_uses_custom_nexus_code(
    ndb_stub, api_client: Client, memcache_stub, taskqueue_stub
) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()
    Event(
        id="2026ohnew",
        year=2026,
        event_short="ohnew",
        event_type_enum=EventType.OFFSEASON,
        official=False,
        nexus_code="2026demo0755",
    ).put()
    NexusEventDetails(
        id="2026ohnew",
        pitmap_json={"size": {"x": 100, "y": 100}, "pits": {}},
    ).put()

    resp = api_client.get(
        "/api/v3/event/2026ohnew/nexus_info",
        headers={"X-TBA-Auth-Key": "test_auth_key"},
    )
    assert resp.status_code == 200
    assert resp.get_json()["nexus_event_key"] == "2026demo0755"


def test_event_nexus_info_with_queue_status_and_pit_map(
    ndb_stub, api_client: Client, memcache_stub, taskqueue_stub
) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()
    Event(
        id="2019casj",
        year=2019,
        event_short="casj",
        event_type_enum=EventType.REGIONAL,
    ).put()
    EventNexusQueueStatusMemcache("2019casj").put(
        EventQueueStatus(data_as_of_ms=1721000000000, now_queueing=None, matches={})
    )
    NexusEventDetails(
        id="2019casj",
        pitmap_json={"size": {"x": 100, "y": 100}, "pits": {}},
    ).put()

    resp = api_client.get(
        "/api/v3/event/2019casj/nexus_info",
        headers={"X-TBA-Auth-Key": "test_auth_key"},
    )
    assert (resp.get_json()["data_as_of_ms"], resp.get_json()["pit_map"]["size"]) == (
        1721000000000,
        {"x": 100, "y": 100},
    )


def test_event_nexus_info_no_cached_data(
    ndb_stub, api_client: Client, memcache_stub, taskqueue_stub
) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()
    Event(
        id="2019casj",
        year=2019,
        event_short="casj",
        event_type_enum=EventType.REGIONAL,
    ).put()

    resp = api_client.get(
        "/api/v3/event/2019casj/nexus_info",
        headers={"X-TBA-Auth-Key": "test_auth_key"},
    )
    assert resp.status_code == 200
    assert resp.json is None


def test_event_nexus_info_bad_event_key(ndb_stub, api_client: Client) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()

    resp = api_client.get(
        "/api/v3/event/2019casj/nexus_info",
        headers={"X-TBA-Auth-Key": "test_auth_key"},
    )
    assert resp.status_code == 404


def test_event_playoff_advancement(
    ndb_stub, api_client: Client, test_data_importer
) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()
    Event(
        id="2019nyny",
        year=2019,
        event_short="nyny",
        event_type_enum=EventType.REGIONAL,
        playoff_type=PlayoffType.BRACKET_8_TEAM,
    ).put()
    test_data_importer.import_event_alliances(
        __file__, "data/2019nyny_alliances.json", "2019nyny"
    )
    test_data_importer.import_match_list(__file__, "data/2019nyny_matches.json")
    test_data_importer.import_event_playoff_advancement(
        __file__, "data/2019nyny_advancement.json", "2019nyny"
    )

    # Nominal response
    resp = api_client.get(
        "/api/v3/event/2019nyny/playoff_advancement",
        headers={"X-TBA-Auth-Key": "test_auth_key"},
    )
    assert resp.status_code == 200
    with open(
        os.path.join(
            os.path.dirname(__file__), "data/expected_2019nyny_playoff_advancement.json"
        ),
        "r",
    ) as f:
        expected_response = json.load(f)
    assert resp.json == expected_response


def test_event_playoff_advancement_empty_before_playoffs(
    ndb_stub, api_client: Client
) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()
    Event(
        id="2027mil",
        year=2027,
        event_short="mil",
        event_type_enum=EventType.REGIONAL,
        playoff_type=PlayoffType.DOUBLE_ELIM_8_TEAM,
    ).put()

    resp = api_client.get(
        "/api/v3/event/2027mil/playoff_advancement",
        headers={"X-TBA-Auth-Key": "test_auth_key"},
    )
    assert resp.status_code == 200
    assert resp.json == []


SMUGMUG_ALBUM_DETAILS = {
    "title": "2020nyny Photos",
    "web_uri": "https://example.smugmug.com/2020nyny",
    "image_count": 42,
    "cover_url": "https://photos.smugmug.com/L/cover-L.png",
    "cover_url_med": "https://photos.smugmug.com/M/cover-M.png",
    "cover_url_sm": "https://photos.smugmug.com/S/cover-S.png",
}


def _preseed_event_and_team_media() -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()
    Event(
        id="2020nyny",
        year=2020,
        event_short="nyny",
        event_type_enum=EventType.REGIONAL,
    ).put()
    Team(id="frc254", team_number=254).put()
    EventTeam(
        id="2020nyny_frc254",
        event=ndb.Key("Event", "2020nyny"),
        team=ndb.Key("Team", "frc254"),
        year=2020,
    ).put()
    Media(
        references=[ndb.Key("Team", "frc254")],
        year=2020,
        media_type_enum=MediaType.YOUTUBE_VIDEO,
        foreign_key="teamvideo",
        details_json="{}",
    ).put()
    Media(
        references=[ndb.Key("Event", "2020nyny")],
        year=2020,
        media_type_enum=MediaType.SMUGMUG_ALBUM,
        foreign_key="album1",
        details_json=json.dumps(SMUGMUG_ALBUM_DETAILS),
    ).put()


def test_event_media(ndb_stub, api_client: Client) -> None:
    _preseed_event_and_team_media()

    resp = api_client.get(
        "/api/v3/event/2020nyny/media",
        headers={"X-TBA-Auth-Key": "test_auth_key"},
    )
    assert resp.status_code == 200
    assert len(resp.get_json()) == 1
    album = resp.get_json()[0]
    assert album["type"] == "smugmug-album"
    assert album["foreign_key"] == "album1"
    assert album["direct_url"] == SMUGMUG_ALBUM_DETAILS["cover_url"]
    assert album["view_url"] == SMUGMUG_ALBUM_DETAILS["web_uri"]
    assert album["team_keys"] == []


def test_event_media_excludes_team_media(ndb_stub, api_client: Client) -> None:
    _preseed_event_and_team_media()

    event_media = api_client.get(
        "/api/v3/event/2020nyny/media",
        headers={"X-TBA-Auth-Key": "test_auth_key"},
    )
    team_media = api_client.get(
        "/api/v3/event/2020nyny/team_media",
        headers={"X-TBA-Auth-Key": "test_auth_key"},
    )
    assert [m["foreign_key"] for m in event_media.get_json()] == ["album1"]
    assert [m["foreign_key"] for m in team_media.get_json()] == ["teamvideo"]


def test_event_media_bad_key(ndb_stub, api_client: Client) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()

    resp = api_client.get(
        "/api/v3/event/badkey/media",
        headers={"X-TBA-Auth-Key": "test_auth_key"},
    )
    assert resp.status_code == 404


def test_event_advancement_points(ndb_stub, api_client: Client) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()
    headers = {"X-TBA-Auth-Key": "test_auth_key"}
    for event_key in ("2025casj", "2025nhgrs", "2025nyny", "2025txho", "2025mndu"):
        Event(
            id=event_key,
            year=2025,
            event_short=event_key[4:],
            event_type_enum=EventType.REGIONAL,
        ).put()

    district_points = EventDistrictPoints(
        points={
            "frc254": TeamAtEventDistrictPoints(
                event_key="2025nhgrs",
                district_cmp=False,
                qual_points=10,
                elim_points=20,
                alliance_points=10,
                award_points=5,
                total=45,
            )
        },
        tiebreakers={},
    )
    regional_points = EventRegionalChampsPoolPoints(
        points={
            "frc604": TeamAtEventDistrictPoints(
                event_key="2025casj",
                district_cmp=False,
                qual_points=12,
                elim_points=30,
                alliance_points=16,
                award_points=0,
                total=58,
            )
        },
        tiebreakers={},
    )
    EventDetails(id="2025nhgrs", district_points=district_points).put()
    EventDetails(id="2025casj", regional_champs_pool_points=regional_points).put()
    # Both populated: the regional pool points win
    EventDetails(
        id="2025txho",
        district_points=district_points,
        regional_champs_pool_points=regional_points,
    ).put()

    # No EventDetails at all
    resp = api_client.get("/api/v3/event/2025nyny/advancement_points", headers=headers)
    assert resp.status_code == 200
    assert resp.json is None

    # EventDetails with neither kind of points
    EventDetails(id="2025mndu").put()
    resp = api_client.get("/api/v3/event/2025mndu/advancement_points", headers=headers)
    assert resp.status_code == 200
    assert resp.json is None

    # District points only
    resp = api_client.get("/api/v3/event/2025nhgrs/advancement_points", headers=headers)
    assert resp.status_code == 200
    assert resp.json == district_points

    # Regional champs pool points only
    resp = api_client.get("/api/v3/event/2025casj/advancement_points", headers=headers)
    assert resp.status_code == 200
    assert resp.json == regional_points

    # Both: regional champs pool points take precedence
    resp = api_client.get("/api/v3/event/2025txho/advancement_points", headers=headers)
    assert resp.status_code == 200
    assert resp.json == regional_points


def test_event_playoff_advancement_404_when_event_deleted_after_key_cache_warm(
    ndb_stub, api_client: Client
) -> None:
    # validate_keys remembers that an event key exists for a short TTL. If the
    # Event is deleted inside that window, the decorator still lets the request
    # through and the handler itself must return the 404.
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()
    Event(
        id="2019nyny",
        year=2019,
        event_short="nyny",
        event_type_enum=EventType.REGIONAL,
    ).put()
    headers = {"X-TBA-Auth-Key": "test_auth_key"}

    # Warm the key-exists cache through an endpoint that doesn't use
    # EventQuery, so the event lookup below actually hits the datastore.
    resp = api_client.get("/api/v3/event/2019nyny/matches", headers=headers)
    assert resp.status_code == 200

    ndb.Key(Event, "2019nyny").delete()

    resp = api_client.get("/api/v3/event/2019nyny/playoff_advancement", headers=headers)
    assert resp.status_code == 404


def _seed_event_insights(event_key: str, comp_level: str) -> None:
    ApiAuthAccess(
        id="test_auth_key",
        auth_types_enum=[AuthType.READ_API],
    ).put()
    Event(
        id=event_key,
        year=2024,
        event_short=event_key[4:],
        event_type_enum=EventType.REGIONAL,
    ).put()
    matches = [
        Match(
            id=f"{event_key}_{comp_level}1",
            comp_level=comp_level,
            match_number=1,
            year=2024,
            set_number=1,
            event=ndb.Key("Event", event_key),
            alliances_json=json.dumps(
                {
                    "red": {"score": 50, "teams": ["frc1", "frc2", "frc3"]},
                    "blue": {"score": 40, "teams": ["frc4", "frc5", "frc6"]},
                }
            ),
        )
    ]
    EventDetails(
        id=event_key,
        insights=EventInsightsHelper.calculate_event_insights(matches, 2024),
    ).put()


def test_event_insights_without_quals_match_spec(ndb_stub, api_client: Client) -> None:
    _seed_event_insights("2024cmptx", "f")

    resp = api_client.get(
        "/api/v3/event/2024cmptx/insights", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )

    body = resp.get_json()
    assert body["qual"] is None
    assert response_schema_errors("/event/{event_key}/insights", body) == []


def test_event_insights_without_playoffs_match_spec(
    ndb_stub, api_client: Client
) -> None:
    _seed_event_insights("2024casj", "qm")

    resp = api_client.get(
        "/api/v3/event/2024casj/insights", headers={"X-TBA-Auth-Key": "test_auth_key"}
    )

    body = resp.get_json()
    assert body["playoff"] is None
    assert response_schema_errors("/event/{event_key}/insights", body) == []
