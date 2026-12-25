"""Rig-scaled constraints for unarmed, forward-facing mannequin crouches."""

import re

import numpy as np
from athletic_motion import FPS, smooth, turn
from hand_gestures import _basis, _fingers
from kimodo_refinement import _blend_rotation
from planted_stance import _arms, _forward, _Leg
from prompt_foot_contact import SIDES
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter1d

_CROUCH = re.compile(r'\bcrouch(?:ed|es|ing)?\b')
_STAND = re.compile(r'\b(?:stands?|standing|rises?|gets? up)\b')


def crouch_intent(text, parts):
    """Leave other actions, objects, directions and explicit hand poses alone."""
    cue = _CROUCH.search(text)
    if not cue or re.search(
        r'\b(?:backwards?|sideways|left|right|turn\w*|crawl\w*|jump\w*|run\w*|'
        r'kick\w*|punch\w*|wav\w*|kneel\w*|sit\w*|roll\w*|squat\w*|'
        r'shoot\w*|aim\w*|guns?|rifles?|swords?|shield\w*|hands?|arms?|'
        r'carry\w*|grab\w*|pick\w*|hide\w*|twice|again|duck\w*|bow\w*|danc\w*|'
        r'strafe\w*|step\w*|climb\w*|cover|under|behind|tiptoe\w*|high|slight\w*)\b|'
        r'\b(?:look\w*|head|fac\w*|gaze\w*) (?:straight )?(?:up|down|at|back|toward\w*)\b',
        text,
    ):
        return None
    if re.search(r'\b(?:walk\w*|sneak\w*|moves?|moving|creep\w*)\b', text):
        if parts or _STAND.search(text) or re.search(r'\b(?:then|back|in place)\b', text):
            return None
        return ('crouch', 'walk')
    if len(parts) > 3 or re.search(r'\b(?:starts?|begins?|already|from)\b', text):
        return None
    if parts:
        # A timed lead-in and hold may flank the descent. Never overwrite
        # a different action in an adjacent segment.
        cues = [p['prompt'].lower() for p in parts]
        descent = next((i for i, part in enumerate(cues) if _CROUCH.search(part)), None)
        if descent is None or descent > 1 or (descent == 1 and not _STAND.search(cues[0])):
            return None
        if _STAND.search(cues[descent]) or not all(
            re.search(r'\b(?:hold|pause|stay|wait|remain)\w*\b', part)
            for part in cues[descent + 1 : -1]
        ):
            return None
        if descent + 1 < len(parts):
            if _STAND.search(cues[-1]):
                return ('crouch', 'return')
            if not re.search(r'\b(?:hold|pause|stay|wait|remain)\w*\b', cues[-1]):
                return None
        return ('crouch', 'enter')
    if _STAND.search(text[cue.end() :]):
        return ('crouch', 'return')
    if (
        _STAND.search(text[: cue.start()])
        or re.search(r'\bcrouch(?:es)? down\b', text)
        or text.strip(' .!') == 'crouch'
    ):
        return ('crouch', 'enter')
    return ('crouch', 'idle')


def _phase(separation, fps):
    """Count half strides, with phase zero when the right foot passes the left.

    Positions of the feet in the retargeted draft supply cadence and lead
    foot. Crossing times survive even when vertical contact estimates fail.
    """
    s = gaussian_filter1d(separation, 0.045 * fps)
    changes = np.flatnonzero((s[:-1] > 0) != (s[1:] > 0))
    times = changes + s[changes] / (s[changes] - s[changes + 1])
    if len(times) < 2 or np.min(np.diff(times)) < 0.22 * fps or np.ptp(s) < 0.25:
        return None
    values = np.arange(len(times)) + int(s[changes[0]] <= 0)
    # Continue at the observed end speeds outside the first/last crossing.
    at = np.arange(len(s))
    phase = PchipInterpolator(times, values)(np.clip(at, times[0], times[-1]))
    phase += np.minimum(0, at - times[0]) / (times[1] - times[0])
    phase += np.maximum(0, at - times[-1]) / (times[-1] - times[-2])
    return phase


