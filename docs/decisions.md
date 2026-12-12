# Day 1 decisions

## Day 3 research status

Proceed with source diagnostics, geometry preparation and synthetic workflows while the comparative release is pending. Consider a geographically restricted or state-level redesign if territorial coverage remains inadequate. Any changed scope requires both researchers and the supervisor.

## Day 2 decisions for review

- Adopt Census 2011 as the provisional linkage key used in generated audits. Verify police equivalence separately by year and source row. Review provisional scope jointly before analysis.
- Preserve published confidence bounds as supplied and flag limits outside 0–100. Resolve the two cross-state IIPS label inconsistencies with source clarification before linking them.
- Hold Bihar's 2015 history for review. Its published state count differs from the district workbook. Preserve both values and review the analytical implications of retaining, limiting or excluding affected coverage.
- Treat annualised counts per 100,000 Census 2011 female residents as a sensitivity scale pending approval. Review period-specific exposure availability and select the main police window jointly.
- Keep study covariates used upstream in the published IPV estimate construction identifiable. Later-period NFHS-5 variables belong in the contextual table. Outcome selection, crosswalk inclusion thresholds, contrast construction and the Plan D fallback remain joint decisions.

| Decision | Status and evidence | Alternatives or approval |
| --- | --- | --- |
| Preserve raw inputs, hashes and audit files locally | Implemented. The Git exclusion rules protect raw data and private reports. | Review dataset-level redistribution terms before any release. |
| Use NFHS-5 domestic violence evidence at state and national level | Verified sampling domain. The separate district module covers selected demographic and health indicators. | A district NFHS-5 model needs approved data, a justified design and validation. [IIPS survey design](https://www.nfhsiips.in/nfhsuser/nfhs5.php) |
| Advance Plan B as a feasibility candidate | IIPS published numerical 2015–2016 estimates with intervals and NCRB offers historical district workbooks. [IIPS tables](https://www.iipsindia.ac.in/node/8398) | Both researchers and the supervisor must approve the outcome, geography and period. Plan D is the fallback if validity gates fail. |
| Investigate IPC Section 498A registered cases | The cruelty field was located in original NCRB workbooks. The legal case and survey act universes overlap imperfectly. [NCRB 2016 workbooks](https://www.ncrb.mha.gov.in/crime-in-india-additional-table?category=District+Wise+Reports&year=2016) | Approve legal category and sensitivity strategy before analysis. |
| Use 2011 Census geography as a candidate anchor | The IIPS small-area estimates use 2011 Census districts. | Historic police jurisdiction crosswalk and district denominator vintage must pass review. Assess state-level redesign if coverage is insufficient. [Srivastava et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC10522783/) |
| Recommend dropping the child-crime pilot | The adult/domestic survey module has no verified comparable child district measure, and recall and registration populations differ. | Both researchers and the supervisor confirm scope. |
| Define a discordance outcome | Pending. Scale, population exposure and uncertainty need joint agreement. | A reporting probability would require data linking comparable events and registrations or independently justified identification assumptions. |
