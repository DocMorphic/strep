# Leaving a moving skip on either foot

A character skipping at 2.45 m/s can start slowing down sooner if the game has an exit for either lead foot. In this experiment a second exit cut the average wait to start the exit animation from **692 to 342 ms**. The resulting stop still takes too long for a quick dodge. Even with the extra exit the pelvis travelled another **5.62 m on average** after the request.

The [Godot scheduler](../scripts/godot_stride_pilot.gd) and [heel reconstruction experiment](../scripts/stride_heel_probe.py) run independently. The source snapshot excludes the captures, local player, Godot scene and derived animations. This is a fixed-path development study. It has no production controller, generative model update or player acceptance result.

## How long does stopping take?

The two policies received the same 252 requests, one per integer tick from 147 through 398 at 60 Hz. A request on an exit tick can use it. Half of the requests got the same exit with both policies. The other half could switch 42 ticks earlier.

| Mean after request | Full cycles only | Either foot |
| --- | ---: | ---: |
| Switch to exit | 692 ms | 342 ms |
| First measured joint difference above 10 mm | 792 ms | 452 ms |
| Sustained forward speed below 0.25 m/s | 3.575 s | 3.225 s |
| Final pose | 4.258 s | 3.908 s |
| Forward pelvis displacement to final pose | 6.505 m | 5.622 m |

The worst wait to switch fell from 83 to 41 ticks. For a request at 242 the switch moved from 314 to 272, the final pose from 528 to 486, and the finish from 14.962 to 13.197 m down the lane. Each exit contains 214 more ticks of travel, slowing and settling.

To separate scheduling from movement we sampled 14 joint origins in Godot at 240 Hz. We compared them with the same indefinitely repeated cycle, including accumulated translation. The first joint more than 10 mm away crossed that threshold 6 ticks after the full-cycle switch and 7.25 ticks after the alternate switch. This threshold describes geometric divergence. We have no perceptual latency measurement. The speed test used the absolute change in forward pelvis position over the preceding 100 ms divided by 0.1 s. It stayed below 0.25 m/s from 173 ticks after either switch through the final pose.

## Playing the sequence

The main clip has 445 keys. At zero-based key 230 it matches key 146 advanced by 3.436501477 m along world Z. The repeating interval is [146, 230), with 84 ticks per cycle. The seam falls in a hop. After translation, measured endpoint skin disagreement was 0.00042 mm. A second 403-key clip shares the opening, then exits on the opposite foot. Up to key 192 the continuous skin discrepancy bound was 0.0023 mm under the native interpolation. The first alternate switch is at key 188.

1. Call `setup(146, 230, 444, 3, 3.4365014767720545)` once. Call `reset(Mode.FULL)` or `reset(Mode.HALF)` on each replay.
2. Call `advance(game_seconds)`. For an input within a long step, advance to the input time, call `press()` once and advance the remainder. The first accepted press selects the next available exit. No input takes the last full exit. Full exits occur at 230, 314 and 398. Half mode also permits 188, 272 and 356.
3. Set the actor's parent translation to `Vector3(0, 0, offset_m())` and seek to `pose() / 60.0` seconds. Display the short actor only when `alternate()` is true. Both local clips contain forward motion. Adding the extracted pelvis displacement a second time would double the travel.
4. Keep both skeletons updated, clamping each seek to its own last key. The first split-screen recording lost one actor at a switch. Seeking and updating both skeletons each frame kept both actors visible through every frame of the repeat capture.

The [standalone regression](../scripts/godot_stride_pilot_check.gd) exercises all 252 request times under both policies at nine update rates from 24 to 240 Hz. All 4,536 schedules passed, plus fractional inputs, late presses and hitches. Run from the repository root with Godot 4.7.2.

```sh
mkdir -p reports
study=$(mktemp -d "$PWD/reports/stride-check.XXXXXX")
touch "$study/project.godot"
cp scripts/godot_stride_pilot.gd scripts/godot_stride_pilot_check.gd "$study/"
godot --headless --path "$study" --script res://godot_stride_pilot_check.gd
```

A fresh local project import also passed 798 playback schedules. Across six possible exits, the 14 sampled joint origins matched the translated native clips within 0.0036 mm. Reimporting the four longer GLBs baked by the offline player matched live placement within 0.0077 mm at the same sample rate. These results concern this rig, import settings and manual seeks.

## Building the motion

