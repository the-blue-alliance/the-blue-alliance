import datetime
from unittest import mock

import pytest
from freezegun import freeze_time
from google.appengine.ext import ndb
from pyre_extensions import none_throws

from backend.common.consts.comp_level import CompLevel
from backend.common.futures import InstantFuture
from backend.common.helpers import youtube_video_checker
from backend.common.helpers.tbans_helper import TBANSHelper
from backend.common.helpers.youtube_video_checker import (
    YouTubeCheckError,
    YouTubeVideoChecker,
)
from backend.common.manipulators import match_manipulator
from backend.common.models.event import Event
from backend.common.models.match import Match
from backend.common.models.unavailable_youtube_video import (
    UnavailableReason,
    UnavailableYouTubeVideo,
)

A_BUCKET: int = YouTubeVideoChecker.BUCKET_STARTS.index("a")


@pytest.fixture(autouse=True)
def auto_add_ndb_context(ndb_context) -> None:
    pass


@pytest.fixture
def youtube():
    """Fake YouTube: `available` holds the live videos; requests past `fail_after` fail"""
    fake = mock.Mock(available=set(), fail_after=None, requests=[])

    def datafeed(video_ids):
        fake.requests.append(list(video_ids))
        failed = fake.fail_after is not None and len(fake.requests) > fake.fail_after
        found = None if failed else fake.available & set(video_ids)
        return mock.Mock(fetch_async=lambda: InstantFuture(found))

    with mock.patch.object(
        youtube_video_checker, "YoutubeVideoIdsDatafeed", side_effect=datafeed
    ):
        yield fake


def put_match(number: int, videos: list[str]) -> str:
    key_name = f"2011ut_qm{number}"
    Match(
        id=key_name,
        event=ndb.Key(Event, "2011ut"),
        year=2011,
        comp_level=CompLevel.QM,
        set_number=1,
        match_number=number,
        alliances_json="{}",
        youtube_videos=videos,
    ).put()
    return key_name


def get_record(video_id: str) -> UnavailableYouTubeVideo | None:
    return UnavailableYouTubeVideo.get_by_id(
        UnavailableYouTubeVideo.render_key_name(video_id)
    )


def test_every_bucket_checked_once_per_pass() -> None:
    start = datetime.date(2026, 12, 22)
    buckets = [
        bucket
        for day in range(YouTubeVideoChecker.DAYS_PER_PASS)
        for bucket in YouTubeVideoChecker.buckets_for_date(
            start + datetime.timedelta(days=day)
        )
    ]
    assert sorted(buckets) == list(range(64))


def test_buckets_cover_every_stored_value(youtube) -> None:
    values = ["", " abc", "-aaaaaaaaaa", "0aaaaaaaaaa", "Zaaaaaaaaaa"]
    values += ["_aaaaaaaaaa", "aaaaaaaaaaa", "zaaaaaaaaaa", "~", "é"]
    put_match(1, values)

    seen = [
        value
        for bucket in range(64)
        for _, value in YouTubeVideoChecker._stored_videos(bucket)
    ]
    assert sorted(seen) == sorted(values)


def test_records_missing_video_without_hiding_it_yet(youtube) -> None:
    youtube.available = {"aLive000000"}
    first = put_match(1, ["aLive000000", "aGone000000"])
    second = put_match(2, ["aGone000000?t=30"])

    result = YouTubeVideoChecker.check_bucket(A_BUCKET)

    assert result == {"checked": 2, "missing": 1, "invalid": 0}
    record = get_record("aGone000000")
    assert record is not None
    assert record.reason == UnavailableReason.NOT_FOUND
    assert record.match_keys == [first, second]
    assert get_record("aLive000000") is None
    assert none_throws(Match.get_by_id(first)).youtube_videos == [
        "aLive000000",
        "aGone000000",
    ]


def test_confirmed_only_after_a_later_check(youtube, taskqueue_stub) -> None:
    put_match(1, ["aGone000000"])

    with freeze_time("2026-12-01") as clock:
        YouTubeVideoChecker.check_bucket(A_BUCKET)
        clock.tick(datetime.timedelta(hours=1))
        YouTubeVideoChecker.check_bucket(A_BUCKET)
        assert not none_throws(get_record("aGone000000")).is_confirmed

        clock.tick(datetime.timedelta(days=8))
        YouTubeVideoChecker.check_bucket(A_BUCKET)

    record = none_throws(get_record("aGone000000"))
    assert record.is_confirmed
    assert record.first_missing_at == datetime.datetime(2026, 12, 1)


def test_invalid_id_confirmed_without_asking_youtube(youtube) -> None:
    put_match(1, ["", "a b"])

    YouTubeVideoChecker.check_bucket(0)
    YouTubeVideoChecker.check_bucket(A_BUCKET)

    assert youtube.requests == []
    for value in ("", "a b"):
        record = none_throws(get_record(value))
        assert record.reason == UnavailableReason.INVALID_ID
        assert record.is_confirmed


def test_record_cleared_when_video_returns(youtube) -> None:
    put_match(1, ["aGone000000"])
    YouTubeVideoChecker.check_bucket(A_BUCKET)
    assert get_record("aGone000000") is not None

    youtube.available = {"aGone000000"}
    YouTubeVideoChecker.check_bucket(A_BUCKET)
    assert get_record("aGone000000") is None


def test_only_clears_records_in_its_own_bucket(youtube) -> None:
    put_match(1, ["bGone000000"])
    YouTubeVideoChecker.check_bucket(A_BUCKET + 1)

    YouTubeVideoChecker.check_bucket(A_BUCKET)
    assert get_record("bGone000000") is not None


