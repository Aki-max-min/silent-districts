"""Audit DataMeet geometry and retain only unambiguous Census code links."""

import geopandas as gpd
from shapely import make_valid
from shapely.geometry import MultiPolygon
from shapely.validation import explain_validity


def polygonal(geometry):
    if geometry.geom_type in {"Polygon", "MultiPolygon"}:
        return geometry
    parts = []
    for item in getattr(geometry, "geoms", []):
        if item.geom_type == "Polygon":
            parts.append(item)
        elif item.geom_type == "MultiPolygon":
            parts.extend(item.geoms)
    return MultiPolygon(parts)


def clean_boundaries(path, master):
    geo = gpd.read_file(path)
    if geo.crs is None or geo.crs.to_epsg() != 4326:
        raise ValueError("Unexpected DataMeet CRS")
    geo["source_feature"] = range(1, len(geo) + 1)
    geo["valid_before"] = geo.geometry.is_valid
    geo["validity_note"] = geo.geometry.map(explain_validity)
    before = geo.to_crs("EPSG:6933").area / 1_000_000
    invalid = ~geo.valid_before & geo.geometry.notna()
    geo.loc[invalid, "geometry"] = geo.loc[invalid, "geometry"].map(lambda geom: polygonal(make_valid(geom)))
    geo["area_before_km2_epsg6933"] = before
    geo["area_after_km2_epsg6933"] = geo.to_crs("EPSG:6933").area / 1_000_000
    geo["valid_after"] = geo.geometry.is_valid & ~geo.geometry.is_empty & geo.geometry.notna()
    geo["district_code_2011"] = geo.censuscode.astype("Int64").astype("string").str.zfill(3)
    geo["state_code_2011"] = geo.ST_CEN_CD.astype("Int64").astype("string").str.zfill(2)
    key = ["state_code_2011", "district_code_2011"]
    geo = geo.merge(master[[*key, "district_id", "district_name"]], on=key, how="left", validate="many_to_one")
    geo["duplicate_code"] = geo.duplicated(key, keep=False)
    geo["usable_boundary"] = geo.valid_after & geo.district_id.notna() & ~geo.duplicate_code
    audit = geo.drop(columns=geo.geometry.name)
    return geo.loc[geo.usable_boundary].copy(), audit
