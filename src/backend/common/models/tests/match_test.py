import json
from datetime import datetime
from typing import Optional

import pytest
from freezegun import freeze_time
from google.appengine.ext import ndb
from pyre_extensions.refinement import none_throws

from backend.common.consts import comp_level
from backend.common.consts.alliance_color import AllianceColor
from backend.common.consts.comp_level import CompLevel
from backend.common.consts.event_type import EventType
from backend.common.consts.playoff_type import PlayoffType
from backend.common.models.alliance import MatchAlliance
from backend.common.models.event import Event
from backend.common.models.match import Match


def get_base_elim_match(**kwargs) -> Match:
    return Match(
        id="2010ct_sf1m2",
        event=ndb.Key(Event, "2010ct"),
        year=2010,
        comp_level=CompLevel.SF,
        set_number=1,
        match_number=2,
        **kwargs,
    )


def get_base_finals_match(**kwargs) -> Match:
    return Match(
        id="2010ct_f1m3",
        event=ndb.Key(Event, "2010ct"),
        year=2010,
        comp_level=CompLevel.F,
        set_number=1,
        match_number=3,
        **kwargs,
    )


def get_base_qual_match(**kwargs) -> Match:
    return Match(
        id="2010ct_qm20",
        event=ndb.Key(Event, "2010ct"),
        year=2010,
        comp_level=CompLevel.QM,
        set_number=1,
        match_number=20,
        **kwargs,
    )


@pytest.mark.parametrize(
    "key",
    [
        "2019nyny_qm1",
        "2010ct_sf1m3",
        "2022on306_qm15",
        "2023week0_sf13m1",
        "2023bc_ef10m1",
        "2023bc_qf10m1",
        "2026nysu_pm1",
    ],
)
def test_valid_key_names(key: str) -> None:
    assert Match.validate_key_name(key) is True


@pytest.mark.parametrize(
    "key",
    [
        "frc177",
        "2010ct_qm1m1",
        "2010ctf1m1",
        "2010ct_f1",
        "2022on_306_qm15",
        "2023week0_sf130m1",
        "2023bc_f10m1",
        "2023bc_ef123m1",
        "2023bc_qf123m1",
        "2026nysu_pm1m1",
    ],
)
def test_invalid_key_names(key: str) -> None:
    assert Match.validate_key_name(key) is False


def test_basic_fields() -> None:
    match = get_base_elim_match()
    assert match.key_name == "2010ct_sf1m2"
    assert match.comp_level == CompLevel.SF
    assert match.event_key_name == "2010ct"
    assert match.short_key == "sf1m2"
    assert match.play_order == 4002001
    assert match.name == "Semis"
    assert match.full_name == "Semifinals"


def test_lazy_load_alliances() -> None:
    alliance_dict = {
        AllianceColor.RED: MatchAlliance(
            teams=["frc1", "frc2", "frc3"],
            score=-1,
            dqs=["frc1"],
            surrogates=[],
        ),
        AllianceColor.BLUE: MatchAlliance(
            teams=["frc4", "frc5", "frc6"], score=-1, dqs=[], surrogates=["frc5"]
        ),
    }
    match = get_base_qual_match(alliances_json=json.dumps(alliance_dict))
    assert match._alliances is None

    expected_dict = alliance_dict
    assert expected_dict == match.alliances


def test_lazy_load_alliances_fill_props() -> None:
    alliance_dict = {
        AllianceColor.RED: MatchAlliance(teams=["frc1", "frc2", "frc3"], score=-1),
        AllianceColor.BLUE: MatchAlliance(teams=["frc4", "frc5", "frc6"], score=-1),
    }
    match = get_base_qual_match(alliances_json=json.dumps(alliance_dict))
    assert match._alliances is None

    expected_dict = alliance_dict
    expected_dict[AllianceColor.RED]["surrogates"] = []
    expected_dict[AllianceColor.RED]["dqs"] = []
    expected_dict[AllianceColor.BLUE]["surrogates"] = []
    expected_dict[AllianceColor.BLUE]["dqs"] = []
    assert expected_dict == match.alliances


def test_alliances_setter() -> None:
    alliance_dict = {
        AllianceColor.RED: MatchAlliance(
            teams=["frc1", "frc2", "frc3"],
            score=-1,
            dqs=["frc1"],
            surrogates=[],
        ),
        AllianceColor.BLUE: MatchAlliance(
            teams=["frc4", "frc5", "frc6"], score=-1, dqs=[], surrogates=["frc5"]
        ),
    }
    match = get_base_qual_match(alliances_json=json.dumps(alliance_dict))
    assert match._alliances is None

    expected_dict = alliance_dict
    assert expected_dict == match.alliances
    assert expected_dict == match._alliances

    alliance_dict[AllianceColor.RED]["score"] = 10
    alliance_dict[AllianceColor.BLUE]["score"] = 5
    match.alliances = alliance_dict
    assert match.alliances == alliance_dict
    assert match._alliances == alliance_dict
    assert match.alliances_json == json.dumps(alliance_dict)


