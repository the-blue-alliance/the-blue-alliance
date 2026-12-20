import json
from datetime import datetime

import pytest
from bs4 import BeautifulSoup
from freezegun import freeze_time
from google.appengine.ext import ndb
from pyre_extensions import none_throws
from werkzeug.test import Client

from backend.common.consts.alliance_color import AllianceColor
from backend.common.consts.comp_level import CompLevel
from backend.common.consts.event_type import EventType
from backend.common.consts.media_type import MediaType
from backend.common.consts.webcast_status import WebcastStatus
from backend.common.consts.webcast_type import WebcastType
from backend.common.memcache_models.webcast_online_status_memcache import (
    WebcastOnlineStatusMemcache,
)
from backend.common.models.alliance import MatchAlliance
from backend.common.models.district import District
from backend.common.models.event import Event
from backend.common.models.event_details import EventDetails
from backend.common.models.event_team import EventTeam
from backend.common.models.event_team_pit_location import EventTeamPitLocation
from backend.common.models.match import Match
from backend.common.models.media import Media
from backend.common.models.regional_champs_pool import RegionalChampsPool
from backend.common.models.team import Team
from backend.common.models.webcast import Webcast
from backend.web.handlers.event import _label_event_keys_for, convert_component_name
from backend.web.handlers.tests import helpers


def test_get_bad_event_key(web_client: Client) -> None:
    resp = web_client.get("/event/2020nyny")
    assert resp.status_code == 404


def test_render_event(ndb_stub, web_client: Client) -> None:
    helpers.preseed_event("2020nyny")

    resp = web_client.get("/event/2020nyny")
    assert resp.status_code == 200
    assert "max-age=21600" in resp.headers["Cache-Control"]

    soup = BeautifulSoup(resp.data, "html.parser")
    assert none_throws(soup.find(id="event-name")).string == "Test Event 2020"


def _put_practice_match(match_number: int) -> None:
    Match(
        id=f"2020nyny_pm{match_number}",
        year=2020,
        comp_level=CompLevel.PM,
        set_number=1,
        match_number=match_number,
        event=ndb.Key(Event, "2020nyny"),
        alliances_json=json.dumps(
            {
                AllianceColor.RED: MatchAlliance(
                    teams=["frc1", "frc2", "frc3"], score=-1
                ),
                AllianceColor.BLUE: MatchAlliance(
                    teams=["frc4", "frc5", "frc6"], score=-1
                ),
            }
        ),
    ).put()


def test_render_event_shows_practice_tab(ndb_stub, web_client: Client) -> None:
    helpers.preseed_event("2020nyny")
    _put_practice_match(1)

    resp = web_client.get("/event/2020nyny")

    soup = BeautifulSoup(resp.data, "html.parser")
    assert soup.find("a", href="#practice") is not None


def test_render_event_hides_practice_tab_without_practice_matches(
    ndb_stub, web_client: Client
) -> None:
    helpers.preseed_event("2020nyny")

    resp = web_client.get("/event/2020nyny")

    soup = BeautifulSoup(resp.data, "html.parser")
    assert soup.find("a", href="#practice") is None


def test_render_event_lists_practice_matches_in_match_number_order(
    ndb_stub, web_client: Client
) -> None:
    helpers.preseed_event("2020nyny")
    _put_practice_match(10)
    _put_practice_match(2)

    resp = web_client.get("/event/2020nyny")

    soup = BeautifulSoup(resp.data, "html.parser")
    practice_table = none_throws(soup.find(id="practice-match-table"))
    match_links = [
        a["href"] for a in practice_table.select("tr.visible-lg .match-name a")
    ]
    assert match_links == ["/match/2020nyny_pm2", "/match/2020nyny_pm10"]


def test_render_event_warns_practice_results_are_not_published(
    ndb_stub, web_client: Client
) -> None:
    helpers.preseed_event("2020nyny")
    _put_practice_match(1)

    resp = web_client.get("/event/2020nyny")

    soup = BeautifulSoup(resp.data, "html.parser")
    assert (
        none_throws(soup.find(id="practice-results-note")).get_text(strip=True)
        == "Results are not published for practice matches."
    )


