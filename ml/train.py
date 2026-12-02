"""Retrospective forecasting experiment on the City of Vilnius alcohol-licence history (1997-2019-02).

Question: standing on the first day of a month, could we have predicted how many *new licensed café/restaurant
premises* each 500 m square (or 1 km square) would get in the next 12 months better than simple baselines?

This is a backtest only. The data end in 2019, so nothing here is a forecast for today and nothing is published
as one. Run: `make train` (refuses unless reports/data_audit.json records a PASS for the retrospective gate).

Outputs: reports/model_evaluation.md + .json, models/retrospective/* (incl. meta.json),
data/processed/retrospective_test_predictions.parquet, data/processed/retrospective_features_<res>m.parquet,
web/public/data/model.json (summary for the website's methodology panel). Inference from the saved artefacts: ml/predict.py.
"""
from __future__ import annotations

import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import poisson

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web/public/data"
MODELS = ROOT / "models/retrospective"
SEED = 42
FIRST_ASOF = pd.Timestamp("2005-01-01")      # >= 8 years of prehistory (events from 1997) for 60-month lags
VAL_ORIGINS = [pd.Timestamp(f"{y}-02-01") for y in (2014, 2015, 2016, 2017)]
TEST_ORIGIN = pd.Timestamp("2018-02-01")     # target window 2018-02-01 .. 2019-01-31 (data complete to 2019-02-18)
CENTRE_LKS = (582_600.0, 6_061_350.0)        # Cathedral Square, Vilnius (EPSG:3346, approx.)
HOTSPOT_SHARE = 0.05
LABELS = {"new_premises": "primary (no eligible start at the building in the previous 3 years)",
          "new_premises_active_rule": "sensitivity (no eligible licence active at the building in the previous 365 days)"}


def mi(ts):  # month index
    return ts.year * 12 + ts.month - 1


# ---------------------------------------------------------------- data
def cells(resolution: int):
    grid = json.loads((WEB / "grid.geojson").read_text())["features"]
    ins = json.loads((WEB / "insights.json").read_text())
    rows = []
    for f in grid:
        e, n = (int(x) for x in f["properties"]["id"][1:].split("N"))
        rows.append({"cell500": f["properties"]["id"], "e": e, "n": n, "area": f["properties"]["area_m2"],
                     "district": ins["cell_district"].get(f["properties"]["id"]) or "none"})
    g = pd.DataFrame(rows)
    if resolution == 500:
        g["cell"] = g["cell500"]
        out = g.rename(columns={"area": "area_m2"})
    else:
        g["e"] = g["e"] // resolution * resolution
        g["n"] = g["n"] // resolution * resolution
        g["cell"] = "K" + g["e"].astype(str) + "N" + g["n"].astype(str)
        out = g.groupby("cell").agg(e=("e", "first"), n=("n", "first"), area_m2=("area", "sum"),
                                    district=("district", lambda s: s.value_counts().index[0])).reset_index()
    out["cx"] = out["e"] + resolution / 2
    out["cy"] = out["n"] + resolution / 2
    out["dist_centre_km"] = np.hypot(out["cx"] - CENTRE_LKS[0], out["cy"] - CENTRE_LKS[1]) / 1000
    out["area_frac"] = out["area_m2"] / resolution ** 2
    return out[["cell", "e", "n", "dist_centre_km", "area_frac", "district"]].sort_values("cell").reset_index(drop=True)


LAST_SUPPORTED_ASOF = pd.Timestamp("2019-02-01")  # latest cutoff with complete prehistory (data complete to 2019-02-18)


