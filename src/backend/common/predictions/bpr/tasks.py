"""Per-season scoring partitions measured from one alliance's official breakdown (`bpr`).

Each supported season splits an alliance's shared points (everything not already credited
to an individual robot) four ways: autonomous actions, one main task, and two alternates.
The four views overlap, so they are never added together. Only `update()` may read these;
no prediction sees the breakdown of the match being predicted.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Mapping, NamedTuple, Optional, Sequence, Tuple

import numpy as np

from backend.common.models.keys import TeamKey, Year
from backend.common.predictions.bpr.rulebook import finite_num, ScoreEvidence

# Main shared task. Never use a field that belongs to one specific robot station.
TASKS: Dict[Year, Tuple[str, ...]] = {
    2016: ("teleopBoulderPoints",),
    2017: ("teleopTakeoffPoints",),
    2018: ("teleopScaleOwnershipSec",),
    2019: ("hatchPanelPoints",),
    2020: ("teleopCellPoints",),
    2022: tuple(f"teleopCargoUpper{q}" for q in ("Blue", "Red", "Near", "Far")),
    2023: ("linkPoints",),
    2024: ("teleopSpeakerNoteAmplifiedCount",),
    2025: ("algaePoints",),
    2026: ("endgamePoints",),  # Inside hubScore
}
_TASK_POINT_VALUE: Dict[Year, float] = {2022: 2.0, 2024: 5.0}

# Autonomous actions only. Movement and docking are already credited to robot stations, and
# the 2019 sandstorm has no separate shared autonomous score in the published breakdown.
AUTO_ACTIONS: Dict[Year, Tuple[str, ...]] = {
    2016: ("autoBoulderPoints",),
    2017: ("autoRotorPoints", "autoFuelPoints"),
    2018: ("autoOwnershipPoints",),
    2020: ("autoCellPoints",),
    2022: ("autoCargoPoints",),
    2023: ("autoGamePiecePoints",),
    2024: ("autoTotalNotePoints",),
    2025: ("autoCoralPoints",),
    2026: ("autoPoints",),  # Inside hubScore, not the overall auto + tower score
}

_MOVEMENT: Dict[Year, Tuple[str, Tuple[str, ...]]] = {
    2016: ("robot{}Auto", ("Reached", "Crossed")),
    2017: ("robot{}Auto", ("Mobility",)),
    2018: ("autoRobot{}", ("AutoRun",)),
    2019: ("habLineRobot{}", ("CrossedHabLineInSandstorm",)),
    2020: ("initLineRobot{}", ("Exited",)),
    2022: ("taxiRobot{}", ("Yes",)),
    2023: ("mobilityRobot{}", ("Yes",)),
    2024: ("autoLineRobot{}", ("Yes",)),
    2025: ("autoLineRobot{}", ("Yes",)),
    2026: ("autoTowerRobot{}", ("Level1",)),
}
_ROCKET_POINTS = {"Panel": 2.0, "PanelAndCargo": 5.0, "Cargo": 3.0}
_QUADRANTS = ("Blue", "Red", "Near", "Far")


class AllianceCredits(NamedTuple):
    """One alliance's measured credits, with teams and robot rows in sorted-team order."""

    teams: Tuple[TeamKey, ...]
    shared: np.ndarray  # [total, auto, task, alt 1, alt 2, sum of robot]; nan = unknown
    robot: np.ndarray
    moved: Tuple[Optional[bool], ...]


def _mobility(season: Year, bd: Mapping[str, Any], station: int) -> Optional[bool]:
    template, moved_states = _MOVEMENT[season]
    state = bd.get(template.format(station))
    return None if state is None else state in moved_states


def _points(bd: Mapping[str, Any], *terms: Tuple[str, float]) -> Optional[float]:
    """Weighted sum of nonnegative fields, or None if any field is missing or invalid."""
    total = 0.0
    for key, weight in terms:
        value = finite_num(bd.get(key))
        if value is None or value < 0.0:
            return None
        total += weight * value
    return total


def _rocket_points(bd: Mapping[str, Any], levels: Tuple[str, ...]) -> Optional[float]:
    total = 0.0
    for level in levels:
        for lr in ("Left", "Right"):
            for depth in ("Near", "Far"):
                state = bd.get(f"{level}{lr}Rocket{depth}")
                if state is None:
                    return None
                total += _ROCKET_POINTS.get(state, 0.0)
    return total


