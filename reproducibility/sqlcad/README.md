# SQLCAD

Baseline runner for our own SQL-based CAD implementation.

Usage: `./run.sh [dense|dimensions|indexes|optimizers ...]`.

- `dense` and `dimensions` reproduce the figures in the paper.
- `indexes` times the CAD with and without secondary ART indexes on the join
  columns (`ablation_indexes_dense_constraints.csv`).
- `optimizers` times the CAD with the query optimizer enabled and fully
  disabled (`ablation_optimizers_dense_constraints.csv`).

The ablations only run the `dense_constraints` scenario.

Add `--quick` to run the ablations with small sizes and a single repetition,
e.g. `./run.sh indexes optimizers --quick`.

Each ablation writes the individual runs and a `*_summary.csv` with means and
ratios to `timings/`.