def test_render_2026_event_with_legacy_insight_data(
    ndb_stub, web_client: Client
) -> None:
    helpers.preseed_event("2026test")

    legacy_2026_insights = {"backfill_pending": True}

    EventDetails(
        id="2026test",
        insights={"qual": legacy_2026_insights, "playoff": {}},
    ).put()

    resp = web_client.get("/event/2026test")
    assert resp.status_code == 200

    body = resp.get_data(as_text=True)
    assert "Auto Win Conversion" in body
    assert "Fuel Statistics" in body
    assert "Tower Statistics" in body


@freeze_time("2020-03-02")
def test_render_short_cache(ndb_stub, web_client: Client) -> None:
    helpers.preseed_event("2020nyny")

    resp = web_client.get("/event/2020nyny")
    assert resp.status_code == 200
    assert "max-age=61" in resp.headers["Cache-Control"]


def test_render_full_regional(web_client: Client, setup_full_event) -> None:
    setup_full_event("2019nyny")

    resp = web_client.get("/event/2019nyny")
    assert resp.status_code == 200

    soup = BeautifulSoup(resp.data, "html.parser")
    assert (
        none_throws(soup.find(id="event-name")).string == "New York City Regional 2019"
    )

    qual_match_table = none_throws(soup.find(id="qual-match-table"))
    qual_matches = none_throws(qual_match_table.find("tbody")).find_all("tr")
    assert len(qual_matches) > 1

    elim_match_table = none_throws(soup.find(id="elim-match-table"))
    elim_matches = none_throws(elim_match_table.find("tbody")).find_all("tr")
    assert len(elim_matches) > 1

    alliances_table = none_throws(soup.find(id="event-alliances"))
    assert len(alliances_table.find_all("tr")) > 1


@freeze_time("2020-03-02")
def test_render_event_offline_webcast_has_scheduled_start_tooltip(
    ndb_stub, web_client: Client
) -> None:
    helpers.preseed_event("2020nyny")

    Match(
        id="2020nyny_qm1",
        year=2020,
        comp_level=CompLevel.QM,
        set_number=1,
        match_number=1,
        event=ndb.Key(Event, "2020nyny"),
        alliances_json=json.dumps(
            {
                AllianceColor.RED: MatchAlliance(
                    teams=["frc1", "frc2", "frc3"], score=-1
                ),
                AllianceColor.BLUE: MatchAlliance(
                    teams=["frc4", "frc5", "frc6"], score=-1
                ),
            }
        ),
    ).put()

    webcast_status = Webcast(
        type=WebcastType.TWITCH,
        channel="firstinspires",
        status=WebcastStatus.OFFLINE,
        stream_title="Upcoming Stream",
        viewer_count=None,
        scheduled_start_time_utc="2020-03-02T18:00:00Z",
    )
    WebcastOnlineStatusMemcache(webcast_status).put(webcast_status)

    resp = web_client.get("/event/2020nyny")
    assert resp.status_code == 200

    soup = BeautifulSoup(resp.data, "html.parser")
    offline_button = soup.select_one(".panel-heading a.tba-webcast-offline-tooltip")
    assert offline_button is not None
    assert offline_button.get("data-scheduled-start-utc") == "2020-03-02T18:00:00Z"
    assert offline_button.get("title") == "scheduled to start at"
    assert "tooltip" in offline_button.get_attribute_list("rel")


@freeze_time("2020-03-02")
@pytest.mark.parametrize(
    "dates, expected_links",
    [
        (["2020-03-02", "2020-03-02"], 1),
        (["2020-03-02", "2020-03-03"], 0),
        (["2020-03-02", None], 0),
    ],
)
def test_render_event_webcast_coverage(
    ndb_stub, web_client: Client, dates: list[str | None], expected_links: int
) -> None:
    Event(
        id="2020nyny",
        event_short="nyny",
        year=2020,
        name="Test Event",
        event_type_enum=EventType.OFFSEASON,
        start_date=datetime(2020, 3, 2),
        end_date=datetime(2020, 3, 3),
        webcast_json=json.dumps(
            [
                {
                    "type": "twitch",
                    "channel": f"first{i}",
                    **({"date": day} if day else {}),
                }
                for i, day in enumerate(dates)
            ]
        ),
    ).put()

    resp = web_client.get("/event/2020nyny")
    assert resp.status_code == 200
    soup = BeautifulSoup(resp.data, "html.parser")
    links = soup.find_all("a", href="/suggest/event/webcast?event_key=2020nyny")
    assert len(links) == expected_links


