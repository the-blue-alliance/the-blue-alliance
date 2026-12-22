"""GCS checkpoint, manifest, and shadow-output persistence for match predictions.

All blobs live under a versioned prefix (`predictions/{model_version}/`) via
`backend.common.storage`. Every write passes UTF-8 `bytes` (required by
`CloudStorageClient`), streams `pickle.dump` directly into `gzip.GzipFile` to
avoid holding a duplicate uncompressed buffer in memory, and verifies runtime
versions and SHA-256 digests against the companion manifest before unpickling.

Note on integrity model: because the manifest and pickle live in the same GCS
bucket, SHA-256 verification guards against truncated reads, corruption, and
torn writes rather than adversarial tampering by an actor with write access to
the bucket.
"""

from __future__ import annotations

import datetime
import gzip
import hashlib
import importlib.metadata
import io
import json
import logging
import pickle
import sys
import zlib
from dataclasses import dataclass
from typing import Any, cast, Dict, Optional, Tuple, TYPE_CHECKING

from backend.common import storage
from backend.common.models.keys import EventKey, Year
from backend.common.models.match import Match
from backend.common.predictions.types import (
    BPR_MODEL_VERSION,
    PredictionManifestDict,
    ShadowEventPredictions,
    ShadowSeasonSummary,
)

if TYPE_CHECKING:
    from backend.common.predictions.bpr.predictor import BPRPredictor

DEFAULT_MODEL_VERSION = BPR_MODEL_VERSION
MANIFEST_SCHEMA_VERSION = 1
FIRST_CHECKPOINT_YEAR: Year = 2002


def _major_version(ver: str) -> str:
    return ver.split(".", 1)[0].strip()


def current_runtime_versions() -> Tuple[str, str]:
    """Return `(python_major_minor, numpy_version)` without importing numpy."""
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}"
    np_ver = importlib.metadata.version("numpy")
    return py_ver, np_ver


@dataclass(frozen=True, slots=True)
class PredictionManifest:
    """Companion metadata and integrity manifest for a persisted predictor checkpoint."""

    schema_version: int
    model_version: str
    python_version: str
    numpy_version: str
    state_sha256: str
    season: Year

    def to_dict(self) -> PredictionManifestDict:
        return PredictionManifestDict(
            schema_version=self.schema_version,
            model_version=self.model_version,
            python_version=self.python_version,
            numpy_version=self.numpy_version,
            state_sha256=self.state_sha256,
            season=self.season,
        )

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PredictionManifest":
        return cls(
            schema_version=int(data["schema_version"]),
            model_version=str(data["model_version"]),
            python_version=str(data["python_version"]),
            numpy_version=str(data["numpy_version"]),
            state_sha256=str(data["state_sha256"]),
            season=int(data["season"]),
        )


