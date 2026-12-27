"""Phase 2.2 model evaluation on SYNTHETIC samples. Never reads data/ or writes docs/results/."""

import json

import numpy as np
import pandas as pd
import pytest

from apex.ml import model as m
from apex.ml.build import make_splits
from apex.ml.dataset import COLUMNS, FEATURE_COLUMNS

EVENTS = {"a": "train", "b": "train", "c": "validation", "d": "test"}
BASE_S = {"a": 106.0, "b": 148.0, "c": 107.0, "d": 149.0}


def fake_samples() -> pd.DataFrame:
    rng = np.random.default_rng(0)
    rows = []
    for event, split in EVENTS.items():
        for car in range(4):
            for lap in range(2, 40):
                row = dict.fromkeys(COLUMNS, 0)
                row.update({c: BASE_S[event] + rng.normal() for c in FEATURE_COLUMNS
                            if c.endswith("_s")})
                row.update({
                    "event_key": event, "split": split, "car_number": str(car),
                    "lap_number": lap, "driver_key": f"d{car}", "lap_in_stint": lap % 10 + 1,
                    "last_lap_type": ["green", "in_lap", "out_lap"][lap % 3],
                    "last_track_status": "green",
                    "laps_since_caution": np.nan if lap < 8 else float(lap - 7),
                    "target_lap_time_s": BASE_S[event] + rng.normal(),
                    "target_slow_retrospective": lap % 11 == 0, "eval_eligible": lap % 13 != 0,
                })
                if lap == 2:  # no green lap yet: no anchor, so the row is not used
                    row["green_last5_median_s"] = np.nan
                if lap <= 4:
                    row["green_stint_median_s"] = np.nan
                rows.append(row)
    return pd.DataFrame(rows)[[*COLUMNS, "split"]]


def write_dataset(path, samples, features=FEATURE_COLUMNS):
    path.mkdir(parents=True)
    samples.to_parquet(path / "samples.parquet", index=False)
    splits = make_splits(EVENTS, {e: f"2024-0{i}" for i, e in enumerate(EVENTS, 1)})
    (path / "splits.json").write_text(json.dumps(splits), "utf-8")
    manifest = {"version": "fake", "content_sha256": "0" * 64, "features": features}
    (path / "manifest.json").write_text(json.dumps(manifest), "utf-8")
    return path


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory):
    return write_dataset(tmp_path_factory.mktemp("ml") / "fake", fake_samples())


def test_inputs_come_only_from_feature_columns():
    assert set(m.INPUTS) <= set(FEATURE_COLUMNS)
    assert m.ANCHOR not in m.INPUTS


def test_default_run_never_loads_the_test_event(data_dir, tmp_path):
    assert set(m.load(data_dir)[0].event_key) == {"a", "b", "c"}
    report = m.run_folds(data_dir, tmp_path / "out")
    assert [f["evaluate"] for f in report["folds"]] == ["b", "c"]
    assert [p.name for p in (tmp_path / "out").iterdir()] == ["phase_2_2_metrics.json"]
    fold = report["folds"][0]
    # 38 laps x 4 cars, minus lap 13/26/39 (not eligible) and lap 2 (no anchor).
    assert fold["rows"] == {"train": 136, "evaluate": 136,
                            "dropped_train": 4, "dropped_evaluate": 4}
    assert fold["missing_in_evaluate"]["green_stint_median_s"] == 8  # laps 3 and 4
    assert report["selected"] in m.CANDIDATES
    assert len(fold["models"]["hgb"]["vs"]["stint"]["ci95_s"]) == 2

    m.run_folds(data_dir, tmp_path / "again")
    name = "phase_2_2_metrics.json"
    assert (tmp_path / "out" / name).read_bytes() == (tmp_path / "again" / name).read_bytes()


def test_final_test_is_written_once_then_refused(data_dir, tmp_path):
    report = m.run_final_test(data_dir, tmp_path)
    final = report["final_test"]
    assert final["train"] == ["a", "b", "c"] and final["evaluate"] == "d"
    assert list(final["models"]) == [report["selected"]]
    assert report["caveats"].startswith("Chỉ có 1 chặng chấm.")  # concluded on the test event only
    # run_folds never loads the test event, so equality means its rows did not touch the choice.
    folds_only = m.run_folds(data_dir, tmp_path / "folds")
    assert all(report[k] == folds_only[k] for k in ("folds", "selection_scores", "selected"))
    written = (tmp_path / "phase_2_2_final_test.json").read_bytes()
    with pytest.raises(FileExistsError):
        m.run_final_test(data_dir, tmp_path)
    assert (tmp_path / "phase_2_2_final_test.json").read_bytes() == written


@pytest.mark.parametrize("name", m.CANDIDATES)
def test_predictions_ignore_targets_and_other_rows(name):
    df = fake_samples()
    model = m.fit(name, m.usable(df, ["a"])[0])
    rows = m.usable(df, ["b"])[0]
    expected = m.predict(model, rows)
    changed = rows.assign(target_lap_time_s=999.0, target_lap_type="x", target_quality_issue=True,
                          target_slow_retrospective=True, eval_eligible=False, replay_seq=-1)
    assert np.array_equal(m.predict(model, changed), expected)
    np.testing.assert_allclose(m.predict(model, rows.iloc[5:9]), expected[5:9], rtol=0, atol=1e-9)


