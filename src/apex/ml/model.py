"""Next-lap time models scored against simple baselines (Phase 2.2, re-measured in 2.3).

Specs: docs/specs/2026-12-27-mo-hinh-du-doan-vong.md and
2026-12-27-them-chang-dua-do-lai-mo-hinh.md. Candidates, hyperparameters, inputs, the selected
model and the conclusion rules were fixed before the result they judge was seen: do not tune them.
"""

import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.exceptions import ConvergenceWarning
from sklearn.impute import SimpleImputer
from sklearn.linear_model import HuberRegressor
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from apex.ml.dataset import COLUMNS, FEATURE_COLUMNS

SEED = 42
N_BOOTSTRAP = 2000
METRICS_FILE = "phase_2_3_metrics.json"
FINAL_TEST_FILE = "phase_2_3_final_test.json"

TARGET = "target_lap_time_s"
ANCHOR = "green_last5_median_s"  # main baseline; models learn the difference from it
BASELINES = {"main": ANCHOR, "stint": "green_stint_median_s"}
CANDIDATES = ["huber", "hgb"]
SELECTED = "hgb"  # picked in 2.2, before any judging event was used; never re-selected
# Looked at during 2.2: still scored and reported, never part of the conclusion.
SEEN_EVENTS = {"wec_2024_imola_race", "wec_2024_spa_race", "wec_2025_imola_race"}
RELATIVE = ["last_lap_s", "green_last3_median_s", "green_last3_mean_s", "green_last5_mean_s",
            "green_car_median_s", "green_driver_median_s", "green_stint_median_s",
            "green_stint_best_s"]
COUNTS = ["lap_in_stint", "stint_number", "green_laps_so_far", "green_driver_laps",
          "green_stint_laps", "caution_laps_so_far", "laps_since_caution"]
CATEGORY = ["last_lap_type"]
INPUTS = RELATIVE + COUNTS + CATEGORY
CAVEATS = ("Khoảng tin cậy chỉ phản ánh khác biệt giữa các xe trong một chặng, không phản ánh "
           "khác biệt giữa các chặng, và có thể hẹp hơn thực tế vì các xe cùng chịu một diễn "
           "biến đường đua.")


def load(data_dir: Path, final_test: bool = False) -> tuple[pd.DataFrame, dict, dict]:
    """Samples, splits and manifest. Rows of the test event are read only if `final_test`."""
    data_dir = Path(data_dir)
    manifest = json.loads((data_dir / "manifest.json").read_text("utf-8"))
    splits = json.loads((data_dir / "splits.json").read_text("utf-8"))
    if manifest["features"] != FEATURE_COLUMNS:
        raise ValueError("manifest features differ from FEATURE_COLUMNS; rebuild the dataset")
    # Before any row is read or model fitted: an old dataset must not spend the test event.
    if all(f["evaluate"] in SEEN_EVENTS for f in splits["replay_folds"]):
        raise ValueError(f"{data_dir} has no judging fold: every scored event was seen in 2.2")
    path = data_dir / "samples.parquet"
    names, expected = pq.read_schema(path).names, [*COLUMNS, "split"]
    if names != expected:
        raise ValueError(f"{path} columns differ from the current schema: "
                         f"missing {[c for c in expected if c not in names]}, "
                         f"unexpected {[c for c in names if c not in expected]} "
                         "(both empty means the order differs)")
    allowed = splits["splits"]["train"] + splits["splits"]["validation"]
    if final_test:
        allowed += splits["splits"]["test"]
    df = pd.read_parquet(path, filters=[("event_key", "in", allowed)])
    return df, splits, manifest


def usable(df: pd.DataFrame, events: list[str]) -> tuple[pd.DataFrame, int]:
    """Rows every method is fitted and scored on, and how many lack the anchor."""
    rows = df[df.event_key.isin(events) & df.eval_eligible]
    kept = rows[rows[ANCHOR].notna()]
    return kept, len(rows) - len(kept)


def model_inputs(rows: pd.DataFrame) -> pd.DataFrame:
    features = rows[FEATURE_COLUMNS]  # nothing outside this list can reach a model
    relative = features[RELATIVE].sub(features[ANCHOR], axis=0)
    return relative.join(features[COUNTS + CATEGORY])


def make_model(name: str) -> Pipeline:
    if name == "huber":
        numeric = make_pipeline(SimpleImputer(strategy="median", add_indicator=True),
                                StandardScaler())
        estimator = HuberRegressor(max_iter=1000)
    else:
        numeric = "passthrough"
        estimator = HistGradientBoostingRegressor(
            loss="absolute_error", learning_rate=0.05, max_iter=300, max_depth=3,
            min_samples_leaf=50, early_stopping=False, random_state=SEED)
    prepare = ColumnTransformer([
        ("numeric", numeric, RELATIVE + COUNTS),
        ("category", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CATEGORY),
    ])
    return Pipeline([("prepare", prepare), ("model", estimator)])


def fit(name: str, train: pd.DataFrame) -> Pipeline:
    x = model_inputs(train)
    empty = [c for c in x.columns if x[c].isna().all()]
    if empty:  # hgb would fail obscurely and huber would silently drop the column
        raise ValueError(f"inputs entirely empty in the training rows: {empty}")
    model = make_model(name)
    with warnings.catch_warnings():
        warnings.simplefilter("error", ConvergenceWarning)
        model.fit(x, train[TARGET] - train[ANCHOR])
    return model


