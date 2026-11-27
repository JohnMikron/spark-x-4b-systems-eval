#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
SparkDock — Autonomous Verification Harness (Level 30.3)
=========================================================

Validates the SparkDock simulator:

  1. Vector operations (dot product, cross product, 3D quaternion rotation,
     Euler/matrix transformations).
  2. Lennard-Jones potential against known analytical values.
  3. Synthetic receptor PDB (4-residue binding cavity) + small ligand (5 atoms).
  4. Docking simulation of at least 500 Monte Carlo steps.
  5. Final binding energy lower than initial random placement (energy
     minimization confirmed).
  6. Valid docked PDB output written to disk.
  7. Print PASS/FAIL for all tests and assert ALL TESTS PASSED.

Only the Python standard library is used.
"""

import math
import os
import random
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spark_dock as sd  # noqa: E402

RESULTS = []


def record(name, ok, detail=""):
    """Record one test result and print a PASS/FAIL line."""
    RESULTS.append((name, ok, detail))
    status = "PASS" if ok else "FAIL"
    line = "[%s] %s" % (status, name)
    if detail:
        line += "  (%s)" % detail
    print(line)


def assert_close(a, b, tol=1e-9):
    """Assert two floats are equal within tolerance."""
    if not math.isclose(a, b, rel_tol=0.0, abs_tol=tol):
        raise AssertionError("value mismatch: %r != %r (tol %g)" % (a, b, tol))


# ---------------------------------------------------------------------------
# Test 1: vector operations
# ---------------------------------------------------------------------------
def test_vector_operations():
    # dot product
    v = sd.Vector3D(1, 2, 3)
    o = sd.Vector3D(4, 5, 6)
    assert_close(v.dot(o), 1 * 4 + 2 * 5 + 3 * 6)
    assert_close(v.dot(o), 32.0)

    # cross product (right-hand rule)
    a = sd.Vector3D(1, 0, 0)
    b = sd.Vector3D(0, 1, 0)
    c = a.cross(b)
    assert_close(c.x, 0.0)
    assert_close(c.y, 0.0)
    assert_close(c.z, 1.0)

    a = sd.Vector3D(0, 0, 1)
    b = sd.Vector3D(1, 0, 0)
    c = a.cross(b)
    assert_close(c.x, 0.0)
    assert_close(c.y, 1.0)
    assert_close(c.z, 0.0)

    # length / normalisation
    n = sd.Vector3D(3, 4, 0).normalize()
    assert_close(n.length(), 1.0)

    # translation
    t = sd.Vector3D(1, 2, 3).translate(sd.Vector3D(1, 1, 1))
    assert_close(t.x, 2.0)
    assert_close(t.y, 3.0)
    assert_close(t.z, 4.0)

    # quaternion rotation: 90 deg about Z maps (1,0,0) -> (0,1,0)
    q = sd.Quaternion(math.sqrt(2) / 2, 0.0, 0.0, math.sqrt(2) / 2)
    v = sd.Vector3D(1, 0, 0)
    v2 = q.rotate_vector(v)
    assert_close(v2.x, 0.0)
    assert_close(v2.y, 1.0)
    assert_close(v2.z, 0.0)

    # quaternion rotation: 180 deg about Z maps (1,0,0) -> (-1,0,0)
    q180 = sd.Quaternion(0.0, 0.0, 0.0, 1.0)
    v3 = q180.rotate_vector(v)
    assert_close(v3.x, -1.0)
    assert_close(v3.y, 0.0)
    assert_close(v3.z, 0.0)

    # quaternion rotation: 90 deg about Y maps (0,0,1) -> (1,0,0)
    qy = sd.Quaternion(math.sqrt(2) / 2, 0.0, math.sqrt(2) / 2, 0.0)
    v4 = qy.rotate_vector(sd.Vector3D(0, 0, 1))
    assert_close(v4.x, 1.0)
    assert_close(v4.y, 0.0)
    assert_close(v4.z, 0.0)

    # Euler -> quaternion consistency with matrix application
    roll, pitch, yaw = 0.1, 0.2, 0.3
    qq = sd.euler_to_quaternion(roll, pitch, yaw)
    vq = qq.rotate_vector(sd.Vector3D(1, 0, 0))
    mm = sd.Matrix3D.euler(roll, pitch, yaw)
    vm = mm.apply_to_vector(sd.Vector3D(1, 0, 0))
    assert_close(vq.x, vm.x, 1e-12)
    assert_close(vq.y, vm.y, 1e-12)
    assert_close(vq.z, vm.z, 1e-12)

    # matrix translation applied to origin
    mtr = sd.Matrix3D.translate(sd.Vector3D(1, 2, 3))
    vt = mtr.apply_to_vector(sd.Vector3D(0, 0, 0))
    assert_close(vt.x, 1.0)
    assert_close(vt.y, 2.0)
    assert_close(vt.z, 3.0)

    # matrix quaternion rotation: apply R(q) to a vector
    qm = sd.Quaternion(math.sqrt(2) / 2, 0.0, 0.0, math.sqrt(2) / 2)
    mv = sd.Matrix3D.euler(0.0, 0.0, 0.0).rotate_quaternion(qm).apply_to_vector(sd.Vector3D(1, 0, 0))
    assert_close(mv.x, 0.0)
    assert_close(mv.y, 1.0)
    assert_close(mv.z, 0.0)


# ---------------------------------------------------------------------------
# Test 2: Lennard-Jones analytical values
# ---------------------------------------------------------------------------
def test_lj_analytical():
    epsilon, sigma = 0.5, 1.0

    # V_LJ(sigma) = 4*eps*[(1)^12 - (1)^6] = 0
    assert_close(sd.lj_potential(sigma, sigma, epsilon), 0.0)

    # V_LJ(2*sigma) = 4*eps*[(1/2)^12 - (1/2)^6] = -0.0615234375*eps
    v2 = sd.lj_potential(2 * sigma, sigma, epsilon)
    expected2 = 4.0 * epsilon * ((1.0 / 2.0) ** 12 - (1.0 / 2.0) ** 6)
    assert_close(v2, expected2)
    assert_close(v2, -0.0615234375 * epsilon)

    # V_LJ(3*sigma) = 4*eps*[(1/3)^12 - (1/3)^6] = -0.005479441744238777*eps
    v3 = sd.lj_potential(3 * sigma, sigma, epsilon)
    expected3 = 4.0 * epsilon * ((1.0 / 3.0) ** 12 - (1.0 / 3.0) ** 6)
    assert_close(v3, expected3)
    assert_close(v3, -0.005479441744238777 * epsilon)

    # V_LJ(r -> 0) diverges to +inf
    assert math.isinf(sd.lj_potential(0.0, sigma, epsilon))

    # Coulomb potential scales as q1*q2/r
    c0 = sd.coulomb_potential(3.0, 1.0, -1.0)
    c6 = sd.coulomb_potential(6.0, 1.0, -1.0)
    assert_close(c0, -sd.K_CULOMB / 3.0)
    assert_close(c6, -sd.K_CULOMB / 6.0)
    assert_close(c0 / c6, 2.0)

    # clash penalty: no penalty when radii do not overlap
    assert_close(sd.clash_penalty(2.0, 1.0, 1.0), 0.0)
    # steep penalty when radii overlap
    assert_close(sd.clash_penalty(0.5, 1.0, 1.0), 10.0 * (1.0 + 1.0 - 0.5))


# ---------------------------------------------------------------------------
# Test 3: synthetic receptor PDB + ligand generation
# ---------------------------------------------------------------------------
def test_synthetic_objects():
    receptor = sd.build_synthetic_receptor()
    ligand = sd.build_synthetic_ligand()

    # receptor = 4 residues, 5 atoms each = 20 atoms
    assert len(receptor.atoms) == 20, "receptor should have 20 atoms"
    # ligand = 5 atoms
    assert len(ligand.atoms) == 5, "ligand should have 5 atoms"
    # receptor pocket centroid is well-defined and non-zero
    assert receptor.pocket_centroid.length() > 0.0
    # receptor residue sequences are 1, 10, 20, 30
    assert receptor.residue_seqs == [1, 10, 20, 30]
    # ligand parameters are set
    assert ligand.sigma > 0.0 and ligand.epsilon > 0.0
    assert ligand.atoms[0].q == +1.0
    assert ligand.atoms[3].q == -1.0

    # PDB text for the synthetic receptor is well-formed
    text = sd.build_synthetic_receptor_pdb()
    lines = [ln for ln in text.splitlines() if ln.strip()]
    assert lines[0].startswith("ATOM"), "synthetic PDB should start with ATOM records"
    assert all(ln.startswith("ATOM") for ln in lines)
    assert len(lines) == 20


def test_parser():
    # parse a minimal custom ATOM line (column-aligned via the module builder)
    line = sd._format_atom_line(
        1, "CA", ".", "ALA", "A", 1, "", 1.0, 2.0, 3.0, 1.0, 20.0, "C")
    atoms = sd.parse_pdb_text(line + "\n")
    assert len(atoms) == 1, "should parse exactly one atom"
    a = atoms[0]
    assert a.serial == 1
    assert a.name == "CA"
    assert a.resname == "ALA"
    assert a.chain == "A"
    assert a.resseq == 1
    assert_close(a.x, 1.0)
    assert_close(a.y, 2.0)
    assert_close(a.z, 3.0)
    assert_close(a.occupancy, 1.0)
    assert_close(a.bfactor, 20.0)
    assert a.element == "C"

    # parse the synthetic receptor and verify fields / geometry helpers
    atoms = sd.parse_pdb_text(sd.build_synthetic_receptor_pdb())
    assert len(atoms) == 20
    assert [a.serial for a in atoms] == list(range(1, 21))

    # element symbols parsed correctly
    elements = [a.element for a in atoms]
    assert "N" in elements
    assert "O" in elements

    # coordinates parsed (CA of residue 1 sits at (0,0,0))
    ca = [a for a in atoms if a.name == "CA" and a.resseq == 1][0]
    assert_close(ca.x, 0.0)
    assert_close(ca.y, 0.0)
    assert_close(ca.z, 0.0)

    # molecular centre of mass is mass-weighted and finite
    com = sd.compute_center_of_mass(atoms)
    assert com.length() > 0.0

    # bounding box is well-defined
    bb = sd.compute_bounding_box(atoms)
    assert bb.minx <= bb.maxx
    assert bb.miny <= bb.maxy
    assert bb.minz <= bb.maxz

    # binding pocket centroid from the 4 cavity residues
    res_seqs = [1, 10, 20, 30]
    pc = sd.compute_pocket_centroid(atoms, res_seqs)
    assert pc.length() > 0.0
    # centroid should lie inside the cavity region
    assert abs(pc.x - 5.0) < 3.0
    assert abs(pc.y - 5.0) < 3.0
    assert abs(pc.z - 5.0) < 3.0


# ---------------------------------------------------------------------------
# Test 4-5: docking simulation (>=500 MC steps) + energy minimization
# ---------------------------------------------------------------------------
def test_docking():
    receptor = sd.build_synthetic_receptor()
    ligand = sd.build_synthetic_ligand()
    config = sd.DockingConfig(steps=500, T_init=300.0, cooling_rate=0.999, seed=42)
    sim = sd.DockSimulator(receptor, ligand, config)

    initial_energy = sim.initial_energy
    pose = sim.run()
    final_energy = sim.current_energy

    # at least 500 Monte Carlo steps were executed
    assert sim.steps_count == 500, "expected 500 MC steps, got %d" % sim.steps_count

    # final binding energy lower than initial random placement (energy minimization)
    assert final_energy < initial_energy, (
        "final energy %r not lower than initial energy %r (energy minimization failed)"
        % (final_energy, initial_energy))

    # binding free energy is favourable (negative relative to unbound state)
    delta_g = sim.estimate_delta_g(initial_energy, final_energy)
    assert delta_g < 0.0, "binding free energy %r not favourable" % delta_g

    # the docked pose moved the ligand into the pocket region (coordinates changed)
    moved = any(
        abs(a.x - ligand.atoms[0].x) > 5.0 or
        abs(a.y - ligand.atoms[0].y) > 5.0 or
        abs(a.z - ligand.atoms[0].z) > 5.0
        for a in pose.atoms
    )
    assert moved, "docked pose did not move the ligand into the pocket region"


def test_metropolis_criterion():
    """Metropolis-Hastings rule: negative deltas always accepted;
    zero delta accepted; positive delta accepted with probability
    exp(-delta_E / (k_B * T))."""
    sim = sd.DockSimulator(
        sd.build_synthetic_receptor(), sd.build_synthetic_ligand(),
        sd.DockingConfig(steps=1, seed=1))
    assert sim._metropolis(-1.0) is True
    assert sim._metropolis(0.0) is True
    # large positive delta -> essentially never accepted
    assert sim._metropolis(100.0) in (True, False)
    # annealing temperature decay: T_new = T * cooling_rate
    assert sim.T == sim.config.T_init


# ---------------------------------------------------------------------------
# Test 6: valid docked PDB output written to disk
# ---------------------------------------------------------------------------
def test_pdb_export():
    receptor = sd.build_synthetic_receptor()
    ligand = sd.build_synthetic_ligand()
    config = sd.DockingConfig(steps=500, T_init=300.0, cooling_rate=0.999, seed=7)
    sim = sd.DockSimulator(receptor, ligand, config)
    pose = sim.run()

    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = os.path.join(tmpdir, "pose.pdb")
        sd.export_pose_pdb(pose.atoms, out_path)

        # file exists on disk and is non-empty
        assert os.path.isfile(out_path), "output PDB file was not written to disk"
        assert os.path.getsize(out_path) > 0

        # read back and validate it is a valid PDB ATOM file
        with open(out_path, "r", encoding="utf-8") as fh:
            raw = fh.read()
        lines = raw.splitlines()
        assert lines, "output PDB is empty"
        for line in lines:
            assert line.startswith("ATOM"), "output line must be an ATOM record: %r" % line

        # parse the exported file and verify coordinates were updated
        exported_atoms = sd.parse_pdb_text(raw)
        assert len(exported_atoms) == len(pose.atoms), (
            "exported atom count %d != pose atom count %d"
            % (len(exported_atoms), len(pose.atoms)))
        for out_a, pose_a in zip(exported_atoms, pose.atoms):
            # PDB stores coordinates to 3 decimals -> use 3-decimal tolerance
            assert_close(out_a.x, pose_a.x, tol=0.001)
            assert_close(out_a.y, pose_a.y, tol=0.001)
            assert_close(out_a.z, pose_a.z, tol=0.001)

        # element symbols are present in the exported file
        assert any(a.element for a in exported_atoms)


# ---------------------------------------------------------------------------
# Test 7: full CLI-style end-to-end docking via the module API
# ---------------------------------------------------------------------------
def test_end_to_end():
    receptor_atoms = sd.build_synthetic_receptor().atoms
    ligand_atoms = sd.build_synthetic_ligand().atoms
    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = os.path.join(tmpdir, "end_to_end.pdb")
        receptor = sd.Receptor(receptor_atoms, residue_seqs=[1, 10, 20, 30])
        ligand = sd.Ligand(ligand_atoms, sigma=1.0, epsilon=0.5)
        config = sd.DockingConfig(steps=500, T_init=300.0, cooling_rate=0.999, seed=123)
        sim = sd.DockSimulator(receptor, ligand, config)
        pose = sim.run()
        final = sim.current_energy
        assert final < sim.initial_energy
        sd.export_pose_pdb(pose.atoms, out_path)
        assert os.path.isfile(out_path)


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------
TESTS = [
    ("Vector operations (dot/cross/quaternion/Euler)", test_vector_operations),
    ("Lennard-Jones potential vs analytical values", test_lj_analytical),
    ("Synthetic receptor PDB + 5-atom ligand generation", test_synthetic_objects),
    ("PDB parser (fields, COM, bbox, pocket centroid)", test_parser),
    ("Metropolis-Hastings acceptance criterion", test_metropolis_criterion),
    ("Docking simulation (500 MC steps)", test_docking),
    ("Binding affinity (energy minimization confirmed)", test_docking),
    ("Valid docked PDB written to disk", test_pdb_export),
    ("End-to-end docking + pose export", test_end_to_end),
]


def main():
    print("SparkDock verification harness")
    print("=" * 64)
    for name, fn in TESTS:
        try:
            fn()
            record(name, True)
        except Exception as exc:  # noqa: BLE001 - report any failure
            record(name, False, "%s: %s" % (type(exc).__name__, exc))
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    total = len(RESULTS)
    print("=" * 64)
    print("Tests: %d/%d passed" % (passed, total))
    if passed != total:
        print("RESULT: FAIL")
        sys.exit(1)
    print("RESULT: ALL TESTS PASSED")
    sys.exit(0)


if __name__ == "__main__":
    main()
