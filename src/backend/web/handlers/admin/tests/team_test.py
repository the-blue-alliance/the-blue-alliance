import json
from collections.abc import Callable
from unittest.mock import patch

import bs4
import pytest
from google.appengine.ext import ndb
from werkzeug.test import Client

from backend.common.consts.award_type import AwardType
from backend.common.consts.event_type import EventType
from backend.common.consts.media_type import MediaType
from backend.common.consts.model_type import ModelType
from backend.common.models.account import Account
from backend.common.models.award import Award
from backend.common.models.district import District
from backend.common.models.district_team import DistrictTeam
from backend.common.models.event import Event
from backend.common.models.event_team import EventTeam
from backend.common.models.favorite import Favorite
from backend.common.models.media import Media
from backend.common.models.regional_pool_team import RegionalPoolTeam
from backend.common.models.robot import Robot
from backend.common.models.subscription import Subscription
from backend.common.models.team import Team
from backend.common.models.team_admin_access import TeamAdminAccess
from backend.common.sitevars.website_blocklist import WebsiteBlocklist
from backend.web.handlers.tests import helpers


def test_team_detail_has_audit_logs_link(web_client: Client, login_gae_admin) -> None:
    helpers.preseed_team(1124)

    resp = web_client.get("/admin/team/1124")
    assert resp.status_code == 200

    soup = bs4.BeautifulSoup(resp.data, "html.parser")
    audit_logs_link = soup.find("a", href="/admin/audit_logs?key=Team:frc1124")
    assert audit_logs_link is not None


# ---------------------------------------------------------------------------
# /admin/teams[/<page_num>]
# ---------------------------------------------------------------------------


def test_team_list_first_page(web_client: Client, login_gae_admin) -> None:
    helpers.preseed_team(254)
    helpers.preseed_team(1124)
    helpers.preseed_team(10123)

    resp = web_client.get("/admin/teams")
    assert resp.status_code == 200
    content = resp.data.decode("utf-8")
    assert "/admin/team/254" in content
    assert "/admin/team/1124" not in content
    assert "/admin/team/10123" not in content


def test_team_list_middle_page(web_client: Client, login_gae_admin) -> None:
    helpers.preseed_team(254)
    helpers.preseed_team(1124)
    helpers.preseed_team(10123)

    resp = web_client.get("/admin/teams/1")
    assert resp.status_code == 200
    content = resp.data.decode("utf-8")
    assert "/admin/team/254" not in content
    assert "/admin/team/1124" in content
    assert "/admin/team/10123" not in content


def test_team_list_last_page_shows_everything_above_max(
    web_client: Client, login_gae_admin
) -> None:
    helpers.preseed_team(254)
    helpers.preseed_team(10123)
    helpers.preseed_team(25000)

    resp = web_client.get("/admin/teams/10")
    assert resp.status_code == 200
    content = resp.data.decode("utf-8")
    assert "/admin/team/254" not in content
    assert "/admin/team/10123" in content
    assert "/admin/team/25000" in content


# ---------------------------------------------------------------------------
# /admin/team/<team_number>
# ---------------------------------------------------------------------------


def test_team_detail_not_found(web_client: Client, login_gae_admin) -> None:
    resp = web_client.get("/admin/team/1124")
    assert resp.status_code == 404


