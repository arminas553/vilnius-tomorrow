"""Leakage, purging and metric checks for the retrospective experiment (ml/train.py)."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ml"))
import train  # noqa: E402


@pytest.fixture(scope="module")
def built():
    P, grid = train.panel("new_premises", 500)
    hist = pd.read_parquet(ROOT / "data/processed/licence_history.parquet")
    return P, grid, hist[hist["new_premises"]]


def test_features_use_only_past_events_and_target_only_future(built):
    P, _, ev = built
    rng = np.random.default_rng(0)
    busy = P[P["lag24"] > 0]
    sample = pd.concat([busy.sample(40, random_state=1), P.sample(40, random_state=2)])
    for _, r in sample.iterrows():
        e = ev[ev["cell"] == r["cell"]]["start"]
        t = r["asof"]
        assert r["lag12"] == ((e < t) & (e >= t - pd.DateOffset(months=12))).sum()
        assert r["lag24"] == ((e < t) & (e >= t - pd.DateOffset(months=24))).sum()
        if not np.isnan(r["y"]):
            assert r["y"] == ((e >= t) & (e < t + pd.DateOffset(months=12))).sum()
    assert rng is not None


def test_zero_rows_are_kept(built):
    P, grid, _ = built
    for t in (train.VAL_ORIGINS[0], train.TEST_ORIGIN):
        rows = P[P["asof"] == t]
        assert len(rows) == len(grid) and (rows["y"] == 0).mean() > 0.9


def test_target_never_reads_the_partial_final_month(built):
    P, _, _ = built
    assert P[P["asof"] == train.TEST_ORIGIN]["y"].notna().all()
    assert P["asof"].max() == train.TEST_ORIGIN


@pytest.mark.parametrize("origin", train.VAL_ORIGINS + [train.TEST_ORIGIN])
def test_training_windows_are_purged(built, origin):
    P, _, _ = built
    tr, te = train.split(P, origin)
    assert (tr["asof"] + pd.DateOffset(months=12) <= origin).all()
    assert (te["asof"] == origin).all() and tr["y"].notna().all()


def test_metrics_on_synthetic_fixture():
    """SYNTHETIC FIXTURE (test only)."""
    y = np.array([0, 0, 1, 2, 0, 0, 0, 0, 0, 0] * 10, float)
    ids = np.array([f"c{i:03d}" for i in range(len(y))])
    # 20% of cells have events (> 5%), so hotspots = top 5% by count incl. ties: the 5th-largest count is 2,
    # so all 10 cells with 2 events are hotspots (K = 10).
    mu = np.where(y == 2, 1.8, np.where(y == 1, 1.2, 0.05))
    m = train.metrics(y, mu, ids)
    assert m["mae"] == pytest.approx(np.mean(np.abs(y - mu)))
    assert m["k"] == 10 and m["precision_at_k"] == 1.0
    # Tied predictions are broken by cell id, not by the outcome: a flat 1.5 for every event cell picks the
    # first 10 event cells by id, half of which are hotspots.
    flat = train.metrics(y, np.where(y > 0, 1.5, 0.05), ids)
    assert flat["k"] == 10 and flat["precision_at_k"] == 0.5
    assert m["calibration_ratio"] == pytest.approx(mu.sum() / y.sum())
    assert train.deviance(y, y) == pytest.approx(0, abs=1e-5)   # zero predictions are clipped to 1e-6


def test_hotspot_rule_sparse_case():
    y = np.zeros(200)
    y[:4] = [3, 1, 1, 1]
    assert train.hotspots(y).sum() == 4                              # <=5% positive -> all positives


ARTEFACTS = ROOT / "models/retrospective/meta.json"


@pytest.mark.skipif(not ARTEFACTS.exists(), reason="run `make train` first")
def test_saved_artefacts_reproduce_test_predictions():
    import json
    import predict
    meta = json.loads(ARTEFACTS.read_text())
    saved = pd.read_parquet(ROOT / "data/processed/retrospective_test_predictions.parquet").sort_values("cell").reset_index(drop=True)
    new = predict.predict(pd.Timestamp(meta["test_origin"]), meta).sort_values("cell").reset_index(drop=True)
    for col in [c for c in new if c.startswith("pred_")]:
        assert np.allclose(saved[col], new[col], atol=1e-6), col
        assert (new[col] >= 0).all(), col


@pytest.mark.skipif(not ARTEFACTS.exists(), reason="run `make train` first")
def test_inference_refuses_cutoffs_the_data_do_not_support():
    import json
    import predict
    meta = json.loads(ARTEFACTS.read_text())
    with pytest.raises(SystemExit):
        predict.predict(pd.Timestamp("2019-03-01"), meta)
    out = predict.predict(train.LAST_SUPPORTED_ASOF, meta)
    assert out["observed_next_12m"].isna().all()          # the 2019-02 window is not observed: never scored
    assert (out["status"] == "historical backtest output, not a current forecast").all()


def test_panel_extends_to_last_supported_cutoff_without_inventing_targets():
    P, _ = train.panel("new_premises", 500, last_asof=train.LAST_SUPPORTED_ASOF)
    assert P["asof"].max() == train.LAST_SUPPORTED_ASOF
    assert P.loc[P["asof"] > train.TEST_ORIGIN, "y"].isna().all()
    assert P.loc[P["asof"] <= train.TEST_ORIGIN, "y"].notna().all()
