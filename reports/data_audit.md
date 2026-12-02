# Data audit: café and restaurant establishment events, Vilnius

_Generated 2026-12-02T16:23:38+00:00 by `scripts/audit.py`. Machine-readable version: `reports/data_audit.json`._

## Gate decision: **FAIL** (2026-12-02)

No lawful public source gives a reasonably complete, consistently defined, geolocated history of new café and restaurant registrations in Vilnius. Training a forecast would mean learning from survivorship-biased re-registration dates, so no current forecast is published and the Future view is disabled. A separate retrospective test on the 1997–2019 licence history is described in the methodology.

- The official VMVT register is published as an active-only list: closed premises disappear and the archive returns no data.
- Records churn: only 29% of registrations listed in 2018-05 are still listed with the same address and date, even though 80% of those buildings still host a café or restaurant, so dates reflect re-registration, not openings.
- Its only date is the current certificate/order date, which resets on re-registration or operator change, and the activity codes changed in 2019–2020.
- Alcohol-licence and company registers have dates but no premises locations; the open API copy of the VMVT register has no addresses.

### Criteria

| Criterion | Result | Evidence |
|---|---|---|
| operating_locations | PASS | The VMVT current list gives premises addresses (1761 eligible Vilnius café/restaurant entries). |
| event_history_complete | FAIL | Only currently active premises are listed; closed premises are removed. The archive (amtsr) returns no data. Of registrations in the 2018-05 snapshot, only 29% are still listed with the same address and date today, although 80% of those buildings still host some café/restaurant entry. |
| date_semantics_known | FAIL | The single date is the issue date of the premises' current certificate/registration order. It resets on re-registration, operator change and recoding, so it is not a first-registration or opening date. |
| consistent_categories_over_time | FAIL | Codes 56.10.0.R/K end at 2019-12-12 / 2019-12-16 and were replaced by 56.10.0.KR (entries from 2015); issuing units were reorganised around 2020. |
| five_years_independent_history | FAIL | Yearly counts of surviving entries rise towards the present because older entries have been removed or re-dated; no five-year window has a defensible complete event history. |
| valid_dates_90pct | PASS | 100% of eligible current-list dates are valid ISO dates not after retrieval. |
| geocoding_90pct | PASS | 96.5% of eligible current-list premises matched one Vilnius address point exactly. |
| alternative_event_sources | FAIL | The City of Vilnius licence register (GitHub) has addressed, dated events with closures but ends in 2019-02 (complete) / 2020-11 (active-only): usable only for a retrospective experiment, not a current forecast. Alcohol licences (LIS) have dated events but no premises address or catering flag and drop cancelled licences; the data.gov.lt API copy of the VMVT register has blank addresses in every row and stops in 2023; fis.xml has two snapshots only (2017-07, ~2018-05). |
| untouched_12_month_test | FAIL | A 12-month test window exists in calendar terms, but its labels would be survivorship-biased re-registrations, so a test score would not measure forecasting of new establishments. |

## Sources examined

