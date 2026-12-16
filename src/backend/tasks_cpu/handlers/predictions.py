"""Task handlers for shadow-mode BPR match predictions on `py3-tasks-cpu`.

All `/backend-tasks-b2/enqueue/*` routes run on `py3-tasks-cpu-enqueue` (F1,
256 MB RAM), while `/backend-tasks-b2/do/*` routes run on `py3-tasks-cpu`
(B4_1G, 1 GB RAM, single instance).

IMPORTANT: `PredictionRunner` and `BPRPredictor` MUST ONLY be imported lazily
inside `/do/` handler functions so the F1 enqueue service stays lightweight on
startup.
"""

from __future__ import annotations

import datetime
import logging
import re
import uuid
from html import escape
from typing import Optional

import pytz
from flask import abort, Blueprint, make_response, request, url_for
from google.appengine.api import taskqueue
from werkzeug.wrappers import Response

from backend.common.helpers.season_helper import SeasonHelper
from backend.common.models.keys import Year
from backend.common.predictions.storage import (
    FIRST_CHECKPOINT_YEAR,
    has_season_updates_since,
    PredictionStorage,
)

blueprint = Blueprint("predictions", __name__)

PREDICTIONS_QUEUE = "predictions"
PREDICTIONS_TARGET = "py3-tasks-cpu"
_REPLAY_TZ = pytz.timezone("America/Los_Angeles")
_RUN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _max_supported_year() -> Year:
    return SeasonHelper.get_max_year() + 1


def _is_truthy_arg(name: str) -> bool:
    return request.args.get(name, "").strip().lower() in {"1", "true", "yes"}


def _response(message: str) -> Response:
    if "X-Appengine-Taskname" in request.headers:
        return make_response("")
    return make_response(escape(message))


def _enqueue_task(url: str, name: Optional[str] = None) -> bool:
    try:
        taskqueue.add(
            url=url,
            method="GET",
            target=PREDICTIONS_TARGET,
            queue_name=PREDICTIONS_QUEUE,
            name=name,
        )
        return True
    except taskqueue.TaskAlreadyExistsError, taskqueue.TombstonedTaskError:
        logging.info("Skipping duplicate predictions task %s (%s)", name, url)
        return False


def _parse_run_id() -> Optional[str]:
    raw = request.args.get("run_id")
    if not raw:
        return None
    if not _RUN_ID_RE.match(raw):
        abort(400)
    return raw


# ---- Nightly / On-Demand Clean Season Replay ---------------------------------


@blueprint.route(
    "/backend-tasks-b2/enqueue/math/predictions_season_replay",
    defaults={"year": None},
)
@blueprint.route("/backend-tasks-b2/enqueue/math/predictions_season_replay/<int:year>")
def enqueue_predictions_season_replay(year: Optional[Year]) -> Response:
    """Enqueue a clean season replay when dirty (or always with `?force=1`)."""
    target_year = year if year is not None else SeasonHelper.get_current_season()
    if target_year < FIRST_CHECKPOINT_YEAR or target_year > _max_supported_year():
        abort(400)

    force = _is_truthy_arg("force")
    if not force and not has_season_updates_since(PredictionStorage(), target_year):
        logging.info(
            "Skipping predictions_season_replay for %d: no match updates since last replay",
            target_year,
        )
        return _response(
            f"Skipped season replay for {target_year}: no updates since last replay"
        )

    url = url_for(
        "predictions.do_predictions_season_replay",
        year=target_year,
        force="1" if force else None,
    )
    task_name: Optional[str] = None
    if not force:
        today_pt = datetime.datetime.now(_REPLAY_TZ).strftime("%Y%m%d")
        task_name = f"predictions-replay-{target_year}-{today_pt}"
    enqueued = _enqueue_task(url, name=task_name)
    if not enqueued:
        return _response(
            f"Skipped clean season replay for {target_year}: already enqueued"
        )
    return _response(f"Enqueued clean season replay for {target_year}")