def test_team_detail_with_related_models(web_client: Client, login_gae_admin) -> None:
    helpers.preseed_team(1124)
    team_key = ndb.Key(Team, "frc1124")

    EventTeam(
        id="2019nyny_frc1124",
        event=ndb.Key(Event, "2019nyny"),
        team=team_key,
        year=2019,
    ).put()
    Media(
        id="youtube_abc",
        media_type_enum=MediaType.YOUTUBE_VIDEO,
        foreign_key="abc",
        year=2019,
        references=[team_key],
    ).put()
    Media(
        id="cdphotothread_123",
        media_type_enum=MediaType.CD_PHOTO_THREAD,
        foreign_key="123",
        details_json=json.dumps({"image_partial": "abc_l.jpg"}),
        year=2018,
        references=[team_key],
    ).put()
    Media(
        id="github-profile_frc1124",
        media_type_enum=MediaType.GITHUB_PROFILE,
        foreign_key="frc1124",
        references=[team_key],
    ).put()
    Robot(id="frc1124_2019", team=team_key, year=2019, robot_name="Robo").put()
    DistrictTeam(
        id="2019ne_frc1124",
        team=team_key,
        year=2019,
        district_key=ndb.Key(District, "2019ne"),
    ).put()
    RegionalPoolTeam(id="2025_frc1124", team=team_key, year=2025).put()

    resp = web_client.get("/admin/team/1124")
    assert resp.status_code == 200
    content = resp.data.decode("utf-8")
    assert "Robo" in content
    assert "2019ne" in content
    assert "github" in content.lower()


# ---------------------------------------------------------------------------
# /admin/team/set_robot_name
# ---------------------------------------------------------------------------


def test_team_robot_name_update_team_not_found(
    web_client: Client, login_gae_admin
) -> None:
    resp = web_client.post(
        "/admin/team/set_robot_name",
        data={"team_key": "frc1124", "robot_year": "2019", "robot_name": "Robo"},
    )
    assert resp.status_code == 404


def test_team_robot_name_update_missing_name(
    web_client: Client, login_gae_admin
) -> None:
    helpers.preseed_team(1124)
    resp = web_client.post(
        "/admin/team/set_robot_name",
        data={"team_key": "frc1124", "robot_year": "2019", "robot_name": ""},
    )
    assert resp.status_code == 400
    assert Robot.get_by_id("frc1124_2019") is None


def test_team_robot_name_update_zero_year(web_client: Client, login_gae_admin) -> None:
    helpers.preseed_team(1124)
    resp = web_client.post(
        "/admin/team/set_robot_name",
        data={"team_key": "frc1124", "robot_year": "0", "robot_name": "Robo"},
    )
    assert resp.status_code == 400


def test_team_robot_name_update(
    web_client: Client, login_gae_admin, taskqueue_stub
) -> None:
    helpers.preseed_team(1124)
    resp = web_client.post(
        "/admin/team/set_robot_name",
        data={"team_key": "frc1124", "robot_year": "2019", "robot_name": "  Robo  "},
    )
    assert resp.status_code == 302
    assert resp.headers["Location"] == "/admin/team/1124"

    robot = Robot.get_by_id("frc1124_2019")
    assert robot is not None
    assert robot.team == ndb.Key(Team, "frc1124")
    assert robot.year == 2019
    assert robot.robot_name == "Robo"


# ---------------------------------------------------------------------------
# /admin/team/website
# ---------------------------------------------------------------------------


def test_team_website_update_team_not_found(
    web_client: Client, login_gae_admin
) -> None:
    resp = web_client.post(
        "/admin/team/website",
        data={"team_key": "frc1124", "website": "https://example.com"},
    )
    assert resp.status_code == 404


def test_team_website_update_clears_website(
    web_client: Client, login_gae_admin, taskqueue_stub
) -> None:
    helpers.preseed_team(1124)
    resp = web_client.post(
        "/admin/team/website",
        data={"team_key": "frc1124", "website": ""},
    )
    assert resp.status_code == 302
    assert resp.headers["Location"] == "/admin/team/1124"

    team = Team.get_by_id("frc1124")
    assert team is not None
    assert team.website == ""


def test_team_website_update_sets_valid_url(
    web_client: Client, login_gae_admin, taskqueue_stub
) -> None:
    helpers.preseed_team(1124)
    resp = web_client.post(
        "/admin/team/website",
        data={"team_key": "frc1124", "website": "https://example.com/team"},
    )
    assert resp.status_code == 302

    team = Team.get_by_id("frc1124")
    assert team is not None
    assert team.website == "https://example.com/team"


