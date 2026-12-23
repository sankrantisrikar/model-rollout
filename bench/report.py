"""Fill the tables in the documents from results/. With --check, only verify that they match.

  python -m bench.report [--check]
"""
from __future__ import annotations

import json
import re
import sys

from .common import RESULTS, ROOT

DOCUMENTS = [ROOT / "README.md", ROOT / "docs" / "benchmarks.md"]
POLICIES = {"fixed": "Fixed schedule", "repeated": "Repeated z-test", "guarded": "**Guarded**"}


def read(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text())


def table(head: list[str], rows: list[list[str]], left: int = 2) -> str:
    rule = ["---" if k < left else "---:" for k in range(len(head))]
    return "\n".join("| " + " | ".join(row) + " |" for row in [head, rule, *rows])


def percent(value: float) -> str:
    return f"{100 * value:.1f}%"


def share(r: dict) -> str:
    return f"{percent(r['rate'])} ({100 * r['low']:.1f} to {100 * r['high']:.1f})"


def number(m: dict) -> str:
    half = (m["high"] - m["low"]) / 2
    return f"{round(m['mean']):,} ± {half:,.0f}"  # round() so that no "-0" appears


def detection(m: dict) -> str:
    return f"{m['median']:.0f} ({m['p10']:.0f} to {m['p90']:.0f})" if "median" in m else "never"


def each_policy():
    for scenario in read("compare")["scenarios"].values():
        for name, label in POLICIES.items():
            yield scenario, label, scenario["policies"][name]


def good_table() -> str:
    rows = [[s["title"], label, share(p["rolled_back"]), detection(p["minutes_to_promote"])]
            for s, label, p in each_policy() if not s["harmful"]]
    return table(["Good version", "Policy", "False rollback (95%)", "Minutes to promote"], rows)


def bad_table() -> str:
    rows = [[s["title"], label, share(p["promoted"]), detection(p["minutes_to_detect"]), number(p["users_on_new"])]
            for s, label, p in each_policy() if s["harmful"]]
    return table(["Bad version", "Policy", "Missed (95%)", "Minutes to detect", "Users on it"], rows)


def details_table() -> str:
    rows = []
    for s, label, p in each_policy():
        reasons = ", ".join(f"{reason.removeprefix('worse: ')} {n}" for reason, n in sorted(p["reasons"].items()))
        early = str(p["stopped_before_harm"]["hits"]) if "stopped_before_harm" in p else ""
        rows.append([s["title"], label, reasons, early, str(p["ran_out_of_time"]["hits"]), number(p["extra_unsolved"])])
    return table(["Scenario", "Policy", "Reason for the last decision", "Rolled back before the harm",
                  "Ran out of time", "Extra unsolved questions"], rows)


def median_table() -> str:
    rows = [[s["title"], label, str(m["n"]), f"{m['median']:.0f} ({m['low']:.0f} to {m['high']:.0f})"]
            for s, label, p in each_policy() if s["harmful"] and "median" in (m := p["minutes_to_detect"])]
    return table(["Scenario", "Policy", "Detections", "Median minutes (95%)"], rows)


def truth_table() -> str:
    rows = []
    for s in read("compare")["scenarios"].values():
        t = s["truth"]
        gap = t["unsolved_difference"]
        rows.append([s["title"], percent(t["unsolved_old"]["mean"]), percent(t["unsolved_new"]["mean"]),
                     f"{100 * gap['mean']:+.2f} ± {50 * (gap['high'] - gap['low']):.2f}",
                     percent(t["slow_old"]["mean"]), percent(t["slow_new"]["mean"])])
    return table(["Scenario", "Unsolved, old", "Unsolved, new", "Difference in points", "Slow, old", "Slow, new"],
                 rows, 1)


def paired_table() -> str:
    rows = []
    for s in read("compare")["scenarios"].values():
        t = s["repeated_against_guarded"]
        mistake = "Missed" if s["harmful"] else "False rollback"
        rows.append([s["title"], mistake, str(t["only_repeated"]), str(t["only_guarded"]),
                     "< 0.001" if t["p"] < 0.001 else f"{t['p']:.3f}"])
    return table(["Scenario", "Mistake", "Only the z-test", "Only ours", "p (exact McNemar)"], rows)


def drift_table() -> str:
    rows = [[s["title"], share(s["drift_attention"]), detection(s["drift_attention_minutes"])]
            for s in read("compare")["scenarios"].values()]
    return table(["Scenario", "Attention raised (95%)", "Minutes after the drift began"], rows, 1)


def peeking_table() -> str:
    rows = [[str(row["looks"]), share(row["repeated"]), share(row["guarded"])]
            for row in read("peeking")["false_alarms"]]
    return table(["Times read", "z-test, false alarms", "Ours, false alarms"], rows, 0)


def price_table() -> str:
    rows = [[f"+{100 * row['harm']:.0f} points", f"{row['one_look']:,}", f"{row['ours_80_percent']:,.0f}",
             f"{row['ours_median']:,.0f}"] for row in read("peeking")["price"]]
    return table(["True harm", "z-test read once, 80% power", "Ours, 80% found by", "Ours, half found by"], rows, 1)


def runs_table() -> str:
    rows = []
    for name in ("compare", "peeking"):
        about = read(name)["about"]
        before, after = about["load_average_before_and_after"]
        rows.append([f"`results/{name}.json`", about["date"][:16].replace("T", " "), f"`{about['commit']}`",
                     f"{about['seconds']} s", f"{before} → {after}"])
    return table(["File", "Date (UTC)", "Commit", "Time", "Load average"], rows)


TABLES = {"good": good_table, "bad": bad_table, "details": details_table, "median": median_table,
          "truth": truth_table, "paired": paired_table, "drift": drift_table, "peeking": peeking_table,
          "price": price_table, "runs": runs_table}


def fill(text: str) -> str:
    def replace(match: re.Match) -> str:
        return f"<!-- table:{match[1]} -->\n{TABLES[match[1]]()}\n<!-- end -->"

    return re.sub(r"<!-- table:([a-z-]+) -->\n.*?<!-- end -->", replace, text, flags=re.S)


def main() -> None:
    stale = []
    for path in DOCUMENTS:
        old = path.read_text()
        new = fill(old)
        if new != old:
            stale.append(path.name)
            if "--check" not in sys.argv:
                path.write_text(new)
    if "--check" in sys.argv and stale:
        raise SystemExit(f"Tables do not match results/ in: {', '.join(stale)}. Run: python -m bench.report")
    print("Tables updated." if stale else "Tables match the result files.")


if __name__ == "__main__":
    main()