@freeze_time("2020-03-02")
def test_render_event_in_progress_without_webcast_today(
    ndb_stub, web_client: Client
) -> None:
    Event(
        id="2020nyny",
        event_short="nyny",
        year=2020,
        name="Test Event",
        event_type_enum=EventType.OFFSEASON,
        start_date=datetime(2020, 3, 1),
        end_date=datetime(2020, 3, 5),
        webcast_json=json.dumps(
            [{"type": "twitch", "channel": "firstinspires", "date": "2020-03-01"}]
        ),
    ).put()
    Match(
        id="2020nyny_qm1",
        year=2020,
        comp_level=CompLevel.QM,
        set_number=1,
        match_number=1,
        event=ndb.Key(Event, "2020nyny"),
        alliances_json=json.dumps(
            {
                AllianceColor.RED: MatchAlliance(
                    teams=["frc1", "frc2", "frc3"], score=-1
                ),
                AllianceColor.BLUE: MatchAlliance(
                    teams=["frc4", "frc5", "frc6"], score=-1
                ),
            }
        ),
    ).put()

    resp = web_client.get("/event/2020nyny")
    assert resp.status_code == 200

    soup = BeautifulSoup(resp.data, "html.parser")
    webcast_button = none_throws(
        soup.select_one("#results .panel-heading .pull-right a")
    )
    assert "".join(webcast_button.stripped_strings) == "Add webcast"
    assert webcast_button["href"] == "/suggest/event/webcast?event_key=2020nyny"
    assert len(soup.find_all("a", href=webcast_button["href"])) == 1


def test_render_full_regional_round_robin(web_client: Client, setup_full_event) -> None:
    setup_full_event("2019cmptx")

    resp = web_client.get("/event/2019cmptx")
    assert resp.status_code == 200

    soup = BeautifulSoup(resp.data, "html.parser")
    assert (
        none_throws(soup.find(id="event-name")).string
        == "Einstein Field (Houston) 2019"
    )

    qual_match_table = soup.find(id="qual-match-table")
    assert qual_match_table is None

    elim_match_table = none_throws(soup.find(id="elim-match-table"))
    elim_matches = none_throws(elim_match_table.find("tbody")).find_all("tr")
    assert len(elim_matches) > 1

    alliances_table = none_throws(soup.find(id="event-alliances"))
    assert len(alliances_table.find_all("tr")) > 1


def test_render_legacy_double_elim(web_client: Client, test_data_importer) -> None:
    test_data_importer.import_event(__file__, "data/2017wiwi.json")
    test_data_importer.import_match_list(__file__, "data/2017wiwi_matches.json")

    resp = web_client.get("/event/2017wiwi")
    assert resp.status_code == 200

    soup = BeautifulSoup(resp.data, "html.parser")

    qual_match_table = none_throws(soup.find(id="qual-match-table"))
    qual_matches = none_throws(qual_match_table.find("tbody")).find_all("tr")
    assert len(qual_matches) > 1

    elim_match_table = none_throws(soup.find(id="elim-match-table"))
    elim_matches = none_throws(elim_match_table.find("tbody")).find_all("tr")
    assert len(elim_matches) > 1


def test_render_double_elim(web_client: Client, test_data_importer) -> None:
    test_data_importer.import_event(__file__, "data/2022cctest.json")
    test_data_importer.import_match_list(__file__, "data/2022cctest_matches.json")
    test_data_importer.import_event_playoff_advancement(
        __file__, "data/2022cctest_advancement.json", "2022cctest"
    )

    resp = web_client.get("/event/2022cctest")
    assert resp.status_code == 200

    soup = BeautifulSoup(resp.data, "html.parser")

    qual_match_table = soup.find(id="qual-match-table")
    assert qual_match_table is None

    elim_match_table = none_throws(soup.find(id="elim-match-table"))
    elim_matches = none_throws(elim_match_table.find("tbody")).find_all("tr")
    assert len(elim_matches) > 1

    double_elim_bracket = soup.find(id="double-elim-bracket-table")
    assert double_elim_bracket is not None


