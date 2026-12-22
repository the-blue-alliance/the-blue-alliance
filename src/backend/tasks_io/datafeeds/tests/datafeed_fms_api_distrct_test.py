import json
from unittest.mock import call, patch

import pytest

from backend.common.frc_api import FRCAPI
from backend.common.futures import InstantFuture
from backend.common.sitevars.fms_api_secrets import (
    ContentType as FMSApiSecretsContentType,
)
from backend.common.sitevars.fms_api_secrets import FMSApiSecrets
from backend.common.urlfetch import URLFetchResult
from backend.tasks_io.datafeeds.datafeed_fms_api import DatafeedFMSAPI
from backend.tasks_io.datafeeds.parsers.fms_api.fms_api_district_list_parser import (
    FMSAPIDistrictListParser,
)


@pytest.fixture(autouse=True)
def fms_api_secrets(ndb_stub):
    FMSApiSecrets.put(FMSApiSecretsContentType(username="zach", authkey="authkey"))


def test_get_district_list() -> None:
    response = URLFetchResult.mock_for_content(
        "https://frc-api.firstinspires.org/v3.0/2020/teams?eventCode=MIKET&page=1",
        200,
        "[]",
    )

    df = DatafeedFMSAPI()
    with (
        patch.object(
            FRCAPI, "district_list", return_value=InstantFuture(response)
        ) as mock_api,
        patch.object(FMSAPIDistrictListParser, "parse") as mock_parse,
    ):
        mock_parse.return_value = []
        df.get_district_list(2020).get_result()

    mock_api.assert_called_once_with(2020)
    mock_parse.assert_called_once_with(response.json())


def _rankings_page(
    page: int,
    teams: list[int],
    total: int,
    pages: int,
    *,
    count_on_page: int | None = None,
) -> InstantFuture:
    rows = [
        {
            "teamNumber": team,
            "rank": page,
            "totalPoints": 0,
            "teamAgePoints": 0,
            "qualifiedFirstCmp": False,
            "qualifiedDistrictCmp": False,
        }
        for team in teams
    ]
    return InstantFuture(
        URLFetchResult.mock_for_content(
            "district-rankings",
            200,
            json.dumps(
                {
                    "districtRanks": rows,
                    "pageCurrent": page,
                    "pageTotal": pages,
                    "rankingCountPage": (
                        len(rows) if count_on_page is None else count_on_page
                    ),
                    "rankingCountTotal": total,
                }
            ),
        )
    )


def test_get_empty_district_rankings() -> None:
    with patch.object(
        FRCAPI, "district_rankings", return_value=_rankings_page(0, [], 0, 0)
    ):
        result = DatafeedFMSAPI().get_district_rankings("2020ne").get_result()
    assert result is not None and result.api_district_rankings == {}


def test_get_district_rankings_paginated() -> None:
    with patch.object(
        FRCAPI,
        "district_rankings",
        side_effect=[
            _rankings_page(1, [177], 2, 2),
            _rankings_page(2, [195], 2, 2),
        ],
    ) as mock_api:
        result = DatafeedFMSAPI().get_district_rankings("2020ne").get_result()
    mock_api.assert_has_calls([call(2020, "ne", 1), call(2020, "ne", 2)])
    assert result is not None
    assert {
        team: row["rank"] for team, row in result.api_district_rankings.items()
    } == {
        "frc177": 1,
        "frc195": 2,
    }


@pytest.mark.parametrize(
    "failure",
    [
        "http",
        "invalid_json",
        "missing_metadata",
        "repeated_team",
        "duplicate_within_page",
        "wrong_page",
        "missing_team",
        "changed_page_count",
        "wrong_row_count",
    ],
)
def test_incomplete_fetch_does_not_return_partial_rankings(failure: str) -> None:
    first_page = _rankings_page(1, [177], 2, 2)
    if failure == "http":
        last_page = InstantFuture(URLFetchResult.mock_for_content("page2", 503, ""))
    elif failure == "invalid_json":
        last_page = InstantFuture(URLFetchResult.mock_for_content("page2", 200, "{"))
    elif failure == "missing_metadata":
        last_page = InstantFuture(URLFetchResult.mock_for_content("page2", 200, "{}"))
    elif failure == "repeated_team":
        last_page = _rankings_page(2, [177], 2, 2)
    elif failure == "duplicate_within_page":
        last_page = _rankings_page(2, [195, 195], 2, 2)
    elif failure == "changed_page_count":
        first_page = _rankings_page(1, [177], 2, 3)
        last_page = _rankings_page(2, [195], 2, 2)
    elif failure == "wrong_row_count":
        last_page = _rankings_page(2, [195], 2, 2, count_on_page=2)
    elif failure == "wrong_page":
        last_page = _rankings_page(3, [195], 2, 3)
    else:
        last_page = _rankings_page(2, [], 2, 2)
    with patch.object(
        FRCAPI,
        "district_rankings",
        side_effect=[first_page, last_page],
    ):
        assert DatafeedFMSAPI().get_district_rankings("2020ne").get_result() is None