def test_correct_bad_alliance_scores() -> None:
    alliance_dict = {
        AllianceColor.RED: {"teams": ["frc1", "frc2", "frc3"], "score": None},
        AllianceColor.BLUE: {"teams": ["frc4", "frc5", "frc6"], "score": -1},
    }
    match = get_base_qual_match(
        alliances_json=json.dumps(alliance_dict),
    )
    assert match._alliances is None

    alliances = match.alliances
    assert alliances[AllianceColor.RED]["score"] == -1
    assert alliances[AllianceColor.BLUE]["score"] == -1


def test_all_teams_dqd_in_elims() -> None:
    alliance_dict = {
        AllianceColor.RED: {
            "teams": ["frc1", "frc2", "frc3"],
            "score": 10,
            "dqs": ["frc1"],
        },
        AllianceColor.BLUE: {"teams": ["frc4", "frc5", "frc6"], "score": 11},
    }
    match = get_base_elim_match(
        alliances_json=json.dumps(alliance_dict),
    )
    assert match._alliances is None

    alliances = match.alliances
    assert match.comp_level in comp_level.ELIM_LEVELS
    assert alliances[AllianceColor.RED]["dqs"] == alliances[AllianceColor.RED]["teams"]


def test_match_team_keys() -> None:
    team_key_names = ["frc1", "frc2", "frc3", "frc4", "frc5", "frc6"]
    match = get_base_qual_match(team_key_names=team_key_names)

    assert [k.id() for k in match.team_keys] == team_key_names


def test_has_not_been_played() -> None:
    alliance_dict = {
        AllianceColor.RED: MatchAlliance(teams=["frc1", "frc2", "frc3"], score=-1),
        AllianceColor.BLUE: MatchAlliance(teams=["frc4", "frc5", "frc6"], score=-1),
    }
    match = get_base_qual_match(alliances_json=json.dumps(alliance_dict))
    assert match.has_been_played is False


def test_not_been_played() -> None:
    alliance_dict = {
        AllianceColor.RED: MatchAlliance(teams=["frc1", "frc2", "frc3"], score=1),
        AllianceColor.BLUE: MatchAlliance(teams=["frc4", "frc5", "frc6"], score=2),
    }
    match = get_base_qual_match(alliances_json=json.dumps(alliance_dict))
    assert match.has_been_played is True


def test_short_name() -> None:
    qual_match = get_base_qual_match()
    assert qual_match.short_name == "Q20"

    elim_match = get_base_elim_match()
    assert elim_match.short_name == "SF1-2"

    finals_match = get_base_finals_match()
    assert finals_match.short_name == "F3"


def test_short_name_double_elim_8_team() -> None:
    event = Event(
        id="2023ct",
        event_short="ct",
        year=2023,
        event_type_enum=EventType.REGIONAL,
        playoff_type=PlayoffType.DOUBLE_ELIM_8_TEAM,
    )
    event.put()
    # set_number=1 corresponds to Match 1 in the double elim bracket
    match = Match(
        id="2023ct_sf1m1",
        event=ndb.Key(Event, "2023ct"),
        year=2023,
        comp_level=CompLevel.SF,
        set_number=1,
        match_number=1,
    )
    assert match.short_name == "Playoff M1"

    # set_number=13 corresponds to Match 13 in the double elim bracket
    match13 = Match(
        id="2023ct_sf13m1",
        event=ndb.Key(Event, "2023ct"),
        year=2023,
        comp_level=CompLevel.SF,
        set_number=13,
        match_number=1,
    )
    assert match13.short_name == "Playoff M13"


def test_short_name_double_elim_4_team() -> None:
    event = Event(
        id="2024ct",
        event_short="ct",
        year=2024,
        event_type_enum=EventType.REGIONAL,
        playoff_type=PlayoffType.DOUBLE_ELIM_4_TEAM,
    )
    event.put()
    # set_number=1 corresponds to Match 1 in the 4-team double elim bracket
    match = Match(
        id="2024ct_sf1m1",
        event=ndb.Key(Event, "2024ct"),
        year=2024,
        comp_level=CompLevel.SF,
        set_number=1,
        match_number=1,
    )
    assert match.short_name == "Playoff M1"


