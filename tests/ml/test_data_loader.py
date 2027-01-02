"""Unit tests for cash-loan filtering and stratified 70/15/15 splitting."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ml.data.loader import (
    CASH_LOAN_VALUE,
    CONTRACT_TYPE_COLUMN,
    DEFAULT_RAW_DATA_PATH,
    ID_COLUMN,
    TARGET_COLUMN,
    filter_cash_loans,
    load_and_split_cash_loans,
    load_raw_applications,
    split_stratified,
)


def _make_sample_df(n_cash: int = 1000, n_revolving: int = 100) -> pd.DataFrame:
    """Create a small synthetic DataFrame for fast, deterministic unit tests."""
    rng = np.random.default_rng(123)
    n_total = n_cash + n_revolving
    contract_types = [CASH_LOAN_VALUE] * n_cash + ["Revolving loans"] * n_revolving
    # ~8.3% positives in cash loans, ~5% in revolving loans
    cash_targets = np.array([1] * int(n_cash * 0.083) + [0] * (n_cash - int(n_cash * 0.083)))
    rev_targets = np.array([1] * int(n_revolving * 0.05) + [0] * (n_revolving - int(n_revolving * 0.05)))
    rng.shuffle(cash_targets)
    rng.shuffle(rev_targets)
    targets = np.concatenate([cash_targets, rev_targets])

    return pd.DataFrame(
        {
            ID_COLUMN: np.arange(1, n_total + 1),
            TARGET_COLUMN: targets,
            CONTRACT_TYPE_COLUMN: contract_types,
            "AMT_INCOME_TOTAL": rng.uniform(50_000, 300_000, size=n_total),
        }
    )


def test_filter_cash_loans_keeps_only_cash_and_does_not_mutate_input() -> None:
    df = _make_sample_df(n_cash=200, n_revolving=50)
    original_len = len(df)

    cash_df = filter_cash_loans(df)

    assert len(cash_df) == 200
    assert (cash_df[CONTRACT_TYPE_COLUMN] == CASH_LOAN_VALUE).all()
    assert len(df) == original_len  # input DataFrame not mutated
    cash_df.iloc[0, cash_df.columns.get_loc("AMT_INCOME_TOTAL")] = -1.0
    assert df.iloc[0]["AMT_INCOME_TOTAL"] != -1.0  # independent copy


def test_filter_cash_loans_raises_on_missing_column_or_empty_result() -> None:
    with pytest.raises(ValueError, match=CONTRACT_TYPE_COLUMN):
        filter_cash_loans(pd.DataFrame({ID_COLUMN: [1], TARGET_COLUMN: [0]}))

    revolving_only = pd.DataFrame(
        {ID_COLUMN: [1, 2], TARGET_COLUMN: [0, 1], CONTRACT_TYPE_COLUMN: ["Revolving loans", "Revolving loans"]}
    )
    with pytest.raises(ValueError, match="No rows found"):
        filter_cash_loans(revolving_only)


def test_split_stratified_proportions_disjoint_and_class_balance() -> None:
    cash_df = filter_cash_loans(_make_sample_df(n_cash=1000, n_revolving=100))
    split = split_stratified(cash_df, train_size=0.70, val_size=0.15, test_size=0.15, random_state=42)

    assert len(split.train) == 700
    assert len(split.validation) == 150
    assert len(split.test) == 150
    assert len(split.train) + len(split.validation) + len(split.test) == len(cash_df)

    # Disjoint IDs across all three splits
    train_ids = set(split.train[ID_COLUMN])
    val_ids = set(split.validation[ID_COLUMN])
    test_ids = set(split.test[ID_COLUMN])
    assert train_ids.isdisjoint(val_ids)
    assert train_ids.isdisjoint(test_ids)
    assert val_ids.isdisjoint(test_ids)
    assert train_ids | val_ids | test_ids == set(cash_df[ID_COLUMN])

    # Stratified class balance preserved closely across all splits
    overall_rate = cash_df[TARGET_COLUMN].mean()
    for part in (split.train, split.validation, split.test):
        assert abs(part[TARGET_COLUMN].mean() - overall_rate) < 0.01


def test_split_stratified_is_reproducible_with_same_seed() -> None:
    cash_df = filter_cash_loans(_make_sample_df(n_cash=500, n_revolving=0))
    split_a = split_stratified(cash_df, random_state=42)
    split_b = split_stratified(cash_df, random_state=42)

    assert split_a.train[ID_COLUMN].tolist() == split_b.train[ID_COLUMN].tolist()
    assert split_a.validation[ID_COLUMN].tolist() == split_b.validation[ID_COLUMN].tolist()
    assert split_a.test[ID_COLUMN].tolist() == split_b.test[ID_COLUMN].tolist()


def test_split_stratified_validation_errors() -> None:
    cash_df = filter_cash_loans(_make_sample_df(n_cash=100, n_revolving=0))

    with pytest.raises(ValueError, match="sum to 1.0"):
        split_stratified(cash_df, train_size=0.6, val_size=0.2, test_size=0.1)

    with pytest.raises(ValueError, match="positive"):
        split_stratified(cash_df, train_size=0.8, val_size=0.2, test_size=0.0)

    df_with_null_target = cash_df.copy()
    df_with_null_target.iloc[0, df_with_null_target.columns.get_loc(TARGET_COLUMN)] = np.nan
    with pytest.raises(ValueError, match="missing values"):
        split_stratified(df_with_null_target)

    df_with_dup_id = pd.concat([cash_df, cash_df.iloc[[0]]], ignore_index=True)
    with pytest.raises(ValueError, match="Duplicate IDs"):
        split_stratified(df_with_dup_id)


def test_load_raw_applications_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_raw_applications(tmp_path / "does_not_exist.csv")


@pytest.mark.skipif(
    not DEFAULT_RAW_DATA_PATH.is_file(),
    reason="Raw dataset data/raw/application_train.csv not present",
)
def test_real_dataset_cash_filter_and_split() -> None:
    """Integration check against the real Home Credit file in data/raw/ (read-only)."""
    split = load_and_split_cash_loans(DEFAULT_RAW_DATA_PATH, random_state=42)

    total = len(split.train) + len(split.validation) + len(split.test)
    assert total == 278_232
    assert len(split.train) == 194_762
    assert len(split.validation) == 41_735
    assert len(split.test) == 41_735

    train_ids = set(split.train[ID_COLUMN])
    val_ids = set(split.validation[ID_COLUMN])
    test_ids = set(split.test[ID_COLUMN])
    assert train_ids.isdisjoint(val_ids)
    assert train_ids.isdisjoint(test_ids)
    assert val_ids.isdisjoint(test_ids)

    for part in (split.train, split.validation, split.test):
        assert (part[CONTRACT_TYPE_COLUMN] == CASH_LOAN_VALUE).all()
        assert abs(part[TARGET_COLUMN].mean() - 0.083459) < 0.0005
