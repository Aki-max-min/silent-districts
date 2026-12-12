"""Profile verified source files without harmonising or joining districts."""

import csv
from itertools import groupby
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import geopandas as gpd
import pandas as pd
import pdfplumber

from src.acquisition.download_datasets import extract_archive, write_json


VERIFIED = {"downloaded", "cached", "local_verified"}
VIOLENCE = re.compile(r"violence|cruelty|498\s*a|\bipv\b|pocso|rape", re.I)


def table_profile(frame, name):
    frame = frame.rename(columns=str)
    columns = frame.columns.tolist()
    missing = frame.isna().sum()
    state = [
        col for col in columns
        if re.fullmatch(r"state(?:[ _-]*(?:name|code|ut))?|state/district|ST_NM|ST_CEN_CD", col, re.I)
    ]
    district = [
        col for col in columns
        if re.fullmatch(r"(?:state/)?district(?:[ _-]*(?:name|code|id))?|shapeName|DT_CEN_CD", col, re.I)
    ]
    ids = [col for col in columns if re.search(r"code|id|lgd", col, re.I)
           and (col in district or col.lower() == "shapeid")]
    ids.extend(col for col in columns if col.lower() in {"dt_cen_cd", "censuscode"})
    label = next((col for col in district if col not in ids), None)
    years = set()
    for col in columns:
        if re.fullmatch(r"year|survey.?year|calendar.?year", col, re.I):
            years.update(
                int(match)
                for value in frame[col].dropna().astype(str).unique()
                for match in re.findall(r"\b(?:19|20)\d{2}\b", value)
            )
    fingerprints = frame.map(lambda value: json.dumps(value, sort_keys=True)
                             if isinstance(value, (dict, list)) else value)
    quality = [
        "Counts describe parsed source rows. Geographic counts may include subtotal rows, "
        "non-administrative units and distinct spellings."
    ]
    if any(col.startswith("Unnamed:") for col in columns):
        quality.append("Header has unlabeled fields. Review merged or multi-row headings.")
    indicators = [col for col in columns if VIOLENCE.search(col)]
    for col in columns:
        if col.casefold() == "indicator":
            indicators.extend(sorted({str(value) for value in frame[col].dropna() if VIOLENCE.search(str(value))}))
    return {
        "table": name, "rows": len(frame), "columns": columns,
        "column_count": len(columns), "dtypes": frame.dtypes.astype(str).to_dict(),
        "missing_counts": {col: int(count) for col, count in missing.items()},
        "missing_percentages": {
            col: round(100 * int(count) / len(frame), 4) if len(frame) else None
            for col, count in missing.items()
        },
        "duplicate_rows": int(fingerprints.duplicated().sum()),
        "state_columns": state, "district_columns": district, "district_identifiers": ids,
        "unique_district_labels": int(frame[label].nunique()) if label else None,
        "unique_state_district_labels": (
            int(frame[[state[0], label]].dropna().drop_duplicates().shape[0])
            if state and label and state[0] != label else None
        ),
        "observed_years": sorted(years) or None,
        "violence_indicators": indicators,
        "quality_notes": quality,
    }


def infer_excel_header(book, sheet):
    probe = pd.read_excel(book, sheet_name=sheet, header=None, nrows=15)
    for index, row in probe.iterrows():
        values = {" ".join(str(value).casefold().split()) for value in row.dropna()}
        labels = {"district", "district name", "district code", "state/district", "area name"}
        if values & labels and len(values) >= 3:
            return index
    return 0


def inspect_excel(path):
    with pd.ExcelFile(path) as workbook:
        tables = []
        for sheet in workbook.sheet_names:
            header = infer_excel_header(workbook, sheet)
            frame = pd.read_excel(workbook, sheet_name=sheet, header=header)
            profile = table_profile(frame, sheet)
            profile["header_row"] = header + 1
            if any(col.startswith("Unnamed:") for col in profile["columns"]):
                header_context = pd.read_excel(workbook, sheet_name=sheet, header=None, nrows=header + 3)
                profile["near_header_violence_labels"] = sorted({
                    value for value in header_context.astype("string").fillna("").to_numpy().ravel()
                    if VIOLENCE.search(value)
                })
            if path.name.startswith("ncrb_crimes_against_women_"):
                profile.update(ncrb_sheet_diagnostics(frame, workbook, sheet, header))
            if {"Level", "TRU", "District", "Name"} <= set(frame.columns):
                district_totals = frame.loc[
                    frame["Level"].str.casefold().eq("district") & frame["TRU"].str.casefold().eq("total")
                ]
                profile["administrative_district_total_rows"] = len(district_totals)
                profile["district_identifiers"] = ["District"]
            tables.append(profile)
        return {"tables": tables}


