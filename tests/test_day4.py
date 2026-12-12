import json
from pathlib import Path
import subprocess

import numpy as np
import pandas as pd
import pytest

from src.acquisition.download_datasets import checksum
from src.analysis.descriptive import ranks_and_quadrants, synthetic_uncertainty
from src.analysis.moran import benjamini_hochberg, moran_permutation
from src.analysis.scientific_gate import APPROVALS, DECISIONS, VALIDATIONS, checked_release, validate_approved_rows
from src.analysis.synthetic_baselines import grouped_baselines
from src.preprocessing.state_exposure import projection_values, registration_rates
from src.preprocessing.state_geography import attach_state, build_state_master
from src.preprocessing.state_merge import build_candidates
from src.preprocessing.state_survey import classify_past_year, lifetime_table, state_past_year_table


def test_historical_state_identifiers():
    master = build_state_master(pd.DataFrame({"state_code_2011": ["01", "07", "25", "26", "28"],
                                             "state_name": ["JAMMU & KASHMIR", "NCT OF DELHI", "DAMAN & DIU",
                                                            "DADRA & NAGAR HAVELI", "ANDHRA PRADESH"]}))
    assert set(master.loc[master.geometry_status.str.contains("2014"), "state_id"]) == {"S28", "S36"}
    assert attach_state(pd.DataFrame({"source": ["D & N Haveli", "Delhi UT"]}), master, "source").state_id.tolist() == ["S26", "S07"]
    with pytest.raises(ValueError, match="Unknown historical"):
        attach_state(pd.DataFrame({"source": ["Dadra and Nagar Haveli and Daman and Diu"]}), master, "source")


def test_duplicate_state_master_fails():
    fake = pd.DataFrame({"state_code_2011": ["02", "02"], "state_name": ["Province A", "Province B"]})
    with pytest.raises(ValueError, match="unique"):
        build_state_master(fake)


def test_survey_extract_verifies_rows_and_false_zeros():
    row = "Place A 1.0 2.0 0.0 2.0 2.0"
    text = f"Table 16.13\never experienced\n{row}"
    assert lifetime_table(text)["Place A"][2] == 0
    with pytest.raises(ValueError, match="Duplicate"):
        lifetime_table(f"{text}\n{row}")
    assert classify_past_year(pd.DataFrame([[1, np.nan], [0, 3], [0, 4], [np.nan, 2]])).tolist() == [True, False, pd.NA, True]


def test_state_survey_past_year_uses_combined_column():
    labels = ["emotional", "physical", "sexual", "physical and/or sexual", "physical and/or sexual and/or emotional"]
    body = "\n".join(f"Any form of {label} violence 9.1 1.2 3.2 4.5" for label in labels)
    text = "Table 97 Forms of spousal violence in the past 12 months Often Sometimes most recent husband\n"
    table, records, published_n = state_past_year_table(text + body + "\nNumber of ever-married women 510 510 510 510")
    assert (table, published_n, records["physical"]) == ("97", 510, (9.1, 4.5))
    with pytest.raises(ValueError, match="Missing past-year"):
        state_past_year_table(text + body.replace("sexual violence", "different outcome"))


@pytest.mark.parametrize("order", [False, True])
def test_projection_rows_are_pinned_to_columns(order):
    values = "9 4 5 8 3 4 7 4 3" if not order else "9 4 5 7 4 3\n8 3 4"
    raw = f"Projected Total Population by Sex as on 1st July\n2016\n{values}\n2017 1 1 1"
    assert projection_values(raw, 2016, 3, order) == [5, 4, 3]
    with pytest.raises(ValueError, match="width"):
        projection_values(raw, 2016, 2)


def test_rates_preserve_true_zero_and_missing():
    cases = pd.Series([0, 5, pd.NA], dtype="Int64")
    people = pd.Series([10_000, 50_000, pd.NA], dtype="Int64")
    assert registration_rates(cases, people).tolist() == [0, 10, pd.NA]
    with pytest.raises(ValueError, match="positive"):
        registration_rates(cases, pd.Series([0, 50_000, pd.NA], dtype="Int64"))


def test_candidate_dimensions_and_recall_hold():
    master = pd.DataFrame({"state_id": ["S01"], "geometry_status": ["2011_state_dissolve_candidate"]})
    lifetime = pd.DataFrame({"state_id": ["S01"], "survey_indicator": ["physical"], "estimate_pct": [0.0],
                            "population_universe": ["synthetic"], "uncertainty_available": [False]})
    police = pd.DataFrame({"state_id": ["S01"], "release_year": [2016], "registered_cases": [11],
                           "reconciliation_status": ["agrees"]})
    exposure = pd.DataFrame({"state_id": ["S01"], "police_reference_year": [2016], "denominator_scenario": ["a"],
                             "female_population_exposure": [100_000], "denominator_vintage": ["invented"]})
    table = build_candidates(master, lifetime, lifetime.iloc[:0], police, exposure)
    assert len(table) == 10 and table.candidate_eligible.eq(False).all()
    physical = table.loc[table.survey_indicator.eq("physical")].set_index("survey_recall_period")
    assert physical.loc["ever", "survey_estimate_pct"] == 0
    assert physical.loc["ever", "exclusion_reason"].startswith("lifetime")
    assert pd.isna(physical.loc["past_12_months", "survey_estimate_pct"])
    with pytest.raises(pd.errors.MergeError):
        build_candidates(master, pd.concat([lifetime, lifetime]), lifetime.iloc[:0], police, exposure)


