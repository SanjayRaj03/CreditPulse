"""Operator script to verify, register, and activate a versioned CreditPulse model.

Implements the exact operator-script contract in docs/database/DATABASE_DESIGN.md:
1. Verifies the artifact folder, metadata.json, and SHA-256 hash BEFORE calling joblib.load().
2. In ONE database transaction:
   - Registers the `model_versions` row (or updates an existing row with the same version_label
     only if its SHA-256 matches; refuses conflicting labels).
   - Deactivates any previously active model and makes this version the ONLY active model.
   - Seeds `system_settings['risk_thresholds']` from `metadata.json['recommended_thresholds']`
     UNLESS an Admin has already set non-placeholder thresholds (which are preserved).
   - Enforces the placeholder rule: `is_placeholder = true` is allowed ONLY for `dev-` test
     models; releasing a real model replaces placeholder thresholds and refuses to activate
     if placeholder thresholds would remain.
   - Writes a `model_activated` entry to `audit_logs` (`user_id = None`).

Usage:
    python -m scripts.register_model --artifact-dir ml/artifacts/v1.0.0
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.app.database.session import create_db_engine, create_session_factory
from backend.app.models.entities import AuditLog, ModelVersion, SystemSetting
from ml.inference.predictor import load_verified_bundle

RISK_THRESHOLDS_KEY = "risk_thresholds"


def _validate_thresholds(medium: float, high: float) -> None:
    if not (0.0 < medium < high < 1.0):
        raise ValueError(
            f"Invalid risk thresholds: require 0 < threshold_medium < threshold_high < 1, "
            f"got medium={medium}, high={high}."
        )


def register_and_activate_model(
    session: Session,
    artifact_dir: Path | str,
    *,
    is_placeholder: bool = False,
) -> tuple[ModelVersion, dict[str, Any]]:
    """Verify artifact hash, register/activate model_version, seed thresholds, and audit-log."""
    dir_path = Path(artifact_dir)
    # Step 1: Verify SHA-256 hash BEFORE loading Joblib artifact
    bundle, metadata = load_verified_bundle(dir_path)

    version_label = str(metadata["version_label"])
    is_dev_model = version_label.startswith("dev-")
    if is_placeholder and not is_dev_model:
        raise ValueError(
            f"Placeholder thresholds are only permitted with 'dev-' test models, not '{version_label}'."
        )

    rec_thr = metadata.get("recommended_thresholds") or {}
    rec_medium = float(rec_thr["threshold_medium"])
    rec_high = float(rec_thr["threshold_high"])
    _validate_thresholds(rec_medium, rec_high)

    artifact_filename = str(metadata.get("artifact_filename", "model_bundle.joblib"))
    rel_artifact_path = (dir_path / artifact_filename).as_posix()
    sha256_hex = str(metadata["artifact_sha256"]).lower()

    metrics_payload = {
        "validation": metadata.get("validation_metrics_final_calibrator"),
        "test_calibrated": metadata.get("test_metrics_calibrated"),
        "test_risk_bands": metadata.get("test_risk_bands"),
    }

    # Steps 2–5 in ONE atomic transaction
    with session.begin():
        # Deactivate any currently active model version first (partial unique index allows at most 1)
        session.execute(
            update(ModelVersion).where(ModelVersion.is_active.is_(True)).values(is_active=False)
        )

        existing = session.scalar(
            select(ModelVersion).where(ModelVersion.version_label == version_label)
        )
        if existing is not None:
            if existing.artifact_sha256 != sha256_hex:
                raise ValueError(
                    f"Model version '{version_label}' already exists with a different SHA-256 "
                    f"({existing.artifact_sha256} != {sha256_hex}). Use a new version label."
                )
            existing.is_active = True
            model_row = existing
        else:
            model_row = ModelVersion(
                version_label=version_label,
                artifact_path=rel_artifact_path,
                artifact_sha256=sha256_hex,
                feature_list=list(bundle.feature_columns),
                target_definition=str(metadata["target_definition"]),
                training_population=str(metadata["training_population"]),
                shap_unit=str(metadata["shap_unit"]),
                metrics=metrics_payload,
                is_active=True,
            )
            session.add(model_row)
            session.flush()

        # Seed or preserve risk_thresholds
        existing_setting = session.get(SystemSetting, RISK_THRESHOLDS_KEY)
        thresholds_action = "preserved_admin_thresholds"

        if existing_setting is None:
            new_val = {
                "threshold_medium": rec_medium,
                "threshold_high": rec_high,
                "is_placeholder": is_placeholder,
            }
            session.add(
                SystemSetting(
                    key=RISK_THRESHOLDS_KEY,
                    value=new_val,
                    updated_by=None,
                )
            )
            thresholds_action = "seeded_from_metadata"
            final_thresholds = new_val
        else:
            cur_val = dict(existing_setting.value)
            cur_is_placeholder = bool(cur_val.get("is_placeholder", False))
            if cur_is_placeholder:
                if not is_dev_model and is_placeholder:
                    raise ValueError(
                        "Refusing to activate non-dev model while placeholder thresholds remain."
                    )
                new_val = {
                    "threshold_medium": rec_medium,
                    "threshold_high": rec_high,
                    "is_placeholder": is_placeholder,
                }
                existing_setting.value = new_val
                existing_setting.updated_by = None
                thresholds_action = "replaced_placeholder_thresholds"
                final_thresholds = new_val
            else:
                # Admin already set real thresholds -> preserve them
                _validate_thresholds(
                    float(cur_val["threshold_medium"]),
                    float(cur_val["threshold_high"]),
                )
                final_thresholds = cur_val

        if not is_dev_model and bool(final_thresholds.get("is_placeholder", False)):
            raise ValueError(
                "Refusing to activate a real model while placeholder thresholds remain."
            )

        # Write audit entry (`user_id = None` for operator script)
        session.add(
            AuditLog(
                user_id=None,
                action="model_activated",
                entity_type="model_version",
                entity_id=model_row.id,
                details={
                    "version_label": version_label,
                    "artifact_sha256": sha256_hex,
                    "thresholds_action": thresholds_action,
                    "threshold_medium": final_thresholds["threshold_medium"],
                    "threshold_high": final_thresholds["threshold_high"],
                    "is_placeholder": final_thresholds["is_placeholder"],
                },
                ip_address=None,
                attempted_email=None,
            )
        )

    return model_row, final_thresholds


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Verify SHA-256, register/activate a CreditPulse model version, and seed thresholds."
    )
    parser.add_argument(
        "--artifact-dir",
        type=Path,
        default=Path("ml/artifacts/v1.0.0"),
        help="Path to the versioned artifact folder (default: ml/artifacts/v1.0.0).",
    )
    parser.add_argument(
        "--database-url",
        type=str,
        default=None,
        help="Optional SQLAlchemy database URL override (defaults to DATABASE_URL from .env).",
    )
    parser.add_argument(
        "--placeholder",
        action="store_true",
        help="Mark seeded thresholds as placeholders (allowed ONLY for dev- models).",
    )
    args = parser.parse_args()

    engine = create_db_engine(args.database_url)
    session_factory = create_session_factory(engine)
    with session_factory() as session:
        model_row, thresholds = register_and_activate_model(
            session,
            args.artifact_dir,
            is_placeholder=args.placeholder,
        )
        print(f"Activated model version : {model_row.version_label} (id={model_row.id})")
        print(f"Verified SHA-256        : {model_row.artifact_sha256}")
        print(f"SHAP unit               : {model_row.shap_unit}")
        print(
            f"Active thresholds       : medium={thresholds['threshold_medium']}, "
            f"high={thresholds['threshold_high']} (is_placeholder={thresholds['is_placeholder']})"
        )


if __name__ == "__main__":
    main()
