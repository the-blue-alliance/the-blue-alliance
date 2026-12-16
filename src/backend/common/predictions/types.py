"""BPR-local prediction payload TypedDicts (kept isolated until Datastore/API cutover)."""

from typing import (
    Dict,
    List,
    Literal,
    NamedTuple,
    NotRequired,
    Optional,
    Tuple,
    TypedDict,
)

from backend.common.consts.alliance_color import AllianceColor
from backend.common.models.event_predictions import (
    TEventStatMeanVars,
    TQualPlayoff,
    TRankingPredictionStats,
)
from backend.common.models.keys import MatchKey, TeamKey, Year

# Defined here (numpy-free) so storage/enqueue handlers and bpr share one version string.
# Bump whenever serialized BPRPredictor state or prediction semantics change incompatibly.
BPR_MODEL_VERSION = "bpr_v4.5"

BonusRPKey = Literal["rp_1", "rp_2", "rp_3"]


class ScoreGMM(TypedDict):
    weights: List[float]
    means: List[float]
    stds: List[float]


class AllianceMatchPrediction(TypedDict):
    """Per-alliance BPR match prediction payload.

    BPR emits canonical `prob_rp_1..prob_rp_3` keys aligned 1:1 with
    `GameSpecifics.ranking_bonus_rp_breakdown_fields()`.
    """

    score: float
    score_var: float
    score_gmm: NotRequired[ScoreGMM]
    expected_rp: NotRequired[float]
    median_rp: NotRequired[float]
    win_rp_prob: NotRequired[float]
    prob_rp_1: NotRequired[float]
    prob_rp_2: NotRequired[float]
    prob_rp_3: NotRequired[float]


class MatchPrediction(TypedDict):
    blue: AllianceMatchPrediction
    red: AllianceMatchPrediction
    winning_alliance: AllianceColor
    prob: float
    tie_prob: NotRequired[float]


class BrierScores(TypedDict):
    """Per-level Brier scores (`win_loss` plus canonical `rp_1..rp_3`)."""

    win_loss: NotRequired[float]
    rp_1: NotRequired[float]
    rp_2: NotRequired[float]
    rp_3: NotRequired[float]


class MatchPredictionStatsLevel(TypedDict):
    wl_accuracy: Optional[float]
    wl_accuracy_75: Optional[float]
    err_mean: Optional[float]
    err_var: Optional[float]
    brier_scores: BrierScores


TMatchPredictions = Dict[TQualPlayoff, Dict[MatchKey, MatchPrediction]]
TMatchPredictionStats = Dict[TQualPlayoff, MatchPredictionStatsLevel]


class RankingPrediction(NamedTuple):
    avg_rank: float
    min_rank: int
    median_rank: int
    max_rank: int
    avg_rp: float
    min_rp: int
    max_rp: int


TRankingPredictionsList = List[Tuple[TeamKey, RankingPrediction]]


class ShadowEventPredictions(TypedDict):
    """Shadow-mode per-event GCS payload mirroring TBA's target `EventPredictions` shape."""

    model_version: str
    match_predictions: TMatchPredictions
    match_prediction_stats: Optional[TMatchPredictionStats]
    stat_mean_vars: Optional[TEventStatMeanVars]
    ranking_predictions: Optional[TRankingPredictionsList]
    ranking_prediction_stats: Optional[TRankingPredictionStats]


class PredictionManifestDict(TypedDict):
    schema_version: int
    model_version: str
    python_version: str
    numpy_version: str
    state_sha256: str
    season: Year


class ShadowMetricsSummary(TypedDict):
    num_matches: int
    num_qual_matches: int
    num_playoff_matches: int
    win_accuracy: Optional[float]
    win_brier: Optional[float]
    score_mae: Optional[float]


class ShadowBPRSummary(ShadowMetricsSummary):
    max_payload_bytes: int


class ShadowDeltaSummary(TypedDict):
    win_accuracy: Optional[float]
    win_brier: Optional[float]
    score_mae: Optional[float]


class ShadowSeasonSummary(TypedDict):
    year: Year
    model_version: str
    generated_utc: str
    num_events: int
    num_events_with_legacy: int
    bpr: ShadowBPRSummary
    bpr_matched: ShadowMetricsSummary
    legacy: ShadowMetricsSummary
    delta_bpr_minus_legacy: ShadowDeltaSummary