def test_render_regional_cmp_points(web_client: Client, test_data_importer) -> None:
    test_data_importer.import_full_event(__file__, "2025mndu")

    resp = web_client.get("/event/2025mndu")
    assert resp.status_code == 200

    soup = BeautifulSoup(resp.data, "html.parser")
    assert (
        none_throws(soup.find(id="event-name")).string == "Lake Superior Regional 2025"
    )

    district_point_tab = soup.find("a", {"href": "#district_points"})
    assert district_point_tab is None

    regional_point_tab = soup.find("a", {"href": "#cmp-points"})
    assert regional_point_tab is not None


def test_render_regional_cmp_points_advancement_badges(
    ndb_stub, web_client: Client
) -> None:
    Event(
        id="2025nyny",
        event_short="nyny",
        year=2025,
        name="Test Event",
        event_type_enum=EventType.REGIONAL,
        start_date=datetime(2025, 3, 1),
        end_date=datetime(2025, 3, 3),
    ).put()
    Event(
        id="2025casj",
        event_short="casj",
        year=2025,
        name="Silicon Valley Regional",
        event_type_enum=EventType.REGIONAL,
        start_date=datetime(2025, 3, 8),
        end_date=datetime(2025, 3, 10),
    ).put()

    EventDetails(
        id="2025nyny",
        regional_champs_pool_points={
            "points": {
                "frc254": {
                    "qual_points": 10,
                    "elim_points": 8,
                    "alliance_points": 4,
                    "award_points": 2,
                    "total": 24,
                }
            },
            "tiebreakers": {"frc254": {"qual_wins": 0, "highest_match_scores": []}},
        },
    ).put()

    RegionalChampsPool(
        id=RegionalChampsPool.render_key_name(2025),
        year=2025,
        rankings=[],
        adjustments={},
        advancement={
            "frc254": {
                "cmp": True,
                "cmp_status": "EventQualified",
                "qualifying_event": "2025casj",
                "qualifying_award_name": "Winner",
            }
        },
    ).put()

    resp = web_client.get("/event/2025nyny")
    assert resp.status_code == 200

    soup = BeautifulSoup(resp.data, "html.parser")
    cmp_points_tab = soup.find(id="cmp-points")
    assert cmp_points_tab is not None
    assert cmp_points_tab.find("th", string="CMP Advancement") is not None

    advancement_badge = cmp_points_tab.find("span", {"class": "label label-warning"})
    assert advancement_badge is not None
    assert advancement_badge.get_text(strip=True) == "Winner at Silicon Valley Regional"


def test_schema_org_sports_event(ndb_stub, web_client: Client) -> None:
    """Test that event pages include schema.org SportsEvent JSON-LD markup."""
    helpers.preseed_event("2020nyny")

    resp = web_client.get("/event/2020nyny")
    assert resp.status_code == 200

    soup = BeautifulSoup(resp.data, "html.parser")

    # Find the JSON-LD script tag
    schema_scripts = soup.find_all("script", {"type": "application/ld+json"})
    assert len(schema_scripts) >= 1

    # Find the SportsEvent schema
    sports_event_schema = None
    for script in schema_scripts:
        data = json.loads(none_throws(script.string))
        if data.get("@type") == "SportsEvent":
            sports_event_schema = data
            break

    assert sports_event_schema is not None
    assert sports_event_schema["@context"] == "https://schema.org"
    assert sports_event_schema["@type"] == "SportsEvent"
    assert sports_event_schema["name"] == "Test Event 2020"
    assert sports_event_schema["sport"] == "Robotics"
    assert sports_event_schema["startDate"] == "2020-03-01"
    assert sports_event_schema["endDate"] == "2020-03-05"
    assert sports_event_schema["eventStatus"] == "https://schema.org/EventScheduled"
    assert (
        sports_event_schema["eventAttendanceMode"]
        == "https://schema.org/OfflineEventAttendanceMode"
    )
    assert (
        sports_event_schema["url"] == "https://www.thebluealliance.com/event/2020nyny"
    )

    # Check organizer
    assert sports_event_schema["organizer"]["@type"] == "SportsOrganization"
    assert sports_event_schema["organizer"]["name"] == "FIRST"
    assert sports_event_schema["organizer"]["url"] == "https://www.firstinspires.org"


