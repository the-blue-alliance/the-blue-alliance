"""Prediction replay ordering, stats aggregation, and shadow-mode runner for BPR.

Handles:
- Two-level chronological event-block match ordering (`sort_matches_for_replay`)
- Event-level `match_prediction_stats` computation
- Clean season replay from `start_of_{year}.pkl.gz` (with Week-0 scale-only warmup),
  historical chained season rebuilds, and shadow-mode GCS event payloads +
  BPR-vs-legacy comparison summaries.
"""

from __future__ import annotations

import datetime
import gc
import logging
import math
import statistics
import time
from collections import defaultdict
from dataclasses import dataclass
from typing import (
    Any,
    Callable,
    Dict,
    List,
    Mapping,
    NamedTuple,
    Optional,
    Sequence,
    Tuple,
)

from google.appengine.ext import ndb

from backend.common.consts.alliance_color import ALLIANCE_COLORS, AllianceColor
from backend.common.consts.comp_level import COMP_LEVELS_PLAY_ORDER, CompLevel
from backend.common.consts.event_type import EventType
from backend.common.consts.playoff_type import DOUBLE_ELIM_TYPES
from backend.common.helpers.match_helper import MatchHelper
from backend.common.models.event import Event
from backend.common.models.event_details import EventDetails
from backend.common.models.event_predictions import EventPredictions, TQualPlayoff
from backend.common.models.keys import EventKey, MatchKey, Year
from backend.common.models.match import Match
from backend.common.predictions.bpr import BPR_MODEL_VERSION, BPRPredictor
from backend.common.predictions.bpr.predictor import match_winner_to_y_win
from backend.common.predictions.bpr.rulebook import (
    dt_to_epoch,
    finite_num,
    game_for_season,
)
from backend.common.predictions.ranking_simulator import simulate_ranking_predictions
from backend.common.predictions.storage import (
    FIRST_CHECKPOINT_YEAR,
    PredictionStorage,
)
from backend.common.predictions.types import (
    AllianceMatchPrediction,
    BonusRPKey,
    BrierScores,
    MatchPrediction,
    MatchPredictionStatsLevel,
    ShadowBPRSummary,
    ShadowDeltaSummary,
    ShadowEventPredictions,
    ShadowMetricsSummary,
    ShadowSeasonSummary,
    TMatchPredictions,
    TMatchPredictionStats,
)

FIRST_PREDICTED_SEASON: Year = 2016
PAYLOAD_WARNING_BYTES = 512_000
MAX_REPLAY_ERROR_RATE = 0.05
MIN_ERROR_RATE_SAMPLE = 20

_DOUBLE_ELIM_FIRST_SEASON: Year = 2023
_LEVELS: Tuple[TQualPlayoff, ...] = ("qual", "playoff")
_RP_KEYS: Tuple[BonusRPKey, ...] = ("rp_1", "rp_2", "rp_3")


class MissingCheckpointError(RuntimeError):
    """Raised when `start_of_{year}` is missing or incompatible for `year > 2002`."""


class _MatchSortInfo(NamedTuple):
    season: Year
    week0_rank: int
    ek: EventKey
    bkey: Tuple[int, int, int]
    ts: Optional[int]
    key: MatchKey


class _MatchSortKey(NamedTuple):
    season: Year
    week0_rank: int
    interleave_ts: int
    ek: EventKey
    bkey: Tuple[int, int, int]
    key: MatchKey


class _ParsedLegacyPred(NamedTuple):
    prob: float
    winning_alliance: AllianceColor
    scores: Dict[AllianceColor, float]


def is_week0_event(event: Event) -> bool:
    return (
        event.key_name == f"{event.year}week0"
        and event.event_type_enum == EventType.PRESEASON
    )


def _naive_utc(dt: datetime.datetime) -> datetime.datetime:
    if dt.tzinfo is not None:
        return dt.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return dt


def _date_midnight_epoch(dt: datetime.datetime) -> int:
    return int(
        datetime.datetime(
            dt.year, dt.month, dt.day, tzinfo=datetime.timezone.utc
        ).timestamp()
    )


def _event_anchor_bounds(event: Event, season: Year) -> Tuple[int, int]:
    start = (
        _date_midnight_epoch(event.start_date)
        if event.start_date is not None
        else int(
            datetime.datetime(season, 3, 1, tzinfo=datetime.timezone.utc).timestamp()
        )
    )
    end = (
        _date_midnight_epoch(event.end_date)
        if event.end_date is not None
        else start + 2 * 86400
    )
    if end < start:
        end = start + 2 * 86400
    return start, end + 86400