def test_team_website_update_ignores_invalid_url(
    web_client: Client, login_gae_admin, taskqueue_stub
) -> None:
    helpers.preseed_team(1124)
    resp = web_client.post(
        "/admin/team/website",
        data={"team_key": "frc1124", "website": "not a url"},
    )
    assert resp.status_code == 302

    team = Team.get_by_id("frc1124")
    assert team is not None
    assert team.website == "https://www.thebluealliance.com"


def test_team_website_update_ignores_blocklisted_url(
    web_client: Client, login_gae_admin, taskqueue_stub
) -> None:
    helpers.preseed_team(1124)
    WebsiteBlocklist.blacklist("https://spam.example.com")

    resp = web_client.post(
        "/admin/team/website",
        data={"team_key": "frc1124", "website": "https://spam.example.com"},
    )
    assert resp.status_code == 302

    team = Team.get_by_id("frc1124")
    assert team is not None
    assert team.website == "https://www.thebluealliance.com"


def test_team_detail_media_years_sorted_newest_first(
    web_client: Client, login_gae_admin
) -> None:
    """Admin team_detail lists media years newest first."""
    helpers.preseed_team(1124)
    team_key = ndb.Key(Team, "frc1124")
    # Keys chosen so the query returns the older year first.
    Media(
        id="cdphotothread_a",
        media_type_enum=MediaType.CD_PHOTO_THREAD,
        foreign_key="a",
        details_json=json.dumps({"image_partial": "a_l.jpg"}),
        year=2018,
        references=[team_key],
    ).put()
    Media(
        id="youtube_b",
        media_type_enum=MediaType.YOUTUBE_VIDEO,
        foreign_key="b",
        year=2019,
        references=[team_key],
    ).put()

    with patch(
        "backend.web.handlers.admin.team.render_template", return_value="ok"
    ) as mock_render:
        resp = web_client.get("/admin/team/1124")

    assert resp.status_code == 200
    template_values = mock_render.call_args[0][1]
    assert template_values["team_media_years"] == [2019, 2018]


# ---------------------------------------------------------------------------
# /admin/team/<team_number>/delete
# ---------------------------------------------------------------------------


def _store_event_team(event_key: str, team_number: int) -> None:
    EventTeam(
        id=f"{event_key}_frc{team_number}",
        event=ndb.Key(Event, event_key),
        team=ndb.Key(Team, f"frc{team_number}"),
        year=int(event_key[:4]),
    ).put()


def _make_event(event_key: str, event_type: EventType) -> Event:
    return Event(
        id=event_key,
        year=int(event_key[:4]),
        event_short=event_key[4:],
        event_type_enum=event_type,
        official=True,
    )


def test_team_detail_links_to_delete(web_client: Client, login_gae_admin) -> None:
    Team(id="frc9930", team_number=9930).put()
    resp = web_client.get("/admin/team/9930")
    soup = bs4.BeautifulSoup(resp.data, "html.parser")
    assert soup.find("a", href="/admin/team/9930/delete") is not None


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_team_delete_not_found(
    web_client: Client, login_gae_admin, method: str
) -> None:
    resp = web_client.open("/admin/team/9930/delete", method=method)
    assert resp.status_code == 404


def test_team_delete_requires_admin(web_client: Client) -> None:
    Team(id="frc9930", team_number=9930).put()
    resp = web_client.post("/admin/team/9930/delete")
    assert resp.status_code == 401
    assert Team.get_by_id("frc9930") is not None


