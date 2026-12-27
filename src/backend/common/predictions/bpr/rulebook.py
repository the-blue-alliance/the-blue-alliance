"""Self-contained FRC rulebook tables and TBA breakdown extractors (2016–2026) for `bpr`.

Zero cross-model dependencies. Covers per-station robot point attribution (including the
2026 2-robot AUTO TOWER cap), foul transfers, 2016/2017 playoff threshold bonuses, event
tier resolution (including `"cc"` in Championship codes), and bonus RP rules.
"""

from __future__ import annotations

import datetime
import math
from typing import (
    Any,
    Callable,
    Dict,
    List,
    Literal,
    Mapping,
    NamedTuple,
    Optional,
    Sequence,
    Tuple,
    TypeVar,
    Union,
)

from backend.common.consts.event_type import EventType
from backend.common.game_specific.base import SeasonGameConfig
from backend.common.game_specific.registry import get_game
from backend.common.models.keys import EventKey, Year
from backend.common.predictions.types import BonusRPKey

_T = TypeVar("_T")
Tier = Literal["reg", "dcmp", "cmp"]

# ------------------------------------------------------------- event tiers
_CMP_CODES = frozenset(
    {
        "arc",
        "cars",
        "carv",
        "cur",
        "dal",
        "dar",
        "gal",
        "hop",
        "joh",
        "mil",
        "new",
        "roe",
        "tes",
        "tur",
        "cmp",
        "cmptx",
        "cmpmo",
        "cmpmi",
        "cc",
    }
)
_EVENT_TYPE_TIER: Dict[EventType, Tier] = {
    EventType.REGIONAL: "reg",
    EventType.DISTRICT: "reg",
    EventType.DISTRICT_CMP: "dcmp",
    EventType.CMP_DIVISION: "cmp",
    EventType.CMP_FINALS: "cmp",
    EventType.DISTRICT_CMP_DIVISION: "dcmp",
}


def tier_of(event_key: EventKey, event_type: Optional[EventType] = None) -> Tier:
    """Return 'reg', 'dcmp', or 'cmp'. TBA event_type is authoritative when given."""
    if event_type is not None and event_type in _EVENT_TYPE_TIER:
        return _EVENT_TYPE_TIER[event_type]
    code = event_key[4:].lower()
    if code in _CMP_CODES:
        return "cmp"
    return "dcmp" if "cmp" in code else "reg"


# ----------------------------------------------------------- season tables
TIER_THRESHOLDS: Dict[Year, Dict[Tier, Dict[str, int]]] = {
    2016: {
        "reg": {"tower": 8},
        "dcmp": {"tower": 8},
        "cmp": {"tower": 10},
    },
    2023: {"reg": {"links": 5}, "dcmp": {"links": 5}, "cmp": {"links": 6}},
    2024: {
        "reg": {"notes": 18, "notes_coop": 15},
        "dcmp": {"notes": 21, "notes_coop": 18},
        "cmp": {"notes": 25, "notes_coop": 21},
    },
    2025: {
        "reg": {"coral": 5, "barge": 14},
        "dcmp": {"coral": 5, "barge": 14},
        "cmp": {"coral": 7, "barge": 16},
    },
    2026: {
        "reg": {"energized": 100, "supercharged": 360, "traversal": 50},
        "dcmp": {"energized": 240, "supercharged": 360, "traversal": 50},
        "cmp": {"energized": 360, "supercharged": 500, "traversal": 50},
    },
}

CHARGE_AUTO_PTS_2023 = (0, 8, 12)
CHARGE_EG_PTS_2023 = (0, 6, 10)
TOWER_TELEOP_2026 = {"Level1": 1, "Level2": 2, "Level3": 3}
TOWER_TELEOP_PTS_2026 = (0, 10, 20, 30)
TOWER_AUTO_PTS_2026 = 15
TOWER_AUTO_MAX_2026 = 2