def ncrb_sheet_diagnostics(frame, workbook, sheet, header):
    district = next((col for col in frame if str(col).strip().casefold() in {"district", "state/district"}), None)
    cruelty = next((col for col in frame if re.search("cruelty by husband", str(col), re.I)), None)
    if district is None or cruelty is None:
        return {}
    first_col = frame.iloc[:, 0].astype("string")
    labels = frame[district].astype("string")
    totals = first_col.str.strip().str.fullmatch(r"total", case=False, na=False) | labels.str.strip().str.fullmatch(
        r"total(?: districts?| district\(s\))?", case=False, na=False
    )
    flags = first_col.str.contains(r"non.receipt|data furnished|used for", case=False, na=False)
    values = pd.to_numeric(frame[cruelty], errors="coerce")
    states = first_col.str.extract(r"(?i)^\s*state\s*:\s*(.+)$", expand=False)
    rows = first_col.str.fullmatch(r"\s*\d+(?:\.0)?\s*", na=False) & labels.notna() & ~totals & states.ffill().notna()
    title = pd.read_excel(workbook, sheet_name=sheet, header=None, nrows=header).iloc[:1].stack().dropna().tolist()
    return {
        "ncrb": {
            "source_title_cells": [str(value) for value in title],
            "district_label_column": district,
            "cruelty_column": cruelty,
            "cruelty_excel_column_number": int(frame.columns.get_loc(cruelty) + 1),
            "state_heading_count": int(states.notna().sum()),
            "numbered_jurisdiction_rows": int(rows.sum()),
            "numbered_rows_without_numeric_cruelty": int((rows & values.isna()).sum()),
            "state_subtotal_rows": int((totals & values.notna()).sum()),
            "sum_of_printed_state_cruelty_subtotals": int(values[totals].sum()) if (totals & values.notna()).any() else None,
            "coverage_notes_in_first_column": first_col[flags].drop_duplicates().tolist(),
        }
    }


def inspect_geo(path):
    frame = gpd.read_file(path)
    geometry = frame.geometry
    return {
        "tables": [table_profile(pd.DataFrame(frame.drop(columns=geometry.name)), path.name)],
        "geo": {
            "crs": str(frame.crs) if frame.crs is not None else None,
            "feature_count": len(frame),
            "geometry_types": {str(key): int(value) for key, value in geometry.geom_type.value_counts().items()},
            "invalid_geometries": int((geometry.notna() & ~geometry.is_valid).sum()),
            "missing_geometries": int(geometry.isna().sum()),
            "empty_geometries": int(geometry.is_empty.sum()),
        },
    }


def inspect_pdf(path):
    pages_seen, table_samples = [], []
    # Search text on short publications and sample the first pages of long reports.
    # Large reports remain manual for comprehensive page and table inventories.
    with pdfplumber.open(path) as pdf:
        page_count = len(pdf.pages)
        page_indices = list(range(page_count if page_count <= 25 else 14))
        if path.name == "FR375.pdf" and page_count >= 707:
            page_indices.extend(range(676, 707))
        for index in page_indices:
            page = pdf.pages[index]
            text = page.extract_text() or ""
            if VIOLENCE.search(text):
                pages_seen.append(page.page_number)
            if (len(table_samples) < 5 and (VIOLENCE.search(text) or page.page_number <= 4)) or (
                path.name == "FR375.pdf" and page.page_number in {686, 690, 698, 703}
            ):
                tables = page.find_tables()
                if tables:
                    table_samples.append({
                        "page": page.page_number,
                        "grid_shapes": [[len(table.rows), len(table.columns)] for table in tables],
                    })
            page.close()
        details = {
            "pdf": {
                "pages": page_count, "metadata": {k: str(v) for k, v in pdf.metadata.items()},
                "pages_text_screened": len(page_indices), "possible_violence_pages": pages_seen,
                "detected_table_grids": table_samples,
                "quality_notes": [
                    "Screened pages can contain index entries. Grid dimensions include headings. "
                    "Source record dimensions are unavailable until a table is identified and verified."
                ],
            }
        }
        if path.name == "District_level_estimates_of_IPV_in_India_2015-16.pdf":
            details["tables"] = [inspect_iips_ipv_table(pdf)]
        return details