@blueprint.route("/backend-tasks-b2/do/math/predictions_season_replay/<int:year>")
def do_predictions_season_replay(year: Year) -> Response:
    """Run canonical clean season replay from `start_of_{year}.pkl.gz`."""
    if year < FIRST_CHECKPOINT_YEAR or year > _max_supported_year():
        abort(400)

    force = _is_truthy_arg("force")
    if not force and not has_season_updates_since(PredictionStorage(), year):
        logging.info(
            "Skipping do_predictions_season_replay for %d: no updates since last replay",
            year,
        )
        return _response(f"Skipped season replay for {year}: no updates")

    from backend.common.predictions.runner import (
        MissingCheckpointError,
        PredictionRunner,
    )

    runner = PredictionRunner()

    try:
        result = runner.run_season_replay(year)
    except MissingCheckpointError as exc:
        logging.error("predictions_season_replay skipped for %d: %s", year, exc)
        return _response(f"Skipped season replay for {year}: missing checkpoint")
    logging.info(
        "predictions_season_replay year=%d elapsed_s=%.2f skipped_empty=%s matches=%d "
        "events=%d max_payload_bytes=%d errors=%d summary=%s",
        year,
        result.elapsed_seconds,
        result.skipped_empty,
        result.matches_ingested,
        result.events_emitted,
        result.max_payload_bytes,
        result.error_count,
        result.summary_path,
    )
    return _response(
        f"Season replay {year}: matches={result.matches_ingested}, "
        f"events={result.events_emitted}, max_payload_bytes={result.max_payload_bytes}"
    )


# ---- Historical Chained Cold Rebuild -----------------------------------------


@blueprint.route(
    "/backend-tasks-b2/enqueue/math/predictions_rebuild/<int:start_year>/<int:end_year>"
)
def enqueue_predictions_rebuild(start_year: Year, end_year: Year) -> Response:
    """Start a chained 1-season-per-task historical rebuild from `start_year` to `end_year`."""
    if (
        start_year < FIRST_CHECKPOINT_YEAR
        or end_year < start_year
        or end_year > _max_supported_year()
    ):
        abort(400)

    run_id = _parse_run_id() or uuid.uuid4().hex[:12]
    url = url_for(
        "predictions.do_predictions_rebuild_season",
        year=start_year,
        end_year=end_year,
        run_id=run_id,
    )
    task_name = f"predictions-rebuild-{start_year}-{end_year}-{run_id}"
    enqueued = _enqueue_task(url, name=task_name)
    if not enqueued:
        return _response(
            f"Skipped predictions rebuild {start_year}..{end_year} "
            f"(run_id={run_id}): already enqueued"
        )
    return _response(
        f"Enqueued predictions rebuild {start_year}..{end_year} (run_id={run_id})"
    )


@blueprint.route(
    "/backend-tasks-b2/do/math/predictions_rebuild/<int:year>/<int:end_year>"
)
def do_predictions_rebuild_season(year: Year, end_year: Year) -> Response:
    """Rebuild one season and chain the next non-empty season up to `end_year`."""
    if (
        year < FIRST_CHECKPOINT_YEAR
        or end_year < year
        or end_year > _max_supported_year()
    ):
        abort(400)

    run_id = _parse_run_id()

    from backend.common.predictions.runner import (
        MissingCheckpointError,
        PredictionRunner,
    )

    runner = PredictionRunner()
    next_chain_year = (
        runner.find_next_nonempty_season(year, end_year) if year < end_year else None
    )
    next_checkpoint_year = (
        next_chain_year if next_chain_year is not None else (year + 1)
    )

    try:
        result = runner.run_rebuild_season(
            year=year,
            next_year=next_checkpoint_year,
        )
    except MissingCheckpointError as exc:
        logging.error("predictions_rebuild stopped at %d: %s", year, exc)
        return _response(f"Rebuild stopped at {year}: missing checkpoint")

    if next_chain_year is not None:
        next_url = url_for(
            "predictions.do_predictions_rebuild_season",
            year=next_chain_year,
            end_year=end_year,
            run_id=run_id,
        )
        next_name = (
            f"predictions-rebuild-{next_chain_year}-{end_year}-{run_id}"
            if run_id
            else None
        )
        _enqueue_task(next_url, name=next_name)

    logging.info(
        "predictions_rebuild year=%d end_year=%d run_id=%s elapsed_s=%.2f "
        "skipped_empty=%s matches=%d events=%d errors=%d next_checkpoint=%s "
        "chained_next=%s",
        year,
        end_year,
        run_id,
        result.elapsed_seconds,
        result.skipped_empty,
        result.matches_ingested,
        result.events_emitted,
        result.error_count,
        result.next_checkpoint_year,
        next_chain_year,
    )
    return _response(
        f"Rebuild season {year} (end={end_year}): matches={result.matches_ingested}, "
        f"events={result.events_emitted}, next_chain_year={next_chain_year}"
    )