def test_schema_org_sports_event_with_location(
    ndb_stub, web_client: Client, test_data_importer
) -> None:
    """Test that event pages include location in schema.org markup when available."""
    test_data_importer.import_full_event(__file__, "2025mndu")

    resp = web_client.get("/event/2025mndu")
    assert resp.status_code == 200

    soup = BeautifulSoup(resp.data, "html.parser")

    # Find the SportsEvent schema
    schema_scripts = soup.find_all("script", {"type": "application/ld+json"})
    sports_event_schema = None
    for script in schema_scripts:
        data = json.loads(none_throws(script.string))
        if data.get("@type") == "SportsEvent":
            sports_event_schema = data
            break

    assert sports_event_schema is not None
    assert "location" in sports_event_schema
    assert sports_event_schema["location"]["@type"] == "Place"
    assert "address" in sports_event_schema["location"]
    assert sports_event_schema["location"]["address"]["@type"] == "PostalAddress"


def test_render_event_with_b_team_coprs(ndb_stub, web_client: Client) -> None:
    """Test that event detail page handles B teams in COPR data without crashing."""
    helpers.preseed_event("2020nyny")
    EventDetails(
        id="2020nyny",
        coprs={"Cargo": {"frc6884B": 10.5, "frc254": 20.0}},
    ).put()

    resp = web_client.get("/event/2020nyny")
    assert resp.status_code == 200


@freeze_time("2020-02-23")
def test_render_short_cache_event_with_divisions_within_7_days(
    ndb_stub, web_client: Client
) -> None:
    """Events with divisions should use short cache within 7 days before start."""
    division_key = ndb.Key(Event, "2020nynyd1")
    Event(
        id="2020nynyd1",
        event_short="nynyd1",
        year=2020,
        name="Test Division 1",
        event_type_enum=EventType.CMP_DIVISION,
        start_date=datetime(2020, 3, 1),
        end_date=datetime(2020, 3, 5),
    ).put()
    Event(
        id="2020nyny",
        event_short="nyny",
        year=2020,
        name="Test Event 2020",
        event_type_enum=EventType.CMP_FINALS,
        start_date=datetime(2020, 3, 1),
        end_date=datetime(2020, 3, 5),
        divisions=[division_key],
    ).put()

    resp = web_client.get("/event/2020nyny")
    assert resp.status_code == 200
    assert "max-age=61" in resp.headers["Cache-Control"]


@freeze_time("2020-02-23")
def test_render_short_cache_event_with_parent_within_7_days(
    ndb_stub, web_client: Client
) -> None:
    """Events with a parent should use short cache within 7 days before start."""
    parent_key = ndb.Key(Event, "2020nyny")
    Event(
        id="2020nyny",
        event_short="nyny",
        year=2020,
        name="Test Event 2020",
        event_type_enum=EventType.CMP_FINALS,
        start_date=datetime(2020, 3, 1),
        end_date=datetime(2020, 3, 5),
    ).put()
    Event(
        id="2020nynyd1",
        event_short="nynyd1",
        year=2020,
        name="Test Division 1",
        event_type_enum=EventType.CMP_DIVISION,
        start_date=datetime(2020, 3, 1),
        end_date=datetime(2020, 3, 5),
        parent_event=parent_key,
    ).put()

    resp = web_client.get("/event/2020nynyd1")
    assert resp.status_code == 200
    assert "max-age=61" in resp.headers["Cache-Control"]


