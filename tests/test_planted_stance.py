"""Small skinned squat fixtures, including a heel influenced by the shin."""

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from scipy import sparse
from scipy.spatial.transform import Rotation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from planted_stance import fit_stance
from prompt_mesh_floor import MARGIN


def _fixture(fps, shin_weight, arms=False):
    mapping, nodes, xyz, vertices = {}, [], [], []

    def node(role, pos, parent=None):
        mapping[role] = len(nodes)
        xyz.append(np.asarray(pos))
        nodes.append({'children': []})
        if parent is not None:
            nodes[mapping[parent]]['children'].append(mapping[role])

    node('Hips', [0, 0.965, 0])
    for side, sign in [('Left', 1), ('Right', -1)]:
        x = sign * 0.11
        node(side + 'Leg', [x, 0.97, 0], 'Hips')
        node(side + 'Shin', [x, 0.54, 0], side + 'Leg')
        node(side + 'Foot', [x, 0.09, -0.05], side + 'Shin')
        node(side + 'ToeBase', [x, 0.02, 0.07], side + 'Foot')
        vertices.extend(
            [
                ([x, 0.006, -0.08], {side + 'Foot': 1 - shin_weight, side + 'Shin': shin_weight}),
                ([x, 0, 0.10], {side + 'ToeBase': 1}),
            ]
        )
        if arms:
            node(side + 'Arm', [0.18 * sign, 1.46, 0], 'Hips')
            node(side + 'ForeArm', [0.18 * sign, 1.17, 0], side + 'Arm')
            node(side + 'Hand', [0.18 * sign, 0.89, 0], side + 'ForeArm')
            vertices.extend(
                [
                    ([0.18 * sign, 0.89, 0], {side + 'Hand': 1}),
                    ([0.22 * sign, 0.89, 0], {'Hips': 1}),
                ]
            )
    ref = np.tile(np.eye(4), (len(nodes), 1, 1))
    ref[:, :3, 3] = xyz
    skin = np.zeros((len(vertices), 4 * len(nodes)))
    for row, (position, weights) in enumerate(vertices):
        for role, weight in weights.items():
            n = mapping[role]
            skin[row, 4 * n : 4 * n + 4] = weight * np.r_[position - xyz[n], 1]
    rig = SimpleNamespace(document={'nodes': nodes}, reference=ref)
    world = np.tile(ref, (2 * fps + 1, 1, 1, 1))
    depth = np.sin(np.linspace(0, np.pi, len(world))) ** 2
    world[:, :, 1, 3] -= 0.50 * depth[:, None]
    world[:, :, 2, 3] -= 0.14 * depth[:, None]
    return rig, mapping, SimpleNamespace(skin=sparse.csr_matrix(skin)), world


@pytest.mark.parametrize('fps,shin_weight', [(20, 0.0), (60, 0.30)])
def test_both_patches_stay_planted_without_changing_squat_depth(fps, shin_weight):
    rig, mapping, mesh, world = _fixture(fps, shin_weight)
    previous = world.copy()
    delta, hips = fit_stance(rig, mapping, mesh, world, fps)
    np.testing.assert_array_equal(world, previous)
    np.testing.assert_allclose(
        np.diff(hips[:, 1]), np.diff(world[:, mapping['Hips'], 1, 3]), atol=1e-12
    )
    # Independent FK through both legs. Every link retains its bind length.
    ref = rig.reference[:, :3, 3]
    pose = world.copy()
    pose[:, mapping['Hips'], :3, 3] = hips
    for side, sign in [('Left', 1), ('Right', -1)]:
        parent, turn = mapping['Hips'], np.eye(3)
        for part in ('Leg', 'Shin', 'Foot', 'ToeBase'):
            role = side + part
            n = mapping[role]
            pose[:, n, :3, 3] = pose[:, parent, :3, 3] + turn @ (ref[n] - ref[parent])
            turn = delta[role]
            pose[:, n, :3, :3] = turn
            np.testing.assert_allclose(np.linalg.det(turn), 1, atol=1e-10)
            parent = n
        knee, ankle = [pose[fps, mapping[side + j], :3, 3] for j in ('Shin', 'Foot')]
        assert knee[2] > ankle[2] + 0.15
        assert sign * (knee[0] - ankle[0]) > 0
    points = np.stack(
        [(mesh.skin @ pose[:, :, axis, :].reshape(len(world), -1).T).T for axis in range(3)],
        axis=-1,
    )
    assert MARGIN <= points[:, :, 1].min() <= points[:, :, 1].max() < MARGIN + 0.001
    assert np.ptp(points[:, 1::2], axis=0).max() < 1e-5
    if not shin_weight:
        assert np.ptp(points, axis=0).max() < 1e-5


def test_swing_only_a_clipping_arm_and_preserve_local_elbow_and_wrist():
    rig, mapping, mesh, world = _fixture(20, 0, arms=True)
    clear = Rotation.from_euler('x', 30, degrees=True).as_matrix()
    turns = {
        s + j: np.tile(clear if s == 'Right' else np.eye(3), (len(world), 1, 1))
        for s in ('Left', 'Right')
        for j in ('Arm', 'ForeArm', 'Hand')
    }
    delta, _ = fit_stance(rig, mapping, mesh, world, 20, turns=turns)
    for name in ('Arm', 'ForeArm', 'Hand'):
        np.testing.assert_array_equal(delta['Right' + name], turns['Right' + name])
        np.testing.assert_array_equal(delta['Left' + name], delta['LeftArm'])
    left = delta['LeftArm'] @ [0, -0.57, 0]
    assert (0.18 + left[:, 0]).min() > 0.22
    np.testing.assert_array_equal(turns['LeftArm'][0], np.eye(3))
