import json
import re
from datetime import datetime, timedelta
from typing import Any, Dict, Generator, List, NamedTuple, Optional, Tuple

import bs4
from google.appengine.ext import ndb
from pyre_extensions import none_throws

from backend.common.consts.event_type import EventType
from backend.common.models.district import District
from backend.common.models.district_team import DistrictTeam
from backend.common.models.event import Event
from backend.common.models.event_team import EventTeam
from backend.common.models.keys import DistrictKey, EventKey, TeamNumber
from backend.common.models.team import Team
from backend.common.models.webcast import WebcastChannel


class TeamCurrentEvent(NamedTuple):
    event_key: Optional[str]
    webcast: Optional[Tuple[str, str]]  # (link, text)
    currently_competing: Optional[str]
    upcoming_matches: Optional[bool]


class TeamInfo(NamedTuple):
    header: str
    location: Optional[str]
    full_name: Optional[str]
    rookie_year: Optional[str]
    last_competed: Optional[str]
    website: Optional[str]
    home_cmp: Optional[str]
    hof: Optional[str]
    district: Optional[str]
    district_link: Optional[str]
    social_media: Optional[List[Tuple[str, str]]]  # tuple of (slug_name, foreign_key)
    preferred_medias: Optional[
        List[Tuple[str, str]]
    ]  # tuple of (slug_name, foreign_key)
    current_event: Optional[TeamCurrentEvent]


class TeamEventParticipation(NamedTuple):
    event_name: str


class TeamEventHistory(NamedTuple):
    year: int
    event: str
    awards: List[str]


class TeamHOFInfo(NamedTuple):
    team_number: int
    year: int
    event: str


class ParsedTeam(NamedTuple):
    team_number: TeamNumber
    team_number_link: Optional[str]
    team_name: str
    team_name_link: Optional[str]
    team_location: str


@ndb.synctasklet
def preseed_team(team_number: TeamNumber) -> Generator:
    yield Team(
        id=f"frc{team_number}",
        team_number=team_number,
        nickname=f"The {team_number} Team",
        name="The Blue Alliance / Some High School",
        city="New York",
        state_prov="NY",
        country="USA",
        website="https://www.thebluealliance.com",
        rookie_year=2008,
    ).put_async()


@ndb.synctasklet
def preseed_event(event_key: EventKey) -> Generator:
    year = int(event_key[:4])
    yield Event(
        id=event_key,
        event_short=event_key[4:],
        year=year,
        name="Test Event",
        event_type_enum=EventType.OFFSEASON,
        start_date=datetime(year, 3, 1),
        end_date=datetime(year, 3, 5),
        webcast_json=json.dumps(
            [
                {"type": "twitch", "channel": "robosportsnetwork"},
                {"type": "twitch", "channel": "firstinspires"},
            ]
        ),
    ).put_async()


@ndb.synctasklet
def preseed_district(
    district_key: DistrictKey, webcast_channels: Optional[List[WebcastChannel]] = None
) -> Generator:
    year = int(district_key[:4])
    district_kwargs: Dict[str, Any] = {
        "id": district_key,
        "year": year,
        "abbreviation": district_key[4:],
        "display_name": district_key[4:].upper(),
    }
    if webcast_channels is not None:
        district_kwargs["webcast_channels"] = webcast_channels
    yield District(**district_kwargs).put_async()

    yield ndb.put_multi_async(
        [
            Event(
                id=f"{year}event{i}",
                event_short=f"event{i}",
                year=year,
                name=f"Event {i}",
                district_key=ndb.Key(District, district_key),
                event_type_enum=EventType.DISTRICT,
                official=True,
                start_date=datetime(year, 3, 1) + timedelta(days=7 * i),
                end_date=datetime(year, 3, 3) + timedelta(days=7 * i),
            )
            for i in range(1, 6)
        ]
    )
    yield ndb.put_multi_async(
        [
            Team(
                id=f"frc{i}",
                team_number=i,
                nickname=f"The {i} Team",
                city=f"City {i}",
            )
            for i in range(1, 6)
        ]
    )
    yield ndb.put_multi_async(
        [
            DistrictTeam(
                id=f"{district_key}_frc{i}",
                year=year,
                district_key=ndb.Key(District, district_key),
                team=ndb.Key(Team, f"frc{i}"),
            )
            for i in range(1, 6)
        ]
    )