def test_render_event_hides_division_dropdown_for_unimported_divisions(
    ndb_stub, web_client: Client
) -> None:
    Event(
        id="2020nyny",
        event_short="nyny",
        year=2020,
        name="Test Event 2020",
        event_type_enum=EventType.CMP_FINALS,
        start_date=datetime(2020, 3, 1),
        end_date=datetime(2020, 3, 5),
        divisions=[ndb.Key(Event, "2020nynyd1"), ndb.Key(Event, "2020nynyd2")],
    ).put()

    resp = web_client.get("/event/2020nyny")
    assert resp.status_code == 200
    soup = BeautifulSoup(resp.data, "html.parser")
    assert soup.find(class_="division-button") is None
    assert soup.select('a[href="/event/"]') == []


def test_render_event_lists_only_imported_divisions(
    ndb_stub, web_client: Client
) -> None:
    Event(
        id="2020nynyd1",
        event_short="nynyd1",
        year=2020,
        name="Test Division 1",
        short_name="Division 1",
        event_type_enum=EventType.CMP_DIVISION,
        start_date=datetime(2020, 3, 1),
        end_date=datetime(2020, 3, 5),
    ).put()
    Event(
        id="2020nyny",
        event_short="nyny",
        year=2020,
        name="Test Event 2020",
        event_type_enum=EventType.CMP_FINALS,
        start_date=datetime(2020, 3, 1),
        end_date=datetime(2020, 3, 5),
        divisions=[ndb.Key(Event, "2020nynyd1"), ndb.Key(Event, "2020nynyd2")],
    ).put()

    resp = web_client.get("/event/2020nyny")
    assert resp.status_code == 200
    soup = BeautifulSoup(resp.data, "html.parser")
    links = soup.select(".division-button .dropdown-menu a")
    assert [(a["href"], a.get_text(strip=True)) for a in links] == [
        ("/event/2020nynyd1", "Division 1")
    ]


@freeze_time("2020-02-10")
def test_render_long_cache_event_with_divisions_beyond_7_days(
    ndb_stub, web_client: Client
) -> None:
    """Events with divisions should NOT use short cache more than 7 days before start."""
    division_key = ndb.Key(Event, "2020nynyd1")
    Event(
        id="2020nynyd1",
        event_short="nynyd1",
        year=2020,
        name="Test Division 1",
        event_type_enum=EventType.CMP_DIVISION,
        start_date=datetime(2020, 3, 1),
        end_date=datetime(2020, 3, 5),
    ).put()
    Event(
        id="2020nyny",
        event_short="nyny",
        year=2020,
        name="Test Event 2020",
        event_type_enum=EventType.CMP_FINALS,
        start_date=datetime(2020, 3, 1),
        end_date=datetime(2020, 3, 5),
        divisions=[division_key],
    ).put()

    resp = web_client.get("/event/2020nyny")
    assert resp.status_code == 200
    assert "max-age=21600" in resp.headers["Cache-Control"]


@freeze_time("2020-02-10")
def test_render_long_cache_event_without_divisions_beyond_a_day(
    ndb_stub, web_client: Client
) -> None:
    """Events without divisions/parent should use long cache when not within_a_day."""
    helpers.preseed_event("2020nyny")

    resp = web_client.get("/event/2020nyny")
    assert resp.status_code == 200
    assert "max-age=21600" in resp.headers["Cache-Control"]


@ndb.synctasklet
def preseed_smugmug_album(event_key: str):
    yield Media(
        id="smugmug-album_4RWMLM",
        media_type_enum=MediaType.SMUGMUG_ALBUM,
        foreign_key="4RWMLM",
        year=int(event_key[:4]),
        details_json=json.dumps(
            {
                "title": "2026 FIRST Championship - BAE Systems",
                "web_uri": "https://nefirst.smugmug.com/2026-FIRST-AGE/2026-CMP-BAE",
                "image_count": 81,
                "cover_url": "https://photos.smugmug.com/L/cover-L.png",
                "cover_url_med": "https://photos.smugmug.com/M/cover-M.png",
                "cover_url_sm": "https://photos.smugmug.com/S/cover-S.png",
            }
        ),
        references=[ndb.Key(Event, event_key)],
    ).put_async()


