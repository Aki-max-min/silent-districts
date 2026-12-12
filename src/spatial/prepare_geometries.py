"""Load a unique Census geometry universe with explicit validation."""

import geopandas as gpd
import shapely


def prepare_geometries(path, master):
    geo = gpd.read_file(path).sort_values("district_id", ignore_index=True)
    if geo.crs is None or geo.crs.to_epsg() != 4326 or not geo.district_id.is_unique:
        raise ValueError("Unexpected geometry CRS or duplicate district IDs")
    valid = geo.geometry.notna() & ~geo.geometry.is_empty & geo.geometry.is_valid
    duplicate = shapely.to_wkb(shapely.normalize(geo.geometry.array)).tolist()
    audit = geo[["district_id"]].assign(valid=valid, duplicate_geometry=False, crs="EPSG:4326")
    audit["duplicate_geometry"] = audit.district_id.map(dict(zip(geo.district_id, duplicate))).duplicated(keep=False)
    if not valid.all() or audit.duplicate_geometry.any() or set(geo.district_id) != set(master.district_id):
        raise ValueError("Geometry coverage, validity or uniqueness failed")
    return geo, audit
