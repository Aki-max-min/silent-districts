"""Synthetic checks for review, gate, manifest and spatial calculations."""

import json
from pathlib import Path
import subprocess

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

from scripts.run_day3 import synthetic_summary, verify_baseline
from src.acquisition.download_datasets import checksum
from src.features.comparative_sensitivity import interval_rank_sensitivity, rank_discordance, validate_predictor_names
from src.preprocessing.historical_crosswalk_review import apply_review, audit_conservation, review_queue
from src.spatial.spatial_diagnostics import moran_diagnostics, neighbour_diagnostics
from src.spatial.spatial_weights import weights


@pytest.fixture
def historical_fixture():
    master = pd.DataFrame({"district_id": ["01-001", "01-002"]})
    rows = pd.DataFrame({
        "source_record_id": ["2016:1", "2016:2"], "state_raw": ["State", "State"], "police_unit_raw": ["A", "B"],
        "release_year": [2016, 2016], "status": ["candidate_only", "candidate_only"],
        "district_id": pd.Series([None, None], dtype="string"), "cruelty_case_count": [0, 10],
        "relationship": [None, None], "evidence": [None, None], "match_method": ["exact_name", "exact_name"]})
    rule = dict(source_record_id="2016:1", state_raw="State", police_unit_raw="A", district_id="01-001",
                reviewer_status="evidence_verified", relationship="one_to_one", geographic_coverage="complete",
                effective_from="2016-01-01", effective_to="2016-12-31", evidence_url="https://example.org/gazette",
                title="Synthetic gazette", locator="Page 1", summary="Synthetic evidence", reason="Whole district")
    return master, rows, rule


def test_review_preserves_verified_zero_and_conserves_counts(historical_fixture):
    master, rows, rule = historical_fixture
    updated, _, changes = apply_review(rows, master, [rule])
    assert rows.status.eq("candidate_only").all()
    assert updated.loc[0, "district_id"] == "01-001"
    assert changes.cases.tolist() == [0]
    panel = pd.DataFrame({"release_year": [2016], "police_case_count": [0]})
    assert audit_conservation(updated, panel).iloc[0].unaccounted_cases == 0
    assert review_queue(updated, 2016).source_record_id.tolist() == ["2016:2"]
    with pytest.raises(ValueError, match="conservation"):
        audit_conservation(updated, panel.assign(police_case_count=1))


@pytest.mark.parametrize("change", [{"geographic_coverage": "partial"}, {"effective_to": "2016-06-30"},
                                     {"evidence_url": "http://example.org"}, {"locator": ""}])
def test_review_rejects_inadequate_evidence(historical_fixture, change):
    master, rows, rule = historical_fixture
    with pytest.raises(ValueError, match="jurisdiction evidence"):
        apply_review(rows, master, [rule | change])


def test_duplicate_and_many_to_one(historical_fixture):
    master, rows, rule = historical_fixture
    with pytest.raises(ValueError, match="Duplicate source"):
        apply_review(pd.concat([rows, rows]), master, [rule])
    group = rule | {"relationship": "many_to_one", "nonoverlap_evidence": "Same synthetic coverage reference"}
    with pytest.raises(ValueError, match="non-overlapping"):
        apply_review(rows, master, [group])
    second = group | {"source_record_id": "2016:2", "police_unit_raw": "B"}
    result, _, _ = apply_review(rows, master, [group, second])
    assert result.district_id.tolist() == ["01-001", "01-001"]
    assert result.cruelty_case_count.sum() == 10


def test_ties_scientific_gate_and_bound_preservation():
    a = pd.Series([10., 10., 20.], index=["01-001", "01-002", "01-003"])
    b = pd.Series([3., 2., 1.], index=a.index)
    with pytest.raises(PermissionError):
        rank_discordance(a, b, gate={"modelling_release_status": "held_synthetic_workflows_only"})
    assert rank_discordance(a, b, synthetic=True).tolist() == pytest.approx([-.5, -1/6, 2/3])
    low = a - 11
    audit = interval_rank_sensitivity(a, low, a + 1)
    assert audit.published_width_pct_points.eq(12).all() and low.iloc[0] == -1
    assert len(synthetic_summary()) == 4


@pytest.mark.parametrize("bad", ["nfhs5_education", "sexual_estimate_pct", "district_id", "cruelty_case_count_2022"])
def test_temporal_and_target_leakage_guard(bad):
    with pytest.raises(ValueError, match="leakage"):
        validate_predictor_names(["urbanisation_pct", bad])


def test_islands_and_weight_alignment():
    geo = gpd.GeoDataFrame({"district_id": ["01-001", "01-002", "01-003", "01-004"]},
                           geometry=[box(0, 0, 1, 1), box(1, 0, 2, 1), box(2, 1, 3, 2), box(8, 8, 9, 9)],
                           crs="EPSG:4326")
    edges = weights(geo, 1)
    summary, diagnostics = neighbour_diagnostics(geo.district_id, edges)
    assert diagnostics["queen"]["islands"] == 1 and diagnostics["rook"]["islands"] == 2
    assert not summary.loc[summary.scheme.eq("geodesic_knn"), "island"].any()
    values = pd.Series([1., 2., 3., 4.], index=geo.district_id)
    _, local = moran_diagnostics(values, edges[edges.scheme.eq("queen")])
    assert pd.isna(local["01-004"])
    with pytest.raises(ValueError, match="aligned"):
        moran_diagnostics(values.rename({"01-001": "other"}), edges[edges.scheme.eq("queen")])


def test_manifest_integrity(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = Path("source.txt")
    path.write_text("original", encoding="utf-8")
    manifest = Path("manifest.json")
    manifest.write_text(json.dumps({"inputs": {"source.txt": checksum(path)}, "outputs": {}}), encoding="utf-8")
    assert verify_baseline(manifest)["inputs"]
    path.write_text("altered", encoding="utf-8")
    with pytest.raises(ValueError, match="hash changed"):
        verify_baseline(manifest)


def test_git_privacy_patterns():
    paths = ["private_outputs/day3/handover/test.zip", "data/raw/secret.csv",
             "data/crosswalk/private.csv", "data/processed/panel.parquet"]
    result = subprocess.run(["git", "check-ignore", "--", *paths], text=True, capture_output=True, check=True)
    assert set(result.stdout.splitlines()) == set(paths)
