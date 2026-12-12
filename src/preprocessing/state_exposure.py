"""Female population denominators from explicitly identified vintages."""

import re

import pandas as pd
import pdfplumber
import pypdfium2

from .state_geography import attach_state

EXPOSURE_LINE = re.compile(
    r"^(\d+)\s+(.+?)\s+\d+\s+\d+\s+\d+\s+\d+\.\d+\s+\d+\s+(\d+\.\d+)\s+\d+\.\d+\s+\d+$")

PROJECTION_COLUMNS = {
    86: ("India", "Jammu & Kashmir (UT)", "Himachal Pradesh"),
    87: ("Punjab", "Haryana", "NCT of Delhi"),
    88: ("Rajasthan", "Uttar Pradesh", "Bihar"),
    89: ("Assam", "West Bengal", "Jharkhand"),
    90: ("Odisha", "Chhattisgarh", "Madhya Pradesh"),
    91: ("Gujarat", "Maharashtra", "Andhra Pradesh"),
    92: ("Karnataka", "Kerala", "Tamil Nadu"),
    93: ("Chandigarh", "Uttarakhand", "Sikkim"),
    94: ("Arunachal Pradesh", "Nagaland", "Manipur"),
    95: ("Mizoram", "Tripura", "Meghalaya"),
    96: ("Dadra & Nagar Haveli", "Daman & Diu", "Goa"),
    97: ("Lakshadweep", "Puducherry", "Andaman & Nicobar Islands"),
    98: ("Telangana", "Ladakh"),
}


def exposure_table(text):
    if "TABLE 3A.1" not in text or "female" not in text.lower():
        raise ValueError("Unexpected population reference table")
    values = {}
    for line in text.splitlines():
        match = EXPOSURE_LINE.fullmatch(line.strip())
        if match:
            name = " ".join(match[2].split())
            if name in values:
                raise ValueError("Duplicate exposure row")
            values[name] = float(match[3])
    return values


def projection_values(text, year, column_count, trailing_cell_group=False):
    if "Projected Total Population by Sex as on 1st July" not in text:
        raise ValueError("Unexpected projection table header")
    row = re.search(rf"(?m)^\s*{year}\s+([\d,\s]+?)(?=\s+{year+1}\b)", text)
    if row is None:
        raise ValueError(f"Missing projection for {year}")
    values = [int(item.replace(",", "")) for item in row[1].split()]
    if len(values) != 3 * column_count:
        raise ValueError(f"Wrong projection row width for {year}")
    ordered = values[2::3]
    if trailing_cell_group:
        ordered[1], ordered[2] = ordered[2], ordered[1]
    return ordered


def extract_projections(path, master):
    records = []
    with pdfplumber.open(path) as primary, pypdfium2.PdfDocument(path) as independent:
        for number, names in PROJECTION_COLUMNS.items():
            p = primary.pages[number - 1]
            a = p.extract_text()
            b = independent[number - 1].get_textpage().get_text_range()
            for year in (2014, 2015, 2016):
                cells = projection_values(a, year, len(names), trailing_cell_group=number == 86)
                check = projection_values(b, year, len(names))
                if cells != check:
                    raise ValueError(f"Projection extraction mismatch on page {number} for {year}")
                for name, population in zip(names, check, strict=True):
                    records.append(dict(state_name_raw=name, police_reference_year=year,
                                        female_population_exposure=population*1000, source_page=number))
    projected = pd.DataFrame(records)
    ladakh = projected.loc[projected.state_name_raw.eq("Ladakh")].set_index("police_reference_year")
    jk = projected.state_name_raw.eq("Jammu & Kashmir (UT)")
    projected.loc[jk, "female_population_exposure"] += projected.loc[jk, "police_reference_year"].map(
        ladakh.female_population_exposure)
    projected.loc[jk, "state_name_raw"] = "Jammu & Kashmir"
    projected = projected.loc[~projected.state_name_raw.isin(["India", "Ladakh"])]
    projected = attach_state(projected, master, "state_name_raw")
    projected["denominator_scenario"] = "tgpp_july_census2011"
    projected["denominator_vintage"] = "Census 2011-based TGPP projections, 1 July by year"
    projected["source_table"] = "11"
    projected["source_file"] = path.name
    projected["notes"] = "All-age female projection in thousands converted to persons; figures are rounded."
    projected.loc[projected.state_id.eq("S01"), "notes"] = (
        "Historical Jammu & Kashmir reconstructed as published J&K UT plus Ladakh, PDF pp. 86 and 98. Both rounded.")
    if len(projected) != 3 * len(master) or projected.duplicated(["state_id", "police_reference_year"]).any():
        raise ValueError("Projection series does not cover the historical state panel uniquely")
    return projected


def build_exposures(pdf, master, census, projection=None):
    with pdfplumber.open(pdf) as doc:
        raw = exposure_table(doc.pages[0].extract_text())
    with pypdfium2.PdfDocument(pdf) as doc:
        page = doc[0]
        text = page.get_textpage()
        try:
            alternative = exposure_table(text.get_text_range())
        finally:
            text.close()
            page.close()
    if raw != alternative or len(raw) != len(master):
        raise ValueError("NCRB exposure values failed independent extraction")
    exposure = attach_state(pd.DataFrame(list(raw.items()), columns=["state_name_raw", "published_population_lakh"]),
                            master, "state_name_raw")
    exposure["female_population_exposure"] = exposure.published_population_lakh.mul(100_000).round().astype("Int64")
    exposure["police_reference_year"] = 2016
    exposure["denominator_scenario"] = "ncrb_midyear_2016"
    exposure["denominator_vintage"] = "RGI mid-2016 projection based on Census 2001"
    exposure["source_file"] = pdf.name
    exposure["source_table"] = "3A.1"
    exposure["source_page"] = 1
    exposure["notes"] = "All-age female population, rounded as published to 0.1 lakh. Printed rate covers IPC+SLL, not Section 498A alone."
    base = census.groupby("state_code_2011", as_index=False).female_population_2011.sum()
    base["state_id"] = "S" + base.state_code_2011.astype(str).str.zfill(2)
    base = master[["state_id", "state_name_harmonised"]].merge(
        base[["state_id", "female_population_2011"]], on="state_id", how="left", validate="one_to_one")
    base.loc[base.state_id.isin(["S28", "S36"]), "female_population_2011"] = pd.NA
    base = base.rename(columns={"female_population_2011": "female_population_exposure"})
    base["state_name_raw"] = base.state_name_harmonised
    base["denominator_vintage"] = "Census 2011 observed, fixed sensitivity"
    base["denominator_scenario"] = "census_2011_fixed"
    base["source_file"] = "DDW_PCA0000_2011_Indiastatedist.xlsx"
    base["source_table"] = "District Total, TOT_F"
    base["notes"] = "2011 state totals held for both Andhra Pradesh successor states."
    historical = pd.concat([base.assign(police_reference_year=y) for y in (2014, 2015, 2016)], ignore_index=True)
    frames = [exposure, historical]
    if projection is not None:
        frames.append(extract_projections(projection, master))
    return pd.concat(frames, ignore_index=True).sort_values(
        ["denominator_scenario", "police_reference_year", "state_id"], ignore_index=True)


def registration_rates(cases, population):
    bad = population.notna() & ~population.gt(0)
    if bad.any() or (cases.notna() & cases.lt(0)).any():
        raise ValueError("Registration rate requires positive exposures and nonnegative counts")
    return cases.mul(100_000).div(population).astype("Float64")