ROBOT_DEFS: Dict[int, Dict[str, Tuple[str, Dict[str, int], Tuple[int, ...]]]] = {
    2018: {
        "autorun": ("autoRobot{n}", {"AutoRun": 1}, (0, 1)),
        "climb": ("endgameRobot{n}", {"Climbing": 1}, (0, 1)),
    },
    2019: {
        "hab": (
            "endgameRobot{n}",
            {"HabLevel1": 1, "HabLevel2": 2, "HabLevel3": 3},
            (0, 3, 6, 12),
        )
    },
    2020: {"eg": ("endgameRobot{n}", {"Park": 1, "Hang": 2}, (0, 5, 25))},
    2021: {"eg": ("endgameRobot{n}", {"Park": 1, "Hang": 2}, (0, 5, 25))},
    2022: {
        "hang": (
            "endgameRobot{n}",
            {"Low": 1, "Mid": 2, "High": 3, "Traversal": 4},
            (0, 4, 6, 10, 15),
        )
    },
    2023: {
        "charge": (
            "",
            {},
            tuple(a + e for a in CHARGE_AUTO_PTS_2023 for e in CHARGE_EG_PTS_2023),
        ),
    },
    2024: {
        "stage": (
            "endGameRobot{n}",
            {"Parked": 1, "StageLeft": 2, "StageRight": 2, "CenterStage": 2},
            (0, 1, 3),
        ),
    },
    2025: {
        "leave": ("autoLineRobot{n}", {"Yes": 1}, (0, 1)),
        "barge": (
            "endGameRobot{n}",
            {"Parked": 1, "ShallowCage": 2, "DeepCage": 3},
            (0, 2, 6, 12),
        ),
    },
    2026: {
        "tower": (
            "",
            {},
            tuple(
                TOWER_AUTO_PTS_2026 * a + TOWER_TELEOP_PTS_2026[e]
                for a in (0, 1)
                for e in range(4)
            ),
        ),
    },
}


def _def_pts(season: int, name: str) -> Tuple[str, Dict[str, int]]:
    tmpl, mapping, pts = ROBOT_DEFS[season][name]
    return tmpl, {label: pts[idx] for label, idx in mapping.items()}


_SIMPLE_ROBOT_PTS: Dict[int, List[Tuple[str, Dict[str, int]]]] = {
    2016: [("robot{n}Auto", {"Reached": 2, "Crossed": 10})],
    2017: [("robot{n}Auto", {"Mobility": 5})],
    2018: [
        ("autoRobot{n}", {"AutoRun": 5}),
        ("endgameRobot{n}", {"Parking": 5, "Climbing": 30}),
    ],
    2019: [_def_pts(2019, "hab")],
    2020: [("initLineRobot{n}", {"Exited": 5}), _def_pts(2020, "eg")],
    2021: [("initLineRobot{n}", {"Exited": 5}), _def_pts(2021, "eg")],
    2022: [("taxiRobot{n}", {"Yes": 2}), _def_pts(2022, "hang")],
    2023: [("mobilityRobot{n}", {"Yes": 3})],
    2024: [("autoLineRobot{n}", {"Yes": 2}), _def_pts(2024, "stage")],
    2025: [("autoLineRobot{n}", {"Yes": 3}), _def_pts(2025, "barge")],
    # 2026 REBUILT, Game Manual Table 6-4 (2-robot AUTO cap enforced in robot_points).
    2026: [
        ("autoTowerRobot{n}", {"Level1": TOWER_AUTO_PTS_2026}),
        (
            "endGameTowerRobot{n}",
            {k: TOWER_TELEOP_PTS_2026[i] for k, i in TOWER_TELEOP_2026.items()},
        ),
    ],
}
SUPPORTED_SEASONS = frozenset(_SIMPLE_ROBOT_PTS)
SUPPORTED_BONUS_SEASONS = SUPPORTED_SEASONS

