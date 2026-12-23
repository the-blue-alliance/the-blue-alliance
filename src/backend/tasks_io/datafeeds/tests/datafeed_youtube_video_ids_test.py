import json
from unittest import mock

import pytest

from backend.common.datafeeds.datafeed_youtube import YoutubeVideoIdsDatafeed
from backend.common.futures import InstantFuture
from backend.common.sitevars.google_api_secret import GoogleApiSecret
from backend.common.urlfetch import URLFetchResult


@pytest.fixture(autouse=True)
def auto_add_ndb_context(ndb_context) -> None:
    pass


def fetch(status: int, body: object) -> set[str] | None:
    with mock.patch.object(GoogleApiSecret, "secret_key", return_value="key"):
        datafeed = YoutubeVideoIdsDatafeed(["aaaaaaaaaaa", "bbbbbbbbbbb"])
    response = URLFetchResult.mock_for_content(datafeed.url(), status, json.dumps(body))
    with mock.patch.object(datafeed, "_urlfetch", return_value=InstantFuture(response)):
        return datafeed.fetch_async().get_result()


def test_url_params() -> None:
    with mock.patch.object(GoogleApiSecret, "secret_key", return_value="key"):
        params = YoutubeVideoIdsDatafeed(["aaaaaaaaaaa", "bbbbbbbbbbb"]).url_params()
    assert params == {"part": "id", "id": "aaaaaaaaaaa,bbbbbbbbbbb"}


def test_returns_ids_found() -> None:
    assert fetch(200, {"items": [{"id": "aaaaaaaaaaa"}]}) == {"aaaaaaaaaaa"}


def test_no_videos_found() -> None:
    assert fetch(200, {"items": []}) == set()


@pytest.mark.parametrize(
    "status, body",
    [
        (403, {"error": {"code": 403}}),
        (404, {}),
        (500, {}),
        (200, None),
        (200, []),
        (200, {}),
        (200, {"items": None}),
        (200, {"items": [{"id": "aaaaaaaaaaa"}], "nextPageToken": "next"}),
    ],
)
def test_incomplete_answer_is_none(status: int, body: object) -> None:
    assert fetch(status, body) is None