def test_short_name_legacy_double_elim_8_team() -> None:
    event = Event(
        id="2017ct",
        event_short="ct",
        year=2017,
        event_type_enum=EventType.REGIONAL,
        playoff_type=PlayoffType.LEGACY_DOUBLE_ELIM_8_TEAM,
    )
    event.put()
    # set_number=1, comp_level=EF corresponds to Match 1 in the legacy bracket
    match = Match(
        id="2017ct_ef1m1",
        event=ndb.Key(Event, "2017ct"),
        year=2017,
        comp_level=CompLevel.EF,
        set_number=1,
        match_number=1,
    )
    assert match.short_name == "Playoff M1"

    # set_number=1, comp_level=SF corresponds to Match 11
    match11 = Match(
        id="2017ct_sf1m1",
        event=ndb.Key(Event, "2017ct"),
        year=2017,
        comp_level=CompLevel.SF,
        set_number=1,
        match_number=1,
    )
    assert match11.short_name == "Playoff M11"


def test_verbose_name_double_elim_8_team() -> None:
    event = Event(
        id="2023ct",
        event_short="ct",
        year=2023,
        event_type_enum=EventType.REGIONAL,
        playoff_type=PlayoffType.DOUBLE_ELIM_8_TEAM,
    )
    event.put()
    # set_number=1 corresponds to Match 1 in the double elim bracket
    match = Match(
        id="2023ct_sf1m1",
        event=ndb.Key(Event, "2023ct"),
        year=2023,
        comp_level=CompLevel.SF,
        set_number=1,
        match_number=1,
    )
    assert match.verbose_name == "Playoff Match 1"

    # Replay: match_number=2 should add " (Play 2)" suffix
    replay = Match(
        id="2023ct_sf1m2",
        event=ndb.Key(Event, "2023ct"),
        year=2023,
        comp_level=CompLevel.SF,
        set_number=1,
        match_number=2,
    )
    assert replay.verbose_name == "Playoff Match 1 (Play 2)"

    # Finals should not get the "Playoff" prefix
    finals_match = Match(
        id="2023ct_f1m1",
        event=ndb.Key(Event, "2023ct"),
        year=2023,
        comp_level=CompLevel.F,
        set_number=1,
        match_number=1,
    )
    assert finals_match.verbose_name == "Finals 1"


def test_verbose_name_double_elim_4_team() -> None:
    event = Event(
        id="2024ct",
        event_short="ct",
        year=2024,
        event_type_enum=EventType.REGIONAL,
        playoff_type=PlayoffType.DOUBLE_ELIM_4_TEAM,
    )
    event.put()
    # set_number=1 corresponds to Match 1 in the 4-team double elim bracket
    match = Match(
        id="2024ct_sf1m1",
        event=ndb.Key(Event, "2024ct"),
        year=2024,
        comp_level=CompLevel.SF,
        set_number=1,
        match_number=1,
    )
    assert match.verbose_name == "Playoff Match 1"

    # Finals should not get the "Playoff" prefix
    finals_match = Match(
        id="2024ct_f1m1",
        event=ndb.Key(Event, "2024ct"),
        year=2024,
        comp_level=CompLevel.F,
        set_number=1,
        match_number=1,
    )
    assert finals_match.verbose_name == "Finals 1"


def test_full_name_double_elim() -> None:
    event = Event(
        id="2023ct",
        event_short="ct",
        year=2023,
        event_type_enum=EventType.REGIONAL,
        playoff_type=PlayoffType.DOUBLE_ELIM_8_TEAM,
    )
    event.put()
    match = Match(
        id="2023ct_sf1m1",
        event=ndb.Key(Event, "2023ct"),
        year=2023,
        comp_level=CompLevel.SF,
        set_number=1,
        match_number=1,
    )
    assert match.full_name == "Playoff"


def test_full_name_double_elim_4_team() -> None:
    event = Event(
        id="2024ct",
        event_short="ct",
        year=2024,
        event_type_enum=EventType.REGIONAL,
        playoff_type=PlayoffType.DOUBLE_ELIM_4_TEAM,
    )
    event.put()
    match = Match(
        id="2024ct_sf1m1",
        event=ndb.Key(Event, "2024ct"),
        year=2024,
        comp_level=CompLevel.SF,
        set_number=1,
        match_number=1,
    )
    assert match.full_name == "Playoff"


def test_full_name_non_double_elim() -> None:
    # Without event in datastore, falls back to standard behavior
    match = get_base_elim_match()
    assert match.full_name == "Semifinals"


def test_videos() -> None:
    no_videos = get_base_qual_match()
    assert no_videos.videos == []
    assert not no_videos.has_video

    has_videos = get_base_qual_match(youtube_videos=["abc123"])
    assert has_videos.videos == [{"type": "youtube", "key": "abc123"}]
    assert has_videos.has_video


def test_videos_ignores_dead_tba_videos() -> None:
    dead_only = get_base_qual_match(tba_videos=["mp4"])
    assert dead_only.videos == []
    assert not dead_only.has_video

    both = get_base_qual_match(tba_videos=["mp4"], youtube_videos=["abc123"])
    assert both.videos == [{"type": "youtube", "key": "abc123"}]
    assert both.has_video


