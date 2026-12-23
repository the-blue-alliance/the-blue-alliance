from collections import defaultdict

from backend.common.models.unavailable_youtube_video import UnavailableYouTubeVideo
from backend.web.profiled_render import render_template

MAX_EVENTS = 200


def unavailable_youtube_videos() -> str:
    videos = UnavailableYouTubeVideo.query().fetch()
    confirmed = [video for video in videos if video.is_confirmed]

    videos_by_event: dict[str, list[tuple[str, UnavailableYouTubeVideo]]] = defaultdict(
        list
    )
    for video in confirmed:
        for match_key in video.match_keys:
            videos_by_event[match_key.split("_")[0]].append((match_key, video))
    events = sorted(videos_by_event.items(), key=lambda item: (-len(item[1]), item[0]))

    template_values = {
        "num_confirmed": len(confirmed),
        "num_unconfirmed": len(videos) - len(confirmed),
        "num_events": len(events),
        "events": [
            (key, sorted(rows, key=lambda row: row[0]))
            for key, rows in events[:MAX_EVENTS]
        ],
    }
    return render_template("admin/unavailable_youtube_videos.html", template_values)