SUM_DEFS: Dict[int, Tuple[str, ...]] = {
    2016: ("damaged", "boulders", "faces"),
    2017: ("kpa", "rotors"),
    2019: ("rocket",),
    2020: ("cells",),
    2021: ("cells",),
    2022: ("acargo", "tcargo"),
    2023: ("links", "coopgp"),
    2024: ("notes",),
    2025: ("acoral", "L1", "L2", "L3", "L4"),
    2026: ("fuel",),
}
BIN_DEFS: Dict[int, Tuple[str, ...]] = {
    2018: ("switch0", "lev"),
    2020: ("level",),
    2021: ("level",),
    2024: ("coop",),
    2025: ("coop",),
}

_SUM_KEY_SPECS: Dict[int, Tuple[Tuple[str, Tuple[str, ...]], ...]] = {
    2016: (
        (
            "boulders",
            (
                "autoBouldersHigh",
                "autoBouldersLow",
                "teleopBouldersHigh",
                "teleopBouldersLow",
            ),
        ),
    ),
    2017: (("kpa", ("autoFuelPoints", "teleopFuelPoints")),),
    2020: (
        (
            "cells",
            (
                "autoCellsBottom",
                "autoCellsOuter",
                "autoCellsInner",
                "teleopCellsBottom",
                "teleopCellsOuter",
                "teleopCellsInner",
            ),
        ),
    ),
    2021: (
        (
            "cells",
            (
                "autoCellsBottom",
                "autoCellsOuter",
                "autoCellsInner",
                "teleopCellsBottom",
                "teleopCellsOuter",
                "teleopCellsInner",
            ),
        ),
    ),
    2022: (("acargo", ("autoCargoTotal",)),),
    2023: (("coopgp", ("coopGamePieceCount",)),),
    2024: (
        (
            "notes",
            (
                "autoAmpNoteCount",
                "autoSpeakerNoteCount",
                "teleopAmpNoteCount",
                "teleopSpeakerNoteCount",
                "teleopSpeakerNoteAmplifiedCount",
            ),
        ),
    ),
    2025: (("acoral", ("autoCoralCount",)),),
}
_SUM_COUNT_SPECS: Dict[
    int, Tuple[Tuple[str, Tuple[str, ...], Callable[[Any], bool], bool], ...]
] = {
    2016: (
        (
            "damaged",
            tuple(f"position{i}crossings" for i in range(1, 6)),
            lambda v: v >= 2.0,
            True,
        ),
        (
            "faces",
            ("towerFaceA", "towerFaceB", "towerFaceC"),
            lambda v: v in ("Challenged", "Scaled"),
            False,
        ),
    ),
    2017: (("rotors", tuple(f"rotor{i}Engaged" for i in range(1, 5)), bool, False),),
}
_BIN_SPECS: Dict[int, Tuple[Tuple[str, str, Callable[[Any], bool], bool], ...]] = {
    2018: (
        ("switch0", "autoSwitchAtZero", bool, False),
        ("lev", "vaultLevitatePlayed", lambda v: v >= 3.0, True),
    ),
    2020: (("level", "endgameRungIsLevel", lambda v: v == "IsLevel", False),),
    2021: (("level", "endgameRungIsLevel", lambda v: v == "IsLevel", False),),
    2024: (("coop", "coopNotePlayed", bool, False),),
    2025: (("coop", "coopertitionCriteriaMet", bool, False),),
}


class _SimpleRule(NamedTuple):
    rp_key: BonusRPKey
    field: str
    cutoff: Optional[Union[float, str]] = None


_SIMPLE_RULES: Dict[Year, Tuple[_SimpleRule, ...]] = {
    2019: (_SimpleRule("rp_2", "habClimbPoints", 15.0),),
    # 2020/2021: rp_1=Energized, rp_2=Operational (matches GameSpecifics2020).
    2020: (
        _SimpleRule("rp_1", "stage3Activated"),
        _SimpleRule("rp_2", "endgamePoints", 65.0),
    ),
    2021: (
        _SimpleRule("rp_1", "stage3Activated"),
        _SimpleRule("rp_2", "endgamePoints", 65.0),
    ),
    2022: (_SimpleRule("rp_2", "endgamePoints", 16.0),),
    2023: (_SimpleRule("rp_2", "totalChargeStationPoints", 26.0),),
    2025: (_SimpleRule("rp_3", "endGameBargePoints", "barge"),),
    2026: (_SimpleRule("rp_3", "totalTowerPoints", "traversal"),),
}