def _bracket_key(
    comp_level: CompLevel,
    set_number: int,
    match_number: int,
    is_double_elim: bool,
) -> Tuple[int, int, int]:
    rank = COMP_LEVELS_PLAY_ORDER[comp_level]
    if is_double_elim and comp_level != CompLevel.QM:
        return (rank, set_number, match_number)
    return (rank, match_number, set_number)


def sort_matches_for_replay(
    events: Mapping[EventKey, Event], matches: Sequence[Match]
) -> List[Match]:
    """Sort matches using the two-level chronological event-block order.

    Primary key: `(season, week0_rank, interleave_time, event_key, bracket_key)`.
    - `{year}week0` preseason events sort before official events of the same season.
    - Inside an event, matches strictly follow `bracket_key` (match number for QM,
      round-by-round for BO3 playoffs, set-by-set for double-elim playoffs).
    - Across concurrent events, timed events use the running max of effective start
      time (`actual_time`, fallback `time`; never `post_result_time`), while untimed
      events spread evenly across `[start_date, end_date + 1d]`.
    """
    match_list = list(matches)
    if not match_list:
        return []

    groups: Dict[EventKey, List[int]] = defaultdict(list)
    info: List[_MatchSortInfo] = []
    for idx, match in enumerate(match_list):
        ek = match.event_key_name
        ev = events[ek]
        season = ev.year
        week0_rank = 0 if is_week0_event(ev) else 1
        is_double_elim = (
            ev.playoff_type in DOUBLE_ELIM_TYPES
            if ev.playoff_type is not None
            else season >= _DOUBLE_ELIM_FIRST_SEASON
        )
        bkey = _bracket_key(
            match.comp_level,
            match.set_number,
            match.match_number,
            is_double_elim,
        )
        eff_dt = match.actual_time if match.actual_time is not None else match.time
        info.append(
            _MatchSortInfo(
                season=season,
                week0_rank=week0_rank,
                ek=ek,
                bkey=bkey,
                ts=dt_to_epoch(eff_dt),
                key=match.key_name,
            )
        )
        groups[ek].append(idx)

    sort_keys: Dict[int, _MatchSortKey] = {}
    for ek, idxs in groups.items():
        idxs.sort(
            key=lambda i: (
                info[i].bkey,
                info[i].ts if info[i].ts is not None else float("inf"),
                info[i].key,
            )
        )
        season = info[idxs[0]].season
        known: List[int] = [t for i in idxs if (t := info[i].ts) is not None]
        if known:
            prev = min(known)
            for i in idxs:
                m_info = info[i]
                if m_info.ts is not None and m_info.ts > prev:
                    prev = m_info.ts
                sort_keys[i] = _MatchSortKey(
                    m_info.season, m_info.week0_rank, prev, ek, m_info.bkey, m_info.key
                )
        else:
            start, end_excl = _event_anchor_bounds(events[ek], season)
            span = end_excl - start
            count = len(idxs)
            for pos, i in enumerate(idxs):
                m_info = info[i]
                sort_keys[i] = _MatchSortKey(
                    m_info.season,
                    m_info.week0_rank,
                    start + (span * pos) // count,
                    ek,
                    m_info.bkey,
                    m_info.key,
                )

    order = sorted(range(len(match_list)), key=sort_keys.__getitem__)
    return [match_list[i] for i in order]


def filter_valid_matches(event: Event, matches: Sequence[Match]) -> List[Match]:
    """Filter out invalid unplayed playoff matches, practice matches, and unassigned rosters."""
    non_practice = [m for m in matches if m.comp_level != CompLevel.PM]
    valid_matches, _ = MatchHelper.delete_invalid_matches(non_practice, event)
    out: List[Match] = []
    for match in valid_matches:
        alliances = match.alliances
        if (
            alliances[AllianceColor.RED]["teams"]
            and alliances[AllianceColor.BLUE]["teams"]
        ):
            out.append(match)
    return out


def _side_pred(pred: MatchPrediction, color: AllianceColor) -> AllianceMatchPrediction:
    return pred["red"] if color == AllianceColor.RED else pred["blue"]


def _prob_rp(side: AllianceMatchPrediction, key: BonusRPKey) -> Optional[float]:
    if key == "rp_1":
        return side.get("prob_rp_1")
    if key == "rp_2":
        return side.get("prob_rp_2")
    return side.get("prob_rp_3")


def _bonus_brier_specs(year: Year) -> List[Tuple[str, BonusRPKey]]:
    """Return `(breakdown_field, rp_key)` pairs aligned 1:1 with GameSpecifics."""
    bd_fields = game_for_season(year).ranking_bonus_rp_breakdown_fields()
    return list(zip(bd_fields, _RP_KEYS))