def _sha256_hex(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _serialize_pickle_gz(obj: Any) -> Tuple[bytes, str]:
    """Stream `pickle.dump` directly into `gzip.GzipFile` and return `(bytes, sha256)`."""
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        pickle.dump(obj, gz, protocol=pickle.HIGHEST_PROTOCOL)
    payload = buf.getvalue()
    return payload, _sha256_hex(payload)


def _deserialize_pickle_gz(payload: bytes) -> Any:
    with gzip.GzipFile(fileobj=io.BytesIO(payload), mode="rb") as gz:
        return pickle.load(gz)


def _serialize_json_bytes(obj: Any) -> bytes:
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


class PredictionStorage:
    """GCS persistence layer for BPR start-of-season checkpoints and shadow outputs."""

    def __init__(
        self,
        model_version: str = DEFAULT_MODEL_VERSION,
        bucket: Optional[str] = None,
    ) -> None:
        self.model_version = model_version
        self.bucket = bucket
        self._prefix = f"predictions/{model_version}"

    # ---- GCS path builders ---------------------------------------------------

    def start_of_season_state_path(self, year: Year) -> str:
        return f"{self._prefix}/checkpoints/start_of_{year}.pkl.gz"

    def start_of_season_manifest_path(self, year: Year) -> str:
        return f"{self._prefix}/checkpoints/start_of_{year}.manifest.json"

    def shadow_event_path(self, year: Year, event_key: EventKey) -> str:
        return f"{self._prefix}/shadow/{year}/events/{event_key}.json"

    def shadow_summary_path(self, year: Year) -> str:
        return f"{self._prefix}/shadow/{year}/summary.json"

    # ---- Low-level GCS helpers -----------------------------------------------

    def _write_bytes(self, path: str, data: bytes, content_type: str) -> None:
        storage.write(
            path,
            data,
            content_type=content_type,
            bucket=self.bucket,
        )

    def _read_bytes(self, path: str) -> Optional[bytes]:
        return storage.read(path, bucket=self.bucket)

    def _load_manifest(self, path: str) -> Optional[PredictionManifest]:
        raw = self._read_bytes(path)
        if raw is None:
            return None
        try:
            parsed = json.loads(raw.decode("utf-8"))
            if not isinstance(parsed, dict):
                logging.warning("Prediction manifest %s is not a JSON object", path)
                return None
            return PredictionManifest.from_dict(parsed)
        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
            KeyError,
            TypeError,
            ValueError,
        ) as exc:
            logging.warning("Failed to parse prediction manifest %s: %s", path, exc)
            return None

    def _runtime_matches(self, manifest: PredictionManifest, path: str) -> bool:
        py_ver, np_ver = current_runtime_versions()
        hard_mismatches = []
        if manifest.schema_version != MANIFEST_SCHEMA_VERSION:
            hard_mismatches.append(
                f"schema_version={manifest.schema_version}!=expected({MANIFEST_SCHEMA_VERSION})"
            )
        if manifest.model_version != self.model_version:
            hard_mismatches.append(
                f"model_version={manifest.model_version}!=expected({self.model_version})"
            )
        if _major_version(manifest.python_version) != _major_version(py_ver):
            hard_mismatches.append(
                f"python_major={manifest.python_version}!=expected({py_ver})"
            )
        if _major_version(manifest.numpy_version) != _major_version(np_ver):
            hard_mismatches.append(
                f"numpy_major={manifest.numpy_version}!=expected({np_ver})"
            )
        if hard_mismatches:
            logging.warning(
                "Prediction checkpoint %s incompatible (%s); ignoring checkpoint",
                path,
                ", ".join(hard_mismatches),
            )
            return False

        soft_drifts = []
        if manifest.python_version != py_ver:
            soft_drifts.append(f"python_version={manifest.python_version}->{py_ver}")
        if manifest.numpy_version != np_ver:
            soft_drifts.append(f"numpy_version={manifest.numpy_version}->{np_ver}")
        if soft_drifts:
            logging.warning(
                "Prediction checkpoint %s minor runtime drift (%s); attempting compatible unpickle",
                path,
                ", ".join(soft_drifts),
            )
        return True

    def _load_verified_predictor(
        self, state_path: str, expected_sha256: str
    ) -> Optional["BPRPredictor"]:
        state_bytes = self._read_bytes(state_path)
        if state_bytes is None:
            logging.warning("Missing prediction state blob %s", state_path)
            return None
        actual_sha256 = _sha256_hex(state_bytes)
        if actual_sha256 != expected_sha256:
            logging.warning(
                "SHA-256 mismatch for %s (expected=%s actual=%s); refusing to unpickle",
                state_path,
                expected_sha256,
                actual_sha256,
            )
            return None
        try:
            predictor = _deserialize_pickle_gz(state_bytes)
        except (
            OSError,
            EOFError,
            zlib.error,
            pickle.UnpicklingError,
            AttributeError,
            ImportError,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            RecursionError,
        ) as exc:
            logging.warning("Failed to unpickle %s: %s", state_path, exc)
            return None
        return cast("BPRPredictor", predictor)

    # ---- Start-of-season checkpoints -----------------------------------------

    def save_start_of_season(
        self, year: Year, predictor: "BPRPredictor"
    ) -> PredictionManifest:
        """Persist `start_of_{year}.pkl.gz` and write its companion manifest last."""
        state_bytes, state_sha256 = _serialize_pickle_gz(predictor)
        self._write_bytes(
            self.start_of_season_state_path(year),
            state_bytes,
            content_type="application/gzip",
        )
        py_ver, np_ver = current_runtime_versions()
        manifest = PredictionManifest(
            schema_version=MANIFEST_SCHEMA_VERSION,
            model_version=self.model_version,
            python_version=py_ver,
            numpy_version=np_ver,
            state_sha256=state_sha256,
            season=year,
        )
        self._write_bytes(
            self.start_of_season_manifest_path(year),
            _serialize_json_bytes(manifest.to_dict()),
            content_type="application/json",
        )
        return manifest

    def load_start_of_season(self, year: Year) -> Optional["BPRPredictor"]:
        """Load and verify `start_of_{year}.pkl.gz`, or return None on missing/mismatch."""
        manifest_path = self.start_of_season_manifest_path(year)
        manifest = self._load_manifest(manifest_path)
        if manifest is None or not self._runtime_matches(manifest, manifest_path):
            return None
        if manifest.season != year:
            logging.warning(
                "Prediction checkpoint %s season=%d does not match requested year=%d; ignoring",
                manifest_path,
                manifest.season,
                year,
            )
            return None
        return self._load_verified_predictor(
            self.start_of_season_state_path(year), manifest.state_sha256
        )

    # ---- Shadow-mode persistence ---------------------------------------------

    def save_shadow_event(
        self, year: Year, event_key: EventKey, predictions: ShadowEventPredictions
    ) -> Tuple[str, int]:
        """Write shadow-mode event predictions to GCS and return `(path, payload_bytes)`."""
        path = self.shadow_event_path(year, event_key)
        raw = _serialize_json_bytes(predictions)
        self._write_bytes(path, raw, content_type="application/json")
        return path, len(raw)

    def load_shadow_event(
        self, year: Year, event_key: EventKey
    ) -> Optional[ShadowEventPredictions]:
        raw = self._read_bytes(self.shadow_event_path(year, event_key))
        if raw is None:
            return None
        try:
            parsed = json.loads(raw.decode("utf-8"))
            if isinstance(parsed, dict):
                return cast(ShadowEventPredictions, parsed)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            logging.warning(
                "Failed to parse shadow event predictions for %s: %s", event_key, exc
            )
        return None

    def save_shadow_summary(self, year: Year, summary: ShadowSeasonSummary) -> str:
        """Write a season-level BPR-vs-legacy shadow comparison summary to GCS."""
        path = self.shadow_summary_path(year)
        self._write_bytes(
            path,
            _serialize_json_bytes(summary),
            content_type="application/json",
        )
        return path

    def load_shadow_summary(self, year: Year) -> Optional[ShadowSeasonSummary]:
        raw = self._read_bytes(self.shadow_summary_path(year))
        if raw is None:
            return None
        try:
            parsed = json.loads(raw.decode("utf-8"))
            if isinstance(parsed, dict):
                return cast(ShadowSeasonSummary, parsed)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            logging.warning("Failed to parse shadow summary for %s: %s", year, exc)
        return None


