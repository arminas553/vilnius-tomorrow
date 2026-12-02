# Model evaluation: retrospective backtest (no forecast released)

_Generated 2026-12-02T16:49:15+00:00 by `ml/train.py` (seed 42, runtime 656.4 s). Machine-readable: `reports/model_evaluation.json`._

## Decision

- **Current forecast: not released.** The current-forecast data gate failed: no complete, addressed establishment history exists after 2019, so a model trained on 1997-2019 cannot be applied to today.
- **Retrospective test:** the model selected on validation (**LightGBM (Poisson)**) did not meet the pre-declared heuristic (>=5% MAE improvement over the best baseline on the untouched test, with the 5th percentile of the spatial block-bootstrap relative improvement above zero). Its relative test MAE improvement over the best baseline (Baseline: cell's training mean) was **-0.3%** (positive = model better). The spatial block-bootstrap 90% range was -5.9% to +6.3%.
- The website shows observed history only. The methodology panel summarises this experiment and labels it as retrospective.

## Question, data and target

- Source: City of Vilnius alcohol-licence register (GitHub), 1997 to 2019-02-18 (see `reports/data_audit.md` §5 for the audit, exclusions and the retrospective gate).
- Target: New licensed café/restaurant premises per 500 m square in the next 12 months (licence registrations, not openings). Primary label: an eligible licence starting at a building where no eligible licence started in the previous 3 years. Sensitivity label: no eligible licence active at the building in the previous 365 days.
- Unit: one row per square and monthly as-of date, zero counts included. As-of dates run from 2005-01-01 to 2018-02-01, with prehistory from 1997 for lags.
- Features use only events before the as-of date. Lagged counts cover 3/6/12/24 months, a 5-year rate and all eligible licence starts in the last 36 months. Neighbour sums use the 8 adjacent squares. Context features are distance to the centre, the clipped-area share, citywide events in the last 12 months, the month and the eldership. Recorded end dates are **not** used as features, because their timing is unreliable (2014 clean-up), which would risk leakage.

## Evaluation design (declared before running)

- Rolling-origin validation at 2014-02-01, 2015-02-01, 2016-02-01, 2017-02-01. Each fold trains only on as-of months whose 12-month target window ends on or before the fold origin (purged), and evaluates one as-of date per fold, so evaluation rows do not overlap.
- Untouched test: as-of 2018-02-01 (outcomes 2018-02-01 to 2019-01-31). Training as-of range: 2005-01-01 to 2017-02-01 (264,552 rows). Hyperparameters, resolution and model family were chosen on validation only (tuned on mean Poisson deviance, ranked on MAE).
- Hotspot definition for Precision@K: cells with at least 1 event if those are ≤5% of cells, otherwise the top 5% by count with ties included. K = number of hotspot cells; tied predictions are broken by cell id.
- Intervals are 80% and 90% Poisson predictive intervals around each predicted mean, with empirical coverage reported.

## Resolution choice (validation)

| Resolution | Cells | Mean events per cell-year | Best baseline | Best ML | Validation MAE improvement |
|---|---|---|---|---|---|
| 500 m | 1812 | 0.035 | Baseline: cell's training mean | LightGBM (Poisson) | -5.5% |
| 1000 m | 500 | 0.128 | Baseline: cell's training mean | CatBoost (Poisson) | -7.6% |

Chosen: **500 m** (largest validation MAE improvement of the best ML model over the best baseline). The website grid stays at 500 m for the observed history.

## Validation summary (mean over 4 origins, chosen hyperparameters)

| Model | MAE | Poisson deviance | Precision@K | Calibration (Σpred/Σobs) |
|---|---|---|---|---|
| Baseline: last 12 months | 0.0421 | 0.5492 | 0.323 | 0.93 |
| Baseline: 5-year annual rate | 0.0398 | 0.2413 | 0.420 | 0.94 |
| Baseline: cell's training mean | 0.0394 | 0.1541 | 0.504 | 0.96 |
| Poisson regression (L2) | 0.0421 | 0.1158 | 0.465 | 0.86 |
| CatBoost (Poisson) | 0.0421 | 0.1117 | 0.467 | 0.86 |
| LightGBM (Poisson) | 0.0416 | 0.1089 | 0.460 | 0.88 |

Chosen hyperparameters: Poisson regression (L2) {"alpha": 0.001}; CatBoost (Poisson) {"depth": 6, "lr": 0.03}; LightGBM (Poisson) {"leaves": 7, "n": 400}.

Performance across time (validation MAE by origin):

| Model | 2014-02-01 | 2015-02-01 | 2016-02-01 | 2017-02-01 |
|---|---|---|---|---|
| Baseline: last 12 months | 0.0397 | 0.0458 | 0.0403 | 0.0425 |
| Baseline: 5-year annual rate | 0.0402 | 0.0437 | 0.0389 | 0.0366 |
| Baseline: cell's training mean | 0.0391 | 0.0410 | 0.0406 | 0.0368 |
| Poisson regression (L2) | 0.0407 | 0.0452 | 0.0416 | 0.0408 |
| CatBoost (Poisson) | 0.0390 | 0.0445 | 0.0440 | 0.0407 |
| LightGBM (Poisson) | 0.0408 | 0.0440 | 0.0421 | 0.0393 |

## Untouched test (as-of 2018-02-01, outcomes to 2019-01-31)

1,812 squares; 64 new-premises events in 40 squares.

| Model | MAE | Poisson deviance | Precision@K | K | Calibration | 80% PI coverage | 90% PI coverage | 90% PI coverage, squares with events | Zero predictions |
|---|---|---|---|---|---|---|---|---|---|
| Baseline: last 12 months | 0.0370 | 0.3998 | 0.425 | 40 | 0.98 | 0.986 | 0.987 | 0.425 | 1765 |
| Baseline: 5-year annual rate | 0.0340 | 0.2180 | 0.450 | 40 | 0.94 | 0.991 | 0.992 | 0.650 | 1692 |
| Baseline: cell's training mean | 0.0361 | 0.1624 | 0.450 | 40 | 0.96 | 0.990 | 0.995 | 0.775 | 1601 |
| Poisson regression (L2) | 0.0379 | 0.1043 | 0.500 | 40 | 1.03 | 0.989 | 0.990 | 0.525 | 0 |
| CatBoost (Poisson) | 0.0382 | 0.1078 | 0.500 | 40 | 0.78 | 0.990 | 0.990 | 0.550 | 0 |
| LightGBM (Poisson) | 0.0363 | 0.1013 | 0.500 | 40 | 0.82 | 0.988 | 0.992 | 0.625 | 0 |

Reading the table: Precision@K counts how many of the K = 40 squares that had an event were among the K highest predictions (20 for LightGBM (Poisson), 18 for Baseline: cell's training mean). Poisson deviance clips zero predictions to 1e-6, so baselines that predict exactly zero for squares that then have an event are heavily penalised; deviance therefore favours models that never predict zero and should be read with that in mind. Overall interval coverage is close to 1 because most squares have no event and a near-zero mean; the coverage among squares that had events is the informative check.

**Note on baselines.** The baseline compared against was chosen on validation (Baseline: cell's training mean). On the test year a different baseline, Baseline: 5-year annual rate, had the lowest MAE of all methods (0.0340). The comparison is not switched after seeing test results, but this strengthens the conclusion: no model beat simple history on MAE.

Relative MAE improvement of LightGBM (Poisson) vs Baseline: cell's training mean: **-0.34%**. Spatial block bootstrap (2 km blocks, 2000 resamples): median +0.1%, 90% range -5.9% to +6.3%; the model had the lower MAE in 51% of resamples. Dispersion index of test residuals: 0.90 (1 = Poisson).

Breakdown (test MAE):

| Group | Cells | Events | Baseline: cell's training mean | LightGBM (Poisson) |
|---|---|---|---|---|
| central (<=3 km) | 113 | 45 | 0.2600 | 0.2819 |
| peripheral (>3 km) | 1699 | 19 | 0.0213 | 0.0199 |
| with events in previous 5 years | 120 | 52 | 0.3804 | 0.3397 |
| no events in previous 5 years | 1692 | 12 | 0.0117 | 0.0147 |

## Diagnostics

Feature-set ablation (validation MAE, selected model family): history_only 0.0433, history_neighbours 0.0413, all 0.0416.

Spatial generalisation (secondary; held-out 2 km blocks, origin 2017-02): baseline MAE 0.0671, model MAE 0.0435. Held-out 2 km blocks; cell-specific baselines fall back to the training mean for unseen cells. The fallback is a weak comparator, so this shows only that the model transfers to unseen areas better than a citywide average, not that it forecasts well.

Label sensitivity (end-date rule, same settings): 35 test events; baseline MAE 0.0238, model MAE 0.0244.

Attribution (CatBoost, mean |SHAP| on test rows, in log-rate units; associations, not causes. `nb_` = sum over the 8 neighbouring squares, `rate60` = events per year over the previous 5 years, `lic36` = all eligible licence starts in the previous 36 months): nb_rate60 0.2896, dist_centre_km 0.2307, nb_lic36 0.1779, rate60 0.1450, area_frac 0.1319, lic36 0.0982, city_lag12 0.0871, district 0.0409.

## Failure modes and limitations

- Events are very sparse: most squares see no new licensed café/restaurant premises in a year, so MAE is dominated by zeros, and a model that predicts small positive means everywhere can score worse on MAE than a zero-heavy baseline even when it ranks squares better.
- The label covers only alcohol-licensed cafés and restaurants. It is a licence registration, not an opening, and the building-level 3-year rule can merge distinct venues in large buildings such as malls.
- The data end in February 2019 (complete) and November 2020 (active-only). Everything here is historical. A model trained on 2005–2018 relationships says nothing reliable about 2027.
- Supporting diagnostics are mixed: on the test year the models rank event squares slightly better (Precision@K) and have lower Poisson deviance, but they are worse on MAE, worse in the centre, and under-predict the citywide total (calibration below 1). On validation the cell's-mean baseline ranked better than every model.
- Uncertainty is under-stated where it matters: nominal 90% Poisson intervals covered only 62% of the squares that actually had events (LightGBM (Poisson)). Overall coverage looks near-perfect only because of the many empty squares. Any future forecast would need wider, empirically calibrated intervals (for example, conformal intervals on held-out residuals).
- One test year is a single realisation. The bootstrap captures spatial sampling variability but not year-to-year shocks (for example the 2020 pandemic).

## Model card

| Field | Value |
|---|---|
| Model | LightGBM (Poisson) {"leaves": 7, "n": 400} |
| Training data | Vilnius alcohol-licence history, as-of 2005-01-01..2017-02-01 |
| Intended use | Retrospective methodology evidence only |
| Not for | Current forecasts, investment, property or business decisions |
| Artefacts | `models/retrospective/` (CatBoost .cbm, LightGBM .txt, GLM coefficients .json); test predictions in `data/processed/retrospective_test_predictions.parquet` |
| Released forecast | None |
