#!/usr/bin/env python3

# TODO: check plot output compared to original (e.g. ticks, no log scale, etc)

from pathlib import Path

import altair as alt
import pandas as pd

HERE = Path(__file__).resolve().parent

PRINT_PALETTE = [
    "#0072B2",
    "#D55E00",
    "#009E73",
    "#CC79A7",
    "#E69F00",
    "#56B4E9",
    "#F0E442",
    "#000000",
]

EXPERIMENTS = {
    "dense_constraints": {
        "x": "Number of constraints",
        "legend_orient": "top-left",
        "series": [
            ("sqlcad", "SQLCAD", "sqlcad/timings/dense_constraints.csv"),
            ("qepcad", "QEPCAD", "qepcad/timings/dense_constraints.csv"),
            ("z3", "Z3", "z3/timings/dense_constraints.csv"),
        ],
    },
    "dense_constraints_mixed": {
        "x": "Number of constraints",
        "series": [
            ("sqlcad", "SQLCAD", "sqlcad/timings/dense_constraints_mixed.csv"),
            ("qepcad", "QEPCAD", "qepcad/timings/dense_constraints_mixed.csv"),
            ("z3", "Z3", "z3/timings/dense_constraints_mixed.csv"),
        ],
    },
    "dimensions": {
        "x": "Number of dimensions",
        "legend_orient": "top-left",
        "series": [
            (
                "basic_recursive",
                "Row-based recursive",
                "sqlcad/timings/basic_recursive.csv",
            ),
            (
                "basic_nonrecursive",
                "Row-based non-recursive",
                "sqlcad/timings/basic_nonrecursive.csv",
            ),
            (
                "column_based",
                "Column-based recursive",
                "sqlcad/timings/column_based.csv",
            ),
            (
                "column_intermediate",
                "Column-based non-recursive",
                "sqlcad/timings/column_intermediate.csv",
            ),
            ("qepcad", "QEPCAD", "qepcad/timings/dimensions.csv"),
            ("z3", "Z3", "z3/timings/dimensions.csv"),
        ],
    },
}


def load(spec):
    frames = []
    for _, label, relative_path in spec["series"]:
        path = HERE / relative_path
        if not path.exists():
            print(f"  missing {path}, skipping")
            continue

        frame = pd.read_csv(path)
        frame["series"] = label
        frames.append(frame)

    if not frames:
        return None

    combined = pd.concat(frames, ignore_index=True)
    return (
        combined.groupby(["series", "x"], as_index=False)["time"]
        .agg(mean="mean", min="min", max="max")
    )


def plot(experiment, spec):
    summary = load(spec)
    if summary is None:
        print(f"No data for '{experiment}', skipping.\n")
        return

    x = alt.X(
        "x:Q",
        title=spec["x"],
        axis=alt.Axis(format="d"),
        scale=alt.Scale(zero=False),
    )
    y = alt.Y("mean:Q", title="Time (s)")
    present = set(summary["series"])
    domain = [label for _, label, _ in spec["series"] if label in present]
    color = alt.Color(
        "series:N",
        title="Method",
        scale=alt.Scale(domain=domain, range=PRINT_PALETTE[: len(domain)]),
        legend=alt.Legend(orient=spec.get("legend_orient", "right")),
    )
    shape = alt.Shape(
        "series:N", title="Method", scale=alt.Scale(domain=domain), legend=None
    )

    points = (
        alt.Chart(summary)
        .mark_point(size=70, filled=True)
        .encode(x=x, y=y, color=color, shape=shape)
    )
    lines = (
        alt.Chart(summary)
        .transform_regression("x", "mean", method="exp", groupby=["series"])
        .mark_line(strokeDash=[6, 2])
        .encode(x=x, y=y, color=color)
    )

    chart = (
        (points + lines)
        .properties(width=600, height=400)
        .configure(
            font="serif",
            axis=alt.AxisConfig(labelFontSize=16, titleFontSize=17, grid=False),
            legend=alt.LegendConfig(
                labelFontSize=16, titleFontSize=17, labelLimit=0, titleLimit=0
            ),
            view=alt.ViewConfig(strokeOpacity=0),
        )
    )

    path = HERE / f"{experiment}.png"
    chart.save(path, scale_factor=2)
    print(f"Wrote {path}")


SPEEDUP_SCENARIOS = [
    ("dense_constraints", "Dense constraints"),
]


def load_speedup():
    frames = []
    for scenario, label in SPEEDUP_SCENARIOS:
        regular = HERE / f"sqlcad/timings/{scenario}.csv"
        disabled = HERE / f"sqlcad/timings/{scenario}_no_optimizers.csv"
        if not regular.exists() or not disabled.exists():
            print(f"  missing {regular} or {disabled}, skipping")
            continue

        enabled = (
            pd.read_csv(regular)
            .groupby("x", as_index=False)["time"]
            .mean()
            .rename(columns={"time": "enabled"})
        )
        without = (
            pd.read_csv(disabled)
            .groupby("x", as_index=False)["time"]
            .mean()
            .rename(columns={"time": "disabled"})
        )
        merged = enabled.merge(without, on="x")
        merged["speedup"] = merged["disabled"] / merged["enabled"]
        merged["series"] = label
        frames.append(merged)

    if not frames:
        return None
    return pd.concat(frames, ignore_index=True)


def plot_speedup():
    summary = load_speedup()
    if summary is None:
        print("No data for optimizer speedup, skipping.\n")
        return

    domain = [label for _, label in SPEEDUP_SCENARIOS if label in set(summary["series"])]
    x_values = sorted(summary["x"].unique())
    lo = min(0.9, float(summary["speedup"].min()) * 0.95)
    hi = float(summary["speedup"].max()) * 1.05
    x = alt.X(
        "x:Q",
        title="Number of constraints",
        axis=alt.Axis(format="d", values=x_values),
        scale=alt.Scale(zero=False),
    )
    y = alt.Y(
        "speedup:Q",
        title="Speedup (optimizers disabled / enabled)",
        scale=alt.Scale(domain=[lo, hi]),
    )
    color = alt.Color(
        "series:N",
        title="Experiment",
        scale=alt.Scale(domain=domain, range=PRINT_PALETTE[: len(domain)]),
        legend=alt.Legend(orient="top-left"),
    )

    points = (
        alt.Chart(summary)
        .mark_point(size=70, filled=True)
        .encode(x=x, y=y, color=color)
    )
    lines = (
        alt.Chart(summary)
        .mark_line(strokeWidth=2)
        .encode(x=x, y=y, color=color)
    )
    reference = (
        alt.Chart(pd.DataFrame({"speedup": [1.0]}))
        .mark_rule(strokeDash=[4, 3], color="#666666")
        .encode(y=alt.Y("speedup:Q"))
    )

    chart = (
        (reference + lines + points)
        .properties(width=600, height=400)
        .configure(
            font="serif",
            axis=alt.AxisConfig(labelFontSize=16, titleFontSize=17, grid=False),
            legend=alt.LegendConfig(
                labelFontSize=16, titleFontSize=17, labelLimit=0, titleLimit=0
            ),
            view=alt.ViewConfig(strokeOpacity=0),
        )
    )

    path = HERE / "optimizer_speedup.png"
    chart.save(path, scale_factor=2)
    print(f"Wrote {path}")


def main():
    for experiment, spec in EXPERIMENTS.items():
        print(f"Plotting {experiment}...")
        plot(experiment, spec)

    print("Plotting optimizer speedup...")
    plot_speedup()


if __name__ == "__main__":
    main()
