from unittest import mock

from freezegun import freeze_time
from google.appengine.api import taskqueue
from google.appengine.ext import testbed
from werkzeug.test import Client

from backend.common.helpers.youtube_video_checker import (
    YouTubeCheckError,
    YouTubeVideoChecker,
)
from backend.common.sitevars.google_api_secret import GoogleApiSecret


@freeze_time("2026-12-22")
def test_enqueue(
    tasks_client: Client, taskqueue_stub: testbed.taskqueue_stub.TaskQueueServiceStub
) -> None:
    with mock.patch.object(taskqueue, "add", wraps=taskqueue.add) as add_mock:
        resp = tasks_client.get("/tasks/enqueue/youtube_video_check")
    assert resp.status_code == 200
    for i, call in enumerate(add_mock.call_args_list):
        assert call.kwargs["target"] == "py3-tasks-io"
        assert call.kwargs["countdown"] == i * 60
        assert call.kwargs["retry_options"].task_retry_limit == 2
        assert call.kwargs["retry_options"].min_backoff_seconds == 300

    tasks = taskqueue_stub.get_filtered_tasks(queue_names="datafeed")
    assert len(tasks) == YouTubeVideoChecker.BUCKETS_PER_DAY
    with mock.patch.object(GoogleApiSecret, "secret_key", return_value=None):
        for task in tasks:
            assert tasks_client.get(task.url).status_code == 200


@mock.patch.object(GoogleApiSecret, "secret_key", return_value="key")
@mock.patch.object(
    YouTubeVideoChecker,
    "check_bucket",
    return_value={"checked": 9, "missing": 1, "invalid": 0},
)
def test_check(check_mock: mock.Mock, _key: mock.Mock, tasks_client: Client) -> None:
    resp = tasks_client.get("/tasks/do/youtube_video_check/5")
    assert resp.status_code == 200
    assert resp.json == {"checked": 9, "missing": 1, "invalid": 0}
    check_mock.assert_called_once_with(5)


@mock.patch.object(GoogleApiSecret, "secret_key", return_value=None)
@mock.patch.object(YouTubeVideoChecker, "check_bucket")
def test_check_without_api_key(
    check_mock: mock.Mock, _key: mock.Mock, tasks_client: Client
) -> None:
    resp = tasks_client.get("/tasks/do/youtube_video_check/5")
    assert resp.status_code == 200
    check_mock.assert_not_called()


@mock.patch.object(GoogleApiSecret, "secret_key", return_value="key")
@mock.patch.object(YouTubeVideoChecker, "check_bucket", side_effect=YouTubeCheckError)
def test_failed_check_returns_500_so_the_queue_retries(
    _check: mock.Mock, _key: mock.Mock, tasks_client: Client
) -> None:
    resp = tasks_client.get("/tasks/do/youtube_video_check/5")
    assert resp.status_code == 500


def test_unknown_bucket(tasks_client: Client) -> None:
    assert tasks_client.get("/tasks/do/youtube_video_check/64").status_code == 404


@mock.patch.object(GoogleApiSecret, "secret_key", return_value="key")
@mock.patch.object(YouTubeVideoChecker, "check_bucket")
def test_no_output_from_task_queue(
    _check: mock.Mock, _key: mock.Mock, tasks_client: Client
) -> None:
    for url in (
        "/tasks/enqueue/youtube_video_check",
        "/tasks/do/youtube_video_check/5",
    ):
        resp = tasks_client.get(url, headers={"X-Appengine-Taskname": "task"})
        assert resp.status_code == 200
        assert resp.data == b""
