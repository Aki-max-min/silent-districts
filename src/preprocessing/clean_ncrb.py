"""Read workbook rows with explicit source coordinates and row roles."""

import re
from numbers import Real

import pandas as pd
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter


STATE = re.compile(r"^(?:state|u\.?t\.?)\s*:\s*(.+)", re.I)


def classify_count(value):
    if value is None or not str(value).strip():
        return None, "missing"
    token = str(value).strip()
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+|\d+", token):
        return int(token.replace(",", "")), "numeric"
    if isinstance(value, Real) and not isinstance(value, bool) and value >= 0 and value == int(value):
        return int(value), "numeric"
    if token.lower() in {"na", "n/a", "not applicable", "-"}:
        return None, "source_na"
    if token in {"*", "**", "#"}:
        return None, "source_flag"
    return None, "invalid_count"


def unit_type(label, state):
    if re.search(r"railway|\bgrp\b|\brly\b", label, re.I):
        return "railway"
    if re.search(r"commissioner|cyberabad|\burban\b|\bcity\b|\bcomm\.?$", label, re.I):
        return "city_or_commissionerate_candidate"
    if re.search(r"crime branch|vigilance|\b(?:cid|cbi|stf|spuwac|sog|acr|grps|ats)\b|women cell|special|"
                 r"economic offences|anti terrorist", label, re.I):
        return "organisational_or_special"
    if re.search(r"^all districts", label, re.I):
        return "included_reporting_aggregate"
    if "delhi" in state.lower():
        return "delhi_police_unit"
    return "district_like_unverified"


def clean_workbook(path, year, expected_column):
    workbook = load_workbook(path, read_only=True, data_only=True)
    records = []
    try:
        sheet = workbook.worksheets[0]
        sheet_rows = list(sheet.values)
        matches = [(i, j, value) for i, row in enumerate(sheet_rows[:12], 1)
                   for j, value in enumerate(row, 1)
                   if isinstance(value, str) and re.search(r"cruelty\s+by\s+husband", value, re.I)]
        if len(matches) != 1 or matches[0][1] != expected_column:
            raise ValueError(f"Unexpected cruelty header in {path}: {matches}")
        header_row, column, category = matches[0]
        title = str(sheet_rows[0][0])
        internal = re.search(r"\b20\d\d\b", title)
        section, state = None, ""
        for i, row in enumerate(sheet_rows, 1):
            first, second = row[:2]
            label = str(second or "").strip()
            text = str(first or "").strip()
            state_heading = STATE.match(text)
            state_lower = text.lower()
            label_lower = label.lower()
            raw = row[column - 1]
            count, flag = classify_count(raw)
            if i <= header_row:
                role = "header"
            elif state_heading:
                state, section = state_heading[1].strip(), i
                role = "state_heading"
            elif any(re.fullmatch(r"(?:grand total|all india|total india|total all india)", x)
                     for x in (state_lower, label_lower)):
                role = "national_total"
            elif any(x == "total" or x.startswith("total district") for x in (state_lower, label_lower)):
                role = "state_subtotal"
            elif isinstance(first, int) and label and isinstance(second, str) and section is not None:
                role = "police_unit"
            elif all(value is None for value in row):
                role = "blank"
            else:
                role = "metadata"
            records.append(dict(
                release_year=year, source_filename=path.name, source_sheet=sheet.title,
                source_excel_row=i, source_excel_column=get_column_letter(column),
                source_record_id=f"{year}:{i}", state_section_row=section, state_raw=state or None,
                police_unit_raw=label or None, row_first_value=first, crime_category_raw=category,
                record_type=role, internal_title_year=int(internal[0]) if internal else None,
                police_unit_type=unit_type(label, state) if role == "police_unit" else None,
                raw_count=raw, cruelty_case_count=count if role in {"police_unit", "state_subtotal", "national_total"} else None,
                count_flag=flag if role in {"police_unit", "state_subtotal", "national_total"} else None,
                source_notes=(text or label) if role == "metadata" else None,
            ))
        ancillary = [{"release_year": year, "sheet": s.title,
                      "max_row": s.max_row, "max_column": s.max_column}
                     for s in workbook.worksheets[1:]]
    finally:
        workbook.close()
    result = pd.DataFrame(records)
    result["cruelty_case_count"] = result.cruelty_case_count.astype("Int64")
    result["duplicate_label"] = result.record_type.eq("police_unit") & result.duplicated(
        ["state_section_row", "police_unit_raw"], keep=False)
    return result, ancillary
