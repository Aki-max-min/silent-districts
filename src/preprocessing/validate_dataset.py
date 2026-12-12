"""Validate the candidate dataset and report unresolved scientific checks."""

import pandas as pd


def validate_dataset(master, iips, panel, candidates, conservation, years):
    unlinked = panel.police_coverage_status.ne("verified")
    checks = [
        ("Census district key unique", "error", master.district_id.is_unique),
        ("Both PDF engines agree", "error", (iips.numeric_verified & iips.labels_verified).all()),
        ("Panel one row per district and year", "error",
         len(panel) == len(master) * len(years) and not panel.duplicated(["district_id", "release_year"]).any()),
        ("Source case count conserved", "error", conservation.passed.all()),
        ("Unverified police counts stay null", "error", panel.loc[unlinked, "police_case_count"].isna().all()),
        ("Unlinked window counts stay null", "error",
         candidates.loc[~candidates.complete_police_coverage, "police_case_count"].isna().all()),
        ("Complete comparative coverage for all districts", "blocker", candidates.candidate_eligible.all()),
        ("Jointly approved historical exposure and comparison method", "blocker", False),
    ]
    return pd.DataFrame(checks, columns=["check", "severity", "passed"])