@ndb.synctasklet
def preseed_regional(event_key: EventKey) -> Generator:
    year = int(event_key[:4])
    yield ndb.put_multi_async(
        [
            Event(
                id=f"{event_key}{i}",
                event_short=f"{event_key[4:]}{i}",
                year=year,
                name=f"Event {i}",
                district_key=None,
                event_type_enum=EventType.REGIONAL,
                official=True,
                start_date=datetime(year, 3, 1) + timedelta(days=7 * i),
                end_date=datetime(year, 3, 3) + timedelta(days=7 * i),
            )
            for i in range(1, 6)
        ]
    )
    yield ndb.put_multi_async(
        [
            Team(
                id=f"frc{i}",
                team_number=i,
                nickname=f"The {i} Team",
                city=f"City {i}",
            )
            for i in range(1, 6)
        ]
    )


@ndb.synctasklet
def preseed_event_for_team(team_number: TeamNumber, event_key: EventKey) -> Generator:
    yield Event(
        id=event_key,
        event_short=event_key[4:],
        year=int(event_key[:4]),
        name="Test Event",
        event_type_enum=EventType.REGIONAL,
        start_date=datetime(2020, 3, 1),
        end_date=datetime(2020, 3, 5),
        webcast_json=json.dumps(
            [
                {"type": "twitch", "channel": "robosportsnetwork"},
                {"type": "twitch", "channel": "firstinspires"},
            ]
        ),
    ).put_async()
    yield EventTeam(
        id=f"{event_key}_frc{team_number}",
        event=ndb.Key(Event, event_key),
        team=ndb.Key(Team, f"frc{team_number}"),
        year=int(event_key[:4]),
    ).put_async()


def _strip_string(tag: Optional[bs4.element.Tag]) -> Optional[str]:
    return none_throws(tag.string).strip() if tag else None


def _optional_str(value: object) -> Optional[str]:
    return None if value is None else str(value)


def get_team_info(resp_data: bytes) -> TeamInfo:
    soup = bs4.BeautifulSoup(resp_data, "html.parser")
    header = soup.find(id="team-title")
    location = soup.find(id="team-location")
    full_name = soup.find(id="team-name")
    rookie_year = soup.find(id="team-rookie-year")
    last_competed = soup.find(id="team-last-competed")
    website = soup.find(id="team-website")
    home_cmp = soup.find(id="team-home-cmp")
    hof = soup.find(id="team-hof")
    district = soup.find(id="team-district")
    if district is not None and district.name != "a":
        district = district.find("a")
    social_media_soup = soup.find(id="team-social-media")
    social_media = (
        [
            (str(m["data-media-type"]), "".join(m.stripped_strings))
            for m in social_media_soup.select("[data-media-type]")
        ]
        if social_media_soup
        else None
    )
    preferred_carousel = soup.find(id=re.compile(r"team-carousel-frc\d+"))
    preferred_medias = (
        [
            (str(m["data-media-type"]), str(m["data-foreign-key"]))
            for m in preferred_carousel.select("[data-media-type]")
        ]
        if preferred_carousel
        else None
    )

    current_event = None
    current_soup = soup.find(id="current-event")
    if current_soup:
        current_webcast = current_soup.find(id="current-event-webcast")
        currently_competing = current_soup.find(class_="panel-title")
        upcoming_matches = current_soup.find(class_="panel-body")
        upcoming_match_table = (
            upcoming_matches.find(class_="match-table") if upcoming_matches else None
        )
        current_event = TeamCurrentEvent(
            event_key=str(current_soup["data-event-key"]),
            webcast=(
                (
                    str(current_webcast["href"]),
                    "".join(current_webcast.stripped_strings),
                )
                if current_webcast
                else None
            ),
            currently_competing=(
                "".join(currently_competing.stripped_strings)
                if currently_competing
                else None
            ),
            upcoming_matches=upcoming_match_table is not None,
        )

    return TeamInfo(
        header="".join(none_throws(header).stripped_strings),
        location=_strip_string(location),
        full_name=_strip_string(full_name),
        rookie_year=_strip_string(rookie_year),
        last_competed=_strip_string(last_competed),
        website=_strip_string(website),
        home_cmp=_strip_string(home_cmp),
        hof=_strip_string(hof),
        district=_strip_string(district),
        district_link=str(district["href"]) if district else None,
        social_media=social_media or None,
        preferred_medias=preferred_medias or None,
        current_event=current_event,
    )