def _alternate_tasks(
    season: Year, bd: Mapping[str, Any]
) -> Tuple[Optional[float], Optional[float]]:
    """Two further partitions of the same shared points."""
    if season == 2016:
        return (
            _points(bd, ("teleopScalePoints", 1)),
            _points(bd, ("teleopBouldersLow", 2), ("autoBouldersLow", 5)),
        )
    if season == 2017:
        return (
            _points(bd, ("autoFuelPoints", 1), ("teleopFuelPoints", 1)),
            _points(bd, ("teleopRotorPoints", 1)),
        )
    if season == 2018:
        return (
            _points(bd, ("vaultPoints", 1)),
            _points(bd, ("teleopSwitchOwnershipSec", 1)),
        )
    if season == 2019:
        return (
            _rocket_points(bd, ("low", "mid", "top")),
            _rocket_points(bd, ("mid", "top")),
        )
    if season == 2020:
        return (
            _points(bd, ("autoCellsInner", 6), ("teleopCellsInner", 3)),
            _points(bd, ("autoCellsBottom", 2), ("teleopCellsBottom", 1)),
        )
    if season == 2022:
        return (
            _points(bd, *((f"autoCargoUpper{q}", 4) for q in _QUADRANTS)),
            _points(bd, *((f"teleopCargoLower{q}", 1) for q in _QUADRANTS)),
        )
    if season == 2023:
        # The final community includes auto pieces, so never add the auto count again.
        grid = bd.get("teleopCommunity")
        top = grid.get("T") if isinstance(grid, Mapping) else None
        return (
            _points(bd, ("teleopGamePieceCount", 2)),
            (
                5.0 * sum(piece in ("Cone", "Cube") for piece in top)
                if isinstance(top, (list, tuple))
                else None
            ),
        )
    if season == 2024:
        return (
            _points(
                bd,
                ("teleopAmpNoteCount", 1),
                ("teleopSpeakerNoteCount", 1),
                ("teleopSpeakerNoteAmplifiedCount", 1),
            ),
            _points(bd, ("teleopAmpNoteCount", 1)),
        )
    if season == 2025:
        return (
            _points(bd, ("teleopCoralPoints", 1)),
            _points(bd, ("netAlgaeCount", 4)),
        )
    if season == 2026:
        return (
            _points(bd, ("transitionPoints", 1)),
            _points(bd, ("shift1Points", 1), ("shift2Points", 1)),
        )
    return None, None


def alliance_credits(
    season: Year,
    teams: Sequence[TeamKey],
    evidence: ScoreEvidence,
    bd: Optional[Mapping[str, Any]],
) -> Optional[AllianceCredits]:
    """Measure one alliance, or return None when its shared total cannot be trusted.

    A partition that is missing or outside `[0, total]` is nan, which leaves the total and
    the robot credits usable.
    """
    if season not in TASKS or not bd:
        return None
    source = bd.get("hubScore") if season == 2026 else bd
    if (
        not isinstance(source, Mapping)
        or evidence.total is None
        or evidence.robot is None
        or evidence.foul is None
    ):
        return None
    robot_sum = sum(evidence.robot)
    total = evidence.total - evidence.foul - robot_sum

    def _within_total(points: Optional[float]) -> float:
        return points if points is not None and 0.0 <= points <= total else math.nan

    auto = (
        _points(source, *((key, 1.0) for key in AUTO_ACTIONS[season]))
        if season in AUTO_ACTIONS
        else 0.0
    )
    value = _TASK_POINT_VALUE.get(season, 1.0)
    task = _within_total(_points(source, *((key, value) for key in TASKS[season])))
    partitions = (auto, *_alternate_tasks(season, source))
    auto_pts, alt_1, alt_2 = (_within_total(points) for points in partitions)

    order = sorted(range(len(teams)), key=lambda i: teams[i])
    return AllianceCredits(
        teams=tuple(teams[i] for i in order),
        shared=np.array((total, auto_pts, task, alt_1, alt_2, robot_sum), dtype=float),
        robot=np.array([evidence.robot[i] for i in order], dtype=float),
        moved=tuple(
            None if math.isnan(task) else _mobility(season, bd, i + 1) for i in order
        ),
    )
