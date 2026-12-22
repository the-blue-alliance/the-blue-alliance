import datetime
import logging
import re
import string
from collections import defaultdict
from typing import cast, TypedDict

from google.appengine.ext import ndb

from backend.common.datafeeds.datafeed_youtube import YoutubeVideoDetailsDatafeed
from backend.common.models.match import Match
from backend.common.models.unavailable_youtube_video import (
    UnavailableReason,
    UnavailableYouTubeVideo,
)


class YouTubeCheckError(Exception):
    pass


class CheckResult(TypedDict):
    checked: int
    missing: int
    invalid: int


class YouTubeVideoChecker:
    """
    Finds match videos that are gone from YouTube. Report-only: it records them
    as UnavailableYouTubeVideo and never changes a Match.

    Videos are split into buckets by the first character of their stored value.
    Each day checks a fixed set of buckets, so there is no cursor to keep and a
    bucket can be rerun safely.
    """

    # First characters a YouTube ID can have, in Datastore (byte) order
    BUCKET_STARTS: str = "".join(sorted("-_" + string.digits + string.ascii_letters))
    BUCKETS_PER_DAY = 8
    DAYS_PER_PASS: int = len(BUCKET_STARTS) // BUCKETS_PER_DAY

    API_BATCH_SIZE = 50  # The most IDs videos.list accepts

    # About 2% of videos are gone. Far more than that in one bucket means the
    # API is misbehaving, so record nothing.
    MAX_MISSING_SHARE = 0.25
    MIN_VIDEOS_FOR_SHARE = 100

    VIDEO_ID_RE: re.Pattern[str] = re.compile(r"^([A-Za-z0-9_-]{11})(?:[?&#].*)?\Z")

    @classmethod
    def buckets_for_date(cls, date: datetime.date) -> list[int]:
        offset = date.toordinal() % cls.DAYS_PER_PASS
        return list(range(offset, len(cls.BUCKET_STARTS), cls.DAYS_PER_PASS))

    @classmethod
    def check_bucket(cls, bucket: int) -> CheckResult:
        """Raises YouTubeCheckError, recording nothing, if YouTube's answer can't be trusted"""
        matches_by_video: dict[str, set[str]] = defaultdict(set)
        invalid: set[str] = set()
        for match_key, value in cls._stored_videos(bucket):
            id_match = cls.VIDEO_ID_RE.match(value)
            video_id = id_match.group(1) if id_match else value
            if not id_match:
                invalid.add(video_id)
            matches_by_video[video_id].add(match_key)

        valid = sorted(matches_by_video.keys() - invalid)
        missing = cls._missing_from_youtube(valid)
        if (
            len(valid) >= cls.MIN_VIDEOS_FOR_SHARE
            and len(missing) > len(valid) * cls.MAX_MISSING_SHARE
        ):
            raise YouTubeCheckError(
                f"Bucket {bucket}: {len(missing)} of {len(valid)} videos missing"
            )

        reasons = {video_id: UnavailableReason.INVALID_ID for video_id in invalid}
        reasons.update({video_id: UnavailableReason.NOT_FOUND for video_id in missing})
        cls._record(bucket, reasons, matches_by_video)

        result = CheckResult(
            checked=len(valid), missing=len(missing), invalid=len(invalid)
        )
        logging.info(f"YouTube video check, bucket {bucket}: {result}")
        return result

    @classmethod
    def _bucket_range(cls, bucket: int) -> tuple[str, str | None]:
        """[start, end). Together the buckets cover every string, valid ID or not."""
        start = cls.BUCKET_STARTS[bucket] if bucket > 0 else ""
        is_last = bucket == len(cls.BUCKET_STARTS) - 1
        return start, None if is_last else cls.BUCKET_STARTS[bucket + 1]

    @classmethod
    def _stored_videos(cls, bucket: int) -> list[tuple[str, str]]:
        """(match key, stored value) pairs, read from the index without loading matches"""
        start, end = cls._bucket_range(bucket)
        # The model annotates the property as list[str]; filters compare single values
        stored_value = cast(ndb.StringProperty, Match.youtube_videos)
        query = Match.query(stored_value >= start)
        if end is not None:
            query = query.filter(stored_value < end)
        # Projecting a repeated property gives one result per value
        return [
            (match.key.id(), match.youtube_videos[0])
            for match in query.iter(projection=[Match.youtube_videos])
        ]

    @classmethod
    def _missing_from_youtube(cls, video_ids: list[str]) -> set[str]:
        missing: set[str] = set()
        for i in range(0, len(video_ids), cls.API_BATCH_SIZE):
            batch = video_ids[i : i + cls.API_BATCH_SIZE]
            # Not YouTubeVideoHelper.get_video_details_batch: it returns {} for a
            # failed request, which would look like every video being gone
            found = YoutubeVideoDetailsDatafeed(batch).fetch_async().get_result()
            if found is None:
                raise YouTubeCheckError("YouTube API request failed")
            missing.update(set(batch) - found.keys())
        return missing

    @classmethod
    def _record(
        cls,
        bucket: int,
        reasons: dict[str, UnavailableReason],
        matches_by_video: dict[str, set[str]],
    ) -> None:
        def record_key(video_id: str) -> ndb.Key:
            return ndb.Key(
                UnavailableYouTubeVideo,
                UnavailableYouTubeVideo.render_key_name(video_id),
            )

        start, end = cls._bucket_range(bucket)
        query = UnavailableYouTubeVideo.query(
            UnavailableYouTubeVideo.key >= record_key(start)
        )
        if end is not None:
            query = query.filter(UnavailableYouTubeVideo.key < record_key(end))
        existing = {record.video_id: record for record in query.fetch()}

        now = datetime.datetime.now()
        to_put = []
        for video_id, reason in reasons.items():
            previous = existing.get(video_id)
            to_put.append(
                UnavailableYouTubeVideo(
                    key=record_key(video_id),
                    video_id=video_id,
                    reason=reason,
                    match_keys=sorted(matches_by_video[video_id]),
                    first_missing_at=previous.first_missing_at if previous else now,
                    last_missing_at=now,
                )
            )
        ndb.put_multi(to_put)

        # Back on YouTube, or no longer on any match
        ndb.delete_multi(
            [record.key for vid, record in existing.items() if vid not in reasons]
        )