def get_team_history(resp_data: bytes) -> Optional[List[TeamEventHistory]]:
    soup = bs4.BeautifulSoup(resp_data, "html.parser")
    history_table = soup.find(id="competition-list-table")
    if not history_table:
        return None

    events = none_throws(history_table.find("tbody")).find_all("tr")
    return [
        TeamEventHistory(
            year=int(none_throws(e.find_all("td")[0].string)),
            event="".join(e.find_all("td")[1].stripped_strings),
            awards=list(e.find_all("td")[2].stripped_strings),
        )
        for e in events
    ]


def get_page_title(resp_data: bytes) -> str:
    soup = bs4.BeautifulSoup(resp_data, "html.parser")
    return none_throws(_strip_string(soup.find("title")))


def get_years_participated_dropdown(resp_data: bytes) -> List[str]:
    soup = bs4.BeautifulSoup(resp_data, "html.parser")
    dropdown = none_throws(soup.find("ul", id="team-year-dropdown"))
    return [
        none_throws(_strip_string(li))
        for li in dropdown.find_all("li", recursive=False)
    ]


def get_team_event_participation(
    resp_data: bytes, event_key: EventKey
) -> TeamEventParticipation:
    soup = bs4.BeautifulSoup(resp_data, "html.parser")
    event = none_throws(soup.find(id=event_key))
    return TeamEventParticipation(
        event_name=none_throws(_strip_string(event.find("h3"))),
    )


def assert_alert(div: bs4.element.Tag, title: str, message: str, success: bool) -> None:
    # Ensure our status alert contains 1) a close button, 2) a h4, 3) a status message
    close_button = div.find(
        "button", attrs={"type": "button", "class": "close", "data-dismiss": "alert"}
    )
    assert close_button
    assert close_button.text.encode("utf-8") == b"\xc3\x97"
    assert ("alert-success" if success else "alert-danger") in div.attrs["class"]
    alert_title = div.find("h4")
    assert alert_title
    assert alert_title.text == title
    alert_message = div.find("p")
    assert alert_message
    assert alert_message.text == message


def find_teams_tables(resp_data: bytes) -> List[bs4.element.Tag]:
    soup = bs4.BeautifulSoup(resp_data, "html.parser")
    return soup.find_all(id=re.compile(r"^teams_[ab]$"))


def get_teams_from_table(table: bs4.element.Tag) -> List[ParsedTeam]:
    team_rows = none_throws(table.find("tbody")).find_all("tr")
    parsed_teams = []
    for t in team_rows:
        team_number = none_throws(t.find(id=re.compile(r"^team-\d+-number")))
        team_name = none_throws(t.find(id=re.compile(r"^team-\d+-name")))
        team_location = none_throws(t.find(id=re.compile(r"^team-\d+-location")))
        parsed_teams.append(
            ParsedTeam(
                team_number=int(none_throws(team_number.string)),
                team_number_link=_optional_str(team_number.get("href")),
                team_name=none_throws(team_name.string),
                team_name_link=_optional_str(team_name.get("href")),
                team_location=none_throws(team_location.string),
            )
        )
    return parsed_teams


def get_all_teams(resp_data: bytes) -> List[ParsedTeam]:
    tables = find_teams_tables(resp_data)
    if len(tables) == 0:
        return []
    assert len(tables) == 2
    return get_teams_from_table(tables[0]) + get_teams_from_table(tables[1])


def get_HOF_awards(resp_data: bytes) -> Optional[List[TeamHOFInfo]]:
    soup = bs4.BeautifulSoup(resp_data, "html.parser")
    banners = soup.find_all("div", class_="panel-default")

    return [
        TeamHOFInfo(
            team_number=int(
                none_throws(
                    re.match(r"\/team\/(\d+)", str(none_throws(b.find("a"))["href"]))
                )[1]
            ),
            year=int(none_throws(re.match(r"(\d+)", _award_event(b)))[1]),
            event=_award_event(b),
        )
        for b in banners
    ]


def _award_event(banner: bs4.element.Tag) -> str:
    award_event = none_throws(banner.find("div", class_="award-event"))
    return none_throws(none_throws(award_event.find("span")).string)
