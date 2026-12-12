# Proposed analytical schema

Day 3 adds a local reviewed evidence overlay and retains Day 2 as the immutable baseline. Updated candidate audit panels remain private, and are generated only if reviewed links change. The scientific gate JSON records engineering, scientific, approval, release and recommended-path statuses.

Day 2 writes an audit panel at district × police year and a candidate table at district × police window. The audit universe is the Census master. `district_id` is `SS-DDD` using Census 2011 codes. `candidate_eligible` indicates provisional survey linkage and complete police coverage within the window. Missing police coverage yields a null count and rate. A genuine source zero persists. The nine published survey fields use percent, with separate flags for endpoint values outside the percentage scale. Hold those endpoints for outcome-specific treatment approved by the research team. See [the data dictionary](data_dictionary.md).

One row represents an approved administrative geography, survey outcome and reference period, and police case category and window. Preserve source IDs, jurisdiction vintage and linkage evidence in companion crosswalk records. Required fields apply to rows included in the eventual analysis. Use explicit nulls and flags for unavailable items, and retain exclusions in the audit trail.

| Field | Definition | Type and unit | Candidate source and current availability | Requirement, validation and limitation |
| --- | --- | --- | --- | --- |
| district_id | Stable identifier in named geographic namespace | string | Census 2011 code exists, target pending | Required. Preserve leading zeros, record namespace, unique within geography vintage |
| district_name | District display label | string | IIPS/Census labels present | Required. Keep raw labels and aliases in crosswalk |
| state_name | State/UT of chosen geography | string | IIPS/Census labels present | Required. Use vintage-specific label and state code |
| geography_reference_year | Year of target geography | int, year | 2011 is candidate | Required. Verify against all included source vintages |
| survey_source | Study, round and estimate method | string | NFHS-4 IIPS estimate table available | Required. Record citation and small-area model provenance |
| survey_outcome | Physical, emotional or sexual IPV | category | IIPS measures available | Required. Specify one outcome per row, preserve overlap between forms |
| survey_reference_period | Fieldwork window and recall interval | string | NFHS-4 2015–2016, preceding 12 months | Required. Keep interview-relative and calendar dates distinct |
| survey_prevalence | Estimated share of eligible survey population | float, % | IIPS estimate table available | Required, 0–100. Model-based estimate |
| survey_lower_ci | Published confidence interval lower endpoint | float, % | IIPS table available | Required for interval-based analysis. At or below the estimate. Preserve and flag any endpoint below zero |
| survey_upper_ci | Published confidence interval upper endpoint | float, % | IIPS table available | Required for interval-based analysis. At or above the estimate. Preserve and flag any endpoint above 100 |
| survey_interval_type | Confidence level and construction | string | Published 95% confidence intervals | Required with bounds. Carry model provenance and rounding |
| survey_eligible_population | Survey denominator definition | string | Ever-married women aged 15–49 for IIPS NFHS-4 estimates | Required. Keep distinct from police exposure |
| police_case_count | Cases registered under selected head | int, cases | NCRB workbook cruelty field verified | Required, whole and nonnegative. Confirm subtotals, reporting jurisdiction and actual year |
| police_crime_category | Coding and legal heading | string | IPC Section 498A candidate | Required. Preserve category as published and note years |
| police_reference_period | Count period and effective reporting dates | string | Annual official workbooks | Required. Flag carry-forward, missing returns and overlaps |
| female_population_exposure | Female population aligned to police numerator | float, people or person-years | Census 2011 counts verified. District period-specific population unresolved | Required for rates. Positive, geography-aligned, record date, age universe and method |
| police_registration_rate | Case count divided by eligible exposure at chosen scale | float, cases per 100,000 females or female person-years | Derived, pending | Required for a rate-based design. Exact exposure unit and scaling documented |
| discordance_index | Jointly agreed survey–police contrast on compatible scales | float, unit pending | Proposed only | Required for downstream discordance analysis. Validate direction and sensitivity |
| female_literacy | Literate share in specified age group | float, % | Census PCA F_LIT, TOT_F and F_06 available. NFHS-5 transcription also includes literacy | Optional, 0–100. Census literacy age 7+ and NFHS women’s denominator differ |
| female_education | Women with at least 10 years of schooling | float, % | NFHS-5 district transcription, later period | Optional, 0–100. Source vintage and survey denominator required |
| urbanisation | Share of people living in urban areas | float, % | Census PCA total and urban rows available | Optional, 0–100. Use consistent 2011 geography and denominator |
| mobile_access | Women with a mobile phone they themselves use | float, % | State factsheets verified. Direct district coverage unverified, absent from both local district transcriptions | Optional, 0–100. Postdates NFHS-4 |
| internet_access | Women who ever used the internet | float, % | State factsheets verified. Direct district coverage unverified, absent from both local district transcriptions | Optional, 0–100. Confirm exact geography and suppression |
| financial_inclusion | Women with a bank or savings account they themselves use | float, % | State factsheets verified. IIPS publishes a separate district small-area ownership series, which uses a distinct definition | Optional, 0–100. Confirm definition and uncertainty before adopting a model-based field |
| early_marriage | Women aged 20–24 married before 18 | float, % | NFHS-5 district transcription present, later period | Optional, 0–100. Subgroup age and fieldwork year required |
| household_wealth | District household wealth measure with explicit reference distribution | float, unit pending | NFHS wealth index exists, comparable aggregate pending | Optional. Specify quintile and weighting before inclusion |
| female_workforce_participation | Census female worker share | float, % | 2011 PCA female worker counts exist | Optional, 0–100. Census work definition and age denominator required |
| population_density | Population divided by district area | float, persons/km² | Census A-01 2011 available | Optional, nonnegative. Check rural/urban split and area flags |
| police_accessibility | Defined access measure | float, unit pending | Compatible district panel unverified | Optional. Leave null absent measured travel or access data |
| women_police_stations | Stations designated for serving women | int, stations | Compatible district-year inventory unverified | Optional, nonnegative, record organizational jurisdiction and date |
| district_match_status | Linkage decision and validity class | category | Proposed | Required. Exact verified, reviewed aggregate, ambiguous, excluded, or unmatched |
| data_quality_flags | Period, coverage, geography, suppression and missingness issues | list of strings | Source notes present, row flags pending | Required. Use documented enumerations and preserve evidence |

Person 2 can plan uncertainty propagation around published 95% confidence bounds and define the contrast only after the selected police window, rate denominator and jurisdiction eligibility have been approved. Census predictors used in the published small-area model require sensitivity review before reuse as predictors of discordance.
