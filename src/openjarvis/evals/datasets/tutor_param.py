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
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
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
    #: For practice (openjarvis.practice); the Report Card does not use these.
    hint: str = ""
    steps: tuple[str, ...] = ()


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


_SUBSCRIPTS = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")


def _fmt(x) -> str:
    """Plain decimal string with 4 significant figures (never scientific).

    A last 5 is rounded up, as at school: 0.15625 is 0.1563.
    """
    if isinstance(x, Fraction):
        value = Decimal(x.numerator) / Decimal(x.denominator)
    else:
        value = Decimal(repr(float(x)))
    if abs(value) < Decimal("1e-9"):  # cos 90° comes out as 6e-126
        return "0"
    last = Decimal(1).scaleb(value.adjusted() - 3)
    text = format(value.quantize(last, ROUND_HALF_UP), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _num(r: random.Random, lo: int, hi: int) -> int:
    return r.randint(lo, hi)


def _numeric(prompt: str, value, unit: str = "", tol: float = 0.01) -> _Spec:
    if tol == 0.0 and abs(float(value) - round(float(value))) > 1e-9:
        tol = 0.01  # exact matching only makes sense for integer golds
    return _Spec(prompt, _fmt(value), "numeric", unit, tol)


_VALUE = re.compile(r"<(\w+)(!?)>")


def _explain(spec: _Spec, hint: str, steps: list[str], /, **values) -> _Spec:
    """*spec* with a hint and worked steps, in Markdown with LaTeX.

    ``<name>`` in a step stands for a value, and ``<name!>`` for one that needs
    brackets if it is negative.
    """

    def show(match: re.Match) -> str:
        value = values[match.group(1)]
        text = value if isinstance(value, str) else _fmt(value)
        return f"({text})" if match.group(2) and text.startswith("-") else text

    spec.hint = _VALUE.sub(show, hint)
    spec.steps = tuple(_VALUE.sub(show, step) for step in steps)
    return spec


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
    return _explain(
        _numeric(
            f"A particle starts with speed {u} m/s and accelerates uniformly at "
            f"{a} m/s^2. How far does it travel in {t} s? Answer in metres.",
            s,
            "m",
        ),
        r"Which equation of motion has $u$, $a$, $t$ and $s$ but no final speed?",
        [
            r"Use $s = ut + \frac{1}{2}at^2$, because the final speed is not given.",
            r"$s = <u>\times<t> + \frac{1}{2}\times<a>\times<t>^2 = <s>$",
        ],
        u=u,
        a=a,
        t=t,
        s=s,
    )


@_t("physics", "kinematics", "medium", True)
def _p_stop(r):
    vkm = r.choice([36, 54, 72, 90, 108])
    a = r.choice([F(2), F(5, 2), F(4), F(5)])
    tr = r.choice([F(1, 2), F(1), F(3, 2)])
    v = F(vkm * 5, 18)
    d = v * tr + v * v / (2 * a)
    return _explain(
        _numeric(
            f"A car moving at {vkm} km/h sees an obstacle. The driver reacts after "
            f"{float(tr)} s (car keeps its speed), then brakes with a constant "
            f"deceleration of {float(a)} m/s^2. Find the total distance travelled "
            f"before the car stops, in metres.",
            d,
            "m",
        ),
        r"The car covers distance in two parts: at a steady speed while the driver reacts, then while braking. Change km/h to m/s first.",
        [
            r"$v = <vkm>\times\frac{5}{18} = <v>$ m/s",
            r"While reacting: $d_1 = vt = <v>\times<tr> = <d1>$ m",
            r"While braking, from $v^2 = 2ad_2$: $d_2 = \frac{<v>^2}{2\times<a>} = <d2>$ m",
            r"Total: $d = <d1> + <d2> = <d>$ m",
        ],
        vkm=vkm,
        v=v,
        tr=tr,
        a=a,
        d1=v * tr,
        d2=v * v / (2 * a),
        d=d,
    )


@_t("physics", "kinematics", "medium", True)
def _p_proj(r):
    u = r.choice([20, 30, 40, 50])
    th = r.choice([30, 45, 60])
    rng = F(u * u) / G98 * sp.sin(2 * sp.Rational(th) * sp.pi / 180)
    return _explain(
        _numeric(
            f"A projectile is launched at {u} m/s at {th} degrees above the "
            f"horizontal on level ground (g = 9.8 m/s^2, no air resistance). Find "
            f"its horizontal range in metres.",
            sp.N(rng),
            "m",
        ),
        r"The range depends on $\sin 2\theta$, not on $\sin\theta$. What is $2\theta$ here?",
        [
            r"$R = \frac{u^2\sin 2\theta}{g}$, with $2\theta = 2\times<th> = <th2>$ degrees",
            r"$R = \frac{<u>^2\times<sn>}{9.8} = <R>$",
        ],
        u=u,
        th=th,
        th2=2 * th,
        sn=_sin(2 * th),
        R=rng,
    )


@_t("physics", "newton_laws_friction", "medium", True)
def _p_incline(r):
    m = r.choice([2, 5, 10])
    th = r.choice([30, 45, 60])
    mu = r.choice([F(1, 10), F(1, 5), F(1, 4)])
    a = G10 * (_sin(th) - sp.Rational(mu.numerator, mu.denominator) * _cos(th))
    return _explain(
        _numeric(
            f"A {m} kg block slides down a rough incline of angle {th} degrees. "
            f"The coefficient of kinetic friction is {float(mu)}. Take g = 10 "
            f"m/s^2. Find the acceleration of the block down the slope in m/s^2.",
            sp.N(a),
            "m/s^2",
        ),
        r"Resolve the weight along the slope and perpendicular to it. Does the mass matter in the end?",
        [
            r"Along the slope: $mg\sin\theta - f = ma$. Perpendicular to it: $N = mg\cos\theta$.",
            r"Friction is $f = \mu N = \mu mg\cos\theta$, so $m$ cancels: $a = g(\sin\theta - \mu\cos\theta)$",
            r"$a = 10\times(<sn> - <mu>\times<cs>) = <a>$",
        ],
        mu=mu,
        sn=_sin(th),
        cs=_cos(th),
        a=a,
    )


@_t("physics", "newton_laws_friction", "medium", True)
def _p_atwood(r):
    m1 = _num(r, 4, 9)
    m2 = _num(r, 1, m1 - 1)
    T = F(2 * m1 * m2 * G10, m1 + m2)
    return _explain(
        _mcq(
            r,
            f"Two masses {m1} kg and {m2} kg hang over a light frictionless "
            f"pulley (g = 10 m/s^2). The tension in the string is:",
            T,
            "N",
        ),
        r"Write $F = ma$ for each mass separately. The string pulls both with the same tension.",
        [
            r"Heavier mass: $<m1>g - T = <m1>a$. Lighter mass: $T - <m2>g = <m2>a$.",
            r"Adding them: $a = \frac{(<m1> - <m2>)\times10}{<m1> + <m2>} = <acc>$ m/s²",
            r"$T = <m2>\times(10 + <acc>) = <T>$ N",
        ],
        m1=m1,
        m2=m2,
        acc=F((m1 - m2) * G10, m1 + m2),
        T=T,
    )


@_t("physics", "rotational_dynamics", "medium", True)
def _p_disc(r):
    M = r.choice([2, 4, 5, 8])
    Rcm = r.choice([10, 20, 25, 40])
    Fo = r.choice([3, 5, 6, 10])
    Rm = F(Rcm, 100)
    alpha = Fo * Rm / (F(1, 2) * M * Rm * Rm)
    return _explain(
        _numeric(
            f"A uniform solid disc of mass {M} kg and radius {Rcm} cm can rotate "
            f"about its central axis. A tangential force of {Fo} N acts on its "
            f"rim. Find the angular acceleration in rad/s^2.",
            alpha,
            "rad/s^2",
        ),
        r"Find the torque and the moment of inertia, then use $\tau = I\alpha$.",
        [
            r"Torque: $\tau = FR = <Fo>\times<Rm> = <tau>$ N m",
            r"Moment of inertia: $I = \frac{1}{2}MR^2 = \frac{1}{2}\times<M>\times<Rm>^2 = <I>$ kg m²",
            r"$\alpha = \frac{\tau}{I} = \frac{<tau>}{<I>} = <al>$",
        ],
        Fo=Fo,
        Rm=Rm,
        tau=Fo * Rm,
        M=M,
        I=F(1, 2) * M * Rm * Rm,
        al=alpha,
    )


@_t("physics", "rotational_dynamics", "hard", True)
def _p_roll(r):
    th = r.choice([30, 37, 45])
    L = r.choice([2, 3, 4, 5])
    # In class, 37 degrees is the angle of the 3-4-5 triangle.
    s = sp.Rational(3, 5) if th == 37 else _sin(th)
    given = ", sin 37 degrees = 0.6" if th == 37 else ""
    a = sp.Rational(2, 3) * sp.Rational(98, 10) * s
    v = sp.sqrt(2 * a * L)
    return _explain(
        _numeric(
            f"A solid cylinder rolls without slipping from rest down an incline "
            f"of angle {th} degrees through {L} m along the slope (g = 9.8 m/s^2{given}). "
            f"Find its speed at the bottom in m/s.",
            sp.N(v),
            "m/s",
        ),
        r"The energy is shared between moving and spinning. For a solid cylinder $I = \frac{1}{2}MR^2$, and rolling means $v = \omega R$.",
        [
            r"$mgh = \frac{1}{2}mv^2 + \frac{1}{2}I\omega^2 = \frac{3}{4}mv^2$, so $v = \sqrt{\frac{4gh}{3}}$",
            r"The height fallen is $h = L\sin\theta = <L>\times<sn> = <h>$ m",
            r"$v = \sqrt{\frac{4\times9.8\times<h>}{3}} = <v>$",
        ],
        L=L,
        sn=s,
        h=L * s,
        v=v,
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
    return _explain(
        _numeric(
            f"A {m} kg block slides on a rough horizontal floor with initial "
            f"speed {u} m/s. A constant friction force of {f} N acts on it over "
            f"a distance of {d} m. Use the work-energy theorem to find its speed "
            f"after that distance, in m/s.",
            sp.N(v),
            "m/s",
        ),
        r"How much energy does friction take away over that distance?",
        [
            r"Work done by friction: $W = -fd = -<f>\times<d> = <W>$ J",
            r"Work-energy theorem: $\frac{1}{2}mv^2 = \frac{1}{2}mu^2 + W$, which is $\frac{1}{2}\times<m>\times<u>^2 - <fd> = <K>$ J",
            r"$v = \sqrt{\frac{2\times<K>}{<m>}} = <v>$",
        ],
        f=f,
        d=d,
        W=-f * d,
        fd=f * d,
        m=m,
        u=u,
        K=F(m * u * u, 2) - f * d,
        v=v,
    )


@_t("physics", "work_energy", "medium")
def _p_spring(r):
    m = r.choice([1, 2, 4, 9])
    k = r.choice([100, 200, 400, 900])
    v = _num(r, 2, 8)
    x = v * sp.sqrt(sp.Rational(m, k))
    return _explain(
        _numeric(
            f"A {m} kg block moving at {v} m/s on a smooth surface hits a "
            f"horizontal spring of force constant {k} N/m. Find the maximum "
            f"compression of the spring in metres.",
            sp.N(x),
            "m",
        ),
        r"At the greatest compression the block has stopped. Where has its kinetic energy gone?",
        [
            r"All of it is stored in the spring: $\frac{1}{2}mv^2 = \frac{1}{2}kx^2$, so $x = v\sqrt{\frac{m}{k}}$",
            r"$x = <v>\times\sqrt{\frac{<m>}{<k>}} = <x>$",
        ],
        v=v,
        m=m,
        k=k,
        x=x,
    )


@_t("physics", "electrostatics", "easy")
def _p_coulomb(r):
    q1, q2, rc = _num(r, 1, 9), _num(r, 1, 9), r.choice([2, 3, 5, 10, 20])
    force = F(9 * 10**9) * q1 * q2 * F(1, 10**12) / (rc * rc * F(1, 10**4))
    return _explain(
        _numeric(
            f"Two point charges of {q1} microcoulomb and {q2} microcoulomb are "
            f"{rc} cm apart in vacuum (k = 9 x 10^9 N m^2/C^2). Find the force "
            f"between them in newtons.",
            force,
            "N",
        ),
        r"Change microcoulombs to coulombs and centimetres to metres before using Coulomb's law.",
        [
            r"$F = \frac{kq_1q_2}{r^2}$, with $r = <rm>$ m",
            r"$F = \frac{9\times10^9\times<q1>\times10^{-6}\times<q2>\times10^{-6}}{<rm>^2} = <F>$",
        ],
        rm=F(rc, 100),
        q1=q1,
        q2=q2,
        F=force,
    )


@_t("physics", "electrostatics", "medium", True)
def _p_caps(r):
    c1, c2 = r.choice([2, 3, 4, 6, 12]), r.choice([3, 6, 8, 12])
    V = r.choice([10, 12, 20, 24, 50])
    ceq = F(c1 * c2, c1 + c2)
    u_mj = F(1, 2) * ceq * V * V * F(1, 1000)
    return _explain(
        _numeric(
            f"Capacitors of {c1} microfarad and {c2} microfarad are connected in "
            f"series across a {V} V battery. Find the total energy stored in "
            f"millijoules.",
            u_mj,
            "mJ",
        ),
        r"In series the combined capacitance is smaller than either one. Find it first.",
        [
            r"$C = \frac{C_1C_2}{C_1 + C_2} = \frac{<c1>\times<c2>}{<c1> + <c2>} = <ceq>$ µF",
            r"$U = \frac{1}{2}CV^2 = \frac{1}{2}\times<ceq>\times<V>^2 = <uu>$ µJ",
            r"In millijoules: $\frac{<uu>}{1000} = <u>$",
        ],
        c1=c1,
        c2=c2,
        ceq=ceq,
        V=V,
        uu=u_mj * 1000,
        u=u_mj,
    )


@_t("physics", "current_electricity", "medium", True)
def _p_resist(r):
    r1, r2, r3 = r.choice([2, 4, 5]), r.choice([6, 12, 20]), r.choice([3, 4, 30])
    V = r.choice([12, 24, 30, 60])
    rt = r1 + F(r2 * r3, r2 + r3)
    return _explain(
        _numeric(
            f"A {V} V battery of negligible internal resistance is connected to "
            f"a {r1} ohm resistor in series with a combination of {r2} ohm and "
            f"{r3} ohm resistors in parallel. Find the current drawn from the "
            f"battery in amperes.",
            V / rt,
            "A",
        ),
        r"Replace the two parallel resistors by one, then add the one in series.",
        [
            r"Parallel part: $R_p = \frac{<r2>\times<r3>}{<r2> + <r3>} = <rp>$ Ω",
            r"Total: $R = <r1> + <rp> = <rt>$ Ω",
            r"$I = \frac{V}{R} = \frac{<V>}{<rt>} = <I>$",
        ],
        r1=r1,
        r2=r2,
        r3=r3,
        rp=F(r2 * r3, r2 + r3),
        rt=rt,
        V=V,
        I=V / rt,
    )


@_t("physics", "current_electricity", "medium", True)
def _p_cell(r):
    E = r.choice([6, 9, 12, 24])
    rr = r.choice([F(1, 2), 1, 2])
    R = r.choice([4, 5, 10, 18])
    vt = E * R / (R + rr)
    return _explain(
        _numeric(
            f"A cell of emf {E} V and internal resistance {float(rr)} ohm is "
            f"connected to an external resistance of {R} ohm. Find the terminal "
            f"voltage across the cell in volts.",
            vt,
            "V",
        ),
        r"Some voltage is lost inside the cell. Find the current first.",
        [
            r"$I = \frac{E}{R + r} = \frac{<E>}{<R> + <rr>} = <I>$ A",
            r"Terminal voltage: $V = IR = <I>\times<R> = <vt>$",
        ],
        E=E,
        R=R,
        rr=rr,
        I=E / (R + rr),
        vt=vt,
    )


@_t("physics", "optics", "medium", True)
def _p_lens(r):
    f = r.choice([10, 12, 15, 20])
    d = f + r.choice([5, 10, 15, 20, 30])
    v = F(d * f, d - f)
    return _explain(
        _numeric(
            f"A convex lens has focal length {f} cm. An object is placed {d} cm "
            f"in front of it. Find the image distance from the lens in cm "
            f"(give the positive magnitude).",
            v,
            "cm",
        ),
        r"Use the lens formula with signs. The object is on the left of the lens, so $u$ is negative.",
        [
            r"$\frac{1}{v} - \frac{1}{u} = \frac{1}{f}$ with $u = -<d>$ cm and $f = <f>$ cm",
            r"$\frac{1}{v} = \frac{1}{<f>} - \frac{1}{<d>}$, so $v = \frac{<d>\times<f>}{<d> - <f>} = <v>$",
            r"$v$ is positive, so the image is real and on the other side of the lens.",
        ],
        d=d,
        f=f,
        v=v,
    )


@_t("physics", "optics", "easy")
def _p_snell(r):
    i = r.choice([30, 45, 60])
    n = r.choice([F(133, 100), F(3, 2), F(8, 5)])
    ang = _deg(sp.asin(_sin(i) / sp.Rational(n.numerator, n.denominator)))
    return _explain(
        _numeric(
            f"A ray of light in air strikes a transparent medium of refractive "
            f"index {float(n)} at an angle of incidence of {i} degrees. Find the "
            f"angle of refraction in degrees.",
            ang,
            "degrees",
        ),
        r"Light bends towards the normal as it slows down, so your answer must be smaller than the angle of incidence.",
        [
            r"$n_1\sin i = n_2\sin r$, so $\sin r = \frac{\sin i}{n} = \frac{<si>}{<n>} = <sr>$",
            r"The angle whose sine is $<sr>$ is $<ang>$ degrees.",
        ],
        si=_sin(i),
        n=n,
        sr=_sin(i) / sp.Rational(n.numerator, n.denominator),
        ang=ang,
    )


@_t("physics", "optics", "medium")
def _p_young(r):
    lam = r.choice([400, 450, 500, 600, 650])
    D = r.choice([F(1), F(3, 2), F(2)])
    d = r.choice([F(1, 5), F(1, 2), F(1)])
    beta_mm = F(lam, 10**9) * D / (d / 1000) * 1000
    return _explain(
        _numeric(
            f"In Young's double slit experiment the wavelength is {lam} nm, the "
            f"slit separation is {float(d)} mm and the screen is {float(D)} m "
            f"away. Find the fringe width in millimetres.",
            beta_mm,
            "mm",
        ),
        r"Put every length in metres before using $\beta = \frac{\lambda D}{d}$.",
        [
            r"$\beta = \frac{\lambda D}{d} = \frac{<lam>\times10^{-9}\times<D>}{<d>\times10^{-3}} = <bm>$ m",
            r"In millimetres: $<bm>\times1000 = <beta>$",
        ],
        lam=lam,
        D=D,
        d=d,
        bm=beta_mm / 1000,
        beta=beta_mm,
    )


@_t("physics", "thermodynamics", "hard", True)
def _p_isoth(r):
    n = r.choice([1, 2, 3])
    T = r.choice([300, 350, 400, 500])
    ratio = r.choice([2, 3, 4, 5])
    w = sp.Rational(n) * sp.Rational(8314, 1000) * T * sp.log(ratio)
    return _explain(
        _numeric(
            f"{n} mol of an ideal gas expands isothermally and reversibly at {T} K "
            f"until its volume becomes {ratio} times the initial volume "
            f"(R = 8.314 J/mol K). "
            f"Find the work done by the gas in joules.",
            sp.N(w),
            "J",
        ),
        r"The pressure falls as the gas expands, so $W = P\Delta V$ does not work here. Which formula has a logarithm?",
        [
            r"At constant temperature $W = nRT\ln\frac{V_2}{V_1}$",
            r"$\ln <ratio> = <ln>$",
            r"$W = <n>\times8.314\times<T>\times<ln> = <w>$",
        ],
        n=n,
        T=T,
        ratio=ratio,
        ln=sp.log(ratio),
        w=w,
    )


@_t("physics", "thermodynamics", "easy", True)
def _p_calor(r):
    m1, m2 = r.choice([100, 200, 300]), r.choice([100, 200, 400])
    t1, t2 = r.choice([60, 70, 80, 90]), r.choice([10, 20, 30])
    tf = F(m1 * t1 + m2 * t2, m1 + m2)
    return _explain(
        _numeric(
            f"{m1} g of water at {t1} degrees C is mixed with {m2} g of water at "
            f"{t2} degrees C in an insulated container. Find the final "
            f"temperature in degrees C.",
            tf,
            "degC",
        ),
        r"The heat lost by the hot water equals the heat gained by the cold water. Both have the same specific heat, so it cancels.",
        [
            r"$m_1(t_1 - t) = m_2(t - t_2)$, so $t = \frac{m_1t_1 + m_2t_2}{m_1 + m_2}$",
            r"$t = \frac{<m1>\times<t1> + <m2>\times<t2>}{<m1> + <m2>} = <tf>$",
        ],
        m1=m1,
        t1=t1,
        m2=m2,
        t2=t2,
        tf=tf,
    )


@_t("physics", "thermodynamics", "medium", True)
def _p_carnot(r):
    th, tc = r.choice([227, 327, 427, 527]), r.choice([27, 47, 77])
    q1 = r.choice([800, 1000, 1200, 2000])
    q2 = q1 * F(tc + 273, th + 273)
    return _explain(
        _mcq(
            r,
            f"A Carnot engine works between {th} degrees C and {tc} degrees C "
            f"(use T = t + 273) and absorbs {q1} J per cycle. The heat rejected "
            f"to the sink per cycle is:",
            q2,
            "J",
        ),
        r"For a Carnot engine the heats are in the same ratio as the temperatures in kelvin.",
        [
            r"$T_1 = <th> + 273 = <TH>$ K and $T_2 = <tc> + 273 = <TC>$ K",
            r"$\frac{Q_2}{Q_1} = \frac{T_2}{T_1}$, so $Q_2 = <q1>\times\frac{<TC>}{<TH>} = <q2>$ J",
        ],
        th=th,
        tc=tc,
        TH=th + 273,
        TC=tc + 273,
        q1=q1,
        q2=q2,
    )


# ---------------------------------------------------------------------------
# chemistry
# ---------------------------------------------------------------------------


@_t("chemistry", "mole_concept_stoichiometry", "easy")
def _c_co2(r):
    m = r.choice([6, 12, 24, 30, 48])
    return _explain(
        _numeric(
            f"{m} g of carbon is burnt completely in excess oxygen "
            f"(C = 12, O = 16). Find the mass of CO2 formed in grams.",
            F(m) * (MASS["C"] + 2 * MASS["O"]) / MASS["C"],
            "g",
        ),
        r"How many moles of carbon are there? Each one makes one mole of CO₂.",
        [
            r"Moles of carbon: $\frac{<m>}{12} = <n>$",
            r"C + O₂ → CO₂, so $<n>$ mol of CO₂ forms. One mole has mass $12 + 2\times16 = 44$ g.",
            r"Mass: $<n>\times44 = <x>$ g",
        ],
        m=m,
        n=F(m, 12),
        x=F(m) * 44 / 12,
    )


@_t("chemistry", "mole_concept_stoichiometry", "hard", True)
def _c_limiting(r):
    mn = r.choice([14, 28, 56, 84])
    mh = r.choice([3, 4, 6, 9, 12])
    n_n2, n_h2 = F(mn, 28), F(mh, 2)
    nh3_mol = min(2 * n_n2, F(2, 3) * n_h2)
    return _explain(
        _numeric(
            f"{mn} g of N2 reacts with {mh} g of H2 to form NH3 "
            f"(N2 + 3H2 -> 2NH3; N = 14, H = 1). Find the maximum mass of NH3 "
            f"that can be formed, in grams.",
            nh3_mol * (MASS["N"] + 3 * MASS["H"]),
            "g",
        ),
        r"Find the moles of each gas. Which one runs out first?",
        [
            r"N₂: $\frac{<mn>}{28} = <nn>$ mol. H₂: $\frac{<mh>}{2} = <nh>$ mol.",
            r"All the N₂ would need $3\times<nn> = <need>$ mol of H₂. There is $<nh>$ mol, so <lim>.",
            r"NH₃ formed: <made> mol",
            r"Mass: $<nh3>\times17 = <x>$ g",
        ],
        mn=mn,
        nn=n_n2,
        mh=mh,
        nh=n_h2,
        need=3 * n_n2,
        nh3=nh3_mol,
        x=nh3_mol * 17,
        lim="H₂ runs out first"
        if 3 * n_n2 > n_h2
        else ("N₂ runs out first" if 3 * n_n2 < n_h2 else "both run out together"),
        made=(
            rf"$\frac{{2}}{{3}}\times{_fmt(n_h2)} = {_fmt(nh3_mol)}$"
            if 3 * n_n2 > n_h2
            else rf"$2\times{_fmt(n_n2)} = {_fmt(nh3_mol)}$"
        ),
    )


@_t("chemistry", "mole_concept_stoichiometry", "medium", True)
def _c_molarity(r):
    m = r.choice([2, 4, 8, 10, 20])
    v1 = r.choice([100, 250, 500])
    v2 = v1 * r.choice([2, 4])
    mol = F(m, MASS["Na"] + MASS["O"] + MASS["H"])
    return _explain(
        _numeric(
            f"{m} g of NaOH (Na = 23, O = 16, H = 1) is dissolved in water to "
            f"make {v1} mL of solution, which is then diluted to {v2} mL. Find "
            f"the molarity of the final solution in mol/L.",
            mol / F(v2, 1000),
            "mol/L",
        ),
        r"Diluting adds water, not NaOH. The number of moles stays the same.",
        [
            r"Moles of NaOH: $\frac{<m>}{40} = <mol>$",
            r"Final volume: $\frac{<v2>}{1000} = <vl>$ L",
            r"Molarity: $\frac{<mol>}{<vl>} = <x>$ mol/L",
        ],
        m=m,
        mol=mol,
        v2=v2,
        vl=F(v2, 1000),
        x=mol / F(v2, 1000),
    )


@_t("chemistry", "chemical_equilibrium", "medium", True)
def _c_kc(r):
    x = r.choice([F(1, 5), F(1, 4), F(2, 5), F(1, 2)])
    kc = (2 * x) ** 2 / (1 - x) ** 2
    return _explain(
        _numeric(
            f"1.0 mol each of A and B are placed in a 1 L flask for the reaction "
            f"A + B <=> 2C. At equilibrium {float(x)} mol of A has reacted. Find "
            f"Kc.",
            kc,
            "",
        ),
        r"Work out how much A and B are left, and how much C has formed. One A makes two C.",
        [
            r"At equilibrium: $[A] = [B] = 1 - <x> = <left>$ and $[C] = 2\times<x> = <c>$ mol/L",
            r"$K_c = \frac{[C]^2}{[A][B]}$, which is $\frac{<c>^2}{<left>\times<left>} = <kc>$",
        ],
        x=x,
        left=1 - x,
        c=2 * x,
        kc=kc,
    )


@_t("chemistry", "chemical_equilibrium", "medium", True)
def _c_ph(r):
    ka_m, ka_e = r.choice([18, 10, 40, 5]), r.choice([5, 6])
    c = r.choice([F(1, 10), F(1, 100), F(1, 20)])
    ka = sp.Rational(ka_m, 10) * sp.Rational(1, 10**ka_e)
    ph = -sp.log(sp.sqrt(ka * sp.Rational(c.numerator, c.denominator)), 10)
    return _explain(
        _numeric(
            f"Find the pH of a {float(c)} M solution of a weak acid with "
            f"Ka = {ka_m / 10} x 10^-{ka_e} (use the approximation "
            f"[H+] = sqrt(Ka C), log10 as needed).",
            sp.N(ph),
            "",
        ),
        r"Find $[H^+] = \sqrt{K_aC}$ first, then take $-\log_{10}$ of it.",
        [
            r"$[H^+] = \sqrt{K_aC}$, which is $\sqrt{<k>\times10^{-<e>}\times<c>} = <h>$ mol/L",
            r"$pH = -\log_{10}[H^+]$, which is $<ph>$",
        ],
        k=F(ka_m, 10),
        e=ka_e,
        c=c,
        h=sp.sqrt(ka * sp.Rational(c.numerator, c.denominator)),
        ph=ph,
    )


@_t("chemistry", "chemical_equilibrium", "hard", True)
def _c_kp(r):
    kc = r.choice([50, 100, 200, 400, 600])
    T = r.choice([400, 500, 600, 700])
    kp = F(kc) * (R_ATM * T) ** -2
    return _explain(
        _numeric(
            f"For N2 + 3H2 <=> 2NH3, Kc = {kc} at {T} K. Find Kp (R = 0.0821 L atm/mol K).",
            kp,
            "",
        ),
        r"Count the moles of gas on each side of the equation to find $\Delta n$.",
        [
            r"$\Delta n = 2 - (1 + 3) = -2$",
            r"$K_p = K_c(RT)^{\Delta n}$, with $RT = 0.0821\times<T> = <rt>$",
            r"$K_p = \frac{<kc>}{<rt>^2} = <kp>$",
        ],
        T=T,
        rt=R_ATM * T,
        kc=kc,
        kp=kp,
    )


@_t("chemistry", "thermochemistry", "medium", True)
def _c_hess(r):
    hx, hy, hz = -_num(r, 50, 300), -_num(r, 20, 200), -_num(r, 100, 500)
    dh = 3 * hz - 2 * hx - hy
    return _explain(
        _numeric(
            f"For the reaction 2X + Y -> 3Z the standard enthalpies of "
            f"formation are X = {hx} kJ/mol, Y = {hy} kJ/mol and Z = {hz} kJ/mol. "
            f"Find the standard enthalpy change of the reaction in kJ.",
            dh,
            "kJ",
        ),
        r"Products minus reactants, each multiplied by its number in the equation.",
        [
            r"$\Delta H = 3\,\Delta H_f(Z) - 2\,\Delta H_f(X) - \Delta H_f(Y)$",
            r"$\Delta H = 3\times<hz!> - 2\times<hx!> - <hy!> = <dh>$ kJ",
        ],
        hx=hx,
        hy=hy,
        hz=hz,
        dh=dh,
    )


@_t("chemistry", "thermochemistry", "medium", True)
def _c_bomb(r):
    M = r.choice([16, 32, 46])
    while True:
        mg = r.choice([F(1, 2), F(1), F(2)])
        w = r.choice([1, 2, 3])
        dT = r.choice([5, 8, 10, 12])
        q = F(418, 100) * w * dT
        if 15 <= q / mg <= 56:  # kJ per gram, as real fuels give
            break
    dh = q / (mg / M)
    return _explain(
        _numeric(
            f"Burning {float(mg)} g of a fuel (molar mass {M} g/mol) in a "
            f"calorimeter heats {w} kg of water by {dT} K (specific heat of "
            f"water 4.18 kJ/kg K; ignore the calorimeter). Find the magnitude of "
            f"the enthalpy of combustion in kJ/mol.",
            dh,
            "kJ/mol",
        ),
        r"Find the heat taken in by the water, then divide by the moles of fuel burnt.",
        [
            r"Heat: $q = mc\Delta T = <w>\times4.18\times<dT> = <q>$ kJ",
            r"Moles of fuel: $\frac{<mg>}{<M>} = <mol>$",
            r"Per mole: $\frac{<q>}{<mol>} = <dh>$ kJ/mol",
        ],
        w=w,
        dT=dT,
        q=q,
        mg=mg,
        M=M,
        mol=mg / M,
        dh=dh,
    )


@_t("chemistry", "electrochemistry", "medium", True)
def _c_faraday(r):
    metal, M, n = r.choice([("Cu", F(127, 2), 2), ("Ag", 108, 1), ("Al", 27, 3)])
    amp = r.choice([2, 5, 10])
    t = r.choice([10, 30, 60])
    mass = F(M) * amp * t * 60 / (n * 96500)
    return _explain(
        _numeric(
            f"A current of {amp} A is passed through a molten {metal} salt "
            f"(ion charge {n}+, molar mass {float(M)} g/mol) for {t} minutes "
            f"(F = 96500 C/mol). Find the mass of {metal} deposited in grams.",
            mass,
            "g",
        ),
        r"Find the charge that passed, then the moles of electrons, then the moles of metal.",
        [
            r"Charge: $Q = It = <amp>\times<t>\times60 = <Q>$ C",
            r"Moles of electrons: $\frac{<Q>}{96500} = <ne>$",
            r"Each <metal> ion takes <n>, so moles of <metal>: $\frac{<ne>}{<n>} = <nm>$",
            r"Mass: $<nm>\times<M> = <x>$ g",
        ],
        amp=amp,
        t=t,
        Q=amp * t * 60,
        ne=F(amp * t * 60, 96500),
        metal=metal,
        n=n,
        nm=F(amp * t * 60, 96500 * n),
        M=M,
        x=mass,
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
    return _explain(
        _numeric(
            f"A Daniell cell Zn | Zn2+ ({float(zn)} M) || Cu2+ ({float(cu)} M) | "
            f"Cu has E0cell = 1.10 V at 298 K. Use E = E0 - (0.0592/n) log Q "
            f"to find the cell emf in volts.",
            sp.N(e),
            "V",
        ),
        r"The reaction is Zn + Cu²⁺ → Zn²⁺ + Cu. Which ion goes on top in $Q$, and how many electrons move?",
        [
            r"$Q = \frac{[Zn^{2+}]}{[Cu^{2+}]}$, which is $\frac{<zn>}{<cu>} = <Q>$, and $n = 2$",
            r"$\log_{10} <Q> = <lg>$",
            r"$E = 1.10 - \frac{0.0592}{2}\times<lg!> = <e>$ V",
        ],
        zn=zn,
        cu=cu,
        Q=zn / cu,
        lg=round(math.log10(zn / cu)),
        e=e,
    )


@_t("chemistry", "gaseous_state", "medium", True)
def _c_ideal(r):
    n = r.choice([F(1, 2), 1, 2, 3])
    tc = r.choice([27, 47, 127])
    V = r.choice([5, 10, 20])
    p = F(n) * R_ATM * (tc + 273) / V
    return _explain(
        _numeric(
            f"{float(n)} mol of an ideal gas is kept in a {V} L vessel at {tc} "
            f"degrees C (R = 0.0821 L atm/mol K, T = t + 273). Find the pressure "
            f"in atm.",
            p,
            "atm",
        ),
        r"Use $PV = nRT$, with the temperature in kelvin.",
        [
            r"$T = <tc> + 273 = <T>$ K",
            r"$P = \frac{nRT}{V} = \frac{<n>\times0.0821\times<T>}{<V>} = <p>$",
        ],
        tc=tc,
        T=tc + 273,
        n=n,
        V=V,
        p=p,
    )


@_t("chemistry", "gaseous_state", "medium", True)
def _c_density(r):
    d = r.choice([F(13, 10), F(16, 10), F(2), F(25, 10)])
    T = r.choice([273, 300, 400])
    P = r.choice([1, 2])
    M = d * R_ATM * T / P
    return _explain(
        _numeric(
            f"A gas has density {float(d)} g/L at {T} K and {P} atm "
            f"(R = 0.0821 L atm/mol K). Find its molar mass in g/mol.",
            M,
            "g/mol",
        ),
        r"Put $n = \frac{m}{M}$ into $PV = nRT$ and look for the density $\frac{m}{V}$.",
        [
            r"$PV = \frac{m}{M}RT$, so $M = \frac{dRT}{P}$",
            r"$M = \frac{<d>\times0.0821\times<T>}{<P>} = <M>$",
        ],
        d=d,
        T=T,
        P=P,
        M=M,
    )


@_t("chemistry", "gaseous_state", "medium", True)
def _c_dalton(r):
    (na, ma), (nb, mb) = r.sample(
        [("H2", 2), ("He", 4), ("N2", 28), ("O2", 32), ("CO2", 44)], 2
    )
    ga, gb = r.choice([4, 8, 16]), r.choice([14, 28, 56])
    P = r.choice([2, 3, 4, 5])
    xa = F(ga, ma) / (F(ga, ma) + F(gb, mb))
    return _explain(
        _numeric(
            f"A mixture contains {ga} g of {na} and {gb} g of {nb}. The total "
            f"pressure is {P} atm. Find the partial pressure of {na} in atm "
            f"(H = 1, He = 4, C = 12, N = 14, O = 16).",
            xa * P,
            "atm",
        ),
        r"Partial pressure depends on moles, not on mass.",
        [
            r"<na>: $\frac{<ga>}{<ma>} = <xa>$ mol. <nb>: $\frac{<gb>}{<mb>} = <xb>$ mol.",
            r"Mole fraction of <na>: $\frac{<xa>}{<xa> + <xb>} = <x>$",
            r"Partial pressure: $<x>\times<P> = <ans>$ atm",
        ],
        na=na.translate(_SUBSCRIPTS),
        nb=nb.translate(_SUBSCRIPTS),
        ga=ga,
        gb=gb,
        ma=ma,
        mb=mb,
        xa=F(ga, ma),
        xb=F(gb, mb),
        x=xa,
        P=P,
        ans=xa * P,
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
    return _explain(
        _Spec(
            f"Find the degree of unsaturation (rings plus pi bonds) of the "
            f"compound with molecular formula C{c}H{h}{nit}{hal}.",
            str(ans),
            "numeric",
            "",
            0.0,
        ),
        r"Compare it with the alkane that has the same number of carbons. Every 2 missing hydrogens mean one ring or pi bond.",
        [
            r"Degree of unsaturation $= \frac{2C + 2 + N - H - X}{2}$, where a halogen X counts like a hydrogen",
            r"$\frac{2\times<c> + 2 + <n> - <h> - <x>}{2} = <ans>$",
        ],
        c=c,
        n=n,
        h=h,
        x=x,
        ans=ans,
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


# How many isomers have a longest chain of each length.
_ISOMERS_BY_CHAIN = {
    4: ((4, 1), (3, 1)),
    5: ((5, 1), (4, 1), (3, 1)),
    6: ((6, 1), (5, 2), (4, 2)),
    7: ((7, 1), (6, 2), (5, 5), (4, 1)),
    8: ((8, 1), (7, 3), (6, 7), (5, 6), (4, 1)),
    9: ((9, 1), (8, 3), (7, 11), (6, 12), (5, 8)),
}


@_t("chemistry", "organic_basics", "medium")
def _c_isomers(r):
    n = _num(r, 4, 7)  # beyond this there are too many to count by hand
    return _explain(
        _Spec(
            f"How many structural (constitutional) isomers does the alkane "
            f"C{n}H{2 * n + 2} have?",
            str(alkane_isomer_count(n)),
            "numeric",
            "",
            0.0,
        ),
        r"Start with the straight chain. Then shorten the longest chain by one carbon at a time and see where the branches can go.",
        [
            r"Count by the length of the longest chain, leaving out repeats of the same molecule: <list>.",
            r"Total: $<sum> = <ans>$",
        ],
        list=", ".join(
            f"{count} with {length} carbons" for length, count in _ISOMERS_BY_CHAIN[n]
        ),
        sum=" + ".join(str(count) for _, count in _ISOMERS_BY_CHAIN[n]),
        ans=alkane_isomer_count(n),
    )


@_t("chemistry", "organic_basics", "medium", True)
def _c_sigma(r):
    n = _num(r, 3, 9)
    triple = r.choice([False, True])
    h = 2 * n - 2 if triple else 2 * n
    sigma = (n - 1) + h
    pi = 2 if triple else 1
    kind = "alkyne (one C-C triple bond)" if triple else "alkene (one C=C bond)"
    return _explain(
        _Spec(
            f"A straight-chain {kind} has {n} carbon atoms and {h} hydrogen "
            f"atoms. Find (number of sigma bonds) minus (number of pi bonds).",
            str(sigma - pi),
            "numeric",
            "",
            0.0,
        ),
        r"A single bond is one sigma bond. A double bond adds one pi bond to it, and a triple bond adds two.",
        [
            r"Sigma bonds between carbons: $<n> - 1 = <cc>$. Sigma bonds to hydrogen: $<h>$.",
            r"Sigma bonds: $<cc> + <h> = <sg>$. Pi bonds: $<pi>$.",
            r"Difference: $<sg> - <pi> = <ans>$",
        ],
        n=n,
        cc=n - 1,
        h=h,
        sg=sigma,
        pi=pi,
        ans=sigma - pi,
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
    return _explain(
        _numeric(
            f"Find the sum of the squares of the roots of {_pretty(poly)} = 0.",
            sum(rt**2 for rt in roots),
            "",
            0.0,
        ),
        r"You do not need the roots themselves. Write $\alpha^2 + \beta^2$ using their sum and product.",
        [
            r"From the coefficients, $\alpha + \beta = <s>$ and $\alpha\beta = <p>$.",
            r"$\alpha^2 + \beta^2 = (\alpha + \beta)^2 - 2\alpha\beta$",
            r"$<s!>^2 - 2\times<p!> = <ans>$",
        ],
        s=r1 + r2,
        p=r1 * r2,
        ans=r1 * r1 + r2 * r2,
    )


@_t("mathematics", "algebra_quadratics", "medium")
def _m_equal(r):
    j = _num(r, 2, 9)
    c = j * j
    disc = sp.discriminant(_x**2 + _k * _x + c, _x)
    sols = [s for s in sp.solve(disc, _k) if s > 0]
    return _explain(
        _numeric(
            f"For which positive value of k does x^2 + k x + {c} = 0 have equal roots?",
            sols[0],
            "",
            0.0,
        ),
        r"What must the discriminant be when the roots are equal?",
        [
            r"Equal roots mean $b^2 - 4ac = 0$, so $k^2 = 4\times<c> = <c4>$.",
            r"The positive value is $k = \sqrt{<c4>} = <ans>$",
        ],
        c=c,
        c4=4 * c,
        ans=2 * j,
    )


@_t("mathematics", "algebra_quadratics", "medium", True)
def _m_ineq(r):
    a, b = sorted(r.sample(range(-8, 12), 2))
    if b - a < 3:
        b = a + 3 + _num(r, 0, 5)
    s, p = a + b, a * b
    cnt = sum(1 for i in range(a - 2, b + 3) if i * i - s * i + p < 0)
    sign = "-" if s > 0 else "+"
    return _explain(
        _Spec(
            f"How many integers x satisfy x^2 {sign} {abs(s)}x "
            f"{'+' if p >= 0 else '-'} {abs(p)} < 0?",
            str(cnt),
            "numeric",
            "",
            0.0,
        ),
        r"Factorise first. Between which two numbers is the expression negative?",
        [
            r"The expression is zero at $x = <a>$ and $x = <b>$, and negative between them.",
            r"The end points do not count, so the number of integers is $<b> - <a!> - 1 = <ans>$.",
        ],
        a=a,
        b=b,
        ans=cnt,
    )


@_t("mathematics", "algebra_quadratics", "easy")
def _m_simplify(r):
    a = _num(r, 2, 9)
    ans = sp.simplify((_x**2 - a**2) / (_x - a))
    return _explain(
        _Spec(
            f"Simplify (x^2 - {a * a}) / (x - {a}) for x != {a}. Write the "
            f"result as an expression in x.",
            sp.sstr(ans),
            "symbolic",
            "",
            0.0,
        ),
        r"The top is a difference of two squares.",
        [
            r"$x^2 - <a2> = (x - <a>)(x + <a>)$",
            r"Cancel $x - <a>$, which is allowed because it is not zero. What is left is $x + <a>$.",
        ],
        a=a,
        a2=a * a,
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
    return _explain(
        _numeric(
            f"In an arithmetic progression the {p}rd term is {ap} and the "
            f"{q}th term is {aq}. Find the sum of the first {n} terms.",
            s,
            "",
            0.0,
        ),
        r"Subtract the two terms you are given. How many common differences lie between them?",
        [
            r"$d = \frac{<aq> - <ap!>}{<q> - 3} = <dd>$",
            r"First term: $a = <ap> - 2\times<dd!> = <aa>$",
            r"$S_n = \frac{n}{2}(2a + (n - 1)d)$, which is $\frac{<n>}{2}\times(2\times<aa!> + <n1>\times<dd!>) = <s>$",
        ],
        q=q,
        ap=ap,
        aq=aq,
        dd=dd,
        aa=aa,
        n=n,
        n1=n - 1,
        s=s,
    )


@_t("mathematics", "sequences_series", "easy")
def _m_gp(r):
    a = _num(r, 2, 12)
    ratio = r.choice([F(1, 2), F(1, 3), F(2, 3), F(1, 4), F(3, 4)])
    s = a / (1 - ratio)
    return _explain(
        _numeric(
            f"Find the sum to infinity of the geometric series "
            f"{a} + {a * ratio} + {a * ratio**2} + ...",
            s,
            "",
        ),
        r"What do you multiply one term by to get the next?",
        [
            r"The common ratio is $r = \frac{<p>}{<q>}$. It is less than 1, so the sum is finite.",
            r"$S = \frac{a}{1 - r}$, which is $\frac{<a>}{1 - \frac{<p>}{<q>}} = <s>$",
        ],
        p=ratio.numerator,
        q=ratio.denominator,
        a=a,
        s=s,
    )


@_t("mathematics", "sequences_series", "medium")
def _m_sumk(r):
    n = _num(r, 5, 25)
    kk = sp.symbols("kk", integer=True)
    val = sp.summation(kk * (kk + 1), (kk, 1, n))
    return _explain(
        _numeric(
            f"Find the value of 1*2 + 2*3 + 3*4 + ... + {n}*{n + 1}.", val, "", 0.0
        ),
        r"Split $k(k + 1)$ into $k^2 + k$ and use the two standard sums.",
        [
            r"$\sum k(k + 1) = \sum k^2 + \sum k = \frac{n(n + 1)(n + 2)}{3}$",
            r"$\frac{<n>\times<n1>\times<n2>}{3} = <val>$",
        ],
        n=n,
        n1=n + 1,
        n2=n + 2,
        val=val,
    )


@_t("mathematics", "trigonometry", "easy")
def _m_compound(r):
    tot = r.choice([30, 45, 60, 90, 120])
    a = _num(r, 10, tot - 5)
    b = tot - a
    sums = r.random() < 0.5
    if sums:
        expr = sp.sin(sp.Rational(a) * sp.pi / 180) * sp.cos(
            sp.Rational(b) * sp.pi / 180
        ) + sp.cos(sp.Rational(a) * sp.pi / 180) * sp.sin(sp.Rational(b) * sp.pi / 180)
        txt = f"sin {a} cos {b} + cos {a} sin {b}"
    else:
        expr = sp.cos(sp.Rational(a) * sp.pi / 180) * sp.cos(
            sp.Rational(b) * sp.pi / 180
        ) - sp.sin(sp.Rational(a) * sp.pi / 180) * sp.sin(sp.Rational(b) * sp.pi / 180)
        txt = f"cos {a} cos {b} - sin {a} sin {b}"
    prompt = f"Find the numerical value of {txt} (angles in degrees)."
    value = float(sp.N(expr))
    spec = _numeric(prompt, value, "", 0.0) if value else _Spec(prompt, "0", "numeric")
    return _explain(
        spec,
        r"This is the expansion of $\sin(A + B)$ or of $\cos(A + B)$. Which one?",
        [
            r"It is $\<fn>(A + B)$ with $A + B = <a> + <b> = <tot>$ degrees.",
            r"$\<fn> <tot>^\circ$ is $<value>$.",
        ],
        fn="sin" if sums else "cos",
        a=a,
        b=b,
        tot=tot,
        value=value,
    )


@_t("mathematics", "trigonometry", "medium")
def _m_maxtrig(r):
    a, b = r.choice([(3, 4), (5, 12), (8, 15), (2, 3), (1, 5), (6, 7)])
    return _explain(
        _numeric(
            f"Find the maximum value of {a} sin x + {b} cos x.",
            sp.N(sp.sqrt(a * a + b * b)),
            "",
        ),
        r"Write it as $R\sin(x + \alpha)$. What is the largest value a sine can take?",
        [
            r"$a\sin x + b\cos x = \sqrt{a^2 + b^2}\,\sin(x + \alpha)$, and a sine is never more than 1.",
            r"Maximum: $\sqrt{<a>^2 + <b>^2} = <val>$",
        ],
        a=a,
        b=b,
        val=sp.sqrt(a * a + b * b),
    )


@_t("mathematics", "trigonometry", "medium", True)
def _m_tower(r):
    s = r.choice([20, 30, 40, 60, 100])
    h = s / (sp.cot(sp.pi / 6) - sp.cot(sp.pi / 3))
    return _explain(
        _numeric(
            f"From a point on level ground the angle of elevation of the top of "
            f"a tower is 30 degrees. After walking {s} m straight towards the "
            f"tower the angle of elevation becomes 60 degrees. Find the height "
            f"of the tower in metres.",
            sp.N(h),
            "m",
        ),
        r"Draw it. Write the two distances from the tower as $h\cot 30^\circ$ and $h\cot 60^\circ$.",
        [
            r"The walk is the difference of the two distances: $h\cot 30^\circ - h\cot 60^\circ = <s>$",
            r"$\cot 30^\circ - \cot 60^\circ = \sqrt{3} - \frac{1}{\sqrt{3}} = \frac{2}{\sqrt{3}}$",
            r"$h = \frac{<s>\times\sqrt{3}}{2} = <h>$",
        ],
        s=s,
        h=h,
    )


@_t("mathematics", "limits_derivatives", "medium")
def _m_limit(r):
    if r.random() < 0.5:
        n, c = _num(r, 2, 6), _num(r, 1, 4)
        lim = sp.limit((_x**n - c**n) / (_x - c), _x, c)
        return _explain(
            _numeric(
                f"Evaluate lim (x -> {c}) of (x^{n} - {c**n}) / (x - {c}).",
                sp.N(lim),
                "",
            ),
            r"Putting the value of $x$ in gives $\frac{0}{0}$. Cancel a factor first, or use a standard limit.",
            [
                r"$\frac{x^n - a^n}{x - a}$ tends to $na^{n - 1}$ as $x$ tends to $a$.",
                r"$<n>\times<c>^{<n1>} = <lim>$",
            ],
            n=n,
            c=c,
            n1=n - 1,
            lim=lim,
        )
    a, b = _num(r, 2, 9), _num(r, 2, 9)
    lim = sp.limit(sp.sin(a * _x) / (b * _x), _x, 0)
    return _explain(
        _numeric(f"Evaluate lim (x -> 0) of sin({a}x) / ({b}x).", sp.N(lim), ""),
        r"What does $\frac{\sin\theta}{\theta}$ tend to as $\theta$ tends to 0?",
        [
            r"Write it as $\frac{<a>}{<b>}\times\frac{\sin <a>x}{<a>x}$. The last part tends to 1.",
            r"$\frac{<a>}{<b>} = <lim>$",
        ],
        a=a,
        b=b,
        lim=lim,
    )


@_t("mathematics", "limits_derivatives", "medium")
def _m_deriv(r):
    a, b, c, x0 = _num(r, 1, 5), _num(r, 1, 9), _num(r, 1, 4), _num(r, 1, 4)
    f = (a * _x**2 + b) / (_x + c)
    val = sp.diff(f, _x).subs(_x, x0)
    return _explain(
        _numeric(
            f"If f(x) = ({a}x^2 + {b}) / (x + {c}), find f'({x0}).", sp.N(val), ""
        ),
        r"It is one function divided by another, so use the quotient rule.",
        [
            r"$f'(x) = \frac{2\times<a>x(x + <c>) - (<a>x^2 + <b>)}{(x + <c>)^2}$",
            r"At $x = <x0>$: $\frac{2\times<a>\times<x0>\times<xc> - <fx>}{<xc>^2} = <val>$",
        ],
        a=a,
        b=b,
        c=c,
        x0=x0,
        xc=x0 + c,
        fx=a * x0 * x0 + b,
        val=val,
    )


@_t("mathematics", "limits_derivatives", "hard", True)
def _m_cubicmin(r):
    kk = _num(r, 1, 4)
    b = _num(r, -5, 20)
    f = _x**3 - 3 * kk * kk * _x + b
    crit = [
        s for s in sp.solve(sp.diff(f, _x), _x) if sp.diff(f, _x, 2).subs(_x, s) > 0
    ]
    return _explain(
        _numeric(
            f"Find the local minimum value of f(x) = x^3 - {3 * kk * kk}x + {b}.",
            f.subs(_x, crit[0]),
            "",
            0.0,
        ),
        r"Where is $f'(x) = 0$? Then check which of the two points is a minimum.",
        [
            r"$f'(x) = 3x^2 - <K> = 0$ gives $x = <kk>$ or $x = -<kk>$.",
            r"$f''(x) = 6x$ is positive at $x = <kk>$, so the minimum is there.",
            r"$f(<kk>)$ is $<kk>^3 - <K>\times<kk> + <b!> = <ans>$",
        ],
        K=3 * kk * kk,
        kk=kk,
        b=b,
        ans=b - 2 * kk**3,
    )


@_t("mathematics", "limits_derivatives", "easy")
def _m_dsym(r):
    a, b, c = _num(r, 2, 7), _num(r, 2, 9), _num(r, 1, 9)
    f = a * _x**3 + b * _x**2 - c * _x + 1
    return _explain(
        _Spec(
            f"Differentiate f(x) = {_pretty(f)} with respect to x. Write f'(x) as "
            f"an expression in x.",
            sp.sstr(sp.diff(f, _x)),
            "symbolic",
            "",
            0.0,
        ),
        r"For each term, bring the power down in front and reduce it by one.",
        [
            r"$<a>x^3$ becomes $<a3>x^2$, $<b>x^2$ becomes $<b2>x$, $-<c>x$ becomes $-<c>$, and the constant becomes 0.",
            r"So $f'(x)$ is $<a3>x^2 + <b2>x - <c>$.",
        ],
        a=a,
        b=b,
        c=c,
        a3=3 * a,
        b2=2 * b,
    )


@_t("mathematics", "integrals", "easy")
def _m_defint(r):
    a, b, c, n = _num(r, 1, 6), _num(r, 1, 6), _num(r, 1, 6), _num(r, 1, 4)
    f = a * _x**2 + b * _x + c
    return _explain(
        _numeric(
            f"Evaluate the integral of ({a}x^2 + {b}x + {c}) dx from 0 to {n}.",
            sp.N(sp.integrate(f, (_x, 0, n))),
            "",
        ),
        r"Raise each power by one and divide by the new power. Then put in the limits.",
        [
            r"The integral is $\frac{<a>x^3}{3} + \frac{<b>x^2}{2} + <c>x$, and it is 0 at $x = 0$.",
            r"At $x = <n>$: $\frac{<a>\times<n>^3}{3} + \frac{<b>\times<n>^2}{2} + <c>\times<n> = <val>$",
        ],
        a=a,
        b=b,
        c=c,
        n=n,
        val=sp.integrate(f, (_x, 0, n)),
    )


@_t("mathematics", "integrals", "hard", True)
def _m_area(r):
    k = _num(r, 2, 9)
    area = sp.integrate(k * _x - _x**2, (_x, 0, k))
    return _explain(
        _numeric(
            f"Find the area enclosed between the parabola y = x^2 and the line y = {k}x.",
            sp.N(area),
            "",
        ),
        r"Where do the line and the parabola meet? Between those points the line is on top.",
        [
            r"They meet where $x^2 = <k>x$, which is at $x = 0$ and $x = <k>$.",
            r"Area $= \int_0^{<k>}(<k>x - x^2)\,dx$, which is $\frac{<k>^3}{2} - \frac{<k>^3}{3} = <area>$",
        ],
        k=k,
        area=area,
    )


@_t("mathematics", "integrals", "hard", True)
def _m_xexp(r):
    k = r.choice([1, 2, 3])
    val = sp.integrate(_x * sp.exp(k * _x), (_x, 0, 1))
    return _explain(
        _numeric(
            f"Evaluate the integral of x e^({k}x) dx from 0 to 1 (give a decimal value).",
            sp.N(val),
            "",
        ),
        r"It is a product, so integrate by parts. Take $x$ as the part to differentiate.",
        [
            r"$\int xe^{kx}dx = \frac{xe^{kx}}{k} - \frac{e^{kx}}{k^2}$, here with $k = <k>$",
            r"$e^{<k>} = <ek>$",
            r"From 0 to 1: $\frac{<ek>}{<k>} - \frac{<ek>}{<k>^2} + \frac{1}{<k>^2} = <val>$",
        ],
        k=k,
        ek=sp.exp(k),
        val=val,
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
    return _explain(
        _numeric(
            f"Two fair dice are rolled. Find the probability that the sum is "
            f"{word} {s}. Give the answer as a decimal.",
            F(ok, 36),
            "",
        ),
        r"There are 36 equally likely results. Count the pairs that work.",
        [
            r"The sums 2, 3, 4, ... 12 can be made in 1, 2, 3, 4, 5, 6, 5, 4, 3, 2 and 1 ways.",
            r"Here $<ok>$ pairs work.",
            r"$P = \frac{<ok>}{36} = <p>$",
        ],
        ok=ok,
        p=F(ok, 36),
    )


@_t("mathematics", "probability", "medium", True)
def _m_balls(r):
    red, blue = _num(r, 3, 8), _num(r, 2, 8)
    p = F(math.comb(red, 2), math.comb(red + blue, 2))
    return _explain(
        _numeric(
            f"A bag has {red} red and {blue} blue balls. Two balls are drawn "
            f"one after another without replacement. Find the probability that "
            f"both are red, as a decimal.",
            p,
            "",
        ),
        r"After one red ball is taken out, how many balls are left, and how many of them are red?",
        [
            r"First ball red: $\frac{<red>}{<tot>}$. Second ball red after that: $\frac{<red1>}{<tot1>}$.",
            r"$P = \frac{<red>}{<tot>}\times\frac{<red1>}{<tot1>} = <p>$",
        ],
        red=red,
        tot=red + blue,
        red1=red - 1,
        tot1=red + blue - 1,
        p=p,
    )


@_t("mathematics", "probability", "hard", True)
def _m_bayes(r):
    r1, b1 = _num(r, 2, 7), _num(r, 2, 7)
    r2, b2 = _num(r, 2, 7), _num(r, 2, 7)
    p1, p2 = F(r1, r1 + b1), F(r2, r2 + b2)
    post = p1 / (p1 + p2)
    return _explain(
        _numeric(
            f"Urn I has {r1} red and {b1} blue balls; Urn II has {r2} red and "
            f"{b2} blue balls. An urn is chosen at random and one ball is drawn; "
            f"it is red. Find the probability that it came from Urn I, as a "
            f"decimal.",
            post,
            "",
        ),
        r"Of all the ways to draw a red ball, what share comes from Urn I?",
        [
            r"Red from Urn I: $\frac{<r1>}{<t1>} = <p1>$. Red from Urn II: $\frac{<r2>}{<t2>} = <p2>$.",
            r"Both urns are equally likely, so the share from Urn I is $\frac{<p1>}{<p1> + <p2>} = <post>$",
        ],
        r1=r1,
        t1=r1 + b1,
        p1=p1,
        r2=r2,
        t2=r2 + b2,
        p2=p2,
        post=post,
    )


@_t("mathematics", "probability", "medium", True)
def _m_binom(r):
    n = _num(r, 4, 10)
    k = _num(r, 1, n - 1)
    return _explain(
        _numeric(
            f"A fair coin is tossed {n} times. Find the probability of getting "
            f"exactly {k} {'head' if k == 1 else 'heads'}, as a decimal.",
            F(math.comb(n, k), 2**n),
            "",
        ),
        r"In how many ways can you choose which tosses are heads?",
        [
            r"There are $\binom{<n>}{<k>}$ ways to choose them, which is $<ways>$.",
            r"Each exact sequence has probability $\frac{1}{2^{<n>}}$, and $2^{<n>} = <two>$.",
            r"$P = \frac{<ways>}{<two>} = <p>$",
        ],
        n=n,
        k=k,
        ways=math.comb(n, k),
        two=2**n,
        p=F(math.comb(n, k), 2**n),
    )


@_t("mathematics", "coordinate_geometry", "easy")
def _m_ptline(r):
    a, b, c = _num(r, 1, 6), _num(r, 1, 6), _num(r, -9, 9)
    x0, y0 = _num(r, -6, 6), _num(r, -6, 6)
    d = sp.Abs(a * x0 + b * y0 + c) / sp.sqrt(a * a + b * b)
    cs = f"+ {c}" if c >= 0 else f"- {-c}"
    return _explain(
        _numeric(
            f"Find the perpendicular distance of the point ({x0}, {y0}) from the "
            f"line {a}x + {b}y {cs} = 0.",
            sp.N(d),
            "units",
        ),
        r"Put the point into the left side of the line's equation. Then divide by $\sqrt{a^2 + b^2}$.",
        [
            r"Left side at the point: $<a>\times<x0!> + <b>\times<y0!> + <c!> = <top>$",
            r"$\sqrt{<a>^2 + <b>^2} = <len>$",
            r"Distance, ignoring any minus sign: $\frac{<size>}{<len>} = <d>$",
        ],
        a=a,
        b=b,
        c=c,
        x0=x0,
        y0=y0,
        top=a * x0 + b * y0 + c,
        size=abs(a * x0 + b * y0 + c),
        len=sp.sqrt(a * a + b * b),
        d=d,
    )


@_t("mathematics", "coordinate_geometry", "medium")
def _m_triangle(r):
    while True:
        pts = [(_num(r, -6, 8), _num(r, -6, 8)) for _ in range(3)]
        (x1, y1), (x2, y2), (x3, y3) = pts
        area2 = x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2)
        if area2 != 0:
            break
    return _explain(
        _numeric(
            f"Find the area of the triangle with vertices {pts[0]}, {pts[1]} and {pts[2]}.",
            F(abs(area2), 2),
            "sq. units",
        ),
        r"Use the area formula with each $x$ times a difference of two $y$ values.",
        [
            r"Area $= \frac{1}{2}|x_1(y_2 - y_3) + x_2(y_3 - y_1) + x_3(y_1 - y_2)|$",
            r"Inside the bars: $<x1!>\times<d1!> + <x2!>\times<d2!> + <x3!>\times<d3!> = <in>$",
            r"Area: $\frac{<size>}{2} = <area>$",
        ],
        x1=x1,
        x2=x2,
        x3=x3,
        d1=y2 - y3,
        d2=y3 - y1,
        d3=y1 - y2,
        size=abs(area2),
        area=F(abs(area2), 2),
        **{"in": area2},
    )


@_t("mathematics", "coordinate_geometry", "medium", True)
def _m_circle(r):
    g, f = _num(r, -6, 6), _num(r, -6, 6)
    c = _num(r, -10, 5)
    while g * g + f * f - c <= 0:
        c -= 5
    rad = sp.sqrt(g * g + f * f - c)
    eq = f"x^2 + y^2 {'+' if g >= 0 else '-'} {abs(2 * g)}x {'+' if f >= 0 else '-'} {abs(2 * f)}y {'+' if c >= 0 else '-'} {abs(c)} = 0"
    return _explain(
        _numeric(f"Find the radius of the circle {eq}.", sp.N(rad), "units"),
        r"Compare it with $x^2 + y^2 + 2gx + 2fy + c = 0$.",
        [
            r"$g = <g>$, $f = <f>$ and $c = <c>$",
            r"$r = \sqrt{g^2 + f^2 - c}$, which is $\sqrt{<g!>^2 + <f!>^2 - <c!>} = <rad>$",
        ],
        g=g,
        f=f,
        c=c,
        rad=rad,
    )


@_t("mathematics", "coordinate_geometry", "medium", True)
def _m_parab(r):
    a, t = _num(r, 1, 5), _num(r, 2, 5)
    x0, y0 = a * t * t, 2 * a * t
    dist = sp.sqrt((x0 - a) ** 2 + y0**2)
    return _explain(
        _numeric(
            f"The point ({x0}, {y0}) lies on the parabola y^2 = {4 * a}x. Find "
            f"its distance from the focus of the parabola.",
            sp.N(dist),
            "units",
        ),
        r"Every point on a parabola is as far from the focus as it is from the directrix.",
        [
            r"$y^2 = 4ax$ gives $a = \frac{<a4>}{4} = <a>$, so the directrix is $x = -<a>$.",
            r"Distance: $<x0> + <a> = <dist>$",
        ],
        a4=4 * a,
        a=a,
        x0=x0,
        dist=dist,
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
    return _explain(
        _numeric(
            f"Find the angle in degrees between the vectors {fa} and {fb}.",
            ang,
            "degrees",
        ),
        r"The dot product links two vectors with the angle between them.",
        [
            r"$\cos\theta = \frac{\vec a\cdot\vec b}{|\vec a||\vec b|}$",
            r"$\vec a\cdot\vec b = <dot>$, $|\vec a| = <na>$ and $|\vec b| = <nb>$",
            r"$\frac{<dot>}{<na>\times<nb>} = <cs>$, and the angle with this cosine is $<ang>$ degrees.",
        ],
        dot=a.dot(b),
        na=na,
        nb=nb,
        cs=a.dot(b) / (na * nb),
        ang=ang,
    )


@_t("mathematics", "vectors", "medium", True)
def _m_cross(r):
    while True:
        a, b = sp.Matrix(_vec(r, 1, 6)), sp.Matrix(_vec(r, -4, 6))
        cr = a.cross(b)
        if cr.norm() != 0:
            break
    return _explain(
        _numeric(
            f"Find the area of the parallelogram whose adjacent sides are the "
            f"vectors ({', '.join(map(str, a))}) and ({', '.join(map(str, b))}).",
            sp.N(cr.norm()),
            "sq. units",
        ),
        r"The area is the length of the cross product of the two sides.",
        [
            r"$\vec a\times\vec b = (<c1>, <c2>, <c3>)$",
            r"Its length: $\sqrt{<c1!>^2 + <c2!>^2 + <c3!>^2} = <area>$",
        ],
        c1=cr[0],
        c2=cr[1],
        c3=cr[2],
        area=cr.norm(),
    )


@_t("mathematics", "vectors", "hard", True)
def _m_triple(r):
    while True:
        a, b, c = (sp.Matrix(_vec(r, -4, 5)) for _ in range(3))
        v = abs(a.dot(b.cross(c)))
        if v != 0:
            break
    f = lambda m: "(" + ", ".join(map(str, m)) + ")"  # noqa: E731
    return _explain(
        _numeric(
            f"Find the volume of the parallelepiped with edges {f(a)}, {f(b)} and {f(c)}.",
            v,
            "cubic units",
            0.0,
        ),
        r"The volume is the size of the scalar triple product $\vec a\cdot(\vec b\times\vec c)$.",
        [
            r"$\vec b\times\vec c = (<d1>, <d2>, <d3>)$",
            r"Dot product with $\vec a$: $<a1!>\times<d1!> + <a2!>\times<d2!> + <a3!>\times<d3!> = <dot>$",
            r"Volume, ignoring any minus sign: $<v>$",
        ],
        a1=a[0],
        a2=a[1],
        a3=a[2],
        d1=b.cross(c)[0],
        d2=b.cross(c)[1],
        d3=b.cross(c)[2],
        dot=a.dot(b.cross(c)),
        v=v,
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
