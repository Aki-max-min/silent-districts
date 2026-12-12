"""Ensure accepted geography links preserve the original case universe."""

import pandas as pd


def accepted_police(crosswalk, master):
    if crosswalk.source_record_id.duplicated().any():
        raise ValueError("A police record cannot be allocated more than once")
    accepted = crosswalk.loc[crosswalk.status.eq("verified")].copy()
    if (not accepted.district_id.isin(master.district_id).all()
            or accepted.cruelty_case_count.isna().any()
            or accepted.evidence.isna().any()):
        raise ValueError("Accepted police linkage has an invalid key, evidence or count")
    multi = accepted.duplicated(["release_year", "district_id"], keep=False)
    if not accepted.loc[multi, "relationship"].eq("many_to_one").all():
        raise ValueError("A many-to-one mapping needs reviewed non-overlap and full coverage")
    return accepted


def police_coverage(crosswalk, keys):
    source = crosswalk.copy()
    source["linked_case_count"] = source.cruelty_case_count.where(source.status.eq("verified"), 0)
    source["linked_row"] = source.status.eq("verified")
    group = source.groupby(keys, dropna=False)
    totals = group.agg(source_rows=("source_record_id", "size"), verified_rows=("linked_row", "sum"),
                       source_cases=("cruelty_case_count", lambda x: x.sum(min_count=1)),
                       verified_cases=("linked_case_count", lambda x: x.sum(min_count=1)),
                       districts_with_verified_rows=("district_id", "nunique"))
    totals["held_rows"] = totals.source_rows - totals.verified_rows
    totals["held_cases"] = totals.source_cases - totals.verified_cases
    totals["case_coverage_pct"] = 100 * totals.verified_cases / totals.source_cases.where(totals.source_cases.gt(0))
    totals["unit_coverage_pct"] = 100 * totals.verified_rows / totals.source_rows
    return totals.reset_index()


def conservation(crosswalk, coverage, panel):
    source = crosswalk.assign(held=crosswalk.status.ne("verified"))
    held_cases = source.loc[source.held].groupby("release_year").cruelty_case_count.sum()
    panel_cases = panel.groupby("release_year").police_case_count.sum()
    out = coverage[["release_year", "source_cases", "verified_cases"]].copy()
    out["held_cases"] = out.release_year.map(held_cases).fillna(0)
    out["panel_cases"] = out.release_year.map(panel_cases).fillna(0)
    out["unaccounted_cases"] = out.source_cases - out.held_cases - out.panel_cases
    out["passed"] = out.unaccounted_cases.eq(0) & out.panel_cases.eq(out.verified_cases)
    return out