# -------------------------------------------------------- shared helpers
def clamp(x: float, lo: float, hi: float) -> float:
    """Clamp `x` to `[lo, hi]` while preserving NaN (never masking corruption)."""
    return lo if x < lo else (hi if x > hi else x)


def dt_to_epoch(dt: Optional[datetime.datetime]) -> Optional[int]:
    """Convert naive-UTC (Datastore) or timezone-aware datetime to integer Unix seconds."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return int(dt.timestamp())


def game_for_season(season: Year) -> SeasonGameConfig:
    """Return TBA GameSpecifics for `season`, mapping 2021 Infinite Recharge to 2020."""
    return get_game(2020 if season == 2021 else season)


def finite_num(v: Any) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None
    try:
        val = float(v)
    except TypeError, ValueError:
        return None
    return val if math.isfinite(val) else None


def _sum_keys(bd: Mapping[str, Any], keys: Tuple[str, ...]) -> Optional[float]:
    if len(keys) == 1:
        return finite_num(bd.get(keys[0]))
    tot = 0.0
    for k in keys:
        fv = finite_num(bd.get(k))
        if fv is None:
            return None
        tot += fv
    return tot


def _station_values(
    n_robots: int, fn: Callable[[int], Optional[_T]]
) -> Optional[List[_T]]:
    vals: List[_T] = []
    for n in range(1, n_robots + 1):
        v = fn(n)
        if v is None:
            return None
        vals.append(v)
    return vals


def _count_matching(
    bd: Mapping[str, Any],
    keys: Sequence[str],
    pred: Callable[[Any], bool],
    numeric: bool = False,
) -> Optional[int]:
    vals = [finite_num(bd.get(k)) if numeric else bd.get(k) for k in keys]
    return sum(1 for v in vals if pred(v)) if all(v is not None for v in vals) else None


def _mutual_coop(bd: Mapping[str, Any], obd: Mapping[str, Any]) -> Optional[bool]:
    own = bd.get("coopertitionCriteriaMet")
    return (
        None
        if own is None
        else (bool(own) and bool(obd.get("coopertitionCriteriaMet")))
    )


def reef_coop(bd: Mapping[str, Any]) -> Optional[bool]:
    """2025 REEFSCAPE Coopertition criterion; a missing flag is unknown, not a failed criterion."""
    flag = bd.get("coopertitionCriteriaMet")
    if isinstance(flag, bool) or (isinstance(flag, int) and flag in (0, 1)):
        return bool(flag)
    count = finite_num(bd.get("wallAlgaeCount"))
    if count is None or count < 0 or not count.is_integer():
        return None
    return count >= 2


def _points_2019_sandstorm(b: Mapping[str, Any], n: int) -> Optional[float]:
    line, lvl = b.get(f"habLineRobot{n}"), b.get(f"preMatchLevelRobot{n}")
    if line is None or lvl is None:
        return None
    if line != "CrossedHabLineInSandstorm":
        return 0.0
    return {"HabLevel1": 3.0, "HabLevel2": 6.0}.get(str(lvl), 0.0)


def _charge_2023(
    bd: Mapping[str, Any], n: int, include_park: bool = False, auto_div: int = 1
) -> Optional[float]:
    a, e = bd.get(f"autoChargeStationRobot{n}"), bd.get(f"endGameChargeStationRobot{n}")
    if a is None or e is None:
        return None
    pts: float = 0
    if a == "Docked":
        ap = 12 if bd.get("autoBridgeState") == "Level" else 8
        pts += ap / auto_div if auto_div > 1 else ap
    if e == "Docked":
        pts += 10 if bd.get("endGameBridgeState") == "Level" else 6
    elif include_park and e == "Park":
        pts += 2
    return pts


def _charge_state_2023(bd: Mapping[str, Any], n: int) -> Optional[int]:
    """Encode 2023 Charge Station state as 3 * auto_idx + eg_idx (auto cap enforced in BonusModel)."""
    a, e = bd.get(f"autoChargeStationRobot{n}"), bd.get(f"endGameChargeStationRobot{n}")
    if a is None or e is None:
        return None
    ia = (2 if bd.get("autoBridgeState") == "Level" else 1) if a == "Docked" else 0
    ie = (2 if bd.get("endGameBridgeState") == "Level" else 1) if e == "Docked" else 0
    return 3 * ia + ie


def _tower_state_2026(bd: Mapping[str, Any], n: int) -> Optional[int]:
    a, e = bd.get(f"autoTowerRobot{n}"), bd.get(f"endGameTowerRobot{n}")
    if a is None or e is None:
        return None
    return 4 * int(a == "Level1") + TOWER_TELEOP_2026.get(str(e), 0)


def _fuel_2026(bd: Mapping[str, Any]) -> Optional[float]:
    """2026 REBUILT active-HUB FUEL count (`hubScore.totalPoints`)."""
    hub = bd.get("hubScore")
    return finite_num(hub.get("totalPoints")) if isinstance(hub, Mapping) else None


def _reef_levels(bd: Mapping[str, Any]) -> Optional[List[int]]:
    """2025 REEFSCAPE reef coral counts [L1, L2, L3, L4], or None if breakdown is partial."""
    tr, ar = bd.get("teleopReef"), bd.get("autoReef")
    if not isinstance(tr, Mapping) or not isinstance(ar, Mapping):
        return None
    t_tr, t_ar = finite_num(tr.get("trough")), finite_num(ar.get("trough"))
    if t_tr is None or t_ar is None:
        return None
    levels = [int(t_tr + t_ar)]
    for row in ("botRow", "midRow", "topRow"):
        rt, ra = tr.get(row), ar.get(row)
        if not isinstance(rt, Mapping) or not isinstance(ra, Mapping):
            return None
        levels.append(
            len({k for k, v in rt.items() if v} | {k for k, v in ra.items() if v})
        )
    return levels


def _rocket_max(bd: Mapping[str, Any]) -> Optional[int]:
    val = {"Panel": 1, "PanelAndCargo": 2, "Cargo": 1}
    best = 0
    for side in ("Near", "Far"):
        tot = 0
        for lvl in ("low", "mid", "top"):
            for lr in ("Left", "Right"):
                raw = bd.get(f"{lvl}{lr}Rocket{side}")
                if raw is None:
                    return None
                tot += val.get(str(raw), 0)
        best = max(best, tot)
    return best


def _robot_state(
    season: int, bd: Mapping[str, Any], tmpl: str, table: Mapping[str, int], n: int
) -> Optional[int]:
    if season == 2019:
        # A robot that never left its starting HAB level earns no climb credit.
        line = bd.get(f"habLineRobot{n}")
        if line is None or line == "None":
            return None if line is None else 0
    if season == 2023:
        return _charge_state_2023(bd, n)
    if season == 2026:
        return _tower_state_2026(bd, n)
    v = bd.get(tmpl.format(n=n))
    return None if v is None else table.get(str(v), 0)


# ----------------------------------------------------------- extractors
def robot_points(
    season: Year,
    alliance_breakdown: Optional[Mapping[str, Any]],
    n_robots: int,
) -> Optional[List[float]]:
    """Return per-station robot points, or None if the season or breakdown is unsupported."""
    if not alliance_breakdown or season not in _SIMPLE_ROBOT_PTS:
        return None
    b = alliance_breakdown
    specs = _SIMPLE_ROBOT_PTS[season]
    if season == 2026:
        tele_tbl = specs[1][1]

        def _station_2026(n: int) -> Optional[Tuple[bool, float]]:
            a, e = b.get(f"autoTowerRobot{n}"), b.get(f"endGameTowerRobot{n}")
            if a is None or e is None:
                return None
            return str(a) == "Level1", float(tele_tbl.get(str(e), 0))

        parsed = _station_values(n_robots, _station_2026)
        if parsed is None:
            return None
        n_auto = sum(af for af, _ in parsed)
        cap_pts = TOWER_AUTO_MAX_2026 * TOWER_AUTO_PTS_2026
        auto_each = (
            float(TOWER_AUTO_PTS_2026)
            if n_auto <= TOWER_AUTO_MAX_2026
            else (cap_pts / n_auto)
        )
        return [(auto_each if af else 0.0) + tp for af, tp in parsed]

    auto_div_2023 = (
        max(
            sum(
                b.get(f"autoChargeStationRobot{i}") == "Docked"
                for i in range(1, n_robots + 1)
            ),
            1,
        )
        if season == 2023
        else 1
    )

    def _station(n: int) -> Optional[float]:
        if season == 2019:
            # A robot still on its starting level earns neither departure nor climb points.
            tmpl, table, levels = ROBOT_DEFS[2019]["hab"]
            state = _robot_state(2019, b, tmpl, table, n)
            departure = _points_2019_sandstorm(b, n)
            if state is None or departure is None:
                return None
            return departure + levels[state]
        pts = 0.0
        for tmpl, table in specs:
            v = b.get(tmpl.format(n=n))
            if v is None:
                return None
            pts += float(table.get(str(v), 0))
        if season == 2023:
            extra = _charge_2023(b, n, include_park=True, auto_div=auto_div_2023)
            if extra is None:
                return None
            pts += extra
        return pts

    return _station_values(n_robots, _station)


def foul_points(alliance_breakdown: Optional[Mapping[str, Any]]) -> Optional[float]:
    """Points this alliance received from opponent fouls."""
    if not alliance_breakdown:
        return None
    v = alliance_breakdown.get("foulPoints")
    return finite_num(alliance_breakdown.get("foul_points") if v is None else v)


def playoff_bonus_points(
    season: Year,
    alliance_breakdown: Optional[Mapping[str, Any]],
    is_qm: bool = False,
) -> float:
    """Points awarded only for playoff threshold bonuses in 2016 and 2017."""
    if is_qm or not alliance_breakdown or season not in (2016, 2017):
        return 0.0
    keys = (
        ("breachPoints", "capturePoints")
        if season == 2016
        else ("kPaBonusPoints", "rotorBonusPoints")
    )
    return sum(
        (v for k in keys if (v := finite_num(alliance_breakdown.get(k))) is not None),
        0.0,
    )


class ScoreEvidence(NamedTuple):
    """One alliance's physical score components, or all None when they cannot be trusted."""

    total: Optional[
        float
    ]  # Includes fouls; excludes adjustments and playoff-only bonuses
    robot: Optional[List[float]]
    foul: Optional[float]


