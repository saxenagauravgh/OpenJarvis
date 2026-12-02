# ruff: noqa: E501
"""Parametric JEE / Class 10-12 PCM items for the Tutor Report Card.

Every item is generated from a small template function.  Numbers are
re-randomised per seed (``random.Random`` only, no global state) and every gold
answer is computed by code (SymPy or exact ``Fraction`` arithmetic), never typed
by hand.

Template table (``T`` = number of templates, ``M`` = multi-step):

=========  =========================  ============================================
subject    topic                      templates
=========  =========================  ============================================
physics    kinematics                 suvat distance; stopping distance + reaction
                                      time (M); projectile range (M)
physics    newton_laws_friction       block on rough incline (M); Atwood tension
                                      (MCQ, M)
physics    rotational_dynamics        disc angular acceleration (M); solid cylinder
                                      rolling down an incline (M)
physics    work_energy                work-energy with friction (M); spring
                                      compression
physics    electrostatics             Coulomb force; series capacitors energy (M)
physics    current_electricity        series-parallel resistors (M); terminal
                                      voltage of a cell (M)
physics    optics                     convex lens image distance (M); Snell
                                      refraction; Young's fringe width
physics    thermodynamics             isothermal work (M); calorimetry mixing (M);
                                      Carnot heat rejected (MCQ, M)
chemistry  mole_concept_stoichiometry CO2 from carbon; limiting reagent (M);
                                      diluted molarity (M)
chemistry  chemical_equilibrium       Kc from extent of reaction (M); weak acid pH
                                      (M); Kp from Kc (M)
chemistry  thermochemistry            enthalpy from formation data (M); bomb
                                      calorimeter (M)
chemistry  electrochemistry           Faraday's law of electrolysis (M); Nernst
                                      equation (M)
chemistry  gaseous_state              ideal gas pressure (M); molar mass from
                                      density (M); Dalton partial pressure (M)
chemistry  organic_basics             degree of unsaturation; alkane isomer count;
                                      sigma minus pi bonds (M)
maths      algebra_quadratics         sum of squares of roots (M); equal roots;
                                      integers satisfying a quadratic inequality
                                      (M); simplify a fraction (symbolic)
maths      sequences_series           AP sum from two terms (M); infinite GP;
                                      sum of k(k+1)
maths      trigonometry               compound angle value; max of a sin+b cos;
                                      height from two elevations (M)
maths      limits_derivatives         standard limit; derivative at a point;
                                      minimum of a cubic (M); derivative
                                      (symbolic)
maths      integrals                  definite polynomial integral; area between
                                      parabola and line (M); integral of x e^(kx)
                                      (M)
maths      probability                two dice; two balls without replacement (M);
                                      Bayes with two urns (M); binomial coin
                                      tosses (M)
maths      coordinate_geometry        distance point-line; triangle area; circle
                                      radius (M); parabola focal distance (M)
maths      vectors                    angle between vectors; parallelogram area
                                      (M); scalar triple product (M)
=========  =========================  ============================================
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from fractions import Fraction
from typing import Callable

import sympy as sp

FINAL_ANSWER_INSTRUCTION = (
    "End your reply with one line exactly like: Final answer: <value> <unit>"
)
MCQ_INSTRUCTION = "End your reply with one line exactly like: Final answer: <letter>"


@dataclass(frozen=True)
class TutorItem:
    item_id: str
    subject: str
    topic: str
    difficulty: str
    prompt: str
    answer: str
    kind: str
    tolerance: float = 0.01
    unit: str = ""


# ---------------------------------------------------------------------------
# coverage matrix and template registry
# ---------------------------------------------------------------------------

_COVERAGE: dict[str, list[str]] = {
    "physics": [
        "kinematics",
        "newton_laws_friction",
        "rotational_dynamics",
        "work_energy",
        "electrostatics",
        "current_electricity",
        "optics",
        "thermodynamics",
    ],
    "chemistry": [
        "mole_concept_stoichiometry",
        "chemical_equilibrium",
        "thermochemistry",
        "electrochemistry",
        "gaseous_state",
        "organic_basics",
    ],
    "mathematics": [
        "algebra_quadratics",
        "sequences_series",
        "trigonometry",
        "limits_derivatives",
        "integrals",
        "probability",
        "coordinate_geometry",
        "vectors",
    ],
}
_PREFIX = {"physics": "phys", "chemistry": "chem", "mathematics": "math"}


def coverage_matrix() -> dict[str, list[str]]:
    """Subject -> topics. Every topic gets items in every ``build_items`` run."""
    return {k: list(v) for k, v in _COVERAGE.items()}


@dataclass
class _Spec:
    prompt: str
    answer: str
    kind: str = "numeric"
    unit: str = ""
    tolerance: float = 0.01


@dataclass(frozen=True)
class _Template:
    index: int
    subject: str
    topic: str
    difficulty: str
    multistep: bool
    fn: Callable[[random.Random], _Spec]


_TEMPLATES: list[_Template] = []


def _t(subject: str, topic: str, difficulty: str, multistep: bool = False):
    def deco(fn):
        _TEMPLATES.append(
            _Template(len(_TEMPLATES), subject, topic, difficulty, multistep, fn)
        )
        return fn

    return deco


def template_catalog() -> list[dict]:
    """Metadata for every template (for reports and tests)."""
    return [
        {
            "index": t.index,
            "subject": t.subject,
            "topic": t.topic,
            "difficulty": t.difficulty,
            "multistep": t.multistep,
        }
        for t in _TEMPLATES
    ]


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

F = Fraction
G10 = 10
G98 = F(98, 10)
R_J = F(8314, 1000)
R_ATM = F(821, 10000)
MASS = {
    "H": 1,
    "C": 12,
    "N": 14,
    "O": 16,
    "Na": 23,
    "S": 32,
    "Cl": F(71, 2),
    "Ca": 40,
}


def _fmt(x) -> str:
    """Plain decimal string with 4 significant figures (never scientific)."""
    v = float(x)
    if v == 0:
        return "0"
    s = f"{v:.4g}"
    if "e" in s or "E" in s:
        w = float(s)
        s = str(int(round(w))) if abs(w) >= 1 else format(w, "f").rstrip("0")
        s = s.rstrip(".")
    return s


def _num(r: random.Random, lo: int, hi: int) -> int:
    return r.randint(lo, hi)


def _numeric(prompt: str, value, unit: str = "", tol: float = 0.01) -> _Spec:
    if tol == 0.0 and abs(float(value) - round(float(value))) > 1e-9:
        tol = 0.01  # exact matching only makes sense for integer golds
    return _Spec(prompt, _fmt(value), "numeric", unit, tol)


def _mcq(r: random.Random, stem: str, value, unit: str) -> _Spec:
    """Turn a computed value into a 4-option MCQ with computed distractors."""
    correct = _fmt(value)
    pool = [0.5, 2, 0.75, 1.25, 1.5, 0.9, 1.1, 0.25, 4]
    r.shuffle(pool)
    opts = [correct]
    for f in pool:
        cand = _fmt(float(value) * f)
        if cand not in opts and len(opts) < 4:
            opts.append(cand)
    r.shuffle(opts)
    letters = "ABCD"
    body = "\n".join(f"{letters[i]}) {o} {unit}".rstrip() for i, o in enumerate(opts))
    return _Spec(f"{stem}\n{body}", letters[opts.index(correct)], "mcq", "", 0.0)


def _pretty(expr) -> str:
    """Student-style text for an expression (x^2, 3x instead of x**2, 3*x)."""
    return sp.sstr(expr).replace("**", "^").replace("*", "")


def _deg(x) -> float:
    return float(sp.N(x * 180 / sp.pi))


def _sin(d):
    return sp.sin(sp.Rational(d) * sp.pi / 180)


def _cos(d):
    return sp.cos(sp.Rational(d) * sp.pi / 180)


# ---------------------------------------------------------------------------
# physics
# ---------------------------------------------------------------------------


@_t("physics", "kinematics", "easy")
def _p_suvat(r):
    u, a, t = _num(r, 2, 20), _num(r, 1, 6), _num(r, 3, 12)
    s = u * t + F(1, 2) * a * t * t
    return _numeric(
        f"A particle starts with speed {u} m/s and accelerates uniformly at "
        f"{a} m/s^2. How far does it travel in {t} s? Answer in metres.",
        s,
        "m",
    )


@_t("physics", "kinematics", "medium", True)
def _p_stop(r):
    vkm = r.choice([36, 54, 72, 90, 108])
    a = r.choice([F(2), F(5, 2), F(4), F(5)])
    tr = r.choice([F(1, 2), F(1), F(3, 2)])
    v = F(vkm * 5, 18)
    d = v * tr + v * v / (2 * a)
    return _numeric(
        f"A car moving at {vkm} km/h sees an obstacle. The driver reacts after "
        f"{float(tr)} s (car keeps its speed), then brakes with a constant "
        f"deceleration of {float(a)} m/s^2. Find the total distance travelled "
        f"before the car stops, in metres.",
        d,
        "m",
    )


@_t("physics", "kinematics", "medium", True)
def _p_proj(r):
    u = r.choice([20, 30, 40, 50])
    th = r.choice([30, 45, 60])
    rng = F(u * u) / G98 * sp.sin(2 * sp.Rational(th) * sp.pi / 180)
    return _numeric(
        f"A projectile is launched at {u} m/s at {th} degrees above the "
        f"horizontal on level ground (g = 9.8 m/s^2, no air resistance). Find "
        f"its horizontal range in metres.",
        sp.N(rng),
        "m",
    )


@_t("physics", "newton_laws_friction", "medium", True)
def _p_incline(r):
    m = r.choice([2, 5, 10])
    th = r.choice([30, 45, 60])
    mu = r.choice([F(1, 10), F(1, 5), F(1, 4)])
    a = G10 * (_sin(th) - sp.Rational(mu.numerator, mu.denominator) * _cos(th))
    return _numeric(
        f"A {m} kg block slides down a rough incline of angle {th} degrees. "
        f"The coefficient of kinetic friction is {float(mu)}. Take g = 10 "
        f"m/s^2. Find the acceleration of the block down the slope in m/s^2.",
        sp.N(a),
        "m/s^2",
    )


@_t("physics", "newton_laws_friction", "medium", True)
def _p_atwood(r):
    m1 = _num(r, 4, 9)
    m2 = _num(r, 1, m1 - 1)
    T = F(2 * m1 * m2 * G10, m1 + m2)
    return _mcq(
        r,
        f"Two masses {m1} kg and {m2} kg hang over a light frictionless "
        f"pulley (g = 10 m/s^2). The tension in the string is:",
        T,
        "N",
    )


@_t("physics", "rotational_dynamics", "medium", True)
def _p_disc(r):
    M = r.choice([2, 4, 5, 8])
    Rcm = r.choice([10, 20, 25, 40])
    Fo = r.choice([3, 5, 6, 10])
    Rm = F(Rcm, 100)
    alpha = Fo * Rm / (F(1, 2) * M * Rm * Rm)
    return _numeric(
        f"A uniform solid disc of mass {M} kg and radius {Rcm} cm can rotate "
        f"about its central axis. A tangential force of {Fo} N acts on its "
        f"rim. Find the angular acceleration in rad/s^2.",
        alpha,
        "rad/s^2",
    )


@_t("physics", "rotational_dynamics", "hard", True)
def _p_roll(r):
    th = r.choice([30, 37, 45])
    L = r.choice([2, 3, 4, 5])
    s = sp.sin(sp.Rational(th) * sp.pi / 180)
    a = sp.Rational(2, 3) * sp.Rational(98, 10) * s
    v = sp.sqrt(2 * a * L)
    return _numeric(
        f"A solid cylinder rolls without slipping from rest down an incline "
        f"of angle {th} degrees through {L} m along the slope (g = 9.8 m/s^2). "
        f"Find its speed at the bottom in m/s.",
        sp.N(v),
        "m/s",
    )


@_t("physics", "work_energy", "medium", True)
def _p_workfric(r):
    while True:
        m = r.choice([2, 4, 5])
        u = _num(r, 8, 20)
        f = r.choice([2, 4, 5, 6, 10])
        d = _num(r, 2, 10)
        if F(2 * f * d, m) < F(u * u) * F(4, 5):
            break
    v = sp.sqrt(sp.Rational(u * u) - sp.Rational(2 * f * d, m))
    return _numeric(
        f"A {m} kg block slides on a rough horizontal floor with initial "
        f"speed {u} m/s. A constant friction force of {f} N acts on it over "
        f"a distance of {d} m. Use the work-energy theorem to find its speed "
        f"after that distance, in m/s.",
        sp.N(v),
        "m/s",
    )


@_t("physics", "work_energy", "medium")
def _p_spring(r):
    m = r.choice([1, 2, 4, 9])
    k = r.choice([100, 200, 400, 900])
    v = _num(r, 2, 8)
    x = v * sp.sqrt(sp.Rational(m, k))
    return _numeric(
        f"A {m} kg block moving at {v} m/s on a smooth surface hits a "
        f"horizontal spring of force constant {k} N/m. Find the maximum "
        f"compression of the spring in metres.",
        sp.N(x),
        "m",
    )


@_t("physics", "electrostatics", "easy")
def _p_coulomb(r):
    q1, q2, rc = _num(r, 1, 9), _num(r, 1, 9), r.choice([2, 3, 5, 10, 20])
    force = F(9 * 10**9) * q1 * q2 * F(1, 10**12) / (rc * rc * F(1, 10**4))
    return _numeric(
        f"Two point charges of {q1} microcoulomb and {q2} microcoulomb are "
        f"{rc} cm apart in vacuum (k = 9 x 10^9 N m^2/C^2). Find the force "
        f"between them in newtons.",
        force,
        "N",
    )


@_t("physics", "electrostatics", "medium", True)
def _p_caps(r):
    c1, c2 = r.choice([2, 3, 4, 6, 12]), r.choice([3, 6, 8, 12])
    V = r.choice([10, 12, 20, 24, 50])
    ceq = F(c1 * c2, c1 + c2)
    u_mj = F(1, 2) * ceq * V * V * F(1, 1000)
    return _numeric(
        f"Capacitors of {c1} microfarad and {c2} microfarad are connected in "
        f"series across a {V} V battery. Find the total energy stored in "
        f"millijoules.",
        u_mj,
        "mJ",
    )


@_t("physics", "current_electricity", "medium", True)
def _p_resist(r):
    r1, r2, r3 = r.choice([2, 4, 5]), r.choice([6, 12, 20]), r.choice([3, 4, 30])
    V = r.choice([12, 24, 30, 60])
    rt = r1 + F(r2 * r3, r2 + r3)
    return _numeric(
        f"A {V} V battery of negligible internal resistance is connected to "
        f"a {r1} ohm resistor in series with a combination of {r2} ohm and "
        f"{r3} ohm resistors in parallel. Find the current drawn from the "
        f"battery in amperes.",
        V / rt,
        "A",
    )


@_t("physics", "current_electricity", "medium", True)
def _p_cell(r):
    E = r.choice([6, 9, 12, 24])
    rr = r.choice([F(1, 2), 1, 2])
    R = r.choice([4, 5, 10, 18])
    vt = E * R / (R + rr)
    return _numeric(
        f"A cell of emf {E} V and internal resistance {float(rr)} ohm is "
        f"connected to an external resistance of {R} ohm. Find the terminal "
        f"voltage across the cell in volts.",
        vt,
        "V",
    )


@_t("physics", "optics", "medium", True)
def _p_lens(r):
    f = r.choice([10, 12, 15, 20])
    d = f + r.choice([5, 10, 15, 20, 30])
    v = F(d * f, d - f)
    return _numeric(
        f"A convex lens has focal length {f} cm. An object is placed {d} cm "
        f"in front of it. Find the image distance from the lens in cm "
        f"(give the positive magnitude).",
        v,
        "cm",
    )


@_t("physics", "optics", "easy")
def _p_snell(r):
    i = r.choice([30, 45, 60])
    n = r.choice([F(133, 100), F(3, 2), F(8, 5)])
    ang = _deg(sp.asin(_sin(i) / sp.Rational(n.numerator, n.denominator)))
    return _numeric(
        f"A ray of light in air strikes a glass-like medium of refractive "
        f"index {float(n)} at an angle of incidence of {i} degrees. Find the "
        f"angle of refraction in degrees.",
        ang,
        "degrees",
    )


@_t("physics", "optics", "medium")
def _p_young(r):
    lam = r.choice([400, 450, 500, 600, 650])
    D = r.choice([F(1), F(3, 2), F(2)])
    d = r.choice([F(1, 5), F(1, 2), F(1)])
    beta_mm = F(lam, 10**9) * D / (d / 1000) * 1000
    return _numeric(
        f"In Young's double slit experiment the wavelength is {lam} nm, the "
        f"slit separation is {float(d)} mm and the screen is {float(D)} m "
        f"away. Find the fringe width in millimetres.",
        beta_mm,
        "mm",
    )


@_t("physics", "thermodynamics", "hard", True)
def _p_isoth(r):
    n = r.choice([1, 2, 3])
    T = r.choice([300, 350, 400, 500])
    ratio = r.choice([2, 3, 4, 5])
    w = sp.Rational(n) * sp.Rational(8314, 1000) * T * sp.log(ratio)
    return _numeric(
        f"{n} mol of an ideal gas expands isothermally at {T} K until its "
        f"volume becomes {ratio} times the initial volume (R = 8.314 J/mol K). "
        f"Find the work done by the gas in joules.",
        sp.N(w),
        "J",
    )


@_t("physics", "thermodynamics", "easy", True)
def _p_calor(r):
    m1, m2 = r.choice([100, 200, 300]), r.choice([100, 200, 400])
    t1, t2 = r.choice([60, 70, 80, 90]), r.choice([10, 20, 30])
    tf = F(m1 * t1 + m2 * t2, m1 + m2)
    return _numeric(
        f"{m1} g of water at {t1} degrees C is mixed with {m2} g of water at "
        f"{t2} degrees C in an insulated container. Find the final "
        f"temperature in degrees C.",
        tf,
        "degC",
    )


@_t("physics", "thermodynamics", "medium", True)
def _p_carnot(r):
    th, tc = r.choice([227, 327, 427, 527]), r.choice([27, 47, 77])
    q1 = r.choice([800, 1000, 1200, 2000])
    q2 = q1 * F(tc + 273, th + 273)
    return _mcq(
        r,
        f"A Carnot engine works between {th} degrees C and {tc} degrees C "
        f"(use T = t + 273) and absorbs {q1} J per cycle. The heat rejected "
        f"to the sink per cycle is:",
        q2,
        "J",
    )


# ---------------------------------------------------------------------------
# chemistry
# ---------------------------------------------------------------------------


@_t("chemistry", "mole_concept_stoichiometry", "easy")
def _c_co2(r):
    m = r.choice([6, 12, 24, 30, 48])
    return _numeric(
        f"{m} g of carbon is burnt completely in excess oxygen "
        f"(C = 12, O = 16). Find the mass of CO2 formed in grams.",
        F(m) * (MASS["C"] + 2 * MASS["O"]) / MASS["C"],
        "g",
    )


@_t("chemistry", "mole_concept_stoichiometry", "hard", True)
def _c_limiting(r):
    mn = r.choice([14, 28, 56, 84])
    mh = r.choice([3, 4, 6, 9, 12])
    n_n2, n_h2 = F(mn, 28), F(mh, 2)
    nh3_mol = min(2 * n_n2, F(2, 3) * n_h2)
    return _numeric(
        f"{mn} g of N2 reacts with {mh} g of H2 to form NH3 "
        f"(N2 + 3H2 -> 2NH3; N = 14, H = 1). Find the maximum mass of NH3 "
        f"that can be formed, in grams.",
        nh3_mol * (MASS["N"] + 3 * MASS["H"]),
        "g",
    )


@_t("chemistry", "mole_concept_stoichiometry", "medium", True)
def _c_molarity(r):
    m = r.choice([2, 4, 8, 10, 20])
    v1 = r.choice([100, 250, 500])
    v2 = v1 * r.choice([2, 4])
    mol = F(m, MASS["Na"] + MASS["O"] + MASS["H"])
    return _numeric(
        f"{m} g of NaOH (Na = 23, O = 16, H = 1) is dissolved in water to "
        f"make {v1} mL of solution, which is then diluted to {v2} mL. Find "
        f"the molarity of the final solution in mol/L.",
        mol / F(v2, 1000),
        "mol/L",
    )


@_t("chemistry", "chemical_equilibrium", "medium", True)
def _c_kc(r):
    x = r.choice([F(1, 5), F(1, 4), F(2, 5), F(1, 2)])
    kc = (2 * x) ** 2 / (1 - x) ** 2
    return _numeric(
        f"1.0 mol each of A and B are placed in a 1 L flask for the reaction "
        f"A + B <=> 2C. At equilibrium {float(x)} mol of A has reacted. Find "
        f"Kc.",
        kc,
        "",
    )


@_t("chemistry", "chemical_equilibrium", "medium", True)
def _c_ph(r):
    ka_m, ka_e = r.choice([18, 10, 40, 5]), r.choice([5, 6])
    c = r.choice([F(1, 10), F(1, 100), F(1, 20)])
    ka = sp.Rational(ka_m, 10) * sp.Rational(1, 10**ka_e)
    ph = -sp.log(sp.sqrt(ka * sp.Rational(c.numerator, c.denominator)), 10)
    return _numeric(
        f"Find the pH of a {float(c)} M solution of a weak acid with "
        f"Ka = {ka_m / 10} x 10^-{ka_e} (use the approximation "
        f"[H+] = sqrt(Ka C), log10 as needed).",
        sp.N(ph),
        "",
    )


@_t("chemistry", "chemical_equilibrium", "hard", True)
def _c_kp(r):
    kc = r.choice([50, 100, 200, 400, 600])
    T = r.choice([400, 500, 600, 700])
    kp = F(kc) * (R_ATM * T) ** -2
    return _numeric(
        f"For N2 + 3H2 <=> 2NH3, Kc = {kc} at {T} K. Find Kp (R = 0.0821 L atm/mol K).",
        kp,
        "",
    )


@_t("chemistry", "thermochemistry", "medium", True)
def _c_hess(r):
    hx, hy, hz = -_num(r, 50, 300), -_num(r, 20, 200), -_num(r, 100, 500)
    dh = 3 * hz - 2 * hx - hy
    return _numeric(
        f"For the reaction 2X + Y -> 3Z the standard enthalpies of "
        f"formation are X = {hx} kJ/mol, Y = {hy} kJ/mol and Z = {hz} kJ/mol. "
        f"Find the standard enthalpy change of the reaction in kJ.",
        dh,
        "kJ",
    )


@_t("chemistry", "thermochemistry", "medium", True)
def _c_bomb(r):
    M = r.choice([16, 32, 46])
    mg = r.choice([F(1, 2), F(1), F(2)])
    w = r.choice([1, 2, 3])
    dT = r.choice([5, 8, 10, 12])
    q = F(418, 100) * w * dT
    dh = q / (mg / M)
    return _numeric(
        f"Burning {float(mg)} g of a fuel (molar mass {M} g/mol) in a "
        f"calorimeter heats {w} kg of water by {dT} K (specific heat of "
        f"water 4.18 kJ/kg K; ignore the calorimeter). Find the magnitude of "
        f"the enthalpy of combustion in kJ/mol.",
        dh,
        "kJ/mol",
    )


@_t("chemistry", "electrochemistry", "medium", True)
def _c_faraday(r):
    metal, M, n = r.choice([("Cu", F(127, 2), 2), ("Ag", 108, 1), ("Al", 27, 3)])
    amp = r.choice([2, 5, 10])
    t = r.choice([10, 30, 60])
    mass = F(M) * amp * t * 60 / (n * 96500)
    return _numeric(
        f"A current of {amp} A is passed through a molten {metal} salt "
        f"(ion charge {n}+, molar mass {float(M)} g/mol) for {t} minutes "
        f"(F = 96500 C/mol). Find the mass of {metal} deposited in grams.",
        mass,
        "g",
    )


@_t("chemistry", "electrochemistry", "hard", True)
def _c_nernst(r):
    zn = r.choice([F(1, 100), F(1, 10), F(1)])
    cu = r.choice([F(1, 100), F(1, 10), F(1)])
    e = sp.Rational(110, 100) - sp.Rational(592, 20000) * sp.log(
        sp.Rational(zn.numerator, zn.denominator)
        / sp.Rational(cu.numerator, cu.denominator),
        10,
    )
    return _numeric(
        f"A Daniell cell Zn | Zn2+ ({float(zn)} M) || Cu2+ ({float(cu)} M) | "
        f"Cu has E0cell = 1.10 V at 298 K. Use E = E0 - (0.0592/n) log Q "
        f"to find the cell emf in volts.",
        sp.N(e),
        "V",
    )


@_t("chemistry", "gaseous_state", "medium", True)
def _c_ideal(r):
    n = r.choice([F(1, 2), 1, 2, 3])
    tc = r.choice([27, 47, 127])
    V = r.choice([5, 10, 20])
    p = F(n) * R_ATM * (tc + 273) / V
    return _numeric(
        f"{float(n)} mol of an ideal gas is kept in a {V} L vessel at {tc} "
        f"degrees C (R = 0.0821 L atm/mol K, T = t + 273). Find the pressure "
        f"in atm.",
        p,
        "atm",
    )


@_t("chemistry", "gaseous_state", "medium", True)
def _c_density(r):
    d = r.choice([F(13, 10), F(16, 10), F(2), F(25, 10)])
    T = r.choice([273, 300, 400])
    P = r.choice([1, 2])
    M = d * R_ATM * T / P
    return _numeric(
        f"A gas has density {float(d)} g/L at {T} K and {P} atm "
        f"(R = 0.0821 L atm/mol K). Find its molar mass in g/mol.",
        M,
        "g/mol",
    )


@_t("chemistry", "gaseous_state", "medium", True)
def _c_dalton(r):
    (na, ma), (nb, mb) = r.sample(
        [("H2", 2), ("He", 4), ("N2", 28), ("O2", 32), ("CO2", 44)], 2
    )
    ga, gb = r.choice([4, 8, 16]), r.choice([14, 28, 56])
    P = r.choice([2, 3, 4, 5])
    xa = F(ga, ma) / (F(ga, ma) + F(gb, mb))
    return _numeric(
        f"A mixture contains {ga} g of {na} and {gb} g of {nb}. The total "
        f"pressure is {P} atm. Find the partial pressure of {na} in atm "
        f"(H = 1, He = 4, C = 12, N = 14, O = 16).",
        xa * P,
        "atm",
    )


def _dbe(c: int, h: int, n: int, x: int) -> int:
    return (2 * c + 2 + n - h - x) // 2


@_t("chemistry", "organic_basics", "easy")
def _c_dbe(r):
    c = _num(r, 4, 10)
    n = r.choice([0, 1, 2])
    x = r.choice([0, 1])
    d = _num(r, 1, min(5, (2 * c + n - x - 2) // 2))
    h = 2 * c + 2 + n - x - 2 * d
    ans = _dbe(c, h, n, x)
    hal = f"Cl{x if x > 1 else ''}" if x else ""
    nit = f"N{n if n > 1 else ''}" if n else ""
    return _Spec(
        f"Find the degree of unsaturation (rings plus pi bonds) of the "
        f"compound with molecular formula C{c}H{h}{nit}{hal}.",
        str(ans),
        "numeric",
        "",
        0.0,
    )


def alkane_isomer_count(n: int) -> int:
    """Number of constitutional isomers of CnH(2n+2) (Cayley/Otter counting)."""
    if n < 4:
        return 1
    size = n
    rad = [0] * (size + 1)  # rooted alkyl radicals with k carbons
    rad[1] = 1

    def multisets(max_k: int, bound: int, total: int) -> int:
        """Multisets of <= max_k radicals, each of size <= bound, total size."""
        # dp[j][s]: using j radicals so far with total size s
        dp = [[0] * (total + 1) for _ in range(max_k + 1)]
        dp[0][0] = 1
        for sz in range(1, bound + 1):
            cnt = rad[sz]
            if not cnt:
                continue
            new = [row[:] for row in dp]
            for j in range(max_k + 1):
                for s in range(total + 1):
                    if not dp[j][s]:
                        continue
                    ways = 1
                    for k in range(1, max_k - j + 1):
                        if s + k * sz > total:
                            break
                        ways = ways * (cnt + k - 1) // k
                        new[j + k][s + k * sz] += dp[j][s] * ways
            dp = new
        return sum(dp[j][total] for j in range(max_k + 1))

    for k in range(2, size + 1):
        rad[k] = multisets(3, k - 1, k - 1)
    half = (n - 1) // 2
    centroid = multisets(4, half, n - 1)
    if n % 2 == 0:
        h = n // 2
        centroid += rad[h] * (rad[h] + 1) // 2
    return centroid


@_t("chemistry", "organic_basics", "medium")
def _c_isomers(r):
    n = _num(r, 4, 9)
    return _Spec(
        f"How many structural (constitutional) isomers does the alkane "
        f"C{n}H{2 * n + 2} have?",
        str(alkane_isomer_count(n)),
        "numeric",
        "",
        0.0,
    )


@_t("chemistry", "organic_basics", "medium", True)
def _c_sigma(r):
    n = _num(r, 3, 9)
    triple = r.choice([False, True])
    h = 2 * n - 2 if triple else 2 * n
    sigma = (n - 1) + h
    pi = 2 if triple else 1
    kind = "alkyne (one C-C triple bond)" if triple else "alkene (one C=C bond)"
    return _Spec(
        f"A straight-chain {kind} has {n} carbon atoms and {h} hydrogen "
        f"atoms. Find (number of sigma bonds) minus (number of pi bonds).",
        str(sigma - pi),
        "numeric",
        "",
        0.0,
    )


# ---------------------------------------------------------------------------
# mathematics
# ---------------------------------------------------------------------------

_x, _k = sp.symbols("x k")


@_t("mathematics", "algebra_quadratics", "easy", True)
def _m_sumsq(r):
    r1, r2 = r.sample([i for i in range(-9, 10) if i], 2)
    poly = sp.expand((_x - r1) * (_x - r2))
    roots = sp.solve(poly, _x)
    return _numeric(
        f"Find the sum of the squares of the roots of {_pretty(poly)} = 0.",
        sum(rt**2 for rt in roots),
        "",
        0.0,
    )


@_t("mathematics", "algebra_quadratics", "medium")
def _m_equal(r):
    j = _num(r, 2, 9)
    c = j * j
    disc = sp.discriminant(_x**2 + _k * _x + c, _x)
    sols = [s for s in sp.solve(disc, _k) if s > 0]
    return _numeric(
        f"For which positive value of k does x^2 + k x + {c} = 0 have equal roots?",
        sols[0],
        "",
        0.0,
    )


@_t("mathematics", "algebra_quadratics", "medium", True)
def _m_ineq(r):
    a, b = sorted(r.sample(range(-8, 12), 2))
    if b - a < 3:
        b = a + 3 + _num(r, 0, 5)
    s, p = a + b, a * b
    cnt = sum(1 for i in range(a - 2, b + 3) if i * i - s * i + p < 0)
    sign = "-" if s > 0 else "+"
    return _Spec(
        f"How many integers x satisfy x^2 {sign} {abs(s)}x "
        f"{'+' if p >= 0 else '-'} {abs(p)} < 0?",
        str(cnt),
        "numeric",
        "",
        0.0,
    )


@_t("mathematics", "algebra_quadratics", "easy")
def _m_simplify(r):
    a = _num(r, 2, 9)
    ans = sp.simplify((_x**2 - a**2) / (_x - a))
    return _Spec(
        f"Simplify (x^2 - {a * a}) / (x - {a}) for x != {a}. Write the "
        f"result as an expression in x.",
        sp.sstr(ans),
        "symbolic",
        "",
        0.0,
    )


@_t("mathematics", "sequences_series", "medium", True)
def _m_ap(r):
    a, d = _num(r, -5, 10), r.choice([2, 3, 4, 5, -2])
    p, q = 3, _num(r, 6, 9)
    n = _num(r, 10, 20)
    ap, aq = a + (p - 1) * d, a + (q - 1) * d
    dd = (aq - ap) / (q - p)
    aa = ap - (p - 1) * dd
    s = F(n, 2) * (2 * aa + (n - 1) * dd)
    return _numeric(
        f"In an arithmetic progression the {p}rd term is {ap} and the "
        f"{q}th term is {aq}. Find the sum of the first {n} terms.",
        s,
        "",
        0.0,
    )


@_t("mathematics", "sequences_series", "easy")
def _m_gp(r):
    a = _num(r, 2, 12)
    ratio = r.choice([F(1, 2), F(1, 3), F(2, 3), F(1, 4), F(3, 4)])
    s = a / (1 - ratio)
    return _numeric(
        f"Find the sum to infinity of the geometric series "
        f"{a} + {a * ratio} + {a * ratio**2} + ...",
        s,
        "",
    )


@_t("mathematics", "sequences_series", "medium")
def _m_sumk(r):
    n = _num(r, 5, 25)
    kk = sp.symbols("kk", integer=True)
    val = sp.summation(kk * (kk + 1), (kk, 1, n))
    return _numeric(
        f"Find the value of 1*2 + 2*3 + 3*4 + ... + {n}*{n + 1}.", val, "", 0.0
    )


@_t("mathematics", "trigonometry", "easy")
def _m_compound(r):
    tot = r.choice([30, 45, 60, 90, 120])
    a = _num(r, 10, tot - 5)
    b = tot - a
    if r.random() < 0.5:
        expr = sp.sin(sp.Rational(a) * sp.pi / 180) * sp.cos(
            sp.Rational(b) * sp.pi / 180
        ) + sp.cos(sp.Rational(a) * sp.pi / 180) * sp.sin(sp.Rational(b) * sp.pi / 180)
        txt = f"sin {a} cos {b} + cos {a} sin {b}"
    else:
        expr = sp.cos(sp.Rational(a) * sp.pi / 180) * sp.cos(
            sp.Rational(b) * sp.pi / 180
        ) - sp.sin(sp.Rational(a) * sp.pi / 180) * sp.sin(sp.Rational(b) * sp.pi / 180)
        txt = f"cos {a} cos {b} - sin {a} sin {b}"
    return (
        _numeric(
            f"Find the numerical value of {txt} (angles in degrees).",
            sp.N(expr),
            "",
            0.0,
        )
        if float(sp.N(expr)) != 0
        else _Spec(
            f"Find the numerical value of {txt} (angles in degrees).", "0", "numeric"
        )
    )


@_t("mathematics", "trigonometry", "medium")
def _m_maxtrig(r):
    a, b = r.choice([(3, 4), (5, 12), (8, 15), (2, 3), (1, 5), (6, 7)])
    return _numeric(
        f"Find the maximum value of {a} sin x + {b} cos x.",
        sp.N(sp.sqrt(a * a + b * b)),
        "",
    )


@_t("mathematics", "trigonometry", "medium", True)
def _m_tower(r):
    s = r.choice([20, 30, 40, 60, 100])
    h = s / (sp.cot(sp.pi / 6) - sp.cot(sp.pi / 3))
    return _numeric(
        f"From a point on level ground the angle of elevation of the top of "
        f"a tower is 30 degrees. After walking {s} m straight towards the "
        f"tower the angle of elevation becomes 60 degrees. Find the height "
        f"of the tower in metres.",
        sp.N(h),
        "m",
    )


@_t("mathematics", "limits_derivatives", "medium")
def _m_limit(r):
    if r.random() < 0.5:
        n, c = _num(r, 2, 6), _num(r, 1, 4)
        lim = sp.limit((_x**n - c**n) / (_x - c), _x, c)
        txt = f"lim (x -> {c}) of (x^{n} - {c**n}) / (x - {c})"
    else:
        a, b = _num(r, 2, 9), _num(r, 2, 9)
        lim = sp.limit(sp.sin(a * _x) / (b * _x), _x, 0)
        txt = f"lim (x -> 0) of sin({a}x) / ({b}x)"
    return _numeric(f"Evaluate {txt}.", sp.N(lim), "")


@_t("mathematics", "limits_derivatives", "medium")
def _m_deriv(r):
    a, b, c, x0 = _num(r, 1, 5), _num(r, 1, 9), _num(r, 1, 4), _num(r, 1, 4)
    f = (a * _x**2 + b) / (_x + c)
    val = sp.diff(f, _x).subs(_x, x0)
    return _numeric(
        f"If f(x) = ({a}x^2 + {b}) / (x + {c}), find f'({x0}).", sp.N(val), ""
    )


@_t("mathematics", "limits_derivatives", "hard", True)
def _m_cubicmin(r):
    kk = _num(r, 1, 4)
    b = _num(r, -5, 20)
    f = _x**3 - 3 * kk * kk * _x + b
    crit = [
        s for s in sp.solve(sp.diff(f, _x), _x) if sp.diff(f, _x, 2).subs(_x, s) > 0
    ]
    return _numeric(
        f"Find the local minimum value of f(x) = x^3 - {3 * kk * kk}x + {b}.",
        f.subs(_x, crit[0]),
        "",
        0.0,
    )


@_t("mathematics", "limits_derivatives", "easy")
def _m_dsym(r):
    a, b, c = _num(r, 2, 7), _num(r, 2, 9), _num(r, 1, 9)
    f = a * _x**3 + b * _x**2 - c * _x + 1
    return _Spec(
        f"Differentiate f(x) = {_pretty(f)} with respect to x. Write f'(x) as "
        f"an expression in x.",
        sp.sstr(sp.diff(f, _x)),
        "symbolic",
        "",
        0.0,
    )


@_t("mathematics", "integrals", "easy")
def _m_defint(r):
    a, b, c, n = _num(r, 1, 6), _num(r, 1, 6), _num(r, 1, 6), _num(r, 1, 4)
    f = a * _x**2 + b * _x + c
    return _numeric(
        f"Evaluate the integral of ({a}x^2 + {b}x + {c}) dx from 0 to {n}.",
        sp.N(sp.integrate(f, (_x, 0, n))),
        "",
    )


@_t("mathematics", "integrals", "hard", True)
def _m_area(r):
    k = _num(r, 2, 9)
    area = sp.integrate(k * _x - _x**2, (_x, 0, k))
    return _numeric(
        f"Find the area enclosed between the parabola y = x^2 and the line y = {k}x.",
        sp.N(area),
        "",
    )


@_t("mathematics", "integrals", "hard", True)
def _m_xexp(r):
    k = r.choice([1, 2, 3])
    val = sp.integrate(_x * sp.exp(k * _x), (_x, 0, 1))
    return _numeric(
        f"Evaluate the integral of x e^({k}x) dx from 0 to 1 (give a decimal value).",
        sp.N(val),
        "",
    )


@_t("mathematics", "probability", "easy")
def _m_dice(r):
    s = _num(r, 4, 10)
    ge = r.random() < 0.5
    ok = sum(
        1
        for i in range(1, 7)
        for j in range(1, 7)
        if (i + j >= s if ge else i + j == s)
    )
    word = "at least" if ge else "exactly"
    return _numeric(
        f"Two fair dice are rolled. Find the probability that the sum is "
        f"{word} {s}. Give the answer as a decimal.",
        F(ok, 36),
        "",
    )


@_t("mathematics", "probability", "medium", True)
def _m_balls(r):
    red, blue = _num(r, 3, 8), _num(r, 2, 8)
    p = F(math.comb(red, 2), math.comb(red + blue, 2))
    return _numeric(
        f"A bag has {red} red and {blue} blue balls. Two balls are drawn "
        f"one after another without replacement. Find the probability that "
        f"both are red, as a decimal.",
        p,
        "",
    )


@_t("mathematics", "probability", "hard", True)
def _m_bayes(r):
    r1, b1 = _num(r, 2, 7), _num(r, 2, 7)
    r2, b2 = _num(r, 2, 7), _num(r, 2, 7)
    p1, p2 = F(r1, r1 + b1), F(r2, r2 + b2)
    post = p1 / (p1 + p2)
    return _numeric(
        f"Urn I has {r1} red and {b1} blue balls; Urn II has {r2} red and "
        f"{b2} blue balls. An urn is chosen at random and one ball is drawn; "
        f"it is red. Find the probability that it came from Urn I, as a "
        f"decimal.",
        post,
        "",
    )


@_t("mathematics", "probability", "medium", True)
def _m_binom(r):
    n = _num(r, 4, 10)
    k = _num(r, 1, n - 1)
    return _numeric(
        f"A fair coin is tossed {n} times. Find the probability of getting "
        f"exactly {k} heads, as a decimal.",
        F(math.comb(n, k), 2**n),
        "",
    )


@_t("mathematics", "coordinate_geometry", "easy")
def _m_ptline(r):
    a, b, c = _num(r, 1, 6), _num(r, 1, 6), _num(r, -9, 9)
    x0, y0 = _num(r, -6, 6), _num(r, -6, 6)
    d = sp.Abs(a * x0 + b * y0 + c) / sp.sqrt(a * a + b * b)
    cs = f"+ {c}" if c >= 0 else f"- {-c}"
    return _numeric(
        f"Find the perpendicular distance of the point ({x0}, {y0}) from the "
        f"line {a}x + {b}y {cs} = 0.",
        sp.N(d),
        "units",
    )


@_t("mathematics", "coordinate_geometry", "medium")
def _m_triangle(r):
    while True:
        pts = [(_num(r, -6, 8), _num(r, -6, 8)) for _ in range(3)]
        (x1, y1), (x2, y2), (x3, y3) = pts
        area2 = x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2)
        if area2 != 0:
            break
    return _numeric(
        f"Find the area of the triangle with vertices {pts[0]}, {pts[1]} and {pts[2]}.",
        F(abs(area2), 2),
        "sq. units",
    )


@_t("mathematics", "coordinate_geometry", "medium", True)
def _m_circle(r):
    g, f = _num(r, -6, 6), _num(r, -6, 6)
    c = _num(r, -10, 5)
    while g * g + f * f - c <= 0:
        c -= 5
    rad = sp.sqrt(g * g + f * f - c)
    eq = f"x^2 + y^2 {'+' if g >= 0 else '-'} {abs(2 * g)}x {'+' if f >= 0 else '-'} {abs(2 * f)}y {'+' if c >= 0 else '-'} {abs(c)} = 0"
    return _numeric(f"Find the radius of the circle {eq}.", sp.N(rad), "units")


@_t("mathematics", "coordinate_geometry", "medium", True)
def _m_parab(r):
    a, t = _num(r, 1, 5), _num(r, 2, 5)
    x0, y0 = a * t * t, 2 * a * t
    dist = sp.sqrt((x0 - a) ** 2 + y0**2)
    return _numeric(
        f"The point ({x0}, {y0}) lies on the parabola y^2 = {4 * a}x. Find "
        f"its distance from the focus of the parabola.",
        sp.N(dist),
        "units",
    )


def _vec(r, lo=-5, hi=5):
    return [_num(r, lo, hi) for _ in range(3)]


@_t("mathematics", "vectors", "medium")
def _m_angle(r):
    while True:
        a, b = sp.Matrix(_vec(r)), sp.Matrix(_vec(r))
        na, nb = a.norm(), b.norm()
        if na and nb and abs(a.dot(b) / (na * nb)) < 0.95:
            break
    ang = _deg(sp.acos(a.dot(b) / (na * nb)))
    fa = "(" + ", ".join(map(str, a)) + ")"
    fb = "(" + ", ".join(map(str, b)) + ")"
    return _numeric(
        f"Find the angle in degrees between the vectors {fa} and {fb}.",
        ang,
        "degrees",
    )


@_t("mathematics", "vectors", "medium", True)
def _m_cross(r):
    while True:
        a, b = sp.Matrix(_vec(r, 1, 6)), sp.Matrix(_vec(r, -4, 6))
        cr = a.cross(b)
        if cr.norm() != 0:
            break
    return _numeric(
        f"Find the area of the parallelogram whose adjacent sides are the "
        f"vectors ({', '.join(map(str, a))}) and ({', '.join(map(str, b))}).",
        sp.N(cr.norm()),
        "sq. units",
    )


@_t("mathematics", "vectors", "hard", True)
def _m_triple(r):
    while True:
        a, b, c = (sp.Matrix(_vec(r, -4, 5)) for _ in range(3))
        v = abs(a.dot(b.cross(c)))
        if v != 0:
            break
    f = lambda m: "(" + ", ".join(map(str, m)) + ")"  # noqa: E731
    return _numeric(
        f"Find the volume of the parallelepiped with edges {f(a)}, {f(b)} and {f(c)}.",
        v,
        "cubic units",
        0.0,
    )


# ---------------------------------------------------------------------------
# build
# ---------------------------------------------------------------------------


def _topic_order() -> list[tuple[str, str]]:
    """Topics interleaved across subjects so small counts stay mixed."""
    cols = [[(s, t) for t in ts] for s, ts in _COVERAGE.items()]
    out: list[tuple[str, str]] = []
    for i in range(max(len(c) for c in cols)):
        for c in cols:
            if i < len(c):
                out.append(c[i])
    return out


def build_items(seed: int, count: int = 90) -> list[TutorItem]:
    """Deterministic items for ``seed``, spread evenly over every topic."""
    by_topic: dict[tuple[str, str], list[_Template]] = {}
    for t in _TEMPLATES:
        by_topic.setdefault((t.subject, t.topic), []).append(t)
    order = _topic_order()
    items: list[TutorItem] = []
    for i in range(max(0, count)):
        key = order[i % len(order)]
        j = i // len(order)
        tmpl = by_topic[key][j % len(by_topic[key])]
        rng = random.Random(f"tutor-param:{seed}:{tmpl.index}:{j}")
        spec = tmpl.fn(rng)
        instr = MCQ_INSTRUCTION if spec.kind == "mcq" else FINAL_ANSWER_INSTRUCTION
        items.append(
            TutorItem(
                item_id=(
                    f"{_PREFIX[tmpl.subject]}-{tmpl.topic}-t{tmpl.index:02d}"
                    f"-s{seed}-n{j}"
                ),
                subject=tmpl.subject,
                topic=tmpl.topic,
                difficulty=tmpl.difficulty,
                prompt=f"{spec.prompt}\n\n{instr}",
                answer=spec.answer,
                kind=spec.kind,
                tolerance=spec.tolerance,
                unit=spec.unit,
            )
        )
    return items