def compute_match_prediction_stats(
    event: Event,
    matches: Sequence[Match],
    match_predictions: TMatchPredictions,
) -> TMatchPredictionStats:
    """Compute per-level (`qual`, `playoff`) accuracy, score error, and Brier stats.

    - Computes `err_mean` and `err_var` across all played matches.
    - Uses `match_winner_to_y_win` (`0.5` for ties) in `brier_scores["win_loss"]`.
    - Returns `brier_scores == {}` when a level has zero played matches.
    - Scores bonus-RP Brier keys on qual matches (and 2016/2017 playoff matches).
    """
    year = event.year
    bonus_specs = _bonus_brier_specs(year)
    include_po_bonus = year in (2016, 2017)

    by_level: Dict[TQualPlayoff, List[Match]] = {"qual": [], "playoff": []}
    for match in matches:
        level: TQualPlayoff = "qual" if match.comp_level == CompLevel.QM else "playoff"
        by_level[level].append(match)

    stats: TMatchPredictionStats = {}
    for level_key in _LEVELS:
        level_preds = match_predictions.get(level_key, {})

        played_matches = 0
        played_matches_75 = 0
        correct_predictions = 0
        correct_predictions_75 = 0
        score_differences: List[float] = []
        win_brier_sum = 0.0
        bonus_brier_sums: Dict[BonusRPKey, float] = defaultdict(float)
        bonus_brier_counts: Dict[BonusRPKey, int] = defaultdict(int)
        score_bonuses = (level_key == "qual") or include_po_bonus

        for match in by_level[level_key]:
            if not match.has_been_played:
                continue
            pred = level_preds.get(match.key_name)
            if pred is None:
                continue

            played_matches += 1
            prob = pred["prob"]
            pred_winner = pred["winning_alliance"]
            p_red = prob if pred_winner == AllianceColor.RED else (1.0 - prob)
            y_win = match_winner_to_y_win(match)
            win_brier_sum += (p_red - y_win) ** 2

            is_correct = match.winning_alliance == pred_winner
            if prob > 0.75:
                played_matches_75 += 1
                if is_correct:
                    correct_predictions_75 += 1
            if is_correct:
                correct_predictions += 1

            for color in ALLIANCE_COLORS:
                actual_score = match.alliances[color]["score"]
                pred_score = _side_pred(pred, color)["score"]
                score_differences.append(abs(actual_score - pred_score))

            if score_bonuses and bonus_specs:
                bd = match.score_breakdown
                if bd is not None:
                    for color in ALLIANCE_COLORS:
                        alliance_bd = bd.get(color)
                        if not isinstance(alliance_bd, Mapping):
                            continue
                        color_pred = _side_pred(pred, color)
                        for actual_key, rp_key in bonus_specs:
                            p_bon = _prob_rp(color_pred, rp_key)
                            if p_bon is None:
                                continue
                            raw_actual = alliance_bd.get(actual_key)
                            if raw_actual is None:
                                continue
                            y_bon = 1.0 if raw_actual else 0.0
                            bonus_brier_sums[rp_key] += (p_bon - y_bon) ** 2
                            bonus_brier_counts[rp_key] += 1

        brier_scores: BrierScores = {}
        if played_matches > 0:
            brier_scores["win_loss"] = win_brier_sum / played_matches
            for rp_key, b_sum in bonus_brier_sums.items():
                brier_scores[rp_key] = b_sum / bonus_brier_counts[rp_key]

        stats[level_key] = MatchPredictionStatsLevel(
            wl_accuracy=(
                None
                if played_matches == 0
                else (100.0 * correct_predictions / played_matches)
            ),
            wl_accuracy_75=(
                None
                if played_matches_75 == 0
                else (100.0 * correct_predictions_75 / played_matches_75)
            ),
            err_mean=(
                statistics.fmean(score_differences) if score_differences else None
            ),
            err_var=(
                statistics.pvariance(score_differences) if score_differences else None
            ),
            brier_scores=brier_scores,
        )

    return stats


def _is_finite_side(side: AllianceMatchPrediction) -> bool:
    if not (math.isfinite(side["score"]) and math.isfinite(side["score_var"])):
        return False
    for opt_val in (
        side.get("expected_rp"),
        side.get("median_rp"),
        side.get("win_rp_prob"),
        side.get("prob_rp_1"),
        side.get("prob_rp_2"),
        side.get("prob_rp_3"),
    ):
        if opt_val is not None and not math.isfinite(opt_val):
            return False
    gmm = side.get("score_gmm")
    if gmm is not None:
        if not (
            all(math.isfinite(v) for v in gmm["weights"])
            and all(math.isfinite(v) for v in gmm["means"])
            and all(math.isfinite(v) for v in gmm["stds"])
        ):
            return False
    return True


