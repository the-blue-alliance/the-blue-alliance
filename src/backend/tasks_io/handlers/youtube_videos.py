import datetime

from flask import abort, Blueprint, jsonify, make_response, request, url_for
from google.appengine.api import taskqueue
from werkzeug.wrappers import Response

from backend.common.helpers.youtube_video_checker import YouTubeVideoChecker
from backend.common.sitevars.google_api_secret import GoogleApiSecret

blueprint = Blueprint("youtube_videos", __name__)


@blueprint.route("/tasks/enqueue/youtube_video_check")
def enqueue_youtube_video_check() -> Response:
    buckets = YouTubeVideoChecker.buckets_for_date(datetime.date.today())
    for i, bucket in enumerate(buckets):
        taskqueue.add(
            queue_name="datafeed",
            target="py3-tasks-io",
            url=url_for("youtube_videos.youtube_video_check", bucket=bucket),
            method="GET",
            countdown=i * 60,  # One at a time, to go easy on the instance
            # Each attempt can cost about 70 YouTube requests, so cap the retries
            retry_options=taskqueue.TaskRetryOptions(
                task_retry_limit=2, min_backoff_seconds=300
            ),
        )

    if "X-Appengine-Taskname" not in request.headers:
        return make_response(f"Enqueued YouTube video checks for buckets {buckets}")
    return make_response("")


@blueprint.route("/tasks/do/youtube_video_check/<int:bucket>")
def youtube_video_check(bucket: int) -> Response:
    if bucket >= len(YouTubeVideoChecker.BUCKET_STARTS):
        abort(404)
    if not GoogleApiSecret.secret_key():
        return make_response("No Google API key configured")

    # A YouTubeCheckError becomes a 500, so the queue retries it
    result = YouTubeVideoChecker.check_bucket(bucket)

    if "X-Appengine-Taskname" not in request.headers:
        return jsonify(result)
    return make_response("")