@pytest.mark.parametrize(
    "actual_time, predicted_time, error_str",
    [
        (
            datetime(2019, 3, 1, 6, 0, 5),
            datetime(2019, 3, 1, 6, 0, 0),
            "00:00:05 early",
        ),
        (
            datetime(2019, 3, 1, 6, 0, 5),
            datetime(2019, 3, 1, 6, 0, 10),
            "00:00:05 late",
        ),
        (datetime(2019, 3, 1, 6, 0, 5), datetime(2019, 3, 1, 6, 0, 5), "On Time"),
    ],
)
def test_prediction_error(
    actual_time: datetime, predicted_time: datetime, error_str: str
) -> None:
    match = get_base_qual_match(actual_time=actual_time, predicted_time=predicted_time)
    assert match.prediction_error_str == error_str


@pytest.mark.parametrize(
    "actual_time, scheduled_time, error_str",
    [
        (
            datetime(2019, 3, 1, 6, 0, 5),
            datetime(2019, 3, 1, 6, 0, 0),
            "00:00:05 behind",
        ),
        (
            datetime(2019, 3, 1, 6, 0, 5),
            datetime(2019, 3, 1, 6, 0, 10),
            "00:00:05 ahead",
        ),
        (datetime(2019, 3, 1, 6, 0, 5), datetime(2019, 3, 1, 6, 0, 5), "On Time"),
    ],
)
def test_schedule_error(
    actual_time: datetime, scheduled_time: datetime, error_str: str
) -> None:
    match = get_base_qual_match(actual_time=actual_time, time=scheduled_time)
    assert match.schedule_error_str == error_str


@pytest.mark.parametrize(
    "current_time, match_time, nsec, within",
    [
        (datetime(2020, 3, 1, 6, 0, 0), None, 10, None),
        (datetime(2020, 3, 1, 6, 0, 0), datetime(2020, 3, 1, 6, 0, 5), 10, True),
        (datetime(2020, 3, 1, 6, 0, 0), datetime(2020, 3, 1, 6, 0, 30), 10, False),
    ],
)
def test_within_seconds(
    current_time: datetime, match_time: Optional[datetime], nsec: int, within: bool
) -> None:
    with freeze_time(current_time):
        match = get_base_qual_match(actual_time=match_time)
        assert match.within_seconds(nsec) == within


@pytest.mark.parametrize(
    "red_score, blue_score, winner",
    [(10, 0, AllianceColor.RED), (0, 10, AllianceColor.BLUE), (10, 10, "")],
)
def test_winning_alliance_not_2015(
    red_score: int,
    blue_score: int,
    winner: AllianceColor,
) -> None:
    alliances = {
        AllianceColor.RED: MatchAlliance(
            teams=["frc1", "frc2", "frc3"],
            score=red_score,
        ),
        AllianceColor.BLUE: MatchAlliance(
            teams=["frc4", "frc5", "frc6"],
            score=blue_score,
        ),
    }
    match = Match(
        id=Match.render_key_name("2010ct", CompLevel.QM, 1, 1),
        event=ndb.Key(Event, "2010ct"),
        year=2010,
        comp_level=CompLevel.QM,
        set_number=1,
        match_number=1,
        alliances_json=json.dumps(alliances),
    )
    assert match.winning_alliance == winner


@pytest.mark.parametrize(
    "comp_level, red_score, blue_score, winner",
    [
        (CompLevel.QM, 10, 0, ""),
        (CompLevel.QF, 0, 10, ""),
        (
            CompLevel.SF,
            10,
            10,
            "",
        ),
        (
            CompLevel.F,
            15,
            10,
            AllianceColor.RED,
        ),
    ],
)
def test_winning_alliance_2015(
    comp_level: CompLevel,
    red_score: int,
    blue_score: int,
    winner: AllianceColor,
) -> None:
    alliances = {
        AllianceColor.RED: MatchAlliance(
            teams=["frc1", "frc2", "frc3"],
            score=red_score,
        ),
        AllianceColor.BLUE: MatchAlliance(
            teams=["frc4", "frc5", "frc6"],
            score=blue_score,
        ),
    }
    match = Match(
        id=Match.render_key_name("2015ct", comp_level, 1, 1),
        event=ndb.Key(Event, "2015ct"),
        year=2015,
        comp_level=comp_level,
        set_number=1,
        match_number=1,
        alliances_json=json.dumps(alliances),
    )
    assert match.winning_alliance == winner


