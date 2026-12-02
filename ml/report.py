"""Write reports/model_evaluation.md from the results dictionary produced by ml/train.py."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAMES = {"last_12_months": "Baseline: last 12 months", "five_year_rate": "Baseline: 5-year annual rate",
         "cell_training_mean": "Baseline: cell's training mean", "poisson_glm": "Poisson regression (L2)",
         "catboost_poisson": "CatBoost (Poisson)", "lightgbm_poisson": "LightGBM (Poisson)"}


def f(x, p=4):
    return "–" if x is None else (f"{x:.{p}f}" if isinstance(x, float) else str(x))


def table(rows, head):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(map(str, r)) + " |" for r in rows])


def write(R: dict):
    T, Tm = R["test"], R["test"]["metrics"]
    sel, base = R["selected_on_validation"]["model"], R["selected_on_validation"]["best_baseline"]
    boot, dec = T["bootstrap"], R["decision"]
    res = R["resolution"]
    lines = [
        "# Model evaluation: retrospective backtest (no forecast released)",
        "",
        f"_Generated {R['generated_utc']} by `ml/train.py` (seed {R['seed']}, runtime {R['runtime_s']} s). "
        "Machine-readable: `reports/model_evaluation.json`._",
        "",
        "## Decision",
        "",
        f"- **Current forecast: not released.** {dec['why_not_released']}",
        f"- **Retrospective test:** the model selected on validation (**{NAMES[sel]}**) "
        f"{'met' if dec['retrospective_model_passes_heuristic'] else 'did not meet'} the pre-declared heuristic "
        f"({dec['rule']}). Its relative test MAE improvement over the best baseline ({NAMES[base]}) was **{T['relative_mae_improvement']:+.1%}** (positive = model better). "
        f"The spatial block-bootstrap 90% range was {boot['rel_improvement_p05']:+.1%} to {boot['rel_improvement_p95']:+.1%}.",
        "- The website shows observed history only. The methodology panel summarises this experiment and labels it as retrospective.",
        "",
        "## Question, data and target",
        "",
        f"- Source: {R['source']} (see `reports/data_audit.md` §5 for the audit, exclusions and the retrospective gate).",
        f"- Target: {R['target']}. Primary label: an eligible licence starting at a building where no eligible licence started in the previous 3 years. Sensitivity label: no eligible licence active at the building in the previous 365 days.",
        "- Unit: one row per square and monthly as-of date, zero counts included. "
        f"As-of dates run from {R['first_asof']} to {R['test_origin']}, with prehistory from 1997 for lags.",
        "- Features use only events before the as-of date. Lagged counts cover 3/6/12/24 months, a 5-year rate and all eligible licence starts "
        "in the last 36 months. Neighbour sums use the 8 adjacent squares. Context features are distance to the centre, the clipped-area share, "
        "citywide events in the last 12 months, the month and the eldership. Recorded end dates are **not** used as features, because their "
        "timing is unreliable (2014 clean-up), which would risk leakage.",
        "",
        "## Evaluation design (declared before running)",
        "",
        f"- Rolling-origin validation at {', '.join(R['val_origins'])}. Each fold trains only on as-of months whose 12-month target window "
        "ends on or before the fold origin (purged), and evaluates one as-of date per fold, so evaluation rows do not overlap.",
        f"- Untouched test: as-of {R['test_origin']} (outcomes 2018-02-01 to 2019-01-31). Training as-of range: "
        f"{T['train_asof_range'][0]} to {T['train_asof_range'][1]} ({T['train_rows']:,} rows). Hyperparameters, resolution and model "
        "family were chosen on validation only (tuned on mean Poisson deviance, ranked on MAE).",
        f"- Hotspot definition for Precision@K: cells with at least 1 event if those are ≤5% of cells, otherwise the top 5% by count with ties included. "
        "K = number of hotspot cells; tied predictions are broken by cell id.",
        "- Intervals are 80% and 90% Poisson predictive intervals around each predicted mean, with empirical coverage reported.",
        "",
        "## Resolution choice (validation)",
        "",
        table([[f"{r} m", v["cells"], f"{v['mean_events_per_cell_year']:.3f}", NAMES[v["best_baseline"]], NAMES[v["best_ml"]],
                f"{v['val_rel_improvement']:+.1%}"] for r, v in res["candidates"].items()],
              ["Resolution", "Cells", "Mean events per cell-year", "Best baseline", "Best ML", "Validation MAE improvement"]),
        "",
        f"Chosen: **{res['chosen']} m** ({res['rule']}). The website grid stays at 500 m for the observed history.",
        "",
        "## Validation summary (mean over 4 origins, chosen hyperparameters)",
        "",
        table([[NAMES[r["model"]], f(r["mae"]), f(r["poisson_deviance"]), f(r["precision_at_k"], 3), f(r["calibration_ratio"], 2)]
               for r in R["validation"]["summary"]], ["Model", "MAE", "Poisson deviance", "Precision@K", "Calibration (Σpred/Σobs)"]),
        "",
        "Chosen hyperparameters: " + "; ".join(f"{NAMES[k]} {json.dumps(v)}" for k, v in R["validation"]["chosen_params"].items()) + ".",
        "",
        "Performance across time (validation MAE by origin):",
        "",
    ]
    by = {}
    chosen = R["validation"]["chosen_params"]
    for r in R["validation"]["by_origin"]:
        if r["params"] == "" or r["params"] == json.dumps(chosen.get(r["model"])):
            by.setdefault(r["model"], {})[r["origin"]] = r["mae"]
    lines += [table([[NAMES[m]] + [f(v[o]) for o in R["val_origins"]] for m, v in by.items()], ["Model"] + R["val_origins"]), ""]
    lines += [
        "## Untouched test (as-of 2018-02-01, outcomes to 2019-01-31)",
        "",
        f"{T['rows']:,} squares; {T['events']} new-premises events in {T['cells_with_events']} squares.",
        "",
        table([[NAMES[m], f(v["mae"]), f(v["poisson_deviance"]), f(v["precision_at_k"], 3), v["k"], f(v["calibration_ratio"], 2),
                f(v["coverage80"], 3), f(v["coverage90"], 3), f(v.get("coverage90_event_cells"), 3), v["zero_predictions"]] for m, v in Tm.items()],
              ["Model", "MAE", "Poisson deviance", "Precision@K", "K", "Calibration", "80% PI coverage", "90% PI coverage",
               "90% PI coverage, squares with events", "Zero predictions"]),
        "",
        f"Reading the table: Precision@K counts how many of the K = {Tm[sel]['k']} squares that had an event were among the K highest predictions "
        f"({round(Tm[sel]['precision_at_k'] * Tm[sel]['k'])} for {NAMES[sel]}, {round(Tm[base]['precision_at_k'] * Tm[base]['k'])} for {NAMES[base]}). "
        "Poisson deviance clips zero predictions to 1e-6, so baselines that predict exactly zero for squares that then have an event are heavily penalised; "
        "deviance therefore favours models that never predict zero and should be read with that in mind. Overall interval coverage is close to 1 "
        "because most squares have no event and a near-zero mean; the coverage among squares that had events is the informative check.",
        "",
        *([f"**Note on baselines.** The baseline compared against was chosen on validation ({NAMES[base]}). On the test year a different baseline, "
           f"{NAMES[min((k for k in Tm if k in ('last_12_months', 'five_year_rate', 'cell_training_mean')), key=lambda k: Tm[k]['mae'])]}, "
           f"had the lowest MAE of all methods ({min(Tm[k]['mae'] for k in ('last_12_months', 'five_year_rate', 'cell_training_mean')):.4f}). "
           "The comparison is not switched after seeing test results, but this strengthens the conclusion: no model beat simple history on MAE.", ""]
          if min(('last_12_months', 'five_year_rate', 'cell_training_mean'), key=lambda k: Tm[k]['mae']) != base else []),
        f"Relative MAE improvement of {NAMES[sel]} vs {NAMES[base]}: **{T['relative_mae_improvement']:+.2%}**. Spatial block bootstrap "
        f"(2 km blocks, {boot['resamples']} resamples): median {boot['rel_improvement_p50']:+.1%}, 90% range {boot['rel_improvement_p05']:+.1%} "
        f"to {boot['rel_improvement_p95']:+.1%}; the model had the lower MAE in {boot['share_better']:.0%} of resamples. "
        f"Dispersion index of test residuals: {T['dispersion_index']:.2f} (1 = Poisson).",
        "",
        "Breakdown (test MAE):",
        "",
        table([[g, v["cells"], v["events"], f(v[base]), f(v[sel])] for g, v in T["breakdown"].items()],
              ["Group", "Cells", "Events", NAMES[base], NAMES[sel]]),
        "",
        "## Diagnostics",
        "",
        "Feature-set ablation (validation MAE, selected model family): "
        + ", ".join(f"{k} {v:.4f}" for k, v in R["ablation_validation_mae"].items()) + ".",
        "",
        f"Spatial generalisation (secondary; held-out 2 km blocks, origin 2017-02): baseline MAE {R['spatial_block_cv']['baseline_mae']:.4f}, "
        f"model MAE {R['spatial_block_cv']['model_mae']:.4f}. {R['spatial_block_cv']['note']} The fallback is a weak comparator, so this "
        "shows only that the model transfers to unseen areas better than a citywide average, not that it forecasts well.",
        "",
        f"Label sensitivity (end-date rule, same settings): {R['label_sensitivity']['events']} test events; baseline MAE "
        f"{R['label_sensitivity']['baseline_mae']:.4f}, model MAE {R['label_sensitivity']['model_mae']:.4f}.",
        "",
        "Attribution (CatBoost, mean |SHAP| on test rows, in log-rate units; associations, not causes. `nb_` = sum over the 8 neighbouring squares, "
        "`rate60` = events per year over the previous 5 years, `lic36` = all eligible licence starts in the previous 36 months): "
        + ", ".join(f"{k} {v:.4f}" for k, v in list(R["attribution"]["catboost_mean_abs_shap"].items())[:8]) + ".",
        "",
        "## Failure modes and limitations",
        "",
        "- Events are very sparse: most squares see no new licensed café/restaurant premises in a year, so MAE is dominated by zeros, "
        "and a model that predicts small positive means everywhere can score worse on MAE than a zero-heavy baseline even when it ranks squares better.",
        "- The label covers only alcohol-licensed cafés and restaurants. It is a licence registration, not an opening, and the building-level "
        "3-year rule can merge distinct venues in large buildings such as malls.",
        "- The data end in February 2019 (complete) and November 2020 (active-only). Everything here is historical. A model "
        "trained on 2005–2018 relationships says nothing reliable about 2027.",
        "- Supporting diagnostics are mixed: on the test year the models rank event squares slightly better (Precision@K) and have lower Poisson "
        "deviance, but they are worse on MAE, worse in the centre, and under-predict the citywide total (calibration below 1). On validation the "
        "cell's-mean baseline ranked better than every model.",
        f"- Uncertainty is under-stated where it matters: nominal 90% Poisson intervals covered only {Tm[sel]['coverage90_event_cells']:.0%} of the "
        f"squares that actually had events ({NAMES[sel]}). Overall coverage looks near-perfect only because of the many empty squares. Any future "
        "forecast would need wider, empirically calibrated intervals (for example, conformal intervals on held-out residuals).",
        "- One test year is a single realisation. The bootstrap captures spatial sampling variability but not year-to-year shocks "
        "(for example the 2020 pandemic).",
        "",
        "## Model card",
        "",
        table([["Model", NAMES[sel] + f" {json.dumps(chosen[sel])}"],
               ["Training data", f"Vilnius alcohol-licence history, as-of {T['train_asof_range'][0]}..{T['train_asof_range'][1]}"],
               ["Intended use", "Retrospective methodology evidence only"],
               ["Not for", "Current forecasts, investment, property or business decisions"],
               ["Artefacts", "`models/retrospective/` (CatBoost .cbm, LightGBM .txt, GLM coefficients .json); test predictions in "
                             "`data/processed/retrospective_test_predictions.parquet`"],
               ["Released forecast", "None"]], ["Field", "Value"]),
        "",
    ]
    (ROOT / "reports/model_evaluation.md").write_text("\n".join(lines))
