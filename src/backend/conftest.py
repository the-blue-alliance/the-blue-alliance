import time
from concurrent import futures
from pathlib import Path
from typing import Callable, Generator, List, Sequence, Tuple

import pytest
from freezegun import api as freezegun_api
from google.appengine.api import apiproxy_rpc
from google.appengine.api import datastore_types
from google.appengine.ext import ndb, testbed

from backend.common.context_cache import context_cache
from backend.common.logging import logging_context
from backend.common.models.cached_query_result import CachedQueryResult
from backend.common.profiler import trace_context
from backend.common.run_after_response import response_context
from backend.common.storage.clients.cloudstorage.stub_dispatcher import (
    dispatch as dispatch_gcs_stub,
)
from backend.tests.json_data_importer import JsonDataImporter

# Directory containing index.yaml
SRC_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def clear_request_contexts() -> Generator[None, None, None]:
    _clear_request_contexts()
    yield
    _clear_request_contexts()


def _clear_request_contexts() -> None:
    if hasattr(logging_context, "request"):
        del logging_context.request
    if hasattr(trace_context, "request"):
        del trace_context.request
    if hasattr(response_context, "request"):
        del response_context.request


@pytest.fixture(autouse=True)
def drain_gae_rpc_thread_pool(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Generator:
    max_concurrent = apiproxy_rpc._MAX_CONCURRENT_API_CALLS
    thread_pool = futures.ThreadPoolExecutor(
        max_concurrent, thread_name_prefix=f"ApiProxyThreadPool:{request.node.name}"
    )
    monkeypatch.setattr(apiproxy_rpc, "_THREAD_POOL", thread_pool)
    yield

    # This thread pool can leave work dangling after the test session
    # is done, which can cause pytest to hang.
    # So we add this fixture to manually shut it down
    thread_pool.shutdown(cancel_futures=True)


@pytest.fixture(autouse=True)
def init_test_marker_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TBA_UNIT_TEST", "true")


@pytest.fixture(autouse=True)
def clear_context_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(context_cache, "CACHE_DATA", {})


@pytest.fixture(autouse=True)
def bypass_first_event_start_dates(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    if (
        "no_bypass_first_event_start_dates" in request.keywords
        or "no_bypass_event_start_dates" in request.keywords
    ):
        return
    from backend.common.helpers.season_helper import SeasonHelper

    monkeypatch.setattr(
        SeasonHelper,
        "get_first_event_start_date",
        classmethod(lambda cls, year: None),
    )


@pytest.fixture(autouse=True)
def clear_auth_key_cache() -> None:
    from backend.api.handlers.decorators import (
        auth_key_cache,
        etag_304_cache,
        etag_deps_persisted_cache,
        key_does_not_exist_cache,
        key_exists_cache,
    )

    auth_key_cache.clear()
    key_exists_cache.clear()
    key_does_not_exist_cache.clear()
    etag_304_cache.clear()
    etag_deps_persisted_cache.clear()


@pytest.fixture()
def gae_testbed() -> Generator[testbed.Testbed, None, None]:
    tb = testbed.Testbed()
    tb.activate()
    yield tb
    tb.deactivate()


@pytest.fixture()
def ndb_stub(
    gae_testbed: testbed.Testbed,
    memcache_stub,
    monkeypatch: pytest.MonkeyPatch,
) -> testbed.datastore_file_stub.DatastoreFileStub:
    # Raise NeedIndexError for queries that index.yaml doesn't cover, as production
    # does. With require_indexes on, the stub reads index.yaml but never writes it.
    gae_testbed.init_datastore_v3_stub(require_indexes=True, root_path=str(SRC_ROOT))

    # monkeypatch the ndb library to work with freezegun
    fake_datetime = getattr(freezegun_api, "FakeDatetime")
    v = getattr(datastore_types, "_VALIDATE_PROPERTY_VALUES", {})
    v[fake_datetime] = datastore_types.ValidatePropertyNothing
    monkeypatch.setattr(datastore_types, "_VALIDATE_PROPERTY_VALUES", v)

    p = getattr(datastore_types, "_PACK_PROPERTY_VALUES", {})
    p[fake_datetime] = datastore_types.PackDatetime
    monkeypatch.setattr(datastore_types, "_PACK_PROPERTY_VALUES", p)

    stub = gae_testbed.get_stub(testbed.DATASTORE_SERVICE_NAME)
    return stub


@pytest.fixture()
def taskqueue_stub(
    gae_testbed: testbed.Testbed,
) -> testbed.taskqueue_stub.TaskQueueServiceStub:
    gae_testbed.init_taskqueue_stub(root_path="src/")
    return gae_testbed.get_stub(testbed.TASKQUEUE_SERVICE_NAME)


@pytest.fixture()
def urlfetch_stub(
    gae_testbed: testbed.Testbed,
) -> testbed.urlfetch_stub.URLFetchServiceStub:
    gae_testbed.init_urlfetch_stub()
    return gae_testbed.get_stub(testbed.URLFETCH_SERVICE_NAME)


@pytest.fixture()
def memcache_stub(
    gae_testbed: testbed.Testbed,
    monkeypatch: pytest.MonkeyPatch,
) -> testbed.memcache_stub.MemcacheServiceStub:
    gae_testbed.init_memcache_stub()
    stub = gae_testbed.get_stub(testbed.MEMCACHE_SERVICE_NAME)
    monkeypatch.setattr(stub, "_gettime", lambda: time.time())
    return stub


@pytest.fixture()
def blobstorage_stub(
    gae_testbed: testbed.Testbed,
) -> testbed.blobstore_stub.BlobstoreServiceStub:
    gae_testbed.init_blobstore_stub()
    return gae_testbed.get_stub(testbed.BLOBSTORE_SERVICE_NAME)


@pytest.fixture()
def gcs_stub(
    gae_testbed: testbed.Testbed,
    ndb_stub: testbed.datastore_file_stub.DatastoreFileStub,
    memcache_stub,
    urlfetch_stub: testbed.urlfetch_stub.URLFetchServiceStub,
):
    gae_testbed.init_blobstore_stub()

    def is_gcs(url: str) -> bool:
        if "/_ah/gcs/" in url:
            return True
        return False

    def fetch_gcs(
        url,
        payload,
        method,
        headers,
        request,
        response,
        follow_redirects,
        deadline,
        validate_certificate,
    ):
        stub_response = dispatch_gcs_stub(
            method, {h.Key: h.Value for h in headers}, url, payload
        )
        response.StatusCode = stub_response.status_code
        for header_key, header_value in stub_response.headers.items():
            response.header.add(Key=header_key, Value=str(header_value))
        response.Content = (
            stub_response.content
            if isinstance(stub_response.content, bytes)
            else stub_response.content.encode("utf-8")
        )

    urlfetch_stub._urlmatchers_to_fetch_functions.append((is_gcs, fetch_gcs))


@pytest.fixture(autouse=True)
def ndb_context(ndb_stub):
    # Clear NDB context cache before each test to prevent async operation pollution
    ctx = ndb.get_context()
    if hasattr(ctx, "clear_cache"):
        ctx.clear_cache()
    yield
    # After test completes, ensure all pending operations are flushed
    if hasattr(ctx, "flush"):
        ctx.flush()


@pytest.fixture()
def test_data_importer(ndb_stub) -> JsonDataImporter:
    return JsonDataImporter()


def clear_cached_queries() -> None:
    ndb.delete_multi(CachedQueryResult.query().fetch(keys_only=True))


@pytest.fixture()
def run_deferred_tasks(
    taskqueue_stub: testbed.taskqueue_stub.TaskQueueServiceStub,
) -> Callable[..., int]:
    """
    Runs every task currently in the task queue stub (deferred payloads), in
    order, and returns how many ran. Tasks enqueued while running are picked
    up too. Use it to exercise work that handlers hand off with defer_safe.
    """
    from backend.common.helpers.deferred import run_from_task

    def _run(queue_names: Sequence[str] = ("default", "notifications")) -> int:
        ran = 0
        while True:
            tasks = taskqueue_stub.get_filtered_tasks(queue_names=list(queue_names))
            if not tasks:
                return ran
            # Snapshot then flush, so a task that enqueues more work is not
            # re-run and the newly enqueued ones are picked up next loop
            for queue_name in queue_names:
                taskqueue_stub.FlushQueue(queue_name)
            for task in tasks:
                run_from_task(task)
                ran += 1

    return _run


@pytest.fixture()
def sent_result_emails(monkeypatch: pytest.MonkeyPatch) -> List[Tuple[str, str, str]]:
    """Captures (to, subject, body) for every suggestion-result email."""
    from backend.common.helpers.outgoing_notification_helper import (
        OutgoingNotificationHelper,
    )

    sent: List[Tuple[str, str, str]] = []
    monkeypatch.setattr(
        OutgoingNotificationHelper,
        "send_suggestion_result_email",
        classmethod(
            lambda cls, to, subject, email_body: sent.append((to, subject, email_body))
        ),
    )
    return sent


@pytest.fixture()
def sent_admin_alerts(monkeypatch: pytest.MonkeyPatch) -> List[Tuple[str, str]]:
    """Captures (subject, body) for every admin alert email."""
    from backend.common.helpers.outgoing_notification_helper import (
        OutgoingNotificationHelper,
    )

    sent: List[Tuple[str, str]] = []
    monkeypatch.setattr(
        OutgoingNotificationHelper,
        "send_admin_alert_email",
        classmethod(
            lambda cls, subject, email_body: sent.append((subject, email_body))
        ),
    )
    return sent


@pytest.fixture()
def sent_slack_alerts(monkeypatch: pytest.MonkeyPatch) -> List[Tuple[str, str]]:
    """Captures (webhook_url, body) for every Slack alert, with a hook configured."""
    from backend.common.helpers.outgoing_notification_helper import (
        OutgoingNotificationHelper,
    )
    from backend.common.sitevars.slack_hook_urls import SlackHookUrls

    sent: List[Tuple[str, str]] = []
    monkeypatch.setattr(
        SlackHookUrls, "url_for", staticmethod(lambda channel: "http://hook")
    )
    monkeypatch.setattr(
        OutgoingNotificationHelper,
        "send_slack_alert",
        classmethod(
            lambda cls, url, body, attachment_list=None: sent.append((url, body))
        ),
    )
    return sent
