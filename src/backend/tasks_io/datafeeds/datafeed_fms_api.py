import datetime
import json
import logging
from typing import Any, Dict, Generator, List, Optional, Set, Tuple

from flask import has_request_context, request
from google.appengine.ext import ndb

from backend.common.consts.event_sync_type import EventSyncType
from backend.common.consts.event_type import EventType
from backend.common.datafeeds.parsers.parser_base import (
    ParserBase,
    TParsedResponse,
    TParserInput,
)
from backend.common.frc_api import FRCAPI
from backend.common.frc_api.frc_api import TScoreDetailReturn
from backend.common.frc_api.types import (
    AllianceListModelV2,
    ApiIndexModelV2,
    AwardAssignmentListModelV2,
    DistrictRankingListModelV2,
    EventRankingListModelV2,
    EventScheduleHybridModelV2,
    RegionalRankingTeamDetailListModelV31,
    ScheduleListModelV31,
    SeasonDistrictListModelV2,
    SeasonEventListModelV31,
    SeasonEventListModelV33,
    SeasonTeamListModelV2,
    TeamAvatarListingsModelV2,
)
from backend.common.memcache_models.event_sync_status_memcache import (
    EventSyncStatusMemcache,
)
from backend.common.models.alliance import EventAlliance
from backend.common.models.award import Award
from backend.common.models.district import District
from backend.common.models.district_advancement import (
    ApiDistrictRankingTeamData,
    DistrictAdvancement,
)
from backend.common.models.district_team import DistrictTeam
from backend.common.models.event import Event
from backend.common.models.event_ranking import EventRanking
from backend.common.models.event_team import EventTeam
from backend.common.models.keys import DistrictKey, EventKey, TeamKey, Year
from backend.common.models.match import Match
from backend.common.models.media import Media
from backend.common.models.regional_pool_advancement import RegionalPoolAdvancement
from backend.common.models.robot import Robot
from backend.common.models.team import Team
from backend.common.profiler import Span
from backend.common.sitevars.apistatus_fmsapi_down import ApiStatusFMSApiDown
from backend.common.tasklets import typed_tasklet
from backend.common.urlfetch import TypedURLFetchResult, URLFetchResult
from backend.tasks_io.datafeeds.parsers.fms_api.fms_api_awards_parser import (
    FMSAPIAwardsParser,
)
from backend.tasks_io.datafeeds.parsers.fms_api.fms_api_district_list_parser import (
    FMSAPIDistrictListParser,
)
from backend.tasks_io.datafeeds.parsers.fms_api.fms_api_district_rankings_parser import (
    FMSAPIDistrictRankingsParser,
    TParsedDistrictRankings,
)
from backend.tasks_io.datafeeds.parsers.fms_api.fms_api_event_alliances_parser import (
    FMSAPIEventAlliancesParser,
)
from backend.tasks_io.datafeeds.parsers.fms_api.fms_api_event_list_parser import (
    FMSAPIEventListParser,
)
from backend.tasks_io.datafeeds.parsers.fms_api.fms_api_event_rankings_parser import (
    FMSAPIEventRankingsParser,
)
from backend.tasks_io.datafeeds.parsers.fms_api.fms_api_match_parser import (
    FMSAPIHybridScheduleParser,
    FMSAPIMatchDetailsParser,
    FMSAPIPracticeScheduleParser,
)
from backend.tasks_io.datafeeds.parsers.fms_api.fms_api_regional_rankings_parser import (
    FMSAPIRegionalRankingsParser,
    TParsedRegionalAdvancement,
)
from backend.tasks_io.datafeeds.parsers.fms_api.fms_api_root_parser import (
    FMSAPIRootParser,
    RootInfo,
)
from backend.tasks_io.datafeeds.parsers.fms_api.fms_api_team_avatar_parser import (
    FMSAPITeamAvatarParser,
)
from backend.tasks_io.datafeeds.parsers.fms_api.fms_api_team_details_parser import (
    FMSAPITeamDetailsParser,
)


