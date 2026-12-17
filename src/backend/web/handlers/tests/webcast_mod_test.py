import json
from datetime import datetime, timedelta
from typing import Optional
from unittest import mock
from urllib.parse import parse_qs, urlparse

import pytest
from bs4 import BeautifulSoup
from pyre_extensions import none_throws
from werkzeug.test import Client

from backend.common.consts.account_permission import AccountPermission
from backend.common.consts.event_type import EventType
from backend.common.consts.webcast_status import WebcastStatus
from backend.common.consts.webcast_type import WebcastType
from backend.common.memcache_models.webcast_online_status_memcache import (
    WebcastOnlineStatusMemcache,
)
from backend.common.models.audit_log_entry import AuditLogEntry
from backend.common.models.event import Event
from backend.common.models.event_team import EventTeam
from backend.common.models.match import Match
from backend.common.models.team import Team
from backend.common.models.webcast import Webcast


@pytest.fixture(autouse=True)
def create_events(ndb_stub) -> None:
    now = datetime.now()
    active_event = Event(
        id=f"{now.year}casj",
        name="Silicon Valley Regional",
        event_short="casj",
        short_name="SVR",
        year=now.year,
        start_date=now - timedelta(days=1),
        end_date=now + timedelta(days=1),
        timezone_id="America/Los_Angeles",
        city="San Jose",
        state_prov="CA",
        country="USA",
        venue="Venue",
        venue_address="123 Main St",
        event_type_enum=EventType.REGIONAL,
        official=True,
        website="https://example.com",
        webcast_json=json.dumps(
            [
                {"type": "twitch", "channel": "frc0"},
                {
                    "type": "youtube",
                    "channel": "abc123",
                    "date": now.strftime("%Y-%m-%d"),
                },
            ]
        ),
    )
    active_event.put()

    active_event_no_webcast = Event(
        id=f"{now.year}cada",
        name="No Webcast Open",
        event_short="cada",
        short_name="No Webcast",
        year=now.year,
        start_date=now - timedelta(hours=6),
        end_date=now + timedelta(hours=6),
        timezone_id="America/Los_Angeles",
        city="Davis",
        state_prov="CA",
        country="USA",
        venue="Venue",
        venue_address="456 Main St",
        event_type_enum=EventType.REGIONAL,
        official=True,
        website="https://example.com/2",
        webcast_json="",
    )
    active_event_no_webcast.put()

    inactive_event = Event(
        id=f"{now.year}nyny",
        name="Inactive Event",
        event_short="nyny",
        short_name="Inactive",
        year=now.year,
        start_date=now - timedelta(days=10),
        end_date=now - timedelta(days=8),
        timezone_id="America/New_York",
        city="New York",
        state_prov="NY",
        country="USA",
        venue="Venue",
        venue_address="789 Main St",
        event_type_enum=EventType.REGIONAL,
        official=True,
        website="https://example.com/3",
        webcast_json=json.dumps([{"type": "twitch", "channel": "oldstream"}]),
    )
    inactive_event.put()

    offseason_unlinked = Event(
        id=f"{now.year}ohnew",
        name="Ohio Offseason",
        event_short="ohnew",
        short_name="OHNEW",
        year=now.year,
        start_date=now + timedelta(days=20),
        end_date=now + timedelta(days=22),
        timezone_id="America/New_York",
        city="Columbus",
        state_prov="OH",
        country="USA",
        venue="Venue",
        venue_address="101 Main St",
        event_type_enum=EventType.OFFSEASON,
        official=False,
    )
    offseason_unlinked.put()

    offseason_linked = Event(
        id=f"{now.year}caoff",
        name="California Offseason",
        event_short="caoff",
        short_name="CAOFF",
        year=now.year,
        start_date=now + timedelta(days=10),
        end_date=now + timedelta(days=11),
        timezone_id="America/Los_Angeles",
        city="San Jose",
        state_prov="CA",
        country="USA",
        venue="Venue",
        venue_address="202 Main St",
        event_type_enum=EventType.OFFSEASON,
        official=True,
        first_code="CAOFF",
    )
    offseason_linked.put()

    offseason_started = Event(
        id=f"{now.year}pastoff",
        name="Past Offseason",
        event_short="pastoff",
        short_name="PASTOFF",
        year=now.year,
        start_date=now - timedelta(days=2),
        end_date=now + timedelta(days=1),
        timezone_id="America/Los_Angeles",
        city="Oakland",
        state_prov="CA",
        country="USA",
        venue="Venue",
        venue_address="404 Main St",
        event_type_enum=EventType.OFFSEASON,
        official=False,
    )
    offseason_started.put()

    offseason_old_year = Event(
        id=f"{now.year - 1}oldoff",
        name="Old Year Offseason",
        event_short="oldoff",
        short_name="OLDOFF",
        year=now.year - 1,
        start_date=now + timedelta(days=10),
        end_date=now + timedelta(days=11),
        timezone_id="America/Los_Angeles",
        city="Los Angeles",
        state_prov="CA",
        country="USA",
        venue="Venue",
        venue_address="303 Main St",
        event_type_enum=EventType.OFFSEASON,
        official=False,
    )
    offseason_old_year.put()

    offseason_next_year = Event(
        id=f"{now.year + 1}nextoff",
        name="Next Year Offseason",
        event_short="nextoff",
        short_name="NEXTOFF",
        year=now.year + 1,
        start_date=now + timedelta(days=375),
        end_date=now + timedelta(days=377),
        timezone_id="America/New_York",
        city="Boston",
        state_prov="MA",
        country="USA",
        venue="Venue",
        venue_address="505 Main St",
        event_type_enum=EventType.OFFSEASON,
        official=False,
    )
    offseason_next_year.put()

    offseason_two_years_out = Event(
        id=f"{now.year + 2}futoff",
        name="Two Years Out Offseason",
        event_short="futoff",
        short_name="FUTOFF",
        year=now.year + 2,
        start_date=now + timedelta(days=740),
        end_date=now + timedelta(days=742),
        timezone_id="America/New_York",
        city="Boston",
        state_prov="MA",
        country="USA",
        venue="Venue",
        venue_address="606 Main St",
        event_type_enum=EventType.OFFSEASON,
        official=False,
    )
    offseason_two_years_out.put()

    webcast_status = Webcast(
        type=WebcastType.TWITCH,
        channel="frc0",
        status=WebcastStatus.ONLINE,
        stream_title="Field stream",
    )
    WebcastOnlineStatusMemcache(webcast_status).put(webcast_status)


