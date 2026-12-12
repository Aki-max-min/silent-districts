# Upstream feature overlap and temporal leakage

| Field | Relationship to the published IPV estimator |
| --- | --- |
| Census urbanisation and mean household size | Known upstream constructs. |
| Female literacy aged seven and above, and female worker share for all ages | Potential proxies for known upstream constructs with distinct eligibility definitions. |
| Census SC/ST person counts | Potential proxies for the upstream household-level shares. |
| Population density, all-age female and total counts | Not identified as direct upstream covariates. Exposure or proxy review is needed. |
| NFHS-5 contextual variables | Later time period. Excluded from the historical feature set. |
| Survey endpoints, police counts that define the target, or future registrations | Target-related information. Excluded from predictions. |
| District and state IDs, geography fields, and coverage flags | Linkage, grouping or selection audit fields. Excluded from predictors by default. |

Compare any future model specification with a version that excludes overlapping constructs. Prediction or feature importance for a modeled target does not establish independent validation. [Published appendix, PDF pp. 4–5](https://ars.els-cdn.com/content/image/1-s2.0-S2214109X23003777-mmc1.pdf)
