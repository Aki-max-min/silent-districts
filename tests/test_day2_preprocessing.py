"""Synthetic regressions for the historical preprocessing contracts."""

import geopandas as gpd
import pandas as pd
import pytest
from openpyxl import Workbook
from shapely.geometry import Polygon

from src.preprocessing.clean_boundaries import clean_boundaries
from src.preprocessing.clean_census import district_records
from src.preprocessing.clean_iips_ipv import KINDS, validate_iips
from src.preprocessing.clean_ncrb import classify_count, clean_workbook
from src.preprocessing.district_crosswalk import build_police_crosswalk, suggest
from src.preprocessing.district_master import district_master
from src.preprocessing.merge_datasets import integrate
from src.preprocessing.reconcile_ncrb import reconcile
from src.preprocessing.validate_crosswalk import accepted_police


@pytest.mark.parametrize(("raw", "expected"), [(0, (0, "numeric")), (None, (None, "missing")),
                                              ("*", (None, "source_flag")), ("1,247", (1247, "numeric")),
                                              (-1, (None, "invalid_count")), ("NA", (None, "source_na"))])
def test_count_keeps_zero_and_source_flags(raw, expected):
    assert classify_count(raw) == expected


def test_workbook_roles_and_reconciliation(tmp_path):
    path = tmp_path / "report.xlsx"
    book = Workbook()
    worksheet = book.active
    for row in [["Annual report 2015"], ["SL", "District"], [None, None, "Cruelty by Husband or his Relatives"],
                ["State: Sample"], [1, "Unit A", 0], [2, "Unit B", 7], [3, "Total District(s)", 7],
                [None, None], ["Note: Sample only"]]:
        worksheet.append(row)
    book.save(path)
    rows, extra = clean_workbook(path, 2015, 3)
    section, annual = reconcile(rows, {2015: 9})
    assert not extra
    assert rows.record_type.tolist() == ["header"] * 3 + [
        "state_heading", "police_unit", "police_unit", "state_subtotal", "blank", "metadata"]
    assert section.iloc[0].difference == 0
    assert annual.iloc[0].printed_minus_published == -2
    with pytest.raises(ValueError, match="Unexpected cruelty header"):
        clean_workbook(path, 2015, 2)


def test_published_out_of_range_bound_is_retained_but_reversed_bound_fails():
    row = {"state_raw": "State", "district_raw": "One"}
    for kind in KINDS:
        row.update({f"{kind}_estimate_pct": 1, f"{kind}_lower_pct": -0.1, f"{kind}_upper_pct": 2})
    data = pd.DataFrame([row])
    validate_iips(data, 1)
    with pytest.raises(ValueError, match="Invalid published interval"):
        validate_iips(data.assign(sexual_lower_pct=1.1), 1)
    with pytest.raises(ValueError, match="Duplicate"):
        validate_iips(pd.concat([data, data]), 2)


def test_name_match_is_candidate_only():
    master = district_master(pd.DataFrame({"state_name": ["One"], "district_name": ["Same"],
                                           "district_id": ["01-001"]}), {})
    rules = {"fuzzy_review_minimum": 70}
    units = pd.DataFrame([{"source_record_id": "2015:5", "release_year": 2015, "state_raw": "One",
                          "police_unit_raw": "Same", "police_unit_type": "district_like_unverified",
                          "cruelty_case_count": 1, "duplicate_label": False, "count_flag": "numeric"}])
    out = build_police_crosswalk(units, master, rules)
    assert out.iloc[0].match_method == "exact_name"
    assert out.iloc[0].candidate_district_ids == "01-001"
    assert accepted_police(out, master).empty
    assert suggest("Other", "Same", {"one": {"same": ["01-001"]}}, {}, 70)[0] == "unmatched"
    with pytest.raises(ValueError, match="allocated"):
        accepted_police(pd.concat([out, out]), master)


def test_reviewed_mapping_and_complete_window():
    master = pd.DataFrame({"district_id": ["01-001"], "female_population_2011": [10_000]})
    survey = pd.DataFrame({"iips_row_id": [1], "physical_estimate_pct": [10]})
    links = pd.DataFrame({"district_id": ["01-001"], "iips_row_id": [1], "match_method": ["exact_name"]})
    police = pd.DataFrame({"district_id": ["01-001", "01-001"], "release_year": [2015, 2015],
                           "source_record_id": ["a", "b"], "cruelty_case_count": [0, 2],
                           "status": ["verified", "verified"], "relationship": ["many_to_one", "many_to_one"],
                           "evidence": ["review", "review"]})
    reviewed = accepted_police(police, master)
    panel, _, candidates = integrate(master, survey, links, reviewed, master, [2015, 2016],
                                      [[2015], [2015, 2016]], 100_000)
    assert panel.iloc[0].police_case_count == 2
    assert panel.iloc[0].registration_rate_per_100k_2011_females_sensitivity == 20
    assert pd.isna(panel.iloc[1].police_case_count)
    assert candidates.candidate_eligible.tolist() == [True, False]
    assert pd.isna(candidates.iloc[1].police_case_count)
    with pytest.raises(ValueError, match="invalid key"):
        accepted_police(police.assign(district_id="missing"), master)


def test_boundary_repair_and_unmatched_features(tmp_path):
    invalid = Polygon([(0, 0), (1, 1), (0, 1), (1, 0), (0, 0)])
    path = tmp_path / "boundaries.gpkg"
    geo = gpd.GeoDataFrame({"censuscode": [1, 2], "ST_CEN_CD": [1, 1]},
                           geometry=[invalid, invalid], crs="EPSG:4326")
    geo.to_file(path, index=False)
    master = pd.DataFrame({"district_id": ["01-001"], "state_code_2011": ["01"],
                           "district_code_2011": ["001"], "district_name": ["Example"]})
    output, audit = clean_boundaries(path, master)
    assert not audit.valid_before.any()
    assert audit.valid_after.all()
    assert output.district_id.tolist() == ["01-001"]


def test_census_filters_aggregates_and_uses_age_eligible_literacy():
    fields = dict(State="01", District="001", Name="Example", TOT_P=200, TOT_F=100, F_06=10,
                  F_LIT=45, TOT_WORK_F=30, No_HH=40, P_SC=10, P_ST=20, Level="DISTRICT", TRU="Total")
    pca = pd.DataFrame([dict(fields, District="000", Name="State", Level="STATE"), fields,
                        dict(fields, TRU="Urban", TOT_P=50), dict(fields, TRU="Rural", TOT_P=150)])
    area = pd.DataFrame([dict(State="01", District="001", area_female_population=100, area_km2=2,
                              area_source_value=2)])
    cleaned = district_records(pca, area, 1).iloc[0]
    assert cleaned.district_id == "01-001"
    assert cleaned.female_literacy_age7plus_pct == 50
    assert cleaned.female_workers_all_ages_pct == 30
    assert cleaned.urbanisation_pct == 25
    assert cleaned.population_density_persons_km2 == 100
    with pytest.raises(ValueError, match="female population disagree"):
        district_records(pca, area.assign(area_female_population=101), 1)
