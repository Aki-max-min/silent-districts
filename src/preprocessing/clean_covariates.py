"""Maintain separate Census historical and NFHS-5 contextual inputs."""

import pandas as pd


def historical_covariates(master):
    columns = ["district_id", "female_literacy_age7plus_pct", "female_workers_all_ages_pct",
               "urbanisation_pct", "mean_household_size", "population_density_persons_km2", "sc_persons", "st_persons"]
    result = master[columns].assign(reference_year=2011)
    return result


def contextual_covariates(path):
    source = pd.read_csv(path, dtype="string")
    source["source_record"] = source.index + 2
    return source.assign(reference_period="2019–2021", intended_use="later_period_context_only")
