"""Shared by the benchmarks: parallel runs, intervals and the record of where they ran."""
from __future__ import annotations

import json
import os
import platform
import subprocess
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
WORKERS = 3


def run_all(function, *columns) -> list:
    with ProcessPoolExecutor(WORKERS) as pool:
        return list(pool.map(function, *columns, chunksize=10))


def shell(*command: str) -> str:
    return subprocess.run(command, cwd=ROOT, capture_output=True, text=True).stdout.strip()


def rate(hits: int, n: int) -> dict:
    """A share with its 95% Wilson interval, which stays sensible at 0% and 100%."""
    z, p = 1.96, hits / n
    middle = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return {"hits": hits, "n": n, "rate": p, "low": max(0.0, middle - half), "high": min(1.0, middle + half)}


def mean(values) -> dict:
    values = np.asarray(values, dtype=float)
    half = 1.96 * values.std(ddof=1) / np.sqrt(len(values))
    return {"n": len(values), "mean": values.mean(), "low": values.mean() - half, "high": values.mean() + half}


def median(values) -> dict:
    """Median with a 95% interval from order statistics, plus the 10th and 90th percentiles."""
    values = np.sort(np.asarray(values, dtype=float))
    n = len(values)
    if n < 20:
        return {"n": n}
    reach = 0.98 * np.sqrt(n)
    return {"n": n, "median": float(np.median(values)), "low": values[int(n / 2 - reach)],
            "high": values[min(n - 1, int(np.ceil(n / 2 + reach)))],
            "p10": float(np.quantile(values, 0.1)), "p90": float(np.quantile(values, 0.9))}


def save(name: str, started: float, load_at_start: tuple, settings: dict, results: dict) -> None:
    changed = shell("git", "status", "--porcelain", "--", "rollout", "bench", "models")
    about = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": shell("git", "rev-parse", "--short", "HEAD") + (" plus uncommitted changes" if changed else ""),
        "machine": f"{shell('sysctl', '-n', 'machdep.cpu.brand_string') or platform.processor()}, "
                   f"{os.cpu_count()} cores, {platform.system()} {platform.release()}",
        "python": platform.python_version(), "numpy": version("numpy"), "workers": WORKERS,
        "seconds": round(time.time() - started),
        "load_average_before_and_after": [round(load_at_start[0], 1), round(os.getloadavg()[0], 1)],
    }
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{name}.json"
    content = {"about": about, "settings": settings, **results}
    path.write_text(json.dumps(content, indent=1, default=float) + "\n")
    print(f"{path.relative_to(ROOT)} written in {about['seconds']} s, load {about['load_average_before_and_after']}")
