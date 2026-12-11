"""Generate timed actions in one native SprongMotion timeline."""
import math

import sprong_motion


def generate(segments, seed):
    """Return one continuous 20 fps clip with half-open, verified segment boundaries."""
    if not isinstance(segments, list) or not 2 <= len(segments) <= 8:
        raise ValueError('Enter between 2 and 8 timed parts.')

    start = 0
    plan = []
    arguments = ['--timeline']
    for index, part in enumerate(segments):
        if not isinstance(part, dict) or set(part) != {'prompt', 'seconds'}:
            raise ValueError('Each timed part needs a prompt and a duration.')
        prompt, seconds = part['prompt'], part['seconds']
        sprong_motion.validate_request(prompt, seconds, seed)
        # A Sprong token encodes exactly two frames. Reject fractional tokens
        # instead of silently shifting every action after one.
        tokens = round(seconds * 10)
        if not math.isclose(seconds * 10, tokens, rel_tol=0, abs_tol=1e-8):
            raise ValueError('Timed parts use 0.1-second increments.')
        end = start + 2 * tokens
        if end > 200:
            raise ValueError('The timed sequence can be at most 10 seconds long.')
        part_seed = (seed + index) % (2**31)
        plan.append(dict(prompt=prompt, seconds=tokens / 10, start_frame=start, end_frame=end, seed=part_seed))
        arguments.extend([prompt, str(tokens / 10), str(part_seed)])
        start = end

    label = ' → '.join(part['prompt'] for part in plan)
    clip = sprong_motion.run_bridge(arguments, label, seed)
    starts = clip.pop('block_start_frames', None)
    expected = [part['start_frame'] for part in plan] + [start]
    if (not isinstance(starts, list) or any(type(frame) is not int for frame in starts)
            or starts != expected or clip['fps'] != 20 or len(clip['root_positions']) != start):
        raise RuntimeError('The generated timeline differs from the requested action boundaries.')
    return dict(clip, segments=plan)
