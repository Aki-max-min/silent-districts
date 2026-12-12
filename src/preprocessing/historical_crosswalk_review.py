"""Review source-row jurisdiction evidence and preserve the Day 2 crosswalk."""

from collections import defaultdict
from datetime import date
from urllib.parse import urlsplit

import pandas as pd

from .validate_crosswalk import accepted_police, police_coverage


def apply_review(baseline, master, rules):
    if baseline.source_record_id.duplicated().any():
        raise ValueError("Duplicate source record")
    by_id = baseline.set_index("source_record_id", drop=False)
    updated = by_id.copy()
    reviewed = set()
    changes = []
    evidence_rows = []
    accepted_groups = defaultdict(list)
    for record in rules:
        source_id = record["source_record_id"]
        if source_id in reviewed or source_id not in by_id.index:
            raise ValueError(f"Duplicate or unknown review record {source_id}")
        reviewed.add(source_id)
        original = by_id.loc[source_id]
        if (record["state_raw"], record["police_unit_raw"]) != (original.state_raw, original.police_unit_raw):
            raise ValueError(f"Workbook label changed for {source_id}")
        evidence_rows.append(dict(record, release_year=int(original.release_year)))
        if record["reviewer_status"] != "evidence_verified":
            if original.status == "verified":
                raise ValueError("Existing verified decisions require an explicit superseding review")
            continue
        url = urlsplit(record["evidence_url"])
        year = int(original.release_year)
        if (original.status == "verified" or record["relationship"] not in {"one_to_one", "many_to_one"}
                or record["geographic_coverage"] != "complete" or url.scheme != "https" or not url.hostname
                or any(not record.get(key) for key in ("title", "locator", "summary", "reason"))
                or date.fromisoformat(record["effective_from"]) > date(year, 1, 1)
                or date.fromisoformat(record["effective_to"]) < date(year, 12, 31)
                or pd.isna(original.cruelty_case_count)):
            raise ValueError(f"Inadequate jurisdiction evidence for {source_id}")
        district = record["district_id"]
        updated.loc[source_id, ["district_id", "status", "relationship", "evidence"]] = [
            district, "verified", record["relationship"], record["evidence_url"]]
        accepted_groups[(year, district)].append(record)
        changes.append(dict(source_record_id=source_id, old_status=original.status, new_status="verified",
                            district_id=district, cases=int(original.cruelty_case_count), evidence_url=record["evidence_url"]))
    for records in accepted_groups.values():
        if any(r["relationship"] == "many_to_one" for r in records):
            groups = {r.get("nonoverlap_evidence") for r in records}
            if len(records) < 2 or len(groups) != 1 or not next(iter(groups)):
                raise ValueError("Many-to-one evidence must establish complete, non-overlapping coverage")
    updated = updated.reset_index(drop=True)
    accepted_police(updated, master)
    columns = ["source_record_id", "old_status", "new_status", "district_id", "cases", "evidence_url"]
    return updated, pd.DataFrame(evidence_rows), pd.DataFrame(changes, columns=columns)


def review_queue(crosswalk, priority_year):
    held = crosswalk.loc[crosswalk.status.ne("verified")].copy()
    held["priority_year"] = held.release_year.eq(priority_year)
    held["exact_candidate"] = held.match_method.eq("exact_name")
    held = held.sort_values(["priority_year", "cruelty_case_count", "exact_candidate", "source_record_id"],
                            ascending=[False, False, False, True])
    held.insert(0, "review_priority", range(1, len(held) + 1))
    return held


def audit_conservation(crosswalk, panel):
    coverage = police_coverage(crosswalk, ["release_year"])
    held = crosswalk.loc[crosswalk.status.ne("verified")].groupby("release_year").cruelty_case_count.sum()
    linked = panel.groupby("release_year").police_case_count.sum()
    coverage["independent_held_sum"] = coverage.release_year.map(held).fillna(0)
    coverage["panel_cases"] = coverage.release_year.map(linked).fillna(0)
    coverage["unaccounted_cases"] = coverage.source_cases - coverage.independent_held_sum - coverage.panel_cases
    if not coverage.unaccounted_cases.eq(0).all() or not coverage.verified_cases.eq(coverage.panel_cases).all():
        raise ValueError("Historical case-count conservation failed")
    return coverage