class DatafeedFMSAPI:
    SUBDIV_TO_DIV = {  # 2015, 2016
        "arc": "arte",
        "cars": "gaca",
        "carv": "cuca",
        "cur": "cuca",
        "gal": "gaca",
        "hop": "neho",
        "new": "neho",
        "tes": "arte",
    }

    SUBDIV_TO_DIV_2017 = {  # 2017+
        "arc": "arda",
        "cars": "cate",
        "carv": "cane",
        "cur": "cuda",
        "dal": "arda",
        "dar": "cuda",
        "gal": "garo",
        "hop": "hotu",
        "new": "cane",
        "roe": "garo",
        "tes": "cate",
        "tur": "hotu",
    }

    def __init__(
        self,
        sim_time: Optional[datetime.datetime] = None,
        sim_api_version: Optional[str] = None,
        save_response: bool = False,
    ) -> None:
        self.api = FRCAPI(
            sim_time=sim_time,
            sim_api_version=sim_api_version,
            save_response=save_response,
        )

    @typed_tasklet
    def get_root_info(self) -> Generator[Any, Any, Optional[RootInfo]]:
        root_response: TypedURLFetchResult[ApiIndexModelV2] = yield self.api.root()
        return self._parse(root_response, FMSAPIRootParser())

    @typed_tasklet
    def get_team_details(
        self, year: Year, team_key: TeamKey
    ) -> Generator[
        Any, Any, Optional[Tuple[Team, Optional[DistrictTeam], Optional[Robot]]]
    ]:
        team_number = int(team_key[3:])  # everything after 'frc'
        api_response: TypedURLFetchResult[SeasonTeamListModelV2] = (
            yield self.api.team_details(year, team_number)
        )
        result = self._parse(api_response, FMSAPITeamDetailsParser(year))
        if result:
            models, _ = result
            return next(iter(models), None) if models else None
        else:
            return None

    @typed_tasklet
    def get_team_avatar(
        self, year: Year, team_key: TeamKey
    ) -> Generator[Any, Any, Tuple[List[Media], Set[ndb.Key]]]:
        team_number = int(team_key[3:])  # everything after 'frc'
        api_response: TypedURLFetchResult[TeamAvatarListingsModelV2] = (
            yield self.api.team_avatar(year, team_number)
        )
        result = self._parse(api_response, FMSAPITeamAvatarParser(year))
        if result:
            avatar_result, _ = result
            if avatar_result:
                return avatar_result
        return [], set()

    # Returns a tuple: (list(Event), list(District))
    @typed_tasklet
    def get_event_list(
        self, year: Year
    ) -> Generator[Any, Any, Tuple[List[Event], List[District]]]:
        event_list_response: TypedURLFetchResult[
            SeasonEventListModelV31 | SeasonEventListModelV33
        ] = (yield self.api.event_list(year))
        result = self._parse(event_list_response, FMSAPIEventListParser(year))
        return result or ([], [])

    # Returns a tuple: (list(Event), list(District))
    @typed_tasklet
    def get_event_details(
        self, event_key: EventKey
    ) -> Generator[Any, Any, Tuple[List[Event], List[District]]]:
        year = int(event_key[:4])
        event_short = event_key[4:]

        event = Event.get_by_id(event_key)
        api_event_short = self._get_event_short(year, event_short, event)
        event_info_response: TypedURLFetchResult[
            SeasonEventListModelV31 | SeasonEventListModelV33
        ] = (yield self.api.event_info(year, api_event_short))
        result = self._parse(
            event_info_response,
            FMSAPIEventListParser(year, short=event_short),
            event_key=event_key,
        )
        return result or ([], [])

    # Returns list of tuples (team, districtteam, robot)
    @typed_tasklet
    def get_event_teams(
        self, event_key: EventKey
    ) -> Generator[
        Any, Any, List[Tuple[Team, Optional[DistrictTeam], Optional[Robot]]]
    ]:
        year = int(event_key[:4])
        event_short = event_key[4:]
        event = Event.get_by_id(event_key)
        event_code = self._get_event_short(year, event_short, event)

        parser = FMSAPITeamDetailsParser(year)
        models: List[Tuple[Team, Optional[DistrictTeam], Optional[Robot]]] = []

        more_pages = True
        page = 1

        while more_pages:
            page_response: TypedURLFetchResult[SeasonTeamListModelV2] = (
                yield self.api.event_teams(year, event_code, page)
            )
            result = self._parse(page_response, parser, event_key=event_key)
            if result is None:
                break

            partial_models, more_pages = result
            models.extend(partial_models or [])

            page = page + 1

        return models

    @typed_tasklet
    def get_awards(self, event: Event) -> Generator[Any, Any, List[Award]]:
        awards: List[Award] = []
        # key_name requires both year and event_short to be set
        event_key_name: Optional[EventKey] = (
            event.key_name if event.year and event.event_short else None
        )

        # 8 subdivisions from 2015-2021 have awards listed under 4 divisions
        if (
            event.event_type_enum == EventType.CMP_DIVISION
            and event.year >= 2015
            and event.year < 2022
        ):
            event_team_keys = EventTeam.query(EventTeam.event == event.key).fetch(
                keys_only=True
            )
            valid_team_nums = {
                int(etk.id().split("_")[1][3:]) for etk in event_team_keys
            }

            if event.year >= 2017:
                division = self.SUBDIV_TO_DIV_2017[event.event_short]
            else:
                division = self.SUBDIV_TO_DIV[event.event_short]

            api_awards_response: TypedURLFetchResult[AwardAssignmentListModelV2] = (
                yield self.api.awards(event.year, event_code=division)
            )
            awards += (
                self._parse(
                    api_awards_response,
                    FMSAPIAwardsParser(event, valid_team_nums),
                    event_key=event_key_name,
                )
                or []
            )

        api_awards_response: TypedURLFetchResult[AwardAssignmentListModelV2] = (
            yield self.api.awards(
                event.year,
                event_code=DatafeedFMSAPI._get_event_short(
                    event.year, event.event_short, event
                ),
            )
        )
        awards += (
            self._parse(
                api_awards_response,
                FMSAPIAwardsParser(event),
                event_key=event_key_name,
            )
            or []
        )

        return awards

    @typed_tasklet
    def get_event_alliances(
        self, event_key: EventKey
    ) -> Generator[Any, Any, Optional[List[EventAlliance]]]:
        year = int(event_key[:4])
        event_short = event_key[4:]

        event = Event.get_by_id(event_key)
        api_event_short = self._get_event_short(year, event_short, event)
        api_response: TypedURLFetchResult[AllianceListModelV2] = (
            yield self.api.alliances(year, api_event_short)
        )
        return self._parse(
            api_response, FMSAPIEventAlliancesParser(), event_key=event_key
        )

    @typed_tasklet
    def get_event_rankings(
        self, event_key: EventKey
    ) -> Generator[Any, Any, Optional[List[EventRanking]]]:
        year = int(event_key[:4])
        event_short = event_key[4:]

        event = Event.get_by_id(event_key)
        api_event_short = self._get_event_short(year, event_short, event)
        api_response: TypedURLFetchResult[EventRankingListModelV2] = (
            yield self.api.rankings(year, api_event_short)
        )
        return self._parse(
            api_response, FMSAPIEventRankingsParser(year), event_key=event_key
        )

    @typed_tasklet
    def get_event_matches(
        self, event_key: EventKey
    ) -> Generator[Any, Any, List[Match]]:
        year = int(event_key[:4])
        event_short = event_key[4:]

        event = Event.get_by_id(event_key)
        hs_parser = FMSAPIHybridScheduleParser(year, event_short)
        detail_parser = FMSAPIMatchDetailsParser(year, event_short)

        api_event_short = DatafeedFMSAPI._get_event_short(year, event_short, event)
        sync_quals = event is None or event.is_sync_enabled(
            EventSyncType.EVENT_QUAL_MATCHES
        )
        sync_playoffs = event is None or event.is_sync_enabled(
            EventSyncType.EVENT_PLAYOFF_MATCHES
        )

        if sync_quals:
            qual_fetches = (
                self.api.hybrid_schedule(year, api_event_short, "qual"),
                self.api.match_scores(year, api_event_short, "qual"),
                self.api.match_schedule(year, api_event_short, "Practice"),
            )
        else:
            qual_fetches = (
                self._stub_fetch_hybrid_schedule(),
                self._stub_fetch_match_scores(),
                self._stub_fetch_hybrid_schedule(),
            )

        if sync_playoffs:
            playoff_fetches = (
                self.api.hybrid_schedule(year, api_event_short, "playoff"),
                self.api.match_scores(year, api_event_short, "playoff"),
            )
        else:
            playoff_fetches = (
                self._stub_fetch_hybrid_schedule(),
                self._stub_fetch_match_scores(),
            )

        qual_hybrid_schedule_result: EventScheduleHybridModelV2
        qual_scores_result: TScoreDetailReturn
        practice_schedule_result: ScheduleListModelV31
        playoff_hybrid_schedule_result: EventScheduleHybridModelV2
        playoff_scores_result: TScoreDetailReturn
        (
            qual_hybrid_schedule_result,
            qual_scores_result,
            practice_schedule_result,
            playoff_hybrid_schedule_result,
            playoff_scores_result,
        ) = yield (qual_fetches + playoff_fetches)

        qual_matches_merged = self._parse(
            qual_hybrid_schedule_result,
            hs_parser,
            event_key=event_key,
        )
        playoff_matches_merged = self._parse(
            playoff_hybrid_schedule_result,
            hs_parser,
            event_key=event_key,
        )

        practice_matches = (
            self._parse(
                practice_schedule_result,
                FMSAPIPracticeScheduleParser(year, event_short),
            )
            or []
        )

        # Organize matches by key
        matches_by_key = {match.key.id(): match for match in practice_matches}
        if qual_matches_merged:
            for match in qual_matches_merged[0]:
                matches_by_key[match.key.id()] = match

        remapped_playoff_matches = {}
        if playoff_matches_merged:
            for match in playoff_matches_merged[0]:
                matches_by_key[match.key.id()] = match
            remapped_playoff_matches = playoff_matches_merged[1]

        # Add details to matches based on key
        qual_details = (
            self._parse(qual_scores_result, detail_parser, event_key=event_key) or {}
        )
        playoff_details = (
            self._parse(playoff_scores_result, detail_parser, event_key=event_key) or {}
        )
        for match_key, match_details in {**qual_details, **playoff_details}.items():
            # Deal with remapped playoff matches, defaulting to the original match key
            match_key = remapped_playoff_matches.get(match_key, match_key)
            if match_key in matches_by_key:
                matches_by_key[match_key].score_breakdown_json = json.dumps(
                    match_details
                )

        return list(
            filter(
                lambda m: not FMSAPIHybridScheduleParser.is_blank_match(m),
                matches_by_key.values(),
            )
        )

    @typed_tasklet
    def get_event_team_avatars(
        self, event_key: EventKey
    ) -> Generator[Any, Any, Tuple[List[Media], Set[ndb.Key]]]:
        year = int(event_key[:4])
        event_short = event_key[4:]

        event = Event.get_by_id(event_key)
        parser = FMSAPITeamAvatarParser(year)
        api_event_short = DatafeedFMSAPI._get_event_short(year, event_short, event)
        avatars: List[Media] = []
        keys_to_delete: Set[ndb.Key] = set()

        more_pages = True
        page = 1

        while more_pages:
            avatar_result: TypedURLFetchResult[TeamAvatarListingsModelV2] = (
                yield self.api.event_team_avatars(year, api_event_short, page)
            )
            result = self._parse(avatar_result, parser, event_key=event_key)
            if result is None:
                break

            parser_result, more_pages = result
            partial_avatars, partial_keys_to_delete = parser_result or ([], {})
            avatars.extend(partial_avatars)
            keys_to_delete = keys_to_delete.union(partial_keys_to_delete)

            page = page + 1

        return avatars, keys_to_delete

    # Returns a list of districts
    @typed_tasklet
    def get_district_list(self, year: Year) -> Generator[Any, Any, List[District]]:
        district_list_response: TypedURLFetchResult[SeasonDistrictListModelV2] = (
            yield self.api.district_list(year)
        )
        result = self._parse(district_list_response, FMSAPIDistrictListParser(year))
        return result or []

    @typed_tasklet
    def get_district_rankings(
        self, district_key: DistrictKey
    ) -> Generator[Any, Any, Optional[TParsedDistrictRankings]]:
        year = int(district_key[:4])
        district_short = district_key[4:]
        advancement: DistrictAdvancement = {}
        adjustments: Dict[TeamKey, int] = {}
        api_district_rankings: Dict[TeamKey, ApiDistrictRankingTeamData] = {}
        expected_teams: Optional[int] = None
        expected_pages: Optional[int] = None

        more_pages = True
        page = 1

        parser = FMSAPIDistrictRankingsParser()
        while more_pages:
            api_result: TypedURLFetchResult[DistrictRankingListModelV2] = (
                yield self.api.district_rankings(year, district_short, page)
            )
            if api_result.content_was_truncated:
                logging.warning(
                    "Truncated district rankings for %s page %d", district_key, page
                )
                return None
            try:
                result = self._parse(api_result, parser)
            except KeyError, TypeError, ValueError:
                logging.exception(
                    "Invalid district rankings response for %s page %d",
                    district_key,
                    page,
                )
                return None
            if result is None:
                logging.warning(
                    "No district rankings for %s page %d", district_key, page
                )
                return None

            rankings_page, more_pages = result
            if expected_teams is None:
                expected_teams = rankings_page.total_teams
                expected_pages = rankings_page.total_pages
            # FIRST returns page 0 of 0 for an empty district.
            empty_page = (
                page,
                rankings_page.page_number,
                expected_teams,
                more_pages,
            ) == (1, 0, 0, False)
            if (
                (rankings_page.page_number != page and not empty_page)
                or rankings_page.total_teams != expected_teams
                or rankings_page.total_pages != expected_pages
                or not api_district_rankings.keys().isdisjoint(
                    rankings_page.api_district_rankings
                )
                or (more_pages and not rankings_page.api_district_rankings)
            ):
                logging.warning(
                    "Inconsistent district rankings for %s page %d", district_key, page
                )
                return None
            advancement.update(rankings_page.advancement)
            adjustments.update(rankings_page.adjustments)
            api_district_rankings.update(rankings_page.api_district_rankings)
            page = page + 1

        if len(api_district_rankings) != expected_teams:
            logging.warning(
                "Incomplete district rankings for %s: got %d of %s teams",
                district_key,
                len(api_district_rankings),
                expected_teams,
            )
            return None
        return TParsedDistrictRankings(
            advancement=advancement,
            adjustments=adjustments,
            api_district_rankings=api_district_rankings,
        )

    @typed_tasklet
    def get_regional_rankings(
        self, year: Year
    ) -> Generator[Any, Any, Optional[TParsedRegionalAdvancement]]:
        advancement: RegionalPoolAdvancement = {}
        adjustments: Dict[TeamKey, int] = {}

        more_pages = True
        page = 1

        parser = FMSAPIRegionalRankingsParser()
        while more_pages:
            api_result: TypedURLFetchResult[RegionalRankingTeamDetailListModelV31] = (
                yield self.api.regional_rankings(year, page)
            )
            result = self._parse(api_result, parser)
            if result is None:
                logging.warning("No regional rankings for %d page %d", year, page)
                return None

            advancement_page, more_pages = result
            advancement.update(advancement_page.advancement)
            adjustments.update(advancement_page.adjustments)
            page = page + 1

        return TParsedRegionalAdvancement(
            advancement=advancement,
            adjustments=adjustments,
        )

    @classmethod
    def _get_event_short(
        self, year: int, event_short: str, event: Optional[Event]
    ) -> str:
        if event:
            return event.first_api_code
        return Event.compute_first_api_code(year, event_short)

    def _parse(
        self,
        response: TypedURLFetchResult[TParserInput],
        parser: ParserBase[TParserInput, TParsedResponse],
        event_key: Optional[EventKey] = None,
    ) -> Optional[TParsedResponse]:
        if response.status_code == 200:
            ApiStatusFMSApiDown.set_down(False)

            if event_key and response.url:
                self._record_sync_status_success(event_key)

            with Span(f"datafeed_fmsapi_parser:{type(parser).__name__}"):
                resp_body = response.json()
                if resp_body is None:
                    return None
                return parser.parse(resp_body)

        elif response.status_code // 100 == 5 or response.status_code == 408:
            # 5XX error or 408 - something is wrong with the server or request timed out
            ApiStatusFMSApiDown.set_down(True)

        if event_key and response.url:
            self._record_sync_status_failure(event_key)

        logging.warning(
            f"Fetch for {response.url} failed; Error code {response.status_code}; {response.content}"
        )
        return None

    def _request_endpoint(self) -> Optional[str]:
        if not has_request_context():
            return None
        return request.endpoint

    def _record_sync_status_success(self, event_key: EventKey) -> None:
        endpoint = self._request_endpoint()
        if endpoint:
            EventSyncStatusMemcache(event_key).record_success(endpoint)

    def _record_sync_status_failure(self, event_key: EventKey) -> None:
        endpoint = self._request_endpoint()
        if endpoint:
            EventSyncStatusMemcache(event_key).record_failure(endpoint)

    @ndb.tasklet
    def _stub_fetch_hybrid_schedule(self):
        return URLFetchResult.mock_for_content(
            url="",
            status_code=200,
            content=json.dumps({"Schedule": []}),
        )

    @ndb.tasklet
    def _stub_fetch_match_scores(self):
        return URLFetchResult.mock_for_content(
            url="",
            status_code=200,
            content=json.dumps({"MatchScores": []}),
        )
