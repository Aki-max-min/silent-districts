"""Ranks and sensitivity summaries for explicitly aligned observations."""

import numpy as np
import pandas as pd

from src.features.comparative_sensitivity import rank_discordance
from .scientific_gate import require_approved_release


def ranks_and_quadrants(survey, registration, quantile=.5, *, approval=None, synthetic=False):
    if not synthetic:
        require_approved_release(approval)
    if not 0 < quantile < 1:
        raise ValueError("Threshold quantile must be strictly between zero and one")
    discordance = rank_discordance(survey, registration, gate=approval, synthetic=synthetic)
    survey_rank = survey.rank(method="average", pct=True)
    police_rank = registration.rank(method="average", pct=True)
    s = survey.ge(survey.quantile(quantile)).map({True: "high", False: "low"})
    p = registration.ge(registration.quantile(quantile)).map({True: "high", False: "low"})
    return pd.DataFrame(dict(survey_rank=survey_rank, registration_rank=police_rank,
                             discordance=discordance, quadrant="survey_" + s + "_registration_" + p))


def descriptive_correlations(survey, registration, *, approval=None, synthetic=False):
    if not synthetic:
        require_approved_release(approval)
    if (not survey.index.equals(registration.index) or not survey.index.is_unique
            or not np.isfinite(survey).all() or not np.isfinite(registration).all() or len(survey) < 4):
        raise ValueError("At least four finite, uniquely aligned pairs are required")
    checks = [("all", survey, registration)]
    checks.extend((str(i), survey.drop(i), registration.drop(i)) for i in survey.index)
    return pd.DataFrame([dict(omitted=key, n=len(s), pearson=s.corr(r), spearman=s.corr(r, method="spearman"))
                         for key, s, r in checks])


def synthetic_uncertainty(survey, lower, upper, registration, alternative_registration, draws, seed):
    inputs = [lower, upper, registration, alternative_registration]
    if (draws < 1 or not all(survey.index.equals(item.index) for item in inputs)
            or not all(np.isfinite(item).all() for item in [survey, *inputs])
            or not (lower.lt(upper) & lower.le(survey) & survey.le(upper)).all()):
        raise ValueError("Synthetic sensitivity requires ordered and aligned non-degenerate support")
    rng = np.random.default_rng(seed)
    records = []
    for draw in range(draws):
        values = pd.Series(rng.triangular(lower, survey, upper), index=survey.index)
        for scenario, rates in (("reference", registration), ("alternative", alternative_registration)):
            result = ranks_and_quadrants(values, rates, synthetic=True)
            records.append(result.rename_axis("geo_id").reset_index().assign(draw=draw, exposure=scenario))
    return pd.concat(records, ignore_index=True)
