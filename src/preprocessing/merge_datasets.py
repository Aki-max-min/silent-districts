"""Integrate source evidence while preserving explicit unmatched observations."""

import pandas as pd

from src.features.population_exposure import registration_rate


def integrate(master, iips, iips_links, verified, boundaries, years, windows, scale):
    labels = iips_links.dropna(subset=["district_id"])[["district_id", "iips_row_id", "match_method"]]
    survey = labels.merge(iips, on="iips_row_id", validate="one_to_one").rename(
        columns={"state_raw": "iips_state_raw", "district_raw": "iips_district_raw"})
    district_audit = master.merge(survey, on="district_id", how="left", validate="one_to_one")
    district_audit["boundary_available"] = district_audit.district_id.isin(boundaries.district_id)
    district_audit["survey_available"] = district_audit.iips_row_id.notna()
    counts = verified.groupby(["district_id", "release_year"], as_index=False).agg(
        police_case_count=("cruelty_case_count", "sum"), verified_police_units=("source_record_id", "size"))
    panel = district_audit.merge(pd.DataFrame({"release_year": years}), how="cross").merge(
        counts, how="left", on=["district_id", "release_year"], validate="one_to_one")
    panel["police_case_count"] = panel.police_case_count.astype("Int64")
    panel["verified_police_units"] = panel.verified_police_units.astype("Int64")
    panel["police_coverage_status"] = panel.police_case_count.notna().map(
        {True: "verified", False: "no_verified_reporting_coverage"})
    panel["registration_rate_per_100k_2011_females_sensitivity"] = registration_rate(
        panel.police_case_count, panel.female_population_2011, 1, scale)
    candidate_windows = []
    for window in windows:
        window_rows = panel[panel.release_year.isin(window)]
        summary = window_rows.groupby("district_id", as_index=False).agg(
            years_with_verified_police=("police_case_count", "count"),
            cases_in_observed_years=("police_case_count", lambda x: x.sum(min_count=1)))
        summary["window"] = "-".join(map(str, window))
        summary["years_required"] = len(window)
        summary["complete_police_coverage"] = summary.years_with_verified_police.eq(len(window))
        summary["police_case_count"] = summary.cases_in_observed_years.where(summary.complete_police_coverage)
        summary["average_annual_police_cases"] = summary.police_case_count / len(window)
        summary = district_audit.merge(summary, on="district_id", validate="one_to_one")
        summary["candidate_eligible"] = summary.survey_available & summary.complete_police_coverage
        summary["annualised_registration_rate_per_100k_2011_females_sensitivity"] = registration_rate(
            summary.police_case_count, summary.female_population_2011, len(window), scale)
        summary["approval_status"] = "provisional_pending_joint_review"
        candidate_windows.append(summary)
    return panel, district_audit, pd.concat(candidate_windows, ignore_index=True)
