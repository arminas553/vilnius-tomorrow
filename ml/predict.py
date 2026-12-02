"""Inference from the saved retrospective models (models/retrospective/), without retraining.

    python ml/predict.py                      # as-of 2019-02-01, the latest cutoff the licence data support
    python ml/predict.py --asof 2016-02-01    # any month from 2005-01-01 to 2019-02-01
    python ml/predict.py --check              # reproduce the saved test predictions exactly, then exit

Every output is HISTORICAL: it says what the 2017-trained models would have expected for the 12 months after the
as-of date. The addressed licence data end in February 2019, so no as-of date after that is accepted and nothing
here describes today. Outputs go to data/processed/ only; nothing is published to the website.
"""
from __future__ import annotations

import argparse
import json
import sys

import numpy as np
import pandas as pd
from scipy.stats import poisson

import train  # same directory: shares the exact feature builder used for training

MODELS = train.MODELS
OUT = train.ROOT / "data/processed"


def load_models(meta: dict) -> dict:
    feats = meta["features"]
    out = {}
    g = json.loads((MODELS / "poisson_glm.json").read_text())
    assert g["features"] == feats, "GLM feature list does not match meta.json"
    mean, scale, coef = (np.asarray(g[k], float) for k in ("mean", "scale", "coef"))
    out["poisson_glm"] = lambda d: np.exp(((np.log1p(d[feats].clip(lower=0).to_numpy(float)) - mean) / scale) @ coef + g["intercept"])

    from catboost import CatBoostRegressor, Pool
    cat = CatBoostRegressor()
    cat.load_model(str(MODELS / "catboost_poisson.cbm"))
    cols = feats + meta["categorical"]
    out["catboost_poisson"] = lambda d: cat.predict(Pool(d[cols], cat_features=meta["categorical"]), prediction_type="Exponent")

    if (MODELS / "lightgbm_poisson.txt").exists() and "lightgbm_poisson" in train.GRID:
        import lightgbm as lgb
        booster = lgb.Booster(model_file=str(MODELS / "lightgbm_poisson.txt"))
        out["lightgbm_poisson"] = lambda d: booster.predict(d[feats])
    return out


def predict(asof: pd.Timestamp, meta: dict) -> pd.DataFrame:
    if not (train.FIRST_ASOF <= asof <= train.LAST_SUPPORTED_ASOF) or asof.day != 1:
        raise SystemExit(f"as-of must be the first of a month between {train.FIRST_ASOF.date()} and "
                         f"{train.LAST_SUPPORTED_ASOF.date()} (the licence data end in February 2019).")
    P, _ = train.panel("new_premises", meta["resolution_m"], last_asof=max(asof, train.TEST_ORIGIN))
    d = P[P["asof"] == asof].reset_index(drop=True)
    out = d[["cell", "asof", "district", "lag12", "rate60"]].copy()
    out["observed_next_12m"] = d["y"]               # NaN where the 12-month window is not fully observed
    for name, f in load_models(meta).items():
        mu = np.clip(np.asarray(f(d), float), 0, None)  # non-negative by construction; clip guards float error
        out[f"pred_{name}"] = mu
        if name == meta["selected_on_validation"]:
            m = np.clip(mu, 1e-9, None)
            out["pi90_low"], out["pi90_high"] = poisson.ppf(0.05, m), poisson.ppf(0.95, m)
    out["horizon"] = f"{asof.date()} to {(asof + pd.DateOffset(months=12) - pd.Timedelta(days=1)).date()}"
    out["status"] = "historical backtest output, not a current forecast"
    # Rows at or before the last training as-of were seen in training (in-sample): never evidence of skill.
    out["in_sample"] = asof <= pd.Timestamp(meta["trained_on_asof"][1])
    return out


def check(meta: dict) -> None:
    saved = pd.read_parquet(OUT / "retrospective_test_predictions.parquet").sort_values("cell").reset_index(drop=True)
    new = predict(pd.Timestamp(meta["test_origin"]), meta).sort_values("cell").reset_index(drop=True)
    assert (saved["cell"].to_numpy() == new["cell"].to_numpy()).all(), "cell order differs"
    worst = {}
    for col in [c for c in new if c.startswith("pred_")]:
        worst[col] = float(np.max(np.abs(saved[col].to_numpy() - new[col].to_numpy())))
    print(json.dumps({"max_abs_difference_vs_saved_test_predictions": worst}, indent=1))
    if any(v > 1e-6 for v in worst.values()):
        sys.exit("Saved artefacts do not reproduce the training-time predictions.")
    print("OK: saved artefacts reproduce the training-time test predictions.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--asof", default=train.LAST_SUPPORTED_ASOF.date().isoformat())
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    meta = json.loads((MODELS / "meta.json").read_text())
    if a.check:
        check(meta)
        return
    asof = pd.Timestamp(a.asof)
    out = predict(asof, meta)
    path = OUT / f"retrospective_predictions_asof_{asof.date()}.parquet"
    out.to_parquet(path, index=False)
    sel = f"pred_{meta['selected_on_validation']}"
    top = out.sort_values([sel, "cell"], ascending=[False, True]).head(10)[["cell", "district", sel, "pi90_low", "pi90_high"]]
    print(f"Wrote {path.relative_to(train.ROOT)} ({len(out)} squares). HISTORICAL output for {out['horizon'].iloc[0]}; "
          f"not a current forecast.{' IN-SAMPLE: this as-of date was in the training data.' if out['in_sample'].iloc[0] else ''}\nExpected new licensed premises, sum over squares: {out[sel].sum():.1f}\n"
          f"Top 10 squares by {sel}:\n{top.to_string(index=False)}")


if __name__ == "__main__":
    main()
