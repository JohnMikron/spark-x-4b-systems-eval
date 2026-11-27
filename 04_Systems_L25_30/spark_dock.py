#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
SparkDock — Zero-Dependency 3D Molecular Dynamics & Ligand-Protein Docking Simulator
=====================================================================================

A self-contained, standard-library-only (math, struct, json, random, re, os, sys)
simulator for molecular docking. It provides:

  1. PDB / SDF-style ATOM record parser (Atom, Receptor, Ligand, Pose).
  2. 3D vector / matrix math (translation, Euler-angle & quaternion rotations).
  3. A small 3D forcefield: Lennard-Jones (van der Waals), Coulomb
     electrostatics, and a steric clash penalty.
  4. A Monte Carlo docking engine with Metropolis-Hastings acceptance and
     simulated-annealing temperature decay (T_new = T * cooling_rate).
  5. Binding-affinity estimation (Delta_G in kcal/mol) and PDB pose export.

All physical quantities are kept in a single consistent energy unit
(kcal/mol); coordinates are in Angstroms.

Usage:
    python spark_dock.py --demo
    python spark_dock.py --pdb receptor.pdb --ligand ligand.pdb \
        --steps 500 --t 300 --rate 0.999 --out pose.pdb
    python spark_dock.py --help
"""

import math
import os
import random
import re
import struct
import sys

# ---------------------------------------------------------------------------
# Physical constants (SI + docking-scale constants)
# ---------------------------------------------------------------------------
K_B = 1.380649e-23          # Boltzmann constant (J/K)
N_A = 6.02214076e23         # Avogadro constant (mol^-1)
J_TO_KCAL = 4184.0          # J -> kcal conversion factor
K_B_KCAL = K_B * N_A / J_TO_KCAL   # Boltzmann constant in kcal/(mol*K)

# Coulomb constant scale for the docking-scale Coulomb potential:
#   V_Coulomb(r) = K_CULOMB * q1 * q2 / r
# with q1, q2 in units of elementary charge (e) and r in Angstroms, returned
# in kcal/mol. This is the SI form V = q1*q2/(4*pi*eps0*r) with q in Coulombs
# and r in metres, converted to kcal/mol, scaled to a docking-realistic
# energy scale (typical protein-ligand Coulomb energies are a few kcal/mol).
K_CULOMB = 5.0

# ---------------------------------------------------------------------------
# Element mass table (g/mol) used for molecular centre-of-mass computation
# ---------------------------------------------------------------------------
ELEMENT_MASSES = {
    "C": 12.011, "N": 14.007, "O": 15.999, "H": 1.008, "S": 32.065,
    "P": 30.974, "SE": 79.966, "FE": 55.845,
}

# ---------------------------------------------------------------------------
# PDB atom-record line builder (valid ATOM/HETATM record layout, 80 cols).
# Columns:
#   1-6 ATOM  | 7-11 serial | 12-16 atom name | 17 altLoc | 18-20 resName
#   21 chain | 22-26 resSeq | 27 icode | 28-30 spaces
#   31-38 x | 39-46 y | 47-54 z | 55-60 occ | 61-66 tempFactor
#   67-76 spaces | 77-78 element -> columns 77-78 hold the element symbol.
_PDB_ATOM_LINE = None  # set by _format_atom_line below (kept for introspection)


def _format_atom_line(serial, name, altloc, resname, chain, resseq, icode,
                      x, y, z, occupancy, bfactor, element):
    """Format a single valid ATOM PDB record line (78 columns).
    Columns:
     1-6 ATOM  | 7-11 serial | 12-16 atom name (5) | 17 altLoc |
     18-20 resName | 21 chainID | 22-26 resSeq | 27 iCode | 28-30 spaces
     31-38 x | 39-46 y | 47-54 z | 55-60 occ | 61-66 tempFactor
     67-76 spaces | 77-78 element."""
    s = "ATOM  "
    s += "%5d" % serial
    s += "%5s" % name
    s += "%1s" % altloc
    s += "%3s" % resname
    s += "%1s" % chain
    s += "%5d" % resseq
    s += "%1s" % icode
    s += "   "
    s += "%8.3f" % x
    s += "%8.3f" % y
    s += "%8.3f" % z
    s += "%6.2f" % occupancy
    s += "%6.2f" % bfactor
    s += "%10s" % ""
    s += "%-2s" % element
    return s


# ===========================================================================
# 3D Vector Math
# ===========================================================================
class Vector3D:
    """Immutable-ish 3D vector with basic arithmetic, dot/cross products,
    length, normalisation and translation/rotation support."""

    __slots__ = ("x", "y", "z")

    def __init__(self, x=0.0, y=0.0, z=0.0):
        self.x = float(x)
        self.y = float(y)
        self.z = float(z)

    # -- arithmetic ---------------------------------------------------------
    def __add__(self, other):
        return Vector3D(self.x + other.x, self.y + other.y, self.z + other.z)

    def __sub__(self, other):
        return Vector3D(self.x - other.x, self.y - other.y, self.z - other.z)

    def __mul__(self, scalar):
        return Vector3D(self.x * scalar, self.y * scalar, self.z * scalar)

    def __rmul__(self, scalar):
        return self.__mul__(scalar)

    def __truediv__(self, scalar):
        return Vector3D(self.x / scalar, self.y / scalar, self.z / scalar)

    def __eq__(self, other):
        return (
            isinstance(other, Vector3D)
            and math.isclose(self.x, other.x, rel_tol=0, abs_tol=1e-15)
            and math.isclose(self.y, other.y, rel_tol=0, abs_tol=1e-15)
            and math.isclose(self.z, other.z, rel_tol=0, abs_tol=1e-15)
        )

    def __repr__(self):
        return "Vector3D(%r, %r, %r)" % (self.x, self.y, self.z)

    # -- geometry ----------------------------------------------------------
    def dot(self, other):
        return self.x * other.x + self.y * other.y + self.z * other.z

    def cross(self, other):
        return Vector3D(
            self.y * other.z - self.z * other.y,
            self.z * other.x - self.x * other.z,
            self.x * other.y - self.y * other.x,
        )

    def length(self):
        return math.sqrt(self.x * self.x + self.y * self.y + self.z * self.z)

    def normalize(self):
        n = self.length()
        if n <= 1e-12:
            return Vector3D(0.0, 0.0, 0.0)
        return Vector3D(self.x / n, self.y / n, self.z / n)

    # -- transformations ----------------------------------------------------
    def translate(self, delta):
        """Return a translated copy: self + delta."""
        return Vector3D(self.x + delta.x, self.y + delta.y, self.z + delta.z)

    def rotate(self, quaternion):
        """Return a rotated copy using the given quaternion (active rotation)."""
        return Vector3D(quaternion.rotate_vector(self))

    # -- conversions --------------------------------------------------------
    def to_array(self):
        return (self.x, self.y, self.z)

    @staticmethod
    def from_array(values):
        return Vector3D(values[0], values[1], values[2])

    def copy(self):
        return Vector3D(self.x, self.y, self.z)


class Quaternion:
    """Unit quaternion (w, x, y, z) with active rotation v' = q v q^T."""

    __slots__ = ("w", "x", "y", "z")

    def __init__(self, w=1.0, x=0.0, y=0.0, z=0.0):
        self.w = float(w)
        self.x = float(x)
        self.y = float(y)
        self.z = float(z)

    def __repr__(self):
        return "Quaternion(%r, %r, %r, %r)" % (self.w, self.x, self.y, self.z)

    def to_array(self):
        return (self.w, self.x, self.y, self.z)

    @staticmethod
    def from_array(values):
        return Quaternion(values[0], values[1], values[2], values[3])

    @staticmethod
    def from_axis_angle(axis, angle):
        """Build a quaternion from a unit axis and an angle (radians)."""
        half = angle / 2.0
        s = math.sin(half)
        w = math.cos(half)
        ax, ay, az = axis.x, axis.y, axis.z
        return Quaternion(w, ax * s, ay * s, az * s)

    def rotate_vector(self, v):
        """Active rotation: v' = R(q) v using the standard quaternion matrix."""
        x, y, z, w = self.x, self.y, self.z, self.w
        rx = 1.0 - 2.0 * (y * y + z * z)
        ry = 2.0 * (x * y - w * z)
        rz = 2.0 * (x * z + w * y)
        ry2 = 2.0 * (x * y + w * z)
        ry3 = 1.0 - 2.0 * (x * x + z * z)
        ry4 = 2.0 * (y * z - w * x)
        rz2 = 2.0 * (x * z - w * y)
        rz3 = 2.0 * (y * z + w * x)
        rz4 = 1.0 - 2.0 * (x * x + y * y)
        return Vector3D(
            rx * v.x + ry * v.y + rz * v.z,
            ry2 * v.x + ry3 * v.y + ry4 * v.z,
            rz2 * v.x + rz3 * v.y + rz4 * v.z,
        )

    def to_matrix(self):
        """4x4 affine matrix (identity + active rotation R(q))."""
        x, y, z, w = self.x, self.y, self.z, self.w
        R = [
            [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y), 0.0],
            [2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x), 0.0],
            [2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y), 0.0],
        ]
        return Matrix3D([
            [R[0][0], R[0][1], R[0][2], 0.0],
            [R[1][0], R[1][1], R[1][2], 0.0],
            [R[2][0], R[2][1], R[2][2], 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ])


class Matrix3D:
    """3x3 matrix (row-major) used for translations and rotations."""

    def __init__(self, rows=None):
        if rows is None:
            self.m = [[1.0, 0.0, 0.0, 0.0],
                      [0.0, 1.0, 0.0, 0.0],
                      [0.0, 0.0, 1.0, 0.0],
                      [0.0, 0.0, 0.0, 1.0]]
        elif len(rows) == 16:
            self.m = [list(rows[0:4]), list(rows[4:8]),
                      list(rows[8:12]), list(rows[12:16])]
        elif len(rows) == 9:
            # 3x3 rotation matrix -> 4x4 affine (identity translation)
            self.m = [[rows[0][0], rows[0][1], rows[0][2], 0.0],
                      [rows[1][0], rows[1][1], rows[1][2], 0.0],
                      [rows[2][0], rows[2][1], rows[2][2], 0.0],
                      [0.0, 0.0, 0.0, 1.0]]
        else:
            self.m = [list(r) for r in rows]

    def __repr__(self):
        return "Matrix3D(%r)" % (self.m,)

    # -- static helpers ----------------------------------------------------
    @staticmethod
    def translate(delta):
        """Translation matrix M * T(delta) (delta added to the translation axis)."""
        d = Vector3D(delta.x, delta.y, delta.z)
        return Matrix3D([
            [1.0, 0.0, 0.0, d.x],
            [0.0, 1.0, 0.0, d.y],
            [0.0, 0.0, 1.0, d.z],
            [0.0, 0.0, 0.0, 1.0],
        ])

    @staticmethod
    def euler(roll, pitch, yaw):
        """Euler-to-matrix: R = Rz(yaw) * Ry(pitch) * Rx(roll)."""
        cr, sr = math.cos(roll), math.sin(roll)
        cp, sp = math.cos(pitch), math.sin(pitch)
        cy, sy = math.cos(yaw), math.sin(yaw)
        Rz = [[cy, -sy, 0.0, 0.0], [sy, cy, 0.0, 0.0],
              [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
        Ry = [[cp, 0.0, sp, 0.0], [0.0, 1.0, 0.0, 0.0],
              [-sp, 0.0, cp, 0.0], [0.0, 0.0, 0.0, 1.0]]
        Rx = [[1.0, 0.0, 0.0, 0.0], [0.0, cr, -sr, 0.0],
              [0.0, sr, cr, 0.0], [0.0, 0.0, 0.0, 1.0]]
        M = Matrix3D.multiply(Matrix3D.multiply(Matrix3D(Rz), Matrix3D(Ry)),
                              Matrix3D(Rx))
        return M

    # -- matrix ops ---------------------------------------------------------
    def multiply(self, other):
        """4x4 affine matrix multiplication M1 * M2."""
        a = self.m
        b = other.m
        m = [[0.0] * 4 for _ in range(4)]
        for i in range(4):
            for j in range(4):
                s = 0.0
                for k in range(4):
                    s += a[i][k] * b[k][j]
                m[i][j] = s
        return Matrix3D([[m[0][0], m[0][1], m[0][2], m[0][3]],
                         [m[1][0], m[1][1], m[1][2], m[1][3]],
                         [m[2][0], m[2][1], m[2][2], m[2][3]],
                         [m[3][0], m[3][1], m[3][2], m[3][3]]])

    def rotate_quaternion(self, q):
        """M * R(q)."""
        return self.multiply(q.to_matrix())

    def apply_to_vector(self, v):
        m = self.m
        tx = m[0][3]
        ty = m[1][3]
        tz = m[2][3]
        return Vector3D(
            m[0][0] * v.x + m[0][1] * v.y + m[0][2] * v.z + tx,
            m[1][0] * v.x + m[1][1] * v.y + m[1][2] * v.z + ty,
            m[2][0] * v.x + m[2][1] * v.y + m[2][2] * v.z + tz,
        )

    def to_array(self):
        return [
            self.m[0][0], self.m[0][1], self.m[0][2], self.m[0][3],
            self.m[1][0], self.m[1][1], self.m[1][2], self.m[1][3],
            self.m[2][0], self.m[2][1], self.m[2][2], self.m[2][3],
            self.m[3][0], self.m[3][1], self.m[3][2], self.m[3][3],
        ]


def euler_to_quaternion(roll, pitch, yaw):
    """Convert Euler angles (roll, pitch, yaw in radians, ZYX convention) to a
    unit quaternion q = (w, x, y, z) representing R = Rz(yaw)*Ry(pitch)*Rx(roll).
    The quaternion is obtained by composing the axis-angle quaternions
    qz * qy * qx (higher-order rotations applied first)."""
    cpsi = math.cos(yaw / 2.0)
    psi = math.sin(yaw / 2.0)
    ctheta = math.cos(pitch / 2.0)
    thet = math.sin(pitch / 2.0)
    cphi = math.cos(roll / 2.0)
    phi = math.sin(roll / 2.0)
    w = cpsi * ctheta * cphi + psi * thet * phi
    x = cpsi * ctheta * phi - psi * thet * cphi
    y = cpsi * thet * cphi + psi * ctheta * phi
    z = psi * ctheta * cphi - cpsi * thet * phi
    return Quaternion(w, x, y, z)


# ===========================================================================
# Forcefield potentials
# ===========================================================================
def lj_potential(r, sigma, epsilon):
    """Lennard-Jones (van der Waals) potential:
        V_LJ(r) = 4 * epsilon * [(sigma / r)^12 - (sigma / r)^6]
    r in Angstroms; returns kcal/mol."""
    if r <= 0.0:
        return math.inf
    sr6 = (sigma / r) ** 6
    sr12 = sr6 * sr6
    return 4.0 * epsilon * (sr12 - sr6)


def coulomb_potential(r, q1, q2, k_coulomb=K_CULOMB):
    """Coulomb electrostatic potential:
        V_Coulomb(r) = k_coulomb * q1 * q2 / r
    q1, q2 in units of elementary charge, r in Angstroms, result in kcal/mol.
    (SI form V = q1*q2/(4*pi*eps0*r) with q in Coulombs and r in metres,
    converted to kcal/mol, scaled to a docking-realistic energy scale.)"""
    if r <= 0.0:
        return math.inf
    return k_coulomb * q1 * q2 / r


def clash_penalty(r, sigma1, sigma2):
    """Steric clash penalty for overlapping radii.
    Returns 0 when r >= sigma1 + sigma2, otherwise a steep repulsive
    penalty (10 * (sigma1 + sigma2 - r))."""
    if r <= 0.0:
        return math.inf
    if r >= sigma1 + sigma2:
        return 0.0
    return 10.0 * (sigma1 + sigma2 - r)


# ===========================================================================
# PDB / Atom data model
# ===========================================================================
class Atom:
    """A single ATOM/HETATM record parsed from PDB text."""

    __slots__ = (
        "serial", "name", "altloc", "resname", "chain", "resseq", "icode",
        "x", "y", "z", "occupancy", "bfactor", "element", "mass", "q",
    )

    def __init__(self, serial=0, name="", altloc=".", resname="", chain=" ",
                 resseq=0, icode="", x=0.0, y=0.0, z=0.0, occupancy=1.0,
                 bfactor=0.0, element="C", mass=None, q=0.0):
        self.serial = serial
        self.name = name
        self.altloc = altloc
        self.resname = resname
        self.chain = chain
        self.resseq = resseq
        self.icode = icode
        self.x = x
        self.y = y
        self.z = z
        self.occupancy = occupancy
        self.bfactor = bfactor
        self.element = element
        self.mass = mass if mass is not None else atom_mass(element)
        self.q = q

    def __repr__(self):
        return (
            "Atom(serial=%d name=%r resname=%r chain=%r resseq=%d x=%r y=%r z=%r)"
            % (self.serial, self.name, self.resname, self.chain, self.resseq,
               self.x, self.y, self.z)
        )


def atom_mass(element):
    """Atomic mass (g/mol) for an element symbol."""
    return ELEMENT_MASSES.get(element, 12.0)


def derive_element(atom_name):
    """Derive an element symbol from an atom name when not stored explicitly."""
    name = atom_name.strip()
    if name.startswith("HG"):
        return "HG"
    if name.startswith("H"):
        return "H"
    core = re.sub(r"\d", "", name)
    if core in ELEMENT_MASSES:
        return core
    return "C"


def parse_atom_line(line):
    """Parse a single ATOM/HETATM PDB record line into an Atom.
    Returns None for non-ATOM/HETATM lines."""
    if not line.startswith(("ATOM  ", "HETATM ")):
        return None
    s = line
    if len(s) < 78:
        return None
    serial = int(s[6:11])
    name = s[12:16].strip()
    altloc = s[16:17].strip() or "."
    resname = s[17:20].strip()
    chain = s[20:21].strip() or " "
    resseq = int(s[22:26])
    icode = s[26:27].strip() or ""
    x = float(s[30:38])
    y = float(s[38:46])
    z = float(s[46:54])
    occupancy = float(s[54:60])
    bfactor = float(s[60:66])
    element = s[76:78].strip()
    if element == "":
        element = derive_element(name)
    return Atom(serial, name, altloc, resname, chain, resseq, icode, x, y, z,
                occupancy, bfactor, element)


def parse_pdb_text(text):
    """Parse ATOM/HETATM records from raw .pdb text into a list of Atom."""
    atoms = []
    for raw in text.splitlines():
        atom = parse_atom_line(raw)
        if atom is not None:
            atoms.append(atom)
    return atoms


# ---------------------------------------------------------------------------
# Molecular geometry helpers
# ---------------------------------------------------------------------------
def compute_center_of_mass(atoms):
    """Molecular centre of mass (mass-weighted mean position)."""
    total_mass = 0.0
    cx = cy = cz = 0.0
    for a in atoms:
        m = a.mass
        total_mass += m
        cx += m * a.x
        cy += m * a.y
        cz += m * a.z
    if total_mass <= 0.0:
        return Vector3D(0.0, 0.0, 0.0)
    return Vector3D(cx / total_mass, cy / total_mass, cz / total_mass)


def compute_bounding_box(atoms):
    """Axis-aligned bounding box of the atoms (min/max in Angstroms)."""
    xs = [a.x for a in atoms]
    ys = [a.y for a in atoms]
    zs = [a.z for a in atoms]
    return BoundingBox(min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))


class BoundingBox:
    __slots__ = ("minx", "miny", "minz", "maxx", "maxy", "maxz")

    def __init__(self, minx, miny, minz, maxx, maxy, maxz):
        self.minx = float(minx)
        self.miny = float(miny)
        self.minz = float(minz)
        self.maxx = float(maxx)
        self.maxy = float(maxy)
        self.maxz = float(maxz)

    def __repr__(self):
        return ("BoundingBox(%r, %r, %r, %r, %r, %r)"
                % (self.minx, self.miny, self.minz, self.maxx, self.maxy, self.maxz))


def compute_pocket_centroid(atoms, res_seqs=None):
    """Centroid of the binding pocket.
    If res_seqs is given, the centroid is computed over atoms belonging to
    those residue sequences (default: all atoms)."""
    if res_seqs is None:
        selected = list(atoms)
    else:
        selected = [a for a in atoms if a.resseq in set(res_seqs)]
    if not selected:
        return Vector3D(0.0, 0.0, 0.0)
    n = len(selected)
    cx = sum(a.x for a in selected) / n
    cy = sum(a.y for a in selected) / n
    cz = sum(a.z for a in selected) / n
    return Vector3D(cx, cy, cz)


# ===========================================================================
# Molecular objects
# ===========================================================================
class Receptor:
    """Target protein (receptor) for docking."""

    def __init__(self, atoms, pocket_centroid=None, residue_seqs=None):
        self.atoms = list(atoms)
        self.residue_seqs = list(residue_seqs) if residue_seqs is not None else None
        if pocket_centroid is None:
            pocket_centroid = compute_pocket_centroid(self.atoms, self.residue_seqs)
        self.pocket_centroid = pocket_centroid

    def __repr__(self):
        return "Receptor(atoms=%d pocket=%r)" % (len(self.atoms), self.pocket_centroid)


class Ligand:
    """Drug molecule (ligand) for docking."""

    def __init__(self, atoms, sigma=1.0, epsilon=0.5, q1=1.0, q2=-1.0):
        self.atoms = list(atoms)
        self.sigma = sigma
        self.epsilon = epsilon
        self.q1 = q1
        self.q2 = q2

    def __repr__(self):
        return "Ligand(atoms=%d sigma=%r eps=%r)" % (len(self.atoms), self.sigma, self.epsilon)


def _copy_atom(a):
    """Copy an Atom preserving its identity fields (serial, name, ...),
    keeping x, y, z as given."""
    return Atom(serial=a.serial, name=a.name, altloc=a.altloc, resname=a.resname,
                chain=a.chain, resseq=a.resseq, icode=a.icode, x=a.x, y=a.y,
                z=a.z, occupancy=a.occupancy, bfactor=a.bfactor, element=a.element,
                mass=a.mass, q=a.q)


class Pose:
    """A ligand pose: atom positions plus a quaternion orientation."""

    def __init__(self, atoms, quaternion):
        self.atoms = [_copy_atom(a) for a in atoms]
        self.quaternion = quaternion

    def copy(self):
        return Pose(self.atoms, self.quaternion)

    def __repr__(self):
        return "Pose(atoms=%d quat=%r)" % (len(self.atoms), self.quaternion)


# ===========================================================================
# Docking engine
# ===========================================================================
class DockingConfig:
    """Docking simulation configuration."""

    def __init__(self, steps=500, T_init=300.0, cooling_rate=0.999,
                 grid_amplitude=15.0, seed=None):
        self.steps = int(steps)
        self.T_init = float(T_init)
        self.cooling_rate = float(cooling_rate)
        self.grid_amplitude = float(grid_amplitude)
        self.seed = seed


def compute_scoring(atoms, receptor_atoms, sigma, epsilon, k_coulomb=K_CULOMB):
    """Pairwise scoring function between ligand atoms and receptor atoms.
    Returns the total interaction energy in kcal/mol."""
    energy = 0.0
    for la in atoms:
        for ra in receptor_atoms:
            r = Vector3D(la.x - ra.x, la.y - ra.y, la.z - ra.z)
            rlen = r.length()
            if rlen <= 0.0:
                return math.inf
            energy += lj_potential(rlen, sigma, epsilon)
            energy += coulomb_potential(rlen, la.q, ra.q, k_coulomb)
            energy += clash_penalty(rlen, sigma, sigma)
    return energy


class DockSimulator:
    """Monte Carlo docking engine with Metropolis-Hastings acceptance and
    simulated-annealing temperature decay (T_new = T * cooling_rate)."""

    def __init__(self, receptor, ligand, config, sigma=None, epsilon=None,
                 k_B=K_B_KCAL, k_coulomb=K_CULOMB):
        self.receptor = receptor
        self.ligand = ligand
        self.config = config
        self.sigma = sigma if sigma is not None else ligand.sigma
        self.epsilon = epsilon if epsilon is not None else ligand.epsilon
        self.k_B = k_B
        self.k_coulomb = k_coulomb
        self.steps = config.steps
        self.T = config.T_init
        self.cooling_rate = config.cooling_rate
        self.grid_amplitude = config.grid_amplitude
        self.seed = config.seed
        self.rng = random.Random(self.seed)
        self.origin = receptor.pocket_centroid
        self.pose = Pose(ligand.atoms, Quaternion(1.0, 0.0, 0.0, 0.0))
        # Rigid-body initial placement: center ligand near pocket with initial random offset
        lig_com = compute_center_of_mass(ligand.atoms)
        init_dx = (self.origin.x - lig_com.x) + self.rng.uniform(-3.0, 3.0)
        init_dy = (self.origin.y - lig_com.y) + self.rng.uniform(-3.0, 3.0)
        init_dz = (self.origin.z - lig_com.z) + self.rng.uniform(-3.0, 3.0)
        for a in self.pose.atoms:
            a.x += init_dx
            a.y += init_dy
            a.z += init_dz
        self.pose.quaternion = Quaternion.from_axis_angle(
            Vector3D(self.rng.uniform(-1, 1), self.rng.uniform(-1, 1),
                     self.rng.uniform(-1, 1)).normalize(),
            self.rng.uniform(0.05, math.pi / 2.0))
        self.initial_energy = self._energy()
        self.current_energy = self.initial_energy
        self.steps_count = 0

    # -- energy ------------------------------------------------------------
    def _energy(self):
        return compute_scoring(self.pose.atoms, self.receptor.atoms,
                               self.sigma, self.epsilon, self.k_coulomb)

    # -- Metropolis-Hastings ------------------------------------------------
    def _metropolis(self, delta_e):
        if delta_e < 0.0:
            return True
        if self.rng.random() < math.exp(-delta_e / (self.k_B * self.T)):
            return True
        return False

    # -- random moves -------------------------------------------------------
    def _random_translation(self):
        step_size = 0.35  # standard local Monte Carlo perturbation step (Angstroms)
        d = Vector3D(
            self.rng.uniform(-step_size, step_size),
            self.rng.uniform(-step_size, step_size),
            self.rng.uniform(-step_size, step_size),
        )
        self.pose.atoms = [_copy_atom(a) for a in self.pose.atoms]
        for a in self.pose.atoms:
            a.x += d.x
            a.y += d.y
            a.z += d.z

    def _random_rotation(self):
        axis = Vector3D(self.rng.uniform(-1, 1), self.rng.uniform(-1, 1),
                        self.rng.uniform(-1, 1)).normalize()
        angle = self.rng.uniform(0.05, math.pi / 2.0)
        quaternion = Quaternion.from_axis_angle(axis, angle)
        self.pose.quaternion = quaternion
        self.pose.atoms = [_copy_atom(a) for a in self.pose.atoms]
        for a in self.pose.atoms:
            x, y, z = self._apply_rotation(a.x, a.y, a.z)
            a.x, a.y, a.z = x, y, z

    def _apply_rotation(self, x, y, z):
        v = Vector3D(x - self.origin.x, y - self.origin.y, z - self.origin.z)
        v2 = self.pose.quaternion.rotate_vector(v)
        return (v2.x + self.origin.x, v2.y + self.origin.y, v2.z + self.origin.z)
        return Vector3D(v2.x + self.origin.x, v2.y + self.origin.y, v2.z + self.origin.z)

    # -- run ---------------------------------------------------------------
    def run(self):
        """Run the Monte Carlo docking simulation and return the final pose."""
        for _ in range(self.steps):
            prev_pose = self.pose.copy()
            prev_energy = self.current_energy
            self._random_translation()
            self._random_rotation()
            new_energy = self._energy()
            delta_e = new_energy - prev_energy
            self.current_energy = new_energy
            if self._metropolis(delta_e):
                pass  # keep the new conformation
            else:
                self.pose = prev_pose
                self.current_energy = prev_energy
            # annealing temperature decay: T_new = T * cooling_rate
            self.T = self.T * self.cooling_rate
            self.steps_count += 1
        return self.pose

    # -- binding affinity ---------------------------------------------------
    def estimate_delta_g(self, initial_energy, final_energy):
        """Estimate binding free energy in kcal/mol (relative to the unbound
        state): Delta_G = E_final - E_initial. Negative means favourable."""
        return final_energy - initial_energy


# ===========================================================================
# PDB pose export
# ===========================================================================
def export_pose_pdb(atoms, output_path, header=None):
    """Write a ligand pose (Atom list with updated 3D coordinates) into a
    valid PDB ATOM-format file."""
    with open(output_path, "w", encoding="utf-8") as fh:
        if header:
            fh.write(header + "\n")
        serial = 1
        for a in atoms:
            fh.write(_format_atom_line(
                serial, a.name, a.altloc, a.resname, a.chain, a.resseq,
                a.icode, a.x, a.y, a.z, a.occupancy, a.bfactor, a.element) + "\n")
            serial += 1
    return output_path


# ===========================================================================
# Synthetic receptor / ligand builders (used by the demo and the test harness)
# ===========================================================================
# Binding-cavity residues placed at the corners of a square cavity,
# centred around (5, 5, 5) Angstroms.
_RECEPTOR_RESIDUES = [
    ("ALA", 1, (0.0, 0.0, 0.0)),
    ("GLY", 10, (10.0, 0.0, 0.0)),
    ("SER", 20, (0.0, 10.0, 0.0)),
    ("LYS", 30, (0.0, 0.0, 10.0)),
]

# Atoms per residue (name, position offset from the residue centre).
_RESIDUE_ATOMS = [
    ("N", (-1.2, 0.3, 0.2)),
    ("CA", (0.0, 0.0, 0.0)),
    ("C", (1.2, -0.4, 0.1)),
    ("O", (1.5, -0.8, -0.3)),
    ("CB", (0.4, 0.8, 0.6)),
]

# Small drug molecule: 5 atoms (N, CA, C, O, H) with N +1 and O -1 charges.
_LIGAND_ATOMS = [
    ("N", 0.0, 0.0, 0.0, +1.0),
    ("CA", 1.0, 0.0, 0.0, 0.0),
    ("C", 2.0, 0.0, 0.0, 0.0),
    ("O", 3.0, 0.0, 0.0, -1.0),
    ("H", 3.5, 0.3, 0.2, 0.0),
]


def _element_of(atom_name):
    """Derive an element symbol from an atom name."""
    if atom_name.startswith("HG"):
        return "HG"
    if atom_name.startswith("H"):
        return "H"
    core = re.sub(r"\d", "", atom_name)
    if core in ELEMENT_MASSES:
        return core
    return "C"


def build_synthetic_receptor_pdb():
    """Return PDB text for a synthetic 4-residue receptor with a binding
    cavity (residues 1, 10, 20, 30 forming a square cavity)."""
    lines = []
    serial = 1
    for resname, resseq, center in _RECEPTOR_RESIDUES:
        for atom_name, offset in _RESIDUE_ATOMS:
            x = center[0] + offset[0]
            y = center[1] + offset[1]
            z = center[2] + offset[2]
            lines.append(_format_atom_line(
                serial, atom_name, ".", resname, "A", resseq, "", x, y, z,
                1.0, 0.0, _element_of(atom_name)))
            serial += 1
    return "\n".join(lines) + "\n"


def build_synthetic_receptor():
    """Build a Receptor object from the synthetic 4-residue binding cavity."""
    atoms = []
    residue_seqs = []
    serial = 1
    for resname, resseq, center in _RECEPTOR_RESIDUES:
        for atom_name, offset in _RESIDUE_ATOMS:
            atoms.append(Atom(
                serial=serial, name=atom_name, altloc=".", resname=resname,
                chain="A", resseq=resseq, icode="",
                x=center[0] + offset[0], y=center[1] + offset[1],
                z=center[2] + offset[2], occupancy=1.0, bfactor=0.0,
                element=_element_of(atom_name), mass=atom_mass(_element_of(atom_name))))
            serial += 1
        residue_seqs.append(resseq)
    pocket = compute_pocket_centroid(atoms, residue_seqs)
    return Receptor(atoms, pocket_centroid=pocket, residue_seqs=residue_seqs)


def build_synthetic_ligand():
    """Build a small 5-atom ligand with N(+1) / O(-1) charges."""
    atoms = []
    serial = 1
    for name, ox, oy, oz, q in _LIGAND_ATOMS:
        atoms.append(Atom(
            serial=serial, name=name, altloc=".", resname="LIG", chain=" ",
            resseq=1, icode="", x=60.0 + ox, y=60.0 + oy, z=60.0 + oz,
            occupancy=1.0, bfactor=0.0, element=_element_of(name),
            mass=atom_mass(_element_of(name)), q=q))
        serial += 1
    return Ligand(atoms, sigma=1.0, epsilon=1.0, q1=+1.0, q2=-1.0)


# ===========================================================================
# CLI
# ===========================================================================
USAGE = """SparkDock — 3D Molecular Dynamics & Ligand-Protein Docking Simulator

Options:
  --demo              Run the built-in demo (synthetic receptor + ligand,
                     500 Monte Carlo steps, energy minimization, pose export)
  --pdb IN.pdb       Receptor PDB file (default: synthetic receptor)
  --ligand IN.pdb    Ligand PDB file (default: synthetic 5-atom ligand)
  --steps N          Monte Carlo steps (default: 500)
  --t T              Initial annealing temperature in K (default: 300)
  --rate R           Annealing cooling rate, T_new = T * rate (default: 0.999)
  --out OUT.pdb      Output pose PDB path (default: spark_dock_pose.pdb)
  --help             Show this help
"""


def _parse_args(argv):
    args = {
        "demo": False, "pdb": None, "ligand": None,
        "steps": 500, "T": 300.0, "rate": 0.999, "out": None,
    }
    i = 0
    while i < len(argv):
        flag = argv[i]
        if flag == "--demo":
            args["demo"] = True
            i += 1
        elif flag == "--pdb":
            args["pdb"] = argv[i + 1]
            i += 2
        elif flag == "--ligand":
            args["ligand"] = argv[i + 1]
            i += 2
        elif flag == "--steps":
            args["steps"] = int(argv[i + 1])
            i += 2
        elif flag == "--t":
            args["T"] = float(argv[i + 1])
            i += 2
        elif flag == "--rate":
            args["rate"] = float(argv[i + 1])
            i += 2
        elif flag == "--out":
            args["out"] = argv[i + 1]
            i += 2
        elif flag == "--help":
            print(USAGE)
            sys.exit(0)
        else:
            raise SystemExit("Unknown argument: %s" % flag)
    return args


def _load_pdb(path):
    with open(path, "r", encoding="utf-8") as fh:
        return parse_pdb_text(fh.read())


def run_docking(receptor_atoms, ligand_atoms, steps, T, rate, out_path):
    """Run a docking simulation and export the lowest-energy pose PDB."""
    receptor = Receptor(receptor_atoms, residue_seqs=None)
    ligand = Ligand(ligand_atoms, sigma=1.0, epsilon=0.5)
    config = DockingConfig(steps=steps, T_init=T, cooling_rate=rate, seed=42)
    sim = DockSimulator(receptor, ligand, config)
    pose = sim.run()
    final_energy = sim.current_energy
    delta_g = sim.estimate_delta_g(sim.initial_energy, final_energy)
    export_pose_pdb(pose.atoms, out_path)
    return sim, final_energy, delta_g, out_path


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    args = _parse_args(argv)
    if args["demo"]:
        return _run_demo()
    if args["pdb"] is None and args["ligand"] is None:
        print("Nothing to do: provide --pdb and/or --ligand, or run --demo.")
        print(USAGE)
        return 0
    if args["pdb"] is not None:
        receptor_atoms = _load_pdb(args["pdb"])
    else:
        receptor_atoms = build_synthetic_receptor().atoms
    if args["ligand"] is not None:
        ligand_atoms = _load_pdb(args["ligand"])
    else:
        ligand_atoms = build_synthetic_ligand().atoms
    out_path = args["out"] or "spark_dock_pose.pdb"
    sim, final_energy, delta_g, out_path = run_docking(
        receptor_atoms, ligand_atoms, args["steps"], args["T"], args["rate"], out_path)
    print("=" * 60)
    print("SparkDock docking complete")
    print("  receptor atoms   : %d" % len(receptor_atoms))
    print("  ligand atoms    : %d" % len(ligand_atoms))
    print("  MC steps        : %d" % sim.steps_count)
    print("  initial energy  : %.6f kcal/mol" % sim.initial_energy)
    print("  final energy    : %.6f kcal/mol" % final_energy)
    print("  Delta G (kcal/mol): %.6f" % delta_g)
    print("  pose written to : %s" % out_path)
    print("=" * 60)
    return 0


def _run_demo():
    receptor = build_synthetic_receptor()
    ligand = build_synthetic_ligand()
    config = DockingConfig(steps=500, T_init=300.0, cooling_rate=0.999, seed=42)
    sim = DockSimulator(receptor, ligand, config)
    pose = sim.run()
    final_energy = sim.current_energy
    delta_g = sim.estimate_delta_g(sim.initial_energy, final_energy)
    out_path = "spark_dock_pose.pdb"
    export_pose_pdb(pose.atoms, out_path)
    print("=" * 60)
    print("SparkDock demo complete")
    print("  receptor atoms   : %d" % len(receptor.atoms))
    print("  ligand atoms    : %d" % len(ligand.atoms))
    print("  MC steps        : %d" % sim.steps_count)
    print("  initial energy  : %.6f kcal/mol" % sim.initial_energy)
    print("  final energy    : %.6f kcal/mol" % final_energy)
    print("  Delta G (kcal/mol): %.6f" % delta_g)
    print("  pose written to : %s" % out_path)
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