def _bend(mode, plan, n):
    """Turn at the stand cue, or hold the lowered position after entry."""
    if mode in ('idle', 'walk'):
        return np.ones(n)
    t = np.arange(n)
    end = n - 1
    if len(plan) == 1:
        start, bottom = 0, (0.50 if mode == 'return' else 0.55) * end
    else:
        descent = next(p for p in plan if _CROUCH.search(p['prompt'].lower()))
        start, bottom = descent['start_frame'], descent['end_frame']
    down = smooth((t - start) / (bottom - start))
    if mode == 'return' and bottom < end:
        up = plan[-1]['start_frame'] if len(plan) > 1 else bottom
        down *= 1 - smooth((t - up) / (end - up))
    return down


def _reach(delta, bend, swing):
    """Let the trailing elbow swing back while the other hand balances the step."""
    for side, sign in zip(SIDES, (1, -1)):
        lead = sign * swing
        # The arms hang outside the knees. Forearm and
        # wrist follow the upper arm with a small delay and a softer arc.
        upper = np.radians(3 - 30 * bend + 30 * lead)
        fore = np.radians(
            13
            + 29 * bend
            + 36 * np.interp(np.arange(len(lead)) - 0.052 * FPS, np.arange(len(lead)), lead)
        )
        arm = np.column_stack((sign * (0.20 + 0.12 * bend), -np.cos(upper), np.sin(upper)))
        lower = np.column_stack(
            (sign * (0.02 - 0.18 * bend - 0.14 * lead), -np.cos(fore), np.sin(fore))
        )
        forward = np.column_stack((np.zeros(len(bend)), np.sin(upper), np.cos(upper)))
        thumb = np.column_stack((-0.25 * sign * bend, np.sin(fore), np.cos(fore)))
        delta[side + 'Arm'] = _basis(arm, forward, sign)
        delta[side + 'ForeArm'] = _basis(lower, thumb, sign)
        delta[side + 'Hand'] = turn('x', 7 * bend) @ delta[side + 'ForeArm']


def _steps(phase, distance, bias, reach):
    """A fixed stance, toe roll, low swing and soft landing. Two beats per foot."""
    cycle = np.floor(phase / 2) * 2
    t = phase - cycle
    u = np.clip((t - 0.595) / 0.81, 0, 1)
    # Move the anchor only in swing, blending from one footprint to the next.
    z = bias + (cycle + 2 * smooth(u)) * distance
    swing = np.sin(np.pi * np.clip(t - 0.50, 0, 1)) ** 1.6
    lift = reach * 0.061 * swing
    pitch = np.deg2rad(54 * smooth((t - 0.035) / 0.63) * (1 - smooth((t - 0.7) / 0.63)))
    return z, pitch, lift


