import json
from typing import cast
from unittest import mock

import pytest
from google.appengine.ext import ndb
from pyre_extensions import none_throws

from backend.common.consts.comp_level import CompLevel
from backend.common.consts.event_type import EventType
from backend.common.consts.playoff_type import PlayoffType
from backend.common.helpers.district_helper import (
    DistrictHelper,
    DistrictRankingTeamTotal,
    DistrictRankingTiebreakers,
    TeamAtEventDistrictPoints,
)
from backend.common.helpers.match_helper import MatchHelper
from backend.common.models.alliance import EventAlliance
from backend.common.models.district import District
from backend.common.models.district_advancement import ApiDistrictRankingTeamData
from backend.common.models.event import Event
from backend.common.models.event_details import EventDetails
from backend.common.models.event_district_points import EventDistrictPoints
from backend.common.models.keys import Year
from backend.common.models.match import Match
from backend.common.models.team import Team


@pytest.mark.parametrize(
    "event_key",
    [
        "2024nytr",  # A 2024 event with a backup team
        "2024necmp",  # A 2024 event where one alliance wins no matches
        "2024test",  # A 2024 event with backup robot wins in the final
        "2023onlon",  # A 2023 event with backup robot wins in the final
        "2023mijac",  # A 2023 event
        "2023njfla",  # A 2023 event with backup team district points (wins and losses)
        "2023micmp",  # A double elimination DCMP with four divisions
        "2022on305",  # A 2022 single day event
        "2019nyny",  # A regular event
        "2015nyny",  # 2015 is special (average score ranking)
        "2018necmp",  # DCMP has 3x multiplier
        "2019micmp",  # A DCMP with divisions
        "2019micmp3",  # A DCMP Division
        "2015micmp",  # Special case because octofinals
        "2012pah",  # Pre-2014 accounted awards differently, used WLT for quals
    ],
)
def test_calc_event_points(
    event_key, ndb_stub, setup_full_event, test_data_importer
) -> None:
    setup_full_event(event_key)

    event = Event.get_by_id(event_key)
    assert event is not None
    event_points = DistrictHelper.calculate_event_points(event)

    with open(
        test_data_importer._get_path(
            __file__, f"data/{event_key}_district_points.json"
        ),
        "r",
    ) as f:
        expected_event_points = json.load(f)

    assert event_points == expected_event_points


def test_calc_event_points_excludes_dq_from_match_score_tiebreaker(
    setup_full_event,
) -> None:
    # 2023onlon_qm27 scored 128 with frc6162 on the alliance but frc6162 was
    # DQ'd in that match; the score must not count toward frc6162's top-3
    # match score tiebreaker.
    setup_full_event("2023onlon")
    event = none_throws(Event.get_by_id("2023onlon"))
    event_points = DistrictHelper.calculate_event_points(event)
    assert 128 not in event_points["tiebreakers"]["frc6162"]["highest_match_scores"]


def test_calculate_multi_event_rankings_all_teams_filtered(setup_full_event) -> None:
    setup_full_event("2019nyny")
    setup_full_event("2019micmp3")
    setup_full_event("2019micmp")

    events = [
        none_throws(Event.get_by_id("2019nyny")),
        none_throws(Event.get_by_id("2019micmp3")),
        none_throws(Event.get_by_id("2019micmp")),
    ]

    rankings = DistrictHelper.calculate_rankings(events, [], 2019, None)
    assert rankings == {}


