"""The chapters of JEE, as a teacher sorts the questions of a test.

``unit`` is the number of the chapter's unit in the official JEE Main 2027
syllabus of its subject. A large unit is split the way the school books split
it. Chapters with ``unit`` 0 are only in the JEE Advanced 2026 syllabus.

Where the app has its own questions for a chapter, the chapter's id is the
topic of those questions.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from openjarvis.practice.questions import CHAPTERS, SUBJECTS


@dataclass(frozen=True, slots=True)
class Chapter:
    id: str
    subject: str
    unit: int
    name: str

    @property
    def advanced_only(self) -> bool:
        return self.unit == 0

    @property
    def built_in(self) -> bool:
        """Whether the app has its own questions on it."""
        return self.id in CHAPTERS


#: Id, unit, and the name where the app has no questions of its own.
_PHYSICS = [
    ("units_measurement", 1, "Units, measurements and errors"),
    ("kinematics", 2, ""),
    ("newton_laws_friction", 3, ""),
    ("work_energy", 4, ""),
    ("rotational_dynamics", 5, ""),
    ("gravitation", 6, "Gravitation"),
    ("solids_liquids", 7, "Properties of solids and liquids"),
    ("thermodynamics", 8, ""),
    ("kinetic_theory", 9, "Kinetic theory of gases"),
    ("oscillations", 10, "Oscillations"),
    ("waves", 10, "Waves"),
    ("electrostatics", 11, ""),
    ("current_electricity", 12, ""),
    ("magnetism", 13, "Magnetic effects of current and magnetism"),
    ("induction_ac", 14, "Electromagnetic induction and alternating current"),
    ("em_waves", 15, "Electromagnetic waves"),
    ("optics", 16, ""),
    ("dual_nature", 17, "Dual nature of matter and radiation"),
    ("atoms_nuclei", 18, "Atoms and nuclei"),
    ("electronic_devices", 19, "Electronic devices (semiconductors)"),
    ("experimental_skills", 20, "Experimental skills"),
]
_CHEMISTRY = [
    ("mole_concept_stoichiometry", 1, ""),
    ("atomic_structure", 2, "Atomic structure"),
    ("chemical_bonding", 3, "Chemical bonding"),
    ("thermochemistry", 4, ""),
    ("solutions", 5, "Solutions"),
    ("chemical_equilibrium", 6, ""),
    ("redox", 7, "Redox reactions"),
    ("electrochemistry", 7, ""),
    ("chemical_kinetics", 8, "Chemical kinetics"),
    ("periodicity", 9, "Periodic table and periodicity"),
    ("p_block", 10, "p-block elements"),
    ("d_f_block", 11, "d- and f-block elements"),
    ("coordination", 12, "Coordination compounds"),
    ("organic_purification", 13, "Purification and analysis of organic compounds"),
    ("organic_basics", 14, ""),
    ("hydrocarbons", 15, "Hydrocarbons"),
    ("organic_halogens", 16, "Haloalkanes and haloarenes"),
    ("organic_oxygen", 17, "Alcohols, phenols, ethers, carbonyls and acids"),
    ("organic_nitrogen", 18, "Amines and diazonium salts"),
    ("biomolecules", 19, "Biomolecules"),
    ("practical_chemistry", 20, "Practical chemistry"),
    ("gaseous_state", 0, ""),
    ("solid_state", 0, "Solid state"),
    ("surface_chemistry", 0, "Surface chemistry"),
    ("s_block", 0, "Hydrogen and s-block elements"),
    ("metallurgy", 0, "Isolation of metals"),
    ("polymers", 0, "Polymers and chemistry in everyday life"),
    ("environmental_chemistry", 0, "Environmental chemistry"),
]
_MATHEMATICS = [
    ("sets_functions", 1, "Sets, relations and functions"),
    ("complex_numbers", 2, "Complex numbers"),
    ("algebra_quadratics", 2, ""),
    ("matrices", 3, "Matrices and determinants"),
    ("permutations", 4, "Permutations and combinations"),
    ("binomial", 5, "Binomial theorem"),
    ("sequences_series", 6, ""),
    ("limits_derivatives", 7, ""),
    ("integrals", 8, ""),
    ("differential_equations", 9, "Differential equations"),
    ("coordinate_geometry", 10, ""),
    ("geometry_3d", 11, "Three dimensional geometry"),
    ("vectors", 12, ""),
    ("statistics", 13, "Statistics"),
    ("probability", 13, ""),
    ("trigonometry", 14, ""),
]


@lru_cache(maxsize=1)
def chapters() -> dict[str, Chapter]:
    """Every chapter by its id, in the order of the syllabus."""
    lists = zip(SUBJECTS, (_PHYSICS, _CHEMISTRY, _MATHEMATICS), strict=True)
    return {
        id_: Chapter(id_, subject, unit, name or CHAPTERS[id_][0])
        for subject, rows in lists
        for id_, unit, name in rows
    }


__all__ = ["Chapter", "chapters"]
