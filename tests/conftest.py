"""SYNTHETIC fixtures shaped like OpenWEC API responses. Not real race data."""

import pytest


def fmt(seconds: float, clock: bool = False) -> str:
    h, rem = divmod(seconds, 3600)
    mins, s = divmod(rem, 60)
    return f"{int(h)}:{int(mins):02d}:{s:06.3f}" if h or clock else f"{int(mins)}:{s:06.3f}"


def make_laps(car, times, pit_in=(), flags=None, drivers=None, start_tod=14 * 3600):
    """Build consistent lap rows. pit_in: lap numbers ending in the pit lane."""
    flags, drivers = flags or {}, drivers or {}
    rows, elapsed, driver = [], 0.0, "Ann ALPHA"
    for n, t in enumerate(times, start=1):
        elapsed += t
        driver = drivers.get(n, driver)
        rows.append({
            "car_number": car, "driver_name": driver, "lap_number": n, "lap_time_s": t,
            "s1_s": round(t * 0.3, 3), "s2_s": round(t * 0.45, 3),
            "s3_s": round(t - round(t * 0.3, 3) - round(t * 0.45, 3), 3),
            "kph": 200.0, "top_speed_kph": 260.0, "lap_improvement": False,
            "crossing_finish_in_pit": n in pit_in, "flag_at_fl": flags.get(n, "GF"),
            "pit_time_s": 1.0 if (n - 1) in pit_in else None,
            "elapsed_raw": fmt(round(elapsed, 3)), "hour_raw": fmt((start_tod + elapsed) % 86400, clock=True),
        })
    return rows


# Car 1 (focus): stop at lap 5 with driver change, FCY on lap 8, 3 is an unexplained slow lap.
CAR1 = make_laps("1", [130, 100, 110, 100, 120, 130, 100, 140, 105, 100], pit_in={5},
                 flags={8: "FCY"}, drivers={6: "Bob BRAVO"})
CAR2 = make_laps("2", [131, 101, 101, 102, 101, 101, 102, 101, 101, 101], drivers={1: "Cy Charlie"})


def driver(i, first, last, slot):
    return {"id": i, "slot": slot, "first_name": first, "last_name": last, "country": None,
            "imsa_rating": None}


RESULTS = [
    {"position": 1, "car_number": "2", "car_class": "LMGT3", "vehicle": "Other GT3",
     "team": "Rival Team", "tyre_supplier": "Goodyear", "status": "Classified",
     "laps_completed": 10, "total_time_s": 1042.0, "gap_to_first_s": None, "fl_lap_number": 2,
     "fl_time_s": 101.0, "fl_kph": 200.0, "drivers": [driver(3, "Cy", "Charlie", 1)]},
    {"position": 2, "car_number": "1", "car_class": "LMGT3", "vehicle": "Corvette Z06 LMGT3.R",
     "team": "TF Sport", "tyre_supplier": "Goodyear", "status": "Classified",
     "laps_completed": 10, "total_time_s": 1135.0, "gap_to_first_s": 93.0, "fl_lap_number": 2,
     "fl_time_s": 100.0, "fl_kph": 200.0,
     "drivers": [driver(1, "Ann", "Alpha", 1), driver(2, "Bob", "BRAVO", 2)]},
    {"position": 3, "car_number": "9", "car_class": "HYPERCAR", "vehicle": "Proto",
     "team": "Fast", "tyre_supplier": "Michelin", "status": "Classified", "laps_completed": 12,
     "total_time_s": 1000.0, "gap_to_first_s": None, "fl_lap_number": 2, "fl_time_s": 80.0,
     "fl_kph": 250.0, "drivers": []},
]

EVENT = {"series": "WEC", "year": 2025, "event": "SPA FRANCORCHAMPS", "session": "Race",
         "classes": ["LMGT3"], "focus": {"team": "TF Sport", "vehicle": "Corvette"}}


class FakeAPI:
    """Answers the OpenWEC paths used by ingestion; records calls."""

    def __init__(self):
        self.calls = []
        self.fail = {}  # path -> list of exceptions to raise first
        self.race_id = 772  # change to simulate the source resolving another session
        self.laps = {"1": CAR1, "2": CAR2}  # per-car lap responses

    def __call__(self, path, params=None):
        self.calls.append(path)
        if self.fail.get(path):
            raise self.fail[path].pop(0)
        if path.endswith("/events"):
            return [{"id": 104, "raw_id": "03_SPA", "name": "SPA FRANCORCHAMPS", "round": 3}]
        if path.endswith("/sessions"):
            return [{"id": 771, "name": "Qualifying", "session_type": "Qualifying",
                     "session_at": None},
                    {"id": self.race_id, "name": "Race", "session_type": "Race",
                     "session_at": "2025-05-10 14:00:00+00"}]
        if path == f"/sessions/{self.race_id}":
            return {"id": self.race_id, "raw_id": "x_Race", "name": "Race", "session_type": "Race",
                    "session_at": "2025-05-10 14:00:00+00", "imsa_series": None,
                    "snapshot_hour": None}
        if path.endswith("/results"):
            return RESULTS
        if path.endswith("/race-control"):
            return [{"flag": "FCY", "label": "Full Course Yellow", "start_lap": 8, "end_lap": 8,
                     "duration_laps": 1}]
        if "/laps/" in path:
            return self.laps[path.rsplit("/", 1)[1]]
        if path.endswith("/stints"):
            car = params["car"]
            return [{"car_number": car, "stint_number": i} for i in range(1, 3 if car == "1" else 2)]
        raise AssertionError(f"unexpected path {path}")


@pytest.fixture
def fake_api(monkeypatch):
    import openwec.session

    from apex.ingestion import openwec_source

    api = FakeAPI()
    monkeypatch.setattr(openwec.session, "_get", api)
    monkeypatch.setattr(openwec_source, "sdk_get", api)
    return api
