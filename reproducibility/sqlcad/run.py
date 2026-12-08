#!/usr/bin/env python3

"""Run the SQLCAD benchmarks and database-feature ablations."""

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPRO_DIR = HERE.parent
sys.path.insert(0, str(REPRO_DIR))
sys.path.insert(0, str(HERE))

import duckdb as db  # noqa: E402

import ablation  # noqa: E402
import experiments  # noqa: E402
import perf  # noqa: E402
from variants import (  # noqa: E402
    basic_nonrecursive,
    basic_recursive,
    column_based,
    column_intermediate,
)

OUTPUT_DIR = HERE / "timings"

DENSE_VARIANT = column_intermediate
DIMENSION_VARIANTS = [
    basic_recursive,
    basic_nonrecursive,
    column_based,
    column_intermediate,
]

ABLATION_DENSE_SIZES = [20, 40, 60, 80]
ABLATION_DIMENSION_SIZES = [3, 4, 5, 6]
ABLATION_REPETITIONS = 5

QUICK_DENSE_SIZES = [20, 40]
QUICK_DIMENSION_SIZES = [3, 4]
QUICK_REPETITIONS = 1


def run_dense(con):
    for scenario, generate in experiments.DENSE_GENERATORS.items():

        def solve(n, generate=generate):
            return DENSE_VARIANT.solve_constraints(con, generate(n))

        perf.measure(
            scenario,
            ablation.timed(con, solve),
            output_dir=OUTPUT_DIR,
            sizes=experiments.sizes(scenario, DENSE_VARIANT.NAME),
            repetitions=experiments.REPETITIONS,
        )


def run_dimensions(con):
    for variant in DIMENSION_VARIANTS:

        def solve(k, variant=variant):
            return variant.solve(con, k)

        perf.measure(
            variant.NAME,
            ablation.timed(con, solve),
            output_dir=OUTPUT_DIR,
            sizes=experiments.sizes("dimensions", variant.NAME),
            repetitions=experiments.REPETITIONS,
        )


def dense_solver(scenario, indexes):
    generate = experiments.DENSE_GENERATORS[scenario]

    def make_solve(con):
        return lambda x: DENSE_VARIANT.solve_constraints(
            con, generate(x), indexes=indexes
        )

    return make_solve


def dimension_solver(indexes):
    def make_solve(con):
        return lambda x: DENSE_VARIANT.solve(con, x, indexes=indexes)

    return make_solve


def connection_factory(disabled_optimizers=None):
    if disabled_optimizers is None:
        return lambda: db.connect(":memory:")
    return lambda: db.connect(
        ":memory:", config={"disabled_optimizers": disabled_optimizers}
    )


def run_index_ablation(dense_sizes, dimension_sizes, repetitions):
    for scenario in experiments.DENSE_GENERATORS:
        path = ablation.measure(
            "indexes",
            scenario,
            configs=[
                ("no_index", connection_factory(), dense_solver(scenario, False)),
                ("indexed", connection_factory(), dense_solver(scenario, True)),
            ],
            sizes=dense_sizes,
            repetitions=repetitions,
            output_dir=OUTPUT_DIR,
        )
        ablation.summarize(path)

    path = ablation.measure(
        "indexes",
        "dimensions",
        configs=[
            ("no_index", connection_factory(), dimension_solver(False)),
            ("indexed", connection_factory(), dimension_solver(True)),
        ],
        sizes=dimension_sizes,
        repetitions=repetitions,
        output_dir=OUTPUT_DIR,
    )
    ablation.summarize(path)


def run_optimizer_ablation(dense_sizes, dimension_sizes, repetitions):
    all_off = ablation.all_optimizers()

    for scenario in experiments.DENSE_GENERATORS:
        path = ablation.measure(
            "optimizers",
            scenario,
            configs=[
                (
                    "optimizer_on",
                    connection_factory(),
                    dense_solver(scenario, False),
                ),
                (
                    "optimizer_off",
                    connection_factory(all_off),
                    dense_solver(scenario, False),
                ),
                (
                    "unused_columns_off",
                    connection_factory("unused_columns"),
                    dense_solver(scenario, False),
                ),
            ],
            sizes=dense_sizes,
            repetitions=repetitions,
            output_dir=OUTPUT_DIR,
        )
        ablation.summarize(path)

    path = ablation.measure(
        "optimizers",
        "dimensions",
        configs=[
            ("optimizer_on", connection_factory(), dimension_solver(False)),
            (
                "optimizer_off",
                connection_factory(all_off),
                dimension_solver(False),
            ),
            (
                "unused_columns_off",
                connection_factory("unused_columns"),
                dimension_solver(False),
            ),
        ],
        sizes=dimension_sizes,
        repetitions=repetitions,
        output_dir=OUTPUT_DIR,
    )
    ablation.summarize(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "groups",
        nargs="*",
        choices=["dense", "dimensions", "indexes", "optimizers"],
        help="Experiment groups to run (default: all).",
    )
    parser.add_argument(
        "--quick",
        action="store_true",
        help="Use small sizes and a single repetition for the ablations.",
    )
    args = parser.parse_args()
    groups = args.groups or ["dense", "dimensions", "indexes", "optimizers"]

    dense_sizes = QUICK_DENSE_SIZES if args.quick else ABLATION_DENSE_SIZES
    dimension_sizes = (
        QUICK_DIMENSION_SIZES if args.quick else ABLATION_DIMENSION_SIZES
    )
    repetitions = QUICK_REPETITIONS if args.quick else ABLATION_REPETITIONS

    if "dense" in groups:
        with db.connect(":memory:") as con:
            run_dense(con)
    if "dimensions" in groups:
        with db.connect(":memory:") as con:
            run_dimensions(con)
    if "indexes" in groups:
        run_index_ablation(dense_sizes, dimension_sizes, repetitions)
    if "optimizers" in groups:
        run_optimizer_ablation(dense_sizes, dimension_sizes, repetitions)


if __name__ == "__main__":
    main()
