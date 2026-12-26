# Passing one case between two running characters

Two runners share one prop. Blue sets the case down and sprints away. Ivory runs in, takes the case with both hands and keeps going. A single pose at the start of each grip is enough to reconstruct the case path on these two edited animations. The main timing risk comes from the runners' feet. In a stress test they intersected while the case was still stationary.

This development experiment adds a [Godot attachment script](../scripts/godot_carry_pilot.gd) and an independent [marker repair experiment](../scripts/carry_marker_probe.py). The case follows prepared animation. There is no measured case trajectory, dynamic grasp simulation, character steering, generator training or release decision here. The private review build and third-party assets are separate from this source snapshot.

## How to attach a prop

Use two equal-length arrays of rigid hand transforms, one per animation key. The first grip key is `start`. The last is `stop`. Coordinates are in metres, with Y up, in one common space. For a Godot skeleton, sample each bone with `rig.global_transform * rig.get_bone_global_pose(index)` after seeking to the key. Initialize a new pilot for each clip.

```gdscript
const Carry = preload("res://godot_carry_pilot.gd")

func attach(left: Array, right: Array, seed: Transform3D) -> Carry:
    var take := Carry.new()
    if not take.setup(left, right, 65, 118, seed):
        return null
    return take
```

The example requires at least 119 samples and a seed giving the prop's world pose at key 65. At each wrist, store the inverse initial hand transform times the seed. Apply the offset to each later hand transform. Reject mismatches above 5 mm of center separation or 2° of relative rotation. These are engineering limits for compatible input. They do not measure skin clearance. If both hands share the same error, the check can pass with a misplaced prop.

Average centers and use the shortest quaternion arc between the two estimates at each key. Then interpolate the recovered prop poses for fractional playback. In the pickup, evaluating the attachment directly at fractional wrist poses instead put the collider 0.212 mm below the floor at frame 65.5. The recessed visible shell stayed above ground. Reconstructing at the keys first preserved the intended 0.5 mm floor clearance. A single hand at the keys also recovered either path within 0.00034 mm at every corner in the 480 Hz double-precision replay. The main value of the second hand is detecting inconsistent input.

- `pose(frame)` holds the nearest grip endpoint outside the grip. Use `phase(frame)` to check validity. Ownership transfers at the first key and ends at the release key. Geometric checks include both endpoints.
- Read `phase(0)` on entry. Consume `events(previous, current)` on each forward step, even across a skipped grip. Seeking backwards is silent. Restore ownership from `phase` when scrubbing. A clip starting or ending held has no artificial pickup or release there.
- For a transfer on the same timeline, call `drop.placement_for(lift.pose(lift.first), lift.first)`. Reject an empty dictionary. Apply the returned `placement` to the pickup character and its prop poses as a common parent. The alignment allows yaw and horizontal translation. It requires compatible floor height and tilt. Test collisions separately.

Run the synthetic checks without a character in any empty Godot project. For example, with Godot 4.7.2 on the command path, run these commands from the repository root.

```sh
mkdir -p reports
study=$(mktemp -d "$PWD/reports/carry-check.XXXXXX")
touch "$study/project.godot"
cp scripts/godot_carry_pilot.gd scripts/godot_carry_pilot_check.gd "$study/"
godot --headless --path "$study" --script res://godot_carry_pilot_check.gd
```

The check covers validation, agreement, rigid placement, fractional sampling through a quaternion sign change, clock jumps, endpoint ownership, rejected joins and nine update rates from 24 to 240 Hz.

## Grip and transfer measurements

The source clips were C20 (pickup, raw frames 44–280) and C23 (set-down, 40–302) at 120 Hz, sampled every second frame. We repaired waist tracking in a moving basis, retargeted the body and fitted shoulder sockets, elbow paths, twist and fingers to opposite panels of an authored 318 × 354 × 232 mm case. An early pickup passed integer key checks but cut a finger about 4.4 mm into the case between keys. That revision was rejected.

On each frame we checked minimum triangle distances from both hands to the case collider. A pass requires both in [0, 5] mm with the rest of the skin clear. We compared the base retarget with the fitted actor using the same case path. This path was authored for the fitted actor, so this is a deliberately weak baseline. Neighboring samples are correlated.

