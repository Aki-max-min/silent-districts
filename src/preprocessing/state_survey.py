"""Published NFHS-4 state point estimates; keep other recall domains separate."""

import re

import pandas as pd
import pdfplumber
import pypdfium2

from .state_geography import attach_state

POPULATION = "Ever-married women age 15–49 interviewed for the domestic violence module"
INDICATORS = {
    "emotional": "At least one specified emotional act by current or most recent husband",
    "physical": "At least one specified physical act by current or most recent husband",
    "sexual": "At least one specified sexual act by current or most recent husband",
    "physical_or_sexual": "At least one specified physical or sexual act by current or most recent husband",
    "emotional_physical_or_sexual": "At least one specified emotional, physical or sexual act by current or most recent husband",
}
NUMBER = r"(?:\d{1,3}\.\d+)"
STATE_LINE = re.compile(rf"^(.+?)\s+({NUMBER}(?:\s+{NUMBER}){{4}})\s*$")
STATE_REPORTS = {
    "AP": "Andhra Pradesh", "AR": "Arunachal Pradesh", "AS": "Assam", "BR": "Bihar",
    "CT": "Chhattisgarh", "GO": "Goa", "GJ": "Gujarat", "HR": "Haryana", "HP": "Himachal Pradesh",
    "JK": "Jammu & Kashmir", "JH": "Jharkhand", "KA": "Karnataka", "KL": "Kerala",
    "MP": "Madhya Pradesh", "MH": "Maharashtra", "MN": "Manipur", "ML": "Meghalaya", "MZ": "Mizoram",
    "NL": "Nagaland", "OR": "Odisha", "PB": "Punjab", "RJ": "Rajasthan", "SK": "Sikkim",
    "TN": "Tamil Nadu", "TG": "Telangana", "TR": "Tripura", "UP": "Uttar Pradesh",
    "UK": "Uttarakhand", "WB": "West Bengal",
}
STATE_REPORT_ROWS = {
    "emotional": "emotional violence", "physical": "physical violence", "sexual": "sexual violence",
    "physical_or_sexual": "physical and/or sexual violence",
    "emotional_physical_or_sexual": "physical and/or sexual and/or emotional violence",
}


def lifetime_table(text):
    if "Table 16.13" not in text or "ever experienced" not in text:
        raise ValueError("Unexpected published survey table header")
    rows = {}
    for line in text.splitlines():
        match = STATE_LINE.fullmatch(line.strip())
        if not match:
            continue
        raw = " ".join(match[1].split())
        if raw in rows:
            raise ValueError(f"Duplicate survey row {raw}")
        estimates = tuple(float(x) for x in match[2].split())
        if not all(0 <= x <= 100 for x in estimates):
            raise ValueError(f"Invalid percentage for {raw}")
        rows[raw] = estimates
    return rows


def extract_lifetime(path, master):
    with pdfplumber.open(path) as doc:
        primary = lifetime_table(doc.pages[622].extract_text())
    with pypdfium2.PdfDocument(path) as doc:
        page = doc[622]
        text = page.get_textpage()
        try:
            independent = lifetime_table(text.get_text_range())
        finally:
            text.close()
            page.close()
    if primary != independent or len(primary) != len(master) + 1 or "India" not in primary:
        raise ValueError("Table 16.13 extraction mismatch")
    primary.pop("India")
    records = [
        dict(state_name_raw=name, survey_indicator=key, indicator_definition=definition, recall_period="ever",
             population_universe=POPULATION, estimate_pct=value, lower_bound_pct=None, upper_bound_pct=None,
             standard_error=None, unweighted_sample_size=None, survey_reference_period="2015–2016",
             source_file=path.name, source_table="16.13", source_page=623, extraction_verified=True,
             uncertainty_available=False, eligibility_status="descriptive_candidate_only",
             notes="The published table has point estimates. No design variance or sample size is supplied in this table.")
        for name, values in primary.items()
        for (key, definition), value in zip(INDICATORS.items(), values, strict=True)
    ]
    survey = attach_state(pd.DataFrame(records), master, "state_name_raw")
    if survey.duplicated(["state_id", "survey_indicator"]).any():
        raise ValueError("Canonical survey state/indicator not unique")
    return survey.sort_values(["state_id", "survey_indicator"], ignore_index=True)


def classify_past_year(items):
    """Synthetic preflight for an authorized recode, using reviewed item labels as input."""
    valid = items.isin([0, 1, 2, 3])
    yes = items.isin([1, 2]).any(axis=1)
    result = yes.astype("boolean")
    result.loc[~yes & ~valid.all(axis=1)] = pd.NA
    return result


