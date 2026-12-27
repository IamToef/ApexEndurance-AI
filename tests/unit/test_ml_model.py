"""Model evaluation on SYNTHETIC samples. Never reads data/ or writes docs/results/."""

import json
import runpy

import numpy as np
import pandas as pd
import pytest

from apex.config import ROOT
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
    assert [p.name for p in (tmp_path / "out").iterdir()] == ["phase_2_3_metrics.json"]
    fold = report["folds"][0]
    # 38 laps x 4 cars, minus lap 13/26/39 (not eligible) and lap 2 (no anchor).
    assert fold["rows"] == {"train": 136, "evaluate": 136,
                            "dropped_train": 4, "dropped_evaluate": 4}
    assert fold["missing_in_evaluate"]["green_stint_median_s"] == 8  # laps 3 and 4
    assert report["selected"] == "hgb"
    assert report["judging_events"] == ["b", "c"] and report["comparisons"] == 4
    assert "b, c" in report["caveats"]
    assert len(fold["models"]["hgb"]["vs"]["stint"]["ci95_s"]) == 2

    m.run_folds(data_dir, tmp_path / "again")
    name = "phase_2_3_metrics.json"
    assert (tmp_path / "out" / name).read_bytes() == (tmp_path / "again" / name).read_bytes()


def test_final_test_is_written_once_then_refused(data_dir, tmp_path):
    report = m.run_final_test(data_dir, tmp_path)
    final = report["final_test"]
    assert final["train"] == ["a", "b", "c"] and final["evaluate"] == "d"
    assert list(final["models"]) == ["hgb"]
    # run_folds never loads the test event, so equality means its rows did not touch the choice.
    folds_only = m.run_folds(data_dir, tmp_path / "folds")
    assert report["folds"] == folds_only["folds"]
    written = (tmp_path / "phase_2_3_final_test.json").read_bytes()
    with pytest.raises(FileExistsError):
        m.run_final_test(data_dir, tmp_path)
    assert (tmp_path / "phase_2_3_final_test.json").read_bytes() == written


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


def cmp(gain, low):
    return {"mae_gain_s": gain, "ci95_s": [low, gain + 1]}


def fold(event, mae, main, stint, low=0.1):
    """A scored fold where hgb has error `mae` against baselines with errors `main`, `stint`."""
    vs = {k: cmp(base - mae, low if base > mae else -1) for k, base in
          {"main": main, "stint": stint}.items()}
    return {"evaluate": event, "models": {"hgb": {"mae_s": mae, "vs": vs}},
            "baselines": {"main": {"mae_s": main}, "stint": {"mae_s": stint}}}


def test_conclusion_has_the_three_cases():
    assert m.conclude([cmp(1, 0.1)] * 4) == "Thắng mốc trên các chặng đã chấm"
    assert m.conclude([cmp(1, 0.1)] * 3 + [cmp(1, -0.1)]) == "Nhỉnh hơn, chưa chắc"
    assert m.conclude([cmp(1, 0.1)] * 3 + [cmp(-0.1, -1)]) == "Không thắng mốc"
    with pytest.raises(ValueError):  # all() of nothing would call it a win
        m.conclude([])
    # Beating only the main baseline is not a win.
    assert m._conclusion([fold("e", 1.0, 1.1, 0.9)])["conclusion"] == "Không thắng mốc"


def test_side_numbers_match_a_hand_calculation_and_never_change_the_label():
    folds = [fold("e", 1.0, 2.0, 4.0), fold("f", 3.0, 2.0, 4.0), fold("g", 1.0, 1.25, 0.8)]
    report = m._conclusion(folds)
    assert report["wins"] == 4 and report["comparisons"] == 6
    assert report["events_beating_both"] == 1
    assert report["mean_mae_ratio"]["main"] == pytest.approx((0.5 + 1.5 + 0.8) / 3)
    assert report["mean_mae_ratio"]["stint"] == pytest.approx((0.25 + 0.75 + 1.25) / 3)
    assert report["judging_events"] == ["e", "f", "g"]
    assert report["conclusion"] == "Không thắng mốc"  # although both mean ratios are below 1

    # Same gains and intervals, very different ratios: the label stays.
    small = m._conclusion([fold("e", 1.0, 2.0, 4.0)])
    large = m._conclusion([fold("e", 100.0, 101.0, 103.0)])
    assert small["mean_mae_ratio"] != large["mean_mae_ratio"]
    assert small["conclusion"] == large["conclusion"] == "Thắng mốc trên các chặng đã chấm"