def test_calculate_multi_event_rankings(setup_full_event) -> None:
    setup_full_event("2019nyny")
    setup_full_event("2019micmp3")
    setup_full_event("2019micmp")

    events = [
        none_throws(Event.get_by_id("2019nyny")),
        none_throws(Event.get_by_id("2019micmp3")),
        none_throws(Event.get_by_id("2019micmp")),
    ]
    teams = [
        none_throws(Team.get_by_id("frc694")),
        none_throws(Team.get_by_id("frc4362")),
    ]

    rankings = DistrictHelper.calculate_rankings(events, teams, 2019, None)
    assert len(rankings) == 2  # should match the two teams we passed
    assert rankings["frc694"] == DistrictRankingTeamTotal(
        event_points=[
            (
                events[0],
                TeamAtEventDistrictPoints(
                    alliance_points=16,
                    award_points=5,
                    elim_points=30,
                    qual_points=19,
                    total=70,
                ),
            )
        ],
        point_total=70,
        match_scores=[94, 91, 89],
        rookie_bonus=0,
        other_bonus=0,
        single_event_bonus=0,
        adjustments=0,
        tiebreakers=DistrictRankingTiebreakers(*[30, 30, 16, 16, 19]),
    )
    assert rankings["frc4362"] == DistrictRankingTeamTotal(
        event_points=[
            (
                events[1],
                TeamAtEventDistrictPoints(
                    alliance_points=42,
                    award_points=15,
                    elim_points=90,
                    qual_points=60,
                    total=207,
                ),
            ),
            (
                events[2],
                TeamAtEventDistrictPoints(
                    alliance_points=0,
                    award_points=0,
                    elim_points=60,
                    qual_points=0,
                    total=60,
                ),
            ),
        ],
        point_total=267,
        match_scores=[127, 121, 113],
        rookie_bonus=0,
        single_event_bonus=0,
        other_bonus=0,
        adjustments=0,
        tiebreakers=DistrictRankingTiebreakers(*[150, 90, 42, 42, 60]),
    )


def test_2022_back_to_back_single_day_bonus(setup_full_event) -> None:
    setup_full_event("2022on305")
    setup_full_event("2022on306")

    events = [
        none_throws(Event.get_by_id("2022on305")),
        none_throws(Event.get_by_id("2022on306")),
    ]
    teams = [
        none_throws(Team.get_by_id("frc2200")),
        none_throws(Team.get_by_id("frc610")),
        none_throws(Team.get_by_id("frc1241")),
    ]

    rankings = DistrictHelper.calculate_rankings(events, teams, 2022, None)
    assert len(rankings) == 3
    assert rankings["frc2200"] == DistrictRankingTeamTotal(
        event_points=[
            (
                events[0],
                TeamAtEventDistrictPoints(
                    alliance_points=16,
                    award_points=0,
                    elim_points=20,
                    qual_points=22,
                    total=58,
                ),
            ),
            (
                events[1],
                TeamAtEventDistrictPoints(
                    alliance_points=16,
                    award_points=5,
                    elim_points=20,
                    qual_points=22,
                    total=63,
                ),
            ),
        ],
        point_total=123,
        match_scores=[93, 82, 82],
        rookie_bonus=0,
        single_event_bonus=0,
        other_bonus=2,
        adjustments=0,
        tiebreakers=DistrictRankingTiebreakers(*[40, 20, 32, 16, 44]),
    )
    assert rankings["frc610"] == DistrictRankingTeamTotal(
        event_points=[
            (
                events[0],
                TeamAtEventDistrictPoints(
                    alliance_points=16,
                    award_points=5,
                    elim_points=20,
                    qual_points=18,
                    total=59,
                ),
            )
        ],
        point_total=59,
        match_scores=[73, 59, 57],
        rookie_bonus=0,
        single_event_bonus=0,
        other_bonus=0,
        adjustments=0,
        tiebreakers=DistrictRankingTiebreakers(*[20, 20, 16, 16, 18]),
    )
    assert rankings["frc1241"] == DistrictRankingTeamTotal(
        event_points=[
            (
                events[1],
                TeamAtEventDistrictPoints(
                    alliance_points=14,
                    award_points=5,
                    elim_points=10,
                    qual_points=12,
                    total=41,
                ),
            )
        ],
        point_total=41,
        match_scores=[67, 56, 45],
        rookie_bonus=0,
        single_event_bonus=0,
        other_bonus=0,
        adjustments=0,
        tiebreakers=DistrictRankingTiebreakers(*[10, 10, 14, 14, 12]),
    )


