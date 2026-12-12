"""Descriptive methods exercised on synthetic fixtures pending research approval."""

import numpy as np
import pandas as pd


def rank_discordance(survey, police, *, gate=None, synthetic=False):
    if not synthetic and (not gate or gate.get("modelling_release_status") != "approved"):
        raise PermissionError("Comparative analysis awaits the joint scientific gate")
    if not survey.index.equals(police.index) or not survey.index.is_unique:
        raise ValueError("Compare aligned series with one row per eligible district")
    if len(survey) < 2 or not np.isfinite(survey).all() or not np.isfinite(police).all():
        raise ValueError("Complete paired values are required")
    return survey.rank(method="average", pct=True) - police.rank(method="average", pct=True)


def interval_rank_sensitivity(estimate, lower, upper):
    if not estimate.index.equals(lower.index) or not estimate.index.equals(upper.index):
        raise ValueError("Published intervals must share the estimate index")
    if not (lower.le(estimate) & estimate.le(upper)).all():
        raise ValueError("Invalid or missing published bound")
    return pd.DataFrame({"published_width_pct_points": upper - lower,
                         "all_at_lower_rank": lower.rank(method="average", pct=True),
                         "point_estimate_rank": estimate.rank(method="average", pct=True),
                         "all_at_upper_rank": upper.rank(method="average", pct=True)})


def validate_predictor_names(columns):
    allowed = {"female_literacy_age7plus_pct", "female_workers_all_ages_pct", "urbanisation_pct",
               "mean_household_size", "population_density_persons_km2", "female_population_2011",
               "total_population_2011", "sc_persons", "st_persons"}
    rejected = set(columns) - allowed
    if rejected:
        raise ValueError(f"Review predictor availability or leakage: {sorted(rejected)}")
