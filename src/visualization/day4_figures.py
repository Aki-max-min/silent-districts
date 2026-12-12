"""Private source diagnostics and explicitly labelled synthetic illustrations."""

import matplotlib

matplotlib.use("Agg")

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

BLUE, ORANGE, GREY, NAVY = "#176D89", "#BC541D", "#CBD5DF", "#213648"
SYNTHETIC = "SYNTHETIC DEMONSTRATION — NOT A RESEARCH RESULT"


def build_figures(out, save, master, candidates, geometry, neighbours, coverage, district, synthetic):
    figures = out / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    register = ["# Day 4 figure register", "", "Private feasibility diagnostics and synthetic illustrations.", ""]

    def figure():
        return plt.subplots(figsize=(8.7, 5.3), layout="constrained")

    def finish(number, slug, title, data, fig, ax, source, scope, limit):
        key = f"{number:02d}_{slug}"
        ax.set_title(title, loc="left", color=NAVY, fontweight="bold", pad=11)
        if number >= 13:
            fig.suptitle(SYNTHETIC, color=ORANGE, fontsize=11, fontweight="bold")
        fig.savefig(figures / f"{key}.png", dpi=300, facecolor="white")
        fig.savefig(figures / f"{key}.svg", facecolor="white")
        plt.close(fig)
        save(data, out / "tables" / f"{key}.csv")
        register.extend([f"## {number}. {title}", "", f"{scope} Supporting CSV has {len(data)} rows.",
                         f"Source: {source}. {limit}", "",
                         f"[PNG](figures/{key}.png) · [SVG](figures/{key}.svg) · [CSV](tables/{key}.csv)", ""])

    def bars(num, slug, title, frame, label, columns, units, source, scope, limit, stacked=False):
        fig, ax = figure()
        frame.set_index(label)[columns].plot.bar(ax=ax, color=[BLUE, ORANGE, GREY][:len(columns)],
                                               stacked=stacked, rot=0, width=.66, legend=len(columns)>1)
        ax.set(xlabel="", ylabel=units)
        ax.spines[["top", "right"]].set_visible(False)
        finish(num, slug, title, frame, fig, ax, source, scope, limit)

    day2 = pd.read_csv("private_outputs/day2/tables/district_coverage_by_state.csv")
    day3 = pd.read_csv("private_outputs/day3/audits/crosswalk_coverage_by_year.csv")
    progression = pd.DataFrame({"milestone": ["Day 2", "Day 3", "Day 4"],
                                "Census master units": [district.district_id.nunique()] * 3,
                                "Fully linked districts": [int(day2.groupby("window").candidate_eligible.sum().min()),
                                                           int(day3.districts_with_verified_rows.min()),
                                                           int(coverage.districts_with_verified_rows.min())]})
    bars(1, "geographic_progression", "Historical district coverage by milestone", progression, "milestone",
         ["Census master units", "Fully linked districts"], "Districts", "Day 2 and Day 3 coverage audits",
         "Census 2011 district scaffold and NCRB 2014–2016 eligibility.", "Outlines alone establish no eligibility.")
    counts = coverage.rename(columns={"release_year": "Year", "verified_cases": "Verified", "independent_held_sum": "Held"})
    bars(2, "police_retention", "Verified and held registrations", counts, "Year", ["Verified", "Held"], "Registrations",
         "NCRB district workbook audits", "2014–2016 recorded district rows.", "The verified slice is too small to generalize.", True)

    source_path = "data/interim/boundaries/district_boundaries_2011_clean.gpkg"
    outline = gpd.read_file(source_path)
    selected = set(district.loc[district.police_case_count.notna(), "district_id"])
    eligibility = pd.DataFrame({"district_id": outline.district_id, "linked": outline.district_id.isin(selected)})
    fig, ax = figure()
    outline.plot(ax=ax, color=GREY, edgecolor="white", linewidth=.12)
    verified = outline.loc[eligibility.linked]
    verified.representative_point().plot(ax=ax, color=ORANGE, markersize=24, label="Fully linked district")
    ax.legend(loc="lower left", frameon=False)
    ax.axis("off")
    finish(3, "district_eligibility", "Historical district geographic eligibility", eligibility, fig, ax,
           "Day 2 historical geometry and Day 3 verified district panel", "2011 outline, 2014–2016 police linkage.",
           "Private candidate cartography; markers show linkage only.")

    core = candidates.loc[candidates.survey_indicator.eq("physical") & candidates.police_reference_year.eq(2016)
                          & candidates.denominator_scenario.eq("tgpp_july_census2011")]
    past = core.loc[core.survey_recall_period.eq("past_12_months")].set_index("state_id")
    ever = core.loc[core.survey_recall_period.eq("ever")].set_index("state_id")
    states = master[["state_id", "state_name_harmonised", "geometry_status"]].set_index("state_id")
    states["Lifetime survey"] = ever.survey_estimate_pct.notna()
    states["Past-year survey"] = past.survey_estimate_pct.notna()
    states["2016 police"] = past.registered_cases.notna()
    states["2016 exposure"] = past.female_population_exposure.notna()
    states["Past-year uncertainty"] = past.survey_uncertainty_available.eq(True)
    states["Candidate outline"] = states.index.isin(geometry.state_id)
    for num, slug, title, column, source in [
        (4, "state_survey", "Published past-year survey coverage", "Past-year survey", "NFHS-4 state final reports"),
        (5, "state_police", "State police source coverage in 2016", "2016 police", "NCRB Table 3A.2"),
    ]:
        fig, ax = figure()
        shown = geometry.merge(states[[column]], left_on="state_id", right_index=True, validate="one_to_one")
        shown.plot(ax=ax, color=shown[column].map({True: BLUE, False: GREY}), edgecolor="white", linewidth=.4)
        ax.axis("off")
        ax.text(.02, .05, "Blue: source present · grey: source unavailable\nThree historical outlines held", transform=ax.transAxes)
        finish(num, slug, title, states[[column, "Candidate outline"]].reset_index(), fig, ax, source,
               "36 historical reporting units; up to 33 candidate outlines.", "No outcome values displayed.")
    exposure = candidates.loc[candidates.survey_recall_period.eq("ever") & candidates.survey_indicator.eq("physical")]
    expos_summary = exposure.groupby(["police_reference_year", "denominator_scenario"]).female_population_exposure.count().unstack().fillna(0)
    expos_summary = expos_summary.rename(columns={"census_2011_fixed": "Census 2011", "ncrb_midyear_2016": "NCRB RGI", "tgpp_july_census2011": "TGPP"})
    bars(6, "state_exposure", "State exposure availability by vintage", expos_summary.reset_index(), "police_reference_year",
         list(expos_summary), "Reporting units", "TGPP Table 11, NCRB Table 3A.1 and Census 2011 PCA",
         "State/UT female exposure, 2014–2016.", "The reference years and projection methods differ.")
    harmonise = pd.DataFrame({"stage": ["2011 district\noutlines", "Historical\nstate master", "Candidate\nstate outlines"],
                              "count": [len(outline), len(master), len(geometry)]})
    fig, ax = figure()
    ax.axis("off")
    for i, row in harmonise.iterrows():
        ax.text(.16 + i*.34, .54, f"{row['stage']}\n{row['count']}", ha="center", va="center", fontsize=14,
                bbox={"boxstyle": "round,pad=.6", "facecolor": "#EAF4F6", "edgecolor": BLUE})
        if i < 2:
            ax.annotate("", xy=(.37+i*.34, .54), xytext=(.29+i*.34, .54), arrowprops={"arrowstyle": "->", "color": NAVY})
    ax.text(.5, .20, "Held outlines: Andhra Pradesh, Telangana, historical Jammu and Kashmir", ha="center")
    finish(7, "historical_harmonisation", "From the Census scaffold to a 2016 state frame", harmonise, fig, ax,
           "Historical state master and Day 2 district geometry", "2011 geographic inputs; 2016 reporting labels.",
           "Three exclusions require boundary decisions before inference.")
    survey = candidates.loc[candidates.police_reference_year.eq(2016)
                            & candidates.denominator_scenario.eq("tgpp_july_census2011")]
    survey_av = survey.groupby(["survey_indicator", "survey_recall_period"]).survey_estimate_pct.count().unstack()
    survey_av.index = ["Emotional", "Any of three", "Physical", "Physical/sexual", "Sexual"]
    survey_av.index.name = "indicator"
    bars(8, "survey_indicator_recall", "Published survey indicators by recall period", survey_av.reset_index(), "indicator",
         list(survey_av), "Reporting units", "NFHS-4 Tables 16.13 and FR338 state reports", "NFHS-4 interview period 2015–2016.",
         "Coverage is for estimates; same-indicator design uncertainty remains unverified.")
    fig, ax = figure()
    columns = ["Lifetime survey", "Past-year survey", "2016 police", "2016 exposure", "Past-year uncertainty", "Candidate outline"]
    ax.imshow(states[columns].T.astype(int), cmap=matplotlib.colors.ListedColormap([GREY, BLUE]), aspect="auto", vmin=0, vmax=1)
    ax.set(yticks=range(len(columns)), yticklabels=columns, xticks=np.arange(0, len(states), 3),
           xticklabels=states.index[::3])
    finish(9, "state_source_matrix", "Sources available by historical reporting unit", states.reset_index(), fig, ax,
           "NFHS-4, NCRB, TGPP and state outline audit", "2016 reporting frame; 36 units.",
           "Blue indicates present or verifiable; grey indicates held or unavailable.")
    pathways = pd.DataFrame({"path": ["District linkage", "State past year", "State lifetime"],
                             "candidate total": [640, len(master), len(master)],
                             "source coverage": [int(coverage.districts_with_verified_rows.min()),
                                                 int(states['Past-year survey'].sum()), int(states['Lifetime survey'].sum())]})
    pathways["coverage (%)"] = 100 * pathways["source coverage"] / pathways["candidate total"]
    bars(10, "pathway_feasibility", "Source coverage across research pathways", pathways, "path", ["coverage (%)"],
         "Coverage (%)", "Historical linkage and published survey audits", "Distinct geography denominators, printed in CSV.",
         "Coverage is one feasibility criterion; study scope remains pending.")
    sel = pd.read_csv("private_outputs/day3/tables/18_selection.csv")
    cols = list(sel.columns[:-1])
    sel = sel.set_index("coverage")[cols].T.rename_axis("Context").reset_index()
    sel.Context = ["Urban residence", "Female literacy", "Female workers"]
    bars(11, "district_selection", "Context differs across the historical linkage screen", sel,
         "Context", ["Held", "Eligible"], "Median (%)", "Census 2011 district profile and Day 3 eligibility",
         "Five fully linked districts and remaining Census districts.", "Descriptive selection check; the eligible slice is selected.")
    full_graph = pd.read_csv("private_outputs/day3/spatial/neighbour_summary.csv")
    conn = pd.concat([neighbours.assign(scale="State"), full_graph.assign(scale="District")]).groupby(
        ["scheme", "scale"]).island.sum().unstack().reset_index()
    bars(12, "spatial_connectivity", "Disconnected units by candidate weights", conn, "scheme", ["State", "District"],
         "Units with zero neighbours", "Historical state/district candidate geometry", "33 state outlines and 640 district outlines.",
         "Connectivity pertains to geometry, not outcome availability.")

    points = synthetic["inputs"]
    toy = "Deterministic invented data, seed 2026"
    scope = "36 invented grid cells without real geography or records."
    for number, slug, title, color in [(13, "discordance", "Independent ranks and discordance", "discordance"),
                                       (14, "quadrants", "Four-quadrant threshold classification", "quadrant")]:
        fig, ax = figure()
        if color == "discordance":
            scatter = ax.scatter(points.survey_rank, points.registration_rank, c=points.discordance, cmap="BrBG", s=45)
            fig.colorbar(scatter, ax=ax, label="Rank difference")
            ax.plot([0, 1], [0, 1], color=GREY, zorder=0)
        else:
            for (label, block), col in zip(points.groupby("quadrant"), [BLUE, ORANGE, "#5C4B8A", "#3B7660"], strict=False):
                ax.scatter(block.survey_rank, block.registration_rank, label=label.replace("_", " "), color=col)
            ax.axhline(.5, color=GREY)
            ax.axvline(.5, color=GREY)
            ax.legend(fontsize=7, frameon=False)
        ax.set(xlabel="Survey empirical percentile", ylabel="Registration empirical percentile")
        finish(number, slug, title, points, fig, ax, toy, scope, "Demonstrates a descriptive measure on invented inputs.")
    intervals = (synthetic["uncertainty"].groupby(["geo_id", "exposure"]).discordance
                 .quantile([.05, .50, .95]).unstack().reset_index().rename(columns={.05: "lo", .50: "mid", .95: "hi"}))
    fig, ax = figure()
    for label, block in intervals.groupby("exposure"):
        ax.errorbar(np.arange(len(block)), block.mid, [block.mid-block.lo, block.hi-block.mid], fmt=".", label=label, alpha=.7)
    ax.set(xlabel="Invented grid cell", ylabel="Rank difference")
    ax.legend(frameon=False)
    finish(15, "rank_stability", "Rank sensitivity under invented interval assumptions", intervals, fig, ax,
           toy, scope, "Simulation quantiles are neither survey intervals nor registration confidence bounds.")
    thresholds = synthetic["thresholds"].groupby(["quantile", "quadrant"]).size().unstack(fill_value=0).reset_index()
    fig, ax = figure()
    thresholds.set_index("quantile").plot.bar(stacked=True, rot=0, ax=ax, colormap="Paired")
    ax.set(xlabel="Quantile threshold", ylabel="Grid cells")
    ax.legend(fontsize=7, frameon=False)
    finish(16, "threshold_sensitivity", "How thresholds change quadrant membership", thresholds, fig, ax, toy, scope,
           "Thresholds are pre-specified teaching examples.")
    local = points.merge(synthetic["lisa"], on="geo_id", validate="one_to_one")
    fig, ax = figure()
    ax.scatter(local.centered, local.lag_centered, c=BLUE)
    ax.axhline(0, color=GREY)
    ax.axvline(0, color=GREY)
    ax.set(xlabel="Centred rank difference", ylabel="Row-standardised neighbour lag")
    finish(17, "moran_scatter", "Moran scatter on an invented queen graph", local, fig, ax, toy, scope,
           "Permutation null assumes exchangeability on the invented graph.")
    local["quadrant_label"] = np.select([local.centered.ge(0)&local.lag_centered.ge(0),
                                          local.centered.lt(0)&local.lag_centered.lt(0), local.centered.ge(0)],
                                         ["High–high", "Low–low", "High–low"], default="Low–high")
    local.loc[local.q.gt(.05), "quadrant_label"] = "Above adjusted threshold"
    fig, ax = figure()
    for label, block in local.groupby("quadrant_label"):
        ax.scatter(block.x, block.y, marker="s", s=170, label=label)
    ax.legend(frameon=False)
    ax.set(aspect="equal", xlabel="Invented x", ylabel="Invented y")
    finish(18, "local_moran", "Local Moran classification on an invented grid", local, fig, ax,
           toy, scope, "Categories use adjustment at q ≤ 0.05 and the specified shared permutation null.")
    bars(19, "baseline_comparison", "Grouped holdout model errors", synthetic["baseline_metrics"], "model", ["mae", "rmse"],
         "Error (rank difference)", toy, scope, "Comparison is synthetic and carries no real performance claim.")
    fig, ax = figure()
    for label, block in points.groupby("group"):
        ax.scatter(block.x, block.y, marker="s", s=170, label=f"Holdout {label}")
    ax.set(aspect="equal", xlabel="Invented x", ylabel="Invented y")
    ax.legend(frameon=False)
    finish(20, "spatial_validation", "Four regional holdouts on an invented grid", points, fig, ax, toy, scope,
           "Each fold estimates preprocessing parameters on the other three groups.")
    (out / "figure_register.md").write_text("\n".join(register), encoding="utf-8")