@pytest.mark.parametrize(
    "year,rookie_year,bonus",
    [
        (2020, 2020, 10),
        (2020, 2019, 5),
        (2022, 2022, 10),
        (2022, 2021, 10),
        (2022, 2020, 5),
        (2022, 2019, 0),
        (2023, 2023, 10),
        (2023, 2022, 5),
        (2023, 2021, 5),
        (2023, 2020, 0),
        (2023, 2019, 0),
    ],
)
def test_pandemic_rookie_edge_cases(year: Year, rookie_year: Year, bonus: int) -> None:
    assert DistrictHelper._get_rookie_bonus(year, rookie_year) == bonus


def test_calc_rankings_tolerates_legacy_tiebreaker_key(setup_full_event) -> None:
    # Pre-migration EventDetails.district_points entries store
    # "highest_qual_scores" instead of the renamed "highest_match_scores".
    # Rankings calc reads stored JSON directly and must not KeyError on those.
    setup_full_event("2019nyny")

    event_details = none_throws(EventDetails.get_by_id("2019nyny"))
    district_points = none_throws(event_details.district_points)
    for tiebreakers in district_points["tiebreakers"].values():
        # Cast away the TypedDict to simulate legacy on-disk JSON shape.
        legacy: dict[str, object] = cast(dict[str, object], tiebreakers)
        legacy["highest_qual_scores"] = legacy.pop("highest_match_scores", [])
    event_details.district_points = district_points
    event_details.put()

    event = none_throws(Event.get_by_id("2019nyny"))
    event.prep_details()

    teams = [none_throws(Team.get_by_id("frc694"))]
    rankings = DistrictHelper.calculate_rankings([event], teams, 2019, None)

    # Tiebreak scores aren't recovered from the old key, but the calc completes.
    assert rankings["frc694"]["match_scores"] == []


def test_hq_adjustments(setup_full_event) -> None:
    setup_full_event("2019nyny")

    events = [
        none_throws(Event.get_by_id("2019nyny")),
    ]
    teams = [
        none_throws(Team.get_by_id("frc694")),
    ]

    rankings = DistrictHelper.calculate_rankings(
        events, teams, 2022, adjustments={"frc694": 5}
    )
    assert len(rankings) == 1

    assert rankings["frc694"] == DistrictRankingTeamTotal(
        event_points=[
            (
                events[0],
                TeamAtEventDistrictPoints(
                    alliance_points=16,
                    award_points=5,
                    elim_points=30,
                    qual_points=19,
                    total=70,
                ),
            )
        ],
        point_total=75,
        match_scores=[94, 91, 89],
        rookie_bonus=0,
        other_bonus=0,
        single_event_bonus=0,
        adjustments=5,
        tiebreakers=DistrictRankingTiebreakers(*[30, 30, 16, 16, 19]),
    )


def _unplayed_match(comp_level: CompLevel, set_number: int = 1) -> Match:
    return Match(
        id=f"2015test_{comp_level}{set_number}m1",
        event=ndb.Key(Event, "2015test"),
        year=2015,
        comp_level=comp_level,
        set_number=set_number,
        match_number=1,
        alliances_json=json.dumps(
            {
                "red": {"teams": ["frc1", "frc2", "frc3"], "score": -1},
                "blue": {"teams": ["frc4", "frc5", "frc6"], "score": -1},
            }
        ),
    )


def _empty_points() -> EventDistrictPoints:
    return EventDistrictPoints(points={}, tiebreakers={})


def test_event_level_rookie_bonus_skips_missing_team(ndb_context) -> None:
    event = Event(id="2023test", year=2023)
    assert DistrictHelper._get_event_level_rookie_bonus_points(event, {"frc9999"}) == {}


def test_alliance_number_not_found() -> None:
    assert (
        DistrictHelper._get_alliance_number_from_teams(
            [EventAlliance(picks=["frc1", "frc2", "frc3"])],
            ["frc4", "frc5", "frc6"],
        )
        is None
    )


def test_elim_match_points_double_elim_4_team_unplayed() -> None:
    points = _empty_points()
    DistrictHelper._calc_elim_match_points(
        points, [_unplayed_match(CompLevel.SF)], [], PlayoffType.DOUBLE_ELIM_4_TEAM, 1
    )
    assert points["points"] == {}


