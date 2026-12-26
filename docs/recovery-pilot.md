# Getting up while a low obstacle passes overhead

**A character can start to rise before the obstacle has passed their feet.** In one edited prone-to-sprint motion the earliest clear integer launch came 53 frames (883 ms) before a controller that waited for the whole prone body to clear. Launching one frame earlier would have caught the pelvis. This is a geometric result for one fixed setup, with no human rating or release decision.

The [Godot controller](../scripts/godot_recovery_pilot.gd) schedules an action from a precomputed table. A separate [hand-motion experiment](../scripts/recovery_contact_probe.py) tested a learned forecast and failed its primary comparison. Neither experiment trained a motion generator. Recordings, character assets, derived animations, scene-specific tables and the rendered study stay outside this source snapshot.

## The timing problem

Use metres with Y up. Global time q counts 60 Hz frames from −60. A 4 × 0.16 × 0.16 m box travels at 3 m/s toward negative Z, centered at (0, 0.56, −0.05q − 0.08). Its trailing face crosses the initial pelvis Z at zero. Hold the first pose until the selected integer launch d, then sample the clip at q − d up to its last key, 165.

The prone skin reaches Z = −0.968081 m. Waiting for the trailing face to pass that point gives +20 as the earliest integer start. This is a simple conservative reference for this particular motion. It also cleared a separate full-trajectory check. The alternative evaluates the future moving skin and the moving box together.

| Launch frames tested | First region struck | Count |
| --- | --- | ---: |
| −45 through −39 | Head | 7 |
| −38 through −34 | Pelvis | 5 |
| −33 through +15 | Clear | 49 |

For a request at −42, direct starts immediately and would hit the head. Queue waits 9 frames, or 150 ms, before starting at −33. Wait delays that same request 62 frames. The 883 ms saving compares **Queue to Wait** for requests at or before −33. Later requests save less. It measures the difference in scheduled start times. Responsiveness to players, perceived force and runtime input latency remain unmeasured.

## Reusing the scheduler

1. Bind the exact animation, import settings, obstacle transform and clock to your own validated table. The local demo checks the GLB and table hashes before loading. Generate a fresh table for a different rig, blend, route or obstacle.
2. Call `setup(rows, begin, length, wait_start)` once. Length is the last key index. Each dictionary needs `delay`, `first`, `stop` and `region`. Delays form an ascending sequence of consecutive integers. For clear rows the remaining three fields are null. For unsafe rows provide the first colliding 480 Hz sample in global frame units, its preceding sample exactly 0.125 frame earlier, and a body-region string. Verify the entire prefix through that stop. Require a clear suffix and an independently checked fallback later than the input window.
3. Call `press(mode)` once for a request. Modes are DIRECT, QUEUE and WAIT. Taps during pre-roll count at the start of the input window. A fractional tap rounds forward. The final request frame is inclusive. Use `advance(seconds)` to advance the clock, splitting the step at any known input timestamp. Read `tick` for the obstacle and `pose()` for the animation. The controller clamps at the last checked clear sample before a hit even on a large update. Use `reset()` for another attempt.

The scheduler validates table structure. Geometry and the independently checked fallback are the caller's responsibility. A table with a second unsafe interval after an opening is rejected. This design does not handle arbitrary physics, dynamic obstacles or collision response.

Run the synthetic checks without a character in Godot 4.7.2 from the project root.

```sh
mkdir -p reports
study=$(mktemp -d "$PWD/reports/recovery-check.XXXXXX")
touch "$study/project.godot"
cp scripts/godot_recovery_pilot.gd scripts/godot_recovery_pilot_check.gd "$study/"
godot --headless --path "$study" --script res://godot_recovery_pilot_check.gd
```

The standalone check covers 162 schedules across nine update rates, malformed tables, pre-roll, missed windows, duplicate taps and a frame hitch. The local scene also passed 1,647 schedules across all 61 requests, three strategies and nine rates. The tests exercise one clock, with no animation blending.

## Motion and geometry

