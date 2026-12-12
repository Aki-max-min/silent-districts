"""Build Day 4 private feasibility artifacts and exercise gated methods."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import geopandas as gpd
import numpy as np
import pandas as pd
import yaml
from shapely.geometry import box

from src.acquisition.download_datasets import checksum
from src.analysis.descriptive import descriptive_correlations, ranks_and_quadrants, synthetic_uncertainty
from src.analysis.moran import moran_permutation
from src.analysis.scientific_gate import checked_release, validate_approved_rows
from src.analysis.synthetic_baselines import grouped_baselines
from src.preprocessing.historical_crosswalk_review import audit_conservation
from src.preprocessing.state_exposure import build_exposures
from src.preprocessing.state_geography import build_state_master, dissolve_candidates
from src.preprocessing.state_merge import build_candidates
from src.preprocessing.state_police import state_counts
from src.preprocessing.state_survey import extract_lifetime, extract_state_reports
from src.spatial.spatial_diagnostics import neighbour_diagnostics
from src.spatial.spatial_weights import weights


def verify_day3(path):
    manifest = json.loads(path.read_text(encoding="utf-8"))
    checked = {}
    for group in ("inputs", "configuration", "outputs", "required_day2_outputs", "supplemental_output_sha256"):
        for filename, meta in manifest[group].items():
            expected = meta["sha256"] if isinstance(meta, dict) else meta
            if not Path(filename).is_file() or checksum(Path(filename)) != expected:
                raise ValueError(f"Day 3 manifest mismatch for {filename}")
        checked[group] = len(manifest[group])
    return checked


def synthetic_workflow(seed, permutations):
    rng = np.random.default_rng(seed)
    x, y = np.tile(np.arange(6), 6), np.repeat(np.arange(6), 6)
    ids = pd.Index([f"F{i:02d}" for i in range(len(x))], name="geo_id")
    measures = pd.DataFrame({"geo_id": ids, "x": x, "y": y, "group": ["ABCD"[2*(a//3)+(b//3)] for a, b in zip(y, x)],
                             "context_1": x + rng.normal(0, .5, len(x)), "context_2": y + rng.normal(0, .5, len(y)),
                             "survey": 16 + 2*x + y + rng.normal(0, 3, len(x)),
                             "registration": 12 + x + 2*y + rng.normal(0, 2, len(x))})
    measures.loc[5, "context_2"] = np.nan
    measures["exposure_alternative"] = measures.registration / (1 + .05 * x)
    series = measures.set_index("geo_id")
    rank = ranks_and_quadrants(series.survey, series.registration, synthetic=True)
    thresholds = pd.concat([
        ranks_and_quadrants(series.survey, series.registration, quantile=q, synthetic=True)
        .rename_axis("geo_id").reset_index().assign(quantile=q) for q in (.25, .50, .75)], ignore_index=True)
    intervals = synthetic_uncertainty(series.survey, series.survey-3, series.survey+4, series.registration,
                                     series.exposure_alternative, 200, seed)
    geo = gpd.GeoDataFrame({"district_id": ids}, geometry=[box(a, b, a+1, b+1) for a,b in zip(x,y)], crs=4326)
    graph = weights(geo, 4)
    moran, local = moran_permutation(rank.discordance, graph.loc[graph.scheme.eq("queen")],
                                    permutations, seed, synthetic=True)
    data = measures.merge(rank.reset_index(), on="geo_id", validate="one_to_one")
    predictions, metrics = grouped_baselines(data, "discordance", "group", ["context_1", "context_2"], synthetic=True)
    return dict(inputs=data, thresholds=thresholds, uncertainty=intervals, moran=pd.DataFrame([moran]),
                lisa=local.rename_axis("geo_id").reset_index(), predictions=predictions, baseline_metrics=metrics,
                correlations=descriptive_correlations(series.survey, series.registration, synthetic=True))


def feasibility(config, out, save, stages):
    sources = {k: Path(v) for k, v in config["sources"].items()}
    census = pd.read_csv(sources["census"], dtype={"state_code_2011": str, "district_code_2011": str})
    master = build_state_master(census)
    if len(master) != 36:
        raise ValueError("Expected historical tabular state/UT universe of 36")
    lifetime = extract_lifetime(sources["survey"], master)
    report_dir = Path(config["state_reports"])
    past_year, survey_diagnostics = extract_state_reports(report_dir, master, lifetime)
    save(survey_diagnostics, out / "audits/state_survey_report_verification.csv")
    sources.update({p.name: p for p in sorted(report_dir.glob("FR338.*.pdf"))})
    police = state_counts(sources["ncrb_2014_2015"], sources["ncrb_2016"], master,
                          pd.read_csv("private_outputs/day2/audits/ncrb_reconciliation_by_state.csv"))
    exposure = build_exposures(sources["ncrb_exposure"], master, census, sources["projection"])
    exposure_review = exposure.loc[exposure.police_reference_year.eq(2016)].pivot(
        index="state_id", columns="denominator_scenario", values="female_population_exposure").reset_index()
    exposure_review["tgpp_minus_ncrb_female_persons"] = (exposure_review.tgpp_july_census2011
                                                          - exposure_review.ncrb_midyear_2016)
    save(exposure_review, out / "audits/state_exposure_2016_comparison.csv")
    candidates = build_candidates(master, lifetime, past_year, police, exposure)
    survey_inventory = candidates.loc[candidates.police_reference_year.eq(2016)
                                      & candidates.denominator_scenario.eq("tgpp_july_census2011")].groupby(
        ["survey_indicator", "survey_recall_period"], as_index=False).agg(
            covered_states=("survey_estimate_pct", "count"), state_universe=("state_id", "size"),
            verified_uncertainty=("survey_uncertainty_available", lambda x: int(x.eq(True).sum())))
    survey_metadata = pd.concat([lifetime, past_year], ignore_index=True).drop_duplicates(
        ["survey_indicator", "recall_period"])[["survey_indicator", "recall_period", "indicator_definition",
                                                "population_universe", "survey_reference_period"]].rename(
        columns={"recall_period": "survey_recall_period"})
    survey_inventory = survey_inventory.merge(survey_metadata, on=["survey_indicator", "survey_recall_period"],
                                              how="left", validate="one_to_one")
    survey_inventory["domestic_violence_weight"] = "d005"
    survey_inventory["reference"] = survey_inventory.survey_recall_period.map({
        "ever": "https://dhsprogram.com/pubs/pdf/FR339/FR339.pdf#page=623",
        "past_12_months": "https://dhsprogram.com/publications/publication-FR338-DHS-Final-Reports.cfm"})
    save(survey_inventory, out / "tables/state_indicator_inventory.csv")
    multi = candidates.loc[candidates.survey_indicator.eq("physical") & candidates.survey_recall_period.eq("ever")]
    windows = []
    for years in ((2015, 2016), (2014, 2015, 2016)):
        rows = (multi.loc[multi.police_reference_year.isin(years)]
                .groupby(["state_id", "denominator_scenario"], as_index=False).agg(
                    exposures_present=("female_population_exposure", "count"),
                    observations=("registered_cases", "count"), registered_cases=("registered_cases", "sum"),
                    female_person_year_exposure=("female_population_exposure", "sum"),
                    district_difference_present=("source_reconciliation_status", lambda x: x.eq("state_series_differs_from_district").any())))
        rows = rows.loc[rows.observations.eq(len(years))].copy()
        rows.loc[~rows.exposures_present.eq(len(years)), "female_person_year_exposure"] = pd.NA
        rows["annualised_registrations_per_100k"] = rows.registered_cases.mul(100_000).div(rows.female_person_year_exposure)
        windows.append(rows.assign(police_window=f"{years[0]}–{years[-1]}", candidate_eligible=False))
    save(pd.concat(windows, ignore_index=True), out / "datasets/state_police_window_candidates.csv")
    spatial, overlaps = dissolve_candidates(sources["geometry"], master)
    district = pd.read_parquet(sources["district_panel"])
    crosswalk = pd.read_csv(sources["district_crosswalk"], dtype={"district_id": str})
    coverage = audit_conservation(crosswalk, district)
    for name, frame in {
        "state_master": master, "state_survey_candidates": pd.concat([lifetime, past_year], ignore_index=True),
        "state_survey_lifetime": lifetime,
        "state_survey_past_year": past_year, "state_police_counts": police,
        "state_exposure_candidates": exposure, "state_analysis_candidates": candidates,
        "state_police_rates_2016": candidates.loc[candidates.survey_indicator.eq("physical")
                                                & candidates.survey_recall_period.eq("ever")
                                                & candidates.police_reference_year.eq(2016),
                                                ["state_id", "registered_cases", "police_reference_year",
                                                 "female_population_exposure", "denominator_vintage",
                                                 "denominator_scenario", "registration_rate_per_100k"]],
    }.items():
        save(frame, out / f"datasets/{name}.csv")
    save(candidates, out / "datasets/state_analysis_candidates.parquet")
    geom_path = out / "spatial/state_boundaries_candidate.gpkg"
    geom_path.parent.mkdir(parents=True, exist_ok=True)
    spatial.to_file(geom_path, layer="candidate_state_outlines", driver="GPKG", index=False)
    save(overlaps, out / "spatial/state_boundary_overlaps.csv")
    graph_geo = spatial.rename(columns={"state_id": "district_id"})
    graph = weights(graph_geo, 4)
    neighbours, connection = neighbour_diagnostics(graph_geo.district_id, graph)
    save(neighbours.rename(columns={"district_id": "state_id"}), out / "spatial/state_neighbours.csv")
    save(graph, out / "spatial/state_edges.csv")
    save(master.assign(polygon_available=master.state_id.isin(spatial.state_id)),
         out / "audits/state_geography_crosswalk.csv")
    save(coverage, out / "audits/district_case_count_conservation.csv")
    save(police.groupby("release_year", as_index=False).agg(
        state_units=("state_id", "size"), official_cases=("registered_cases", "sum"),
        workbook_cases=("printed_subtotal", "sum"), official_minus_workbook=("official_minus_district_cases", "sum")),
        out / "audits/state_national_reconciliation.csv")
    stages.extend(["published survey table independently verified", "state police counts reconciled",
                   "state exposures checked", "state geometry and feasibility tables generated",
                   "historical district counts conserved"])
    gate = dict(engineering_status="validated_feasibility", scientific_status="blocked",
                recommended_research_path="Plan D1 feasibility first; Plan D2 descriptive fallback for joint review",
                geographic_scope=None, survey_indicator=None, survey_recall_period=None, police_window=None,
                exposure_definition=None, uncertainty_method=None,
                coverage_status={"state_lifetime_units": lifetime.state_id.nunique(),
                                 "state_past_year_units": past_year.state_id.nunique(),
                                 "tabular_state_units": len(master), "candidate_state_polygons": len(spatial),
                                 "verified_districts": int(coverage.districts_with_verified_rows.min()),
                                 "verified_police_cases": int(coverage.verified_cases.sum()),
                                 "source_police_cases": int(coverage.source_cases.sum())},
                statistical_analysis_status="synthetic_only", modelling_release_status="held",
                critical_validations={"geography": False, "coverage": False, "recall": False,
                                      "exposure": False, "uncertainty": False, "reconciliation": False},
                outstanding_blockers=["state past-year UT gaps and unresolved exact-indicator design uncertainty",
                                      "historical state outline validation and selected spatial graph pending",
                                      "sparse selected historical district coverage",
                                      "recall and eligible-population mismatch",
                                      "undecided exposure and police window",
                                      "state and national report lifetime companion values differ in some cells",
                                      "unresolved Bihar 2015 and survey labels"],
                researcher_1_approval=None, researcher_2_approval=None, supervisor_approval=None,
                approval_evidence=None, state_connectivity=connection)
    return gate, sources, geom_path, master, candidates, spatial, neighbours, coverage, district


def run(config_path, mode):
    start = perf_counter()
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    out = Path(config["outputs"])
    out.mkdir(parents=True, exist_ok=True)
    stages, results, inputs = [], {}, {}

    def save(frame, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix == ".parquet":
            frame.to_parquet(path, index=False)
        else:
            frame.to_csv(path, index=False, lineterminator="\n")
        results[path.as_posix()] = {"sha256": checksum(path), "rows": len(frame), "columns": list(frame.columns)}

    checked = None
    if mode != "synthetic":
        checked = verify_day3(Path(config["baseline"]))
        stages.append("Day 3 verified")
        if mode == "validate":
            print(json.dumps(checked, indent=2))
            return
        (gate, sources, geom_path, master, candidates, geometry,
         neighbours, coverage, district) = feasibility(config, out, save, stages)
        inputs = {value.as_posix(): checksum(value) for value in sources.values()}
        results[geom_path.as_posix()] = {"sha256": checksum(geom_path), "rows": len(geometry),
                                        "columns": list(geometry.columns)}
        (out / "scientific_gate.json").write_text(json.dumps(gate, indent=2) + "\n", encoding="utf-8")
    synthetic = synthetic_workflow(config["seed"], config["permutations"])
    for name, table in synthetic.items():
        save(table, out / f"synthetic/{name}.csv")
    stages.append("synthetic rank, uncertainty, Moran and grouped baselines completed")
    if mode != "synthetic":
        from src.visualization.day4_figures import build_figures
        build_figures(out, save, master, candidates, geometry, neighbours, coverage, district, synthetic)
        for path in [out / "scientific_gate.json", out / "figure_register.md", *sorted((out / "figures").glob("*"))]:
            if path.suffix in {".json", ".md", ".png", ".svg"}:
                results[path.as_posix()] = {"sha256": checksum(path), "bytes": path.stat().st_size}
        stages.append("private figures and figure register generated")
    execution = dict(generated_at=datetime.now(timezone.utc).isoformat(), python=sys.version.split()[0],
                     elapsed_seconds=perf_counter()-start, mode=mode, seed=config["seed"],
                     permutations=config["permutations"], day3_hash_checks=checked, inputs=inputs, outputs=results,
                     configuration_sha256=checksum(config_path), stages=stages)
    (out / ("synthetic_manifest.json" if mode == "synthetic" else "run_manifest.json")).write_text(
        json.dumps(execution, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(gate["coverage_status"] if mode != "synthetic" else {"synthetic_units": len(synthetic["inputs"])},
                     indent=2))


def approved_analysis(approval_path, dataset_path, output_path):
    approval = checked_release(approval_path, dataset_path)
    if output_path is None or not output_path.resolve().is_relative_to((ROOT / "private_outputs/day4").resolve()):
        raise PermissionError("Approved analysis requires an explicit private output path")
    data = pd.read_csv(dataset_path, dtype={"geo_id": str}).set_index("geo_id", drop=False)
    validate_approved_rows(data, approval)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    ranks_and_quadrants(data.survey_estimate_pct, data.registration_rate_per_100k, approval=approval).to_csv(output_path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("configs/day4.yaml"))
    parser.add_argument("--offline", action="store_true", help="All runner modes use validated local files")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--feasibility", action="store_true")
    modes.add_argument("--validate-only", action="store_true")
    modes.add_argument("--synthetic", action="store_true")
    modes.add_argument("--approved-analysis", action="store_true")
    parser.add_argument("--approval", type=Path)
    parser.add_argument("--approved-input", type=Path)
    parser.add_argument("--approved-output", type=Path)
    args = parser.parse_args()
    try:
        if args.approved_analysis:
            approved_analysis(args.approval, args.approved_input, args.approved_output)
        else:
            mode = "validate" if args.validate_only else "synthetic" if args.synthetic else "feasibility"
            run(args.config, mode)
    except PermissionError as error:
        print(f"Analysis held: {error}", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