def test_failed_request_records_nothing(youtube) -> None:
    put_match(1, ["aGone000000"])
    youtube.fail_after = 0

    with pytest.raises(YouTubeCheckError):
        YouTubeVideoChecker.check_bucket(A_BUCKET)
    assert UnavailableYouTubeVideo.query().count() == 0


def test_too_many_missing_records_nothing(youtube) -> None:
    videos = [f"a{i:010d}" for i in range(120)]
    put_match(1, videos)
    youtube.available = set(videos[:80])

    with pytest.raises(YouTubeCheckError):
        YouTubeVideoChecker.check_bucket(A_BUCKET)
    assert UnavailableYouTubeVideo.query().count() == 0


def test_requests_at_most_50_videos_at_once(youtube) -> None:
    videos = [f"a{i:010d}" for i in range(120)]
    put_match(1, videos)
    youtube.available = set(videos)

    YouTubeVideoChecker.check_bucket(A_BUCKET)
    assert [len(request) for request in youtube.requests] == [50, 50, 20]


def test_record_cleared_when_video_removed_from_match(youtube) -> None:
    match_key = put_match(1, ["aGone000000"])
    YouTubeVideoChecker.check_bucket(A_BUCKET)

    match = none_throws(Match.get_by_id(match_key))
    match.youtube_videos = []
    match.put()
    YouTubeVideoChecker.check_bucket(A_BUCKET)
    assert get_record("aGone000000") is None


@pytest.mark.parametrize("fail_after", [1, None])
def test_failed_check_keeps_existing_records(youtube, fail_after) -> None:
    videos = [f"a{i:010d}" for i in range(120)]
    put_match(1, videos)
    youtube.available = set(videos[1:])
    YouTubeVideoChecker.check_bucket(A_BUCKET)
    before = none_throws(get_record(videos[0]))

    # Either the second request fails, or too many videos look missing
    youtube.requests.clear()
    youtube.fail_after = fail_after
    youtube.available = set(videos) if fail_after else set()
    with pytest.raises(YouTubeCheckError):
        YouTubeVideoChecker.check_bucket(A_BUCKET)
    assert UnavailableYouTubeVideo.query().fetch() == [before]


@pytest.mark.parametrize("bucket, video_id", [(0, "-Gone000000"), (63, "zGone000000")])
def test_first_and_last_bucket_records(youtube, bucket: int, video_id: str) -> None:
    put_match(1, [video_id])
    YouTubeVideoChecker.check_bucket(bucket)
    assert get_record(video_id) is not None

    YouTubeVideoChecker.check_bucket(A_BUCKET)
    assert get_record(video_id) is not None

    youtube.available = {video_id}
    YouTubeVideoChecker.check_bucket(bucket)
    assert get_record(video_id) is None


@pytest.mark.parametrize(
    "value, valid",
    [
        ("aaaaaaaaaaa", True),
        ("aaaaaaaaaaa?t=30", True),
        ("aaaaaaaaaaa#t=1m30s", True),
        ("aaaaaaaaaaa\n", False),
        ("aaaaaaaaaaaa", False),
        ("none", False),
    ],
)
def test_video_id_format(value: str, valid: bool) -> None:
    assert bool(YouTubeVideoChecker.VIDEO_ID_RE.match(value)) == valid


def check_twice() -> None:
    """Two passes, far enough apart to confirm"""
    with freeze_time("2026-12-01"):
        YouTubeVideoChecker.check_bucket(A_BUCKET)
    with freeze_time("2026-12-09"):
        YouTubeVideoChecker.check_bucket(A_BUCKET)


def test_confirmed_video_hidden_then_shown_when_it_returns(
    youtube, taskqueue_stub
) -> None:
    match_key = put_match(1, ["aGone000000?t=30", "bOther00000"])
    check_twice()

    match = none_throws(Match.get_by_id(match_key))
    assert match.unavailable_youtube_videos == ["aGone000000"]
    assert match.youtube_videos == ["aGone000000?t=30", "bOther00000"]
    assert [video["key"] for video in match.videos] == ["bOther00000"]

    youtube.available = {"aGone000000"}
    YouTubeVideoChecker.check_bucket(A_BUCKET)
    match = none_throws(Match.get_by_id(match_key))
    assert match.unavailable_youtube_videos == []
    assert len(match.videos) == 2


def test_returning_video_sends_no_notification(youtube, taskqueue_stub) -> None:
    put_match(1, ["aGone000000"])
    check_twice()
    youtube.available = {"aGone000000"}
    with mock.patch.object(match_manipulator, "defer_safe") as defer_mock:
        YouTubeVideoChecker.check_bucket(A_BUCKET)
    assert TBANSHelper.match_video not in [c.args[0] for c in defer_mock.mock_calls]


def test_other_buckets_stay_hidden(youtube, taskqueue_stub) -> None:
    match_key = put_match(1, ["aGone000000", "bGone000000"])
    match = none_throws(Match.get_by_id(match_key))
    match.unavailable_youtube_videos = ["bGone000000"]
    match.put()

    check_twice()
    match = none_throws(Match.get_by_id(match_key))
    assert match.unavailable_youtube_videos == ["aGone000000", "bGone000000"]


def test_invalid_id_not_hidden(youtube, taskqueue_stub) -> None:
    match_key = put_match(1, ["a b"])
    check_twice()
    assert none_throws(Match.get_by_id(match_key)).unavailable_youtube_videos == []