def state_past_year_table(text):
    flat = " ".join(text.split())
    flat = re.sub(r"\bA ny form of\b", "Any form of", flat)
    flat = re.sub(r"and/or(?=sexual|emotional)", "and/or ", flat)
    flat = re.sub(r"\bN umber of\b", "Number of", flat)
    table = re.search(r"Table\s+([\d.]+)\s+Forms of spousal violence", flat, flags=re.I)
    lower = flat.lower()
    if not table or not all(label in lower for label in ("past 12 months", "often", "sometimes", "most recent husband")):
        raise ValueError("State table does not establish recall and husband reference")
    estimates = {}
    for key, label in STATE_REPORT_ROWS.items():
        match = re.search(rf"Any form of {re.escape(label)}\s+({NUMBER})\s+({NUMBER})\s+({NUMBER})\s+({NUMBER})", flat)
        if not match:
            raise ValueError(f"Missing past-year indicator {key}")
        ever, often, sometimes, combined = map(float, match.groups())
        if not 0 <= combined <= ever <= 100 or abs(often + sometimes - combined) > 0.151:
            raise ValueError(f"Invalid past-year estimate for {key}")
        estimates[key] = (ever, combined)
    denominators = re.search(r"Number of ever-married women\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)", flat)
    return table[1], estimates, int(denominators[4].replace(",", "")) if denominators else None


def extract_state_reports(directory, master, lifetime):
    records, diagnostics = [], []
    for code, name in STATE_REPORTS.items():
        path = directory / f"FR338.{code}.pdf"
        if not path.is_file():
            diagnostics.append(dict(state_name_raw=name, source_file=path.name, status="report_unavailable"))
            continue
        try:
            with pypdfium2.PdfDocument(path) as doc:
                for index in reversed(range(len(doc))):
                    page = doc[index]
                    textpage = page.get_textpage()
                    text = textpage.get_text_range()
                    textpage.close()
                    page.close()
                    if (re.search(r"Table\s+[\d.]+\s+Forms of spousal violence", text, re.I)
                            and re.search(r"Any form of physical violence\s+\d", text, re.I)):
                        parsed = state_past_year_table(text)
                        break
                else:
                    raise ValueError("No table of forms of spousal violence")
            with pdfplumber.open(path) as doc:
                check = state_past_year_table(doc.pages[index].extract_text())
            if parsed[:2] != check[:2] or (parsed[2] is not None and check[2] is not None and parsed[2] != check[2]):
                raise ValueError("Independent PDF extracts disagree")
        except ValueError as error:
            diagnostics.append(dict(state_name_raw=name, source_file=path.name, status="table_held", notes=str(error)))
            continue
        table, estimates, published_n = parsed
        count_verified = published_n is not None and published_n == check[2]
        diagnostics.append(dict(state_name_raw=name, source_file=path.name, status="verified_point_estimates",
                                source_page=index + 1, source_table=table, published_denominator_crosscheck=count_verified))
        for key, (ever, past) in estimates.items():
            records.append(dict(state_name_raw=name, survey_indicator=key, indicator_definition=INDICATORS[key],
                                recall_period="past_12_months", population_universe=POPULATION, estimate_pct=past,
                                state_report_lifetime_pct=ever, lower_bound_pct=None, upper_bound_pct=None,
                                standard_error=None, unweighted_sample_size=None,
                                published_table_denominator=published_n if count_verified else None,
                                survey_reference_period="2015–2016", source_file=path.name, source_table=table,
                                source_page=index+1, extraction_verified=True, uncertainty_available=False,
                                eligibility_status="candidate_pending_joint_approval",
                                notes="Published often or sometimes column; denominator labelled as table total, not certified unweighted."))
    if not records:
        return lifetime.iloc[:0].copy(), pd.DataFrame(diagnostics)
    extracted = attach_state(pd.DataFrame(records), master, "state_name_raw")
    national = lifetime[["state_id", "survey_indicator", "estimate_pct"]].rename(columns={"estimate_pct": "national_report_lifetime_pct"})
    extracted = extracted.merge(national, on=["state_id", "survey_indicator"], validate="one_to_one")
    extracted["lifetime_check_difference_pp"] = (extracted.state_report_lifetime_pct - extracted.national_report_lifetime_pct).round(1)
    extracted["lifetime_source_review"] = extracted.lifetime_check_difference_pp.abs().gt(.1)
    return extracted.sort_values(["state_id", "survey_indicator"], ignore_index=True), pd.DataFrame(diagnostics)