def _is_finite_prediction(pred: MatchPrediction) -> bool:
    if not math.isfinite(pred["prob"]):
        return False
    tie_prob = pred.get("tie_prob")
    if tie_prob is not None and not math.isfinite(tie_prob):
        return False
    return _is_finite_side(pred["red"]) and _is_finite_side(pred["blue"])


def _predict_match_checked(
    predictor: BPRPredictor, event: Event, match: Match
) -> Optional[MatchPrediction]:
    """Run read-only `predict_match` and reject exceptions or non-finite outputs without fabricating values."""
    mk = match.key_name
    try:
        pred = predictor.predict_match(event, match)
    except Exception:
        logging.exception(
            "Failed to predict match %s for event %s; skipping prediction",
            mk,
            event.key_name,
        )
        return None
    if not _is_finite_prediction(pred):
        logging.error(
            "MatchPrediction for %s contains non-finite value(s); dropping prediction",
            mk,
        )
        return None
    return pred


def _select_season_events(all_events: Sequence[Event], year: Year) -> List[Event]:
    """Return official season events plus `{year}week0` if it precedes the first official event."""
    official = [e for e in all_events if e.is_in_season]
    week0 = [e for e in all_events if is_week0_event(e)]
    if not week0:
        return official

    w0 = week0[0]
    official_starts = [
        _date_midnight_epoch(e.start_date) for e in official if e.start_date is not None
    ]
    w0_dt = w0.end_date or w0.start_date
    w0_end = _date_midnight_epoch(w0_dt) if w0_dt is not None else None
    if not official_starts or (w0_end is not None and w0_end < min(official_starts)):
        return [w0, *official]
    return official


def _default_fetch_season_events(year: Year) -> List[Event]:
    return list(
        Event.query(Event.year == year).fetch(use_cache=False, use_memcache=False)
    )


def _default_fetch_event_matches(event_key: EventKey) -> List[Match]:
    # Intentionally bypass EventMatchesQuery/Memcache to avoid Memcache churn
    # during full-season (~18k match) replays.
    return list(
        Match.query(
            Match.event == ndb.Key(Event, event_key),
            Match.comp_level != CompLevel.PM,
        ).fetch(use_cache=False, use_memcache=False)
    )


def _default_fetch_legacy_predictions(
    event_key: EventKey,
) -> Optional[EventPredictions]:
    details = EventDetails.get_by_id(event_key, use_cache=False, use_memcache=False)
    if details is None or not isinstance(details.predictions, Mapping):
        return None
    return details.predictions


def _extract_legacy_metric_fields(
    pred: Mapping[str, Any],
) -> Optional[_ParsedLegacyPred]:
    prob = finite_num(pred.get("prob"))
    pred_winner = pred.get("winning_alliance")
    if prob is None or pred_winner not in ALLIANCE_COLORS:
        return None
    scores: Dict[AllianceColor, float] = {}
    for color in ALLIANCE_COLORS:
        side = pred.get(color)
        if isinstance(side, Mapping):
            sc = finite_num(side.get("score"))
            if sc is not None:
                scores[color] = sc
    return _ParsedLegacyPred(
        prob=prob, winning_alliance=AllianceColor(pred_winner), scores=scores
    )


