"""Build the Phase 2.1 ML dataset from published event data (no network, no training).

    uv run python scripts/build_ml_dataset.py              # uses configs/ml_dataset.yaml
    uv run python scripts/build_ml_dataset.py --overwrite  # replace a version whose content changed
"""

import argparse
import json

from apex.ml.build import build


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--overwrite", action="store_true")
    a = p.parse_args()
    out = build(overwrite=a.overwrite)
    m = json.loads((out / "manifest.json").read_text("utf-8"))
    print(f"Dataset {m['version']} at {out}")
    print(f"content_sha256 {m['content_sha256']}")
    print(f"rows {m['rows']}")
    for k, v in m["by_event"].items():
        print(f"  {k:24} {v}")
    for k, v in m["by_split"].items():
        print(f"  {k:24} {v}")


if __name__ == "__main__":
    main()
