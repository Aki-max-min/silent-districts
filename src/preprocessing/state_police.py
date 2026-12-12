"""Official state-source registered cases with parallel district reconciliation."""

import pandas as pd

from .reconcile_ncrb import published_state_totals
from .state_geography import attach_state

CRIME = "Cruelty by Husband or His Relatives (IPC Section 498A)"
TOTALS = {2014: 122877, 2015: 113403, 2016: 110378}


def assert_national_counts(counts, totals):
    if counts.duplicated(["state_id", "release_year"]).any():
        raise ValueError("Duplicate official state/year row")
    if not counts.registered_cases.notna().all() or not counts.registered_cases.ge(0).all():
        raise ValueError("Missing or invalid official registration count")
    result = counts.groupby("release_year").registered_cases.sum().to_dict()
    if result != totals:
        raise ValueError(f"Official state cases do not conserve published totals: {result}")


def state_counts(xls, pdf, master, district_reconciliation):
    tab = published_state_totals(xls, pdf).rename(columns={"published_state_label": "state_name_raw",
                                                          "published_state_count": "registered_cases",
                                                          "published_source": "source_file"})
    tab = attach_state(tab, master, "state_name_raw")
    assert_national_counts(tab, TOTALS)
    tab["source_table"] = tab.release_year.map({2014: "2014 worksheet, column F", 2015: "2015 worksheet, column F",
                                                 2016: "3A.2 cruelty cases registered"})
    tab["source_page"] = tab.release_year.map({2016: 2}).astype("Int64")
    tab["crime_category"] = CRIME
    tab["source_verified"] = True
    district = district_reconciliation.loc[district_reconciliation.release_year.isin(TOTALS),
                                          ["release_year", "state_raw", "printed_subtotal"]]
    district = attach_state(district, master, "state_raw")
    tab = tab.merge(district[["state_id", "release_year", "printed_subtotal"]],
                    on=["state_id", "release_year"], validate="one_to_one", how="left")
    tab["official_minus_district_cases"] = tab.registered_cases - tab.printed_subtotal
    tab["reconciliation_status"] = tab.official_minus_district_cases.map(
        lambda gap: "agreement" if gap == 0 else "state_series_differs_from_district")
    tab["notes"] = tab.reconciliation_status.map({
        "agreement": "State series agrees with district-workbook aggregate.",
        "state_series_differs_from_district": "Retain both source values; no adjustment to district records."})
    return tab.sort_values(["release_year", "state_id"], ignore_index=True)
