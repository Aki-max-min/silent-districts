"""Use temporary synthetic fixtures to exercise the acquisition contract."""

import json
from pathlib import Path
from zipfile import ZipFile

import pytest
import yaml
from openpyxl import Workbook

from src.acquisition import download_datasets as download
from src.acquisition.inspect_datasets import inspect_all, inspect_file


def configure(tmp_path):
    source = {
        "id": "example", "title": "Example", "publisher": "Fixture",
        "landing": "https://example.test/source", "category": "nfhs",
        "filename": "example.csv", "format": "csv", "urls": ["https://example.test/example.csv"],
    }
    config = {
        "paths": {"day1": "output", "raw": "raw"},
        "outputs": {
            "manifest": "manifest.json", "profiles": "profiles.json",
            "summary": "summary.csv", "inspection_report": "report.md",
        },
        "acquisition": {"retries": 0, "user_agent": "test"},
    }
    return source, config, tmp_path / "raw/nfhs/example.csv"


def test_repository_source_config():
    sources = download.load_sources(Path(__file__).resolve().parents[1] / "configs/data_sources.yaml")
    assert {f"ncrb_{year}" for year in range(2014, 2023)} <= {source["id"] for source in sources}


@pytest.mark.parametrize("filename", ["../bad.csv", "NUL.csv", "wrong.xlsx"])
def test_invalid_source_path(tmp_path, filename):
    source, _, _ = configure(tmp_path)
    path = tmp_path / "sources.yaml"
    path.write_text(yaml.safe_dump({"sources": [dict(source, filename=filename)]}))
    with pytest.raises(ValueError, match="Invalid or duplicate"):
        download.load_sources(path)


def test_duplicate_source(tmp_path):
    source, _, _ = configure(tmp_path)
    path = tmp_path / "sources.yaml"
    path.write_text(yaml.safe_dump({"sources": [source, source]}))
    with pytest.raises(ValueError, match="Invalid or duplicate"):
        download.load_sources(path)


@pytest.mark.parametrize("content", [b"<html>sign in</html>", b"state,district\nTest,One,extra\n"])
def test_invalid_csv(tmp_path, content):
    path = tmp_path / "wrong.csv"
    path.write_bytes(content)
    with pytest.raises(ValueError):
        download.validate_file(path, "csv")


def test_missing_source(tmp_path):
    source, config, path = configure(tmp_path)
    result = download.download_all(tmp_path, config, [source], offline=True)
    assert result["datasets"][0]["status"] == "offline_missing"
    assert result["datasets"][0]["sha256"] is None
    with pytest.raises(FileNotFoundError):
        inspect_file(path)


def test_download_manifest_and_cache(tmp_path, monkeypatch):
    source, config, path = configure(tmp_path)
    calls = []

    def fetch_fixture(session, url, path, source, settings):
        calls.append(url)
        path.write_text("state,district,rate\nTest,One,1\n", encoding="utf-8")
        download.validate_file(path, "csv")
        return url

    monkeypatch.setattr(download, "fetch", fetch_fixture)
    first = download.download_all(tmp_path, config, [source])
    second = download.download_all(tmp_path, config, [source])
    assert len(calls) == 1
    assert first["datasets"][0]["status"] == "downloaded"
    entry = second["datasets"][0]
    assert entry["status"] == "cached"
    assert entry["sha256"] == download.checksum(path)
    assert entry["size_bytes"] == path.stat().st_size
    assert entry["downloaded_at"] == first["datasets"][0]["downloaded_at"]
    assert json.loads((tmp_path / "output/manifest.json").read_text()) == second
    assert second["schema_version"] == 1
    path.write_text("state,district,rate\nTest,One,2\n", encoding="utf-8")
    changed = download.download_all(tmp_path, config, [source])
    assert changed["datasets"][0]["status"] == "invalid_local"
    assert path.read_text().endswith(",2\n")
    assert len(calls) == 1


def test_failed_download_never_becomes_data(tmp_path, monkeypatch):
    source, config, path = configure(tmp_path)

    def fail(*args):
        raise ValueError("Unexpected HTML")

    monkeypatch.setattr(download, "fetch", fail)
    failed = download.download_all(tmp_path, config, [source])["datasets"][0]
    assert failed["status"] == "failed"
    assert failed["attempts"][0]["error"] == "Unexpected HTML"
    assert not path.exists()
    assert not list(path.parent.glob("*.part"))


def test_inspection_outputs_and_nulls(tmp_path):
    source, config, path = configure(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text("state,district,rate,year\nTest,One,,2015\nTest,Two,3,2016\nTest,Two,3,2016\n")
    source_info = download.download_all(tmp_path, config, [source], offline=True)
    profile = inspect_all(tmp_path, config, [source], source_info)[0]["tables"][0]
    assert profile["rows"] == 3
    assert profile["column_count"] == 4
    assert profile["missing_counts"]["rate"] == 1
    assert profile["missing_percentages"]["rate"] == pytest.approx(100 / 3, abs=0.0001)
    assert profile["duplicate_rows"] == 1
    assert profile["unique_state_district_labels"] == 2
    assert profile["observed_years"] == [2015, 2016]
    assert {path.name for path in (tmp_path / "output").iterdir()} == {
        "manifest.json", "profiles.json", "summary.csv", "report.md",
    }


def test_geospatial_inspection(tmp_path):
    path = tmp_path / "districts.geojson"
    path.write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"shapeID": "a", "shapeName": "One"},
         "geometry": {"type": "Point", "coordinates": [75, 16]}},
    ]}))
    download.validate_file(path, "geojson")
    result = inspect_file(path)
    assert result["tables"][0]["district_identifiers"] == ["shapeID"]
    assert result["geo"]["feature_count"] == 1
    assert result["geo"]["invalid_geometries"] == 0


def test_inspects_all_workbook_sheets(tmp_path):
    workbook = Workbook()
    workbook.active.title = "How to read"
    workbook.active.append(["Description"])
    workbook.active.append(["A synthetic workbook"])
    sheet = workbook.create_sheet("District statistics")
    sheet.append(["Report title"])
    sheet.append(["State", "District", "Cruelty"])
    sheet.append(["Test", "One", 1])
    sheet.append(["Test", "Two", None])
    path = tmp_path / "fixture.xlsx"
    workbook.save(path)
    download.validate_file(path, "xlsx")
    first, second = inspect_file(path)["tables"]
    assert first["table"] == "How to read"
    assert second["header_row"] == 2
    assert second["rows"] == 2
    assert second["missing_counts"]["Cruelty"] == 1
    assert second["violence_indicators"] == ["Cruelty"]


@pytest.mark.parametrize("unsafe", ["../escape.csv", "C:/absolute.csv", "/absolute.csv",
                                     "sub\\..\\bad.csv", "AUX.csv", "safe.csv/child"])
def test_zip_preflight_refuses_invalid_members(tmp_path, unsafe):
    path = tmp_path / "unsafe.zip"
    destination = tmp_path / "extracted"
    with ZipFile(path, "w") as archive:
        archive.writestr("safe.csv", "state,district\nTest,One\n")
        archive.writestr(unsafe, "blocked")
    with pytest.raises(ValueError, match="Unsafe ZIP|regular file"):
        download.extract_archive(path, destination)
    assert not destination.exists()


def test_zip_inspection(tmp_path):
    path = tmp_path / "data.zip"
    with ZipFile(path, "w") as archive:
        archive.writestr("tables/example.csv", "state,district\nTest,One\n")
    download.validate_file(path, "zip")
    assert inspect_file(path)["archive_members"]["tables/example.csv"]["tables"][0]["rows"] == 1
