"""Record the known Census exposure and the unresolved historical scenarios."""


def prepare_population(master):
    out = master[["district_id", "female_population_2011"]].copy()
    out["denominator_vintage"] = 2011
    out["population_universe"] = "all female residents, Census 2011"
    out["status"] = "sensitivity_candidate_pending_approval"
    for year in (2014, 2015, 2016):
        out[f"female_population_{year}"] = None
    return out