@pytest.fixture
def login_user_with_permission(login_user):
    login_user.permissions = [AccountPermission.REVIEW_MEDIA]
    return login_user


@pytest.fixture
def login_user_with_offseason_permission(login_user):
    login_user.permissions = [AccountPermission.REVIEW_OFFSEASON_EVENTS]
    return login_user


def test_login_redirect(web_client: Client) -> None:
    response = web_client.get("/mod/webcasts")

    assert response.status_code == 302
    assert urlparse(response.headers["Location"]).path == "/account/login"


def test_requires_permission(login_user, web_client: Client) -> None:
    response = web_client.get("/mod/webcasts")

    assert response.status_code == 401


def test_list_shows_active_events_and_status(
    login_user_with_permission, web_client: Client
) -> None:
    response = web_client.get("/mod/webcasts")

    assert response.status_code == 200
    soup = BeautifulSoup(response.data, "html.parser")
    events_table = soup.find(id="active-webcast-events")
    assert events_table is not None
    assert "Silicon Valley Regional" in events_table.get_text()
    assert "No Webcast Open" in events_table.get_text()
    assert "Inactive Event" not in events_table.get_text()
    assert "online" in events_table.get_text()
    assert "frc0" in events_table.get_text()


def test_admin_can_view_detail(login_admin, web_client: Client) -> None:
    event_key = f"{datetime.now().year}casj"

    response = web_client.get(f"/mod/webcast/{event_key}")

    assert response.status_code == 200
    soup = BeautifulSoup(response.data, "html.parser")
    assert soup.find(id="webcast-list") is not None
    assert soup.find(id="add-webcast-form") is not None

    update_all_dates_buttons = [
        btn for btn in soup.find_all("button") if "Update All Dates" in btn.get_text()
    ]
    assert len(update_all_dates_buttons) == 1


@mock.patch(
    "backend.web.handlers.webcast_mod.YouTubeVideoHelper.get_scheduled_start_times"
)
def test_add_webcast_from_url_autofills_youtube_date(
    mock_get_scheduled_start_times,
    login_user_with_permission,
    web_client: Client,
    taskqueue_stub,
) -> None:
    event_key = f"{datetime.now().year}casj"
    mock_get_scheduled_start_times.return_value.get_result.return_value = {
        "xyz987": "2026-03-28"
    }

    response = web_client.post(
        f"/mod/webcast/{event_key}/add",
        data={"webcast_url": "https://www.youtube.com/watch?v=xyz987"},
    )

    assert response.status_code == 302
    event = Event.get_by_id(event_key)
    assert event is not None
    assert Webcast(type=WebcastType.YOUTUBE, channel="xyz987", date="2026-03-28") in (
        event.webcast or []
    )