_NO_EVIDENCE = ScoreEvidence(None, None, None)


def score_evidence(
    season: Year,
    score: float,
    bd: Optional[Mapping[str, Any]],
    n_robots: int,
    is_qm: bool,
) -> ScoreEvidence:
    """Return the physical total, per-robot credits, and fouls behind an official score.

    Reconciles `adjustPoints` before subtracting playoff-only bonuses. If the published
    components cannot substantiate a correction, this side is masked rather than teaching
    the model zero production or a negative shared score. Official results never change.
    """
    foul = foul_points(bd)
    total = float(score)
    if season not in SUPPORTED_SEASONS:
        return ScoreEvidence(total, None, foul)
    robot = robot_points(season, bd, n_robots)
    if bd and bd.get("adjustPoints"):
        adj = finite_num(bd["adjustPoints"])
        auto, tele = finite_num(bd.get("autoPoints")), finite_num(
            bd.get("teleopPoints")
        )
        # CHARGED UP reports links outside the auto/teleop subtotals.
        links = finite_num(bd.get("linkPoints")) if season == 2023 else 0.0
        if (
            adj is None
            or auto is None
            or tele is None
            or foul is None
            or links is None
            or min(auto, tele, foul, links) < 0.0
            or finite_num(bd.get("totalPoints", score)) != score
            or auto + tele + links + foul + adj != score
        ):
            return _NO_EVIDENCE
        total -= adj
    total -= playoff_bonus_points(season, bd, is_qm)
    if (
        not math.isfinite(total)
        or total < 0.0
        or (foul is not None and total < foul + sum(robot or ()))
    ):
        return _NO_EVIDENCE
    return ScoreEvidence(total, robot, foul)