def panel(label: str, resolution: int, last_asof: pd.Timestamp = TEST_ORIGIN):
    """One row per square and monthly as-of date. Features use only events strictly before the as-of date.
    `y` (next-12-month events) is NaN where the window runs past the complete data (as-of after 2018-02-01)."""
    hist = pd.read_parquet(ROOT / "data/processed/licence_history.parquet")
    grid = cells(resolution)
    cmap = {}
    if resolution == 500:
        cmap = {c: c for c in grid["cell"]}
    else:
        for c in json.loads((WEB / "grid.geojson").read_text())["features"]:
            e, n = (int(x) for x in c["properties"]["id"][1:].split("N"))
            cmap[c["properties"]["id"]] = f"K{e // resolution * resolution}N{n // resolution * resolution}"
    hist["cellr"] = hist["cell"].map(cmap)
    ev = hist[hist[label]]
    m0, m1 = mi(pd.Timestamp("1997-01-01")), mi(pd.Timestamp("2019-02-01"))
    idx = {c: i for i, c in enumerate(grid["cell"])}
    E = np.zeros((len(grid), m1 - m0 + 1))          # new-premises events per cell per month
    S = np.zeros_like(E)                              # all eligible licence starts (renewals included)
    for _, r in ev.iterrows():
        E[idx[r["cellr"]], mi(r["start"]) - m0] += 1
    for _, r in hist.iterrows():
        S[idx[r["cellr"]], mi(r["start"]) - m0] += 1
    cE, cS = np.cumsum(np.pad(E, ((0, 0), (1, 0))), axis=1), np.cumsum(np.pad(S, ((0, 0), (1, 0))), axis=1)
    win = lambda C, t, k: C[:, t - m0] - C[:, max(t - k, m0) - m0]  # noqa: E731  events in [t-k, t)
    # neighbours on the lattice
    pos = {(e, n): i for i, (e, n) in enumerate(zip(grid["e"], grid["n"]))}
    nb = [[pos[(e + dx, n + dy)] for dx in (-resolution, 0, resolution) for dy in (-resolution, 0, resolution)
           if (dx or dy) and (e + dx, n + dy) in pos] for e, n in zip(grid["e"], grid["n"])]
    nsum = lambda v: np.array([v[j].sum() for j in nb])  # noqa: E731
    frames = []
    asofs = pd.date_range(FIRST_ASOF, last_asof, freq="MS")
    for t in asofs:
        k = mi(t)
        lag12, lag24, rate60 = win(cE, k, 12), win(cE, k, 24), win(cE, k, 60) / 5
        lic36 = win(cS, k, 36)
        y = cE[:, k + 12 - m0] - cE[:, k - m0] if k + 12 <= m1 else np.full(len(grid), np.nan)  # Feb 2019 is partial
        city12 = lag12.sum()
        frames.append(pd.DataFrame({
            "cell": grid["cell"], "asof": t, "y": y,
            "lag3": win(cE, k, 3), "lag6": win(cE, k, 6), "lag12": lag12, "lag24": lag24, "rate60": rate60,
            "lic36": lic36, "nb_lag12": nsum(lag12), "nb_lag24": nsum(lag24), "nb_rate60": nsum(rate60), "nb_lic36": nsum(lic36),
            "city_lag12": city12, "month": t.month,
        }))
    P = pd.concat(frames, ignore_index=True).merge(grid, on="cell")
    return P, grid


HISTORY = ["lag3", "lag6", "lag12", "lag24", "rate60", "lic36"]
NEIGH = ["nb_lag12", "nb_lag24", "nb_rate60", "nb_lic36"]
CONTEXT = ["dist_centre_km", "area_frac", "city_lag12", "month"]
FEATURES = HISTORY + NEIGH + CONTEXT


# ---------------------------------------------------------------- models
def baselines(train, test):
    cell_rate = train.groupby("cell")["y"].mean()
    return {"last_12_months": test["lag12"].to_numpy(float),
            "five_year_rate": test["rate60"].to_numpy(float),
            "cell_training_mean": test["cell"].map(cell_rate).fillna(train["y"].mean()).to_numpy(float)}


def fit_glm(train, feats, alpha):
    from sklearn.linear_model import PoissonRegressor
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import FunctionTransformer, StandardScaler
    m = make_pipeline(FunctionTransformer(np.log1p), StandardScaler(), PoissonRegressor(alpha=alpha, max_iter=3000))
    m.fit(train[feats].clip(lower=0), train["y"])
    return lambda d: m.predict(d[feats].clip(lower=0)), m