def test_events_already_seen_in_2_2_never_reach_the_conclusion(data_dir, tmp_path, monkeypatch):
    assert m.SEEN_EVENTS == {"wec_2024_imola_race", "wec_2024_spa_race", "wec_2025_imola_race"}
    monkeypatch.setattr(m, "SEEN_EVENTS", {"b"})
    scored = {"b": fold("b", 9.0, 1.0, 1.0), "c": fold("c", 1.0, 2.0, 2.0)}
    monkeypatch.setattr(m, "score_fold", lambda _df, train, event, _c: scored[event])
    report = m.run_folds(data_dir, tmp_path / "out")
    assert [f["evaluate"] for f in report["folds"]] == ["b", "c"]  # still measured and written
    assert report["judging_events"] == ["c"] and report["comparisons"] == 2
    assert report["conclusion"] == "Thắng mốc trên các chặng đã chấm"


@pytest.mark.parametrize("run", [m.run_folds, m.run_final_test])
def test_no_judging_fold_stops_before_any_row_is_read(data_dir, tmp_path, monkeypatch, run):
    monkeypatch.setattr(m, "SEEN_EVENTS", {"b", "c"})
    monkeypatch.setattr(m.pd, "read_parquet", lambda *a, **k: pytest.fail("rows were read"))
    with pytest.raises(ValueError, match="no judging fold"):
        run(data_dir, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_final_test_concludes_on_its_own_two_comparisons(data_dir, tmp_path, monkeypatch):
    scored = {"b": fold("b", 9.0, 1.0, 1.0), "c": fold("c", 9.0, 1.0, 1.0),
              "d": fold("d", 1.0, 2.0, 2.0)}
    monkeypatch.setattr(m, "score_fold", lambda _df, train, event, _c: scored[event])
    report = m.run_final_test(data_dir, tmp_path)
    assert report["judging_events"] == ["d"] and report["comparisons"] == 2
    assert report["conclusion"] == "Thắng mốc trên các chặng đã chấm"


@pytest.mark.parametrize("name", ["phase_2_2_final_test.json", "phase_2_3_final_test.json",
                                  "old_final_test_v1.json"])
def test_any_existing_final_test_file_locks_the_test_event(data_dir, tmp_path, monkeypatch, name):
    (tmp_path / name).write_text("{}", "utf-8")
    monkeypatch.setattr(m, "load", lambda *a, **k: pytest.fail("test event was read"))
    with pytest.raises(FileExistsError, match="final_test"):
        m.run_final_test(data_dir, tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == [name]


def test_script_prints_the_report(data_dir, tmp_path, monkeypatch, capsys):
    script = runpy.run_path(str(ROOT / "scripts" / "evaluate_model.py"))["main"].__globals__
    config = tmp_path / "ml_dataset.yaml"
    config.write_text("version: fake\n", "utf-8")
    # Every path the script uses points at synthetic data or the temp directory.
    for key, value in {"ML_CONFIG": config, "ML_DIR": data_dir.parent, "ROOT": tmp_path}.items():
        monkeypatch.setitem(script, key, value)
    monkeypatch.setattr("sys.argv", ["evaluate_model.py"])
    script["main"]()
    out = capsys.readouterr().out
    assert "conclusion on: b, c" in out and "/4 comparisons" in out
    assert (tmp_path / "docs" / "results" / "phase_2_3_metrics.json").exists()
