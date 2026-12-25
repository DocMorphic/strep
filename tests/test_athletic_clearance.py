"""Small two-arm fixture with skinned finger and torso points."""

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from scipy import sparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from athletic_clearance import fit_hands


def _fixture():
    phase = np.arange(31) / 50
    stride = np.arange(len(phase)) / 38.4
    nodes = [{} for _ in range(11)]
    mapping = {'Hips': 0}
    reference = np.tile(np.eye(4), (len(nodes), 1, 1))
    delta = {}
    for side, sign, chain in [('Left', 1, [5, 6, 8, 1]), ('Right', -1, [4, 7, 9, 2])]:
        xyz = [[0.2, 1.0, 0.0], [0.16, 0.83, -0.11], [0.18, 0.6, 0.1]]
        for role, pos, parent, child in zip(('Arm', 'ForeArm', 'Hand'), xyz, chain, chain[1:]):
            reference[parent, :3, 3] = np.asarray(pos) * [sign, 1, 1]
            nodes[parent]['children'] = [child]
            mapping[side + role] = parent
            delta[side + role] = np.tile(np.eye(3), (len(phase), 1, 1))
        reference[chain[-1], :3, 3] = [sign * 0.18, 0.57, 0.1]
    reference[3, :3, 3] = [0.21, 0.57, 0.1]
    reference[10, :3, 3] = [-0.21, 0.57, 0.1]
    rig = SimpleNamespace(document={'nodes': nodes}, reference=reference)
    # Each vertex here follows one joint's origin. Only the fingertips cross.
    skin = sparse.eye(4 * len(nodes), format='csr')[4 * np.array([1, 2, 3, 10]) + 3]
    world = np.tile(reference, (len(phase), 1, 1, 1))
    return rig, mapping, SimpleNamespace(skin=skin), world, delta, phase, stride


def test_fingers_clear_the_torso_without_changing_the_palm_plant():
    rig, mapping, mesh, world, delta, phase, stride = _fixture()
    fit_hands(rig, mapping, mesh, world, delta, phase, stride)
    for side, sign in [('Left', 1), ('Right', -1)]:
        arm, forearm, hand = [side + j for j in ('Arm', 'ForeArm', 'Hand')]
        shoulder, elbow, wrist = [rig.reference[mapping[j], :3, 3] for j in (arm, forearm, hand)]
        moved = shoulder + delta[arm] @ (elbow - shoulder) + delta[forearm] @ (wrist - elbow)
        assert np.all(sign * moved[[0, -1], 0] > 0.21)
        assert np.max(abs(moved[:, 1] - wrist[1])) < 0.001
        planted = (phase >= 0.16) & (phase <= 0.44)
        np.testing.assert_allclose(moved[planted] - wrist, 0.0, atol=1e-10)
        np.testing.assert_array_equal(delta[hand], np.tile(np.eye(3), (len(phase), 1, 1)))


def test_no_change_when_fingers_pass_in_front_of_the_body():
    rig, mapping, mesh, world, delta, phase, stride = _fixture()
    world[:, [1, 2], 2, 3] += 0.15
    fit_hands(rig, mapping, mesh, world, delta, phase, stride)
    for rotation in delta.values():
        np.testing.assert_array_equal(rotation, np.tile(np.eye(3), (len(phase), 1, 1)))
