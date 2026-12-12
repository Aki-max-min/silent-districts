"""Build feasibility-only matrices from a canonical historical state universe."""

import numpy as np
import pandas as pd

from .state_exposure import registration_rates
from .state_survey import INDICATORS


def build_candidates(master, lifetime, past_year, police, exposures):
    blocks = []
    for recall, source in (("ever", lifetime), ("past_12_months", past_year)):
        axes = pd.DataFrame({"survey_indicator": list(INDICATORS)})
        keys = ["state_id", "survey_indicator"]
        cols = keys + ["estimate_pct", "population_universe", "uncertainty_available"]
        survey = master.merge(axes, how="cross").merge(source[cols], on=keys, how="left", validate="one_to_one")
        survey = survey.rename(columns={"estimate_pct": "survey_estimate_pct",
                                        "population_universe": "survey_population_universe",
                                        "uncertainty_available": "survey_uncertainty_available"})
        survey["survey_recall_period"] = recall
        if "lifetime_source_review" in source:
            survey = survey.merge(source[keys + ["lifetime_source_review"]], on=keys, how="left", validate="one_to_one")
        else:
            survey["lifetime_source_review"] = False
        blocks.append(survey)
    results = pd.concat(blocks, ignore_index=True)
    police = police.rename(columns={"release_year": "police_reference_year",
                                    "reconciliation_status": "source_reconciliation_status"})
    results = results.merge(pd.DataFrame({"police_reference_year": sorted(police.police_reference_year.unique())}),
                            how="cross").merge(
        police[["state_id", "police_reference_year", "registered_cases", "source_reconciliation_status"]],
        on=["state_id", "police_reference_year"], validate="many_to_one", how="left")
    exposure_keys = ["state_id", "police_reference_year", "denominator_scenario"]
    scenarios = exposures[["police_reference_year", "denominator_scenario"]].drop_duplicates()
    results = results.merge(scenarios, on="police_reference_year", validate="many_to_many").merge(
        exposures[exposure_keys + ["female_population_exposure", "denominator_vintage"]],
        on=exposure_keys, validate="many_to_one", how="left")
    results["registration_rate_per_100k"] = registration_rates(results.registered_cases,
                                                               results.female_population_exposure)
    results["geographic_compatibility"] = "tabular_2016_name_match"
    results.loc[results.geometry_status.ne("2011_state_dissolve_candidate"),
                "geographic_compatibility"] = "tabular_match_geometry_held"
    results["candidate_eligible"] = False
    results["exclusion_reason"] = np.select(
        [results.survey_estimate_pct.isna(), results.female_population_exposure.isna(),
         results.source_reconciliation_status.eq("state_series_differs_from_district"),
         results.lifetime_source_review.eq(True),
         results.survey_recall_period.eq("ever")],
        ["survey_indicator_unavailable", "exposure_unavailable_for_frame",
         "registration_source_discrepancy_review", "state_vs_national_lifetime_companion_review",
         "lifetime_vs_annual_requires_scope_approval"],
        default="joint_approval_pending")
    results["scientific_approval_status"] = "pending"
    return results.sort_values(["survey_recall_period", "state_id", "survey_indicator", "police_reference_year",
                                "denominator_scenario"], ignore_index=True)