def test_elim_match_points_2015_skips_unplayed() -> None:
    points = _empty_points()
    _, organized = MatchHelper.organized_matches(
        [_unplayed_match(CompLevel.QF), _unplayed_match(CompLevel.F)]
    )
    DistrictHelper._calc_elim_match_points_2015(points, organized, 1)
    assert points["points"] == {}


def test_wlt_based_match_points_skips_unplayed() -> None:
    points = _empty_points()
    DistrictHelper._calc_wlt_based_match_points(
        points, [_unplayed_match(CompLevel.QM)], 1
    )
    assert points["points"] == {}


def test_alliance_selections_to_points_error_is_logged(ndb_context) -> None:
    event = Event(
        id="2019test",
        year=2019,
        event_type_enum=EventType.DISTRICT,
        district_key=ndb.Key(District, "2019ne"),
    )
    # A malformed alliance (too few picks) errors partway through
    points = DistrictHelper._alliance_selections_to_points(
        event, 1, [EventAlliance(picks=["frc1", "frc2"])]
    )
    assert points == {"frc1": 16, "frc2": 16}


# --- _break_ties_with_first_rank ---


def _mock_event(first_api_code: str) -> Event:
    event = mock.MagicMock(spec=Event)
    event.first_api_code = first_api_code
    event.event_type_enum = EventType.DISTRICT
    return event


def _points(
    qual: int, elim: int, alliance: int, award: int
) -> TeamAtEventDistrictPoints:
    return TeamAtEventDistrictPoints(
        qual_points=qual,
        elim_points=elim,
        alliance_points=alliance,
        award_points=award,
        total=qual + elim + alliance + award,
    )


def _team_total(
    *,
    point_total: int,
    rookie_bonus: int,
    event_points: list[tuple[Event, TeamAtEventDistrictPoints]],
    tiebreakers: DistrictRankingTiebreakers = DistrictRankingTiebreakers(0, 0, 0, 0, 0),
    match_scores: list[int] | None = None,
) -> DistrictRankingTeamTotal:
    return DistrictRankingTeamTotal(
        event_points=event_points,
        point_total=point_total,
        tiebreakers=tiebreakers,
        match_scores=match_scores or [],
        rookie_bonus=rookie_bonus,
        single_event_bonus=0,
        other_bonus=0,
        adjustments=0,
    )


def _api_ranking(
    *,
    rank: int,
    total_points: int = 50,
    team_age_points: int = 0,
    event1_code: str | None = "ABC",
    event1_points: int | None = 25,
    event2_code: str | None = "DEF",
    event2_points: int | None = 25,
    district_cmp_code: str | None = None,
    district_cmp_points: int | None = None,
) -> ApiDistrictRankingTeamData:
    return ApiDistrictRankingTeamData(
        rank=rank,
        total_points=total_points,
        team_age_points=team_age_points,
        event1_code=event1_code,
        event1_points=event1_points,
        event2_code=event2_code,
        event2_points=event2_points,
        district_cmp_code=district_cmp_code,
        district_cmp_points=district_cmp_points,
    )


def _tied_team_totals() -> dict[str, DistrictRankingTeamTotal]:
    return {
        team: _team_total(
            point_total=50,
            rookie_bonus=0,
            tiebreakers=DistrictRankingTiebreakers(10, 5, 10, 5, 20),
            event_points=[
                (
                    _mock_event(code),
                    _points(qual=10, elim=5, alliance=5, award=5),
                )
                for code in ("ABC", "DEF")
            ],
        )
        for team in ("frcA", "frcB")
    }


def test_break_ties_full_agreement_uses_first_rank() -> None:
    team_totals = _tied_team_totals()
    api_district_rankings = {
        "frcA": _api_ranking(rank=2),
        "frcB": _api_ranking(rank=1),
    }
    result = DistrictHelper._break_ties_with_first_rank(
        team_totals, api_district_rankings
    )
    assert list(result.keys()) == ["frcB", "frcA"]