def fit_cat(train, feats, depth, lr, iters=500):
    from catboost import CatBoostRegressor, Pool
    cols = feats + ["district"]
    m = CatBoostRegressor(loss_function="Poisson", depth=depth, learning_rate=lr, iterations=iters, random_seed=SEED,
                          verbose=0, thread_count=4, allow_writing_files=False)
    m.fit(Pool(train[cols], train["y"], cat_features=["district"]))
    return lambda d: m.predict(Pool(d[cols], cat_features=["district"]), prediction_type="Exponent"), m


def fit_lgb(train, feats, leaves, n):
    import lightgbm as lgb
    m = lgb.LGBMRegressor(objective="poisson", num_leaves=leaves, n_estimators=n, learning_rate=0.05, min_child_samples=200,
                          subsample=0.8, subsample_freq=1, colsample_bytree=0.8, reg_lambda=1.0, random_state=SEED, verbose=-1, n_jobs=4)
    m.fit(train[feats], train["y"])
    return lambda d: m.predict(d[feats]), m


GRID = {"poisson_glm": [{"alpha": a} for a in (1e-3, 1e-2, 1e-1, 1.0)],
        "catboost_poisson": [{"depth": d, "lr": lr} for d in (4, 6) for lr in (0.03, 0.08)],
        "lightgbm_poisson": [{"leaves": l, "n": n} for l in (7, 15) for n in (200, 400)]}
FIT = {"poisson_glm": lambda tr, f, p: fit_glm(tr, f, p["alpha"]),
       "catboost_poisson": lambda tr, f, p: fit_cat(tr, f, p["depth"], p["lr"]),
       "lightgbm_poisson": lambda tr, f, p: fit_lgb(tr, f, p["leaves"], p["n"])}
try:  # LightGBM is an optional challenger; on macOS it needs the OpenMP runtime (`brew install libomp`).
    import lightgbm  # noqa: F401
except (ImportError, OSError) as exc:
    print(f"LightGBM unavailable ({type(exc).__name__}); continuing without the challenger.", file=sys.stderr)
    GRID.pop("lightgbm_poisson"), FIT.pop("lightgbm_poisson")


# ---------------------------------------------------------------- metrics
def deviance(y, mu):
    mu = np.clip(mu, 1e-6, None)
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.where(y > 0, y * np.log(y / mu), 0.0)
    return float(np.mean(2 * (t - (y - mu))))


def hotspots(y, share=HOTSPOT_SHARE):
    """Pre-declared hotspot set: cells with >=1 event if those are <=5% of cells, else top 5% by count incl. ties."""
    if (y >= 1).mean() <= share:
        return y >= 1
    cut = np.sort(y)[::-1][int(math.ceil(share * len(y))) - 1]
    return y >= max(cut, 1)


def precision_at_k(y, mu, cell_ids):
    h = hotspots(y)
    k = int(h.sum())
    if k == 0:
        return None, 0
    order = np.lexsort((cell_ids, -mu))[:k]          # ties broken by cell id
    return float(h[order].mean()), k


def metrics(y, mu, cell_ids):
    mu = np.clip(np.asarray(mu, float), 0, None)
    p, k = precision_at_k(y, mu, cell_ids)
    lo80, hi80 = poisson.ppf(0.10, np.clip(mu, 1e-9, None)), poisson.ppf(0.90, np.clip(mu, 1e-9, None))
    lo90, hi90 = poisson.ppf(0.05, np.clip(mu, 1e-9, None)), poisson.ppf(0.95, np.clip(mu, 1e-9, None))
    return {"mae": float(np.mean(np.abs(y - mu))), "poisson_deviance": deviance(y, mu),
            "zero_predictions": int((mu <= 1e-6).sum()), "sum_pred": float(mu.sum()), "sum_obs": float(y.sum()),
            "calibration_ratio": float(mu.sum() / y.sum()) if y.sum() else None,
            "precision_at_k": p, "k": k,
            "coverage80": float(((y >= lo80) & (y <= hi80)).mean()), "coverage90": float(((y >= lo90) & (y <= hi90)).mean()),
            # Most squares have no event and a near-zero mean, so overall coverage is inflated by easy zeros;
            # coverage among squares that did have events is the informative check.
            "coverage80_event_cells": float(((y >= lo80) & (y <= hi80))[y > 0].mean()) if (y > 0).any() else None,
            "coverage90_event_cells": float(((y >= lo90) & (y <= hi90))[y > 0].mean()) if (y > 0).any() else None}


