"""Refine a SprongMotion prompt on a gray mannequin with pose and foot constraints."""

import re
from pathlib import Path

import numpy as np
from athletic_motion import FPS, local_tracks, smooth
from kimodo_refinement import _blend_rotation, generate_from_poses
from prompt_mesh_floor import HZ, MARGIN, _blend, _rotations, _worlds
from prompt_rig_export import fit_draft, publish_motion
from retarget_rig import resolve_profile
from rig_asset import RigAsset
from scipy import sparse
from scipy.interpolate import CubicSpline
from scipy.ndimage import gaussian_filter1d, maximum_filter1d
from strep import sha256

BACKEND = 'sprong-kimodo-v1'


def _intent(motion):
    """Apply the task-specific corrections only to unambiguous single actions.

    Everything else, including compound prompts, still receives the general
    refinement. Do not extrapolate a gesture over another timed action.
    """
    text = motion['prompt'].lower()
    words = set(re.findall('[a-z]+', text))
    if words.intersection({'no', 'not', 'never', 'without', 'avoid', 'don', 'doesn'}):
        return None
    single = 'segments' not in motion
    if (
        single
        and 'punch' in words
        and words.intersection({'boxer', 'boxing', 'guard', 'jab'})
        and not words.intersection({'open', 'then', 'wave', 'grab', 'catch'})
    ):
        return ('boxing',)
    seconds = len(motion['root_positions']) / motion['fps']
    if seconds < 1.8:
        return None
    if 'crouch' in text:
        from crouch_motion import crouch_intent

        return crouch_intent(text, motion.get('segments', []))
    moving = re.search(
        r'\b(?:(?:walk|jump|turn|kick|roll|kneel)(?:s|ing)?|run(?:s|ning)?|'
        r'step(?:s|ping)?|sit(?:s|ting)?)\b',
        text,
    )
    if moving:
        return None
    if (
        single
        and words.intersection({'bows', 'bow', 'bowing'})
        and not words.intersection({'draw', 'shoot', 'violin', 'arrow', 'wave', 'squat', 'punch'})
    ):
        return ('bow',)
    if single and re.search(r'\b(?:waves?|waving)\b', text):
        other = re.search(
            r'\b(?:both|two|hands|arms|flags?|sword|then|while|seated|wand|water|'
            r'ocean|beach|crouch|squats?|fists?|punch|bows?)\b',
            text,
        )
        if other or {'left', 'right'} <= words:
            return None
        side = 'Left' if 'left' in words else 'Right' if 'right' in words else 'Auto'
        broad = bool(
            words.intersection(
                {
                    'big',
                    'broad',
                    'wide',
                    'energetic',
                    'energetically',
                    'enthusiastic',
                    'enthusiastically',
                    'excited',
                    'excitedly',
                    'lively',
                    'vigorously',
                }
            )
        )
        count = 2 if 'twice' in words else 1 if 'once' in words else None
        return ('wave', side, broad, count)
    squat = re.search(r'\bsquat(?:s|ting)?\b', text)
    if squat and re.search(r'\b(?:stands?|standing|rises?|gets? up)\b', text[squat.end() :]):
        other = re.search(
            r'\b(?:twice|again|starts?|starting|already|weights?|barbell|dumbbell|chair|'
            r'waves?|waving|punch|bows?|holds?|holding|pauses?|pausing|waits?|waiting)\b',
            text,
        )
        if not other and len(motion.get('segments', [])) <= 3:
            return ('squat',)
    return None


def _timeline(motion):
    if 'segments' in motion:
        return motion
    n = len(motion['root_positions'])
    return dict(
        motion,
        segments=[
            {
                'prompt': motion['prompt'],
                'start_frame': 0,
                'end_frame': n,
                'seconds': n / motion['fps'],
            }
        ],
    )