def test_team_delete_get_previews_without_deleting(
    web_client: Client, login_gae_admin
) -> None:
    Team(id="frc9930", team_number=9930).put()
    _store_event_team("2021wils3", 9930)

    resp = web_client.get("/admin/team/9930/delete")
    assert resp.status_code == 200
    soup = bs4.BeautifulSoup(resp.data, "html.parser")
    assert soup.find("a", href="/admin/event/2021wils3") is not None
    form = soup.find("form", action="/admin/team/9930/delete")
    assert form is not None
    assert form.find("input", attrs={"name": "csrf_token"}) is not None

    assert Team.get_by_id("frc9930") is not None
    assert EventTeam.get_by_id("2021wils3_frc9930") is not None


# frc0 isn't a valid team key, but it was created and has to be deletable
@pytest.mark.parametrize("team_number", [0, 9930])
def test_team_delete_post_removes_team_and_event_teams(
    web_client: Client, login_gae_admin, taskqueue_stub, team_number: int
) -> None:
    Team(id=f"frc{team_number}", team_number=team_number, rookie_year=0).put()
    helpers.preseed_team(254)
    _store_event_team("2021wils3", team_number)
    _store_event_team("2021wils4", team_number)
    _store_event_team("2021wils3", 254)

    resp = web_client.post(f"/admin/team/{team_number}/delete")
    assert resp.status_code == 302
    assert resp.headers["Location"] == "/admin/teams"

    assert Team.get_by_id(f"frc{team_number}") is None
    assert Team.get_by_id("frc254") is not None
    assert taskqueue_stub.get_filtered_tasks(queue_names="cache-clearing")
    # Only the other team's link is left
    assert [et.key_name for et in EventTeam.query().fetch()] == ["2021wils3_frc254"]


@pytest.mark.parametrize(
    "team_fields",
    [
        {"name": "Sponsor / School"},
        {"nickname": "The Cheesy Poofs"},
        {"school_name": "Bellarmine College Prep"},
        {"city": "San Jose"},
        {"state_prov": "CA"},
        {"country": "USA"},
        {"postalcode": "95126"},
        {"home_cmp": "cmptx"},
        {"website": "https://www.team254.com"},
        {"motto": "Go Poofs"},
        {"rookie_year": 1999},
        {"first_tpid": 12345},
    ],
)
def test_team_delete_refuses_team_with_details(
    web_client: Client, login_gae_admin, team_fields: dict[str, str | int]
) -> None:
    Team(id="frc254", team_number=254, **team_fields).put()
    _store_event_team("2021casj", 254)
    _assert_team_delete_refused(web_client)


@pytest.mark.parametrize(
    "make_linked_model",
    [
        lambda: Robot(
            id="frc254_2020",
            team=ndb.Key(Team, "frc254"),
            year=2020,
            robot_name="Dreadnought",
        ),
        lambda: DistrictTeam(
            id="2020fim_frc254",
            team=ndb.Key(Team, "frc254"),
            district_key=ndb.Key(District, "2020fim"),
            year=2020,
        ),
        lambda: RegionalPoolTeam(
            id="2025_frc254", team=ndb.Key(Team, "frc254"), year=2025
        ),
        lambda: Award(
            id="2021casj_1",
            year=2021,
            award_type_enum=AwardType.WINNER,
            event_type_enum=EventType.REGIONAL,
            event=ndb.Key(Event, "2021casj"),
            name_str="Winner",
            team_list=[ndb.Key(Team, "frc254")],
        ),
        lambda: TeamAdminAccess(
            id="frc254_2021",
            team_number=254,
            year=2021,
            account=ndb.Key(Account, "moderator"),
        ),
        lambda: _make_event("2021casj", EventType.REGIONAL),
        lambda: Media(
            id="youtube_abc",
            foreign_key="abc",
            media_type_enum=MediaType.YOUTUBE_VIDEO,
            references=[ndb.Key(Team, "frc254")],
        ),
    ],
    ids=[
        "robot",
        "district",
        "regional_pool",
        "award",
        "redeemed_access",
        "official_event",
        "media",
    ],
)
def test_team_delete_refuses_team_with_linked_data(
    web_client: Client, login_gae_admin, make_linked_model: Callable[[], ndb.Model]
) -> None:
    Team(id="frc254", team_number=254).put()
    _store_event_team("2021casj", 254)
    make_linked_model().put()
    _assert_team_delete_refused(web_client)


