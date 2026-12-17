# Keeping the supporting foot in place

December 17, 2026 · Apple M1 Max · SprongMotion-14M · Godot 4.7.2

In the [timed Studio example](uploaded-character-motion.md#timing-individual-movements), the [first floor fit](prompt-mesh-floor.md) stopped the character from passing through the ground. KayKit could still balance on the tip of the swinging shoe while the supporting foot hung 12 cm up. Measuring the lowest point on the *whole* character hid that mistake.

## Gray human mannequins

The default comparison uses two [matte gray human rigs](uploaded-character-motion.md#gray-human-mannequins). After installing them, run the following command and open the printed Godot project. Press **F5** to compare the floor-only version on the left with foot fitting on the right. Both use the same five-second motion at seed 27 with the Godot ZIP import settings.

```sh
.local/character-motion/bin/python scripts/check_prompt_floor.py --godot /path/to/Godot
```

| Godot 4.7.2 at 120 Hz | Male | Female |
| --- | ---: | ---: |
| Mean slide during estimated run support | 34.0 → 11.1 cm/s | 28.8 → 11.2 cm/s |
| Support samples over 3 cm high | 7 → 4 of 144 | 13 → 5 of 144 |
| Horizontal travel over 2 s | 6.97 m | 6.88 m |

The initial fit left the standing poses 28 and 36 mm above ground. Allowing up to 15 cm of downward adjustment in source units during stance, up from 10 cm, brought both final poses to 6 mm. This limit applies to fitted 3D exports. The solver still checks the full surface and protects detected jumps. The earlier paired action scores below stayed unchanged when retested on all 240 exports.

Both Studio ZIP downloads cleared all 4,801 samples per rig at 960 Hz in a new Godot project. Both rigs briefly float during the transition out of the roll. At 3.70 s, maximum gaps reached 10.1 and 11.1 cm.

## What changed

The [contact pass](../scripts/prompt_foot_contact.py) estimates stance from low, slow ankle or toe motion while the original skeleton is upright. It requires two consecutive 20 Hz intervals to fit a foot. It finds vertices with at least 65% of their weight on the mapped foot and its descendants. Without sustained support or three such points on each shoe, the exporter uses the earlier floor fit.

During stance, the pass tilts the shoe toward its reference orientation and reduces horizontal travel at the sole. A smooth correction over the clip limits horizontal displacement to 12% of the leg length. Two-bone inverse kinematics adjusts the thigh and shin, keeps the foot's orientation and fades the knee bend correction as the leg straightens. The horizontal path of the hips, timeline and existing clips stay intact. The [whole-mesh floor check](../scripts/prompt_mesh_floor.py) still runs after fitting.

The pass also estimates short two-foot jumps. Between takeoff and landing, it looks for a simultaneous rise in the pelvis and the lowest source joint. A scaled lift above the surrounding poses preserves some of the jump when a large foot would otherwise push the standing poses up to the apex. It assumes a flat floor and a flight time of at most one second.

## Godot replay

At seed 27 the same source motion drove each character twice. Both versions use the mesh floor fit. Only the second uses foot contacts. “Run forward.” lasts 2 s, “Do a forward roll.” lasts 1.5 s and “Get back up and stand.” lasts 1.5 s.

| During the two-second run, at 120 Hz | KayKit Skeleton Minion | CesiumMan |
| --- | ---: | ---: |
| Mean supporting foot slide | 46.13 → 5.54 cm/s | 37.68 → 7.79 cm/s |
| Mean sole height | 56.74 → 7.78 mm | 8.03 → 7.65 mm |
| Samples with the supporting foot over 3 cm high | 114 → 0 of 144 | 0 → 0 of 144 |
| Horizontal travel in both versions | 2.958 m | 4.257 m |

The [Godot probe](../scripts/godot_prompt_floor_probe.gd) evaluates the imported animation and skin. We score both versions on the same 24 source-labelled foot intervals, including missed contacts and isolated detections. Each interval spans six 120 Hz steps. At each step, the probe follows one vertex with the lowest average height across its two endpoints and measures its horizontal displacement. The height measurement uses the lowest vertex on that foot at the start of the step. The probe also records the full mesh height independently.

At 960 Hz, all 4,801 samples per fitted clip stayed above the floor. Minimum clearance was 5.26 mm for KayKit and 2.90 mm for CesiumMan. Brief whole-body gaps during the roll still reached 5.00 cm and 4.95 cm. Playback in Godot can differ from the exported keys. These are sampled measurements of two development rigs. Contact labels are estimates, and sliding, weight transfer and self-collision still need visual review.

## Keeping the animation keys in Godot

We tested eight more seeds (0–7) on both rigs with the five-second plan above and a second plan, “Walk forward.” for 2 s and “Stop and stand still.” for 3 s. For each of these 32 cases, both the floor-only version and the contact version went through the default Godot import and a separate import with [Studio's ZIP settings](../scripts/godot_prompt_animation.cfg).

Default import dropped keys. Three contact-fitted GLBs passed the 240 Hz file check but dipped below the floor in Godot. CesiumMan reached 4.52 mm and 4.19 mm below ground during the runs at seeds 0 and 5. KayKit reached 9.32 mm below ground while stopping at seed 7. Setting the rate to 20 fps alone made all three worse.

With 20 fps and the AnimationPlayer optimizer off, Godot kept all 101 hip keys. All 32 corrected clips cleared the floor at 120 Hz, with 601 samples each. The three previous failures also cleared 4,801 samples each at 960 Hz. Choose [Download Godot ZIP](uploaded-character-motion.md#import-into-godot) to apply these settings on first import. They affect how Godot imports every clip on that asset.

At 120 Hz, mean supporting foot speed fell in every paired clip under both import settings. The table pools all source-labelled intervals in the first two seconds with the ZIP settings. Each row covers eight seeds.

| First movement | Character | Floor fit only | With foot fitting |
| --- | --- | ---: | ---: |
| Run | KayKit | 51.05 cm/s | 5.64 cm/s |
| Run | CesiumMan | 36.70 cm/s | 6.64 cm/s |
| Walk | KayKit | 30.62 cm/s | 4.03 cm/s |
| Walk | CesiumMan | 20.82 cm/s | 2.94 cm/s |

Across all 6,324 measured foot intervals, average slide fell from 31.06 to 4.27 cm/s. We still saw 33 intervals with a supporting foot more than 3 cm up. These tests cover two actions on two rigs, with more labelled support time during walking.

## Which change helped the character stand up?

The contact pass alone preserved all 125 successes and all 35 failures on the [previous 160 exports](prompt-mesh-floor.md). We then compared two versions of the last instruction for each seed from 1000 through 1059. Both use the new contact pass, “run forward” for 2 s and “roll forward” for 1.5 s. The last part always lasts 1.5 s.

| Last instruction | KayKit | CesiumMan | Combined |
| --- | ---: | ---: | ---: |
| get back up | 41/60 | 45/60 | 86/120 |
| Rise from the floor to stand upright and stay standing. | 59/60 | 60/60 | 119/120 |

All 240 GLBs cleared the floor at 240 Hz, with 1,201 samples each. The [action checks](../scripts/benchmark_timed_run_roll.py) require at least 1 m of forward travel with alternating foot leads, three inverted frames in the roll and a recovery with at least 12 cm of pelvis rise, no late inversion and a final torso within 25° of vertical. With the longer wording, KayKit at seed 1051 had zero inverted frames during the roll. Changing one instruction can affect the other parts even when their times stay fixed. Studio offers the wording as an editable **Get up and stand** preset.

## Additional motion checks

We ran Strep on the [seven historical requests](../benchmarks/kimodo-version-comparison-v1/requests.json), with seeds 11 and 22 on both characters. The 28 fitted GLBs cleared 16,348 samples at 120 Hz. On the four jump exports, peak whole-body clearance rose from 1.72–2.52 cm to 4.92–8.54 cm. Seed 11 still produced two bounces. This checks Strep alone. A direct comparison with NVIDIA needs matched motion outputs and the same target-side measurements.

## Reproduce

Use the [Mac setup](uploaded-character-motion.md#set-up), the original GLBs matching the checked-in profiles and a Godot executable. Run from the repository root with local paths.

```sh
.local/character-motion/bin/python scripts/check_prompt_floor.py /path/to/Skeleton_Minion.glb /path/to/CesiumMan.glb --godot /path/to/Godot --feet
.local/character-motion/bin/python scripts/benchmark_recovery_selection.py /path/to/Skeleton_Minion.glb /path/to/CesiumMan.glb --contacts --paired
```

The first command prints a local comparison project. In Godot, open its `preview/project.godot` and press **F5**. **Largest gap** shows the largest original support gap during the run. The two panels report the same foot at the same time. Outside estimated stance, the readout switches to whole-mesh clearance. Add `--dense` for 960 Hz. Omit `--feet` to replay the original floor comparison.

Add `--keep-keys` to the first command to apply the Godot ZIP settings to both versions and the viewer. The second command prints per-seed GLB measurements and paired scores. Use `--ground` alone to reproduce the earlier floor-only study. The input assets, model files and generated results remain local.
