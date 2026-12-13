# Can Strep produce a better animation on the developer’s character?

December 12, 2026 · Development experiments on an Apple M1 Max

**December 13 follow-up** — [Mesh fitting and Godot results](prompt-mesh-floor.md) cover the updated exporter. The measurements below describe the earlier transfer baseline.

The immediate bottleneck is how the animated mesh fits its environment. In a two-character test, a more precise final instruction produced the requested sequence on 19 of 20 seeds per character under the existing motion checks. Every one of the 160 exported character clips exceeded Strep’s proposed 1 cm floor limit. The earlier KayKit demonstration verifies timing and file preservation. A floor in the scene reveals the failure.

## Experiment 1 · What improves the recovery?

With SprongMotion-14M, run for 2 s, roll for 1.5 s, then get up for 1.5 s. Start twenty groups at seeds 1000, 1003, …, 1057. In each group generate three consecutive seeds with the original wording, then reuse the first seed with only the final instruction rewritten. Transfer each of the 80 motions to both the KayKit Skeleton Minion and CesiumMan. Both are development characters. Their scores share the same underlying motions.

| Method | KayKit passes | CesiumMan passes | Median time to generate on CPU | Median worst depth, KayKit / CesiumMan |
| --- | ---: | ---: | ---: | ---: |
| First take, “get back up” | 11/20 | 12/20 | 0.47 s | 1.04 / 0.40 m |
| All three takes per group, pooled | 38/60 | 44/60 | 1.41 s per group | 1.09 / 0.47 m |
| Select the most upright, settled ending of those three | 19/20 | 17/20 | 1.41 s per group | 1.12 / 0.45 m |
| First take, “Rise from the floor to stand upright and stay standing.” | 19/20 | 19/20 | 0.47 s | 1.04 / 0.44 m |

The pooled row gives the expected success fraction if one of the same three candidates were chosen uniformly at random. The first and selected rows reuse those candidates. The selection rule uses only the source torso’s vertical alignment over the final second and a capped end-speed penalty. CPU times include invocation and model integrity checks, excluding export, evaluation and Studio. The [replay script](../scripts/benchmark_recovery_selection.py) records the costs, hashes and measurements.

A pass means forward travel with alternating foot leads, inversion in the requested middle interval, and a return to upright without a late inversion. We reused the [earlier thresholds](../scripts/benchmark_timed_run_roll.py) and evaluated 100 stored poses at 20 fps. These proxies can accept a poor-looking tumble. The rewritten prompt recovered eight previously failing cases on KayKit and seven on CesiumMan, with no regressions under that score. The two remaining failures occurred on different seeds. We have one task and one rewrite, so the next test should vary recovery type, language and character proportions. An explicit final pose is a cheap control worth testing before spending extra inference time.

For the separate geometry check, we decoded the final GLB and measured every skinned vertex against a horizontal floor at y = 0 for each sampled pose. The best observed peak depth in the three-take pool was 41 cm on KayKit and 18 cm on CesiumMan. Even a perfect selector restricted to these samples could not meet the floor target. This finding applies to the tested clips and plane.

## Experiment 2 · Can a developer replace just the roll?

Use the [five-second seed 27 example](uploaded-character-motion.md) and change only “Do a forward roll.” to “Do a sideways roll to the left.” Keep both inputs and append a separate experimental output for each method. The native decoder checks all 41 skin bones at 101 keys and 100 midpoints. Godot 4.7.2 imports the assets and evaluates bone positions at 40 Hz, including the two endpoints.

| Method | Peak change during run in Godot | Peak change during recovery in Godot | Peak joint speed during exit, native keys |
| --- | ---: | ---: | ---: |
| Regenerate timeline | 28.3 cm | 146.2 cm | 8.08 m/s |
| Keep the run and blend inside the roll | 0 | 146.2 cm | 8.08 m/s |
| Preserve both sides with a weighted blend | 0 in native replay | 0 in native replay | 20.34 m/s |
| Preserve both sides and interpolate directly into recovery | 0 | 0 | 10.28 m/s |

The fourth method keeps the outer intervals plus one guard key on each side. It blends from the old motion into the new one and interpolates back to the recovery over the final 0.45 s of the roll. Local rotations use shortest-arc interpolation. The middle half-second is identical to the new take. The most displaced bone in the middle action moved 1.19 m compared with the original in Godot. This establishes edit locality. Directional correctness and visual quality still require review. The previous 17 cm figure measured only 18 mapped bones on the original run keys, omitting helpers and the boundary.

### Why lifting the hip is insufficient

The original character’s lowest sampled mesh vertex reached 1.173 m below the floor at 2.883 s on a 120 Hz grid. The deepest vertex belonged to the head. At 2.875 s, Godot’s imported weights and bone matrices independently put the head joint 0.295 m below the floor and the lowest skin vertex 1.163 m below it. The two-sided interpolation still reached 0.882 m of penetration on the 120 Hz grid. These are sample measurements using CPU skinning. The engine check evaluated vertices at one instant and bone positions throughout.

As a diagnostic, suppose a grounded roll had to keep its lowest point between 1 cm below and 3 cm above the floor throughout the middle interval, using only translation. Translation preserves the vertical distance from hip to lowest vertex. In the original clip that distance changed from 0.994 m to 1.148 m between 2.800 and 2.8083 s. The allowed band can absorb only 4 cm. The hip would need at least **13.66 m/s** of vertical speed somewhere in that interval, versus the original roll’s sampled peak of **0.72 m/s**. Allowing airborne phases changes the assumption. This calculation motivates changing the pose and the support sequence together.

Exact locks also preserve existing defects. The original run reached 11.0 cm below the plane and the recovery 7.6 cm. Before accepting a lock, identify where the requested ground contacts conflict with the original animation. When a conflict occurs, show the animator the minimal interval that needs revision.

## Replay

Set up the [Mac character backend](uploaded-character-motion.md). Supply the original character files separately. The second command takes the two five-second GLBs exported with the exact prompts above and writes three variants and their measurements to a fresh directory.

```sh
.local/character-motion/bin/python scripts/benchmark_recovery_selection.py /path/to/Skeleton_Minion.glb /path/to/CesiumMan.glb
.local/character-motion/bin/python scripts/benchmark_locked_edit.py --original original.glb --edited edited.glb --output reports/local-lock-study
```

For engine replay, use an empty Godot project with the two inputs named `original.glb` and `edited.glb` and the generated `prefix.glb` and `bridge.glb`. Copy the [Godot probe](../scripts/godot_locked_edit_probe.gd) to the project root. With that project as the working directory, run `godot --headless --editor --import` and then `godot --headless --script res://godot_locked_edit_probe.gd`. The process prints its measured drift and fails if the protected intervals change or the edited interval remains identical. The diagnostic files contain the reference motion and geometry failures. They are research outputs.

See [the NVIDIA comparison and research priorities](nvidia-motion-comparison.md) for the competitive evaluation.
