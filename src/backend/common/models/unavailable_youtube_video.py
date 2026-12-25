import datetime

from google.appengine.ext import ndb

from backend.common.consts.string_enum import StrEnum


class UnavailableReason(StrEnum):
    INVALID_ID = "invalid_id"
    NOT_FOUND = "not_found"


class UnavailableYouTubeVideo(ndb.Model):
    """
    A video on one or more matches that YouTube no longer returns, or whose
    stored value isn't a YouTube video ID. Written by YouTubeVideoChecker.
    """

    # One missing result can be a YouTube glitch, so confirm on a later pass
    CONFIRM_AFTER = datetime.timedelta(days=3)

    KEY_PREFIX = "youtube_"

    # The YouTube ID, or the raw stored value if it isn't a valid ID
    video_id: str = ndb.StringProperty(required=True, indexed=False)
    reason: str = ndb.StringProperty(
        required=True, indexed=False, choices=list(UnavailableReason)
    )
    match_keys: list[str] = ndb.StringProperty(repeated=True, indexed=False)
    first_missing_at: datetime.datetime = ndb.DateTimeProperty(
        required=True, indexed=False
    )
    last_missing_at: datetime.datetime = ndb.DateTimeProperty(
        required=True, indexed=False
    )

    @classmethod
    def render_key_name(cls, video_id: str) -> str:
        return f"{cls.KEY_PREFIX}{video_id}"

    @property
    def is_confirmed(self) -> bool:
        # An invalid ID can't start working, so it needs no second check
        return (
            self.reason == UnavailableReason.INVALID_ID
            or self.last_missing_at - self.first_missing_at >= self.CONFIRM_AFTER
        )