def block_bootstrap(y, a, b, blocks, n=2000):
    """Spatial block bootstrap of MAE(b) - MAE(a) and relative improvement of b over a."""
    rng = np.random.default_rng(SEED)
    ub = np.unique(blocks)
    groups = {u: np.where(blocks == u)[0] for u in ub}
    diffs, rel = [], []
    for _ in range(n):
        idx = np.concatenate([groups[u] for u in rng.choice(ub, len(ub), replace=True)])
        ma, mb = np.mean(np.abs(y[idx] - a[idx])), np.mean(np.abs(y[idx] - b[idx]))
        diffs.append(mb - ma)
        rel.append((ma - mb) / ma if ma else 0)
    return {"mae_diff_p05": float(np.percentile(diffs, 5)), "mae_diff_p95": float(np.percentile(diffs, 95)),
            "rel_improvement_p05": float(np.percentile(rel, 5)), "rel_improvement_p50": float(np.percentile(rel, 50)),
            "rel_improvement_p95": float(np.percentile(rel, 95)), "share_better": float(np.mean(np.array(diffs) < 0)), "resamples": n}


# ---------------------------------------------------------------- experiment
def split(P, origin):
    train = P[(P["asof"] <= origin - pd.DateOffset(months=12)) & P["y"].notna()]   # purge: windows end <= origin
    test = P[P["asof"] == origin]
    return train, test


def validate(P, feats=FEATURES, models=GRID):
    rows = []
    for origin in VAL_ORIGINS:
        train, test = split(P, origin)
        y, ids = test["y"].to_numpy(float), test["cell"].to_numpy()
        for name, pred in baselines(train, test).items():
            rows.append({"origin": origin.date().isoformat(), "model": name, "params": "", **metrics(y, pred, ids)})
        for name, grid in models.items():
            for params in grid:
                t = time.time()
                predict, _ = FIT[name](train, feats, params)
                rows.append({"origin": origin.date().isoformat(), "model": name, "params": json.dumps(params),
                             **metrics(y, predict(test), ids)})
                print(f"  fold {origin.date()} {name} {json.dumps(params)}: MAE {rows[-1]['mae']:.4f} "
                      f"({time.time() - t:.0f} s, {len(train):,} rows)", flush=True)
    return pd.DataFrame(rows)


def best_params(V):
    out = {}
    agg = V[V["params"] != ""].groupby(["model", "params"])[["poisson_deviance", "mae"]].mean().reset_index()
    for name in GRID:
        sub = agg[agg["model"] == name].sort_values(["poisson_deviance", "mae"])
        out[name] = json.loads(sub.iloc[0]["params"])
    return out


def summary(V, chosen):
    rows = []
    for name in ["last_12_months", "five_year_rate", "cell_training_mean"] + list(GRID):
        sub = V[V["model"] == name]
        if name in chosen:
            sub = sub[sub["params"] == json.dumps(chosen[name])]
        rows.append({"model": name, "mae": sub["mae"].mean(), "poisson_deviance": sub["poisson_deviance"].mean(),
                     "precision_at_k": sub["precision_at_k"].mean(), "calibration_ratio": sub["calibration_ratio"].mean()})
    return pd.DataFrame(rows)


def run(label="new_premises", resolution=500, quick=False):
    P, grid = panel(label, resolution)
    V = validate(P)
    chosen = best_params(V)
    return P, grid, V, chosen


