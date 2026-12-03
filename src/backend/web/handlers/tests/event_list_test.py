import datetime
import json
import re

from bs4 import BeautifulSoup
from freezegun import freeze_time
from pyre_extensions import none_throws
from werkzeug.test import Client

from backend.common.consts.event_type import EventType
from backend.common.consts.webcast_status import WebcastStatus
from backend.common.consts.webcast_type import WebcastType
from backend.common.memcache_models.webcast_online_status_memcache import (
    WebcastOnlineStatusMemcache,
)
from backend.common.models.district import District
from backend.common.models.event import Event
from backend.common.models.webcast import Webcast
from backend.web.handlers.tests import helpers


def test_bad_year(web_client: Client) -> None:
    resp = web_client.get("/events/9999")
    assert resp.status_code == 404


def test_valid_years_dropdown(ndb_stub, web_client: Client) -> None:
    resp = web_client.get("/events")
    assert resp.status_code == 200

    year_dropdown = BeautifulSoup(resp.data, "html.parser").find(id="valid-years")
    assert year_dropdown is not None

    expected_years = list(reversed(range(1992, datetime.datetime.now().year + 1)))
    assert [
        int(y.get_text()) for y in year_dropdown.contents if y != "\n"
    ] == expected_years


@freeze_time("2020-04-02")
def test_render_event_short_cache(ndb_stub, web_client: Client) -> None:
    helpers.preseed_event("2020nyny")

    resp = web_client.get("/events/2020")
    assert resp.status_code == 200
    assert "max-age=300" in resp.headers["Cache-Control"]


def test_render_event(ndb_stub, web_client: Client) -> None:
    helpers.preseed_event("2020nyny")

    resp = web_client.get("/events/2020")
    assert resp.status_code == 200
    assert "max-age=86400" in resp.headers["Cache-Control"]

    event_types = BeautifulSoup(resp.data, "html.parser").find_all(
        id=re.compile(r"event_label_container_.*")
    )
    assert len(event_types) == 1
    container = event_types[0]
    assert container["id"] == "event_label_container_offseason"

    title = none_throws(container.find("h2"))
    assert title["id"] == "offseason"
    assert "".join(title.strings) == "Offseason 1 Events"

    table = none_throws(container.find("table"))
    rows = none_throws(table.find("tbody")).find_all("tr")
    assert len(rows) == 1
    event_row = rows[0]

    # Event Name
    assert "".join(event_row.find_all("td")[0].stripped_strings) == "Test Event"

    # Event Webcast
    assert "".join(event_row.find_all("td")[1].stripped_strings) == "Offline"

    # Event Dates
    assert "".join(event_row.find_all("td")[2].strings) == "Mar 1st to Mar 5th, 2020"


@freeze_time("2020-03-02")
def test_render_event_offline_webcast_has_scheduled_start_tooltip(
    ndb_stub, web_client: Client
) -> None:
    helpers.preseed_event("2020nyny")

    webcast_status = Webcast(
        type=WebcastType.TWITCH,
        channel="firstinspires",
        status=WebcastStatus.OFFLINE,
        stream_title="Upcoming Stream",
        viewer_count=None,
        scheduled_start_time_utc="2020-03-02T18:00:00Z",
    )
    WebcastOnlineStatusMemcache(webcast_status).put(webcast_status)

    resp = web_client.get("/events/2020")
    assert resp.status_code == 200

    event_types = BeautifulSoup(resp.data, "html.parser").find_all(
        id=re.compile(r"event_label_container_.*")
    )
    assert len(event_types) == 1

    row = none_throws(event_types[0].select_one("table tbody tr"))
    webcast_link = row.find_all("td")[1].find("a", class_="tba-webcast-offline-tooltip")
    assert webcast_link is not None
    assert webcast_link.get("data-scheduled-start-utc") == "2020-03-02T18:00:00Z"
    assert webcast_link.get("title") == "scheduled to start at"
    assert "tooltip" in webcast_link.get_attribute_list("rel")


@freeze_time("2020-03-02")
def test_render_event_without_webcast_today(ndb_stub, web_client: Client) -> None:
    Event(
        id="2020nyny",
        event_short="nyny",
        year=2020,
        name="Test Event",
        event_type_enum=EventType.OFFSEASON,
        start_date=datetime.datetime(2020, 3, 1),
        end_date=datetime.datetime(2020, 3, 5),
        webcast_json=json.dumps(
            [{"type": "twitch", "channel": "firstinspires", "date": "2020-03-01"}]
        ),
    ).put()

    resp = web_client.get("/events/2020")
    assert resp.status_code == 200

    soup = BeautifulSoup(resp.data, "html.parser")
    row = none_throws(soup.select_one("#event_label_container_offseason tbody tr"))
    webcast_cell = row.find_all("td")[1]
    assert "".join(webcast_cell.stripped_strings) == "Add webcast"
    add_link = none_throws(webcast_cell.select_one("a"))
    assert add_link["href"] == "/suggest/event/webcast?event_key=2020nyny"


def test_render_years_events(
    ndb_stub, web_client: Client, setup_full_year_events
) -> None:
    resp = web_client.get("/events/2019")
    assert resp.status_code == 200

    event_types = BeautifulSoup(resp.data, "html.parser").find_all(
        id=re.compile(r"event_label_container_.*")
    )
    event_type_names = ["".join(none_throws(t.find("h2")).strings) for t in event_types]
    assert event_type_names == [
        "Week 1 17 Events",
        "Week 2 33 Events",
        "Week 3 33 Events",
        "Week 4 32 Events",
        "Week 5 31 Events",
        "Week 6 22 Events",
        "Week 7 11 Events",
        "FIRST Championship - Houston 7 Events",
        "FIRST Championship - Detroit 7 Events",
        "Preseason 10 Events",
        "Offseason 100 Events",
    ]


def test_render_event_state_prov_filter(ndb_stub, web_client: Client) -> None:
    Event(
        id="2020nyny",
        event_short="nyny",
        year=2020,
        name="New York City",
        event_type_enum=EventType.REGIONAL,
        state_prov="NY",
        start_date=datetime.datetime(2020, 3, 1),
        end_date=datetime.datetime(2020, 3, 5),
    ).put()
    helpers.preseed_district("2020ne")

    resp = web_client.get("/events/2020?state_prov=NY")
    assert resp.status_code == 200
    assert b"New York City" in resp.data
    assert b"Event 1" not in resp.data


def test_render_event_state_prov_empty_redirects(ndb_stub, web_client: Client) -> None:
    resp = web_client.get("/events/2020?state_prov=")
    assert resp.status_code == 302
    assert resp.headers["Location"] == "/events/2020"


def test_render_event_state_prov_no_events_redirects(
    ndb_stub, web_client: Client
) -> None:
    helpers.preseed_event("2020nyny")
    resp = web_client.get("/events/2020?state_prov=ZZ")
    assert resp.status_code == 302
    assert resp.headers["Location"] == "/events/2020"


def test_render_districts_dropdown_without_display_name(
    ndb_stub, web_client: Client
) -> None:
    helpers.preseed_event("2020nyny")
    District(id="2020ne", year=2020, abbreviation="ne", display_name="Zed").put()
    District(id="2020fim", year=2020, abbreviation="fim").put()

    resp = web_client.get("/events/2020")
    assert resp.status_code == 200

    body = resp.get_data(as_text=True)
    assert 'href="/events/fim/2020">FIM</a>' in body
    assert body.index(">FIM</a>") < body.index(">Zed</a>")