@pytest.mark.parametrize(
    "old_ts, seconds",
    [
        ("5m6s", "306"),
        ("1m02s", "62"),
        ("10s", "10"),
        ("2m", "120"),
        ("12345", "12345"),
        ("5h", "18000"),
        ("1h2m3s", "3723"),
    ],
)
def test_youtube_videos_formatted_timestamp_conversion(
    old_ts: str, seconds: str
) -> None:
    # Test timestamp conversion with both #t= and ?t=
    match = Match(youtube_videos=["TqY324xLU4s#t=" + old_ts])
    assert match.youtube_videos_formatted == ["TqY324xLU4s?start=" + seconds]

    match = Match(youtube_videos=["TqY324xLU4s?t=" + old_ts])
    assert match.youtube_videos_formatted == ["TqY324xLU4s?start=" + seconds]


def test_youtube_videos_formatted_no_timestamp() -> None:
    # Test that nothing is changed if there is no timestamp
    match = Match(youtube_videos=["TqY324xLU4s"])
    assert match.youtube_videos_formatted == ["TqY324xLU4s"]


def test_score_breakdown_lazy_load_none() -> None:
    match = Match(id="2025miket_qm1", year=2025)
    assert match.score_breakdown is None


def test_score_breakdown_lazy_load_invalid() -> None:
    match = Match(id="2025miket_qm1", year=2025, score_breakdown_json="")
    assert match.score_breakdown is None


def test_score_breakdown_lazy_load_json_missing_colors() -> None:
    # Setup alliances for Match.has_been_played
    alliance_dict = {
        AllianceColor.RED: MatchAlliance(
            teams=["frc1", "frc2", "frc3"], score=-1, dqs=[], surrogates=[]
        ),
        AllianceColor.BLUE: MatchAlliance(
            teams=["frc4", "frc5", "frc6"], score=-1, dqs=[], surrogates=[]
        ),
    }
    score_breakdown = {}
    match = Match(
        id="2025miket_qm1",
        year=2025,
        alliances_json=json.dumps(alliance_dict),
        score_breakdown_json=json.dumps(score_breakdown),
    )
    assert match.score_breakdown is None
    assert match._score_breakdown is None


def test_score_breakdown_lazy_load_json() -> None:
    # Setup alliances for Match.has_been_played
    alliance_dict = {
        AllianceColor.RED: MatchAlliance(
            teams=["frc1", "frc2", "frc3"], score=-1, dqs=[], surrogates=[]
        ),
        AllianceColor.BLUE: MatchAlliance(
            teams=["frc4", "frc5", "frc6"], score=-1, dqs=[], surrogates=[]
        ),
    }
    score_breakdown = {AllianceColor.RED: {}, AllianceColor.BLUE: {}}
    match = Match(
        id="2025miket_qm1",
        year=2025,
        alliances_json=json.dumps(alliance_dict),
        score_breakdown_json=json.dumps(score_breakdown),
    )
    # Order here is important - first checks our empty case, second inits, third checks init
    assert match._score_breakdown is None
    assert match.score_breakdown == score_breakdown
    assert match._score_breakdown == score_breakdown


