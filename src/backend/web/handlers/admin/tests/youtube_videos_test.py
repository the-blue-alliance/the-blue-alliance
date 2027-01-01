import datetime

from bs4 import BeautifulSoup
from werkzeug.test import Client

from backend.common.models.unavailable_youtube_video import (
    UnavailableReason,
    UnavailableYouTubeVideo,
)

URL = "/admin/youtube_videos/unavailable"


def put_record(
    video_id: str, reason: UnavailableReason, match_keys: list[str], days: int
) -> None:
    first = datetime.datetime(2026, 12, 1)
    UnavailableYouTubeVideo(
        id=UnavailableYouTubeVideo.render_key_name(video_id),
        video_id=video_id,
        reason=reason,
        match_keys=match_keys,
        first_missing_at=first,
        last_missing_at=first + datetime.timedelta(days=days),
    ).put()


def test_requires_admin(web_client: Client) -> None:
    assert web_client.get(URL).status_code == 401


def test_empty(web_client: Client, login_gae_admin, ndb_stub) -> None:
    resp = web_client.get(URL)
    assert resp.status_code == 200
    assert "No confirmed unavailable videos" in resp.get_data(as_text=True)


def test_lists_confirmed_videos_by_event(
    web_client: Client, login_gae_admin, ndb_stub
) -> None:
    put_record("aGone000000", UnavailableReason.NOT_FOUND, ["2011wa2_qm1"], days=8)
    put_record(
        "bGone000000", UnavailableReason.NOT_FOUND, ["2011ut_qm1", "2011ut_qm2"], days=8
    )
    put_record("", UnavailableReason.INVALID_ID, ["2019onto3_qm62"], days=0)
    put_record("cMaybe00000", UnavailableReason.NOT_FOUND, ["2012ct_qm1"], days=0)

    resp = web_client.get(URL)
    assert resp.status_code == 200
    soup = BeautifulSoup(resp.data, "html.parser")
    assert [dd.text for dd in soup.select("dl dd")] == ["3", "1", "3"]
    rows = [
        [" ".join(td.text.split()) for td in row.select("td")]
        for row in soup.select("tbody tr")
    ]
    assert rows == [
        ["2011ut", "2", "qm1 (bGone000000), qm2 (bGone000000)"],
        ["2011wa2", "1", "qm1 (aGone000000)"],
        ["2019onto3", "1", "qm62 (invalid ID: blank)"],
    ]
