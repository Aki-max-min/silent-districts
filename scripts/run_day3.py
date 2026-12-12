"""Verify the historical baseline and build private Day 3 diagnostics."""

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
from src.features.comparative_sensitivity import interval_rank_sensitivity, rank_discordance
from src.preprocessing.historical_crosswalk_review import apply_review, audit_conservation, review_queue
from src.preprocessing.merge_datasets import integrate
from src.preprocessing.validate_crosswalk import accepted_police, police_coverage
from src.spatial.prepare_geometries import prepare_geometries
from src.spatial.spatial_diagnostics import neighbour_diagnostics
from src.spatial.spatial_weights import weights
from src.visualization.source_eda import source_eda


def verify_baseline(manifest_path):
    m = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected = m["inputs"] | {path: value["sha256"] for path, value in m["outputs"].items()}
    changed = [path for path, digest in expected.items() if not Path(path).is_file() or checksum(Path(path)) != digest]
    if changed:
        raise ValueError(f"Day 2 input or artifact hash changed: {changed}")
    return m


def read_codes(path):
    return pd.read_csv(path, dtype={"district_id": str, "state_code_2011": str, "district_code_2011": str,
                                     "candidate_district_ids": str})


def synthetic_summary():
    survey = pd.Series([20., 20., 30., 10.], index=["01-001", "01-002", "02-010", "02-011"])
    police = pd.Series([3., 2., 1., 1.], index=survey.index)
    result = interval_rank_sensitivity(survey, survey - 2, survey + 3)
    result["rank_discordance"] = rank_discordance(survey, police, synthetic=True)
    return result.rename_axis("synthetic_id").reset_index()


def gate_summary(config, candidate, coverage):
    priority = candidate.loc[candidate.window.eq(str(config["priority_year"]))]
    included = priority.loc[priority.candidate_eligible]
    if priority.empty or not priority.district_id.is_unique:
        raise ValueError("Scientific gate requires one candidate row per district in the priority window")
    return dict(engineering_status="diagnostics_validated", scientific_status="blocked",
                approval_status="pending_both_researchers_and_supervisor",
                recommended_research_path="evaluate_state_level_plan_d_for_joint_review",
                modelling_release_status="held_synthetic_workflows_only",
                priority_year=config["priority_year"], eligible_districts=len(included),
                census_districts=len(priority), represented_states_uts=int(included.state_name.nunique()),
                female_population_coverage_pct=float(100 * included.female_population_2011.sum()
                                                     / priority.female_population_2011.sum()),
                state_uts=sorted(included.state_name.unique().tolist()),
                priorities=["documented district equivalence", "coverage and geographic selection",
                            "approved historical exposure", "approved comparative definition"],
                approval_fields={name: config[name] for name in ("coverage_approval", "scope_approval",
                                                                "comparison_approval", "exposure_approval")},
                case_coverage=coverage[["release_year", "source_cases", "verified_cases", "case_coverage_pct"]]
                .to_dict("records"))