def test_score_breakdown_2025_tba_fields() -> None:
    # Setup alliances for Match.has_been_played
    # Scores need to be not -1
    alliance_dict = {
        AllianceColor.RED: MatchAlliance(
            teams=["frc1", "frc2", "frc3"], score=1, dqs=[], surrogates=[]
        ),
        AllianceColor.BLUE: MatchAlliance(
            teams=["frc4", "frc5", "frc6"], score=2, dqs=[], surrogates=[]
        ),
    }
    # Forgive me -
    score_breakdown = {
        AllianceColor.RED: {
            "autoReef": {
                "botRow": {
                    "nodeA": False,
                    "nodeB": False,
                    "nodeC": False,
                    "nodeD": False,
                    "nodeE": False,
                    "nodeF": False,
                    "nodeG": False,
                    "nodeH": False,
                    "nodeI": False,
                    "nodeJ": False,
                    "nodeK": False,
                    "nodeL": False,
                },
                "midRow": {
                    "nodeA": False,
                    "nodeB": False,
                    "nodeC": False,
                    "nodeD": False,
                    "nodeE": False,
                    "nodeF": False,
                    "nodeG": False,
                    "nodeH": False,
                    "nodeI": False,
                    "nodeJ": False,
                    "nodeK": False,
                    "nodeL": False,
                },
                "topRow": {
                    "nodeA": False,
                    "nodeB": False,
                    "nodeC": False,
                    "nodeD": False,
                    "nodeE": False,
                    "nodeF": False,
                    "nodeG": False,
                    "nodeH": False,
                    "nodeI": False,
                    "nodeJ": False,
                    "nodeK": False,
                    "nodeL": False,
                },
                "trough": 0,
            },
            "teleopReef": {
                "botRow": {
                    "nodeA": False,
                    "nodeB": False,
                    "nodeC": False,
                    "nodeD": False,
                    "nodeE": False,
                    "nodeF": False,
                    "nodeG": False,
                    "nodeH": False,
                    "nodeI": False,
                    "nodeJ": False,
                    "nodeK": False,
                    "nodeL": False,
                },
                "midRow": {
                    "nodeA": False,
                    "nodeB": False,
                    "nodeC": False,
                    "nodeD": False,
                    "nodeE": False,
                    "nodeF": False,
                    "nodeG": False,
                    "nodeH": False,
                    "nodeI": False,
                    "nodeJ": False,
                    "nodeK": False,
                    "nodeL": False,
                },
                "topRow": {
                    "nodeA": True,
                    "nodeB": False,
                    "nodeC": False,
                    "nodeD": False,
                    "nodeE": False,
                    "nodeF": False,
                    "nodeG": False,
                    "nodeH": False,
                    "nodeI": False,
                    "nodeJ": False,
                    "nodeK": False,
                    "nodeL": False,
                },
            },
        },
        AllianceColor.BLUE: {
            "autoReef": {
                "botRow": {
                    "nodeA": False,
                    "nodeB": False,
                    "nodeC": False,
                    "nodeD": False,
                    "nodeE": False,
                    "nodeF": False,
                    "nodeG": False,
                    "nodeH": False,
                    "nodeI": False,
                    "nodeJ": False,
                    "nodeK": False,
                    "nodeL": False,
                },
                "midRow": {
                    "nodeA": False,
                    "nodeB": False,
                    "nodeC": False,
                    "nodeD": False,
                    "nodeE": False,
                    "nodeF": False,
                    "nodeG": False,
                    "nodeH": False,
                    "nodeI": False,
                    "nodeJ": False,
                    "nodeK": False,
                    "nodeL": False,
                },
                "topRow": {
                    "nodeA": False,
                    "nodeB": False,
                    "nodeC": False,
                    "nodeD": False,
                    "nodeE": False,
                    "nodeF": True,
                    "nodeG": False,
                    "nodeH": False,
                    "nodeI": False,
                    "nodeJ": False,
                    "nodeK": False,
                    "nodeL": True,
                },
            },
            "teleopReef": {
                "botRow": {
                    "nodeA": False,
                    "nodeB": False,
                    "nodeC": True,
                    "nodeD": True,
                    "nodeE": False,
                    "nodeF": False,
                    "nodeG": False,
                    "nodeH": False,
                    "nodeI": False,
                    "nodeJ": False,
                    "nodeK": False,
                    "nodeL": False,
                },
                "midRow": {
                    "nodeA": True,
                    "nodeB": True,
                    "nodeC": True,
                    "nodeD": True,
                    "nodeE": False,
                    "nodeF": False,
                    "nodeG": False,
                    "nodeH": False,
                    "nodeI": False,
                    "nodeJ": False,
                    "nodeK": True,
                    "nodeL": True,
                },
                "topRow": {
                    "nodeA": False,
                    "nodeB": True,
                    "nodeC": True,
                    "nodeD": True,
                    "nodeE": True,
                    "nodeF": True,
                    "nodeG": True,
                    "nodeH": True,
                    "nodeI": True,
                    "nodeJ": True,
                    "nodeK": True,
                    "nodeL": True,
                },
            },
        },
    }
    expected = {
        AllianceColor.RED: {
            "autoReef": {
                "tba_botRowCount": 0,
                "tba_midRowCount": 0,
                "tba_topRowCount": 0,
            },
            "teleopReef": {
                "tba_botRowCount": 0,
                "tba_midRowCount": 0,
                "tba_topRowCount": 1,
            },
        },
        AllianceColor.BLUE: {
            "autoReef": {
                "tba_botRowCount": 0,
                "tba_midRowCount": 0,
                "tba_topRowCount": 2,
            },
            "teleopReef": {
                "tba_botRowCount": 2,
                "tba_midRowCount": 6,
                "tba_topRowCount": 11,
            },
        },
    }
    match = Match(
        id="2025miket_qm1",
        year=2025,
        alliances_json=json.dumps(alliance_dict),
        score_breakdown_json=json.dumps(score_breakdown),
    )
    computed_score_breakdown = none_throws(match.score_breakdown)
    for color in expected:
        for peroid in expected[color]:
            for tba_key in expected[color][peroid]:
                expected_value = expected[color][peroid][tba_key]
                actual_value = computed_score_breakdown[color][peroid][tba_key]
                assert_string = f"{color}/{peroid}/{tba_key} expected {expected_value} got {actual_value}"
                assert expected_value == actual_value, assert_string