@pytest.mark.parametrize("name", m.CANDIDATES)
def test_learned_difference_carries_over_to_another_track(name):
    df = fake_samples()
    df["target_lap_time_s"] = df.last_lap_s + 5 + np.random.default_rng(1).normal(0, 0.1, len(df))
    rows = m.usable(df, ["b"])[0]  # about 42 s slower than the training track
    error = m.predict(m.fit(name, m.usable(df, ["a"])[0]), rows) - rows.target_lap_time_s
    assert error.abs().mean() < 1


def test_fold_scores_match_a_direct_calculation(monkeypatch):
    def fake_fit(name, train):
        assert set(train.event_key) == {"a"}

    monkeypatch.setattr(m, "fit", fake_fit)
    monkeypatch.setattr(m, "predict", lambda _, rows: (
        rows.target_lap_time_s + np.where(rows.target_slow_retrospective, 10, 3)).to_numpy())
    df = fake_samples()
    fold = m.score_fold(df, ["a"], "b", ["hgb"])
    rows = m.usable(df, ["b"])[0].to_dict("records")
    n_slow = sum(r["target_slow_retrospective"] for r in rows)
    mae = 3 + 7 * n_slow / len(rows)
    main = np.mean([abs(r["target_lap_time_s"] - r["green_last5_median_s"]) for r in rows])
    stint = np.mean([abs(r["target_lap_time_s"] - (
        r["green_last5_median_s"] if np.isnan(r["green_stint_median_s"])
        else r["green_stint_median_s"])) for r in rows])
    scores = fold["models"]["hgb"]
    assert scores["mae_s"] == pytest.approx(mae)
    assert scores["median_abs_error_s"] == pytest.approx(3)
    assert scores["mae_without_slow_s"] == pytest.approx(3)
    assert scores["mae_ratio_to_main"] == pytest.approx(mae / main)
    for name, baseline in {"main": main, "stint": stint}.items():
        assert fold["baselines"][name]["mae_s"] == pytest.approx(baseline)
        gain, (low, high) = scores["vs"][name]["mae_gain_s"], scores["vs"][name]["ci95_s"]
        assert gain == pytest.approx(baseline - mae)
        assert low < gain < high


def test_renamed_column_or_other_feature_list_is_refused(tmp_path):
    renamed = write_dataset(tmp_path / "renamed",
                            fake_samples().rename(columns={"last_lap_s": "lap_s"}))
    with pytest.raises(ValueError, match="last_lap_s"):
        m.load(renamed)
    swapped = write_dataset(tmp_path / "swapped", fake_samples()[["split", *COLUMNS]])
    with pytest.raises(ValueError, match="order differs"):
        m.load(swapped)
    other = write_dataset(tmp_path / "other", fake_samples(), features=FEATURE_COLUMNS[:-1])
    with pytest.raises(ValueError, match="FEATURE_COLUMNS"):
        m.load(other)


def test_fit_stops_on_empty_column_and_on_non_convergence(monkeypatch):
    train = m.usable(fake_samples(), ["a"])[0]
    with pytest.raises(ValueError, match="laps_since_caution"):
        m.fit("huber", train.assign(laps_since_caution=np.nan))
    real = m.make_model
    monkeypatch.setattr(m, "make_model", lambda n: real(n).set_params(model__max_iter=1))
    with pytest.raises(m.ConvergenceWarning):
        m.fit("huber", train)


def test_bootstrap_resamples_whole_cars():
    cars = pd.Series(["1"] * 3 + ["2"] * 5)
    assert m.bootstrap_ci(np.full(8, 0.5), cars) == [0.5, 0.5]
    low, high = m.bootstrap_ci(np.r_[np.zeros(3), np.ones(5)], cars)
    assert (low, high) == (0.0, 1.0)  # only whole-car draws can reach either end
    # 3 cars: all draws hit the same car with p = 1/27, inside a 95% interval but not a 90% one.
    assert m.bootstrap_ci(np.array([0, 0.5, 1]), pd.Series(["1", "2", "3"])) == [0.0, 1.0]
    # Rows are pooled, so a car with 1 row barely counts next to cars with 100.
    sizes = [1, 100, 100, 100, 100, 100]
    cars = pd.Series(np.repeat(list("123456"), sizes))
    assert m.bootstrap_ci(np.r_[1.0, np.zeros(500)], cars)[1] < 0.02


def test_conclusion_has_the_three_cases():
    def cmp(gain, low):
        return {"mae_gain_s": gain, "ci95_s": [low, gain + 1]}

    assert m.conclude([cmp(1, 0.1)] * 4) == "Thắng mốc trên các chặng đã chấm"
    assert m.conclude([cmp(1, 0.1)] * 3 + [cmp(1, -0.1)]) == "Nhỉnh hơn, chưa chắc"
    assert m.conclude([cmp(1, 0.1)] * 3 + [cmp(-0.1, -1)]) == "Không thắng mốc"
    # Beating only the main baseline is not a win.
    fold = {"models": {"hgb": {"vs": {"main": cmp(1, 0.1), "stint": cmp(-0.1, -1)}}}}
    assert m._conclusion({"selected": "hgb"}, [fold])["conclusion"] == "Không thắng mốc"


def test_selection_prefers_huber_unless_hgb_is_clearly_lower():
    assert m.choose({"huber": 0.95, "hgb": 0.945}) == "huber"
    assert m.choose({"huber": 0.95, "hgb": 0.93}) == "hgb"
    assert m.choose({"huber": 0.90, "hgb": 0.93}) == "huber"