def run(config_path, source_only=False):
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    baseline_path = Path(config["baseline_manifest"])
    baseline = verify_baseline(baseline_path)
    out = Path(config["outputs"])
    out.mkdir(parents=True, exist_ok=True)
    receipt = out / "acquisition_manifest.json"
    additional_inputs = {}
    if receipt.is_file():
        for record in json.loads(receipt.read_text(encoding="utf-8")):
            if record["status"] == "validated_pdf":
                path = Path(record["path"])
                if not path.is_file() or checksum(path) != record["sha256"]:
                    raise ValueError(f"Day 3 acquisition hash changed: {path}")
                additional_inputs[path.as_posix()] = record["sha256"]
    outputs = {}

    def save(frame, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix == ".parquet":
            frame.to_parquet(path, index=False)
        else:
            frame.to_csv(path, index=False, lineterminator="\n")
        outputs[path.as_posix()] = dict(sha256=checksum(path), rows=len(frame), columns=list(frame.columns))

    audits, spatial = out / "audits", out / "spatial"
    master = read_codes("data/interim/census/district_master_2011.csv")
    iips = read_codes("data/interim/iips/iips_ipv_2015_16_clean.csv")
    survey_links = read_codes("data/crosswalk/iips_to_census_2011.csv")
    police = read_codes("data/crosswalk/ncrb_to_census_2011.csv")
    annual = pd.read_csv("private_outputs/day2/audits/ncrb_reconciliation_by_year.csv")
    geo, geometry_audit = prepare_geometries("data/interim/boundaries/district_boundaries_2011_clean.gpkg", master)
    rules_path = Path(config["history_rules"])
    if not rules_path.is_file():
        rules_path = Path("configs/historical_crosswalk_rules.example.yaml")
    rules = yaml.safe_load(rules_path.read_text(encoding="utf-8"))
    updated, evidence, changes = apply_review(police, master, rules["historical_review"])
    if not evidence.empty:
        evidence["state_code_2011"] = evidence.district_id.map(master.set_index("district_id").state_code_2011)
    units = accepted_police(updated, master)
    save(evidence, audits / "historical_evidence_register.csv")
    save(changes, audits / "crosswalk_changes.csv")
    priority = review_queue(updated, config["priority_year"])
    save(priority, audits / "prioritised_jurisdiction_review.csv")
    save(priority, audits / "unresolved_jurisdictions.csv")
    save(updated, audits / "ncrb_crosswalk_reviewed.csv")
    held_labels = survey_links.loc[survey_links.district_id.isna()].copy()
    held_labels["decision"] = "held_printed_labels_conflict"
    held_labels["independent_reference"] = "Srivastava et al. appendix Table A1 and Census 2011 PCA"
    held_labels["source_confirmation"] = "IIPS and appendix Table A2 reproduce the printed conflict"
    save(held_labels, audits / "iips_label_review.csv")
    panel = pd.read_parquet("data/processed/district_year_panel_2014_2016.parquet")
    candidate = read_codes("data/processed/analysis_ready_candidates.csv")
    if not changes.empty:
        day2 = yaml.safe_load(Path("configs/preprocessing.yaml").read_text(encoding="utf-8"))
        rebuilt_panel, _, rebuilt_candidates = integrate(master, iips, survey_links, units, geo,
                                                         day2["historical_years"], day2["windows"],
                                                         day2["case_rate_scale"])
        panel = rebuilt_panel.merge(panel[["district_id", "release_year", "source_reconciliation_flag"]],
                                   on=["district_id", "release_year"], validate="one_to_one")
        candidate = rebuilt_candidates.merge(
            candidate[["district_id", "window", "source_reconciliation_flag", "window_includes_2015"]],
            on=["district_id", "window"], validate="one_to_one")
    conserved = audit_conservation(updated, panel)
    if not changes.empty:
        save(panel, out / "datasets/district_year_panel_2014_2016.parquet")
        save(candidate, out / "datasets/analysis_ready_candidates.csv")
    save(conserved, audits / "case_count_conservation.csv")
    save(police_coverage(updated, ["release_year"]), audits / "crosswalk_coverage_by_year.csv")
    save(police_coverage(updated, ["release_year", "state_raw"]), audits / "crosswalk_coverage_by_state.csv")
    save(geometry_audit, spatial / "geometry_validation.csv")
    edges = weights(geo, config["nearest_neighbours"])
    neighbours, diagnostics = neighbour_diagnostics(geo.district_id, edges)
    save(edges, spatial / "adjacency_edges.csv")
    save(neighbours, spatial / "neighbour_summary.csv")
    (spatial / "adjacency_diagnostics.json").write_text(json.dumps(diagnostics, indent=2) + "\n", encoding="utf-8")
    gate = gate_summary(config, candidate, conserved)
    (out / "scientific_gate.json").write_text(json.dumps(gate, indent=2) + "\n", encoding="utf-8")
    source_eda(out, master, iips, updated, candidate, geo, neighbours, conserved, annual, save)
    if not source_only:
        save(synthetic_summary(), out / "tables/synthetic_comparative_workflow.csv")
    result = dict(generated_at=datetime.now(timezone.utc).isoformat(), python=sys.version.split()[0],
                  dependencies={key: version(key) for key in ("pandas", "geopandas", "shapely", "scipy",
                                                              "pyproj", "matplotlib", "pyarrow")},
                  baseline_manifest_sha256=checksum(baseline_path),
                  day2_verified_inputs=len(baseline["inputs"]), day2_verified_outputs=len(baseline["outputs"]),
                  configuration={p.as_posix(): checksum(p) for p in (config_path, rules_path)},
                  inputs=baseline["inputs"] | additional_inputs, required_day2_outputs=baseline["outputs"],
                  gate=gate, spatial=diagnostics, mapping_changes=len(changes), outputs=outputs)
    (out / "run_manifest.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(dict(districts=gate["eligible_districts"], changes=len(changes), gate=gate["scientific_status"],
                          spatial=diagnostics), indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("configs/day3.yaml"))
    parser.add_argument("--source-eda-only", action="store_true", help="Omit the synthetic workflow table")
    parser.add_argument("--synthetic", action="store_true", help="Print the synthetic rank example only")
    parser.add_argument("--offline", "--skip-downloads", action="store_true",
                        help="Local pipeline. Optional source acquisition is performed independently")
    args = parser.parse_args()
    if args.synthetic:
        print(synthetic_summary().to_string(index=False))
    else:
        run(args.config, args.source_eda_only)


if __name__ == "__main__":
    main()
