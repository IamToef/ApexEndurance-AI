"""Score the next-lap models against the simple baselines (Phase 2.3, no network).

    uv run python scripts/evaluate_model.py                   # replay folds; test event not read
    uv run python scripts/evaluate_model.py --run-final-test  # once only, the owner decides when
"""

import argparse
import sys

import yaml

from apex.config import ROOT
from apex.ml.build import ML_CONFIG, ML_DIR
from apex.ml.model import run_final_test, run_folds


def show(part: dict) -> None:
    print(f"\n{part['evaluate']}  (train: {', '.join(part['train'])})  rows {part['rows']}")
    print(f"  {'method':16}{'MAE':>8}{'medAE':>8}{'no-slow':>9}   gain vs main [95%]"
          "        gain vs stint [95%]")
    methods = {f"baseline {k}": v for k, v in part["baselines"].items()} | part["models"]
    for name, s in methods.items():
        line = (f"  {name:16}{s['mae_s']:8.3f}{s['median_abs_error_s']:8.3f}"
                f"{s['mae_without_slow_s']:9.3f}")
        for c in s.get("vs", {}).values():
            low, high = c["ci95_s"]
            line += f"   {c['mae_gain_s']:+.3f} [{low:+.3f}, {high:+.3f}]"
        print(line)


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # Vietnamese conclusion on a cp1252 console
    # No abbreviations: `--run` must not silently spend the test event.
    p = argparse.ArgumentParser(allow_abbrev=False)
    p.add_argument("--run-final-test", action="store_true")
    a = p.parse_args()
    version = yaml.safe_load(ML_CONFIG.read_text("utf-8"))["version"]
    run = run_final_test if a.run_final_test else run_folds
    report = run(ML_DIR / version, ROOT / "docs" / "results")
    for fold in report["folds"]:
        show(fold)
    if "final_test" in report:
        print("\nFINAL TEST")
        show(report["final_test"])
    ratios = ", ".join(f"{k} {v:.3f}" for k, v in report["mean_mae_ratio"].items())
    n = len(report["judging_events"])
    print(f"\nselected {report['selected']} (fixed)")
    print(f"conclusion on: {', '.join(report['judging_events'])}")
    print(f"better than the baseline in {report['wins']}/{report['comparisons']} comparisons; "
          f"beats both baselines on {report['events_beating_both']}/{n} events")
    print(f"mean MAE ratio model/baseline (below 1 is better): {ratios}")
    print(report["conclusion"])
    print(report["caveats"])


if __name__ == "__main__":
    main()