@dataclass
class _MetricAccumulator:
    qual_matches: int = 0
    playoff_matches: int = 0
    correct_wins: int = 0
    win_brier_sum: float = 0.0
    score_abs_err_sum: float = 0.0
    score_count: int = 0

    def _add_fields(
        self,
        match: Match,
        prob: float,
        pred_winner: AllianceColor,
        scores: Mapping[AllianceColor, float],
        is_qual: bool,
    ) -> None:
        if is_qual:
            self.qual_matches += 1
        else:
            self.playoff_matches += 1
        p_red = prob if pred_winner == AllianceColor.RED else (1.0 - prob)
        y_win = match_winner_to_y_win(match)
        self.win_brier_sum += (p_red - y_win) ** 2
        if match.winning_alliance == pred_winner:
            self.correct_wins += 1
        for color, pred_score in scores.items():
            actual_score = match.alliances[color]["score"]
            self.score_abs_err_sum += abs(actual_score - pred_score)
            self.score_count += 1

    def add_bpr_match(self, match: Match, pred: MatchPrediction, is_qual: bool) -> None:
        self._add_fields(
            match,
            pred["prob"],
            pred["winning_alliance"],
            {
                AllianceColor.RED: pred["red"]["score"],
                AllianceColor.BLUE: pred["blue"]["score"],
            },
            is_qual,
        )

    def add_parsed_match(
        self, match: Match, parsed: _ParsedLegacyPred, is_qual: bool
    ) -> None:
        self._add_fields(
            match, parsed.prob, parsed.winning_alliance, parsed.scores, is_qual
        )

    @property
    def total_matches(self) -> int:
        return self.qual_matches + self.playoff_matches

    def to_dict(self) -> ShadowMetricsSummary:
        total = self.total_matches
        return ShadowMetricsSummary(
            num_matches=total,
            num_qual_matches=self.qual_matches,
            num_playoff_matches=self.playoff_matches,
            win_accuracy=(self.correct_wins / total if total > 0 else None),
            win_brier=(self.win_brier_sum / total if total > 0 else None),
            score_mae=(
                self.score_abs_err_sum / self.score_count
                if self.score_count > 0
                else None
            ),
        )


@dataclass
class SeasonRunResult:
    year: Year
    skipped_empty: bool = False
    matches_ingested: int = 0
    events_emitted: int = 0
    week0_ingested: bool = False
    max_payload_bytes: int = 0
    error_count: int = 0
    elapsed_seconds: float = 0.0
    summary_path: Optional[str] = None
    next_checkpoint_year: Optional[Year] = None