def test_2019_michigan_finalist_agrees_with_first(
    test_data_importer, ndb_context
) -> None:
    events = []
    for key in ("2019micmp", "2019micmp3"):
        test_data_importer.import_event(__file__, f"data/{key}.json")
        test_data_importer.import_event_district_points(
            __file__, f"data/{key}_district_points.json", key
        )
        events.append(none_throws(Event.get_by_id(key)))
    totals = DistrictHelper.calculate_rankings(
        events, [Team(team_number=4362, rookie_year=2012)], 2019, None
    )["frc4362"]
    # Complete the fixture's championship results with 4362's two district events.
    for code, points in (
        ("mimil", _points(qual=15, elim=0, alliance=12, award=5)),
        ("mijac", _points(qual=19, elim=30, alliance=15, award=5)),
    ):
        totals["event_points"].append((_mock_event(code), points))
        totals["point_total"] += points["total"]
    api_ranking = _api_ranking(
        rank=3,
        total_points=368,
        event1_code="MIMIL",
        event1_points=32,
        event2_code="MIJAC",
        event2_points=69,
        district_cmp_code="MICMP3",
        district_cmp_points=267,
    )
    assert DistrictHelper._team_agrees_with_first(totals, api_ranking)
    assert [p["total"] for _, p in totals["event_points"]] == [60, 207, 32, 69]


@pytest.mark.parametrize(
    "final_code, division_type, first_code, first_points, agrees",
    [
        ("micmp", EventType.DISTRICT_CMP_DIVISION, "MICMP1", 159, True),
        # 2019 frc1718: FIRST booked the final's 30 as an adjustment, not DCMP points.
        ("micmp", EventType.DISTRICT_CMP_DIVISION, "MICMP1", 129, False),
        ("micmp", EventType.DISTRICT_CMP_DIVISION, "MICMP2", 159, False),
        ("other", EventType.DISTRICT_CMP_DIVISION, "MICMP1", 159, False),
        ("micmp", EventType.DISTRICT_CMP, "MICMP1", 159, False),
    ],
)
def test_only_combine_a_division_and_its_own_final(
    final_code: str,
    division_type: EventType,
    first_code: str,
    first_points: int,
    agrees: bool,
    ndb_context,
) -> None:
    division = Event(
        id="2019micmp1",
        event_short="micmp1",
        year=2019,
        event_type_enum=division_type,
        parent_event=ndb.Key(Event, "2019micmp"),
    )
    final = Event(
        id=f"2019{final_code}",
        event_short=final_code,
        year=2019,
        event_type_enum=EventType.DISTRICT_CMP,
    )
    totals = _team_total(
        point_total=302,
        rookie_bonus=0,
        event_points=[
            (_mock_event("migib"), _points(qual=19, elim=30, alliance=16, award=5)),
            (_mock_event("mitry"), _points(qual=18, elim=30, alliance=15, award=10)),
            (division, _points(qual=57, elim=30, alliance=42, award=0)),
            (final, _points(qual=0, elim=0, alliance=0, award=30)),
        ],
    )
    api_ranking = _api_ranking(
        rank=9,
        total_points=302,
        event1_code="MIGIB",
        event1_points=70,
        event2_code="MITRY",
        event2_points=73,
        district_cmp_code=first_code,
        district_cmp_points=first_points,
    )
    assert DistrictHelper._team_agrees_with_first(totals, api_ranking) is agrees


@pytest.mark.parametrize("ranks", [(2, 1, 1), (2, 0, 1)])
def test_ambiguous_first_order_leaves_whole_group_alone(
    ranks: tuple[int, int, int],
) -> None:
    teams = _tied_team_totals()
    teams["frcC"] = teams["frcB"]
    api_district_rankings = {
        key: _api_ranking(rank=rank) for key, rank in zip(teams, ranks, strict=True)
    }
    assert list(
        DistrictHelper._break_ties_with_first_rank(teams, api_district_rankings)
    ) == list(teams)


