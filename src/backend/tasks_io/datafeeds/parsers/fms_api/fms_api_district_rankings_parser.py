from dataclasses import dataclass
from typing import Dict, Tuple

from backend.common.frc_api.types import (
    DistrictRankingListModelV2,
)
from backend.common.models.district_advancement import (
    ApiDistrictRankingTeamData,
    DistrictAdvancement,
)
from backend.common.models.keys import TeamKey
from backend.tasks_io.datafeeds.parsers.parser_paginated import ParserPaginated


@dataclass
class TParsedDistrictRankings:
    advancement: DistrictAdvancement
    adjustments: Dict[TeamKey, int]
    api_district_rankings: Dict[TeamKey, ApiDistrictRankingTeamData]


@dataclass
class TParsedDistrictRankingsPage(TParsedDistrictRankings):
    page_number: int
    total_pages: int
    total_teams: int


class FMSAPIDistrictRankingsParser(
    ParserPaginated[DistrictRankingListModelV2, TParsedDistrictRankingsPage]
):
    def parse(
        self, response: DistrictRankingListModelV2
    ) -> Tuple[TParsedDistrictRankingsPage, bool]:
        current_page = response["pageCurrent"]
        total_pages = response["pageTotal"]

        district_ranks: DistrictAdvancement = {}
        adjustments: Dict[TeamKey, int] = {}
        api_district_rankings: Dict[TeamKey, ApiDistrictRankingTeamData] = {}

        api_ranks = response["districtRanks"] or []
        if (
            not 0 <= current_page <= total_pages
            or len(api_ranks) != response["rankingCountPage"]
        ):
            raise ValueError("Inconsistent FIRST district rankings page metadata")
        for ranking in api_ranks:
            team_key = f"frc{ranking["teamNumber"]}"
            if team_key in district_ranks:
                raise ValueError(f"Duplicate district rankings row for {team_key}")
            district_ranks[team_key] = {
                "dcmp": ranking["qualifiedDistrictCmp"],
                "cmp": ranking["qualifiedFirstCmp"],
            }

            if adjust := ranking.get("adjustmentPoints"):
                adjustments[team_key] = adjust

            api_district_rankings[team_key] = ApiDistrictRankingTeamData(
                rank=ranking["rank"],
                total_points=ranking["totalPoints"],
                team_age_points=ranking["teamAgePoints"],
                event1_code=ranking.get("event1Code"),
                event1_points=ranking.get("event1Points"),
                event2_code=ranking.get("event2Code"),
                event2_points=ranking.get("event2Points"),
                district_cmp_code=ranking.get("districtCmpCode"),
                district_cmp_points=ranking.get("districtCmpPoints"),
            )

        return (
            TParsedDistrictRankingsPage(
                advancement=district_ranks,
                adjustments=adjustments,
                api_district_rankings=api_district_rankings,
                page_number=current_page,
                total_pages=total_pages,
                total_teams=response["rankingCountTotal"],
            ),
            (current_page < total_pages),
        )
