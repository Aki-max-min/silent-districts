"""Versioned historical state identities and conservative geometry preparation."""

import geopandas as gpd
import pandas as pd
import shapely

from .district_master import normalize

VINTAGE = "2016 state/UT reporting frame"
ALIASES = {"delhiut": "delhi", "nctofdelhi": "delhi", "aandnislands": "andamanandnicobarislands",
           "anandislands": "andamanandnicobarislands", "dandnhaveli": "dadraandnagarhaveli",
           "chattisgarh": "chhattisgarh", "uttaranchal": "uttarakhand"}


def state_key(name):
    key = normalize(name)
    return ALIASES.get(key, key)


def build_state_master(census):
    master = census[["state_code_2011", "state_name"]].drop_duplicates().rename(
        columns={"state_name": "state_name_harmonised"}).copy()
    master["state_code_2011"] = master.state_code_2011.astype(str).str.zfill(2)
    master["state_id"] = "S" + master.state_code_2011
    master["state_name_harmonised"] = master.state_name_harmonised.str.title()
    master.loc[master.state_id.eq("S28"), "state_name_harmonised"] = "Andhra Pradesh"
    master = pd.concat([master, pd.DataFrame([dict(state_code_2011=None, state_name_harmonised="Telangana",
                                                   state_id="S36")])], ignore_index=True)
    master["state_key"] = master.state_name_harmonised.map(state_key)
    master["geography_vintage"] = VINTAGE
    master["geometry_status"] = "2011_state_dissolve_candidate"
    master.loc[master.state_id.isin(["S28", "S36"]), "geometry_status"] = "hold_2014_subdistrict_transfer"
    master.loc[master.state_id.eq("S01"), "geometry_status"] = "legacy_outline_cartography_hold"
    master["notes"] = master.state_id.map({
        "S01": "Pre-2019 Jammu and Kashmir. Review legacy outline, excluded placeholder and mapping conventions.",
        "S25": "Daman and Diu before merger with Dadra and Nagar Haveli in 2020.",
        "S26": "Dadra and Nagar Haveli before merger with Daman and Diu in 2020.",
        "S28": "Successor Andhra Pradesh. Whole-district assignment cannot reproduce the 2014 Khammam transfers.",
        "S36": "Telangana after the 2014 split. S36 is a project ID, not a Census 2011 state code."})
    if not master.state_id.is_unique or not master.state_key.is_unique:
        raise ValueError("Canonical state identifiers and matching keys must be unique")
    return master.sort_values("state_id", ignore_index=True)


def attach_state(frame, master, raw_name):
    lookup = master[["state_id", "state_key", "state_name_harmonised", "geography_vintage"]]
    result = frame.assign(state_key=frame[raw_name].map(state_key)).merge(
        lookup, on="state_key", how="left", validate="many_to_one")
    if result.state_id.isna().any():
        raise ValueError(f"Unknown historical state names: {result.loc[result.state_id.isna(), raw_name].unique()}")
    return result.drop(columns="state_key")


def dissolve_candidates(path, master):
    geo = gpd.read_file(path)
    if (geo.crs is None or geo.crs.to_epsg() != 4326 or not geo.district_id.is_unique
            or not geo.geometry.is_valid.all() or geo.geometry.is_empty.any()):
        raise ValueError("Invalid historical district geometry")
    geo["state_id"] = "S" + geo.state_code_2011.astype(str).str.zfill(2)
    accepted = master.loc[master.geometry_status.eq("2011_state_dissolve_candidate"),
                          ["state_id", "state_name_harmonised", "geography_vintage"]]
    subsets = geo[["state_id", "geometry"]].merge(accepted, on="state_id", validate="many_to_one")
    dissolved = subsets.dissolve(by="state_id", as_index=False).sort_values("state_id", ignore_index=True)
    if set(dissolved.state_id) != set(accepted.state_id) or not dissolved.geometry.is_valid.all():
        raise ValueError("State outline incomplete or invalid")
    projected = dissolved.to_crs(6933)
    a, b = projected.sindex.query(projected.geometry, predicate="intersects")
    legal = a < b
    a, b = a[legal], b[legal]
    areas = shapely.area(shapely.intersection(projected.geometry.array[a], projected.geometry.array[b])) / 1e6
    overlaps = pd.DataFrame({"state_a": dissolved.state_id.to_numpy()[a], "state_b": dissolved.state_id.to_numpy()[b],
                             "overlap_km2": areas})
    return dissolved, overlaps.loc[overlaps.overlap_km2.gt(0)].reset_index(drop=True)