| Cache id | URL | Retrieved | Licence | Bytes | SHA-256 (prefix) |
|---|---|---|---|---|---|
| address-points-count | https://zemelapiai.vplanas.lt/arcgis/rest/services/Open_Data/Adresiniai_taskai_OD/MapServer/0/query | 2026-12-02 | Vilnius City Municipality reuse conditions | 15 | c9cb71206ff2 |
| address-points-000000 | https://zemelapiai.vplanas.lt/arcgis/rest/services/Open_Data/Adresiniai_taskai_OD/MapServer/0/query | 2026-12-02 | Vilnius City Municipality reuse conditions | 364,002 | bc1e72e8b55f |
| vmvt-api-subjektas | https://get.data.gov.lt/datasets/gov/vmvt/maisto_tvarkymo_subjektai/Subjektas/:format/csv | 2026-12-02 | CC BY 4.0 | 71,730,572 | ee32001bb4c8 |
| mtsr-56.10.0.R | https://vmvt.lt/opendata/mtsr/index.php | 2026-12-02 | CC BY 4.0 | 107,959 | 5981856b0d87 |
| mtsr-56.10.0.K | https://vmvt.lt/opendata/mtsr/index.php | 2026-12-02 | CC BY 4.0 | 211,233 | 52f836400a4e |
| mtsr-56.10.0.KR | https://vmvt.lt/opendata/mtsr/index.php | 2026-12-02 | CC BY 4.0 | 739,916 | 03c0363dee2e |
| mtsr-56.0.0.SK | https://vmvt.lt/opendata/mtsr/index.php | 2026-12-02 | CC BY 4.0 | 40,168 | 800d070834b6 |
| fis-fis_2017 | https://web.archive.org/web/20170721225137id_/http://vmvt.lt:80/opendata/fis.xml | 2026-12-02 | CC BY 4.0 | 2,954,291 | 7e64edac6996 |
| fis-fis_current | https://vmvt.lt/opendata/fis.xml | 2026-12-02 | CC BY 4.0 | 3,115,116 | 6e22aaf3be08 |
| amtsr-probe | https://vmvt.lt/opendata/amtsr/index.php | 2026-12-02 | CC BY 4.0 | 27,277 | 4883ed4e34a2 |
| lis-licencijos | https://www.registrucentras.lt/aduomenys/ | 2026-12-02 | CC BY 4.0 | 28,407,673 | d302c4ae437a |
| vilnius-gh-alcohol_licenses_2019 | https://raw.githubusercontent.com/vilnius/licenses-and-permits/8983f6c6257682622c8a1c82fb1e87a146ff07e1/alcohol_licenses_2019.csv | 2026-12-02 | No licence file in the repository | 2,646,951 | 55ccc90cc0b8 |
| vilnius-gh-alcohol_licenses | https://raw.githubusercontent.com/vilnius/licenses-and-permits/f47cb26beb3c0f4d8ca20a3c91a08b54b2c5c8fa/alcohol_licenses.csv | 2026-12-02 | No licence file in the repository | 1,107,450 | fb2a0abc72ca |

Address-point pages (42 requests) are hashed individually in the JSON report.

## 1. VMVT current food-business list (vmvt.lt/opendata/mtsr)

The only source with premises-level operating addresses that is current. Queried per main-activity code with the municipality filter; results post-filtered to `Vilniaus m. sav.`.

| Row outcome | Rows |
|---|---|
| eligible | 1761 |
| outside Vilnius city municipality (loose search match) | 86 |
| excluded: non-public or non-café premises by name | 25 |

- Eligible entries: **1761** (restaurant: 476, other_catering: 124, cafe: 1161); distinct operators 1171.
- Valid dates: 100%. Latest date per code: 56.10.0.R 2019-12-12, 56.10.0.K 2019-12-16, 56.10.0.KR 2026-12-02, 56.0.0.SK 2017-09-13.
- Geocoding (exact address-point match): **96.5%** (1699 of 1761); outcomes: matched: 1699, no exact address point: 30, unparsed address: 32.
- Entries sharing a building address with another entry: 922 (food courts, malls, seasonal terraces).

Entries by date of the current certificate/order and main-activity code (active entries only):

| Year | 56.10.0.R | 56.10.0.K | 56.10.0.KR | 56.0.0.SK | Total |
|---|---|---|---|---|---|
| 2007 | 0 | 2 | 0 | 0 | 2 |
| 2008 | 9 | 10 | 0 | 0 | 19 |
| 2009 | 10 | 20 | 0 | 0 | 30 |
| 2010 | 6 | 28 | 0 | 0 | 34 |
| 2011 | 6 | 21 | 0 | 4 | 31 |
| 2012 | 8 | 24 | 0 | 3 | 35 |
| 2013 | 2 | 15 | 0 | 0 | 17 |
| 2014 | 11 | 27 | 0 | 2 | 40 |
| 2015 | 14 | 26 | 1 | 3 | 44 |
| 2016 | 18 | 32 | 0 | 5 | 55 |
| 2017 | 23 | 41 | 0 | 2 | 66 |
| 2018 | 30 | 53 | 0 | 0 | 83 |
| 2019 | 20 | 66 | 3 | 0 | 89 |
| 2020 | 0 | 0 | 147 | 0 | 147 |
| 2021 | 0 | 0 | 154 | 0 | 154 |
| 2022 | 0 | 0 | 176 | 0 | 176 |
| 2023 | 0 | 0 | 150 | 0 | 150 |
| 2024 | 0 | 0 | 192 | 0 | 192 |
| 2025 | 0 | 0 | 200 | 0 | 200 |
| 2026 | 0 | 0 | 197 | 0 | 197 |

