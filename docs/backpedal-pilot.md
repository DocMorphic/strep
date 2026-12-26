# Changing direction on either foot

A runner moving backwards has two exits. In the first the runner turns to face the direction of travel. In the second the runner keeps facing the same way, brakes and bursts back. The two actions share a repeating stride. A third, separate clip turns both the runner and the path around. These fitted performances are for review on a flat lane. We have no player preference results.

## Timing a switch

A backpedal step travels 1.089 m in 21 intervals at 60 Hz. We aligned and averaged steps from C7 take 2, then reflected one step to form a 42-interval cycle. Each exit starts with two keys matching the cycle. We aligned the upcoming support foot, blended local rotations, smoothed travel and solved for the ankles, knee bends and pelvis height together. The early turn blend pushed one forearm into the body. Rotating the arm away from the torso fixed the sampled overlap. The opposite exit reflects the complete performance, including turn direction.

The [Godot driver](../scripts/godot_backpedal_pilot.gd) accepts the most recent request until the next step boundary. It carries the excess time of the current render tick into the selected clip. Over 168 quarter-key phases, waiting for either foot took 173 ms at the median and 346 ms at the longest sampled wait. Waiting for the right foot alone would take 348 and 696 ms on that grid. These are animation-clock delays to the switch. Display latency and the time to perform the action are separate.

We also shortened the lead-in to the exits by two and three steps respectively. An initial shortening let forward speed rebound during braking. Smoothing longitudinal acceleration and jerk removed that surge. The final braking trajectory advanced another 1.12 m from the switch, down from 4.26 m. We measured the following events from the switch, interpolating the first threshold crossing sustained for three keys. Yaw is relative to the facing direction of the lane. Speed is the centred difference of the pelvis position along the lane.

| Event | Long lead-in | Short lead-in |
| --- | ---: | ---: |
| Chest turns 30° | 695 ms | 242 ms |
| Hips turn 30° | 920 ms | 252 ms |
| Braking lowers speed below 1.5 m/s | 1,479 ms | 379 ms |
| Pelvis reverses travel | 1,935 ms | 885 ms |

Godot 4.7.2 replayed both actions from 168 phases at 30, 60, 90 and 144 updates per second. All 1,344 requests selected the expected foot, exit time and travel offset. With 240 Hz import and animation optimisation disabled, the 120 Hz readback of 14 bone transforms agreed with the GLBs to within 0.002 mm and 0.00011° on this rig. Ground contact remains approximate. For example, the lowest near-floor vertex briefly moved at about 0.8 m/s at a turn release when sampled at 240 Hz. Sampled clearance cannot establish collision safety.

## A learned trajectory still lost foot contact

We asked a separate offline question. Given four known poses at either end of a 350 ms gap, can a model recover the positions of the waist between them? The [experiment](../scripts/waist_trajectory_pilot.py) uses the centre of four waist markers. A cubic Hermite curve connects the endpoints using slopes fitted separately on either side. A ridge regression predicts the error of this curve at the 20 interior keys using endpoint positions and slopes of ten markers. Both endpoints remain unchanged. The model requires future motion.

We fit on 349 overlapping windows from 20 recordings and their reflections. We excluded one duplicate and one take had no eligible windows. All 202 test windows came from seven other complete recordings. We weighted takes equally. The recordings were available for separate animation work and may share a performer. The counts do not represent independent trials.

| Mean 3D error | Linear | Cubic Hermite | Learned correction |
| --- | ---: | ---: | ---: |
| Plant and reverse | 39.6 mm | 35.3 mm | 20.4 mm |
| Backpedal to turn | 43.4 mm | 36.0 mm | 21.2 mm |
| Brake and drive | 41.4 mm | 32.6 mm | 17.6 mm |
| Right 135° turn | 48.1 mm | 36.9 mm | 21.8 mm |
| Start running | 23.2 mm | 17.6 mm | 14.3 mm |
| Hop | 43.9 mm | 27.4 mm | 28.4 mm |
| Jump | 64.7 mm | 32.0 mm | 39.8 mm |
| Mean across takes | 43.5 mm | 31.1 mm | 23.4 mm |

The correction cleared the preselected criteria for a separate engine check. It improved the mean by at least 10% against the better aggregate baseline, won on each of the three direction changes and reduced the average per-take 95th percentile from 90.0 to 63.1 mm. It lost to cubic interpolation on both aerial motions.

**We rejected direct application to the character.** In 116 overlapping windows within five fitted clips, we applied each prediction error as a world translation while retaining the fitted rotations. With the original poses, no window went below the floor at 60 Hz. The counts were 69 for linear, 61 for cubic and 72 for the learned correction. On the braking take, the learned correction reduced mean position error to 17.1 mm but raised 95th percentile horizontal speed of the supporting sole from 0.031 to 0.303 m/s. This test assumes access to the original pose and marker-to-rig offsets. It measures sensitivity to translation errors. The model cannot fill an entire missing pose. No learned edits entered the player or production.

## Reproduction and limits

The [ACCAD Open Motion Project at The Ohio State University](https://accad.osu.edu/research/motion-lab/mocap-system-and-data) provides [Male 2 Running](https://accad.osu.edu/sites/accad.osu.edu/files/Male2Running_c3d.zip) under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). The study adapted C7 take 2, C9, C10 and C16 with marker repairs, retargeting, contact fitting, mirroring and edits to poses and timing. C18 and C19 supplied the aerial checks. The [Quaternius character](https://quaternius.com/packs/universalbasecharacters.html) is CC0. Raw recordings, character, fitted animations, weights and editor project stay separate.

With NumPy and c3d 0.6.0 installed, run the marker comparison from the repository root. The program checks the archive hash before using its take order.

```sh
python scripts/waist_trajectory_pilot.py /path/to/Male2Running_c3d.zip
```

For the driver, copy both Godot backpedal scripts to the root of an empty Godot project and run the [synthetic regression](../scripts/godot_backpedal_pilot_check.gd) with the editor binary. Look for the success line and no script errors.

```sh
godot --headless --path . --quit-after 10 --script res://godot_backpedal_pilot_check.gd
```

For fitted clips, supply a dedicated AnimationPlayer with a Run library containing loop, turn, turnL, drive and driveL. Use non-looping clips on a common rig, no mixer transitions and a +Z travel axis. After adding the player to the tree, call `attach(player, step_m)`, then `advance(delta)` on each update. Call `choose("turn")` or `choose("drive")` to queue an exit and `choose("")` to cancel. Add `travel` to the parent’s initial Z position once per update. The pelvis provides the motion within each clip. Both exits finish moving and need a subsequent locomotion state. The pilot has no navigation, terrain solver or production integration.
