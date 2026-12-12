"""Reproducible private figures and source-domain diagnostics."""

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd


BLUE, ORANGE, GREY = "#216676", "#b45c3d", "#d5d9db"
CENSUS = {
    "total_population_2011": "Population",
    "female_population_2011": "Female residents",
    "female_literacy_age7plus_pct": "Female literacy, age 7+ (%)",
    "female_workers_all_ages_pct": "Female workers, all ages (%)",
    "urbanisation_pct": "Urban residence (%)",
    "mean_household_size": "Persons per household",
    "population_density_persons_km2": "Persons per square kilometre",
}
KINDS = ("physical", "emotional", "sexual")


def describe(data, columns):
    return data[columns].describe(percentiles=[.05, .25, .5, .75, .95]).T.assign(
        missing=data[columns].isna().sum()).rename_axis("field").reset_index()


def source_eda(out, master, iips, crosswalk, candidate, geometry, neighbours, coverage, annual, save):
    figure_dir = out / "figures"
    figure_dir.mkdir(parents=True, exist_ok=True)
    table_dir = out / "tables"
    register = []

    def figure(n, name, frame, caption, draw, size=(9, 5)):
        key = f"{n:02d}_{name}"
        save(frame, table_dir / f"{key}.csv")
        fig, ax = plt.subplots(figsize=size, layout="constrained")
        draw(ax)
        fig.savefig(figure_dir / f"{key}.png", dpi=300, facecolor="white")
        if n not in {6, 7, 12, 13, 14}:
            fig.savefig(figure_dir / f"{key}.svg", facecolor="white")
        plt.close(fig)
        register.append(f"| {n:02d} | {caption} | `figures/{key}.png` | `tables/{key}.csv` |")

    def bars(frame, index, title, ylabel, horizontal=False):
        def draw(ax):
            frame.set_index(index).plot.barh(ax=ax, color=[BLUE, ORANGE, "#7f9198"], legend=len(frame.columns) > 2) if horizontal else (
                frame.set_index(index).plot.bar(ax=ax, color=[BLUE, ORANGE, "#7f9198"], rot=0, legend=len(frame.columns) > 2))
            ax.set_title(title)
            if horizontal:
                ax.set_xlabel(ylabel)
                ax.set_ylabel("")
            else:
                ax.set_ylabel(ylabel)
                ax.set_xlabel("")
            ax.spines[["top", "right"]].set_visible(False)
        return draw

    def histogram(frame, field, title, xlabel):
        def draw(ax):
            ax.hist(frame[field].dropna(), bins=24, color=BLUE, edgecolor="white")
            ax.set(title=title, xlabel=xlabel, ylabel="District estimates")
            ax.spines[["top", "right"]].set_visible(False)
        return draw

    def map_plot(frame, field, title, legend):
        def draw(ax):
            joined = geometry.merge(frame[["district_id", field]], on="district_id", how="left", validate="one_to_one")
            joined.plot(column=field, ax=ax, cmap="viridis", edgecolor="none", legend=True,
                        missing_kwds={"color": GREY, "label": "Unavailable or held"},
                        legend_kwds={"label": legend, "shrink": .72})
            ax.set_title(title + "\nDataMeet boundaries on the Census 2011 frame", loc="left")
            ax.text(.02, .01, "Grey indicates unavailable or held coverage", transform=ax.transAxes, fontsize=8)
            ax.set_axis_off()
        return draw

    ref = candidate[candidate.window.eq("2016")].copy()
    if not ref.district_id.is_unique or not master.district_id.is_unique:
        raise ValueError("Coverage summaries require one row per Census district")
    spatial = ref[["district_id", "candidate_eligible", "survey_available", "state_name"]].copy()
    spatial["survey_linked"] = spatial.survey_available.where(spatial.survey_available).astype("Float64")
    spatial["police_verified"] = ref.complete_police_coverage.where(ref.complete_police_coverage).astype("Float64")
    source_totals = annual[annual.release_year.isin([2014, 2015, 2016])]
    flow = pd.DataFrame({"stage": ["Complete paired workflow coverage", "Survey linked", "IIPS estimates", "Census master"],
                         "districts": [int(ref.candidate_eligible.sum()), int(ref.survey_available.sum()), len(iips), len(master)]})
    figure(1, "retention", flow, "Census and survey coverage compared with 2016 workflow eligibility.",
           bars(flow, "stage", "District integration and retention", "Districts", True))
    comparison = source_totals[["release_year", "printed_minus_published"]].rename(
        columns={"printed_minus_published": "District minus published"})
    figure(2, "reconciliation", comparison, "Difference between district workbook and independent national count.",
           bars(comparison, "release_year", "Historical NCRB reconciliation", "Registered cases"))
    for number, suffix, columns, units in [(3, "records", ["verified_rows", "held_rows"], "Police unit-year records"),
                                           (4, "case_volume", ["verified_cases", "held_cases"], "Registered cases")]:
        sub = coverage[["release_year", *columns]].rename(columns={columns[0]: "Verified", columns[1]: "Held"})
        figure(number, suffix, sub, f"Verified and held {units.lower()} by year.",
               bars(sub, "release_year", f"Historical coverage of {units.lower()}", units))
    states = ref.groupby("state_name", as_index=False).agg(
        Districts=("district_id", "size"), Eligible=("candidate_eligible", "sum")).sort_values("Districts")
    figure(5, "state_coverage", states, "Eligible versus available districts by 2011 state or UT.",
           bars(states, "state_name", "2016 workflow coverage by 2011 state", "Districts", True), (10, 10))
    for number, field, title in [(6, "survey_linked", "Linked IIPS geography"), (7, "police_verified", "Verified 2016 police coverage")]:
        data = spatial[["district_id", field]]
        def draw(ax, data=data, field=field, title=title):
            joined = geometry.merge(data, on="district_id", validate="one_to_one")
            base = joined[field].isna()
            joined.loc[base].plot(ax=ax, color=GREY, edgecolor="#a7adae", linewidth=.18)
            joined.loc[~base].plot(ax=ax, color=BLUE, edgecolor="#d9e7e8", linewidth=.18)
            ax.set(title=title + "\nDataMeet boundaries on the Census 2011 frame")
            ax.text(.02, .01, "Teal = verified link  |  Grey = held", transform=ax.transAxes, fontsize=8)
            ax.set_axis_off()
        figure(number, field, data, title + ". Colours represent linkage status.", draw, (8, 7))
    widths = iips[["iips_row_id"]].copy()
    for offset, kind in enumerate(KINDS):
        field = f"{kind}_estimate_pct"
        distribution = iips[["iips_row_id", field]]
        figure(8 + offset, f"{kind}_distribution", distribution, f"Published modeled {kind} IPV in 640 source records.",
               histogram(distribution, field, f"Modeled {kind} IPV", "Past-year estimate (%)"))
        data = ref[["district_id", field]]
        figure(12 + offset, f"{kind}_map", data, f"Published {kind} estimates on linked Census geography.",
               map_plot(data, field, f"Modeled {kind} IPV, NFHS-4 2015–2016", "Estimate (%)"), (8, 7))
        widths[kind] = iips[f"{kind}_upper_pct"] - iips[f"{kind}_lower_pct"]

    def width_plot(ax):
        for kind, colour in zip(KINDS, (BLUE, ORANGE, "#617b52"), strict=True):
            ax.hist(widths[kind], bins=24, histtype="step", linewidth=1.8, label=kind.title(), color=colour)
        ax.legend()
        ax.set(title="Published 95% confidence interval widths", xlabel="Percentage points", ylabel="District estimates")
    figure(11, "interval_width", widths, "Published interval width is upper minus lower, with original bounds retained.", width_plot)
    hist = source_totals[["release_year", "extracted_cases"]]
    figure(15, "registered_cases", hist, "Section 498A registrations from historical NCRB police-unit tables.",
           bars(hist, "release_year", "Registered Section 498A cases", "Registered cases"))
    state_counts = crosswalk.groupby(["release_year", "state_raw"], as_index=False).cruelty_case_count.sum()
    state_wide = state_counts.pivot(index="state_raw", columns="release_year", values="cruelty_case_count")
    state_wide = state_wide.sort_values(2016).reset_index()
    figure(16, "state_case_totals", state_wide, "Registered cases by source state and year, including held police units.",
           bars(state_wide, "state_raw", "NCRB reporting states and UTs", "Registered cases", True), (11, 11))
    correlation = master[list(CENSUS)].rename(columns=CENSUS).corr()

    def heatmap(ax):
        image = ax.imshow(correlation, vmin=-1, vmax=1, cmap="RdBu")
        ax.set_xticks(range(len(CENSUS)), correlation.columns, rotation=30, ha="right")
        ax.set_yticks(range(len(CENSUS)), correlation.index)
        ax.set_title("Census 2011 feature correlations")
        for i, row in enumerate(correlation.to_numpy()):
            for j, v in enumerate(row):
                ax.text(j, i, f"{v:.2f}", ha="center", va="center", color="white" if abs(v) > .65 else "black")
        ax.figure.colorbar(image, ax=ax, shrink=.66, label="Pearson correlation")
    figure(17, "census_correlations", correlation.rename_axis("feature").reset_index(),
           "Pairwise associations among historical Census features.", heatmap, (11, 7))
    characteristics = ref[["district_id", "candidate_eligible", *CENSUS]].copy()
    selection = characteristics.groupby("candidate_eligible")[["urbanisation_pct", "female_literacy_age7plus_pct",
                                                               "female_workers_all_ages_pct"]].median().reset_index()
    selection["coverage"] = selection.pop("candidate_eligible").map({True: "Eligible", False: "Held"})
    selection = selection.rename(columns=CENSUS)
    figure(18, "selection", selection, "Median Census characteristics. The eligible subset is geographically selective.",
           bars(selection, "coverage", "Census characteristics by workflow coverage", "Median percent"))
    missing = pd.DataFrame({"field": ["Survey linkage", "Verified police", "Paired workflow coverage"],
                            "Unavailable or held": [int((~ref.survey_available).sum()),
                                                    int((~ref.complete_police_coverage).sum()),
                                                    int((~ref.candidate_eligible).sum())]})
    figure(19, "missingness", missing, "Coverage gaps in the 2016 workflow. Held police coverage is not a zero count.",
           bars(missing, "field", "District data availability", "Districts", True))
    neighbour_counts = neighbours.groupby(["scheme", "neighbours"]).size().unstack(fill_value=0).T.reset_index()
    figure(20, "neighbours", neighbour_counts, "Neighbour distributions on the full 2011 geometry universe.",
           bars(neighbour_counts, "neighbours", "Neighbour counts by spatial weights scheme", "Districts"), (11, 6))
    save(describe(master, list(CENSUS)), table_dir / "census_distributions.csv")
    extremes = []
    for field in CENSUS:
        values = master[field]
        lower, upper = values.quantile([.25, .75])
        iqr = upper - lower
        subset = master.loc[~values.between(lower - 1.5 * iqr, upper + 1.5 * iqr) & values.notna(),
                            ["district_id", "state_name", field]]
        extremes.append(subset.rename(columns={field: "value"}).assign(field=field))
    save(pd.concat(extremes, ignore_index=True), table_dir / "census_iqr_flags.csv")
    estimates = [f"{k}_estimate_pct" for k in KINDS]
    survey_fields = [f"{k}_{part}_pct" for k in KINDS for part in ("estimate", "lower", "upper")]
    save(describe(iips, survey_fields), table_dir / "survey_distributions.csv")
    save(describe(widths, list(KINDS)), table_dir / "survey_width_distributions.csv")
    save(iips[estimates].corr().rename_axis("outcome").reset_index(), table_dir / "survey_correlations.csv")
    save(iips.groupby("state_raw")[estimates].agg(["size", "median", "min", "max"]).stack(future_stack=True).reset_index(),
         table_dir / "survey_state_summary.csv")
    save(master.groupby("state_name", as_index=False).agg(
        districts=("district_id", "size"), population=("total_population_2011", "sum")),
         table_dir / "census_state_coverage.csv")
    save(crosswalk.groupby(["release_year", "police_unit_type"], as_index=False).agg(
        rows=("source_record_id", "size"), cases=("cruelty_case_count", "sum")), table_dir / "police_unit_types.csv")
    save(crosswalk.groupby("release_year", as_index=False).cruelty_case_count.agg(
        zero_counts=lambda x: x.eq(0).sum(), median="median", max="max"), table_dir / "police_distribution.csv")
    save(crosswalk.sort_values(["release_year", "cruelty_case_count"], ascending=[True, False]).groupby(
        "release_year").head(20), table_dir / "highest_volume_police_units.csv")
    save(characteristics, table_dir / "included_vs_excluded_characteristics.csv")
    save(iips.loc[iips.filter(like="_outside_pct_range").any(axis=1)], table_dir / "published_bound_flags.csv")
    (out / "figure_register.md").write_text("# Private Day 3 figures\n\n"
        "| Figure | Caption | Image | Supporting CSV |\n| --- | --- | --- | --- |\n"
        + "\n".join(sorted(register)) + "\n\nFigures 21–25 are blocked by the scientific gate.\n", encoding="utf-8")