class PredictionRunner:
    """Orchestrates BPR clean season replays, historical rebuilds, and shadow GCS outputs."""

    def __init__(
        self,
        storage: Optional[PredictionStorage] = None,
        model_version: str = BPR_MODEL_VERSION,
        fetch_season_events_fn: Callable[
            [Year], List[Event]
        ] = _default_fetch_season_events,
        fetch_event_matches_fn: Callable[
            [EventKey], List[Match]
        ] = _default_fetch_event_matches,
        fetch_legacy_predictions_fn: Callable[
            [EventKey], Optional[EventPredictions]
        ] = _default_fetch_legacy_predictions,
    ) -> None:
        self.model_version = model_version
        self.storage = storage or PredictionStorage(model_version=model_version)
        self._fetch_season_events = fetch_season_events_fn
        self._fetch_event_matches = fetch_event_matches_fn
        self._fetch_legacy_predictions = fetch_legacy_predictions_fn

    def _build_event_predictions(
        self,
        predictor: BPRPredictor,
        event: Event,
        valid_matches: Sequence[Match],
        frozen_for_event: Mapping[MatchKey, MatchPrediction],
    ) -> Tuple[ShadowEventPredictions, int]:
        match_predictions: TMatchPredictions = {"qual": {}, "playoff": {}}
        error_count = 0
        for match in valid_matches:
            level: TQualPlayoff = (
                "qual" if match.comp_level == CompLevel.QM else "playoff"
            )
            mk = match.key_name
            frozen = frozen_for_event.get(mk)
            if frozen is not None:
                match_predictions[level][mk] = frozen
            elif not match.has_been_played:
                pred = _predict_match_checked(predictor, event, match)
                if pred is not None:
                    match_predictions[level][mk] = pred
                else:
                    error_count += 1

        match_prediction_stats = compute_match_prediction_stats(
            event, valid_matches, match_predictions
        )
        ranking_predictions, ranking_prediction_stats = simulate_ranking_predictions(
            event,
            valid_matches,
            match_predictions,
            rp_joint=predictor.rp_joint,
        )
        return (
            ShadowEventPredictions(
                model_version=self.model_version,
                match_predictions=match_predictions,
                match_prediction_stats=match_prediction_stats,
                stat_mean_vars=None,
                ranking_predictions=ranking_predictions,
                ranking_prediction_stats=ranking_prediction_stats,
            ),
            error_count,
        )

    def _emit_event_predictions(
        self, year: Year, event_key: EventKey, predictions: ShadowEventPredictions
    ) -> int:
        """Write shadow-mode event predictions to GCS and return `payload_bytes`."""
        _, payload_bytes = self.storage.save_shadow_event(year, event_key, predictions)
        if payload_bytes > PAYLOAD_WARNING_BYTES:
            logging.warning(
                "EventPredictions payload for %s is large (%d bytes)",
                event_key,
                payload_bytes,
            )
        return payload_bytes

    def _load_or_init_start_of_season(
        self, year: Year, allow_cold_start: bool = False
    ) -> BPRPredictor:
        predictor = self.storage.load_start_of_season(year)
        if predictor is not None:
            return predictor
        if year > FIRST_CHECKPOINT_YEAR and not allow_cold_start:
            logging.error(
                "start_of_%d checkpoint missing or incompatible; refusing to cold-start "
                "without career priors. Run predictions_rebuild/%d/%d first.",
                year,
                FIRST_CHECKPOINT_YEAR,
                year,
            )
            raise MissingCheckpointError(
                f"start_of_{year} checkpoint missing or incompatible; "
                f"run predictions_rebuild/{FIRST_CHECKPOINT_YEAR}/{year}"
            )
        predictor = BPRPredictor()
        predictor.start_season(year)
        return predictor

    def has_official_played_matches(self, year: Year) -> bool:
        """Return True if `year` has at least one played match at an official event."""
        for ev in self._fetch_season_events(year):
            if not ev.is_in_season:
                continue
            for match in filter_valid_matches(
                ev, self._fetch_event_matches(ev.key_name)
            ):
                if match.has_been_played:
                    return True
        return False

    def find_next_nonempty_season(
        self, after_year: Year, end_year: Year
    ) -> Optional[Year]:
        """Return the next season in `(after_year, end_year]` with official played matches."""
        for candidate in range(after_year + 1, end_year + 1):
            if self.has_official_played_matches(candidate):
                return candidate
        return None

    def _replay_season_internal(
        self,
        year: Year,
        events: Optional[Sequence[Event]] = None,
        next_checkpoint_year: Optional[Year] = None,
        write_next_checkpoint_on_empty: bool = False,
        now_utc: Optional[datetime.datetime] = None,
        initial_predictor: Optional[BPRPredictor] = None,
        allow_cold_start: bool = False,
    ) -> SeasonRunResult:
        t_start = time.monotonic()
        now = _naive_utc(now_utc or datetime.datetime.now(datetime.timezone.utc))
        # Fail fast on missing/incompatible start_of_{year} before reading ~18k matches.
        preloaded_predictor = initial_predictor
        if preloaded_predictor is None and not write_next_checkpoint_on_empty:
            preloaded_predictor = self._load_or_init_start_of_season(
                year, allow_cold_start=allow_cold_start
            )
        all_events = (
            list(events) if events is not None else self._fetch_season_events(year)
        )
        season_events = _select_season_events(all_events, year)
        event_map: Dict[EventKey, Event] = {e.key_name: e for e in season_events}

        event_matches: Dict[EventKey, List[Match]] = {}
        all_played: List[Match] = []
        official_played_count = 0

        for ev in season_events:
            raw_matches = self._fetch_event_matches(ev.key_name)
            valid = filter_valid_matches(ev, raw_matches)
            event_matches[ev.key_name] = valid
            ev_played = [m for m in valid if m.has_been_played]
            all_played.extend(ev_played)
            if ev.is_in_season:
                official_played_count += len(ev_played)
            # Clear cached parsed breakdown dicts to cap RAM on B4_1G during full-season replays.
            for match in valid:
                match._score_breakdown = None

        if official_played_count == 0 and not any(
            event_matches[ek] for ek in event_matches if event_map[ek].is_in_season
        ):
            carried_next: Optional[Year] = None
            if (
                write_next_checkpoint_on_empty
                and next_checkpoint_year is not None
                and self.storage.load_start_of_season(next_checkpoint_year) is None
            ):
                carry_pred = (
                    initial_predictor
                    if initial_predictor is not None
                    else self._load_or_init_start_of_season(
                        year, allow_cold_start=allow_cold_start
                    )
                )
                # Mark closed so start_season() skips end_season() and never double-decays.
                carry_pred._season_closed = True
                carry_pred.start_season(next_checkpoint_year)
                self.storage.save_start_of_season(next_checkpoint_year, carry_pred)
                carried_next = next_checkpoint_year
            return SeasonRunResult(
                year=year,
                skipped_empty=True,
                elapsed_seconds=time.monotonic() - t_start,
                next_checkpoint_year=carried_next,
            )

        predictor = (
            preloaded_predictor
            if preloaded_predictor is not None
            else self._load_or_init_start_of_season(
                year, allow_cold_start=allow_cold_start
            )
        )
        if predictor.season != year:
            predictor.start_season(year)

        ordered_played = sort_matches_for_replay(event_map, all_played)
        frozen_preds: Dict[EventKey, Dict[MatchKey, MatchPrediction]] = {}
        week0_ingested = False
        matches_ingested = 0
        error_count = 0

        for match in ordered_played:
            ek = match.event_key_name
            ev = event_map[ek]
            mk = match.key_name
            try:
                if is_week0_event(ev):
                    predictor.update(ev, match)
                    week0_ingested = True
                    matches_ingested += 1
                else:
                    if year >= FIRST_PREDICTED_SEASON:
                        pred = _predict_match_checked(predictor, ev, match)
                        if pred is not None:
                            frozen_preds.setdefault(ek, {})[mk] = pred
                        else:
                            error_count += 1
                    # Let update() exceptions propagate so torn/half-mutated predictor
                    # state is never persisted into start_of_{year+1}.
                    predictor.update(ev, match)
                    matches_ingested += 1
            finally:
                match._score_breakdown = None

        all_played.clear()
        ordered_played.clear()
        if (
            year >= FIRST_PREDICTED_SEASON
            and official_played_count > 0
            and (
                error_count == official_played_count
                or (
                    official_played_count >= MIN_ERROR_RATE_SAMPLE
                    and (error_count / official_played_count) > MAX_REPLAY_ERROR_RATE
                )
            )
        ):
            raise RuntimeError(
                f"Aborting season {year} replay due to systemic prediction errors "
                f"(errors={error_count}/{official_played_count})"
            )

        events_emitted = 0
        max_payload_bytes = 0
        bpr_acc = _MetricAccumulator()
        bpr_matched_acc = _MetricAccumulator()
        legacy_acc = _MetricAccumulator()
        events_with_legacy = 0

        if year >= FIRST_PREDICTED_SEASON:
            for ev in season_events:
                if not ev.is_in_season:
                    continue
                ek = ev.key_name
                valid = event_matches.pop(ek, [])
                if not valid:
                    continue

                event_preds, match_errors = self._build_event_predictions(
                    predictor,
                    ev,
                    valid,
                    frozen_preds.pop(ek, {}),
                )
                error_count += match_errors

                # Let GCS write failures propagate so Cloud Tasks retries cleanly
                # instead of advancing summary.json over missing event payloads.
                payload_bytes = self._emit_event_predictions(year, ek, event_preds)
                events_emitted += 1
                max_payload_bytes = max(max_payload_bytes, payload_bytes)

                # Accumulate season-level BPR vs legacy shadow summary metrics.
                bpr_mp = event_preds["match_predictions"]
                for match in valid:
                    if not match.has_been_played:
                        continue
                    is_qual = match.comp_level == CompLevel.QM
                    level_key: TQualPlayoff = "qual" if is_qual else "playoff"
                    bpr_m = bpr_mp[level_key].get(match.key_name)
                    if bpr_m is not None:
                        bpr_acc.add_bpr_match(match, bpr_m, is_qual)
                    match._score_breakdown = None

                try:
                    legacy_preds = self._fetch_legacy_predictions(ek)
                except Exception:
                    logging.exception(
                        "Skipping legacy comparison for event %s in %d",
                        ek,
                        year,
                    )
                    continue

                legacy_mp = (
                    legacy_preds.get("match_predictions")
                    if legacy_preds is not None
                    else None
                )
                if isinstance(legacy_mp, Mapping):
                    event_has_legacy = False
                    for match in valid:
                        if not match.has_been_played:
                            continue
                        is_qual = match.comp_level == CompLevel.QM
                        level_key = "qual" if is_qual else "playoff"
                        mk = match.key_name
                        bpr_m = bpr_mp[level_key].get(mk)
                        leg_level = legacy_mp.get(level_key)
                        leg_m = (
                            leg_level.get(mk)
                            if isinstance(leg_level, Mapping)
                            else None
                        )
                        if bpr_m is not None and isinstance(leg_m, Mapping):
                            parsed_leg = _extract_legacy_metric_fields(leg_m)
                            if parsed_leg is not None:
                                event_has_legacy = True
                                bpr_matched_acc.add_bpr_match(match, bpr_m, is_qual)
                                legacy_acc.add_parsed_match(match, parsed_leg, is_qual)
                    if event_has_legacy:
                        events_with_legacy += 1

        # Free match/prediction buffers before end_season() and checkpoint serialization.
        event_matches.clear()
        frozen_preds.clear()
        gc.collect()

        # Persist start_of_{next} BEFORE summary.json so summary.json acts as the
        # final commit watermark and Cloud Tasks retries never skip a failed checkpoint.
        saved_next_year: Optional[Year] = None
        if next_checkpoint_year is not None:
            if official_played_count > 0:
                predictor.end_season(year)
                predictor.start_season(next_checkpoint_year)
                self.storage.save_start_of_season(next_checkpoint_year, predictor)
                saved_next_year = next_checkpoint_year
            elif (
                write_next_checkpoint_on_empty
                and self.storage.load_start_of_season(next_checkpoint_year) is None
            ):
                predictor._season_closed = True
                predictor.start_season(next_checkpoint_year)
                self.storage.save_start_of_season(next_checkpoint_year, predictor)
                saved_next_year = next_checkpoint_year

        summary_path: Optional[str] = None
        if year >= FIRST_PREDICTED_SEASON and events_emitted > 0:
            bpr_metrics = bpr_acc.to_dict()
            bpr_summary = ShadowBPRSummary(
                num_matches=bpr_metrics["num_matches"],
                num_qual_matches=bpr_metrics["num_qual_matches"],
                num_playoff_matches=bpr_metrics["num_playoff_matches"],
                win_accuracy=bpr_metrics["win_accuracy"],
                win_brier=bpr_metrics["win_brier"],
                score_mae=bpr_metrics["score_mae"],
                max_payload_bytes=max_payload_bytes,
            )
            legacy_summary = legacy_acc.to_dict()
            matched_bpr = bpr_matched_acc.to_dict()

            def _metric_delta(
                b_val: Optional[float], l_val: Optional[float]
            ) -> Optional[float]:
                return (
                    b_val - l_val if (b_val is not None and l_val is not None) else None
                )

            delta = ShadowDeltaSummary(
                win_accuracy=_metric_delta(
                    matched_bpr["win_accuracy"], legacy_summary["win_accuracy"]
                ),
                win_brier=_metric_delta(
                    matched_bpr["win_brier"], legacy_summary["win_brier"]
                ),
                score_mae=_metric_delta(
                    matched_bpr["score_mae"], legacy_summary["score_mae"]
                ),
            )
            summary = ShadowSeasonSummary(
                year=year,
                model_version=self.model_version,
                generated_utc=now.isoformat() + "Z",
                num_events=events_emitted,
                num_events_with_legacy=events_with_legacy,
                bpr=bpr_summary,
                bpr_matched=matched_bpr,
                legacy=legacy_summary,
                delta_bpr_minus_legacy=delta,
            )
            summary_path = self.storage.save_shadow_summary(year, summary)

        elapsed = time.monotonic() - t_start
        logging.info(
            "Completed season %d replay in %.2fs (matches=%d events=%d errors=%d)",
            year,
            elapsed,
            matches_ingested,
            events_emitted,
            error_count,
        )
        return SeasonRunResult(
            year=year,
            skipped_empty=False,
            matches_ingested=matches_ingested,
            events_emitted=events_emitted,
            week0_ingested=week0_ingested,
            max_payload_bytes=max_payload_bytes,
            error_count=error_count,
            elapsed_seconds=elapsed,
            summary_path=summary_path,
            next_checkpoint_year=saved_next_year,
        )

    def run_season_replay(
        self,
        year: Year,
        events: Optional[Sequence[Event]] = None,
        now_utc: Optional[datetime.datetime] = None,
        allow_cold_start: bool = False,
    ) -> SeasonRunResult:
        """Perform a canonical clean season replay from `start_of_{year}.pkl.gz` and refresh `start_of_{year+1}`."""
        return self._replay_season_internal(
            year=year,
            events=events,
            next_checkpoint_year=year + 1,
            write_next_checkpoint_on_empty=False,
            now_utc=now_utc,
            allow_cold_start=allow_cold_start,
        )

    def run_rebuild_season(
        self,
        year: Year,
        next_year: Optional[Year] = None,
        events: Optional[Sequence[Event]] = None,
        now_utc: Optional[datetime.datetime] = None,
        allow_cold_start: bool = False,
    ) -> SeasonRunResult:
        """Process one season of a historical rebuild, advancing to `start_of_{next_year}`.

        If the season has zero official played matches (e.g. 2021), it is skipped
        without calling `end_season()` so career priors and win-link weights do not
        double-decay.
        """
        initial_predictor: Optional[BPRPredictor] = None
        if year <= FIRST_CHECKPOINT_YEAR:
            loaded = self.storage.load_start_of_season(year)
            if loaded is None:
                loaded = BPRPredictor()
                loaded.start_season(year)
                self.storage.save_start_of_season(year, loaded)
            initial_predictor = loaded

        return self._replay_season_internal(
            year=year,
            events=events,
            next_checkpoint_year=next_year,
            write_next_checkpoint_on_empty=True,
            now_utc=now_utc,
            initial_predictor=initial_predictor,
            allow_cold_start=allow_cold_start,
        )