def test_practice_match() -> None:
    Event(
        id="2026nysu",
        event_short="nysu",
        year=2026,
        event_type_enum=EventType.REGIONAL,
        playoff_type=PlayoffType.DOUBLE_ELIM_8_TEAM,
    ).put()
    match = Match(
        id="2026nysu_pm3",
        event=ndb.Key(Event, "2026nysu"),
        year=2026,
        comp_level=CompLevel.PM,
        set_number=1,
        match_number=3,
        alliances_json=json.dumps(
            {
                AllianceColor.RED: MatchAlliance(teams=["frc1"], score=-1),
                AllianceColor.BLUE: MatchAlliance(teams=["frc2"], score=-1),
            }
        ),
    )

    assert match.key_name == "2026nysu_pm3"
    assert match.verbose_name == "Practice 3"
    assert match.short_name == "P3"
    assert match.full_name == "Practice"
    assert match.has_been_played is False
    assert match.play_order < get_base_qual_match().play_order


def test_verbose_name_display_name() -> None:
    match = get_base_qual_match(display_name="Custom Match Name")
    assert match.verbose_name == "Custom Match Name"


def test_verbose_name_double_elim_4_team_unknown_set() -> None:
    event = Event(
        id="2024ct",
        event_short="ct",
        year=2024,
        event_type_enum=EventType.REGIONAL,
        playoff_type=PlayoffType.DOUBLE_ELIM_4_TEAM,
    )
    event.put()
    # set_number=99 is not part of the 4-team bracket
    match = Match(
        id="2024ct_sf99m1",
        event=ndb.Key(Event, "2024ct"),
        year=2024,
        comp_level=CompLevel.SF,
        set_number=99,
        match_number=1,
    )
    assert match.verbose_name == "Playoff Match ?"


def test_prediction_and_schedule_error_unset() -> None:
    match = get_base_qual_match(actual_time=None, predicted_time=None, time=None)
    assert match.prediction_error_str is None
    assert match.schedule_error_str is None

    only_actual = get_base_qual_match(actual_time=datetime(2019, 3, 1, 6, 0, 5))
    assert only_actual.prediction_error_str is None
    assert only_actual.schedule_error_str is None


def test_winning_alliance_tie_einstein_round_robin() -> None:
    Event(
        id="2019cmptx",
        year=2019,
        event_short="cmptx",
        event_type_enum=EventType.CMP_FINALS,
        playoff_type=PlayoffType.ROUND_ROBIN_6_TEAM,
    ).put()
    alliances = {
        AllianceColor.RED: MatchAlliance(teams=["frc1", "frc2", "frc3"], score=10),
        AllianceColor.BLUE: MatchAlliance(teams=["frc4", "frc5", "frc6"], score=10),
    }
    match = Match(
        id="2019cmptx_sf1m1",
        event=ndb.Key(Event, "2019cmptx"),
        year=2019,
        comp_level=CompLevel.SF,
        set_number=1,
        match_number=1,
        alliances_json=json.dumps(alliances),
    )
    # Round robin ties stand; no tiebreaker is applied
    assert match.winning_alliance == ""
    assert match.losing_alliance == ""


def test_score_breakdown_2025_missing_reef_periods() -> None:
    alliance_dict = {
        AllianceColor.RED: MatchAlliance(
            teams=["frc1", "frc2", "frc3"], score=1, dqs=[], surrogates=[]
        ),
        AllianceColor.BLUE: MatchAlliance(
            teams=["frc4", "frc5", "frc6"], score=2, dqs=[], surrogates=[]
        ),
    }
    score_breakdown = {
        AllianceColor.RED: {
            "autoReef": {
                "botRow": {"nodeA": True, "nodeB": False},
                "midRow": {"nodeA": True, "nodeB": True},
                "topRow": {},
            },
        },
        AllianceColor.BLUE: {},
    }
    match = Match(
        id="2025miket_qm1",
        year=2025,
        alliances_json=json.dumps(alliance_dict),
        score_breakdown_json=json.dumps(score_breakdown),
    )
    computed = none_throws(match.score_breakdown)
    assert computed[AllianceColor.RED]["autoReef"]["tba_botRowCount"] == 1
    assert computed[AllianceColor.RED]["autoReef"]["tba_midRowCount"] == 2
    assert computed[AllianceColor.RED]["autoReef"]["tba_topRowCount"] == 0
    assert "teleopReef" not in computed[AllianceColor.RED]
    assert computed[AllianceColor.BLUE] == {}


