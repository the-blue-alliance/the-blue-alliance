from collections import defaultdict

from backend.common.consts.comp_level import CompLevel
from backend.common.helpers.playlist_helper import PlaylistHelper
from backend.common.models.match import Match


def test_playlist_skips_unavailable_videos(ndb_stub) -> None:
    matches = defaultdict(list)
    matches[CompLevel.QM] = [
        Match(
            youtube_videos=["aGone000000", "bLive000000?t=30"],
            unavailable_youtube_videos=["aGone000000"],
        )
    ]
    link = PlaylistHelper.generate_playlist_link("Title", matches, [CompLevel.QM])
    assert "video_ids=bLive000000&" in link
