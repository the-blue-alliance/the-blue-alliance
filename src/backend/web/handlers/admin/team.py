from collections import defaultdict

from flask import abort, redirect, request, url_for
from google.appengine.ext import ndb
from werkzeug.wrappers import Response

from backend.common.consts.media_type import SOCIAL_TYPES
from backend.common.manipulators.event_team_manipulator import EventTeamManipulator
from backend.common.manipulators.robot_manipulator import RobotManipulator
from backend.common.manipulators.team_manipulator import TeamManipulator
from backend.common.models.award import Award
from backend.common.models.district_team import DistrictTeam
from backend.common.models.event_team import EventTeam
from backend.common.models.favorite import Favorite
from backend.common.models.media import Media
from backend.common.models.regional_pool_team import RegionalPoolTeam
from backend.common.models.robot import Robot
from backend.common.models.subscription import Subscription
from backend.common.models.team import Team
from backend.common.models.team_admin_access import TeamAdminAccess
from backend.common.queries.team_query import TeamParticipationQuery
from backend.common.sitevars.website_blocklist import WebsiteBlocklist
from backend.web.profiled_render import render_template


def team_list(page_num: int = 0) -> str:
    MAX_PAGE = 10  # Everything after this will be shown on one page
    PAGE_SIZE = 1000

    if page_num < MAX_PAGE:
        start = PAGE_SIZE * page_num
        end = start + PAGE_SIZE
        teams = (
            Team.query(Team.team_number >= start, Team.team_number < end)
            .order(Team.team_number)
            .fetch()
        )
    else:
        start = PAGE_SIZE * MAX_PAGE
        teams = Team.query(Team.team_number >= start).order(Team.team_number).fetch()

    page_labels = []

    for page in range(MAX_PAGE):
        if page == 0:
            page_labels.append("1-999")
        else:
            page_labels.append("{}'s".format(1000 * page))

    page_labels.append("{}+".format(1000 * MAX_PAGE))

    template_values = {
        "teams": teams,
        "num_teams": Team.query().count(),
        "page_num": page_num,
        "page_labels": page_labels,
    }

    return render_template("admin/team_list.html", template_values)


def team_detail(team_number: int) -> str:
    team = Team.get_by_id(f"frc{team_number}")
    if not team:
        abort(404)

    event_teams = EventTeam.query(EventTeam.team == team.key).fetch(500)
    team_medias = Media.query(Media.references == team.key).fetch(500)
    robots = Robot.query(Robot.team == team.key).fetch()
    district_teams = DistrictTeam.query(DistrictTeam.team == team.key).fetch()
    regional_pool_teams = RegionalPoolTeam.query(
        RegionalPoolTeam.team == team.key
    ).fetch()
    years_participated = sorted(TeamParticipationQuery(team.key_name).fetch())

    team_medias_by_year = defaultdict(list)
    team_social_media = list()
    for media in team_medias:
        if media.media_type_enum in SOCIAL_TYPES:
            team_social_media.append(media)
        else:
            team_medias_by_year[media.year].append(media)
    media_years = sorted(
        team_medias_by_year.keys(),
        key=lambda y: 0 if y is None else y,
        reverse=True,
    )

    template_values = {
        "event_teams": event_teams,
        "team": team,
        "team_media_years": media_years,
        "team_medias_by_year": team_medias_by_year,
        "team_social_media": team_social_media,
        "robots": robots,
        "district_teams": district_teams,
        "regional_pool_teams": regional_pool_teams,
        "years_participated": years_participated,
    }

    return render_template("admin/team_details.html", template_values)


