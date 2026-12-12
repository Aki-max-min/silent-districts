"""Build the coded 2011 district master from two original Census tables."""

import pandas as pd


def district_records(pca, area, expected):
    pca = pca.copy()
    pca[["State", "District"]] = pca[["State", "District"]].astype("string")
    pca["State"] = pca.State.str.zfill(2)
    pca["District"] = pca.District.str.zfill(3)
    # PCA uses the same State level for many union territories.
    states = pca.loc[pca.District.eq("000") & pca.State.ne("00") & pca.TRU.eq("Total"),
                     ["State", "Name"]].set_index("State").Name
    districts = pca.loc[pca.Level.str.upper().eq("DISTRICT")].copy()
    keys = ["State", "District"]
    total = districts.loc[districts.TRU.eq("Total")].copy()
    urban = districts.loc[districts.TRU.eq("Urban"), [*keys, "TOT_P"]].rename(columns={"TOT_P": "urban_population"})
    rural = districts.loc[districts.TRU.eq("Rural"), [*keys, "TOT_P"]].rename(columns={"TOT_P": "rural_population"})
    total = total.merge(urban, on=keys, how="left", validate="one_to_one")
    total = total.merge(rural, on=keys, how="left", validate="one_to_one")
    total["state_name"] = total.State.map(states).str.strip()
    total["district_name"] = total.Name.str.strip()
    total["district_id"] = total.State + "-" + total.District
    if (len(total) != expected or total.District.duplicated().any() or total.state_name.isna().any()
            or not total.TOT_P.gt(0).all() or not total.TOT_F.between(1, total.TOT_P).all()
            or not total.F_LIT.between(0, total.TOT_F - total.F_06).all()):
        raise ValueError("Invalid 2011 district population or Census key")
    total["urban_population"] = total.urban_population.fillna(total.TOT_P - total.rural_population)
    total["rural_population"] = total.rural_population.fillna(total.TOT_P - total.urban_population)
    if not total.rural_population.add(total.urban_population).eq(total.TOT_P).all():
        raise ValueError("District residence counts do not reconcile")
    total["female_literacy_age7plus_pct"] = 100 * total.F_LIT / (total.TOT_F - total.F_06)
    total["female_workers_all_ages_pct"] = 100 * total.TOT_WORK_F / total.TOT_F
    total["urbanisation_pct"] = 100 * total.urban_population / total.TOT_P
    total["mean_household_size"] = total.TOT_P / total.No_HH
    total = total.merge(area, on=keys, how="left", validate="one_to_one")
    if len(area) != expected or not total.TOT_F.eq(total.area_female_population).all():
        raise ValueError("A-01 and PCA female population disagree")
    total["population_density_persons_km2"] = total.TOT_P / total.area_km2.where(total.area_km2.gt(0))
    total["geography_reference_year"] = 2011
    return total[["district_id", "State", "District", "state_name", "district_name", "geography_reference_year",
                  "TOT_P", "TOT_F", "F_06", "F_LIT", "TOT_WORK_F", "No_HH", "P_SC", "P_ST",
                  "urban_population", "rural_population", "area_km2", "area_source_value",
                  "population_density_persons_km2", "female_literacy_age7plus_pct",
                  "female_workers_all_ages_pct", "urbanisation_pct", "mean_household_size"]].rename(
        columns={"State": "state_code_2011", "District": "district_code_2011", "TOT_P": "total_population_2011",
                 "TOT_F": "female_population_2011", "F_06": "female_age_0_6", "F_LIT": "female_literate_age7plus",
                 "TOT_WORK_F": "female_workers_all_ages", "No_HH": "households", "P_SC": "sc_persons", "P_ST": "st_persons"}
    ).sort_values("district_id", ignore_index=True)


def clean_census(pca_path, area_path, expected):
    pca = pd.read_excel(pca_path, dtype={"State": str, "District": str})
    area = pd.read_excel(area_path, header=None, skiprows=4, usecols=[0, 1, 3, 5, 12, 13],
                         names=["State", "District", "level", "residence", "area_female_population",
                                "area_source_value"], dtype={"State": str, "District": str})
    area = area.loc[area.level.eq("DISTRICT") & area.residence.eq("Total")].copy()
    area["area_km2"] = pd.to_numeric(area.area_source_value, errors="coerce")
    return district_records(pca, area.drop(columns=["level", "residence"]), expected)
