"""Level 2: the NIH dynamic adult body-weight model, ported from the R package `bw` (adult_weight).

Equations and constants: Hall KD et al., Lancet 2011;378:826-837, web appendix (equation numbers below), published by
NIDDK. Reference implementation: `bw` 1.0.0 (MIT licence, Camacho-Garcia-Formenti and Zepeda-Tello, Instituto Nacional
de Salud Publica; notice kept in data/science/README.md). One line follows the package's repository instead of release
1.0.0: the glycogen energy flux is in kcal (rho_G * dG/dt, equations 3 and 9); the release left rho_G out. The two
differ by less than 0.1 kg in the test cases, and the tests compare with both.

Pure functions: the same input always gives the same numbers.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

Sex = Literal["female", "male"]

RHO_G = 4206.501  # kcal/kg, energy density of glycogen (17.6 MJ/kg)
RHO_F = 9440.727  # kcal/kg, body fat (39.5 MJ/kg)
RHO_L = 1816.444  # kcal/kg, lean tissue (7.6 MJ/kg)
GAMMA_F = 3.107075  # kcal/kg/day, resting use of fat tissue (13 kJ)
GAMMA_L = 21.98853  # kcal/kg/day, resting use of lean tissue (92 kJ)
ETA_F = 179.2543  # kcal/kg, cost of building fat (750 kJ)
ETA_L = 229.4455  # kcal/kg, cost of building lean tissue (960 kJ)
BETA_TEF = 0.1  # thermic effect of feeding
BETA_AT = 0.14  # adaptive thermogenesis
TAU_AT = 14.0  # days
SODIUM = 3220.0  # mg/L, extracellular sodium
XI_NA = 3000.0  # mg/L/day
XI_CI = 4000.0  # mg/day
C = 10.4 * RHO_L / RHO_F  # energy partitioning (Forbes)
GLYCOGEN = 0.5  # kg at baseline
GLYCOGEN_WATER = 3.7  # kg of glycogen with its water, per kg of glycogen


class OutOfRange(ValueError):
    """The equations give an impossible body composition for this person."""


def resting_kcal(weight_kg: float, height_m: float, age: float, sex: Sex) -> float:
    """Mifflin-St Jeor, with the coefficients `bw` uses."""
    return 9.99 * weight_kg + 625.0 * height_m - 4.92 * age + (5.0 if sex == "male" else -161.0)


def initial_fat(weight_kg: float, height_m: float, age: float, sex: Sex) -> float:
    """Equation 4 (Jackson et al.)."""
    slope, intercept = (37.31, -103.94) if sex == "male" else (39.96, -102.01)
    return weight_kg * (0.14 * age + slope * math.log(weight_kg / height_m**2) + intercept) / 100.0


def initial_fluid(weight_kg: float, height_m: float, age: float, sex: Sex) -> float:
    """Extracellular fluid (Silva et al., as in `bw`)."""
    if sex == "male":
        return 0.025 * age + 9.57 * height_m + 0.191 * weight_kg - 12.4
    return -4.0 + 5.98 * height_m + 0.167 * weight_kg


@dataclass(frozen=True)
class Day:
    weight: float
    fat: float
    lean: float


def simulate(
    *,
    weight_kg: float,
    height_m: float,
    age: float,
    sex: Sex,
    pal: float,
    change_kcal: float = 0.0,
    change_sodium_mg: float = 0.0,
    intake_kcal: float | None = None,
    need_kcal: float | None = None,
    carb_share: float = 0.5,
    carb_share_baseline: float = 0.5,
    days: int = 84,
) -> list[Day]:
    """Daily weight for `days` days after a constant change of intake, day 0 first (Runge-Kutta, one-day steps).

    `need_kcal` is the energy that keeps the starting weight steady; it fixes the constant K of equation 5 (the initial
    energy balance condition). `intake_kcal` is what the person ate before the change. Left out, both are PAL x resting
    energy, exactly as in `bw`.
    """
    rmr = resting_kcal(weight_kg, height_m, age, sex)
    need = pal * rmr if need_kcal is None else need_kcal
    intake = need if intake_kcal is None else intake_kcal
    fat0 = initial_fat(weight_kg, height_m, age, sex)
    ecf0 = initial_fluid(weight_kg, height_m, age, sex)
    lean0 = weight_kg - (ecf0 + fat0 + GLYCOGEN_WATER * GLYCOGEN)
    if fat0 <= 0 or lean0 <= 0 or rmr <= 0 or intake <= 0:
        raise OutOfRange("body composition outside the range of the equations")

    delta = ((1.0 - BETA_TEF) * pal - 1.0) * rmr / weight_kg  # equation 8
    k = need - GAMMA_L * lean0 - GAMMA_F * fat0 - delta * weight_kg  # equation 5 at balance
    eaten = intake + change_kcal
    carbs_baseline = carb_share_baseline * intake
    carbs = carb_share * eaten
    k_g = carbs_baseline / GLYCOGEN**2
    a1 = -(1.0 + ETA_L / RHO_L) * C
    a2 = -(1.0 + ETA_F / RHO_F)
    fat_rate = RHO_L / (RHO_F * C)

    def d_at(at: float) -> float:  # equation 7
        return (BETA_AT * change_kcal - at) / TAU_AT

    def d_ecf(ecf: float) -> float:  # equation 2
        return (change_sodium_mg - XI_NA * (ecf - ecf0) - XI_CI * (1.0 - carbs / carbs_baseline)) / SODIUM

    def d_g(g: float) -> float:  # equation 1
        return (carbs - k_g * g * g) / RHO_G

    def fat_of(lean: float) -> float:  # the Forbes curve, equation 3 integrated
        return fat0 * math.exp(fat_rate * (lean - lean0))

    def d_lean(lean: float, g: float, at: float, ecf: float) -> float:  # equations 3 and 9
        fat = fat_of(lean)
        weight = lean + fat + ecf + GLYCOGEN_WATER * g
        r = k + delta * weight + BETA_TEF * change_kcal + at - eaten + RHO_G * d_g(g)
        return (r + GAMMA_L * lean + GAMMA_F * fat) / (a1 + a2 * fat) * (C / RHO_L)

    at, ecf, g, lean = 0.0, ecf0, GLYCOGEN, lean0
    out = [Day(weight_kg, fat0, lean0)]
    for _ in range(days):
        at1 = _rk4(d_at, at)
        ecf1 = _rk4(d_ecf, ecf)
        g1 = _rk4(d_g, g)
        gm, am, em = (g + g1) / 2, (at + at1) / 2, (ecf + ecf1) / 2
        k1 = d_lean(lean, g, at, ecf)
        k2 = d_lean(lean + 0.5 * k1, gm, am, em)
        k3 = d_lean(lean + 0.5 * k2, gm, am, em)
        k4 = d_lean(lean + k3, g1, at1, ecf1)
        lean += (k1 + 2 * k2 + 2 * k3 + k4) / 6
        at, ecf, g = at1, ecf1, g1
        fat = fat_of(lean)
        if not (lean > 0 and math.isfinite(fat)):
            raise OutOfRange("the change is too large for the model")
        out.append(Day(fat + lean + ecf + GLYCOGEN_WATER * g, fat, lean))
    return out


def _rk4(f: Callable[[float], float], y: float) -> float:
    k1 = f(y)
    k2 = f(y + 0.5 * k1)
    k3 = f(y + 0.5 * k2)
    k4 = f(y + k3)
    return y + (k1 + 2 * k2 + 2 * k3 + k4) / 6
