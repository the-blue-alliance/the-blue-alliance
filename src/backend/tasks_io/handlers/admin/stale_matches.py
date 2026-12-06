import datetime
from typing import Dict, List, Optional, Set, Tuple

from flask import abort, render_template, request

from backend.common.consts.comp_level import CompLevel, ELIM_LEVELS
from backend.common.consts.event_sync_type import EventSyncType
from backend.common.helpers.event_remapteams_helper import EventRemapTeamsHelper
from backend.common.helpers.listify import listify
from backend.common.helpers.season_helper import SeasonHelper
from backend.common.manipulators.match_manipulator import MatchManipulator
from backend.common.models.event import Event
from backend.common.models.keys import EventKey, MatchKey, Year
from backend.common.models.match import Match
from backend.common.queries.event_query import EventListQuery
from backend.common.queries.match_query import EventMatchesQuery
from backend.tasks_io.datafeeds.datafeed_fms_api import DatafeedFMSAPI

STALE_AFTER = datetime.timedelta(days=30)


def _ended_long_ago(event: Event) -> bool:
    return (
        event.end_date is not None
        and event.end_date < datetime.datetime.now() - STALE_AFTER
    )


def _is_qual(match: Match) -> bool:
    return match.comp_level == CompLevel.QM


def _is_playoff(match: Match) -> bool:
    return match.comp_level in ELIM_LEVELS


def _prunable_groups(
    event: Event, frc_matches: List[Match]
) -> Tuple[bool, bool, List[str]]:
    """
    Which match groups (quals, playoffs) can be pruned against FRC's list.

    Unofficial events aren't synced from FRC, so FRC has none of their matches.
    For official events, a group is only pruned when its sync is on and FRC
    returned at least one match for it, so a failed fetch never looks like
    "FRC dropped everything".
    """
    if not event.official:
        return True, True, []

    warnings = []
    prune_quals = prune_playoffs = True
    for label, sync_type, is_group in (
        ("qualification", EventSyncType.EVENT_QUAL_MATCHES, _is_qual),
        ("playoff", EventSyncType.EVENT_PLAYOFF_MATCHES, _is_playoff),
    ):
        ok = True
        if not event.is_sync_enabled(sync_type):
            warnings.append(f"FRC {label} sync is disabled; not pruning {label}s.")
            ok = False
        elif not any(is_group(m) for m in frc_matches):
            warnings.append(
                f"FRC returned no {label} matches (fetch failed or none exist); "
                f"not pruning {label}s."
            )
            ok = False
        if sync_type == EventSyncType.EVENT_QUAL_MATCHES:
            prune_quals = ok
        else:
            prune_playoffs = ok
    return prune_quals, prune_playoffs, warnings


def admin_stale_matches_event(event_key: EventKey) -> str:
    """
    GET previews, POST applies: update the event's matches from FRC, then
    delete matches that are unplayed and not in FRC's data. Only for events
    that ended more than 30 days ago. Practice matches are left alone.
    """
    if not Event.validate_key_name(event_key):
        abort(400)
    event = Event.get_by_id(event_key)
    if not event:
        abort(404)

    if not _ended_long_ago(event):
        return render_template(
            "admin/stale_matches_event.html",
            event=event,
            too_recent=True,
            stale_after_days=STALE_AFTER.days,
        )

    frc_matches: List[Match] = (
        DatafeedFMSAPI().get_event_matches(event_key).get_result()
    )
    frc_matches = [m for m in frc_matches if m.comp_level != CompLevel.PM]
    if event.remap_teams:
        EventRemapTeamsHelper.remapteams_matches(frc_matches, event.remap_teams)
    frc_keys: Set[MatchKey] = {m.key_name for m in frc_matches}

    existing: List[Match] = Match.query(Match.event == event.key).fetch()
    existing_by_key: Dict[MatchKey, Match] = {m.key_name: m for m in existing}

    prune_quals, prune_playoffs, warnings = _prunable_groups(event, frc_matches)
    to_delete = sorted(
        (
            m
            for m in existing
            if m.key_name not in frc_keys
            and not m.has_been_played
            and ((prune_quals and _is_qual(m)) or (prune_playoffs and _is_playoff(m)))
        ),
        key=lambda m: m.play_order,
    )
    to_create = sorted(
        (m for m in frc_matches if m.key_name not in existing_by_key),
        key=lambda m: m.play_order,
    )

    applied = False
    if request.method == "POST":
        if frc_matches:
            listify(
                MatchManipulator.createOrUpdate(frc_matches, update_manual_attrs=False)
            )
        if to_delete:
            MatchManipulator.delete(to_delete)
        applied = True

    return render_template(
        "admin/stale_matches_event.html",
        event=event,
        too_recent=False,
        applied=applied,
        warnings=warnings,
        frc_count=len(frc_matches),
        to_create=to_create,
        to_delete=to_delete,
        stale_after_days=STALE_AFTER.days,
    )


def admin_stale_matches_index() -> str:
    return render_template(
        "admin/stale_matches_index.html",
        years=list(reversed(SeasonHelper.get_valid_years())),
        stale_after_days=STALE_AFTER.days,
    )


def admin_stale_matches_year(year: Year) -> str:
    """
    Finder: events in a year that ended more than 30 days ago and still have
    unplayed qual or playoff matches. Doesn't call FRC; each row links to the
    per-event preview, which does.
    """
    events = [e for e in EventListQuery(year).fetch() if _ended_long_ago(e)]
    futures = [EventMatchesQuery(e.key_name).fetch_async() for e in events]

    rows: List[Tuple[Event, List[Match]]] = []
    for event, future in zip(events, futures):
        matches: Optional[List[Match]] = future.get_result()
        unplayed = sorted(
            (
                m
                for m in matches or []
                if m.comp_level != CompLevel.PM and not m.has_been_played
            ),
            key=lambda m: m.play_order,
        )
        if unplayed:
            rows.append((event, unplayed))
    rows.sort(key=lambda r: (r[0].end_date or datetime.datetime.min, r[0].key_name))

    return render_template(
        "admin/stale_matches_year.html",
        year=year,
        rows=rows,
        stale_after_days=STALE_AFTER.days,
    )