def has_season_updates_since(storage_client: PredictionStorage, year: Year) -> bool:
    """F1-safe dirty check using `summary.json` timestamp + single-property Match indexes."""
    summary = storage_client.load_shadow_summary(year)
    generated_utc = summary.get("generated_utc") if summary is not None else None
    if not isinstance(generated_utc, str) or not generated_utc:
        # Avoid booting B4_1G every night in Jan–Feb before any matches exist for `year`.
        return bool(
            Match.query(Match.year == year).fetch(
                limit=1, keys_only=True, use_cache=False, use_memcache=False
            )
        )
    try:
        parsed = datetime.datetime.fromisoformat(generated_utc)
        cutoff = (
            parsed.astimezone(datetime.timezone.utc).replace(tzinfo=None)
            if parsed.tzinfo is not None
            else parsed
        )
    except ValueError:
        return True

    # Query only the built-in single-property index on Match.updated (avoiding a
    # composite (year, updated) index across all historical Match entities) and
    # match the season prefix on the returned key IDs.
    updated_keys = Match.query(Match.updated > cutoff).fetch(
        limit=50, keys_only=True, use_cache=False, use_memcache=False
    )
    if not updated_keys:
        return False
    year_prefix = str(year)
    if any((key.string_id() or "").startswith(year_prefix) for key in updated_keys):
        return True
    return len(updated_keys) >= 50
