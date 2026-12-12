"""Compare record, section and independent publication totals."""

import re

import pandas as pd
import pdfplumber

from .district_master import normalize


def reconcile(rows, published):
    sections = []
    for (year, section), part in rows.dropna(subset=["state_section_row"]).groupby(
        ["release_year", "state_section_row"]
    ):
        units = part.loc[part.record_type.eq("police_unit"), "cruelty_case_count"]
        subtotals = part.loc[part.record_type.eq("state_subtotal"), "cruelty_case_count"]
        observed = units.sum(min_count=1)
        printed = subtotals.iloc[0] if len(subtotals) == 1 else pd.NA
        sections.append(dict(release_year=year, state_section_row=int(section),
                             state_raw=part.iloc[0].state_raw, police_rows=len(units),
                             missing_unit_counts=int(units.isna().sum()),
                             extracted_cases=observed, printed_subtotal=printed,
                             difference=observed - printed, subtotal_rows=len(subtotals)))
    states = pd.DataFrame(sections)
    years = states.groupby("release_year", as_index=False).agg(
        police_rows=("police_rows", "sum"), missing_unit_counts=("missing_unit_counts", "sum"),
        extracted_cases=("extracted_cases", "sum"), printed_subtotal=("printed_subtotal", "sum"))
    years["published_national"] = years.release_year.map(published)
    years["printed_minus_published"] = years.printed_subtotal - years.published_national
    years["extracted_minus_printed"] = years.extracted_cases - years.printed_subtotal
    return states, years


def published_state_totals(xls, pdf):
    records = []
    for year in (2014, 2015):
        if not xls.is_file():
            continue
        sheet = pd.read_excel(xls, sheet_name=str(year), header=None)
        if sheet.iat[1, 5] != "Cases Reported during the Year":
            raise ValueError("Unrecognised NCRB state reference header")
        for i, row in sheet.iloc[2:].iterrows():
            if isinstance(row[0], int) and isinstance(row[1], str):
                records.append((year, row[1], int(row[5]), xls.name, i + 1))
    if pdf.is_file():
        with pdfplumber.open(pdf) as book:
            text = book.pages[1].extract_text()
        if "Cruelty by Husband" not in text or "110378" not in text:
            raise ValueError("Unrecognised NCRB 2016 Table 3A.2")
        for i, line in enumerate(text.splitlines(), 1):
            cells = line.split()
            if len(cells) > 10 and cells[0].isdigit() and cells[-3].isdigit() and cells[-2].isdigit():
                name = " ".join(cells[1:-9])
                records.append((2016, name, int(cells[-3]), pdf.name, i))
    reference = pd.DataFrame(records, columns=["release_year", "published_state_label", "published_state_count",
                                               "published_source", "published_sheet_row_or_pdf_line"])
    if not reference.empty and not reference.groupby("release_year").size().eq(36).all():
        raise ValueError("Expected 36 independent state/UT reference rows per available year")
    return reference


def compare_states(states, reference):
    aliases = {"delhiut": "delhi", "nctofdelhi": "delhi", "andamanandnicobarislands": "anandislands",
               "aandnislands": "anandislands", "dadraandnagarhaveli": "dandnhaveli"}
    def key(value):
        normalized = normalize(value)
        return aliases.get(normalized, normalized)
    left = states.assign(state_key=states.state_raw.map(key))
    right = reference.assign(state_key=reference.published_state_label.map(key))
    output = left.merge(right, on=["release_year", "state_key"], how="left", validate="many_to_one")
    output["printed_minus_published_state"] = output.printed_subtotal - output.published_state_count
    return output.drop(columns="state_key")