def test_nonmember_at_event_does_not_veto_district_members_tie(ndb_context) -> None:
    event = Event(
        id="2025abc", year=2025, event_short="abc", event_type_enum=EventType.DISTRICT
    )
    points = TeamAtEventDistrictPoints(
        qual_points=25, elim_points=0, alliance_points=0, award_points=0, total=25
    )
    EventDetails(
        id=event.key_name,
        district_points={
            "points": {team: points for team in ("frc1", "frc2", "frc3")},
            "tiebreakers": {},
        },
    ).put()
    members = [Team(team_number=number) for number in (1, 2)]
    local = DistrictHelper.calculate_rankings([event], members, 2025, None)
    expected_order = list(reversed(local))
    api_district_rankings = {
        key: _api_ranking(rank=rank, total_points=25, event2_code=None, event2_points=0)
        for rank, key in enumerate(expected_order, 1)
    }
    ranked = DistrictHelper.calculate_rankings(
        [event], members, 2025, None, api_district_rankings
    )
    assert list(ranked) == expected_order
    assert ranked == local  # Only insertion order, not membership or points, changed.


def test_break_ties_total_points_disagree_leaves_order() -> None:
    team_totals = _tied_team_totals()
    api_district_rankings = {
        "frcA": _api_ranking(rank=2),
        "frcB": _api_ranking(rank=1, total_points=51),  # mismatch
    }
    result = DistrictHelper._break_ties_with_first_rank(
        team_totals, api_district_rankings
    )
    assert list(result.keys()) == ["frcA", "frcB"]


def test_break_ties_per_event_points_disagree_leaves_order() -> None:
    team_totals = _tied_team_totals()
    api_district_rankings = {
        "frcA": _api_ranking(rank=2),
        "frcB": _api_ranking(rank=1, event1_points=24),  # 24 != TBA's 25
    }
    result = DistrictHelper._break_ties_with_first_rank(
        team_totals, api_district_rankings
    )
    assert list(result.keys()) == ["frcA", "frcB"]


def test_break_ties_event_code_mismatch_leaves_order() -> None:
    team_totals = _tied_team_totals()
    api_district_rankings = {
        "frcA": _api_ranking(rank=2),
        # frcB's TBA event "DEF" isn't in FIRST's reported events for this team
        "frcB": _api_ranking(rank=1, event2_code="ZZZ"),
    }
    result = DistrictHelper._break_ties_with_first_rank(
        team_totals, api_district_rankings
    )
    assert list(result.keys()) == ["frcA", "frcB"]


def test_district_event_cannot_fill_first_championship_slot() -> None:
    totals = _tied_team_totals()["frcA"]
    api_ranking = _api_ranking(
        rank=1,
        event2_code=None,
        event2_points=0,
        district_cmp_code="DEF",
        district_cmp_points=25,
    )
    assert not DistrictHelper._team_agrees_with_first(totals, api_ranking)


def test_named_zero_point_championship_must_match_exactly_once() -> None:
    totals = _tied_team_totals()["frcA"]
    championship = _mock_event("dcmp")
    championship.event_type_enum = EventType.DISTRICT_CMP
    entry = (championship, _points(qual=0, elim=0, alliance=0, award=0))
    totals["event_points"].append(entry)
    api_ranking = _api_ranking(rank=1, district_cmp_code="DCMP", district_cmp_points=0)
    assert DistrictHelper._team_agrees_with_first(totals, api_ranking)
    assert not DistrictHelper._team_agrees_with_first(totals, _api_ranking(rank=1))
    totals["event_points"].append(entry)
    assert not DistrictHelper._team_agrees_with_first(totals, api_ranking)


