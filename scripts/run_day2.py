"""Offline reproducible preparation of provisional historical district inputs."""

import argparse
from datetime import datetime, timezone
from importlib.metadata import version
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd
import yaml

from src.acquisition.download_datasets import checksum
from src.preprocessing.clean_boundaries import clean_boundaries
from src.preprocessing.clean_census import clean_census
from src.preprocessing.clean_covariates import contextual_covariates, historical_covariates
from src.preprocessing.clean_iips_ipv import clean_iips, compare_appendix
from src.preprocessing.clean_ncrb import clean_workbook
from src.preprocessing.district_crosswalk import build_iips_crosswalk, build_police_crosswalk
from src.preprocessing.district_master import district_master
from src.preprocessing.merge_datasets import integrate
from src.preprocessing.prepare_population import prepare_population
from src.preprocessing.reconcile_ncrb import compare_states, published_state_totals, reconcile
from src.preprocessing.validate_crosswalk import accepted_police, conservation, police_coverage
from src.preprocessing.validate_dataset import validate_dataset


def run(config_path, rules_path, skip_figures):
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    rules = yaml.safe_load(rules_path.read_text(encoding="utf-8"))
    report = Path(config["report_dir"])
    audits, tables = report / "audits", report / "tables"
    manifest = json.loads(Path("private_outputs/day1/download_manifest.json").read_text(encoding="utf-8"))
    files_changed = [r["path"] for r in manifest["datasets"] if r["status"] in {"cached", "downloaded"}
                     and (not Path(r["path"]).is_file() or checksum(Path(r["path"])) != r["sha256"])]
    if files_changed:
        raise ValueError(f"Day 1 original files failed hash check: {files_changed}")
    verified_inputs = {r["path"]: r["sha256"] for r in manifest["datasets"]
                       if r["status"] in {"cached", "downloaded"}}
    outputs = {}

    def save(frame, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix == ".parquet":
            frame.to_parquet(path, index=False)
        else:
            frame.to_csv(path, index=False, lineterminator="\n")
        outputs[path.as_posix()] = {"sha256": checksum(path), "rows": len(frame),
                                   "columns": list(frame.columns)}

    sources = config["sources"]
    iips = clean_iips(Path(sources["iips"]), config["expected_districts"])
    save(iips, "data/interim/iips/iips_ipv_2015_16_clean.csv")
    save(iips, audits / "iips_extraction_audit.csv")
    appendix = Path("data/raw/literature/srivastava_2023_appendix.pdf")
    if appendix.is_file():
        verified_inputs[appendix.as_posix()] = checksum(appendix)
        save(compare_appendix(iips, appendix), audits / "iips_appendix_a2_comparison.csv")
    rows, sheets = [], []
    for year, column in config["ncrb_columns"].items():
        frame, ancillary = clean_workbook(Path(sources["ncrb"].format(year=year)), year, column)
        rows.append(frame)
        sheets.extend(ancillary)
    rows = pd.concat(rows, ignore_index=True)
    units = rows.loc[rows.record_type.eq("police_unit")].copy()
    years = config["historical_years"]
    primary = units.loc[units.release_year.isin(years)].copy()
    save(rows, audits / "ncrb_row_classification.csv")
    save(pd.DataFrame(sheets), audits / "ncrb_ancillary_sheet_inventory.csv")
    save(units, "data/interim/ncrb/ncrb_police_units_2014_2022_clean.csv")
    save(primary, "data/interim/ncrb/ncrb_police_units_2014_2016_clean.csv")
    section, annual = reconcile(rows, config["published_national"])
    state_xls = Path("data/raw/ncrb/ncrb_state_cruelty_2001_2015.xls")
    state_pdf = Path("data/raw/ncrb/ncrb_2016_table_3a2.pdf")
    reference = published_state_totals(state_xls, state_pdf)
    section = compare_states(section, reference)
    for path in (state_xls, state_pdf):
        if path.is_file():
            verified_inputs[path.as_posix()] = checksum(path)
    ipc_reference = Path("data/raw/ncrb/ncrb_2015_district_ipc_reference.xlsx")
    if ipc_reference.is_file():
        ipc, _ = clean_workbook(ipc_reference, 2015, 74)
        comparison_fields = ["source_excel_row", "state_raw", "police_unit_raw", "record_type", "cruelty_case_count"]
        types = ["police_unit", "state_subtotal"]
        original = rows.loc[rows.release_year.eq(2015) & rows.record_type.isin(types), comparison_fields]
        other = ipc.loc[ipc.record_type.isin(types), comparison_fields]
        comparison = original.merge(other, on=comparison_fields[:-1], how="outer", validate="one_to_one",
                                    suffixes=("_women_workbook", "_ipc_workbook"), indicator=True)
        comparison["counts_agree"] = comparison.cruelty_case_count_women_workbook.eq(
            comparison.cruelty_case_count_ipc_workbook).fillna(False)
        save(comparison, audits / "ncrb_2015_district_source_comparison.csv")
        verified_inputs[ipc_reference.as_posix()] = checksum(ipc_reference)
    save(section, audits / "ncrb_reconciliation_by_state.csv")
    save(annual, audits / "ncrb_reconciliation_by_year.csv")

    census = clean_census(Path(sources["census"]), Path(sources["area"]), config["expected_districts"])
    master = district_master(census, rules)
    save(census, "data/interim/census/census_2011_districts_clean.csv")
    save(master, "data/interim/census/district_master_2011.csv")
    save(prepare_population(master), "data/interim/census/population_denominator_candidates.csv")
    save(historical_covariates(master), "data/interim/covariates/historical_covariates.csv")
    save(contextual_covariates(Path("data/raw/nfhs/nfhs5_districts_flagged.csv")),
         "data/interim/covariates/nfhs5_contextual_covariates.csv")
    iips_links = build_iips_crosswalk(iips, master, rules)
    save(iips_links, "data/crosswalk/iips_to_census_2011.csv")
    save(iips_links.loc[iips_links.district_id.isna()], audits / "iips_match_review.csv")
    police = build_police_crosswalk(primary, master, rules)
    accepted = accepted_police(police, master)
    save(police, "data/crosswalk/ncrb_to_census_2011.csv")
    save(police.loc[police.status.ne("verified")].sort_values(
        ["cruelty_case_count", "release_year", "source_record_id"], ascending=[False, True, True]),
         audits / "ncrb_crosswalk_review.csv")
    for name, mask in {
        "unmatched": police.match_method.eq("unmatched"),
        "ambiguous": police.match_method.isin(["ambiguous", "fuzzy_candidate"]),
        "special": police.police_unit_type.ne("district_like_unverified"),
    }.items():
        save(police.loc[mask & police.status.ne("verified")], audits / f"ncrb_{name}_units.csv")
    year_coverage = police_coverage(police, ["release_year"])
    save(year_coverage, audits / "crosswalk_coverage_by_year.csv")
    save(police_coverage(police, ["release_year", "state_raw"]), audits / "crosswalk_coverage_by_state.csv")
    geo, geo_audit = clean_boundaries(Path(sources["boundary"]), master)
    save(geo_audit, audits / "boundary_validation.csv")
    boundary_output = Path("data/interim/boundaries/district_boundaries_2011_clean.gpkg")
    boundary_output.parent.mkdir(parents=True, exist_ok=True)
    geo.to_file(boundary_output, layer="districts_2011", driver="GPKG", index=False)
    outputs[boundary_output.as_posix()] = {"sha256": checksum(boundary_output), "rows": len(geo),
                                         "columns": list(geo.columns)}
    panel, district_audit, candidates = integrate(master, iips, iips_links, accepted, geo,
                                                   years, config["windows"], config["case_rate_scale"])
    panel["source_reconciliation_flag"] = "no_known_state_discrepancy"
    panel.loc[panel.release_year.eq(2015) & panel.state_code_2011.eq("10"),
              "source_reconciliation_flag"] = "bihar_2015_published_state_discrepancy"
    candidates["source_reconciliation_flag"] = "no_known_state_discrepancy_in_window"
    candidates.loc[candidates.window.str.contains("2015") & candidates.state_code_2011.eq("10"),
                   "source_reconciliation_flag"] = "includes_bihar_2015_discrepancy"
    candidates["window_includes_2015"] = candidates.window.str.contains("2015")
    save(panel, "data/processed/district_year_panel_2014_2016.parquet")
    save(district_audit, "data/processed/district_master_audit.csv")
    save(candidates, "data/processed/analysis_ready_candidates.csv")
    preserved = conservation(police, year_coverage, panel)
    save(preserved, audits / "case_count_conservation.csv")
    validation = validate_dataset(master, iips, panel, candidates, preserved, years)
    save(validation, audits / "dataset_validation_results.csv")
    grouped = candidates.groupby(["window", "state_name"], as_index=False).agg(
        districts=("district_id", "size"), survey_linked=("survey_available", "sum"),
        police_complete=("complete_police_coverage", "sum"), candidate_eligible=("candidate_eligible", "sum"))
    save(grouped, tables / "district_coverage_by_state.csv")
    candidates["exclusion_reason"] = "candidate_eligible"
    candidates.loc[~candidates.complete_police_coverage, "exclusion_reason"] = "unverified_police_coverage"
    candidates.loc[~candidates.survey_available, "exclusion_reason"] = "survey_unlinked"
    save(candidates.groupby(["window", "exclusion_reason"], as_index=False).size(), tables / "exclusion_summary.csv")
    save(candidates[["district_id", "state_name", "window", "candidate_eligible", "exclusion_reason",
                     "female_population_2011", "urbanisation_pct", "female_literacy_age7plus_pct"]],
         tables / "included_vs_excluded.csv")
    if not skip_figures:
        from src.preprocessing.day2_diagnostics import diagnostics
        diagnostics(report, save, iips, rows, annual, iips_links, police, year_coverage, geo_audit, grouped)
    result = dict(version=1, generated_at=datetime.now(timezone.utc).isoformat(), python=sys.version.split()[0],
                  dependencies={p: version(p) for p in ("pandas", "pdfplumber", "pypdfium2", "openpyxl",
                                                       "geopandas", "shapely", "pyarrow")},
                  inputs=verified_inputs, configuration={p.as_posix(): checksum(p) for p in (config_path, rules_path)},
                  scripts={p.as_posix(): checksum(p) for p in [Path("scripts/run_day2.py"),
                                                              *sorted(Path("src/preprocessing").glob("*.py")),
                                                              Path("src/features/population_exposure.py")]},
                  outputs=outputs, validation=validation.to_dict("records"),
                  completed_steps=["source verification", "IIPS PDF comparison", "NCRB cleaning and reconciliation",
                                   "Census and boundaries", "crosswalk review", "coverage and integration"],
                  failed_scientific_checks=validation.loc[~validation.passed, "check"].tolist(),
                  survey_period="2015–2016 fieldwork with prior-12-month recall", police_years=years,
                  status="provisional_pending_joint_review")
    for name in ("run_manifest.json", "handover_manifest.json"):
        (report / name).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(iips)} IIPS records, {len(units)} NCRB records, {len(master)} Census districts,"
          f" {len(accepted)} verified police rows, {len(geo)} usable polygons")
    print(validation.to_string(index=False))
    return 2 if not validation.passed.all() else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("configs/preprocessing.yaml"))
    parser.add_argument("--crosswalk-review", type=Path, default=Path("configs/crosswalk_rules.yaml"),
                        help="YAML with reviewed source-row overrides")
    parser.add_argument("--offline", action="store_true", help="Preparation uses local sources only")
    parser.add_argument("--skip-figures", action="store_true")
    args = parser.parse_args()
    return run(args.config, args.crosswalk_review, args.skip_figures)


if __name__ == "__main__":
    sys.exit(main())