**Date semantics.** Before 2020 the date is a food-handling certificate issue date; from 2020 it is the date of the order registering the business. Codes R and K stop in December 2019 and are replaced by KR. A premises that is re-registered (new operator, recoding) receives a new date, so the dates are not first registrations or openings.

## 2. VMVT fis.xml snapshots

| Snapshot | Vilnius café/restaurant rows | Eligible | Distinct MT_ID | Latest certificate | Geocoded |
|---|---|---|---|---|---|
| 2017-07-21 | 1151 | 1126 | 1126 | 2017-07-21 | 92.0% |
| 2018-05-07 | 1251 | 1223 | 1223 | 2018-05-07 | 92.6% |

Between the two snapshots (2017-07-21 → 2018-05-07): 1049 premises IDs in both, 77 disappeared, 174 appeared. The file at vmvt.lt has not been updated since about May 2018.

## 3. Survivorship bias

Geocoded premises of the ~2018 snapshot, matched to the current list by building address and certificate date (record survival) or by building address only (address survival).

| Certificate year | In ~2018 snapshot (geocoded) | Same record listed now | Building still has an entry now | Current-list entries dated that year |
|---|---|---|---|---|
| 2007 | 10 | 2 (20%) | 6 (60%) | 2 |
| 2008 | 59 | 18 (30%) | 44 (75%) | 19 |
| 2009 | 76 | 25 (33%) | 59 (78%) | 30 |
| 2010 | 70 | 23 (33%) | 52 (74%) | 34 |
| 2011 | 72 | 25 (35%) | 60 (83%) | 31 |
| 2012 | 74 | 26 (35%) | 65 (88%) | 35 |
| 2013 | 59 | 10 (17%) | 43 (73%) | 17 |
| 2014 | 106 | 32 (30%) | 79 (74%) | 40 |
| 2015 | 122 | 36 (30%) | 94 (77%) | 44 |
| 2016 | 159 | 46 (29%) | 138 (87%) | 55 |
| 2017 | 242 | 62 (26%) | 198 (82%) | 66 |
| 2018 | 78 | 21 (27%) | 68 (87%) | 83 |

Overall, 29% of the ~2018 registrations are still listed unchanged, while 80% of their buildings still host a listed café or restaurant. Premises persist but their registration records are replaced, so the current list cannot be read as a history of new establishments: older years are progressively depleted and re-dated.

## 4. Other sources

- **data.gov.lt API copy of the VMVT register** (`Subjektas`): 195,560 rows; blank share: mt_adresas 100%, pavadinimas 100%, jar_kodas._id 100%, isdavimas 0%. Latest issue date 2023-03-08. EVRK 56 rows 53,308. Not spatially usable.
- **VMVT archive (amtsr)**: result table returned: False. The archive search form returns no result table for any tested query (12 bounded variants tried by the probe; one reproduced here). No archive data is obtainable.
- **Alcohol licences (Registrų centras LIS)**: 159,853 national rows; 3,359 Vilnius retail-alcohol licences. Address fields: none; catering flag fields: none. Licences with an end date: 187. Cannot be located.
- **Company register (JAR) and Sodra employer data**: registered offices and company-level activity codes, not premises; secondary only.
- **Licensing portal (licencijavimas.lt)** shows activity addresses, but its terms forbid copying without written consent; not used.

## 5. Retrospective source: City of Vilnius alcohol-licence register

`github.com/vilnius/licenses-and-permits`: the 2019 file (9,601 rows) keeps ended licences back to 1997 and is complete to 2019-02-18. The 2020 file (3,781 rows) lists active licences only. Sales-place addresses are given; holder names are dropped on ingest. No licence file is attached to the repository (see DECISIONS.md).

| Row outcome (café/restaurant scope) | Rows |
|---|---|
| eligible | 3664 |
| not a café/restaurant sales place | 5384 |
| not geocoded | 365 |
| seasonal licence | 184 |
| end before start | 3 |
| invalid start date | 1 |

- Eligible café/restaurant licences: **3,658**, located 90.9% (address point: 3550, register coordinates: 108); duplicate rows removed: 6.
- **New-premises events** (licence start at a building with no eligible licence started in the previous 3 years): 1,798; in 292 distinct 500 m squares; kinds {'cafe': 1354, 'restaurant': 444}.
- Agreement with the end-date rule (no eligible licence active at the building in the previous 365 days): 83.6% of licences. Recorded licence ends are rare in 2010-2013 and spike in 2014 (administrative clean-up), so the end-date rule misses new premises at buildings whose earlier licence had in fact ended. Primary = no eligible start at the building in the previous 3 years (end-date-free). Chosen after profiling because recorded end dates are unreliable in 2009-2014; both labels are evaluated.
- The 2020 active-only file: 3,781 rows, 3,372 already in the 2019 history, 400 new. Licences issued and cancelled between the two snapshots are missing, so it is not used for training.

