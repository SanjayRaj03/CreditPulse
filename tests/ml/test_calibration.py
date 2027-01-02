"""Unit tests for Phase 4 Batch 3 (Part 1) calibration CV and threshold tables."""

from __future__ import annotations

import numpy as np
import pytest

from ml.evaluation.calibration import (
    IsotonicScoreCalibrator,
    SigmoidScoreCalibrator,
    compute_band_breakdown,
    compute_calibration_bins,
    compute_threshold_table,
    cross_validate_calibrators,
)


def _make_synthetic_scores(n: int = 1000, seed: int = 42) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    raw = rng.normal(loc=-2.4, scale=0.8, size=n)
    true_p = 1.0 / (1.0 + np.exp(-raw))
    y = (rng.uniform(size=n) < true_p).astype(int)
    # Deliberately miscalibrated uncalibrated probs (temperature-shifted)
    uncal_p = 1.0 / (1.0 + np.exp(-(raw * 1.6 + 0.5)))
    return raw, uncal_p, y


def test_sigmoid_and_isotonic_calibrators_are_bounded_and_monotonic() -> None:
    raw, _, y = _make_synthetic_scores(n=800, seed=1)
    grid = np.linspace(-6.0, 2.0, 100)

    for cal in (SigmoidScoreCalibrator(), IsotonicScoreCalibrator()):
        cal.fit(raw, y)
        preds = cal.predict_proba(grid)
        assert preds.shape == (100,)
        assert np.all((preds >= 0.0) & (preds <= 1.0))
        # Monotonic non-decreasing with raw score
        assert np.all(np.diff(preds) >= -1e-12)


def test_cross_validate_calibrators_improves_miscalibrated_scores() -> None:
    raw, uncal_p, y = _make_synthetic_scores(n=1200, seed=2)
    results, oof_map = cross_validate_calibrators(raw, uncal_p, y, n_splits=5, random_state=42)

    assert set(results.keys()) == {"uncalibrated", "sigmoid", "isotonic"}
    for name, probs in oof_map.items():
        assert len(probs) == len(y)
        assert np.all((probs >= 0.0) & (probs <= 1.0))
        assert len(results[name].bins) == 10

    # Both calibrators should clearly beat the deliberately miscalibrated probabilities
    assert results["sigmoid"].brier_score < results["uncalibrated"].brier_score
    assert results["isotonic"].brier_score < results["uncalibrated"].brier_score


def test_calibration_bins_cover_all_rows() -> None:
    raw, _, y = _make_synthetic_scores(n=503, seed=3)
    probs = 1.0 / (1.0 + np.exp(-raw))
    bins, ece = compute_calibration_bins(y, probs, n_bins=10)
    assert len(bins) == 10
    assert sum(b.count for b in bins) == 503
    assert 0.0 <= ece <= 1.0


def test_threshold_table_and_band_breakdown_accounting() -> None:
    raw, _, y = _make_synthetic_scores(n=500, seed=4)
    probs = 1.0 / (1.0 + np.exp(-raw))

    rows = compute_threshold_table(y, probs, thresholds=(0.05, 0.10, 0.20))
    assert len(rows) == 3
    for r in rows:
        assert r.tn + r.fp + r.fn + r.tp == 500
        assert r.flagged_count == r.fp + r.tp
        assert r.flagged_pct == pytest.approx(100.0 * r.flagged_count / 500)

    # Higher threshold must never flag more borrowers
    assert rows[0].flagged_count >= rows[1].flagged_count >= rows[2].flagged_count

    bands = compute_band_breakdown(y, probs, threshold_medium=0.08, threshold_high=0.18)
    assert sum(b["count"] for b in bands) == 500
    assert sum(b["positives"] for b in bands) == int(y.sum())

    with pytest.raises(ValueError, match="threshold_medium < threshold_high"):
        compute_band_breakdown(y, probs, threshold_medium=0.20, threshold_high=0.10)
