#!/usr/bin/env python3

"""Run the SQLCAD benchmarks and database-feature ablations."""

import argparse
import subprocess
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

ABLATION_DENSE_SIZES = [20, 40, 60, 80, 100]
ABLATION_DIMENSION_SIZES = [3, 4, 5, 6]
ABLATION_REPETITIONS = 5

QUICK_DENSE_SIZES = [20, 40]
QUICK_DIMENSION_SIZES = [3, 4]
QUICK_REPETITIONS = 1


DIMENSION_VARIANTS_BY_NAME = {
    variant.NAME: variant for variant in DIMENSION_VARIANTS
}


def run_dense_scenario(con, scenario):
    generate = experiments.DENSE_GENERATORS[scenario]

    def solve(n):
        return DENSE_VARIANT.solve_constraints(con, generate(n))

    perf.measure(
        scenario,
        ablation.timed(con, solve),
        output_dir=OUTPUT_DIR,
        sizes=experiments.sizes(scenario, DENSE_VARIANT.NAME),
        repetitions=experiments.REPETITIONS,
    )


def run_dimension_variant(con, variant):
    def solve(k):
        return variant.solve(con, k)

    perf.measure(
        variant.NAME,
        ablation.timed(con, solve),
        output_dir=OUTPUT_DIR,
        sizes=experiments.sizes("dimensions", variant.NAME),
        repetitions=experiments.REPETITIONS,
    )


def run_isolated(group, target):
    """Run one experiment in a child process so a hard crash cannot abort the rest."""
    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--worker",
        group,
        target,
    ]
    print(f"{group}/{target}: starting in subprocess")
    completed = subprocess.run(command)
    if completed.returncode == 0:
        return
    if completed.returncode < 0:
        reason = f"signal {-completed.returncode}"
    else:
        reason = f"exit code {completed.returncode}"
    print(
        f"{group}/{target}: stopped ({reason}); continuing with next experiment",
        file=sys.stderr,
    )


def run_worker(group, target):
    with db.connect(":memory:") as con:
        if group == "dense":
            run_dense_scenario(con, target)
        elif group == "dimensions":
            run_dimension_variant(con, DIMENSION_VARIANTS_BY_NAME[target])
        else:
            raise SystemExit(f"unknown worker group: {group}")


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
    parser.add_argument(
        "--worker",
        nargs=2,
        metavar=("GROUP", "TARGET"),
        help=argparse.SUPPRESS,
    )
    args = parser.parse_args()

    if args.worker is not None:
        run_worker(*args.worker)
        return

    groups = args.groups or ["dense", "dimensions", "indexes", "optimizers"]

    dense_sizes = QUICK_DENSE_SIZES if args.quick else ABLATION_DENSE_SIZES
    dimension_sizes = (
        QUICK_DIMENSION_SIZES if args.quick else ABLATION_DIMENSION_SIZES
    )
    repetitions = QUICK_REPETITIONS if args.quick else ABLATION_REPETITIONS

    if "dense" in groups:
        for scenario in experiments.DENSE_GENERATORS:
            run_isolated("dense", scenario)
    if "dimensions" in groups:
        for variant in DIMENSION_VARIANTS:
            run_isolated("dimensions", variant.NAME)
    if "indexes" in groups:
        run_index_ablation(dense_sizes, dimension_sizes, repetitions)
    if "optimizers" in groups:
        run_optimizer_ablation(dense_sizes, dimension_sizes, repetitions)


if __name__ == "__main__":
    main()