def inspect_iips_ipv_table(pdf):
    interval = re.compile(r"(-?\d+\.\d+)\s*\(\s*(-?\d+\.\d+)\s*,\s*(-?\d+\.\d+)\s*\)")
    columns = ["State name", "District name"] + [
        f"{kind} violence {statistic}"
        for kind in ("Physical", "Emotional", "Sexual")
        for statistic in ("estimate", "lower", "upper")
    ]
    rows, per_page = [], {}
    for page in pdf.pages[1:]:
        page_rows = []
        for _, line in groupby(page.extract_words(), key=lambda word: round(word["top"], 1)):
            line = list(line)
            values = interval.findall(" ".join(word["text"] for word in line if word["x0"] >= 305))
            if len(values) != 3:
                continue
            state = " ".join(word["text"] for word in line if word["x0"] < 197)
            district = " ".join(word["text"] for word in line if 197 <= word["x0"] < 305)
            page_rows.append([state or None, district or None, *[float(v) for group in values for v in group]])
        per_page[page.page_number] = len(page_rows)
        rows.extend(page_rows)
        page.close()
    frame = pd.DataFrame(rows, columns=columns)
    profile = table_profile(frame, "District model estimate table (text extraction)")
    profile["extracted_rows_by_pdf_page"] = per_page
    profile["interval_order_violations"] = {
        kind: int((~(
            frame[f"{kind} violence lower"].le(frame[f"{kind} violence estimate"])
            & frame[f"{kind} violence estimate"].le(frame[f"{kind} violence upper"])
        )).sum())
        for kind in ("Physical", "Emotional", "Sexual")
    }
    profile["quality_notes"].append(
        "The profiler reads the published numerical table using PDF column positions. "
        "Verify labels and values against the PDF before reuse. District codes are absent."
    )
    if len(frame) != 640:
        profile["quality_notes"].append("Extracted rows differ from the 640 published districts. Review all pages.")
    return profile


def inspect_file(path, fmt=None):
    if not path.is_file():
        raise FileNotFoundError(path)
    fmt = fmt or path.suffix.lower().removeprefix(".")
    if fmt in {"xls", "xlsx"}:
        return inspect_excel(path)
    if fmt in {"shp", "geojson"}:
        return inspect_geo(path)
    if fmt in {"dbf", "shx", "prj"}:
        return {"quality_notes": ["Shapefile component. See the paired .shp profile for feature statistics."]}
    if fmt == "pdf":
        return inspect_pdf(path)
    if fmt == "csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            try:
                delimiter = csv.Sniffer().sniff(stream.read(65536), delimiters=",;\t").delimiter
            except csv.Error:
                delimiter = ","
        return {"tables": [table_profile(pd.read_csv(path, sep=delimiter, encoding="utf-8-sig"), path.name)]}
    if fmt == "json":
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(value, dict) and value.get("type") == "FeatureCollection":
            return inspect_geo(path)
        if isinstance(value, list) and all(isinstance(row, dict) for row in value):
            return {"tables": [table_profile(pd.json_normalize(value), path.name)]}
        if isinstance(value, dict):
            return {
                "json_keys": sorted(value),
                "tables": [
                    table_profile(pd.json_normalize(rows), key)
                    for key, rows in value.items()
                    if isinstance(rows, list) and rows and all(isinstance(row, dict) for row in rows)
                ],
            }
        return {"json_type": type(value).__name__, "tables": []}
    if fmt == "zip":
        with TemporaryDirectory() as temporary:
            directory = Path(temporary) / "archive"
            extract_archive(path, directory)
            members = {}
            for member in sorted(directory.rglob("*")):
                if member.is_file():
                    name = member.relative_to(directory).as_posix()
                    details = {"size_bytes": member.stat().st_size}
                    if member.suffix.lower() in {".csv", ".xls", ".xlsx", ".json", ".geojson", ".shp", ".pdf"}:
                        try:
                            details.update(inspect_file(member))
                        except Exception as error:
                            details["error"] = str(error)
                    members[name] = details
            return {"archive_members": members}
    raise ValueError(f"Unsupported inspection format: {fmt}")