@pytest.mark.parametrize(
    "event1_code, district_cmp_code",
    [
        ("SCCHA", None),  # 2026 FSC frc11311: listed at SCCHA, never played
        (None, "ISCMP"),  # 2026 ISR frc6104: listed at ISCMP, never played
    ],
)
def test_unplayed_zero_point_event_matches_missing_tba_row(
    event1_code: str | None, district_cmp_code: str | None
) -> None:
    teams = {
        team: _team_total(point_total=0, rookie_bonus=0, event_points=[])
        for team in ("frcA", "frcB")
    }

    def scoreless(
        rank: int, event1_code: str | None = None, district_cmp_code: str | None = None
    ) -> ApiDistrictRankingTeamData:
        return _api_ranking(
            rank=rank,
            total_points=0,
            event1_code=event1_code,
            event1_points=0,
            event2_code=None,
            event2_points=0,
            district_cmp_code=district_cmp_code,
            district_cmp_points=0,
        )

    api_district_rankings = {
        "frcA": scoreless(2, event1_code, district_cmp_code),
        "frcB": scoreless(1),
    }
    assert list(
        DistrictHelper._break_ties_with_first_rank(teams, api_district_rankings)
    ) == ["frcB", "frcA"]


def test_unplayed_championship_cannot_hide_a_different_tba_championship() -> None:
    totals = _tied_team_totals()["frcA"]
    championship = _mock_event("dcmp")
    championship.event_type_enum = EventType.DISTRICT_CMP
    totals["event_points"].append(
        (championship, _points(qual=0, elim=0, alliance=0, award=0))
    )
    api_ranking = _api_ranking(rank=1, district_cmp_code="OTHER", district_cmp_points=0)
    assert not DistrictHelper._team_agrees_with_first(totals, api_ranking)


def test_break_ties_team_age_points_disagree_leaves_order() -> None:
    team_totals = _tied_team_totals()
    api_district_rankings = {
        "frcA": _api_ranking(rank=2),
        "frcB": _api_ranking(rank=1, team_age_points=5),  # TBA rookie_bonus is 0
    }
    result = DistrictHelper._break_ties_with_first_rank(
        team_totals, api_district_rankings
    )
    assert list(result.keys()) == ["frcA", "frcB"]


def test_break_ties_missing_api_data_leaves_order() -> None:
    team_totals = _tied_team_totals()
    api_district_rankings = {"frcA": _api_ranking(rank=2)}  # frcB missing
    result = DistrictHelper._break_ties_with_first_rank(
        team_totals, api_district_rankings
    )
    assert list(result.keys()) == ["frcA", "frcB"]


@pytest.mark.parametrize(
    "code, points",
    [(None, 5), ("ABC", 25), ("DCMP", None)],
)
def test_break_ties_requires_exact_events_for_every_team(
    code: str | None, points: int | None
) -> None:
    teams = _tied_team_totals()
    teams["frcC"] = teams["frcB"]
    api_district_rankings = {
        "frcA": _api_ranking(rank=3),
        "frcB": _api_ranking(rank=2),
        "frcC": _api_ranking(
            rank=1, district_cmp_code=code, district_cmp_points=points
        ),
    }
    assert list(
        DistrictHelper._break_ties_with_first_rank(teams, api_district_rankings)
    ) == list(teams)


@pytest.mark.parametrize("different_score", [False, True])
def test_first_cannot_override_a_local_tiebreaker(different_score: bool) -> None:
    teams = _tied_team_totals()
    if different_score:
        teams["frcA"]["match_scores"] = [70, 60, 51]
        teams["frcB"]["match_scores"] = [70, 60, 50]
    else:
        teams["frcA"]["tiebreakers"] = DistrictRankingTiebreakers(10, 6, 10, 5, 20)
    api_district_rankings = {"frcA": _api_ranking(rank=2), "frcB": _api_ranking(rank=1)}
    assert list(
        DistrictHelper._break_ties_with_first_rank(teams, api_district_rankings)
    ) == list(teams)


def test_break_ties_untied_teams_unaffected() -> None:
    team_totals = _tied_team_totals()
    team_totals["frcA"]["adjustments"] = 10
    team_totals["frcA"]["point_total"] = 60
    api_district_rankings = {
        "frcA": _api_ranking(rank=2, total_points=60),
        "frcB": _api_ranking(rank=1),
    }
    result = DistrictHelper._break_ties_with_first_rank(
        team_totals, api_district_rankings
    )
    assert list(result.keys()) == ["frcA", "frcB"]
