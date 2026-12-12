"""Describe adjacency and calculate descriptive Moran diagnostics on explicit inputs."""

import numpy as np
import pandas as pd
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components


def aligned_matrix(ids, edges):
    index = pd.Index(ids)
    if not index.is_unique:
        raise ValueError("Spatial IDs must be unique")
    src, dst = index.get_indexer(edges.source), index.get_indexer(edges.target)
    if (src < 0).any() or (dst < 0).any() or (src == dst).any() or edges.duplicated(["source", "target"]).any():
        raise ValueError("Spatial edges are not aligned to the input universe")
    return coo_matrix((np.ones(len(src)), (src, dst)), shape=(len(index), len(index))).tocsr()


def neighbour_diagnostics(ids, edges):
    rows, summaries = [], {}
    for scheme in ("queen", "rook", "geodesic_knn"):
        subset = edges.loc[edges.scheme.eq(scheme)]
        matrix = aligned_matrix(ids, subset)
        counts = np.asarray(matrix.sum(axis=1)).ravel().astype(int)
        number, component = connected_components(matrix, directed=False)
        rows.append(pd.DataFrame({"district_id": ids, "scheme": scheme, "neighbours": counts,
                                  "component": component, "island": counts == 0}))
        summaries[scheme] = dict(directed_edges=len(subset), connected_components=int(number),
                                 islands=int((counts == 0).sum()), median_neighbours=float(np.median(counts)))
    return pd.concat(rows, ignore_index=True), summaries


def moran_diagnostics(values, edges):
    """Return global I and local products with row-standardised weights, without inference."""
    values = values.astype(float)
    if not np.isfinite(values).all():
        raise ValueError("Moran diagnostics require complete finite values")
    matrix = aligned_matrix(values.index, edges)
    counts = np.asarray(matrix.sum(axis=1)).ravel()
    centered = values.to_numpy() - values.mean()
    square = float(centered @ centered)
    if square == 0 or not (counts > 0).any():
        raise ValueError("Moran diagnostics require variance and at least one edge")
    lag = np.divide(matrix @ centered, counts, out=np.zeros(len(values)), where=counts > 0)
    local = len(values) * centered * lag / square
    global_i = local.sum() / (counts > 0).sum()
    local[counts == 0] = np.nan
    return float(global_i), pd.Series(local, index=values.index, name="local_moran")
