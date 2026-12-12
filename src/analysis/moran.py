"""Seeded permutation diagnostics for an explicitly approved or synthetic graph."""

import numpy as np
import pandas as pd

from src.spatial.spatial_diagnostics import aligned_matrix
from .scientific_gate import require_approved_release


def benjamini_hochberg(values):
    p = np.asarray(values, dtype=float)
    if len(p) == 0 or not np.isfinite(p).all() or not ((p >= 0) & (p <= 1)).all():
        raise ValueError("BH needs finite probabilities")
    order = np.argsort(p)
    sorted_q = np.minimum.accumulate((p[order] * len(p) / np.arange(1, len(p) + 1))[::-1])[::-1]
    out = np.empty(len(p))
    out[order] = sorted_q.clip(0, 1)
    return out


def moran_permutation(values, edges, permutations, seed, *, synthetic=False, approval=None):
    if not synthetic:
        require_approved_release(approval)
    matrix = aligned_matrix(values.index, edges)
    degree = np.asarray(matrix.sum(axis=1)).ravel()
    if (matrix != matrix.T).nnz:
        raise ValueError("Moran diagnostics require symmetric binary candidate edges")
    active = degree > 0
    if not np.isfinite(values).all() or active.sum() < 3 or permutations < 1:
        raise ValueError("Moran permutations require finite values and at least three nonisolated units")
    values_active = values.loc[active].to_numpy(dtype=float)
    z = values_active - values_active.mean()
    square = float(z @ z)
    if square == 0:
        raise ValueError("Moran calculation requires variance")
    mat = matrix[active][:, active]
    row_degree = degree[active]
    rng = np.random.default_rng(seed)

    def local_scores(standardised):
        lag = (mat @ standardised) / row_degree
        return len(standardised) * standardised * lag / square, lag

    observed, lag = local_scores(z)
    global_i = float(observed.mean())
    global_even = 0
    local_even = np.zeros(len(z), dtype=int)
    for _ in range(permutations):
        simulated, _ = local_scores(rng.permutation(z))
        global_even += abs(simulated.mean()) >= abs(global_i)
        local_even += np.abs(simulated) >= np.abs(observed)
    local = pd.DataFrame(index=values.index, columns=["local_i", "lag_centered", "centered", "p", "q"], dtype=float)
    p = (local_even + 1) / (permutations + 1)
    local.loc[active] = np.column_stack((observed, lag, z, p, benjamini_hochberg(p)))
    return dict(moran_i=global_i, p=(global_even + 1) / (permutations + 1),
                n=int(active.sum()), islands=int((~active).sum()), permutations=permutations), local