def _team_delete_blockers(team: Team, event_teams: list[EventTeam]) -> list[str]:
    """
    Reasons this looks like a real team. Teams made from placeholder numbers in
    match results only have a team number and links to offseason events.
    """
    fields = {
        "name": team.name,
        "nickname": team.nickname,
        "school name": team.school_name,
        "city": team.city,
        "state/prov": team.state_prov,
        "country": team.country,
        "postal code": team.postalcode,
        "home championship": team.home_cmp,
        "website": team.website,
        "motto": team.motto,
        "rookie year": team.rookie_year,
        "FIRST TPID": team.first_tpid,
    }
    blockers = [f"{label}: {value}" for label, value in fields.items() if value]

    linked_queries = {
        "robots": Robot.query(Robot.team == team.key),
        "districts": DistrictTeam.query(DistrictTeam.team == team.key),
        "regional pools": RegionalPoolTeam.query(RegionalPoolTeam.team == team.key),
        "media": Media.query(Media.references == team.key),
    }
    blockers += [
        f"{label}: {count}"
        for label, query in linked_queries.items()
        if (count := query.count())
    ]

    # Codes are generated for every team number, so only redeemed ones count
    moderators = [
        access
        for access in TeamAdminAccess.query(
            TeamAdminAccess.team_number == team.team_number
        ).fetch()
        if access.account
    ]
    if moderators:
        blockers.append(f"media moderators: {len(moderators)}")

    # Some old real teams have no details, but they won awards or played official
    # events. frc0 is never real, and both have used it as a placeholder.
    if Team.validate_key_name(team.key_name):
        award_count = Award.query(Award.team_list == team.key).count()
        if award_count:
            blockers.append(f"awards: {award_count}")

        official_events = [
            event.key_name
            for event in ndb.get_multi([et.event for et in event_teams])
            if event and event.official and event.is_in_season
        ]
        if official_events:
            blockers.append(f"official events: {', '.join(sorted(official_events))}")

    return blockers


def _mytba_keys(team: Team, event_teams: list[EventTeam]) -> list[ndb.Key]:
    """Every user's favorites and subscriptions for the team or its event links."""
    model_keys = [team.key_name] + [et.key_name for et in event_teams]
    return [
        key
        for model in (Favorite, Subscription)
        for model_key in model_keys
        for key in model.query(model.model_key == model_key).fetch(keys_only=True)
    ]


def team_delete(team_number: int) -> str | Response:
    # Don't validate the team key, so invalid teams like frc0 can be deleted
    team = Team.get_by_id(f"frc{team_number}")
    if not team:
        abort(404)

    event_teams = EventTeam.query(EventTeam.team == team.key).fetch()
    blockers = _team_delete_blockers(team, event_teams)
    mytba_keys = [] if blockers else _mytba_keys(team, event_teams)

    if request.method == "POST":
        if blockers:
            abort(400)

        # Delete everything that points to the team first, so nothing is left
        # pointing to a missing team
        ndb.delete_multi(mytba_keys)
        EventTeamManipulator.delete(event_teams)
        TeamManipulator.delete(team)
        return redirect(url_for("admin.team_list"))

    template_values = {
        "team": team,
        "event_teams": event_teams,
        "blockers": blockers,
        "mytba_count": len(mytba_keys),
    }
    return render_template("admin/team_delete.html", template_values)


def team_robot_name_update() -> Response:
    team_key = request.values.get("team_key", "")
    year = int(request.values.get("robot_year", ""))
    name = request.values.get("robot_name")

    team = Team.get_by_id(team_key)
    if not team:
        abort(404)

    if not year or not name:
        abort(400)

    robot = Robot(
        id=Robot.render_key_name(team_key, year),
        team=team.key,
        year=year,
        robot_name=name.strip(),
    )
    RobotManipulator.createOrUpdate(robot)

    return redirect(url_for("admin.team_detail", team_number=team.team_number))


def team_website_update() -> Response:
    team_key = request.values.get("team_key", "")
    website = request.values.get("website", "")

    # Quick and dirty and bad URL validation - brought to you by StackOverflow
    # Needs a valid netlock and scheme to be valid
    def lazy_validate_url(url) -> bool:
        from urllib.parse import urlparse

        result = urlparse(url)
        return all([result.scheme, result.netloc])

    team = Team.get_by_id(team_key)
    if not team:
        abort(404)

    if not website:
        # Clear website
        team.website = ""
    elif lazy_validate_url(website) and not WebsiteBlocklist.is_blacklisted(website):
        team.website = website

    TeamManipulator.createOrUpdate(team)

    return redirect(url_for("admin.team_detail", team_number=team.team_number))