def _played_match(
    key: str, year: int, red_score: int, blue_score: int, breakdown: dict
) -> Match:
    alliance_dict = {
        AllianceColor.RED: MatchAlliance(
            teams=["frc1", "frc2", "frc3"], score=red_score, dqs=[], surrogates=[]
        ),
        AllianceColor.BLUE: MatchAlliance(
            teams=["frc4", "frc5", "frc6"], score=blue_score, dqs=[], surrogates=[]
        ),
    }
    event_key, match_short = key.split("_")
    level = "qm" if match_short.startswith("qm") else "sf"
    return Match(
        id=key,
        event=ndb.Key(Event, event_key),
        year=year,
        comp_level=level,
        set_number=1,
        match_number=1,
        alliances_json=json.dumps(alliance_dict),
        score_breakdown_json=json.dumps(breakdown),
    )


def test_score_breakdown_2016_rp() -> None:
    match = _played_match(
        "2016nyny_qm1",
        2016,
        10,
        5,
        {
            "red": {"teleopDefensesBreached": True, "teleopTowerCaptured": True},
            "blue": {},
        },
    )
    breakdown = none_throws(match.score_breakdown)
    assert breakdown[AllianceColor.RED]["tba_rpEarned"] == 4
    assert breakdown[AllianceColor.BLUE]["tba_rpEarned"] == 0


def test_score_breakdown_2017_rp_tie() -> None:
    match = _played_match(
        "2017nyny_qm1",
        2017,
        5,
        5,
        {
            "red": {"kPaRankingPointAchieved": True, "rotorRankingPointAchieved": True},
            "blue": {},
        },
    )
    breakdown = none_throws(match.score_breakdown)
    assert breakdown[AllianceColor.RED]["tba_rpEarned"] == 3
    assert breakdown[AllianceColor.BLUE]["tba_rpEarned"] == 1


def test_score_breakdown_2017_playoff_no_rp() -> None:
    match = _played_match("2017nyny_sf1m1", 2017, 10, 5, {"red": {}, "blue": {}})
    breakdown = none_throws(match.score_breakdown)
    assert breakdown[AllianceColor.RED]["tba_rpEarned"] is None
    assert breakdown[AllianceColor.BLUE]["tba_rpEarned"] is None


def test_score_breakdown_2020_tba_fields() -> None:
    match = _played_match(
        "2020nyny_qm1",
        2020,
        10,
        5,
        {
            "red": {
                "shieldEnergizedRankingPoint": True,
                "stage3Activated": False,
                "endgameRobot1": "Hang",
                "endgameRobot2": "Park",
                "endgameRobot3": "Hang",
            },
            "blue": {
                "shieldEnergizedRankingPoint": True,
                "stage3Activated": True,
            },
        },
    )
    breakdown = none_throws(match.score_breakdown)
    assert (
        breakdown[AllianceColor.RED]["tba_shieldEnergizedRankingPointFromFoul"] is True
    )
    assert breakdown[AllianceColor.RED]["tba_numRobotsHanging"] == 2
    assert (
        breakdown[AllianceColor.BLUE]["tba_shieldEnergizedRankingPointFromFoul"]
        is False
    )
    assert breakdown[AllianceColor.BLUE]["tba_numRobotsHanging"] == 0


def test_verbose_name_double_elim_8_team_unknown_set() -> None:
    Event(
        id="2023ct",
        event_short="ct",
        year=2023,
        event_type_enum=EventType.REGIONAL,
        playoff_type=PlayoffType.DOUBLE_ELIM_8_TEAM,
    ).put()
    match = Match(
        id="2023ct_qf1m1",
        event=ndb.Key(Event, "2023ct"),
        year=2023,
        comp_level=CompLevel.QF,
        set_number=1,
        match_number=1,
    )
    assert match.verbose_name == "Playoff Match ?"


def test_verbose_name_best_of_three() -> None:
    Event(
        id="2019ct",
        event_short="ct",
        year=2019,
        event_type_enum=EventType.REGIONAL,
        playoff_type=PlayoffType.BRACKET_8_TEAM,
    ).put()
    match = Match(
        id="2019ct_sf2m3",
        event=ndb.Key(Event, "2019ct"),
        year=2019,
        comp_level=CompLevel.SF,
        set_number=2,
        match_number=3,
    )
    assert match.verbose_name == "Semis 2 Match 3"


def test_match_details_url() -> None:
    match = Match(
        id="2019ct_qm1",
        event=ndb.Key(Event, "2019ct"),
        comp_level=CompLevel.QM,
        set_number=1,
        match_number=1,
    )
    assert match.details_url == "/match/2019ct_qm1"


def test_unavailable_youtube_videos_hidden() -> None:
    match = get_base_qual_match(
        youtube_videos=["aGone000000?t=30", "bLive000000"],
        unavailable_youtube_videos=["aGone000000"],
    )
    assert match.has_video
    assert match.videos == [{"type": "youtube", "key": "bLive000000"}]

    match = get_base_qual_match(
        youtube_videos=["aGone000000"], unavailable_youtube_videos=["aGone000000"]
    )
    assert not match.has_video
    assert match.videos == []
