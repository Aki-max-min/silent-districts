"""Keep inferred name candidates separate from accepted geographic mappings."""

import pandas as pd
from rapidfuzz import fuzz, process

from .district_master import normalize, state_key


def suggest(state, name, groups, aliases, threshold):
    districts = groups.get(state_key(state, aliases), {})
    key = normalize(name)
    if key in districts and len(districts[key]) == 1:
        return "exact_name", districts[key][0], 100.0
    if key in districts:
        return "ambiguous", "|".join(districts[key]), 100.0
    ranked = process.extract(key, districts.keys(), scorer=fuzz.ratio, limit=3, score_cutoff=threshold)
    if not ranked:
        return "unmatched", "", None
    options = "|".join(code for label, _, _ in ranked for code in districts[label])
    return "ambiguous" if len(ranked) > 1 else "fuzzy_candidate", options, ranked[0][1]


def lookup(master, rules):
    groups = {}
    for row in master.itertuples():
        group = groups.setdefault(row.state_key, {})
        group.setdefault(row.district_key, []).append(row.district_id)
    aliases = {normalize(k): normalize(v) for k, v in rules.get("state_aliases", {}).items()}
    return groups, aliases, rules["fuzzy_review_minimum"]


def build_iips_crosswalk(iips, master, rules):
    args = lookup(master, rules)
    overrides = {(normalize(a["state"]), normalize(a["label"])): a for a in rules.get("iips_aliases", [])}
    records = []
    for row in iips.itertuples():
        method, candidates, score = suggest(row.state_raw, row.district_raw, *args)
        override = overrides.get((normalize(row.state_raw), normalize(row.district_raw)))
        target = candidates if method == "exact_name" else None
        evidence = "State-aware normalized match between published Census 2011 labels" if target else None
        if override:
            target, evidence, method = override["district_id"], override["evidence"], "documented_alias"
        if not row.numeric_verified or not row.labels_verified:
            target, method = None, "extraction_review"
        records.append(dict(iips_row_id=row.iips_row_id, state_raw=row.state_raw, district_raw=row.district_raw,
                            district_id=target, match_method=method, candidate_district_ids=candidates,
                            match_score=score, evidence=evidence, pdf_page=row.pdf_page))
    out = pd.DataFrame(records)
    accepted = out.district_id.dropna()
    if accepted.duplicated().any() or not accepted.isin(master.district_id).all():
        raise ValueError("IIPS linkage is not one-to-one on the Census master")
    return out


def build_police_crosswalk(units, master, rules):
    args = lookup(master, rules)
    overrides = {f"{a['year']}:{a['row']}": a for a in rules.get("police_overrides", [])}
    if len(overrides) != len(rules.get("police_overrides", [])) or not set(overrides) <= set(units.source_record_id):
        raise ValueError("Duplicate or unknown police review record")
    records = []
    for row in units.itertuples():
        method, candidates, score = suggest(row.state_raw, row.police_unit_raw, *args)
        override = overrides.get(row.source_record_id)
        target, evidence = None, None
        relationship = None
        status = "candidate_only" if row.police_unit_type == "district_like_unverified" else "special_review"
        if override:
            if (override["label"] != row.police_unit_raw or override["state"] != row.state_raw
                    or not override["evidence"].startswith("https://")
                    or override["relationship"] not in {"one_to_one", "many_to_one"}
                    or row.duplicate_label or row.count_flag != "numeric"):
                raise ValueError(f"Invalid reviewed police mapping at {row.source_record_id}")
            target, evidence = override["district_id"], override["evidence"]
            relationship, status = override["relationship"], "verified"
        records.append(dict(source_record_id=row.source_record_id, release_year=row.release_year,
                            state_raw=row.state_raw, police_unit_raw=row.police_unit_raw,
                            police_unit_type=row.police_unit_type, cruelty_case_count=row.cruelty_case_count,
                            match_method=method, candidate_district_ids=candidates, match_score=score,
                            district_id=target, status=status, relationship=relationship, evidence=evidence))
    return pd.DataFrame(records)