| Year | Eligible licences started | New-premises events (primary) | New premises (end-date rule) | Licences ended |
|---|---|---|---|---|
| 1997 | 385 | 322 | 322 | 31 |
| 1998 | 223 | 100 | 100 | 140 |
| 1999 | 194 | 72 | 77 | 157 |
| 2000 | 205 | 72 | 67 | 212 |
| 2001 | 310 | 124 | 98 | 162 |
| 2002 | 202 | 71 | 63 | 101 |
| 2003 | 171 | 77 | 62 | 52 |
| 2004 | 188 | 77 | 50 | 57 |
| 2005 | 144 | 78 | 48 | 69 |
| 2006 | 128 | 64 | 36 | 51 |
| 2007 | 98 | 42 | 17 | 65 |
| 2008 | 129 | 62 | 19 | 119 |
| 2009 | 141 | 67 | 32 | 31 |
| 2010 | 150 | 76 | 35 | 7 |
| 2011 | 131 | 66 | 33 | 9 |
| 2012 | 123 | 56 | 24 | 2 |
| 2013 | 105 | 47 | 21 | 4 |
| 2014 | 109 | 55 | 27 | 243 |
| 2015 | 116 | 70 | 28 | 35 |
| 2016 | 138 | 69 | 36 | 54 |
| 2017 | 137 | 57 | 29 | 107 |
| 2018 | 118 | 68 | 38 | 63 |
| 2019 | 13 | 6 | 3 | 18 |

### Retrospective gate: **PASS**

| Criterion | Result | Evidence |
|---|---|---|
| operating_locations | PASS | Sales-place addresses; 90.9% located (address point or register coordinates). |
| complete_history_with_closures | PASS | The 2019 file keeps ended licences back to 1997 (1789 eligible licences with end dates); history is complete up to the 2019-02-18 snapshot. |
| interpretable_event_dates | PASS | START_DATE is the licence start; new-premises events exclude renewals/operator changes at the same building (3-year rule). Labelled as alcohol-licence registrations at café/restaurant premises, not openings. |
| five_years_with_prehistory | PASS | New-premises events per year 2005-2018 (prehistory from 1997): 2005: 78, 2006: 64, 2007: 42, 2008: 62, 2009: 67, 2010: 76, 2011: 66, 2012: 56, 2013: 47, 2014: 55, 2015: 70, 2016: 69, 2017: 57, 2018: 68. Sparse: about 0.3 events per 100 squares per month. |
| valid_dates_90pct | PASS | 100.0% valid start dates among café/restaurant licences. |
| untouched_12_month_test | PASS | Test window 2018-02-01 to 2019-01-31 lies entirely before the complete snapshot (2019-02-18). |
| current_forecast_possible | FAIL | No addressed licence data after 2020-11-25 (active-only) and no complete history after 2019-02-18, so any model can only be evaluated retrospectively; no current forecast can be issued. |

Use: Retrospective backtest only (test window 2018-02 to 2019-01); no forecast is published because the data end in 2019/2020. Results: `reports/model_evaluation.md`.

## 6. Consequence for the product

- No current forecast is produced; the website's Future view is disabled and explains why.
- A retrospective model experiment on the 2005–2019 licence history is reported in `reports/model_evaluation.md`.
- The historical view uses dated OpenStreetMap extracts (clearly labelled as *mapped*, not registered or opened venues).
- The official register is used descriptively only: geocoded counts of **active** premises at three dates (2017-07-21, 2018-05-07, 2026-12-02: 1036, 1132, 1699) as a cross-check of OpenStreetMap coverage.

## 7. What would unblock forecasting

1. The municipality's alcohol-licence register with premises addresses continued after 2019 (the 2019 export shows the data exist), or a VMVT extract of the full register history (including removed premises, removal dates and stable premises IDs), obtainable by formal data request.
2. Alcohol-licence records with activity addresses from Registrų centras (LIS) under a reuse licence.
3. Monthly archiving of the current list from now on (snapshot diffing gives true entries/exits prospectively; a 5-year history would be available around 2031).
