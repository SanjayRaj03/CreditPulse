"""In-process verified model registry cache for the FastAPI runtime.

Loads the active model artifact AFTER verifying its SHA-256 hash against the
PostgreSQL `model_versions` record. Never trains on request and refuses to load
tampered or mismatched artifacts.
"""

from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy.orm import Session

from backend.app.models.entities import ModelVersion
from backend.app.repositories import prediction_repo
from ml.inference.predictor import CreditRiskPredictor

logger = logging.getLogger(__name__)


class ModelRegistry:
    """Holds the currently loaded CreditRiskPredictor keyed by (version_id, sha256)."""

    def __init__(self) -> None:
        self._loaded_version_id: int | None = None
        self._loaded_sha256: str | None = None
        self._predictor: CreditRiskPredictor | None = None

    @property
    def is_loaded(self) -> bool:
        return self._predictor is not None

    def get_predictor_for_active_model(
        self, db: Session
    ) -> tuple[ModelVersion, CreditRiskPredictor]:
        """Return (active_model_row, verified_predictor), loading from disk if needed.

        Raises:
            LookupError: If no active model version exists in PostgreSQL.
            RuntimeError: If artifact file is missing, SHA-256 fails, or load errors.
        """
        active = prediction_repo.get_active_model_version(db)
        if active is None:
            self._clear()
            raise LookupError("No active model version is registered.")

        if (
            self._predictor is not None
            and self._loaded_version_id == active.id
            and self._loaded_sha256 == active.artifact_sha256
        ):
            return active, self._predictor

        artifact_dir = Path(active.artifact_path).parent
        try:
            predictor = CreditRiskPredictor.from_artifact_dir(
                artifact_dir,
                expected_sha256=active.artifact_sha256,
            )
        except Exception as exc:
            self._clear()
            logger.error(
                "Failed to verify/load active model version=%s: %s",
                active.version_label,
                exc,
            )
            raise RuntimeError("Active model artifact failed verification or could not be loaded.") from exc

        self._loaded_version_id = active.id
        self._loaded_sha256 = active.artifact_sha256
        self._predictor = predictor
        return active, predictor

    def warmup(self, db: Session) -> bool:
        """Attempt to load the active model at startup; returns True if loaded."""
        try:
            self.get_predictor_for_active_model(db)
            return True
        except (LookupError, RuntimeError):
            return False

    def _clear(self) -> None:
        self._loaded_version_id = None
        self._loaded_sha256 = None
        self._predictor = None
