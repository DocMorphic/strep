# Fitting generated motion to the uploaded character

December 13, 2026 · Apple M1 Max · SprongMotion-14M · Godot 4.7.2

The [foot contact follow-up](prompt-foot-contact.md) measures sliding, missed support and jump clearance. The commands below retain the original floor-only comparison.

In the [five-second example](uploaded-character-motion.md#timing-individual-movements), the Skeleton Minion's skull went through the floor even while the hips were above ground. A shorter character can have a larger head, so scaling travel by leg length alone misses how much room the character needs to turn over.

Studio now applies a [mesh fitting step](../scripts/prompt_mesh_floor.py) to single-prompt and timed 3D exports. It works after motion generation and retargeting. The model weights, 2D workflow and existing animations stay unchanged.

## Before and after in Godot

We generated one timeline at seed 27. “Run forward.” lasts 2 s, “Do a forward roll.” lasts 1.5 s and “Get back up and stand.” lasts 1.5 s. Each character received the same source motion twice, with the fit disabled and enabled. A clean Godot editor import used default animation settings for each version.

The [Godot probe](../scripts/godot_prompt_floor_probe.gd) seeks the imported AnimationPlayer and applies the skeleton transforms, inverse binds and skin weights to every imported vertex on the CPU. At 960 Hz, including both endpoints, each clip has 4,801 samples. These measurements use world Y = 0.

| What we measured | KayKit Skeleton Minion | CesiumMan |
| --- | ---: | ---: |
| Vertices per pose | 4,858 | 3,273 |
| Deepest point before | 1.174 m below | 0.469 m below |
| Lowest point after | 2.67 mm above | 0.97 mm above |
| Samples below ground, before → after | 2,962 → 0 | 4,741 → 0 |
| Median clearance after | 8.02 mm | 6.61 mm |
| Largest clearance after | 50.03 mm | 49.48 mm |
| Longest stretch over 3 cm after | 37 samples (39 ms) | 32 samples (33 ms) |
| Run distance, both versions | 2.958 m | 4.257 m |
| First inversion, before → after | 2.503 → 2.368 s | 2.647 → 2.567 s |
| Pelvis rise during recovery after | 0.188 m | 0.213 m |
| Peak vertical hip speed, before → after | 0.78 → 3.33 m/s | 1.13 → 2.00 m/s |

Both animations lasted 5.000 s. The head passed below the hips only during the requested roll. Both corrected clips also cleared the floor at 120 Hz. Studio downloads matched all generated translation, rotation and time values used in the test. The browser retained 95 original KayKit animations and one original CesiumMan animation.

## How the fit works

1. Precompute how each vertex depends on the Y rows of the joint transforms. Include rigid attachments, helpers and partial weights outside the hips. Stop if fixed geometry is below ground and cannot follow the hips.
2. Find deep dips where the vertical distance from the hips to the lowest surface changes quickly. Smooth local rotations there and distribute poses within that part of the timeline according to how fast the required support height changes. The maximum shifts in source pose time were 182 ms on KayKit and 76 ms on CesiumMan. The authored part boundaries stay fixed.
3. Solve for vertical hip adjustments at the original 20 Hz keys. A quadratic penalty limits excess height and abrupt changes. Check constraints at 240 Hz for both glTF interpolation and a simulated 30 Hz import. A 6 mm margin accounts for precision and key reduction. Allow small downward corrections near the floor during a refitted dip. Preserve the final held pose and horizontal hip keys. Engine key reduction can still move intermediate horizontal positions by a few millimetres.
4. Reopen the GLB and check the original payload, animation library, pose matrices and sampled surface heights before publishing. The local receipt includes the vertex count, lift, lowering, retiming and lowest sampled height.

## Broader development check

We repeated the [80-motion study](character-motion-research.md) on the same two characters. All 160 original exports exceeded 1 cm of penetration on their stored poses. All 160 fitted GLBs cleared the plane at all 1,201 samples per clip at 240 Hz. The smallest measured clearance was 5.69 mm. The existing run, inversion and recovery checks passed together on 125 of 160 exports, up from 120. Five improved and none lost a previous pass. The 35 remaining failures demonstrate why a floor check alone cannot certify the action.

Only the two examples in the table received the dense Godot replay. The broader check covers shared source motions on development rigs. It does not establish results on unseen rigs or other actions. The fit assumes a flat floor. Brief gaps remain, and the measurements do not certify continuous contact, planted feet, balance, self-collision or support on stairs or props.

## Reproduce

Use the [Mac setup](uploaded-character-motion.md#set-up), the original KayKit Skeleton Minion and CesiumMan files matching the repository profiles, and a Godot executable. Run from the repository root. Replace the three example paths with local paths.

```sh
.local/character-motion/bin/python scripts/check_prompt_floor.py /path/to/Skeleton_Minion.glb /path/to/CesiumMan.glb --godot /path/to/Godot --dense
```

The command creates fresh projects under `reports/` and checks playback, file hashes, the run distance, inversion interval, recovery rise and corrected floor clearance. Omit `--dense` for the faster 120 Hz check.

Open the printed `preview/project.godot` in Godot and press **F5**. The [comparison viewer](../scripts/godot_prompt_floor_preview.gd) starts at the deepest original dip. Choose **Restart** to play from the beginning, **Space** to pause and the arrow keys to step. Switch characters with the buttons above the two panels. The height readouts use the saved measurements from the matching GLBs.

To rerun the larger GLB study, use the following command. Omitting `--ground` reproduces the original transfer baseline.

```sh
.local/character-motion/bin/python scripts/benchmark_recovery_selection.py /path/to/Skeleton_Minion.glb /path/to/CesiumMan.glb --ground
```
