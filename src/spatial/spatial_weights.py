"""Construct symmetric polygon-contiguity and geodesic k-neighbour candidates."""

import numpy as np
import pandas as pd
from pyproj import Geod
import shapely


def weights(geo, neighbours=4):
    if not 1 <= neighbours < len(geo):
        raise ValueError("k must be smaller than the feature count")
    ids = geo.district_id.to_numpy()
    if len(set(ids)) != len(ids):
        raise ValueError("District identifier is duplicated")
    shapes = geo.geometry.array
    source, target = geo.sindex.query(geo.geometry, predicate="touches")
    intersections = shapely.intersection(shapely.boundary(shapes[source]), shapely.boundary(shapes[target]))
    rook = shapely.get_dimensions(intersections) == 1
    planar = pd.DataFrame({"source": ids[source], "target": ids[target], "scheme": "queen"})
    shared_edge = planar.loc[rook].assign(scheme="rook")
    points = geo.to_crs("EPSG:6933").representative_point().to_crs("EPSG:4326")
    x, y = points.x.to_numpy(), points.y.to_numpy()
    n = len(ids)
    _, _, distance = Geod(ellps="WGS84").inv(np.repeat(x, n), np.repeat(y, n), np.tile(x, n), np.tile(y, n))
    distance = distance.reshape((n, n))
    np.fill_diagonal(distance, np.inf)
    nearest = np.argsort(distance, axis=1, kind="stable")[:, :neighbours]
    src, dst = np.repeat(np.arange(n), neighbours), nearest.ravel()
    near = pd.DataFrame({"source": ids[src], "target": ids[dst], "scheme": "geodesic_knn",
                         "distance_km": distance[src, dst] / 1000})
    reverse = near.rename(columns={"source": "target", "target": "source"})
    return pd.concat([planar, shared_edge, near, reverse], ignore_index=True).drop_duplicates(
        ["scheme", "source", "target"]).sort_values(["scheme", "source", "target"], ignore_index=True)
