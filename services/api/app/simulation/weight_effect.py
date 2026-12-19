"""Level 2 around the Hall model: what it starts from, the runs that make the band, and the comparison with real
weights. `run` depends on its input only, so a stored run can be repeated exactly (NFR11)."""

import csv
from collections.abc import Mapping, Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.safety.dri import Dri
from app.simulation.hall_adult import OutOfRange, Sex, resting_kcal, simulate

HORIZON_DAYS = 84
WEEKS = (4, 8, 12)
DEFAULT_LEVEL = "low_active"  # PAL 1.6, always labelled as an assumption
RECORDED_WINDOW = 14
RECORDED_MIN_DAYS = 7
PLAUSIBLE_PAL = (1.4, 2.4)  # sustainable range named by the reference package (WHO/FAO energy requirements)
INTAKE_STEPS = (0.9, 1.0, 1.1)
PAL_STEPS = (-0.1, 0.0, 0.1)


@lru_cache
def pal_values(folder: Path) -> dict[str, float]:
    with (folder / "pal_categories.csv").open(encoding="utf-8", newline="") as f:
        return {r["activity"]: float(r["pal"]) for r in csv.DictReader(f)}


LEVEL_NAME = {"inactive": "inactive", "low_active": "low active", "active": "active", "very_active": "very active"}


def baseline(
    *,
    age: int,
    sex: Sex,
    height_cm: float,
    weight_kg: float,
    levels: Sequence[str],
    recorded_kcal: Sequence[float],
    pal_table: Mapping[str, float],
    dri: Dri,
) -> dict[str, Any]:
    """Activity level and usual daily energy, each with the reason it was chosen."""
    if levels:
        pal = round(sum(pal_table[x] for x in levels) / len(levels), 2)
        names = ", ".join(dict.fromkeys(LEVEL_NAME[x] for x in levels))
        pal_text = f"Activity level {pal:g}, from {len(levels)} day(s) you recorded in the last week ({names})."
        pal_source = "recorded"
    else:
        pal, pal_source = pal_table[DEFAULT_LEVEL], "assumed"
        pal_text = f"Activity level {pal:g} (low active) is assumed, because you recorded none in the last week."
    level = min(pal_table, key=lambda k: abs(pal_table[k] - pal))
    rmr = resting_kcal(weight_kg, height_cm / 100, age, sex)
    need = dri.energy_need_range(age, sex, height_cm, weight_kg, level)
    if need is None:  # the official equations start at 19
        kcal, source = pal * rmr, "model"
        text = f"About {kcal:,.0f} kcal a day keeps your weight steady, from the model's own resting-energy equation."
    else:
        kcal, source = need[1], "eer"
        text = (
            f"About {kcal:,.0f} kcal a day keeps your weight steady: the Estimated Energy Requirement for your age, "
            f"sex, height, weight and a {LEVEL_NAME[level]} day."
        )
    if len(recorded_kcal) >= RECORDED_MIN_DAYS:
        mean = sum(recorded_kcal) / len(recorded_kcal)
        low, high = (x * rmr for x in PLAUSIBLE_PAL)
        if low <= mean <= high:
            kcal, source = mean, "recorded"
            text = (
                f"About {mean:,.0f} kcal a day, the average of {len(recorded_kcal)} complete days you logged in the "
                "last two weeks, taken as what keeps your weight steady."
            )
        else:
            text += (
                f" Your logged days average {mean:,.0f} kcal, which does not fit your body size, so some food is "
                "probably not logged. That average was not used."
            )
    else:
        text += f" Your own log is used once {RECORDED_MIN_DAYS} of the last {RECORDED_WINDOW} days are complete."
    return {
        "pal": pal, "pal_source": pal_source, "pal_text": pal_text,
        "energy_kcal": round(kcal, 1), "energy_source": source, "energy_text": text,
    }  # fmt: skip


def run(inputs: Mapping[str, Any]) -> dict[str, Any]:
    """Inputs: person {age, sex, height_cm, weight_kg}, pal, energy_kcal, swap_kcal (energy of B minus A).

    "Current" keeps today's pattern. Each option makes the swap 1 to 7 times a week, as an even daily change. The
    difference between two lines compares runs with the same doubts, so it is narrower than either band.
    """
    p = inputs["person"]
    energy, swap = float(inputs["energy_kcal"]), float(inputs["swap_kcal"])
    days = int(inputs.get("days", HORIZON_DAYS))

    def weights(change: float, intake: float, pal_step: float) -> list[float]:
        line = simulate(
            weight_kg=float(p["weight_kg"]), height_m=float(p["height_cm"]) / 100, age=float(p["age"]), sex=p["sex"],
            pal=float(inputs["pal"]) + pal_step, change_kcal=change, intake_kcal=energy * intake, need_kcal=energy,
            days=days,
        )  # fmt: skip
        return [d.weight for d in line]

    corners = [(i, s) for i in INTAKE_STEPS for s in PAL_STEPS]
    try:
        stay = {c: weights(0.0, *c) for c in corners}
        options = []
        for times in range(1, 8):
            daily = swap * times / 7
            runs = {(c, k): weights(daily * k, *c) for c in corners for k in INTAKE_STEPS}
            options.append(
                {
                    "times_per_week": times,
                    "daily_change_kcal": round(daily, 1),
                    "line": _band(runs[((1.0, 0.0), 1.0)], list(runs.values())),
                    "difference": [
                        {"weeks": w} | _difference(runs, stay, 7 * w) for w in WEEKS if 7 * w <= days
                    ],
                }
            )  # fmt: skip
    except OutOfRange:
        return {
            "status": "not_run",
            "reasons": [
                {"code": "out_of_range", "fix": None,
                 "text": "The model's equations do not give a possible result for this body size and change."}
            ],
        }  # fmt: skip
    return {
        "status": "done",
        "start_kg": round(float(p["weight_kg"]), 2),
        "days": days,
        "current": _band(stay[(1.0, 0.0)], list(stay.values())),
        "options": options,
    }


def _band(middle: Sequence[float], every: Sequence[Sequence[float]]) -> dict[str, list[float]]:
    return {
        "mid": [round(x, 2) for x in middle],
        "low": [round(min(day), 2) for day in zip(*every, strict=True)],
        "high": [round(max(day), 2) for day in zip(*every, strict=True)],
    }


def _difference(
    runs: Mapping[tuple[tuple[float, float], float], Sequence[float]],
    stay: Mapping[tuple[float, float], Sequence[float]],
    day: int,
) -> dict[str, float]:
    every = [line[day] - stay[corner][day] for (corner, _), line in runs.items()]
    middle = runs[((1.0, 0.0), 1.0)][day] - stay[(1.0, 0.0)][day]
    return {"kg": round(middle, 2), "low": round(min(every), 2), "high": round(max(every), 2)}


def against_measurements(line: Mapping[str, Sequence[float]], measured: Sequence[tuple[int, float]]) -> dict[str, Any]:
    """FR19: how far the forecast was from the weights the user logged afterwards. None of it changes the run."""
    used = [(d, kg) for d, kg in measured if 0 < d < len(line["mid"])]
    if not used:
        return {"count": 0, "mean_absolute_error_kg": None, "inside_band": 0}
    errors = [abs(kg - line["mid"][d]) for d, kg in used]
    inside = sum(line["low"][d] <= kg <= line["high"][d] for d, kg in used)
    return {"count": len(used), "mean_absolute_error_kg": round(sum(errors) / len(used), 2), "inside_band": inside}
