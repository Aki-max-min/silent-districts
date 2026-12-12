"""Private cleaning diagnostics and the data behind each figure."""

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd


def diagnostics(report, save, iips, rows, annual, iips_links, police, coverage, boundaries, grouped):
    figures = report / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    tables = report / "tables"
    register = []

    def plot(frame, name, index, title, units, horizontal=False):
        table = tables / f"{name}.csv"
        figure = figures / f"{name}.png"
        save(frame.reset_index(drop=True), table)
        plotted = frame.set_index(index).rename(columns=lambda col: col.replace("_", " ").capitalize())
        height = max(5, len(plotted) * 0.23) if horizontal else 5
        ax = plotted.plot(kind="barh" if horizontal else "bar", figsize=(10, height),
                          legend=len(plotted.columns) > 1,
                          color=["#327481", "#b7593f", "#6b7c52", "#8569a2", "#888888"])
        if horizontal and len(plotted.columns) == 1:
            ax.bar_label(ax.containers[0], padding=3, fmt="%g")
            ax.margins(x=0.12)
        ax.set_title(title)
        ax.set_xlabel(units if horizontal else "")
        ax.set_ylabel("" if horizontal else units)
        ax.tick_params(axis="x", labelrotation=0 if horizontal else 25)
        ax.figure.tight_layout()
        ax.figure.savefig(figure, dpi=150)
        plt.close(ax.figure)
        register.append(f"| {title} | `figures/{figure.name}` | `tables/{table.name}` | {units} |")

    primary = rows.loc[rows.release_year.isin(coverage.release_year)]
    clean = primary.loc[primary.record_type.eq("police_unit")]
    shape = primary.groupby("release_year").size().rename("worksheet_rows").to_frame().join(
        clean.groupby("release_year").size().rename("police_records")).reset_index()
    plot(shape, "raw_vs_cleaned", "release_year", "NCRB worksheet and police records", "Rows")
    missing = primary.groupby("release_year").raw_count.apply(lambda x: x.isna().sum()).rename(
        "worksheet_blank_count_cells").to_frame().join(
        clean.groupby("release_year").cruelty_case_count.apply(lambda x: x.isna().sum()).rename(
            "missing_police_counts")).reset_index()
    plot(missing, "missingness", "release_year", "Worksheet blanks and cleaned missing counts", "Cells")
    roles = primary.groupby(["release_year", "record_type"]).size().unstack(fill_value=0).reset_index()
    plot(roles, "ncrb_row_roles", "release_year", "Historical worksheet row types", "Rows")
    plot(annual[["release_year", "extracted_cases", "printed_subtotal", "published_national"]],
         "ncrb_reconciliation", "release_year", "Extracted, printed and separately published NCRB totals",
         "Registered cases")
    matches = iips_links.match_method.value_counts().rename_axis("method").rename("iips_rows").reset_index()
    plot(matches, "survey_linkage", "method", "IIPS mapping methods", "Rows", horizontal=True)
    plot(coverage[["release_year", "verified_rows", "held_rows"]], "police_linkage", "release_year",
         "Police records verified and held for review", "Records")
    plot(coverage[["release_year", "verified_cases", "held_cases"]], "case_coverage", "release_year",
         "Registered cases retained and held by year", "Registered cases")
    window = grouped.window.str.count("-").idxmax()
    state = grouped.loc[grouped.window.eq(grouped.loc[window, "window"])]
    plot(state[["state_name", "districts", "candidate_eligible"]], "longest_window_state_coverage",
         "state_name", "District coverage by Census state, longest candidate window", "Districts", horizontal=True)
    funnel = pd.DataFrame({"step": ["Census districts", "IIPS source rows", "IIPS accepted links",
                                    "Verified full-window police coverage", "Eligible provisional records"],
                           "districts": [int(state.districts.sum()), len(iips), iips_links.district_id.count(),
                                         int(state.police_complete.sum()), int(state.candidate_eligible.sum())]})
    plot(funnel, "retention", "step", "Retention for longest candidate window", "Districts", horizontal=True)
    geom = pd.DataFrame({"stage": ["Source invalid", "After repair invalid", "Unlinked or unusable"],
                         "features": [(~boundaries.valid_before).sum(), (~boundaries.valid_after).sum(),
                                      (~boundaries.usable_boundary).sum()]})
    plot(geom, "boundary_checks", "stage", "DataMeet 2011 geometry checks", "Features", horizontal=True)
    held = police.loc[police.status.ne("verified")].police_unit_type.value_counts().rename_axis(
        "unit_type").rename("records").reset_index()
    plot(held, "police_review_by_type", "unit_type", "Police rows held by classification", "Records",
         horizontal=True)
    exclusions = pd.read_csv(tables / "exclusion_summary.csv")
    plot(exclusions.pivot(index="window", columns="exclusion_reason", values="size").fillna(0).reset_index(),
         "district_exclusions", "window", "District inclusion and exclusion by police window", "Districts")
    (report / "figure_register.md").write_text(
        "# Day 2 cleaning figure register\n\n"
        "| Figure | Private image | Data table | Units |\n| --- | --- | --- | --- |\n"
        + "\n".join(register) + "\n", encoding="utf-8")
