"""Small deterministic grouped validation demonstration without model release."""

import numpy as np
import pandas as pd
from scipy.stats import spearmanr


def grouped_baselines(frame, target, groups, features, alpha=1.0, *, synthetic=False):
    if not synthetic:
        raise PermissionError("This baseline is a synthetic demonstration")
    if set(features) - {"context_1", "context_2"} or not features:
        raise ValueError("Only the independent synthetic context features are permitted")
    if not np.isfinite(frame[target]).all() or frame[groups].isna().any() or frame[groups].nunique() < 3:
        raise ValueError("Baseline requires complete targets and at least three geographic groups")
    records = []
    for group in sorted(frame[groups].unique()):
        held = frame[groups].eq(group)
        train, test = frame.loc[~held, features], frame.loc[held, features]
        median = train.median()
        if median.isna().any():
            raise ValueError("Training fold has an entirely missing feature")
        filled = train.fillna(median)
        avg, scale = filled.mean(), filled.std(ddof=0).replace(0, 1)
        x, xx = (filled - avg) / scale, (test.fillna(median) - avg) / scale
        y = frame.loc[~held, target]
        intercept = y.mean()
        beta = np.linalg.solve(x.to_numpy().T @ x.to_numpy() + alpha * np.eye(len(features)),
                               x.to_numpy().T @ (y - intercept).to_numpy())
        for method, predicted in (("dummy_mean", np.repeat(intercept, len(test))), ("ridge", intercept + xx @ beta)):
            records.extend({"geo_id": key, "holdout_group": group, "model": method,
                            "observed": obs, "predicted": pred}
                           for key, obs, pred in zip(frame.loc[held, "geo_id"], frame.loc[held, target],
                                                     predicted, strict=True))
    predictions = pd.DataFrame(records)
    metrics = []
    for name, part in predictions.groupby("model"):
        errors = part.predicted - part.observed
        spearman = (spearmanr(part.observed, part.predicted).statistic
                    if part.predicted.nunique() > 1 and part.observed.nunique() > 1 else None)
        ss = ((part.observed - part.observed.mean()) ** 2).sum()
        metrics.append(dict(model=name, n=len(part), mae=errors.abs().mean(), rmse=np.sqrt((errors ** 2).mean()),
                            r_squared=1 - (errors ** 2).sum() / ss if ss else None, spearman=spearman))
    return predictions, pd.DataFrame(metrics)