The motion combines A10 (lie to crouch) and a mirrored C27 take 2 sprint exit from the [Open Motion Project at ACCAD, The Ohio State University](https://accad.osu.edu/research/motion-lab/mocap-system-and-data), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). The study uses the [Quaternius Universal Base Characters](https://quaternius.com/packs/universalbasecharacters.html) comparison rig, CC0. We fitted staggered palm releases, constrained foot and knee paths, added a short fingertip brace, rotated the exit about 60 degrees and retimed the sequence. Earlier versions had a sliding knee, a raised palm and a forearm crossing the leg. The final 166-key version lasts 2.75 seconds.

For each schedule, sample the skin at 480 Hz using spherical rotation interpolation and linear translations. Transform vertices into the moving box frame and test triangle interiors. For intervals where bounding boxes cannot separate the surfaces, use projections of each triangle's six endpoint positions against the box, with a reserve for curved motion between the samples. The departure of a vertex from its linear chord is bounded by the maximum acceleration times the squared interval duration divided by eight. The bound uses the sums of local angular rates along each joint chain, inherited scales, local translations and skin weights. Linear gate translation adds no acceleration. Treat intervals without a positive bound or a witnessed contact as unresolved. Refine first crossings by bisection. The smallest clear bound at −33 was 3.93 mm. One blocked run's verified prefix had only 0.077 mm of reserve.

All twelve integer failures were also detectable at 60 Hz, up to 0.875 frame late. A separate sensitivity check at −33.25 illustrates why the table excludes fractional launches. The sampled 60 Hz gap stayed above 0.91 mm while an intermediate pelvis sample penetrated by about 0.27 mm. This tiny discrepancy is useful for timing validation.

For a fresh Godot import we disabled mesh compression, automatic level-of-detail generation and animation optimization. At 480 Hz the 65 joint origins agreed with the independent reconstruction within 0.0016 mm. CPU skinning of the imported data reproduced the first hit samples and regions or clear outcomes for all 62 schedules, including the fallback, with either stored or renormalized weights. The largest vertex discrepancy was 0.166 mm with stored weights and 0.0075 mm after normalization. These are sample checks. The between-sample analysis applies to the source interpolation.

**Remaining issues.** The 91 nonadjacent pairs plus two upper-arm/trunk checks outside the shoulder seam maintained at least 6.29 mm clearance. Deep knee flexion still folds calf skin into thigh skin. The left forearm-to-hand angle reaches 100.8 degrees in the push. Initial near-floor knee travel reaches 17 mm, compared with under 1.7 mm at the palms. The transfer from the grounded knee to the stepping foot needs visual review. Near-floor geometry cannot establish force, balance or traction.

## Can we anticipate a hand lifting from the floor?

This optional offline probe predicts vertical hand marker movement 100 ms ahead from the preceding 100 ms of motion. Supply the original **Male2General C3D ZIP** from the [Open Motion Project, ACCAD, The Ohio State University](https://accad.osu.edu/research/motion-lab/mocap-system-and-data). The script checks the archive hash and prints JSON. From the project root in a Python 3.12 environment, run

```sh
python -m pip install numpy==2.2.6 c3d==0.6.0
python scripts/recovery_contact_probe.py path/to/Male2General.zip
```

**The learned forecast failed the preset test.** On the held-out lie-to-crouch recording, ridge regression averaged 4.40 mm of absolute error versus 3.36 mm for damped velocity. Its 95th percentile improved from 18.42 to 14.22 mm. On the 16 samples where the marker rose at least 30 mm, constant velocity did best at 27.46 mm versus 40.98 mm for ridge.

All three lying motions were withheld together. Across them, mean error with equal weight per take was 2.94 mm for ridge and 2.10 mm for damped velocity. Two crawls supplied 96% of the training observations. The 16 upward examples span only two runs from a single performer. Marker motion cannot establish palm contact or better animation. The viewer does not use this forecast.

Of the twelve remaining takes, four supplied all 3,356 eligible training rows. Each hand needed a valid FIN marker within 130 mm of the lab floor and valid observations at 0, 50 and 100 ms of history. Only the future marker supplied the label. The 36 ridge inputs were changes in six marker heights over two intervals, alone and multiplied by current FIN height or wrist height above FIN. The damped baseline fitted one scalar on the same training rows. We required at least 10% lower primary mean error, lower mean errors on lifts and across takes, no worse primary 95th percentile and coverage of all three test takes and the lift subset. Adjacent samples and the two hands are correlated. Synthetic coverage and split checks are in [the tests](../tests/test_recovery_contact_probe.py).