def test_render_event_smugmug_album(ndb_stub, web_client: Client) -> None:
    helpers.preseed_event("2020nyny")
    preseed_smugmug_album("2020nyny")

    resp = web_client.get("/event/2020nyny")
    assert resp.status_code == 200
    soup = BeautifulSoup(resp.data, "html.parser")

    media_tab = soup.find(id="media")
    assert media_tab is not None
    assert media_tab.find(id="photo-galleries") is not None

    links = media_tab.find_all(
        "a", href="https://nefirst.smugmug.com/2026-FIRST-AGE/2026-CMP-BAE"
    )
    assert len(links) == 2

    cover, caption = links
    assert (
        "https://photos.smugmug.com/M/cover-M.png"
        in none_throws(cover.find("span"))["style"]
    )
    assert caption.text == "2026 FIRST Championship - BAE Systems"
    assert "81 photos" in none_throws(caption.parent).text


def test_render_event_no_smugmug_album(ndb_stub, web_client: Client) -> None:
    helpers.preseed_event("2020nyny")

    resp = web_client.get("/event/2020nyny")
    assert resp.status_code == 200
    soup = BeautifulSoup(resp.data, "html.parser")
    assert soup.find(id="photo-galleries") is None


@ndb.synctasklet
def preseed_event_youtube_video(event_key: str):
    yield Media(
        id="youtube_abc123",
        media_type_enum=MediaType.YOUTUBE_VIDEO,
        foreign_key="abc123",
        year=int(event_key[:4]),
        details_json="{}",
        references=[ndb.Key(Event, event_key)],
    ).put_async()


def test_media_tab_badge_counts_youtube_and_smugmug(
    ndb_stub, web_client: Client
) -> None:
    helpers.preseed_event("2020nyny")
    preseed_event_youtube_video("2020nyny")
    preseed_smugmug_album("2020nyny")

    resp = web_client.get("/event/2020nyny")
    assert resp.status_code == 200
    soup = BeautifulSoup(resp.data, "html.parser")

    media_link = soup.find("a", href="#media")
    assert media_link is not None
    assert (
        none_throws(media_link.find("span", class_="badge")).get_text(strip=True) == "2"
    )


def test_convert_component_name() -> None:
    assert convert_component_name("OPR") == "OPR"
    assert convert_component_name("rp") == "RP"
    assert convert_component_name("foulCount") == "Foul Count"


def test_label_event_keys_for() -> None:
    event = Event(id="2026hop", short_name="Hopper Division")
    assert _label_event_keys_for(event) == {
        "hopper division": "2026hop",
        "hopper": "2026hop",
    }

    event = Event(id="2026nyny", short_name="New York City")
    assert _label_event_keys_for(event) == {
        "new york city": "2026nyny",
        "new": "2026nyny",
    }

    assert _label_event_keys_for(Event(id="2026xx", short_name="  ")) == {}


def test_render_event_with_stats_medias_and_district_points(
    ndb_stub, web_client: Client
) -> None:
    helpers.preseed_district("2020ne")
    Event(
        id="2020nyny",
        event_short="nyny",
        year=2020,
        name="Test Event",
        event_type_enum=EventType.DISTRICT,
        district_key=ndb.Key(District, "2020ne"),
        start_date=datetime(2020, 3, 1),
        end_date=datetime(2020, 3, 5),
    ).put()
    Team(id="frc254", team_number=254).put()
    Team(id="frc1124", team_number=1124).put()
    for team_key in ["frc254", "frc1124"]:
        EventTeam(
            id=f"2020nyny_{team_key}",
            event=ndb.Key(Event, "2020nyny"),
            team=ndb.Key(Team, team_key),
            year=2020,
        ).put()
    Media(
        id=Media.render_key_name(MediaType.IMGUR, "abc123"),
        media_type_enum=MediaType.IMGUR,
        foreign_key="abc123",
        year=2020,
        references=[ndb.Key(Team, "frc254")],
        preferred_references=[ndb.Key(Team, "frc254")],
    ).put()
    EventDetails(
        id="2020nyny",
        matchstats={"oprs": {"frc254": 30.0, "frc1124": 10.0}},
        coprs={"Cargo": {"frc254": 5.0, "frc1124": 2.0}},
        district_points={
            "points": {
                "frc254": {
                    "qual_points": 20,
                    "elim_points": 10,
                    "alliance_points": 16,
                    "award_points": 5,
                    "total": 51,
                },
            },
            "tiebreakers": {},
        },
    ).put()

    resp = web_client.get("/event/2020nyny")
    assert resp.status_code == 200
    assert b"imgur.com/abc123" in resp.data