| Clip | Base passes at 480 Hz | Fitted passes | Median larger absolute hand error, base → fitted | Sampled gaps to the visible shell during grip |
|---|---:|---:|---:|---:|
| Scoop and run | 0 / 425 | 425 / 425 | 406.39 → 1.76 mm | 1.35–2.46 mm |
| Set down and sprint | 0 / 209 | 209 / 209 | 90.38 → 1.79 mm | 1.87–2.38 mm |

At the original timing, the set-down at 26 and pickup at 65 leave 0.65 s on the ground. Matching these two poses rotates the second actor −15° about Y and translates it by (1.02404, 0, −3.20484) m. For the other schedules we shifted only the set-down clock and used the common duration without holding either runner.

| First runner | Pickup frames | Set-down frames | Lower bound between actors | Minimum bound between moving case and other runner |
|---|---|---|---:|---:|
| On time | 0–118 | 0–118 | 153.96 mm | 748.36 mm |
| Five frames early | 0–118 | 5–123 | 451.10 mm | 938.86 mm |
| Five frames late | 5–118 | 0–113 | 40.49 mm | 500.56 mm |

The bounds apply to the stored clips, using all 14,318 triangles per runner, 480 Hz samples and sweeps with allowances for curvature between samples. No blending or steering was applied. In a separate delay sweep of 6–25 integer frames, every delay of nine frames or more caused a sampled intersection. With a nine-frame delay the first sampled crossing involved the departing right foot and incoming left foot at 56.5. The case had been parked since frame 35.

A fresh Godot 4.7.2 import reproduced all three schedules and both solos. At 480 Hz, 14 bone positions per actor and the eight case corners differed from the independent reference by less than 0.0022 mm. A separate CPU replay of the imported weights, bind poses and triangles found no sampled case penetrations in the solos. The maximum nearest hand distance to the cuboid during grip was 2.06 mm rounded up. This checks the imported data and controller. We did not measure rendered skin positions at that precision.

Small gaps and joint folds remain. The pickup has an adjacent wrist fold before grip, with a longest sampled intersection segment of 0.153 mm. Near-floor patch travel reached 16.75 mm in the pickup and 6.64 mm in the set-down. This measure includes pivot and liftoff. Neither perfect foot locking nor convincing perceived weight follows from these checks.

## Optional research probe for waist-marker gaps

Supply the original, unchanged **Male2Running C3D ZIP** from [ACCAD, The Ohio State University](https://accad.osu.edu/research/motion-lab/mocap-system-and-data). The script checks the archive hash and takes no network actions. The data are separate from this repository. From the project root, in a Python 3.12 environment, run

```sh
python -m pip install numpy==2.2.6 c3d==0.6.0
python scripts/carry_marker_probe.py path/to/Male2Running.zip
```

JSON goes to stdout. Use `--output new.json` to create a file without replacing an earlier result.

A ridge regression fitted on 8,826 complete frames from 26 takes predicted corrections to waist offsets. All three box takes were held out. We masked both front waist markers for 24 samples (0.20 s) between two visible endpoints. Across 11 gaps in C20 and C23, equal-take mean marker error was 27.68 mm for straight-line interpolation, 10.41 mm in a moving torso frame and 7.86 mm with the learned correction. Pooled 95th-percentile error fell from 25.65 to 16.43 mm versus the moving baseline.

**The correction stays experimental.** C22 had only 18 consecutive usable frames at best, short of the 26 required. The preset rule required improvement on all three takes. Synthetic gaps on one performer cannot establish accuracy during real occlusions, generalization to other performers or improved animation quality. The delivered motion uses the existing repair.

The split holds out every box recording from fitting. C20 and C23 had already been seen in manual retargeting. The ridge model uses only torso and leg context, predicting changes relative to the line between visible endpoint predictions. At 24 hidden samples we required a lower equal-take mean than both baselines, a lower mean than the moving baseline for each take, and no increase in pooled 95th percentile. The 12- and 48-sample results reuse some of these frames and are descriptive. Run `python -m pytest -q tests/test_carry_marker_probe.py` for the synthetic checks.

## Credits

The animations adapt C20 and C23 from the [Open Motion Project at ACCAD, The Ohio State University](https://accad.osu.edu/research/motion-lab/mocap-system-and-data), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). The mannequin is from [Quaternius Universal Base Characters](https://quaternius.com/packs/universalbasecharacters.html), CC0. The case and two-person sequence were created for this study.