def test_scientific_gate_before_input_read_and_pinned_release(tmp_path):
    approval_path = tmp_path / "approval.json"
    dataset = tmp_path / "fixture.csv"
    approval_path.write_text(json.dumps({"scientific_status": "blocked"}))
    with pytest.raises(PermissionError):
        checked_release(approval_path, dataset)
    dataset.write_text("geo_id\nG1\n")
    written = {"scientific_status": "approved", "modelling_release_status": "approved",
               **dict.fromkeys(APPROVALS, "approved"), **dict.fromkeys(DECISIONS, "fixture"),
               "approval_evidence": dict.fromkeys(APPROVALS, "test-only fixture"),
               "critical_validations": dict.fromkeys(VALIDATIONS, True), "dataset_sha256": checksum(dataset)}
    approval_path.write_text(json.dumps(written))
    assert checked_release(approval_path, dataset) == written
    with pytest.raises(PermissionError, match="eligible"):
        validate_approved_rows(pd.DataFrame({"geo_id": ["G1"], "candidate_eligible": [False]}), written)
    dataset.write_text("geo_id\nG2\n")
    with pytest.raises(PermissionError, match="digest"):
        checked_release(approval_path, dataset)


def test_rank_direction_threshold_ties_and_missing():
    survey, police = pd.Series([1., 2., 2., 3.]), pd.Series([4., 3., 1., 2.])
    ranks = ranks_and_quadrants(survey, police, synthetic=True)
    assert ranks.discordance.tolist() == [-.75, -.125, .375, .5]
    assert ranks.quadrant.iloc[1] == "survey_high_registration_high"
    with pytest.raises(PermissionError):
        ranks_and_quadrants(survey, police)
    with pytest.raises(ValueError):
        ranks_and_quadrants(survey.where(survey.gt(1)), police, synthetic=True)


def test_seeded_uncertainty_is_repeatable():
    a = pd.Series([1., 4., 2., 3.])
    b = pd.Series([1., 2., 3., 4.])
    args = a, a-.5, a+.5, b, b[::-1].reset_index(drop=True), 12, 18
    pd.testing.assert_frame_equal(synthetic_uncertainty(*args), synthetic_uncertainty(*args))


def test_spatial_permutation_alignment_islands_and_fdr():
    edges = pd.DataFrame({"source": list("ABBC"), "target": list("BACB")})
    values = pd.Series([0., 1., 2., 20.], index=list("ABCD"))
    stats, local = moran_permutation(values, edges, 29, 4, synthetic=True)
    assert stats["moran_i"] == pytest.approx(0) and stats["islands"] == 1
    assert local.loc["D"].isna().all()
    assert moran_permutation(values, edges, 29, 4, synthetic=True)[0] == stats
    assert benjamini_hochberg([.01, .04, .03]).tolist() == pytest.approx([.03, .04, .04])
    for broken in ({"source": ["A"], "target": ["A"]}, {"source": ["A"], "target": ["Z"]}):
        with pytest.raises(ValueError, match="aligned"):
            moran_permutation(values, pd.DataFrame(broken), 19, 4, synthetic=True)


def test_grouped_training_ignores_held_fold_and_rejects_leakage():
    data = pd.DataFrame({"geo_id": list("abcdef"), "group": list("AABBCC"), "target": [0., 1., 2., 3., 4., 5.],
                         "context_1": [np.nan, 10., 2., 3., 4., 5.], "survey_rank": np.arange(6)})
    result, metrics = grouped_baselines(data, "target", "group", ["context_1"], synthetic=True)
    altered = data.copy()
    altered.loc[1, "context_1"] = 100_000
    changed, _ = grouped_baselines(altered, "target", "group", ["context_1"], synthetic=True)
    assert changed.loc[changed.geo_id.eq("a"), "predicted"].tolist() == result.loc[result.geo_id.eq("a"), "predicted"].tolist()
    assert len(metrics) == 2
    pd.testing.assert_frame_equal(result, grouped_baselines(data, "target", "group", ["context_1"], synthetic=True)[0])
    with pytest.raises(ValueError, match="context"):
        grouped_baselines(data, "target", "group", ["survey_rank"], synthetic=True)


def test_release_notebooks_have_no_embedded_outputs():
    notebooks = sorted(Path("notebooks").glob("[01][0-9]_*.ipynb"))
    new = [p for p in notebooks if int(p.name.split("_")[0]) >= 8]
    assert len(new) == 4
    for path in new:
        nb = json.loads(path.read_text(encoding="utf-8"))
        assert all(not cell.get("outputs") and cell.get("execution_count") is None for cell in nb["cells"])
        assert "private_outputs" not in path.read_text(encoding="utf-8")


def test_research_paths_ignored_by_git():
    prohibited = ["data/raw/example.pdf", "private_outputs/day4/figures/example.png", "data/crosswalk/sample.csv", "private_context/x.md"]
    result = subprocess.run(["git", "check-ignore", *prohibited], check=True, capture_output=True, text=True)
    assert result.stdout.splitlines() == prohibited