def predict(model: Pipeline, rows: pd.DataFrame) -> np.ndarray:
    return rows[ANCHOR].to_numpy() + model.predict(model_inputs(rows))


def bootstrap_ci(gain: np.ndarray, cars: pd.Series) -> list[float]:
    """95% interval of the mean per-row gain, resampling whole cars with replacement."""
    per_car = pd.Series(gain).groupby(cars.to_numpy()).agg(["sum", "count"])
    pick = np.random.default_rng(SEED).integers(len(per_car), size=(N_BOOTSTRAP, len(per_car)))
    means = per_car["sum"].to_numpy()[pick].sum(1) / per_car["count"].to_numpy()[pick].sum(1)
    return np.percentile(means, [2.5, 97.5]).tolist()


def score_fold(df: pd.DataFrame, train_events: list[str], event: str,
               candidates: list[str]) -> dict:
    train, dropped_train = usable(df, train_events)
    test, dropped_test = usable(df, [event])
    actual = test[TARGET].to_numpy()
    slow = test.target_slow_retrospective.to_numpy(dtype=bool)

    def scores(error):
        return {"mae_s": float(error.mean()), "median_abs_error_s": float(np.median(error)),
                "mae_without_slow_s": float(error[~slow].mean())}

    # A car without a green lap in this stint yet falls back to the main baseline.
    baseline_errors = {k: np.abs(actual - test[c].fillna(test[ANCHOR]).to_numpy())
                       for k, c in BASELINES.items()}
    models = {}
    for name in candidates:
        error = np.abs(actual - predict(fit(name, train), test))
        models[name] = scores(error) | {
            "mae_ratio_to_main": float(error.mean() / baseline_errors["main"].mean()),
            "vs": {k: {"mae_gain_s": float(base.mean() - error.mean()),
                       "ci95_s": bootstrap_ci(base - error, test.car_number)}
                   for k, base in baseline_errors.items()},
        }
    return {
        "train": train_events, "evaluate": event,
        "rows": {"train": len(train), "evaluate": len(test),
                 "dropped_train": dropped_train, "dropped_evaluate": dropped_test},
        "missing_in_evaluate": {c: int(n) for c, n in model_inputs(test).isna().sum().items()},
        "baselines": {k: scores(e) for k, e in baseline_errors.items()},
        "models": models,
    }


def conclude(comparisons: list[dict]) -> str:
    if not comparisons:  # all() of nothing would read as a win
        raise ValueError("no comparisons to conclude from: no judging event was scored")
    if not all(c["mae_gain_s"] > 0 for c in comparisons):
        return "Không thắng mốc"
    if all(c["ci95_s"][0] > 0 for c in comparisons):
        return "Thắng mốc trên các chặng đã chấm"
    return "Nhỉnh hơn, chưa chắc"


def _replay(df: pd.DataFrame, splits: dict, manifest: dict) -> dict:
    """Both candidates on the replay folds."""
    folds = [{"fold": f["fold"]} | score_fold(df, f["train"], f["evaluate"], CANDIDATES)
             for f in splits["replay_folds"]]
    return {
        "dataset_version": manifest["version"], "content_sha256": manifest["content_sha256"],
        "seed": SEED, "bootstrap_samples": N_BOOTSTRAP, "sklearn_version": sklearn.__version__,
        "inputs": INPUTS, "folds": folds, "selected": SELECTED,
    }


def _conclusion(scored: list[dict]) -> dict:
    """Label and side numbers from `scored` only; the side numbers never change the label."""
    models = [f["models"][SELECTED] for f in scored]
    comparisons = [c for s in models for c in s["vs"].values()]
    label = conclude(comparisons)
    events = [f["evaluate"] for f in scored]
    return {
        "conclusion": label,
        "judging_events": events,
        "wins": sum(c["mae_gain_s"] > 0 for c in comparisons),
        "comparisons": len(comparisons),
        "mean_mae_ratio": {
            k: float(np.mean([s["mae_s"] / f["baselines"][k]["mae_s"]
                              for s, f in zip(models, scored, strict=True)]))
            for k in BASELINES},
        "events_beating_both": sum(all(c["mae_gain_s"] > 0 for c in s["vs"].values())
                                   for s in models),
        "caveats": f"Kết luận chỉ dựa trên {len(events)} chặng: {', '.join(events)}. {CAVEATS}",
    }


def _write(report: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", "utf-8", newline="\n")


def run_folds(data_dir: Path, out_dir: Path) -> dict:
    report = _replay(*load(data_dir))
    report |= _conclusion([f for f in report["folds"] if f["evaluate"] not in SEEN_EVENTS])
    _write(report, Path(out_dir) / METRICS_FILE)
    return report


def run_final_test(data_dir: Path, out_dir: Path) -> dict:
    """Score the selected model on the reserved test event. Refused if ever done before."""
    # Any final-test file, not just this phase's: a new file name must not reopen the test event.
    done = sorted(p.name for p in Path(out_dir).glob("*final_test*.json"))
    if done:
        raise FileExistsError(f"{out_dir} holds {done}: the test event has already been scored")
    df, splits, manifest = load(data_dir, final_test=True)
    report = _replay(df, splits, manifest)
    final = splits["final_test"]
    [event] = final["evaluate"]
    report["final_test"] = score_fold(df, final["train"], event, [SELECTED])
    report |= _conclusion([report["final_test"]])
    _write(report, Path(out_dir) / FINAL_TEST_FILE)
    return report