def test_team_delete_allows_placeholder_team(
    web_client: Client, login_gae_admin, taskqueue_stub
) -> None:
    Team(id="frc9930", team_number=9930).put()
    # Linked offseason events are marked official too
    _make_event("2021wils3", EventType.OFFSEASON).put()
    _store_event_team("2021wils3", 9930)
    # Codes are generated for every number, so an unredeemed one means nothing
    TeamAdminAccess(id="frc9930_2021", team_number=9930, year=2021).put()

    resp = web_client.post("/admin/team/9930/delete")
    assert resp.status_code == 302
    assert Team.get_by_id("frc9930") is None


def test_team_delete_allows_team_zero_at_official_event(
    web_client: Client, login_gae_admin, taskqueue_stub
) -> None:
    Team(id="frc0", team_number=0).put()
    _make_event("2024mdsev", EventType.DISTRICT).put()
    _store_event_team("2024mdsev", 0)

    resp = web_client.post("/admin/team/0/delete")
    assert resp.status_code == 302
    assert Team.get_by_id("frc0") is None


def test_team_delete_allows_team_zero_with_awards(
    web_client: Client, login_gae_admin, taskqueue_stub
) -> None:
    Team(id="frc0", team_number=0).put()
    Award(
        id="2018ncgre_10",
        year=2018,
        award_type_enum=AwardType.ROOKIE_ALL_STAR,
        event_type_enum=EventType.DISTRICT,
        event=ndb.Key(Event, "2018ncgre"),
        name_str="Rookie All Star Award",
        team_list=[ndb.Key(Team, "frc0")],
    ).put()

    resp = web_client.post("/admin/team/0/delete")
    assert resp.status_code == 302
    assert Team.get_by_id("frc0") is None
    assert Award.get_by_id("2018ncgre_10") is not None


def test_team_delete_without_events(
    web_client: Client, login_gae_admin, taskqueue_stub
) -> None:
    Team(id="frc1074", team_number=1074).put()

    resp = web_client.get("/admin/team/1074/delete")
    assert b"remove the team from" not in resp.data

    resp = web_client.post("/admin/team/1074/delete")
    assert resp.status_code == 302
    assert Team.get_by_id("frc1074") is None


@pytest.mark.parametrize("model", [Favorite, Subscription])
def test_team_delete_removes_mytba_models(
    web_client: Client,
    login_gae_admin,
    taskqueue_stub,
    model: type[Favorite] | type[Subscription],
) -> None:
    Team(id="frc9930", team_number=9930).put()
    _store_event_team("2021wils3", 9930)
    for model_key, model_type in [
        ("frc9930", ModelType.TEAM),
        ("2021wils3_frc9930", ModelType.EVENT_TEAM),
        ("frc254", ModelType.TEAM),
    ]:
        model(
            parent=ndb.Key(Account, "user"),
            user_id="user",
            model_key=model_key,
            model_type=model_type,
        ).put()

    resp = web_client.get("/admin/team/9930/delete")
    assert b"will be removed: 2" in resp.data

    web_client.post("/admin/team/9930/delete")
    assert [m.model_key for m in model.query().fetch()] == ["frc254"]


def _assert_team_delete_refused(web_client: Client) -> None:
    resp = web_client.get("/admin/team/254/delete")
    assert resp.status_code == 200
    soup = bs4.BeautifulSoup(resp.data, "html.parser")
    assert soup.find("form", action="/admin/team/254/delete") is None

    resp = web_client.post("/admin/team/254/delete")
    assert resp.status_code == 400
    assert Team.get_by_id("frc254") is not None
    assert EventTeam.get_by_id("2021casj_frc254") is not None