def main():
    audit = json.loads((ROOT / "reports/data_audit.json").read_text())
    retro = audit["decision"].get("retrospective", {})
    if retro.get("gate") != "PASS":
        print("Retrospective gate is not PASS; refusing to train.")
        sys.exit(1)
    t0 = time.time()
    np.random.seed(SEED)
    results = {"generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "seed": SEED,
               "source": retro["source"], "target": retro["target"], "label_definitions": LABELS,
               "val_origins": [o.date().isoformat() for o in VAL_ORIGINS], "test_origin": TEST_ORIGIN.date().isoformat(),
               "first_asof": FIRST_ASOF.date().isoformat(), "features": {"history": HISTORY, "neighbours": NEIGH, "context": CONTEXT + ["district"]},
               "hyperparameter_grid": GRID}

    # 1. resolution choice on validation (primary label)
    res = {}
    for r in (500, 1000):
        P, grid, V, chosen = run("new_premises", r)
        S = summary(V, chosen)
        base = S[S["model"].isin(["last_12_months", "five_year_rate", "cell_training_mean"])].sort_values("mae").iloc[0]
        ml = S[S["model"].isin(GRID)].sort_values("mae").iloc[0]
        res[r] = {"P": P, "grid": grid, "V": V, "chosen": chosen, "S": S,
                  "best_baseline": base["model"], "best_ml": ml["model"],
                  "val_rel_improvement": float((base["mae"] - ml["mae"]) / base["mae"]),
                  "events_per_cell_year": float(P[P["asof"].isin(VAL_ORIGINS)]["y"].mean())}
        print(f"resolution {r}: best baseline {base['model']} MAE {base['mae']:.4f}; best ML {ml['model']} MAE {ml['mae']:.4f}; "
              f"rel {res[r]['val_rel_improvement']:+.1%}", flush=True)
    resolution = max(res, key=lambda r: res[r]["val_rel_improvement"])
    R = res[resolution]
    P, grid, V, chosen, S = R["P"], R["grid"], R["V"], R["chosen"], R["S"]
    results["resolution"] = {"chosen": resolution, "rule": "largest validation MAE improvement of the best ML model over the best baseline",
                             "candidates": {str(r): {"best_baseline": res[r]["best_baseline"], "best_ml": res[r]["best_ml"],
                                                     "val_rel_improvement": res[r]["val_rel_improvement"],
                                                     "mean_events_per_cell_year": res[r]["events_per_cell_year"],
                                                     "cells": len(res[r]["grid"])} for r in res}}
    results["validation"] = {"by_origin": V.to_dict("records"), "summary": S.to_dict("records"), "chosen_params": chosen}
    best_baseline = R["best_baseline"]
    candidate = S[S["model"].isin(GRID)].sort_values("mae").iloc[0]["model"]   # selected on validation only
    results["selected_on_validation"] = {"best_baseline": best_baseline, "model": candidate}

    # 2. ablation on validation (selected model family)
    abl = {}
    for name, feats in {"history_only": HISTORY, "history_neighbours": HISTORY + NEIGH, "all": FEATURES}.items():
        Va = validate(P, feats, {candidate: [chosen[candidate]]})
        abl[name] = float(Va[Va["model"] == candidate]["mae"].mean())
    results["ablation_validation_mae"] = abl

    # 3. untouched test
    train, test = split(P, TEST_ORIGIN)
    y, ids = test["y"].to_numpy(float), test["cell"].to_numpy()
    preds = baselines(train, test)
    fitted = {}
    for name in GRID:
        predict, model = FIT[name](train, FEATURES, chosen[name])
        preds[name] = np.clip(predict(test), 0, None)
        fitted[name] = model
    T = {name: metrics(y, p, ids) for name, p in preds.items()}
    blocks = ((test["e"] // 2000).astype(str) + "_" + (test["n"] // 2000).astype(str)).to_numpy()
    boot = block_bootstrap(y, preds[best_baseline], preds[candidate], blocks)
    rel = (T[best_baseline]["mae"] - T[candidate]["mae"]) / T[best_baseline]["mae"]
    central = test["dist_centre_km"].to_numpy() <= 3
    hist_any = test["rate60"].to_numpy() > 0
    groups = {"central (<=3 km)": central, "peripheral (>3 km)": ~central,
              "with events in previous 5 years": hist_any, "no events in previous 5 years": ~hist_any}
    breakdown = {g: {m: float(np.mean(np.abs(y[mask] - preds[m][mask]))) for m in (best_baseline, candidate)} | {"cells": int(mask.sum()), "events": int(y[mask].sum())}
                 for g, mask in groups.items()}
    results["test"] = {"rows": int(len(test)), "events": int(y.sum()), "cells_with_events": int((y > 0).sum()),
                       "train_rows": int(len(train)), "train_asof_range": [train["asof"].min().date().isoformat(), train["asof"].max().date().isoformat()],
                       "metrics": T, "relative_mae_improvement": float(rel), "bootstrap": boot, "breakdown": breakdown,
                       "dispersion_index": float(np.mean((y - preds[candidate]) ** 2 / np.clip(preds[candidate], 1e-6, None)))}

    # 4. attribution (CatBoost SHAP, GLM coefficients)
    from catboost import Pool
    cat = fitted["catboost_poisson"]
    shap = cat.get_feature_importance(Pool(test[FEATURES + ["district"]], cat_features=["district"]), type="ShapValues")[:, :-1]
    results["attribution"] = {"catboost_mean_abs_shap": dict(sorted(zip(FEATURES + ["district"], np.abs(shap).mean(0).round(5).tolist()), key=lambda kv: -kv[1])),
                              "glm_coefficients_log1p_standardised": dict(zip(FEATURES, fitted["poisson_glm"][-1].coef_.round(4).tolist()))}

    # 5. spatial generalisation (secondary): hold out 2 km blocks, train before 2016-02, evaluate at 2017-02
    from sklearn.model_selection import GroupKFold
    pool = P[(P["asof"] <= pd.Timestamp("2016-02-01")) & P["y"].notna()]
    ev = P[P["asof"] == pd.Timestamp("2017-02-01")]
    bl = lambda d: ((d["e"] // 2000).astype(str) + "_" + (d["n"] // 2000).astype(str))  # noqa: E731
    sp = {"baseline": [], "model": []}
    for tr_blocks, te_blocks in GroupKFold(n_splits=5).split(grid, groups=bl(grid)):
        held = set(bl(grid).iloc[te_blocks])
        tr = pool[~bl(pool).isin(held)]
        te = ev[bl(ev).isin(held)]
        predict, _ = FIT[candidate](tr, FEATURES, chosen[candidate])
        sp["model"].append(np.mean(np.abs(te["y"] - np.clip(predict(te), 0, None))))
        sp["baseline"].append(np.mean(np.abs(te["y"] - baselines(tr, te)[best_baseline])) if best_baseline != "cell_training_mean"
                              else np.mean(np.abs(te["y"] - tr["y"].mean())))
    results["spatial_block_cv"] = {"note": "Held-out 2 km blocks; cell-specific baselines fall back to the training mean for unseen cells.",
                                   "baseline_mae": float(np.mean(sp["baseline"])), "model_mae": float(np.mean(sp["model"]))}

    # 6. label sensitivity: same pipeline on the end-date rule (test only, same hyperparameters)
    P2, _ = panel("new_premises_active_rule", resolution)
    tr2, te2 = split(P2, TEST_ORIGIN)
    y2 = te2["y"].to_numpy(float)
    b2 = baselines(tr2, te2)[best_baseline]
    m2, _ = FIT[candidate](tr2, FEATURES, chosen[candidate])
    results["label_sensitivity"] = {"label": "new_premises_active_rule", "events": int(y2.sum()),
                                    "baseline_mae": float(np.mean(np.abs(y2 - b2))), "model_mae": float(np.mean(np.abs(y2 - np.clip(m2(te2), 0, None))))}

    # 7. decision
    beats = rel >= 0.05 and boot["rel_improvement_p05"] > 0
    results["decision"] = {
        "retrospective_model_passes_heuristic": bool(beats),
        "rule": ">=5% MAE improvement over the best baseline on the untouched test, with the 5th percentile of the spatial "
                "block-bootstrap relative improvement above zero",
        "forecast_released": False,
        "why_not_released": "The current-forecast data gate failed: no complete, addressed establishment history exists after 2019, "
                            "so a model trained on 1997-2019 cannot be applied to today.",
    }
    MODELS.mkdir(parents=True, exist_ok=True)
    fitted["catboost_poisson"].save_model(str(MODELS / "catboost_poisson.cbm"))
    if "lightgbm_poisson" in fitted:
        fitted["lightgbm_poisson"].booster_.save_model(str(MODELS / "lightgbm_poisson.txt"))
    glm = fitted["poisson_glm"]
    (MODELS / "poisson_glm.json").write_text(json.dumps({"features": FEATURES, "transform": "log1p then standardise",
        "mean": glm[1].mean_.tolist(), "scale": glm[1].scale_.tolist(), "coef": glm[-1].coef_.tolist(), "intercept": float(glm[-1].intercept_),
        "alpha": chosen["poisson_glm"]["alpha"]}, indent=1))
    (MODELS / "README.md").write_text("Retrospective models (trained on as-of months 2005-01..2017-02, licence history to 2019-02). "
                                      "Not forecasts for today; see reports/model_evaluation.md.\n")
    out = test[["cell", "asof", "y", "lag12", "rate60", "dist_centre_km"]].copy()
    for k, v in preds.items():
        out[f"pred_{k}"] = v
    out.to_parquet(ROOT / "data/processed/retrospective_test_predictions.parquet", index=False)
    # Versioned feature table at the chosen resolution (inputs to every model above; y is the 12-month target).
    P.to_parquet(ROOT / f"data/processed/retrospective_features_{resolution}m.parquet", index=False)
    (MODELS / "meta.json").write_text(json.dumps({
        "resolution_m": resolution, "features": FEATURES, "categorical": ["district"], "chosen_params": chosen,
        "trained_on_asof": results["test"]["train_asof_range"], "test_origin": TEST_ORIGIN.date().isoformat(),
        "selected_on_validation": candidate, "best_baseline": best_baseline, "seed": SEED,
        "feature_table": f"data/processed/retrospective_features_{resolution}m.parquet",
        "note": "Retrospective artefacts. Not a forecast for today."}, indent=1) + "\n")
    results["runtime_s"] = round(time.time() - t0, 1)
    (ROOT / "reports/model_evaluation.json").write_text(json.dumps(results, indent=1, default=str) + "\n")
    web_summary = {"test_window": "2018-02-01 to 2019-01-31", "resolution_m": resolution, "events": results["test"]["events"],
                   "best_baseline": best_baseline, "model": candidate,
                   "mae": {best_baseline: T[best_baseline]["mae"], candidate: T[candidate]["mae"]},
                   "relative_mae_improvement": rel, "bootstrap_p05_p95": [boot["rel_improvement_p05"], boot["rel_improvement_p95"]],
                   "precision_at_k": {best_baseline: T[best_baseline]["precision_at_k"], candidate: T[candidate]["precision_at_k"], "k": T[candidate]["k"]},
                   "passes_heuristic": bool(beats), "forecast_released": False}
    (WEB / "model.json").write_text(json.dumps(web_summary, indent=1) + "\n")
    status = json.loads((WEB / "status.json").read_text())
    status["model"] = {"state": "retrospective_only",
                       "summary": (f"A retrospective test on the 2005–2019 licence history ({resolution} m squares, test year 2018-02 to 2019-01) "
                                   f"{'beat' if beats else 'did not credibly beat'} the best simple baseline "
                                   f"({rel:+.1%} MAE; block-bootstrap 90% range {boot['rel_improvement_p05']:+.0%} to {boot['rel_improvement_p95']:+.0%}). "
                                   "It cannot be applied to today because the addressed licence data end in 2019, so no forecast is published.")}
    (WEB / "status.json").write_text(json.dumps(status, ensure_ascii=False, indent=1) + "\n")
    import report
    report.write(results)
    print(json.dumps({"resolution": resolution, "best_baseline": best_baseline, "model": candidate,
                      "test": {k: T[k]["mae"] for k in T}, "rel": rel, "boot": boot, "decision": results["decision"]}, indent=1, default=str))


if __name__ == "__main__":
    main()