def iter_tables(profile, prefix=""):
    for table in profile.get("tables", []):
        yield dict(table, table=prefix + table["table"])
    for member, details in profile.get("archive_members", {}).items():
        yield from iter_tables(details, prefix + member + " / ")


def inspect_all(root, config, sources, manifest):
    destination = root / config["paths"]["day1"]
    outputs = config["outputs"]
    source_by_id = {source["id"]: source for source in sources}
    profiles = []
    fields = [
        "id", "path", "status", "format", "size_bytes", "table", "rows", "column_count",
        "duplicate_rows", "unique_district_labels", "unique_state_district_labels",
        "missing_cells", "pdf_pages", "inspection_error",
    ]
    summary_rows = []
    report = ["# Day 1 source inspection", "",
              "Dimensions count parsed source rows, including any aggregate or heading rows retained by the parser.", ""]
    for entry in manifest["datasets"]:
        source = source_by_id[entry["id"]]
        profile = dict(entry, source_years=source.get("years") or None,
                       geographic_coverage=source.get("coverage"), measurement_units=source.get("units"))
        if entry["status"] in VERIFIED:
            try:
                profile.update(inspect_file(root / entry["path"], entry["format"]))
            except Exception as error:
                profile["inspection_error"] = str(error)
        profiles.append(profile)
        report.extend([f"## {profile['title']}", "", f"Status **{entry['status']}**. {source.get('coverage', '')}.",
                       f"Source [{source['publisher']}]({entry['url'] or entry['landing']}).", ""])
        tables = list(iter_tables(profile))
        if "pdf" in profile:
            pdf = profile["pdf"]
            report.extend([
                f"{pdf['pages']} PDF pages. Screened {pdf['pages_text_screened']} for relevant terms. "
                f"Candidate violence pages {pdf['possible_violence_pages'] or 'none in screened pages'}. "
                "Dataset rows and columns are unavailable unless a table is profiled.", "",
            ])
        if "geo" in profile:
            geo = profile["geo"]
            report.extend([f"CRS {geo['crs']}. Geometry types {geo['geometry_types']}. "
                           f"Invalid geometries {geo['invalid_geometries']}.", ""])
        if profile.get("inspection_error"):
            report.extend([f"Inspection failed. {profile['inspection_error']}", ""])
        for table in tables or [{}]:
            row = dict(profile, **table)
            row["pdf_pages"] = profile.get("pdf", {}).get("pages")
            row["missing_cells"] = sum(table["missing_counts"].values()) if table else None
            summary_rows.append({field: row.get(field) for field in fields})
            if table:
                report.append(
                    f"- **{table['table']}** has {table['rows']} rows, {table['column_count']} columns, "
                    f"{row['missing_cells']} parsed missing cells and {table['duplicate_rows']} duplicate rows."
                )
                if table.get("ncrb"):
                    ncrb = table["ncrb"]
                    report.append(
                        f"  - Column {ncrb['cruelty_excel_column_number']} contains the cruelty field. "
                        f"{ncrb['numbered_jurisdiction_rows']} numbered jurisdiction rows and "
                        f"{ncrb['state_subtotal_rows']} printed state subtotal rows."
                    )
        report.append("")
    write_json(destination / outputs["profiles"], {"schema_version": 1, "datasets": profiles})
    with (destination / outputs["summary"]).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(summary_rows)
    (destination / outputs["inspection_report"]).write_text("\n".join(report), encoding="utf-8")
    return profiles
