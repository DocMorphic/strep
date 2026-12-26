import sys
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import strike_guard_probe as probe
from gltf_tools import append_accessor, write_glb


@pytest.mark.parametrize("sign", [1, -1])
def test_guard_uses_reference_and_skips_lowered_palms(sign):
    rest = Rotation.from_euler("xyz", [0.7, -1.2, 0.4]).as_matrix()
    up = Rotation.from_euler("z", sign * 90, degrees=True)
    inward = Rotation.from_euler("y", 180, degrees=True) * up
    exposed = Rotation.from_euler("y", -sign * 90, degrees=True) * up
    lowered = Rotation.from_euler("x", -90, degrees=True)
    frames = Rotation.concatenate([inward, inward, exposed, up, lowered]).as_matrix()
    assert probe.guard(rest, frames @ rest, sign) == {
        "raised": 4,
        "exposed_raised": 1,
        "inward_raised": 2,
    }


def test_pitch_ignores_lateral_displacement_and_rejects_undefined_angles():
    offsets = np.array([[8, 1, -1], [1, 2, 0], [1, 1, 1]])
    assert probe.pitch(offsets) == {"min": -45, "median": 0, "max": 45}
    with pytest.raises(ValueError, match="projection"):
        probe.pitch(np.array([[1, 0, 0]]))


def clip(tmp_path, left="hand_l", length=1):
    # A triangle with a synthetic skeleton and two distinct STEP clocks.
    nodes = [
        {"name": "pelvis", "translation": [1, 1, 1], "children": [1, 2, 3]},
        {"name": "Head", "translation": [0, 2, 2]},
        {"name": "upperarm_l", "translation": [1, 1, 0], "children": [4]},
        {"name": "upperarm_r", "translation": [-1, 1, 0], "children": [5]},
        {"name": left, "translation": [length, 0, 0]},
        {"name": "hand_r", "translation": [-1, 0, 0]},
        {"mesh": 0, "skin": 0},
    ]
    doc = {
        "asset": {"version": "2.0"},
        "nodes": nodes,
        "skins": [{"joints": list(range(6))}],
        "scenes": [{"nodes": [0, 6]}],
        "bufferViews": [],
        "accessors": [],
    }
    data = bytearray()

    def add(values, kind):
        return append_accessor(doc, data, values, kind)

    attr = {
        "POSITION": add(np.eye(3), "VEC3"),
        "WEIGHTS_0": add([[1, 0, 0, 0]] * 3, "VEC4"),
        "JOINTS_0": add(np.zeros((3, 4)), "VEC4"),
    }
    # Read the zero-filled bytes as unsigned short joint indices.
    doc["accessors"][attr["JOINTS_0"]]["componentType"] = 5123
    doc["meshes"] = [{"primitives": [{"attributes": attr}]}]
    samplers, channels = [], []
    for i, t, sign in ((4, 0.8, 1), (5, 0.4, -1)):
        rotation = Rotation.from_euler("z", [0, sign * 90, 0], degrees=True)
        channels.append(
            {"sampler": len(samplers), "target": {"node": i, "path": "rotation"}}
        )
        samplers.append(
            {
                "input": add([0, t, 1], "SCALAR"),
                "output": add(rotation.as_quat(), "VEC4"),
                "interpolation": "STEP",
            }
        )
    doc["animations"] = [
        {"channels": channels[:1], "samplers": samplers[:1]},
        {"channels": channels, "samplers": samplers},
    ]
    path = tmp_path / "actor.glb"
    write_glb(path, doc, data)
    return path


def test_last_animation_uses_union_of_exact_key_times(tmp_path):
    result = probe.probe(clip(tmp_path))
    assert result["animation_index"] == 1
    assert result["keys"] == 4
    assert result["left"]["raised"] == 1
    assert result["right"]["raised"] == 2
    assert result["head_pitch_deg"]["median"] == 45
    assert result["shoulder_pitch_deg"]["median"] == 0


@pytest.mark.parametrize("name", ["other", "Head"])
def test_rejects_missing_or_ambiguous_hands(tmp_path, name):
    with pytest.raises(ValueError, match="joint"):
        probe.probe(clip(tmp_path, left=name))


def test_rejects_reversed_reference(tmp_path):
    with pytest.raises(ValueError, match="T-pose"):
        probe.probe(clip(tmp_path, length=-1))