def _squat_draft(motion):
    """Request an upright lead-in only when a single squat began at the bottom."""
    from segmented_motion import generate

    ticks = len(motion['root_positions']) // 2
    lead = max(5, round(0.2 * ticks))
    down = (ticks - lead) // 2
    return generate(
        [
            {'prompt': text, 'seconds': steps / 10}
            for steps, text in [
                (lead, 'Stand still upright with arms at sides.'),
                (down, 'Bend both knees and squat down low.'),
                (ticks - lead - down, 'Stand back up straight.'),
            ]
        ],
        motion['seed'],
    )


def _keys(plan):
    """Half-second guides plus every requested join on the model's 30 Hz clock."""
    end = plan[-1]['end_frame'] // 2
    return sorted({0, end, *range(15, end, 15), *(s['start_frame'] // 2 for s in plan)})


def _turns(rig, mapping, world, learned):
    """Preserve the draft's planted lower body and limit changes near hand support."""
    idx = {name: i for i, name in enumerate(learned['names'])}
    frames = np.arange(len(world))
    deltas = {}
    for name, node in mapping.items():
        old = world[:, node, :3, :3] @ rig.reference[node, :3, :3].T
        deltas[name] = old
        if name == 'Hips' or name.endswith(('Leg', 'Shin', 'Foot', 'ToeBase')):
            continue
        model = learned['global_rot_mats'][:, idx[name]].astype(float)
        model = gaussian_filter1d(model, 0.65, axis=0, mode='nearest')
        predicted = CubicSpline(np.arange(len(model)) * 2, model)(frames)
        if name.endswith(('Arm', 'Hand')):
            side = 'Left' if name.startswith('Left') else 'Right'
            weight = 0.85 * smooth((world[:, mapping[side + 'Hand'], 1, 3] - 0.10) / 0.22)
            limit = 45 if name.endswith('Hand') else 32
        else:
            weight = 0.6 * smooth((world[:, mapping['Head'], 1, 3] - 0.30) / 0.36)
            limit = 18
        deltas[name] = _blend_rotation(old, predicted, weight, limit)
    return deltas


def _finish(rig, mapping, mesh, deltas, extra, positions):
    turns = {mapping[name]: value for name, value in deltas.items()}
    turns.update(extra)
    tr, rot = local_tracks(rig, turns, len(positions))
    hips = mapping['Hips']
    parent = rig.parents[hips]
    basis = rig.reference[parent] if parent >= 0 else np.eye(4)
    tr[hips] = (positions - basis[:3, 3]) @ np.linalg.inv(basis[:3, :3]).T
    # The upper-body changes can move a finger below either bracketing key.
    keys = np.arange(len(positions)) / FPS
    steps = HZ // FPS
    at = np.arange((len(keys) - 1) * steps + 1) / HZ
    dense = _worlds(rig, tr, _rotations(rot, keys, at), _blend(keys, at))
    _, extra_lift = mesh.measure(dense)
    deficit = maximum_filter1d(extra_lift, 2 * steps - 1)[::steps].clip(0)
    tr[hips] += deficit[:, None] * np.linalg.solve(basis[:3, :3], [0.0, 1.0, 0.0])
    expected = _worlds(rig, tr, rot, sparse.eye(len(keys), format='csr'))
    return expected, tr, rot


def export_refined_motion(character_path, profile, motion, output_glb):
    """Publish a 60 Hz clip with the original prompt, duration and rig."""
    if Path(output_glb).exists():
        raise FileExistsError(output_glb)
    if sha256(character_path) != profile.get('character_sha256'):
        raise ValueError('Saved mapping belongs to a different character')
    rig = RigAsset.load(character_path)
    mapping, offset = resolve_profile(rig, profile)
    intent = _intent(motion)
    draft = _timeline(motion)
    hips = mapping['Hips']

    def fit(source):
        _, tr, rot, mesh, *_ = fit_draft(rig, mapping, offset, profile, source)
        keys = np.arange(len(tr[hips])) / source['fps']
        at = np.arange((len(keys) - 1) * (FPS // source['fps']) + 1) / FPS
        return _worlds(rig, tr, _rotations(rot, keys, at), _blend(keys, at)), mesh

    world, mesh = fit(draft)
    if not np.allclose(mesh.response, 1.0) or rig.document['nodes'][hips].get('name') != 'pelvis':
        raise ValueError('Select a gray mannequin for prompt refinement.')
    if (
        intent == ('squat',)
        and 'segments' not in motion
        and len(motion['root_positions']) % 2 == 0
        and world[0, hips, 1, 3] < world[-1, hips, 1, 3] - 0.16
    ):
        draft = _squat_draft(motion)
        world, mesh = fit(draft)
    plan = [
        dict(s, start_frame=s['start_frame'] * 3, end_frame=s['end_frame'] * 3)
        for s in draft['segments']
    ]
    keys = _keys(plan)
    constrained = None
    if intent and intent[0] == 'crouch':
        import crouch_motion

        constrained = crouch_motion.guide(rig, mapping, mesh, world, intent[1], plan)
        if constrained is not None:
            world, controlled = constrained
    learned = generate_from_poses(rig, mapping, world[::2], keys)
    delta = _turns(rig, mapping, world, learned)
    pos = world[:, hips, :3, 3].copy()
    extra = {}
    treatment = 'Upper body refinement'
    stationary = np.linalg.norm(np.ptp(pos[:, [0, 2]], axis=0)) < 0.36
    if constrained is not None:
        extra = crouch_motion.finish(rig, mapping, mesh, world, controlled, delta)
        delta = controlled
        treatment = 'Crouch ' + intent[1]
    elif intent and intent[0] == 'wave' and stationary and np.ptp(pos[:, 1]) < 0.20:
        from hand_gestures import wave

        _, side, broad, count = intent
        if side == 'Auto':
            side = max(('Left', 'Right'), key=lambda s: world[:, mapping[s + 'Hand'], 1, 3].max())
        extra = wave(rig, mapping, mesh, delta, side, FPS, broad, count)
        treatment = ('Broad' if broad else 'Relaxed') + ' ' + side.lower() + ' wave'
    elif intent == ('boxing',):
        from hand_gestures import guard

        extra = guard(rig, mapping, mesh, delta, pos, FPS)
        treatment = 'Boxing guard'
    elif (
        intent == ('bow',)
        and stationary
        and np.ptp(pos[:, 1]) < 0.15
        and all(
            np.linalg.norm(np.ptp(world[:, mapping[s + 'Foot'], :3, 3][:, [0, 2]], axis=0)) < 0.09
            for s in ('Left', 'Right')
        )
    ):
        from planted_stance import fit_stance

        limbs, pos = fit_stance(rig, mapping, mesh, world, FPS, turns=delta, squat=False)
        delta.update(limbs)
        treatment = 'Planted bow'
    elif intent == ('squat',) and stationary and np.ptp(pos[:, 1]) > 0.18:
        from planted_stance import fit_stance
        from squat_recovery import coordinate_squat

        world, delta = coordinate_squat(rig, mapping, world, delta, plan, FPS)
        legs, pos = fit_stance(rig, mapping, mesh, world, FPS, turns=delta)
        delta.update(legs)
        treatment = 'Planted squat'
    expected, tr, rot = _finish(rig, mapping, mesh, delta, extra, pos)
    floor = {'floor_y_m': 0.0, 'margin_m': MARGIN, 'vertices': mesh.skin.shape[0]}
    result = publish_motion(
        rig,
        mapping,
        {'prompt': motion['prompt'], 'fps': FPS, 'segments': plan},
        output_glb,
        expected,
        tr,
        rot,
        mesh,
        floor,
    )
    return dict(result, backend=BACKEND, treatment=treatment, guide_frames_30hz=keys)