We joined three 120 Hz takes, A14 stand to skip, A13 skip and A15 skip to stand. We fitted 60 Hz poses, aligned body position and heading, adjusted shoulder roll and wrist motion, curled the fingers with the swing, and allowed the head and trailing foot to turn during the settle. We solved ankle targets and leg bends together, weighting contact by the low part of each skinned foot. The opposite exit mirrors the later stop. Blending both legs without respecting support introduced about 33 mm of slide. We staggered the ankle targets over keys 193–206 and 208–221 and solved the knees again.

| Main export | Worst foot travel | Worst left knee change in angular step |
| --- | ---: | ---: |
| First fit | 169.65 mm | 6.34° |
| Revised support | 28.06 mm | 9.39° |
| Tighter flight fit | 8.29 mm | 15.93° |
| Retained after easing the knees | 11.04 mm | 5.65° |

At 480 Hz we followed the lowest foot material point for each interval, selected it again at the next sample, and measured the largest accumulated horizontal displacement from stance start. The 10 mm floor band includes pivots and touchdown. Omitting one 60 Hz key at each edge reduced the retained maximum to 2.19 mm. Following each vertex for its own continuous time in the band gave 16.76 mm. Widening the band to 12 mm gave 20.45 mm with the original rule. The first export also had a shorter ending. Several changes occurred together.

The main and short clips contain seven and six hops respectively. Each lands on the takeoff foot. The knees flexed a further 19.9–37.8° after landing in the main clip. Fitting a gravity arc to a volume centroid gave 0.52–1.50 mm RMS residual, assuming uniform density. Under the original interpolation the two skins stayed at least 5.82 mm above the floor, with at least 1.65 mm separation across 93 selected self-contact tests. Neighboring joint folds remain. The standing centroid falls outside a 10 mm support hull and inside a 12 mm one that includes the heels. No forces, friction or physical balance are established.

## Can running data help reconstruct a missing heel?

The continuous skip lacks a usable left heel throughout the selected segment. We estimated it from the ankle, toe and fifth metatarsal at each frame. A ridge regression used the triangle's three edge lengths and the vertical components of its three local axes to predict a local heel vector. The offset baseline predicts the training mean in that frame. The rigid baseline fits a mean marker template by least squares. All three used 9,848 observations from 28 unique running recordings by the same performer. All skips stayed out of fitting.

| Recording | Observable frames | Mean height error, offset | Rigid | Ridge |
| --- | ---: | ---: | ---: | ---: |
| A14 stand to skip | 544 | 12.89 mm | 12.68 mm | 4.91 mm |
| A15 skip to stand | 440 | 15.47 mm | 15.41 mm | 8.45 mm |
| A13 continuous skip, diagnostic | 27 | 25.20 mm | 25.40 mm | 20.70 mm |

Both transition tests met the preset criteria. Mean absolute height error had to improve at least 10%, the 95th percentile could not increase, and mean 3D error could grow by at most 5%, each against the best simple reference. **The real A13 gap has no ground truth.** Its 27 observable frames show a worse ridge tail at 82.56 mm. Inputs permit prediction on 425 of 749 missing frames. We used the estimator on the selected A13 segment with aligned, filtered inputs and smoothed predictions. The table measures raw, unsmoothed inputs.

We also masked entire measured windows plus eight samples of filter context at each end. Compared with fitting the same pose with the recorded heel, the learned estimate preserved the ankle and skinned foot more closely on both transitions.

| Fitting window at 120 Hz, inclusive | Keys | Mean local ankle difference, rigid → ridge | Mean surface difference, rigid → ridge |
| --- | ---: | ---: | ---: |
| A14, 220–516 | 149 | 5.08° → 2.46° | 7.40 → 4.51 mm |
| A15, 208–600 | 197 | 11.65° → 5.65° | 20.41 → 10.42 mm |

The fixed offset was slightly worse than rigid on both measures. Surface differences cover 400 left foot vertices in world space per key. On A14 the mean toe rotation error **increased** from 0.47° to 0.70°. The first-stage fits shared support annotations that can encode measured heel information. This follow-up tests conditional fit fidelity before stitching, with two temporally correlated sequences from one performer. It cannot verify the missing trajectory, player preference or performance on another character.

The marker comparison can be reproduced with the original Male2Running and Male2General C3D archives. The CLI checks their SHA-256 digests and prints the raw-marker report. The downstream fit and motion audits used local assets.

```sh
python -m pip install numpy==2.2.6 c3d==0.6.0
python scripts/stride_heel_probe.py path/to/Male2Running_c3d.zip path/to/Male2General_c3d.zip
```

Motion adapted from the [Open Motion Project at ACCAD, The Ohio State University](https://accad.osu.edu/research/motion-lab/mocap-system-and-data), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). The comparison rig uses [Universal Base Characters by Quaternius](https://quaternius.com/packs/universalbasecharacters.html), CC0.
