"""BPR-local prediction payload TypedDicts (kept isolated until Datastore/API cutover)."""

from typing import List, Literal, NotRequired, TypedDict

from backend.common.consts.alliance_color import AllianceColor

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
