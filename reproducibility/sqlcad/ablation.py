"""Database-feature ablations for the SQLCAD reproducibility package.

We measure two features:

* ``indexes``: secondary ART indexes on every column used by the CAD joins.
* ``optimizers``: DuckDB's query optimizer, disabled entirely or for a single
  rule. The all-optimizers-off configuration replaces the old
  ``enable_optimizer=False`` option, which DuckDB 1.x no longer accepts.

Configurations are interleaved within each repetition and every individual run
is written to a long-format CSV (``ablation_<suite>_<scenario>.csv``) so that
ratios can be recomputed. A per-configuration summary is written next to it.
"""

import csv
import statistics
import threading
import time
from pathlib import Path

import duckdb as db

DEFAULT_TIMEOUT = 300

FIELDNAMES = ["suite", "scenario", "x", "rep", "config", "seconds", "result"]


class QueryTimeout(Exception):
    """Raised when a solve exceeds its wall-clock budget."""


def optimizer_rules(con):
    """Names of all query-optimizer rules, as reported by DuckDB."""
    return [
        row[0]
        for row in con.execute("SELECT * FROM duckdb_optimizers()").fetchall()
    ]


def all_optimizers():
    """Comma-separated list of every DuckDB optimizer rule."""
    con = db.connect(":memory:")
    try:
        return ",".join(optimizer_rules(con))
    finally:
        con.close()


def timed(con, solve, timeout=DEFAULT_TIMEOUT):
    """Wrap ``solve`` so each call is cancelled after ``timeout`` seconds."""

    def run(*args, **kwargs):
        stop = threading.Event()

        def watch():
            if stop.wait(timeout):
                return
            while not stop.is_set():
                con.interrupt()
                stop.wait(0.5)

        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
        try:
            return solve(*args, **kwargs)
        except db.InterruptException as exc:
            raise QueryTimeout(
                f"solve exceeded {timeout}s and was interrupted"
            ) from exc
        finally:
            stop.set()

    return run


def measure(
    suite,
    scenario,
    configs,
    sizes,
    repetitions,
    output_dir,
    timeout=DEFAULT_TIMEOUT,
    warmup=True,
):
    """Time each configuration over ``sizes``.

    ``configs`` is a list of ``(label, connect, make_solve)`` tuples.
    ``connect()`` returns a fresh connection and ``make_solve(con)`` returns a
    callable mapping a size to a result string. Configurations are interleaved
    within each repetition so that machine noise affects all of them equally.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"ablation_{suite}_{scenario}.csv"

    if warmup:
        for label, connect, make_solve in configs:
            con = connect()
            try:
                make_solve(con)(sizes[0])
            except Exception as exc:  # noqa: BLE001 - warm-up is best effort
                print(f"{suite}/{scenario}: warm-up {label} failed: {exc!r}")
            finally:
                con.close()

    rows = []
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
        writer.writeheader()

        print(f"{suite} / {scenario}:")
        header = " | ".join(f"{label:>18}" for label, *_ in configs)
        print(f"{'x':>4} | {header}")
        print("-" * (7 + 21 * len(configs)))

        for x in sizes:
            per_config = {label: [] for label, *_ in configs}
            aborted = False
            for rep in range(repetitions):
                for label, connect, make_solve in configs:
                    con = connect()
                    try:
                        solve = make_solve(con)
                        start = time.perf_counter()
                        result = timed(con, solve, timeout)(x)
                        seconds = time.perf_counter() - start
                    except QueryTimeout as exc:
                        print(f"  {label} x={x}: {exc}")
                        aborted = True
                        break
                    except Exception as exc:  # noqa: BLE001 - report and stop
                        print(f"  {label} x={x}: failed: {exc!r}")
                        aborted = True
                        break
                    finally:
                        con.close()

                    row = {
                        "suite": suite,
                        "scenario": scenario,
                        "x": x,
                        "rep": rep,
                        "config": label,
                        "seconds": seconds,
                        "result": result,
                    }
                    rows.append(row)
                    per_config[label].append(seconds)
                    writer.writerow(row)
                if aborted:
                    break
            handle.flush()
            cells = []
            for label, *_ in configs:
                if per_config[label]:
                    cells.append(f"{statistics.mean(per_config[label]):>18.4f}")
                else:
                    cells.append(f"{'--':>18}")
            print(f"{x:>4} | " + " | ".join(cells))
            if aborted:
                print(f"{suite}/{scenario}: stopping before x>{x}\n")
                break

    print(f"\nWrote {path}\n")
    return path


def summarize(path):
    """Write and print per-configuration means and ratios for one ablation CSV."""
    path = Path(path)
    with open(path, newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        return None

    labels = []
    for row in rows:
        if row["config"] not in labels:
            labels.append(row["config"])
    baseline = labels[0]

    grouped = {}
    for row in rows:
        key = (int(row["x"]), row["config"])
        grouped.setdefault(key, []).append(float(row["seconds"]))

    summary_path = path.with_name(path.stem + "_summary.csv")
    with open(summary_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "suite",
                "scenario",
                "x",
                "config",
                "mean",
                "stdev",
                "runs",
                "ratio",
            ],
        )
        writer.writeheader()

        x_values = sorted({key[0] for key in grouped})
        print(f"Summary for {path.name} (ratio = config / {baseline}):")
        print(f"{'x':>4} | " + " | ".join(f"{label:>18}" for label in labels))
        for x in x_values:
            baseline_mean = statistics.mean(grouped[(x, baseline)])
            cells = []
            for label in labels:
                values = grouped.get((x, label))
                if not values:
                    cells.append(f"{'--':>18}")
                    continue
                mean = statistics.mean(values)
                stdev = statistics.stdev(values) if len(values) > 1 else 0.0
                writer.writerow(
                    {
                        "suite": rows[0]["suite"],
                        "scenario": rows[0]["scenario"],
                        "x": x,
                        "config": label,
                        "mean": mean,
                        "stdev": stdev,
                        "runs": len(values),
                        "ratio": mean / baseline_mean,
                    }
                )
                cells.append(f"{mean:>10.4f} ({mean / baseline_mean:>4.2f}x)")
            print(f"{x:>4} | " + " | ".join(cells))
        print(f"Wrote {summary_path}\n")

    return summary_path