def guide(rig, mapping, mesh, world, mode, plan):
    """Build planted full-body guides before Kimodo sees the prompt draft."""
    n = len(world)
    src = world[:, mapping['Hips'], :3, 3]
    moving = mode == 'walk'
    if moving:
        feet = [world[:, mapping[s + 'Foot'], 2, 3] for s in SIDES]
        phase = _phase(feet[0] - feet[1], FPS)
        if phase is None or src[-1, 2] - src[0, 2] < 0.25:
            return None
    elif np.linalg.norm(np.ptp(src[:, [0, 2]], axis=0)) > 0.38:
        return None
    ref = rig.reference[:, :3, 3]
    thigh, knee, ankle = (ref[mapping['Left' + r]] for r in ('Leg', 'Shin', 'Foot'))
    length = np.linalg.norm(knee - thigh) + np.linalg.norm(ankle - knee)
    bend = _bend(mode, plan, n)
    # Retain low-frequency weight shifts from the draft, with the head
    # looking along +Z in the target frame, independently of torso flexion.
    height = gaussian_filter1d(src[:, 1], 0.09 * FPS)
    drift = np.clip((height - height.mean()) * 0.23, -0.012, 0.012)
    hips = np.tile(src[0], (n, 1))
    if moving:
        step = min(0.46 * length, 0.83 * (src[-1, 2] - src[0, 2]) / np.ptp(phase))
        hips[:, 2] += step * (phase - phase[0])
        hips[:, 0] += 0.066 * length * np.cos(np.pi * phase)
        hips[:, 1] = length * (0.596 + 0.021 * np.cos(2 * np.pi * phase)) + drift
        swing = np.sin(np.pi * (phase - 0.065))
    else:
        hips[:, 0] += 0.38 * bend * gaussian_filter1d(src[:, 0] - src[0, 0], 0.1 * FPS)
        hips[:, 1] = ref[mapping['Hips'], 1] + 0.015 - 0.57 * length * bend**1.5
        if mode == 'idle':
            hips[:, 1] += drift
        hips[:, 2] -= 0.20 * length * bend
        swing = bend * (0.4 + 0.09 * np.sin(np.arange(n) * 3.3 / FPS))
    delta = {}
    for role, angle, yaw in [
        # Leave space for the lifted thigh below the abdomen. Let the
        # upper spine provide more of the forward lean during a stride.
        ('Hips', 16 if moving else 23, -7),
        ('Spine2', 32, 1),
        ('Chest', 37, 10),
        ('Neck1', 15, 4),
        ('Head', 2, 1.5),
    ]:
        node = mapping[role]
        old = world[:, node, :3, :3] @ rig.reference[node, :3, :3].T
        tilt = np.degrees(np.arctan2(-old[:, 1, 2], old[:, 2, 2]))
        variation = gaussian_filter1d(tilt - tilt.mean(), 0.075 * FPS)
        delta[role] = turn('y', yaw * swing) @ turn(
            'x', angle * bend + np.clip(0.18 * variation, -2, 2)
        )
    _reach(delta, bend, swing)
    posed = _forward(rig, mapping, delta, hips)
    legs = []
    for i, side in enumerate(SIDES):
        leg = _Leg(rig, mapping, mesh, side, hips[0], posed, True)
        roll = lift = None
        if moving:
            leg.yaw = turn('y', (1 - 2 * i) * 14)
            leg.anchor = np.tile(leg.anchor, (n, 1))
            leg.anchor[:, 0] = src[0, 0] + (1 - 2 * i) * 0.142 * length
            bias = src[0, 2] + 0.15 * length - step * phase[0]
            leg.pivot = ref[mapping[side + 'ToeBase']] - ref[mapping[side + 'Foot']]
            z, roll, lift = _steps(phase - i, step, bias + step * i, length)
            leg.anchor[:, 2] = z
        else:
            leg.anchor[2] = src[0, 2] - 0.045
        legs.append((leg, roll, lift))
    # First fit the skin of the flat foot. Then roll about the toe joint
    # and raise only the swinging foot, refitting after each leg solve.
    for k in range(6):
        hips[:, 1] -= max(leg.plant(hips) for leg, _, _ in legs)
        for leg, roll, _ in legs:
            leg.solve(delta, hips)
            if moving and k > 1:
                # Bend the toes at push-off so the supporting forefoot rests
                # on the floor while the heel lifts around the ball joint.
                delta[leg.side + 'ToeBase'] = leg.tilt @ turn('x', -np.degrees(roll) * 0.94)
        posed = _forward(rig, mapping, delta, hips)
        if k < 5:
            for leg, roll, lift in legs:
                if k < 2:
                    leg.settle(posed)
                    if moving and k == 1:
                        leg.pitch += roll
                else:
                    leg.settle(posed, roll=roll, lift=lift)
    return posed, delta


def finish(rig, mapping, mesh, poses, delta, refined):
    """Keep the gaze and the hands constrained after learned refinement."""
    for role in delta:
        if role == 'Hips' or role.endswith(('Leg', 'Shin', 'Foot', 'ToeBase')):
            continue
        limit = 3 if role == 'Head' else 7
        delta[role] = _blend_rotation(delta[role], refined[role], 0.65 * np.ones(len(poses)), limit)
    hips = poses[:, mapping['Hips'], :3, 3]

    def fingers():
        extra = {}
        for side, sign in zip(SIDES, (1, -1)):
            extra.update(_fingers(rig, mapping, delta, side, FPS, np.zeros(len(poses)), sign))
        return extra

    extra = fingers()
    for _ in range(2):
        poses = _forward(rig, mapping, delta, hips, extra)
        _arms(rig, mapping, mesh, poses, delta, FPS)
        extra = fingers()
    return extra