def sum_obs(season: Year, bd: Optional[Mapping[str, Any]]) -> Dict[str, float]:
    if not bd:
        return {}
    out: Dict[str, float] = {}
    for name, keys, pred, numeric in _SUM_COUNT_SPECS.get(season, ()):
        if (cnt := _count_matching(bd, keys, pred, numeric=numeric)) is not None:
            out[name] = float(cnt)
    for name, keys in _SUM_KEY_SPECS.get(season, ()):
        if (val := _sum_keys(bd, keys)) is not None:
            out[name] = val
    if season == 2019 and (rmax := _rocket_max(bd)) is not None:
        out["rocket"] = float(rmax)
    elif (
        season == 2022
        and "acargo" in out
        and (total := finite_num(bd.get("matchCargoTotal"))) is not None
    ):
        out["tcargo"] = max(total - out["acargo"], 0.0)
    elif season == 2023 and (lp := finite_num(bd.get("linkPoints"))) is not None:
        out["links"] = float(int(lp) // 5)
    elif season == 2025 and (lv := _reef_levels(bd)) is not None:
        out.update({f"L{i + 1}": float(c) for i, c in enumerate(lv)})
    elif season == 2026 and (fuel := _fuel_2026(bd)) is not None:
        out["fuel"] = fuel
    return out


def robot_obs(
    season: Year, bd: Optional[Mapping[str, Any]], n_robots: int
) -> Dict[str, List[int]]:
    if not bd:
        return {}
    out: Dict[str, List[int]] = {}
    for name, (tmpl, table, _) in ROBOT_DEFS.get(season, {}).items():
        states = _station_values(
            n_robots, lambda n: _robot_state(season, bd, tmpl, table, n)
        )
        if states:
            out[name] = states
    return out


def bin_obs(
    season: Year, bd: Optional[Mapping[str, Any]], robot: Dict[str, List[int]]
) -> Dict[str, int]:
    if not bd or (season in (2020, 2021) and 2 not in robot.get("eg", ())):
        return {}
    out: Dict[str, int] = {}
    for name, key, pred, numeric in _BIN_SPECS.get(season, ()):
        raw = finite_num(bd.get(key)) if numeric else bd.get(key)
        if season == 2025 and name == "coop":
            raw = reef_coop(bd)
        if raw is not None:
            out[name] = int(pred(raw))
    return out


def rule_met(
    season: Year,
    tier: Tier,
    bd: Optional[Mapping[str, Any]],
    obd: Optional[Mapping[str, Any]],
) -> Dict[BonusRPKey, int]:
    """Rule outcome computed strictly from TBA breakdown fields (excluding foul awards)."""
    if not bd:
        return {}
    g = bd.get
    obd_map: Mapping[str, Any] = obd or {}
    tmap = TIER_THRESHOLDS.get(season, {})
    thr = tmap.get(tier) or tmap.get("reg", {})
    out: Dict[BonusRPKey, int] = {}
    s = sum_obs(season, bd) if season in (2016, 2017, 2024) else {}
    if season == 2016:
        if "damaged" in s:
            out["rp_1"] = int(s["damaged"] >= 4)
        if "boulders" in s and "faces" in s:
            out["rp_2"] = int(s["boulders"] >= thr["tower"] and s["faces"] >= 3)
    elif season == 2017:
        if "kpa" in s:
            out["rp_1"] = int(s["kpa"] >= 40)
        if "rotors" in s:
            out["rp_2"] = int(s["rotors"] >= 4)
    elif season == 2018:
        runs = _count_matching(
            bd, ("autoRobot1", "autoRobot2", "autoRobot3"), lambda v: v == "AutoRun"
        )
        if runs is not None and (sw0 := g("autoSwitchAtZero")) is not None:
            out["rp_1"] = int(runs >= 3 and bool(sw0))
        climbs = _count_matching(
            bd, tuple(f"endgameRobot{i}" for i in (1, 2, 3)), lambda v: v == "Climbing"
        )
        if (
            climbs is not None
            and (lev := finite_num(g("vaultLevitatePlayed"))) is not None
        ):
            out["rp_2"] = int(climbs + int(lev >= 3.0) >= 3)
    elif season == 2019:
        rn, rf = g("completedRocketNear"), g("completedRocketFar")
        if rn is not None and rf is not None:
            out["rp_1"] = int(bool(rn) or bool(rf))
    elif season == 2022:
        cargo, q = finite_num(g("matchCargoTotal")), g("quintetAchieved")
        if cargo is not None and q is not None:
            out["rp_1"] = int(cargo >= 20.0 or (bool(q) and cargo >= 18.0))
    elif season == 2023:
        lp, coop = finite_num(g("linkPoints")), _mutual_coop(bd, obd_map)
        if lp is not None and coop is not None:
            out["rp_1"] = int(int(lp) // 5 >= thr["links"] - int(coop))
    elif season == 2024:
        if "notes" in s and (coop_v := g("coopertitionBonusAchieved")) is not None:
            out["rp_1"] = int(s["notes"] >= thr["notes_coop" if coop_v else "notes"])
        onstage = _count_matching(
            bd,
            ("endGameRobot1", "endGameRobot2", "endGameRobot3"),
            lambda v: v in ("StageLeft", "StageRight", "CenterStage"),
        )
        if (
            onstage is not None
            and (sp := finite_num(g("endGameTotalStagePoints"))) is not None
        ):
            out["rp_2"] = int(sp >= 10.0 and onstage >= 2)
    elif season == 2025:
        leaves = _count_matching(
            bd,
            ("autoLineRobot1", "autoLineRobot2", "autoLineRobot3"),
            lambda v: v == "Yes",
        )
        if leaves is not None and (ac := finite_num(g("autoCoralCount"))) is not None:
            out["rp_1"] = int(leaves == 3 and ac >= 1.0)
        lv = _reef_levels(bd)
        if lv is not None:
            n_levels = sum(1 for c in lv if c >= thr["coral"])
            coop_flags = (reef_coop(bd), reef_coop(obd_map))
            # Only exactly three qualifying levels depend on mutual cooperation.
            if n_levels != 3 or False in coop_flags or None not in coop_flags:
                out["rp_2"] = int(n_levels == 4 or (n_levels == 3 and all(coop_flags)))
    elif season == 2026 and (fuel := _fuel_2026(bd)) is not None:
        out["rp_1"] = int(fuel >= thr["energized"])
        out["rp_2"] = int(fuel >= thr["supercharged"])
    for rule in _SIMPLE_RULES.get(season, ()):
        if rule.cutoff is not None:
            val = finite_num(g(rule.field))
            if val is not None:
                limit = (
                    thr[rule.cutoff] if isinstance(rule.cutoff, str) else rule.cutoff
                )
                out[rule.rp_key] = int(val >= limit)
        else:
            raw = g(rule.field)
            if raw is not None:
                out[rule.rp_key] = int(bool(raw))
    return out


def rp_values(season: Year) -> Tuple[int, int]:
    """(win_rp, tie_rp) per season, aligned with `GameSpecifics.ranking_win_points()`."""
    return (game_for_season(season).ranking_win_points(), 1)


def bonus_keys_for_season(season: Year) -> Tuple[BonusRPKey, ...]:
    if season < 2016:
        return ()
    return ("rp_1", "rp_2", "rp_3") if season >= 2025 else ("rp_1", "rp_2")


def nested_pairs_for_season(season: Year) -> Tuple[Tuple[BonusRPKey, BonusRPKey], ...]:
    """Pairs (outer_key, inner_key) where inner implies outer (e.g. 2026 Supercharged <= Energized)."""
    return (("rp_1", "rp_2"),) if season == 2026 else ()
