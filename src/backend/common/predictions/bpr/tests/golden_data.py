"""Real official matches behind the BPR golden file, as TBA models."""

from __future__ import annotations

import datetime
import json
import pathlib
from typing import Any, Dict, Optional

from google.appengine.ext import ndb

from backend.common.consts.comp_level import CompLevel
from backend.common.consts.playoff_type import PlayoffType
from backend.common.models.event import Event
from backend.common.models.match import Match

_GOLDEN_PATH = pathlib.Path(__file__).resolve().parent / "data" / "bpr_golden.json"


def load_golden() -> Dict[str, Any]:
    """Return `{"events": {key: event}, "records": [{"year", "match", "expected"}]}`."""
    return json.loads(_GOLDEN_PATH.read_text())


def _epoch_to_naive_utc(ts: Optional[int]) -> Optional[datetime.datetime]:
    if ts is None:
        return None
    return datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc).replace(
        tzinfo=None
    )


def build_event(ev_data: Dict[str, Any]) -> Event:
    playoff_type = ev_data.get("playoff_type")
    ev = Event(
        id=ev_data["key"],
        year=int(ev_data["year"]),
        event_short=ev_data["event_short"],
        event_type_enum=int(ev_data["event_type"]),
        name=ev_data.get("name") or ev_data["key"],
        playoff_type=(
            PlayoffType(playoff_type)
            if playoff_type is not None
            else PlayoffType.BRACKET_8_TEAM
        ),
    )
    ev.put()
    return ev


def build_match(year: int, raw: Dict[str, Any]) -> Match:
    alliances: Dict[str, Dict[str, Any]] = {}
    for color in ("red", "blue"):
        src = raw["alliances"][color]
        alliances[color] = {
            "teams": list(src["team_keys"]),
            "surrogates": list(src.get("surrogate_team_keys") or []),
            "dqs": list(src.get("dq_team_keys") or []),
            "score": int(src["score"]),
        }
    bd = raw.get("score_breakdown")
    if bd is not None and year in (2016, 2017):
        # Strip tba_rpEarned so TBA's Match._add_tba_breakdown_fields synthesizes it live.
        bd = {
            color: {k: v for k, v in bd[color].items() if k != "tba_rpEarned"}
            for color in ("red", "blue")
        }
    return Match(
        id=raw["key"],
        event=ndb.Key(Event, raw["event_key"]),
        year=year,
        comp_level=CompLevel(raw["comp_level"]),
        set_number=int(raw["set_number"]),
        match_number=int(raw["match_number"]),
        alliances_json=json.dumps(alliances),
        score_breakdown_json=json.dumps(bd) if bd is not None else None,
        time=_epoch_to_naive_utc(raw.get("time")),
        actual_time=_epoch_to_naive_utc(raw.get("actual_time")),
        team_key_names=alliances["red"]["teams"] + alliances["blue"]["teams"],
    )