def test_add_invalid_webcast_url_redirects_with_error(
    login_user_with_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}casj"

    response = web_client.post(
        f"/mod/webcast/{event_key}/add",
        data={"webcast_url": "https://example.com/not-supported"},
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == f"/mod/webcast/{event_key}"
    assert parse_qs(parsed.query)["status"] == ["invalid_webcast_url"]


def test_remove_webcast(
    login_user_with_permission, web_client: Client, taskqueue_stub
) -> None:
    event_key = f"{datetime.now().year}casj"

    response = web_client.post(
        f"/mod/webcast/{event_key}/remove",
        data={
            "index": "2",
            "type": "twitch",
            "channel": "frc0",
            "csrf_token": "ignore-me",
        },
    )

    assert response.status_code == 302
    event = Event.get_by_id(event_key)
    assert event is not None
    webcasts = event.webcast or []
    assert len(webcasts) == 1
    assert webcasts[0]["channel"] == "abc123"


def test_update_webcast_date_success(
    login_user_with_permission, web_client: Client, taskqueue_stub
) -> None:
    event_key = f"{datetime.now().year}casj"
    response = web_client.post(
        f"/mod/webcast/{event_key}/update_date",
        data={
            "index": "1",
            "type": "youtube",
            "channel": "abc123",
            "file": "",
            "date": datetime.now().strftime("%Y-%m-%d"),
            "csrf_token": "ignore-me",
        },
    )

    assert response.status_code == 302
    event = Event.get_by_id(event_key)
    assert event is not None
    youtube_webcasts = [w for w in event.webcast if w["type"] == "youtube"]
    assert len(youtube_webcasts) == 1
    assert youtube_webcasts[0]["date"] == datetime.now().strftime("%Y-%m-%d")


def test_update_webcast_date_invalid_format(
    login_user_with_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}casj"
    response = web_client.post(
        f"/mod/webcast/{event_key}/update_date",
        data={
            "index": "1",
            "type": "youtube",
            "channel": "abc123",
            "file": "",
            "date": "03/01/2026",
            "csrf_token": "ignore-me",
        },
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == f"/mod/webcast/{event_key}"
    assert parse_qs(parsed.query)["status"] == ["invalid_webcast_date_format"]


def test_update_webcast_date_out_of_event_range(
    login_user_with_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}casj"
    response = web_client.post(
        f"/mod/webcast/{event_key}/update_date",
        data={
            "index": "1",
            "type": "youtube",
            "channel": "abc123",
            "file": "",
            "date": (datetime.now() + timedelta(days=14)).strftime("%Y-%m-%d"),
            "csrf_token": "ignore-me",
        },
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == f"/mod/webcast/{event_key}"
    assert parse_qs(parsed.query)["status"] == ["webcast_date_out_of_range"]


def test_webcast_detail_renders_status_error_message(
    login_user_with_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}casj"

    response = web_client.get(
        f"/mod/webcast/{event_key}?status=invalid_webcast_date_format"
    )

    assert response.status_code == 200
    soup = BeautifulSoup(response.data, "html.parser")
    status_message = soup.find(id="webcast-status-message")
    assert status_message is not None
    assert "Webcast date must be in YYYY-MM-DD format." in status_message.get_text()


@mock.patch(
    "backend.web.handlers.webcast_mod.YouTubeVideoHelper.get_scheduled_start_times"
)
def test_update_all_webcast_dates_success(
    mock_get_scheduled_start_times,
    login_user_with_permission,
    web_client: Client,
    taskqueue_stub,
) -> None:
    event_key = f"{datetime.now().year}casj"
    mock_get_scheduled_start_times.return_value.get_result.return_value = {
        "abc123": datetime.now().strftime("%Y-%m-%d"),
    }

    response = web_client.post(
        f"/mod/webcast/{event_key}/update_all_dates",
        data={"csrf_token": "ignore-me"},
    )

    assert response.status_code == 302
    event = Event.get_by_id(event_key)
    assert event is not None
    youtube_webcasts = [w for w in event.webcast if w["type"] == "youtube"]
    assert len(youtube_webcasts) == 1
    assert youtube_webcasts[0]["date"] == datetime.now().strftime("%Y-%m-%d")


def test_remove_webcast_creates_audit_log(
    login_user_with_permission, web_client: Client, taskqueue_stub
) -> None:
    event_key = f"{datetime.now().year}casj"

    response = web_client.post(
        f"/mod/webcast/{event_key}/remove",
        data={
            "index": "2",
            "type": "twitch",
            "channel": "frc0",
        },
    )

    assert response.status_code == 302

    entries = AuditLogEntry.query().fetch()
    assert len(entries) == 1

    entry = entries[0]
    assert entry.account == login_user_with_permission.account_key
    assert entry.endpoint == "webcast_mod.webcast_remove"
    assert entry.target_key is not None
    assert entry.target_key.kind() == "Event"
    assert entry.target_key.id() == event_key
    assert entry.url_args == {"event_key": event_key}
    assert entry.form_params == {
        "index": ["2"],
        "type": ["twitch"],
        "channel": ["frc0"],
    }


def test_remove_webcast_bad_request_redirects_with_status_and_audits(
    login_user_with_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}casj"

    response = web_client.post(
        f"/mod/webcast/{event_key}/remove",
        data={
            "index": "2",
            "type": "twitch",
        },
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == f"/mod/webcast/{event_key}"
    assert parse_qs(parsed.query)["status"] == ["missing_webcast_channel"]
    assert AuditLogEntry.query().count() == 1


def test_post_requires_permission(login_user, web_client: Client) -> None:
    event_key = f"{datetime.now().year}casj"

    response = web_client.post(
        f"/mod/webcast/{event_key}/remove",
        data={"index": "1", "type": "twitch", "channel": "frc0"},
    )

    assert response.status_code == 401


def test_offseason_list_login_redirect(web_client: Client) -> None:
    response = web_client.get("/mod/offseasons")

    assert response.status_code == 302
    assert urlparse(response.headers["Location"]).path == "/account/login"


def test_offseason_list_requires_permission(login_user, web_client: Client) -> None:
    response = web_client.get("/mod/offseasons")

    assert response.status_code == 401


def test_offseason_list_shows_current_and_next_year_events(
    login_user_with_offseason_permission, web_client: Client
) -> None:
    now = datetime.now()
    response = web_client.get("/mod/offseasons")

    assert response.status_code == 200
    soup = BeautifulSoup(response.data, "html.parser")
    assert f"Link {now.year} and {now.year + 1} offseason events" in soup.get_text()
    events_table = soup.find(id="offseason-events")
    assert events_table is not None
    row_ids = [row.get("id") for row in events_table.select("tbody tr")]
    assert row_ids == [
        f"event-{now.year}pastoff",
        f"event-{now.year}caoff",
        f"event-{now.year}ohnew",
        f"event-{now.year + 1}nextoff",
    ]
    assert "Ohio Offseason" in events_table.get_text()
    assert "California Offseason" in events_table.get_text()
    assert "Next Year Offseason" in events_table.get_text()
    assert "Old Year Offseason" not in events_table.get_text()
    assert "Two Years Out Offseason" not in events_table.get_text()

    linked_input = soup.find("input", id=f"first-code-{now.year}caoff")
    assert linked_input is not None
    assert linked_input.get("disabled") is not None
    assert soup.find("button", id=f"unlink-{now.year}caoff") is not None

    unlinked_input = soup.find("input", id=f"first-code-{now.year}ohnew")
    assert unlinked_input is not None
    assert unlinked_input.get("disabled") is None
    assert soup.find("button", id=f"unlink-{now.year}ohnew") is None
    future_delete = soup.find("button", id=f"delete-{now.year}ohnew")
    assert future_delete is not None
    assert future_delete.get("disabled") is None

    next_year_input = soup.find("input", id=f"first-code-{now.year + 1}nextoff")
    assert next_year_input is not None
    assert next_year_input.get("disabled") is None
    next_year_delete = soup.find("button", id=f"delete-{now.year + 1}nextoff")
    assert next_year_delete is not None
    assert next_year_delete.get("disabled") is None

    started_delete = soup.find("button", id=f"delete-{now.year}pastoff")
    assert started_delete is not None
    assert started_delete.get("disabled") is not None


def test_offseason_list_empty_state(
    login_user_with_offseason_permission, web_client: Client
) -> None:
    now = datetime.now()
    for event in Event.query(Event.event_type_enum == EventType.OFFSEASON).fetch():
        event.key.delete()

    response = web_client.get("/mod/offseasons")

    assert response.status_code == 200
    soup = BeautifulSoup(response.data, "html.parser")
    assert soup.find(id="offseason-events") is None
    assert (
        f"No offseason events found for {now.year} or {now.year + 1}."
        in soup.get_text()
    )


def test_offseason_link_next_year_with_frc_events_url(
    login_user_with_offseason_permission, web_client: Client, taskqueue_stub
) -> None:
    next_year = datetime.now().year + 1
    event_key = f"{next_year}nextoff"
    response = web_client.post(
        f"/mod/offseason/{event_key}/link",
        data={
            "first_code": f"https://frc-events.firstinspires.org/{next_year}/NEXTOFF",
            "csrf_token": "ignore-me",
        },
    )

    assert response.status_code == 302
    event = Event.get_by_id(event_key)
    assert event is not None
    assert event.official is True
    assert event.first_code == "NEXTOFF"

    tasks = taskqueue_stub.get_filtered_tasks(queue_names="datafeed")
    assert any(
        t.url == f"/backend-tasks/enqueue/event_details/{event_key}" for t in tasks
    )


def test_offseason_link_next_year_rejects_mismatched_year_url(
    login_user_with_offseason_permission, web_client: Client
) -> None:
    now = datetime.now()
    event_key = f"{now.year + 1}nextoff"
    response = web_client.post(
        f"/mod/offseason/{event_key}/link",
        data={
            "first_code": f"https://frc-events.firstinspires.org/{now.year}/NEXTOFF",
            "csrf_token": "ignore-me",
        },
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == "/mod/offseasons"
    assert parse_qs(parsed.query)["status"] == ["invalid_first_code"]


def test_offseason_link_with_code(
    login_user_with_offseason_permission, web_client: Client, taskqueue_stub
) -> None:
    event_key = f"{datetime.now().year}ohnew"
    response = web_client.post(
        f"/mod/offseason/{event_key}/link",
        data={"first_code": "ohnew", "csrf_token": "ignore-me"},
    )

    assert response.status_code == 302
    event = Event.get_by_id(event_key)
    assert event is not None
    assert event.official is True
    assert event.first_code == "OHNEW"

    tasks = taskqueue_stub.get_filtered_tasks(queue_names="datafeed")
    assert any(
        t.url == f"/backend-tasks/enqueue/event_details/{event_key}" for t in tasks
    )


def test_offseason_link_with_frc_events_url(
    login_user_with_offseason_permission, web_client: Client, taskqueue_stub
) -> None:
    event_key = f"{datetime.now().year}ohnew"
    response = web_client.post(
        f"/mod/offseason/{event_key}/link",
        data={
            "first_code": f"https://frc-events.firstinspires.org/{datetime.now().year}/OHNEW",
            "csrf_token": "ignore-me",
        },
    )

    assert response.status_code == 302
    event = Event.get_by_id(event_key)
    assert event is not None
    assert event.first_code == "OHNEW"


def test_offseason_link_invalid_code_redirects_error(
    login_user_with_offseason_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}ohnew"
    response = web_client.post(
        f"/mod/offseason/{event_key}/link",
        data={"first_code": "bad code", "csrf_token": "ignore-me"},
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == "/mod/offseasons"
    assert parse_qs(parsed.query)["status"] == ["invalid_first_code"]


def test_offseason_link_when_already_linked(
    login_user_with_offseason_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}caoff"
    response = web_client.post(
        f"/mod/offseason/{event_key}/link",
        data={"first_code": "CAOFF", "csrf_token": "ignore-me"},
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == "/mod/offseasons"
    assert parse_qs(parsed.query)["status"] == ["already_linked"]


def test_offseason_unlink(
    login_user_with_offseason_permission, web_client: Client, taskqueue_stub
) -> None:
    event_key = f"{datetime.now().year}caoff"

    response = web_client.post(
        f"/mod/offseason/{event_key}/unlink",
        data={"csrf_token": "ignore-me"},
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == "/mod/offseasons"
    assert parse_qs(parsed.query)["status"] == ["unlinked"]

    event = Event.get_by_id(event_key)
    assert event is not None
    assert event.first_code is None
    assert event.official is False


def test_offseason_unlink_when_not_linked(
    login_user_with_offseason_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}ohnew"

    response = web_client.post(
        f"/mod/offseason/{event_key}/unlink",
        data={"csrf_token": "ignore-me"},
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == "/mod/offseasons"
    assert parse_qs(parsed.query)["status"] == ["not_linked"]


def test_offseason_nexus_link_with_code(
    login_user_with_offseason_permission, web_client: Client, taskqueue_stub
) -> None:
    event_key = f"{datetime.now().year}ohnew"
    response = web_client.post(
        f"/mod/offseason/{event_key}/nexus/link",
        data={"nexus_code": event_key, "csrf_token": "ignore-me"},
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == "/mod/offseasons"
    assert parse_qs(parsed.query)["status"] == ["nexus_linked"]

    event = Event.get_by_id(event_key)
    assert event is not None
    assert event.nexus_code == event_key
    assert event.official is False

    tasks = taskqueue_stub.get_filtered_tasks(queue_names="datafeed")
    assert any(t.url == f"/tasks/get/nexus_pit_locations/{event_key}" for t in tasks)
    assert AuditLogEntry.query().count() == 1


def test_offseason_nexus_link_with_url(
    login_user_with_offseason_permission, web_client: Client, taskqueue_stub
) -> None:
    next_year = datetime.now().year + 1
    event_key = f"{next_year}nextoff"
    response = web_client.post(
        f"/mod/offseason/{event_key}/nexus/link",
        data={
            "nexus_code": f"https://frc.nexus/en/event/{event_key}/map",
            "csrf_token": "ignore-me",
        },
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == "/mod/offseasons"
    assert parse_qs(parsed.query)["status"] == ["nexus_linked"]

    event = Event.get_by_id(event_key)
    assert event is not None
    assert event.nexus_code == event_key

    # Linked event shows disabled input + unlink button on /mod/offseasons
    list_resp = web_client.get("/mod/offseasons")
    assert list_resp.status_code == 200
    soup = BeautifulSoup(list_resp.data, "html.parser")
    nexus_input = soup.find("input", id=f"nexus-code-{event_key}")
    assert nexus_input is not None
    assert nexus_input.get("disabled") is not None
    assert nexus_input.get("value") == event_key
    assert soup.find("button", id=f"unlink-nexus-{event_key}") is not None


def test_offseason_nexus_link_invalid_code(
    login_user_with_offseason_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}ohnew"
    response = web_client.post(
        f"/mod/offseason/{event_key}/nexus/link",
        data={"nexus_code": "bad code", "csrf_token": "ignore-me"},
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == "/mod/offseasons"
    assert parse_qs(parsed.query)["status"] == ["invalid_nexus_code"]


def test_offseason_nexus_link_already_linked(
    login_user_with_offseason_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}ohnew"
    event = none_throws(Event.get_by_id(event_key))
    event.nexus_code = "existing"
    event.put()

    response = web_client.post(
        f"/mod/offseason/{event_key}/nexus/link",
        data={"nexus_code": "other", "csrf_token": "ignore-me"},
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == "/mod/offseasons"
    assert parse_qs(parsed.query)["status"] == ["nexus_already_linked"]


def test_offseason_nexus_link_rejects_non_offseason(
    login_user_with_offseason_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}casj"
    response = web_client.post(
        f"/mod/offseason/{event_key}/nexus/link",
        data={"nexus_code": event_key, "csrf_token": "ignore-me"},
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == "/mod/offseasons"
    assert parse_qs(parsed.query)["status"] == ["invalid_event_type"]


def test_offseason_nexus_unlink(
    login_user_with_offseason_permission, web_client: Client, taskqueue_stub
) -> None:
    event_key = f"{datetime.now().year}ohnew"
    event = none_throws(Event.get_by_id(event_key))
    event.nexus_code = event_key
    event.put()

    response = web_client.post(
        f"/mod/offseason/{event_key}/nexus/unlink",
        data={"csrf_token": "ignore-me"},
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == "/mod/offseasons"
    assert parse_qs(parsed.query)["status"] == ["nexus_unlinked"]

    reloaded = Event.get_by_id(event_key)
    assert reloaded is not None
    assert reloaded.nexus_code is None
    assert AuditLogEntry.query().count() == 1


def test_offseason_nexus_unlink_when_not_linked(
    login_user_with_offseason_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}ohnew"
    response = web_client.post(
        f"/mod/offseason/{event_key}/nexus/unlink",
        data={"csrf_token": "ignore-me"},
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == "/mod/offseasons"
    assert parse_qs(parsed.query)["status"] == ["nexus_not_linked"]


def test_offseason_nexus_unlink_rejects_non_offseason(
    login_user_with_offseason_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}casj"
    response = web_client.post(
        f"/mod/offseason/{event_key}/nexus/unlink",
        data={"csrf_token": "ignore-me"},
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == "/mod/offseasons"
    assert parse_qs(parsed.query)["status"] == ["invalid_event_type"]


def test_offseason_nexus_rejects_invalid_event_key(
    login_user_with_offseason_permission, web_client: Client
) -> None:
    Event(
        id="badkey",
        name="Bad Key Event",
        event_short="bad-key!",
        year=datetime.now().year,
        event_type_enum=EventType.OFFSEASON,
    ).put()

    link_resp = web_client.post(
        "/mod/offseason/badkey/nexus/link",
        data={"nexus_code": "2026ohnew", "csrf_token": "ignore-me"},
    )
    assert link_resp.status_code == 302
    assert parse_qs(urlparse(link_resp.headers["Location"]).query)["status"] == [
        "invalid_event_key"
    ]

    unlink_resp = web_client.post(
        "/mod/offseason/badkey/nexus/unlink",
        data={"csrf_token": "ignore-me"},
    )
    assert unlink_resp.status_code == 302
    assert parse_qs(urlparse(unlink_resp.headers["Location"]).query)["status"] == [
        "invalid_event_key"
    ]


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("", None),
        ("   ", None),
        ("2026ohnew", "2026ohnew"),
        ("  demo0755  ", "demo0755"),
        ("bad code", None),
        ("foo/bar", None),
        ("https://frc.nexus/en/event/2026ohnew", "2026ohnew"),
        ("https://frc.nexus/en/event/2026ohnew/map", "2026ohnew"),
        ("https://www.frc.nexus/en/event/demo0755/team/254/map", "demo0755"),
        ("https://frc.nexus/event/2026iri", "2026iri"),
        ("HTTPS://FRC.NEXUS/en/event/2026ohnew", "2026ohnew"),
        ("https://example.com/en/event/2026ohnew", None),
        ("https://frc.nexus/a/b/event/2026ohnew", None),
        ("https://frc.nexus/en/event", None),
        ("https://frc.nexus/en/about", None),
    ],
)
def test_parse_nexus_code(raw: str, expected: Optional[str]) -> None:
    from backend.web.handlers.webcast_mod import _parse_nexus_code

    assert _parse_nexus_code(raw) == expected


def test_offseason_delete(
    login_user_with_offseason_permission, web_client: Client, taskqueue_stub
) -> None:
    event_key = f"{datetime.now().year}ohnew"
    event = Event.get_by_id(event_key)
    assert event is not None

    Team(id="frc1", team_number=1, nickname="Team 1").put()
    Match(
        id=f"{event_key}_qm1",
        event=event.key,
        year=event.year,
        comp_level="qm",
        set_number=1,
        match_number=1,
        team_key_names=["frc1"],
        alliances_json=json.dumps(
            {
                "red": {"teams": ["frc1"], "surrogates": [], "dqs": [], "score": -1},
                "blue": {"teams": [], "surrogates": [], "dqs": [], "score": -1},
            }
        ),
    ).put()
    EventTeam(
        id=f"{event_key}_frc1",
        event=event.key,
        team=none_throws(Team.get_by_id("frc1")).key,
        year=event.year,
    ).put()

    response = web_client.post(
        f"/mod/offseason/{event_key}/delete",
        data={"csrf_token": "ignore-me"},
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == "/mod/offseasons"
    assert parse_qs(parsed.query)["status"] == ["deleted"]

    assert Event.get_by_id(event_key) is None
    assert Match.get_by_id(f"{event_key}_qm1") is None
    assert EventTeam.get_by_id(f"{event_key}_frc1") is None


def test_offseason_delete_not_allowed_after_start(
    login_user_with_offseason_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}pastoff"

    response = web_client.post(
        f"/mod/offseason/{event_key}/delete",
        data={"csrf_token": "ignore-me"},
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == "/mod/offseasons"
    assert parse_qs(parsed.query)["status"] == ["delete_not_allowed"]
    assert Event.get_by_id(event_key) is not None


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------


def test_parse_webcast_type_or_400_rejects_empty_and_unknown() -> None:
    from backend.web.handlers.webcast_mod import _parse_webcast_type_or_400

    with pytest.raises(ValueError, match="invalid_webcast_type"):
        _parse_webcast_type_or_400(None)
    with pytest.raises(ValueError, match="invalid_webcast_type"):
        _parse_webcast_type_or_400("")
    with pytest.raises(ValueError, match="invalid_webcast_type"):
        _parse_webcast_type_or_400("not-a-real-type")

    assert _parse_webcast_type_or_400("twitch") == WebcastType.TWITCH


def test_parse_webcast_index_or_400_rejects_empty_and_non_numeric() -> None:
    from backend.web.handlers.webcast_mod import _parse_webcast_index_or_400

    with pytest.raises(ValueError, match="invalid_webcast_index"):
        _parse_webcast_index_or_400(None)
    with pytest.raises(ValueError, match="invalid_webcast_index"):
        _parse_webcast_index_or_400("")
    with pytest.raises(ValueError, match="invalid_webcast_index"):
        _parse_webcast_index_or_400("one")

    # Form indexes are 1-based; the helper converts to a 0-based list index
    assert _parse_webcast_index_or_400("1") == 0
    assert _parse_webcast_index_or_400("3") == 2


def test_is_date_within_event_range() -> None:
    from backend.web.handlers.webcast_mod import _is_date_within_event_range

    event = Event(
        id="2026casj",
        year=2026,
        event_short="casj",
        event_type_enum=EventType.REGIONAL,
        start_date=datetime(2026, 3, 5),
        end_date=datetime(2026, 3, 7),
    )

    assert _is_date_within_event_range(event, "2026-03-05") is True
    assert _is_date_within_event_range(event, "2026-03-07") is True
    assert _is_date_within_event_range(event, "2026-03-08") is False
    assert _is_date_within_event_range(event, "not-a-date") is False

    undated_event = Event(
        id="2026nodate",
        year=2026,
        event_short="nodate",
        event_type_enum=EventType.REGIONAL,
    )
    assert _is_date_within_event_range(undated_event, "2026-03-05") is False


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("", None),
        ("   ", None),
        ("ohnew", "OHNEW"),
        ("  OhNeW  ", "OHNEW"),
        ("bad code", None),
        ("https://frc-events.firstinspires.org/2026/OHNEW", "OHNEW"),
        ("https://www.frc-events.firstinspires.org/2026/ohnew/qualifications", "OHNEW"),
        # Wrong host
        ("https://example.com/2026/OHNEW", None),
        # Not enough path segments
        ("https://frc-events.firstinspires.org/2026", None),
        # Year in URL doesn't match the event's year
        ("https://frc-events.firstinspires.org/2025/OHNEW", None),
    ],
)
def test_parse_first_code(raw: str, expected: Optional[str]) -> None:
    from backend.web.handlers.webcast_mod import _parse_first_code

    assert _parse_first_code(raw, 2026) == expected


def test_redirect_offseason_list_without_status() -> None:
    from backend.web.handlers.webcast_mod import _redirect_offseason_list
    from backend.web.main import app

    with app.test_request_context("/"):
        response = _redirect_offseason_list()

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == "/mod/offseasons"
    assert parsed.query == ""


# ---------------------------------------------------------------------------
# 404s for unknown events
# ---------------------------------------------------------------------------


def test_webcast_detail_unknown_event_404(login_admin, web_client: Client) -> None:
    response = web_client.get("/mod/webcast/2026doesnotexist")
    assert response.status_code == 404


def test_webcast_add_unknown_event_404(
    login_user_with_permission, web_client: Client
) -> None:
    response = web_client.post(
        "/mod/webcast/2026doesnotexist/add",
        data={"webcast_url": "https://www.twitch.tv/frc0"},
    )
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# Adding webcasts by channel (no URL)
# ---------------------------------------------------------------------------


def test_add_webcast_by_channel_with_file_and_date(
    login_user_with_permission, web_client: Client, taskqueue_stub
) -> None:
    event_key = f"{datetime.now().year}casj"
    response = web_client.post(
        f"/mod/webcast/{event_key}/add",
        data={
            "webcast_type": "livestream",
            "webcast_channel": "chan123",
            "webcast_file": "file456",
            "webcast_date": "2026-03-28",
        },
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == f"/mod/webcast/{event_key}"
    assert parsed.fragment == "webcasts"
    assert "status" not in parse_qs(parsed.query)

    event = none_throws(Event.get_by_id(event_key))
    assert (
        Webcast(
            type=WebcastType.LIVESTREAM,
            channel="chan123",
            file="file456",
            date="2026-03-28",
        )
        in event.webcast
    )


def test_add_webcast_by_channel_missing_channel(
    login_user_with_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}casj"
    response = web_client.post(
        f"/mod/webcast/{event_key}/add",
        data={"webcast_type": "twitch"},
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == f"/mod/webcast/{event_key}"
    assert parsed.fragment == "add-webcast"
    assert parse_qs(parsed.query)["status"] == ["missing_webcast_channel"]


def test_add_webcast_by_channel_invalid_type(
    login_user_with_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}casj"
    response = web_client.post(
        f"/mod/webcast/{event_key}/add",
        data={"webcast_type": "bogus", "webcast_channel": "chan"},
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parse_qs(parsed.query)["status"] == ["invalid_webcast_type"]

    # Nothing was added
    event = none_throws(Event.get_by_id(event_key))
    assert len(event.webcast) == 2


@mock.patch(
    "backend.web.handlers.webcast_mod.YouTubeVideoHelper.get_scheduled_start_times"
)
def test_add_youtube_webcast_by_channel_form_date_overrides_scheduled_date(
    mock_get_scheduled_start_times,
    login_user_with_permission,
    web_client: Client,
    taskqueue_stub,
) -> None:
    event_key = f"{datetime.now().year}casj"
    mock_get_scheduled_start_times.return_value.get_result.return_value = {
        "vid999": "2026-01-01"
    }

    response = web_client.post(
        f"/mod/webcast/{event_key}/add",
        data={
            "webcast_type": "youtube",
            "webcast_channel": "vid999",
            "webcast_date": "2026-03-28",
        },
    )

    assert response.status_code == 302
    mock_get_scheduled_start_times.assert_called_once_with(["vid999"])
    event = none_throws(Event.get_by_id(event_key))
    assert Webcast(type=WebcastType.YOUTUBE, channel="vid999", date="2026-03-28") in (
        event.webcast
    )


# ---------------------------------------------------------------------------
# Removing webcasts
# ---------------------------------------------------------------------------


def test_remove_webcast_invalid_type_redirects_with_status(
    login_user_with_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}casj"
    response = web_client.post(
        f"/mod/webcast/{event_key}/remove",
        data={"index": "1", "type": "bogus", "channel": "frc0"},
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.fragment == "webcasts"
    assert parse_qs(parsed.query)["status"] == ["invalid_webcast_type"]


def test_remove_webcast_mismatch_redirects_with_status(
    login_user_with_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}casj"
    # Index 2 is the twitch webcast, but we claim it's a youtube one
    response = web_client.post(
        f"/mod/webcast/{event_key}/remove",
        data={"index": "2", "type": "youtube", "channel": "frc0"},
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parse_qs(parsed.query)["status"] == ["webcast_remove_mismatch"]

    event = none_throws(Event.get_by_id(event_key))
    assert len(event.webcast) == 2


# ---------------------------------------------------------------------------
# Updating a single webcast date
# ---------------------------------------------------------------------------


def _update_date(
    web_client: Client, event_key: str, **overrides: str
) -> tuple[int, dict[str, list[str]], str]:
    data = {
        "index": "1",
        "type": "youtube",
        "channel": "abc123",
        "file": "",
        "date": datetime.now().strftime("%Y-%m-%d"),
    }
    data.update(overrides)
    response = web_client.post(f"/mod/webcast/{event_key}/update_date", data=data)
    parsed = urlparse(response.headers.get("Location", ""))
    return response.status_code, parse_qs(parsed.query), parsed.fragment


def test_update_webcast_date_missing_channel(
    login_user_with_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}casj"
    status_code, query, _ = _update_date(web_client, event_key, channel="")
    assert status_code == 302
    assert query["status"] == ["missing_webcast_channel"]


def test_update_webcast_date_invalid_index(
    login_user_with_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}casj"
    status_code, query, _ = _update_date(web_client, event_key, index="zero")
    assert status_code == 302
    assert query["status"] == ["invalid_webcast_index"]


def test_update_webcast_date_missing_date(
    login_user_with_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}casj"
    status_code, query, _ = _update_date(web_client, event_key, date="")
    assert status_code == 302
    assert query["status"] == ["missing_webcast_date"]


def test_update_webcast_date_index_out_of_range(
    login_user_with_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}casj"
    status_code, query, _ = _update_date(web_client, event_key, index="3")
    assert status_code == 302
    assert query["status"] == ["invalid_webcast_index"]


def test_update_webcast_date_event_without_webcasts(
    login_user_with_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}cada"
    status_code, query, _ = _update_date(web_client, event_key)
    assert status_code == 302
    assert query["status"] == ["invalid_webcast_index"]


def test_update_webcast_date_type_mismatch(
    login_user_with_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}casj"
    status_code, query, _ = _update_date(web_client, event_key, type="twitch")
    assert status_code == 302
    assert query["status"] == ["webcast_update_mismatch"]


def test_update_webcast_date_file_mismatch(
    login_user_with_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}casj"
    status_code, query, _ = _update_date(web_client, event_key, file="other")
    assert status_code == 302
    assert query["status"] == ["webcast_update_mismatch"]


def test_update_webcast_date_changes_date(
    login_user_with_permission, web_client: Client, taskqueue_stub
) -> None:
    event_key = f"{datetime.now().year}casj"
    # The active event runs from yesterday to tomorrow; move the date to tomorrow
    new_date = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    status_code, query, fragment = _update_date(web_client, event_key, date=new_date)

    assert status_code == 302
    assert "status" not in query
    assert fragment == "webcasts"

    event = none_throws(Event.get_by_id(event_key))
    youtube_webcasts = [w for w in event.webcast if w["type"] == "youtube"]
    assert len(youtube_webcasts) == 1
    assert youtube_webcasts[0]["date"] == new_date


# ---------------------------------------------------------------------------
# Updating all webcast dates from YouTube
# ---------------------------------------------------------------------------


def test_update_all_webcast_dates_no_webcasts(
    login_user_with_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}cada"
    response = web_client.post(f"/mod/webcast/{event_key}/update_all_dates")

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parse_qs(parsed.query)["status"] == ["no_webcasts"]


def test_update_all_webcast_dates_no_youtube_webcasts(
    login_user_with_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}nyny"
    response = web_client.post(f"/mod/webcast/{event_key}/update_all_dates")

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parse_qs(parsed.query)["status"] == ["no_youtube_webcasts"]


@mock.patch(
    "backend.web.handlers.webcast_mod.YouTubeVideoHelper.get_scheduled_start_times"
)
def test_update_all_webcast_dates_writes_changed_dates(
    mock_get_scheduled_start_times,
    login_user_with_permission,
    web_client: Client,
    taskqueue_stub,
) -> None:
    event_key = f"{datetime.now().year}casj"
    now = datetime.now()
    tomorrow = (now + timedelta(days=1)).strftime("%Y-%m-%d")
    far_future = (now + timedelta(days=30)).strftime("%Y-%m-%d")

    # Add more YouTube webcasts: one with no channel (skipped), one with no
    # scheduled date (skipped), one whose date is outside the event (skipped)
    event = none_throws(Event.get_by_id(event_key))
    webcasts = event.webcast
    webcasts.append(Webcast(type=WebcastType.YOUTUBE, channel=""))
    webcasts.append(Webcast(type=WebcastType.YOUTUBE, channel="nodate"))
    webcasts.append(Webcast(type=WebcastType.YOUTUBE, channel="outofrange"))
    event.webcast_json = json.dumps(webcasts)
    event.put()

    mock_get_scheduled_start_times.return_value.get_result.return_value = {
        "abc123": tomorrow,
        "outofrange": far_future,
    }

    response = web_client.post(f"/mod/webcast/{event_key}/update_all_dates")

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert "status" not in parse_qs(parsed.query)
    mock_get_scheduled_start_times.assert_called_once()
    assert sorted(mock_get_scheduled_start_times.call_args[0][0]) == [
        "abc123",
        "nodate",
        "outofrange",
    ]

    event = none_throws(Event.get_by_id(event_key))
    by_channel = {w["channel"]: w for w in event.webcast}
    assert by_channel["abc123"]["date"] == tomorrow
    assert "date" not in by_channel["nodate"]
    assert "date" not in by_channel["outofrange"]
    assert "date" not in by_channel["frc0"]


# ---------------------------------------------------------------------------
# Offseason link / unlink / delete validation branches
# ---------------------------------------------------------------------------


@pytest.fixture
def malformed_offseason_event(ndb_stub) -> str:
    # An event whose key doesn't pass Event.validate_key_name (uppercase
    # letters are never valid) but which nonetheless exists in the datastore.
    now = datetime.now()
    event_key = f"{now.year}BADKEY"
    Event(
        id=event_key,
        name="Malformed Key Offseason",
        event_short="BADKEY",
        year=now.year,
        start_date=now + timedelta(days=10),
        end_date=now + timedelta(days=11),
        event_type_enum=EventType.OFFSEASON,
        official=False,
    ).put()
    return event_key


def test_offseason_link_invalid_event_key(
    malformed_offseason_event: str,
    login_user_with_offseason_permission,
    web_client: Client,
) -> None:
    response = web_client.post(
        f"/mod/offseason/{malformed_offseason_event}/link",
        data={"first_code": "BADKEY"},
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parsed.path == "/mod/offseasons"
    assert parse_qs(parsed.query)["status"] == ["invalid_event_key"]


def test_offseason_link_non_offseason_event(
    login_user_with_offseason_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}casj"  # a regional
    response = web_client.post(
        f"/mod/offseason/{event_key}/link", data={"first_code": "CASJ"}
    )

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parse_qs(parsed.query)["status"] == ["invalid_event_type"]
    assert none_throws(Event.get_by_id(event_key)).first_code is None


def test_offseason_link_unknown_event_404(
    login_user_with_offseason_permission, web_client: Client
) -> None:
    response = web_client.post(
        f"/mod/offseason/{datetime.now().year}nope/link", data={"first_code": "NOPE"}
    )
    assert response.status_code == 404


def test_offseason_unlink_invalid_event_key(
    malformed_offseason_event: str,
    login_user_with_offseason_permission,
    web_client: Client,
) -> None:
    response = web_client.post(f"/mod/offseason/{malformed_offseason_event}/unlink")

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parse_qs(parsed.query)["status"] == ["invalid_event_key"]


def test_offseason_unlink_non_offseason_event(
    login_user_with_offseason_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}casj"  # a regional
    response = web_client.post(f"/mod/offseason/{event_key}/unlink")

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parse_qs(parsed.query)["status"] == ["invalid_event_type"]
    assert none_throws(Event.get_by_id(event_key)).official is True


def test_offseason_delete_non_offseason_event(
    login_user_with_offseason_permission, web_client: Client
) -> None:
    event_key = f"{datetime.now().year}casj"  # a regional
    response = web_client.post(f"/mod/offseason/{event_key}/delete")

    assert response.status_code == 302
    parsed = urlparse(response.headers["Location"])
    assert parse_qs(parsed.query)["status"] == ["invalid_event_type"]
    assert Event.get_by_id(event_key) is not None
