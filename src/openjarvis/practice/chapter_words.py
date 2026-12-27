"""Suggests the chapter of a question from its words.

Only a suggestion for the tutor, who sees it beside the question: the words of a
page say little about a question that is mostly formulas.
"""

from __future__ import annotations

import re
from functools import lru_cache

from openjarvis.practice.syllabus import chapters

#: For each chapter the beginnings of words that are typical of it. Two spaces
#: part them; a word with ``!`` nearly settles it.
_WORDS = {
    "units_measurement": (
        "!dimensional formula  !dimensions of  !vernier  !screw gauge  "
        "significant figure  least count  percentage error  relative error  "
        "unit of"
    ),
    "kinematics": (
        "!projectile  !projected  horizontal range  uniform acceleration  "
        "thrown vertically  thrown horizontally  average velocity  "
        "average speed  position vector of a particle  river  "
        "displacement-time  velocity-time  dropped from  retardation  "
        "distance travelled"
    ),
    "newton_laws_friction": (
        "!friction  !newton's  !banked  rough incline  inclined plane  "
        "tension in the string  pulley  light string  recoil  impulse  "
        "normal reaction  coefficient of static  linear momentum"
    ),
    "work_energy": (
        "!work done by the force  !power delivered  !coefficient of restitution  "
        "kinetic energy  potential energy  elastic collision  "
        "inelastic collision  collides  work done by  power of the engine  "
        "spring constant  vertical circle  conservative force"
    ),
    "rotational_dynamics": (
        "!moment of inertia  !angular momentum  !torque  !radius of gyration  "
        "!centre of mass  !center of mass  rolls without slipping  rolling  "
        "angular velocity  angular acceleration  uniform rod  solid sphere  "
        "uniform disc"
    ),
    "gravitation": (
        "!escape velocity  !escape speed  !satellite  !kepler  !gravitational  "
        "acceleration due to gravity  orbit around the earth  planet  "
        "surface of the earth  mass of the earth"
    ),
    "solids_liquids": (
        "!young's modulus  !surface tension  !viscosity  !terminal velocity  "
        "!bernoulli  !capillary  !bulk modulus  !excess pressure  "
        "thermal conductivity  thermal expansion  soap bubble  stress  strain  "
        "breaking  hydraulic  density of the liquid  newton's law of cooling  "
        "linear expansion  black body  emissivity"
    ),
    "thermodynamics": (
        "!adiabatic  !isothermal  !carnot  !isobaric  !isochoric  !heat engine  "
        "!refrigerator  first law of thermodynamics  internal energy of the gas  "
        "work done by the gas  latent heat  specific heat  calorimeter"
    ),
    "kinetic_theory": (
        "!rms speed  !root mean square  !degrees of freedom  !mean free path  "
        "!kinetic theory  diatomic gas  monoatomic gas  monatomic gas  "
        "average kinetic energy of the molecules"
    ),
    "oscillations": (
        "!simple harmonic  !s.h.m  !shm  !simple pendulum  !time period of oscill  "
        "oscillat  amplitude  angular frequency  restoring force"
    ),
    "waves": (
        "!organ pipe  !beats  !doppler  !transverse wave  !standing wave  "
        "!stationary wave  !sonometer  speed of sound  fundamental frequency  "
        "wave travelling  harmonic  tuning fork  resonance tube  wavelength"
    ),
    "electrostatics": (
        "!electric field  !capacitor  !capacitance  !gauss  !dipole moment  "
        "!electric potential  !electric flux  !point charge  dielectric  "
        "equipotential  coulomb  parallel plate  charge density  charges"
    ),
    "current_electricity": (
        "!wheatstone  !potentiometer  !kirchhoff  !metre bridge  !meter bridge  "
        "!drift velocity  !internal resistance  !resistivity  emf  ammeter  "
        "voltmeter  galvanometer  resistor  resistance  ohm  current through  "
        "cell of"
    ),
    "magnetism": (
        "!magnetic field at  !cyclotron  !solenoid  !biot  !ampere's  "
        "!magnetic moment  !diamagnetic  !paramagnetic  !ferromagnetic  "
        "!hysteresis  !susceptibility  magnetic field  current carrying  "
        "magnetic force  bar magnet  toroid"
    ),
    "induction_ac": (
        "!self inductance  !mutual inductance  !inductor  !lenz  !faraday's law  "
        "!transformer  !power factor  !impedance  !lcr  !induced emf  "
        "!alternating  reactance  magnetic flux  rms value  resonant frequency  "
        "eddy current  induced current"
    ),
    "em_waves": (
        "!electromagnetic wave  !displacement current  !electromagnetic spectrum  "
        "!poynting  microwave  infrared  ultraviolet  x-rays  gamma rays"
    ),
    "optics": (
        "!lens  !focal length  !refractive index  !mirror  !prism  "
        "!interference  !diffraction  !young's double  !polari  !brewster  "
        "!total internal reflection  !telescope  !microscope  slits  fringe  "
        "critical angle  ray of light  wavefront"
    ),
    "dual_nature": (
        "!photoelectric  !work function  !de broglie  !de-broglie  "
        "!stopping potential  !threshold frequency  !threshold wavelength  "
        "photon  photocurrent"
    ),
    "atoms_nuclei": (
        "!half-life  !half life  !radioactive  !binding energy  !nuclear  "
        "!nucleus  !nuclei  !bohr  !fission  !fusion reaction  !mass defect  "
        "!lyman  !balmer  decay constant  hydrogen atom  alpha particle  "
        "ground state"
    ),
    "electronic_devices": (
        "!semiconductor  !diode  !transistor  !logic gate  !zener  !p-n junction  "
        "!nand  !rectifier  !truth table  !led  forward bias  reverse bias  "
        "doping  depletion"
    ),
    "experimental_skills": (
        "!in an experiment to determine  !to find the focal length of  "
        "student performs  experiment  readings  graph between"
    ),
    "mole_concept_stoichiometry": (
        "!stoichiometr  !limiting reagent  !empirical formula  !molecular formula  "
        "!avogadro  number of moles  number of atoms  molar mass  "
        "percentage composition  grams of  volume at stp  at ntp"
    ),
    "atomic_structure": (
        "!quantum number  !orbital angular  !radial node  !nodes  !aufbau  !hund  "
        "!pauli  !heisenberg  !bohr radius  !isoelectronic  orbitals  "
        "electronic configuration  uncertainty  energy of electron"
    ),
    "chemical_bonding": (
        "!hybridi  !bond order  !molecular orbital  !vsepr  !bond angle  "
        "!lone pair  !dipole moment of  !hydrogen bond  !formal charge  "
        "bond length  geometry  shape of  shape are  covalent  sigma bond  "
        "resonance structure"
    ),
    "thermochemistry": (
        "!enthalpy  !entropy  !gibbs  !hess  !heat of combustion  "
        "!heat of formation  !spontaneous  bond energy  bomb calorimeter  "
        "extensive property  state function"
    ),
    "solutions": (
        "!molality  !molal  !raoult  !osmotic pressure  !boiling point elevation  "
        "!elevation in boiling  !depression in freezing  !freezing point  "
        "!van't hoff  !colligative  !vapour pressure  !henry's law  mole fraction  "
        "isotonic  ideal solution"
    ),
    "chemical_equilibrium": (
        "!equilibrium constant  !le chatelier  !solubility product  !buffer  "
        "!degree of dissociation  !ionisation constant  !ionization constant  "
        "!conjugate acid  !conjugate base  !ph of  common ion  hydrolysis of salt  "
        "weak acid  weak base  equilibrium"
    ),
    "redox": (
        "!oxidation number  !oxidation state of  !disproportionation  !redox  "
        "!oxidising agent  !reducing agent  !oxidizing agent  "
        "balanced equation  acidic medium"
    ),
    "electrochemistry": (
        "!electrode potential  !nernst  !electrolysis  !faraday  !kohlrausch  "
        "!molar conductivity  !conductance  !galvanic cell  !salt bridge  "
        "cell reaction  anode  cathode  corrosion  emf of the cell"
    ),
    "chemical_kinetics": (
        "!rate constant  !first order  !activation energy  !arrhenius  "
        "!order of the reaction  !order of reaction  !rate law  !half-life of  "
        "rate of reaction  second order  zero order  catalyst  molecularity"
    ),
    "periodicity": (
        "!ionisation enthalpy  !ionization enthalpy  !ionisation energy  "
        "!ionization energy  !electron affinity  !electronegativity  "
        "!electron gain  !atomic radi  !ionic radi  periodic table  "
        "same period  same group"
    ),
    "p_block": (
        "!interhalogen  !noble gas  !xef  !oxoacid  !allotrop  !halogens  "
        "!phosphorus  !diborane  !silicones  !borax  !ozone  !sulphuric acid  "
        "ammonia  nitric acid  chlorine  group 15  group 16  group 17  boron"
    ),
    "d_f_block": (
        "!transition element  !transition metal  !lanthan  !actin  "
        "!potassium permanganate  !potassium dichromate  !kmno  "
        "coloured ions  variable oxidation  d-block  f-block"
    ),
    "coordination": (
        "!ligand  !coordination  !complex ion  !crystal field  !cfse  "
        "!octahedral complex  !iupac name of the complex  !chelate  !en)  "
        "!spin only magnetic  !low spin  !high spin  square planar  "
        "tetrahedral complex  linkage isomer"
    ),
    "organic_purification": (
        "!chromatograph  !lassaigne  !kjeldahl  !dumas  !steam distillation  "
        "!fractional distillation  !carius  crystallisation  sublimation  "
        "estimation of"
    ),
    "organic_basics": (
        "!inductive effect  !hyperconjugation  !carbocation  !carbanion  "
        "!resonance effect  !mesomeric  !electrophile  !nucleophile  "
        "!iupac name of the compound  iupac name  !stereoisomer  "
        "!chiral  !tautomer  !enantiomer  "
        "!functional isomer  free radical  isomers  optically active"
    ),
    "hydrocarbons": (
        "!alkene  !alkyne  !alkane  !ozonolysis  !markovnikov  !markownikoff  "
        "!friedel  !wurtz  !aromatic compound  !benzene  !conformation  "
        "ethene  ethyne  propene  acetylene  but-2-ene"
    ),
    "organic_halogens": (
        "!alkyl halide  !haloalkane  !aryl halide  !chlorobenzene  !sn1  !sn2  "
        "!grignard  !alcoholic koh  !swarts  !finkelstein  !dehydrohalogenation  "
        "bromide  chloroform  iodoform"
    ),
    "organic_oxygen": (
        "!aldol  !cannizzaro  !phenol  !aldehyde  !ketone  !carboxylic  !ester  "
        "!tollens  !fehling  !lucas  !williamson  !reimer  !kolbe  !clemmensen  "
        "alcohol  ether  acetone  benzaldehyde  acetic acid  ethanol"
    ),
    "organic_nitrogen": (
        "!amine  !aniline  !diazonium  !hofmann  !hoffmann  !gabriel  !hinsberg  "
        "!carbylamine  !sandmeyer  !azo dye  nitrobenzene  diazotis  coupling"
    ),
    "biomolecules": (
        "!glucose  !fructose  !amino acid  !protein  !dna  !rna  !vitamin  "
        "!carbohydrate  !nucleotide  !peptide  !sucrose  !enzyme  starch  "
        "cellulose  zwitter"
    ),
    "practical_chemistry": (
        "!titration  !titrated  !indicator  !brown ring  !flame test  "
        "!qualitative analysis  !group reagent  !mohr's salt  precipitate  "
        "salt analysis  cation  anion"
    ),
    "gaseous_state": (
        "!van der waals equation  !compressibility factor  !ideal gas equation  "
        "!graham  !effusion  !critical temperature  !partial pressure of  "
        "real gas  boyle  charles"
    ),
    "solid_state": (
        "!unit cell  !packing  !bcc  !fcc  !ccp  !hcp  !body centred  "
        "!face centred  !schottky  !frenkel  !void  crystal  edge length  lattice"
    ),
    "surface_chemistry": (
        "!adsorption  !colloid  !tyndall  !freundlich  !langmuir  !coagulation  "
        "!micelle  !emulsion  !physisorption  !chemisorption  lyophilic"
    ),
    "s_block": (
        "!alkali metal  !alkaline earth  !hydrogen peroxide  !heavy water  "
        "!hard water  !hardness of water  !plaster of paris  !washing soda  "
        "sodium hydroxide  calcium  magnesium  lithium"
    ),
    "metallurgy": (
        "!froth  !roasting  !calcination  !smelting  !ellingham  !blast furnace  "
        "!zone refining  !ore of  !ores  !flux and slag  !leaching  refining"
    ),
    "polymers": (
        "!polymer  !nylon  !bakelite  !monomer  !antacid  !analgesic  !antiseptic  "
        "!detergent  !rubber  !tranquil  drug  soap"
    ),
    "environmental_chemistry": (
        "!photochemical smog  !acid rain  !greenhouse  !global warming  "
        "!eutrophication  !bod  !ozone layer  pollut"
    ),
    "sets_functions": (
        "!equivalence relation  !domain of  !range of the function  !onto  "
        "!one-one  !bijective  !injective  !surjective  !power set  !symmetric and  "
        "!reflexive  subset  relation on  greatest integer  fog  composite function"
    ),
    "complex_numbers": (
        "!complex number  !argument of  !cube root of unity  !cube roots of unity  "
        "!conjugate of z  !argand  !imaginary part  !purely imaginary  arg  modulus"
    ),
    "algebra_quadratics": (
        "!quadratic equation  !roots of the equation  !discriminant  "
        "!roots of the quadratic  roots of  real roots  equal roots  common root"
    ),
    "matrices": (
        "!matrix  !matrices  !determinant  !adj  !singular  !cramer  "
        "!system of linear equations  !system of equations  unique solution  "
        "infinitely many solutions  skew-symmetric  order 3"
    ),
    "permutations": (
        "!number of ways  !permutation  !combination  !arranged  "
        "!how many words  !how many numbers  letters of the word  digits  "
        "can be formed  arranging  seated"
    ),
    "binomial": (
        "!binomial  !coefficient of x  !in the expansion of  !middle term  "
        "!general term  !term independent of  expansion"
    ),
    "sequences_series": (
        "!arithmetic progression  !geometric progression  !a.p  !g.p  "
        "!harmonic progression  !common ratio  !common difference  "
        "!arithmetic mean  !geometric mean  sum of the series  "
        "sum of first  sum of the first  n terms  terms of the series"
    ),
    "limits_derivatives": (
        "!lim  !continuous at  !differentiable  !local maximum  !local minimum  "
        "!maxima  !minima  !tangent to the curve  !normal to the curve  "
        "!increasing function  !decreasing  !rolle  !mean value theorem  "
        "derivative  dy/dx  maximum value of  minimum value of  rate of change"
    ),
    "integrals": (
        "!integral  !area bounded  !area enclosed  !area of the region  "
        "!antiderivative  ∫  dx is equal"
    ),
    "differential_equations": (
        "!differential equation  !integrating factor  degree and order  solution curve"
    ),
    "coordinate_geometry": (
        "!circle  !parabola  !ellipse  !hyperbola  !directrix  !latus rectum  "
        "!eccentricity  !focus of  !locus  !straight line  !slope of  "
        "!orthocentre  !chord  centroid  tangents  triangle with vertices  "
        "equation of the line"
    ),
    "geometry_3d": (
        "!direction cosines  !direction ratios  !skew lines  "
        "!shortest distance between the lines  !equation of the plane  !plane  "
        "foot of the perpendicular  image of the point  x-1"
    ),
    "vectors": (
        "!vectors a  !unit vector  !scalar triple  !cross product  !dot product  "
        "!coplanar  !vector  perpendicular to both  projection of"
    ),
    "statistics": (
        "!standard deviation  !variance  !mean deviation  !median  "
        "mean of  observations"
    ),
    "probability": (
        "!probability  !bayes  !random variable  !dice  !die is  !coin  "
        "!independent events  !mutually exclusive  drawn at random  "
        "without replacement  urn  balls"
    ),
    "trigonometry": (
        "!sin⁻1  !tan⁻1  !inverse trigonometric  !principal value  "
        "!general solution of  !cot  !cosec  !angle of elevation  "
        "!height of the tower  sin  cos  tan  sec"
    ),
}
_STRONG, _WEAK = 3, 1
#: The best must have this much, and be ahead of the next by as much as a word.
_LEAST = 2


@lru_cache(maxsize=1)
def _rules() -> dict[str, list[tuple[re.Pattern[str], int]]]:
    rules = {}
    for chapter, words in _WORDS.items():
        rules[chapter] = [
            (
                re.compile(rf"(?<![a-z]){re.escape(word.removeprefix('!'))}"),
                _STRONG if word.startswith("!") else _WEAK,
            )
            for word in words.split("  ")
        ]
    return rules


def suggest(text: str, subject: str = "") -> str:
    """The likeliest chapter for *text*, or "" when the words do not tell."""
    plain = " ".join(text.replace("’", "'").lower().split())
    scores: list[tuple[int, str]] = []
    for chapter, rules in _rules().items():
        if subject and chapters()[chapter].subject != subject:
            continue
        score = sum(weight for rule, weight in rules if rule.search(plain))
        scores.append((score, chapter))
    if not scores:
        return ""
    scores.sort(reverse=True)
    best, second = scores[0], scores[1]
    return best[1] if best[0] >= _LEAST and best[0] > second[0] else ""


__all__ = ["suggest"]
