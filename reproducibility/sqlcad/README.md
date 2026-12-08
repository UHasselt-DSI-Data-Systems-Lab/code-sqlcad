# SQLCAD

Baseline runner for our own SQL-based CAD implementation.

Usage: `./run.sh [dense|dimensions|indexes|optimizers ...]`.

- `dense` and `dimensions` reproduce the figures in the paper.
- `indexes` times the CAD with and without secondary ART indexes on the join
  columns (`ablation_indexes_*.csv`).
- `optimizers` times the CAD with the query optimizer enabled, fully disabled,
  and with only `unused_columns` disabled (`ablation_optimizers_*.csv`).

Add `--quick` to run the ablations with small sizes and a single repetition,
e.g. `./run.sh indexes optimizers --quick`.

Each ablation writes the individual runs and a `*_summary.csv` with means and
ratios to `timings/`.
