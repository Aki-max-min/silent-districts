# Day 2 data dictionary

| Field or family | Definition and units |
| --- | --- |
| `district_id`, `state_code_2011`, `district_code_2011` | Census 2011 codes as strings with leading zeros |
| `iips_row_id`, `pdf_page`, `pdf_top` | Stable extraction row and source coordinates |
| `{physical,emotional,sexual}_{estimate,lower,upper}_pct` | Separate NFHS-4 modeled percentages and published 95% confidence limits for prior-12-month IPV |
| `*_interval_outside_pct_range` | Source bound falls outside 0–100. It is preserved for audit |
| `source_record_id`, `source_excel_row`, `source_excel_column` | NCRB registration year and validated workbook cell coordinates |
| `state_raw`, `police_unit_raw`, `raw_count`, `count_flag` | Original source identity, source token and qualification |
| `female_population_2011` | Census 2011, female residents of all ages |
| `female_literacy_age7plus_pct` | Female literate age 7+ divided by female residents age 7+ |
| `female_workers_all_ages_pct` | Female main and marginal workers as percent of all female Census residents |
| `urbanisation_pct`, `mean_household_size` | Urban persons per 100 residents and persons per household |
| `population_density_persons_km2` | Census persons per A-01 square kilometre |
| `police_case_count` | IPC 498A registered cases with candidate geographic coverage, null for unverified coverage |
| `*_per_100k_2011_females_sensitivity` | Registered cases per 100,000 female Census 2011 residents, annualised in multi-year windows |
| `candidate_eligible` | The row has a survey link and every required police year is verified |
| `boundary_available` | An unambiguous, valid DataMeet feature links by Census state/district code |

CSV nulls are blank and Parquet nulls use nullable types. `run_manifest.json` lists exact columns and dimensions for every generated table.

Day 3 spatial edges use string-valued `source` and `target` Census IDs, `scheme` and a geodesic `distance_km` only for k-nearest-neighbour edges. The evidence register identifies the source record, named police unit, proposed Census target, relationship, evidence locators and date coverage.