def test_event_rss_no_event(web_client: Client) -> None:
    resp = web_client.get("/event/2020nyny/feed")
    assert resp.status_code == 302
    assert resp.headers["Location"] == "/events"


def test_event_rss(ndb_stub, web_client: Client) -> None:
    helpers.preseed_event("2020nyny")
    resp = web_client.get("/event/2020nyny/feed")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/xml; charset=UTF-8"
    assert b"Test Event" in resp.data


def test_event_agenda_bad_key(web_client: Client) -> None:
    resp = web_client.get("/event/notakey/agenda")
    assert resp.status_code == 404


def test_event_agenda_no_agenda(ndb_stub, web_client: Client) -> None:
    helpers.preseed_event("2020nyny")
    resp = web_client.get("/event/2020nyny/agenda")
    assert resp.status_code == 404


def test_event_agenda(ndb_stub, web_client: Client) -> None:
    Event(
        id="2020nyny",
        event_short="nyny",
        year=2020,
        event_type_enum=EventType.REGIONAL,
    ).put()
    resp = web_client.get("/event/2020nyny/agenda")
    assert resp.status_code == 302
    assert (
        resp.headers["Location"]
        == "https://info.firstinspires.org/hubfs/web/event/frc/2020/2020_NYNY_Agenda.pdf"
    )


def test_render_event_district_without_display_name(
    ndb_stub, web_client: Client
) -> None:
    helpers.preseed_event("2020nyny")
    District(id="2020ne", year=2020, abbreviation="ne").put()
    event = none_throws(Event.get_by_id("2020nyny"))
    event.district_key = ndb.Key(District, "2020ne")
    event.put()

    resp = web_client.get("/event/2020nyny")
    assert resp.status_code == 200
    assert '<a href="/events/ne/2020">NE District</a>' in resp.get_data(as_text=True)


@freeze_time("2026-10-10")
def test_render_offseason_event_nexus_footer_without_first_api(
    ndb_stub, web_client: Client
) -> None:
    Event(
        id="2026ohnew",
        event_short="ohnew",
        year=2026,
        name="Offseason Test",
        event_type_enum=EventType.OFFSEASON,
        official=False,
        nexus_code="2026ohnew",
        start_date=datetime(2026, 10, 10),
        end_date=datetime(2026, 10, 11),
    ).put()
    Team(id="frc254", team_number=254).put()
    EventTeam(
        id="2026ohnew_frc254",
        event=ndb.Key(Event, "2026ohnew"),
        team=ndb.Key(Team, "frc254"),
        year=2026,
        pit_location=EventTeamPitLocation(location="A12"),
    ).put()

    resp = web_client.get("/event/2026ohnew")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Pit Locations provided by the" in html
    assert "https://frc.nexus/en/api" in html
    assert "https://frc.nexus/en/event/2026ohnew/team/254/map" in html
    assert "Events API" not in html


@freeze_time("2026-10-15")
def test_render_offseason_event_hides_nexus_after_event_ends(
    ndb_stub, web_client: Client
) -> None:
    Event(
        id="2026ohnew",
        event_short="ohnew",
        year=2026,
        name="Offseason Test",
        event_type_enum=EventType.OFFSEASON,
        official=False,
        nexus_code="2026ohnew",
        start_date=datetime(2026, 10, 10),
        end_date=datetime(2026, 10, 11),
    ).put()
    Team(id="frc254", team_number=254).put()
    EventTeam(
        id="2026ohnew_frc254",
        event=ndb.Key(Event, "2026ohnew"),
        team=ndb.Key(Team, "frc254"),
        year=2026,
        pit_location=EventTeamPitLocation(location="A12"),
    ).put()

    resp = web_client.get("/event/2026ohnew")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Pit Locations provided by the" not in html
    assert "https://frc.nexus/en/event/2026ohnew/team/254/map" not in html
