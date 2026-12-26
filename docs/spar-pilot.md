# Testing a dodge against both passes of a kick

A defender can clear the outgoing kick and still rise into the returning shin. In one paired motion, starting 33 ms later produced exactly that result. A test that watched only the foot near maximum extension would have missed it. The [Godot timing pilot](../scripts/godot_spar_pilot.gd) uses both actors' recorded motion and the outcome of an offline surface check for each launch time.

This study uses two edited pairs on one mannequin. It changes no generator weights, gameplay defaults or release decisions. All distances refer to the unpadded skin. A glove hitting a guard would count as contact under this rule. The study cannot infer damage, force or the effectiveness of a block.

## What moved

We paired a mirrored E21 duck and lateral recovery with a G8 turning kick. Changes included a deeper drop, a lead guard, gaze, a planted pivot, and a higher path for the entire striking leg. We paired an E10 sidestep with an E1 jab and retraction. A preliminary jab crossed its own upper arm and chest during guard entry. We changed the forearm path and retested the entire motion. The smallest checked wrist to upper arm gap on that attacker exceeded 29 mm.

At the original timing, the foot missed the head by 13.49–13.50 mm. The returning shin missed the forearm by 42.27–42.28 mm. In the jab, the closest pair was hand to hand at 12.08–12.10 mm, with 83.87–83.89 mm between striking hand and head. Holding each defender in the opening pose instead produced one head intersection episode per attack. In the jab the guard was crossed first. These counterfactuals let the attack continue through the stationary body.

Each skinned surface had 8,483 vertices and 14,318 triangles. We sampled linear translations and quaternion interpolation at 240 Hz, tested triangle distances and intersections, and bounded interpolation between samples. For each pair of swept triangles, a separating projection of their vertex chords gives a lower bound. We subtract both actors' chord errors using kinematic second derivative bounds, then subdivide unresolved intervals. These floating point bounds apply to the exported tracks. Compression, clothing, scale and changes to either path warrant new measurements.

No crossings between non-neighboring region labels remained in the four sampled self checks. Folds and local overlaps persist at joints, faces and closed fists. The right pivot patch moved up to about 11 mm. Small gaps, especially under 2 mm in shifted cases, leave little tolerance for runtime changes.

## Check the whole motion

Let t be the attack frame at 60 Hz. For each integer delay from −12 to +32, sample the defender at t minus delay, clamped to its clip. Also test a frozen guard. The trial set has 92 cases. A positive delay means the defender is late.

| Action | Delay ticks with clearance | Contacts out of 46 | Frozen head overlap at 60 Hz frame positions |
| --- | --- | --- | --- |
| Duck and step | −3 through +1 | 41 | 42.25 through 43.75 |
| Sidestep | −12 through +2 | 31 | 38.75 through 44.00 |

At delays +2 through +5 the roundhouse had sampled contact only on the return. At +6 a brief head contact at frame 41.25 fell between 120 Hz samples. That grid first registered a torso intersection at 57, 262.5 ms later.

| Sampling frequency | Contacts misclassified as clear | First episode skipped but a later one found |
| --- | ---: | ---: |
| 30 Hz | 5 | 10 |
| 60 Hz | 4 | 3 |
| 120 Hz | 0 | 1 |

All grids started at zero. Counts are relative to the 240 Hz samples. For all 20 clear cases we separately checked the intervening intervals. For contact cases we checked separation up to the preview stop, one 60 Hz tick before the first sampled contact. Actual contact onset may be earlier than its first positive sample.

## Give the player time to act

The original defender already moves when the attack begins. We held the opening pose until input, then played the defender's first 24 intervals in 12. The curve starts at rest, advances fastest during quiet preparation, and rejoins the recording with speed one. It preserves the authored speed through the near miss and recovery. Over seven tracked joints the new opening stayed below the full clip's peak speed and acceleration. Some early accelerations increased. The sidestep pelvis reached about 8.5 versus 4.1 m/s² in the opening, measured by second differences at 60 Hz.

The player can trigger on ticks 0 through 22 after the cue. Launch on tick 12 restores the original timing from frame 24 onward. Earlier taps can optionally queue until tick 12. An input between ticks rounds up. The time limit keeps every compressed opening within defender frames 0–24 and attacker frames 0–34. Across *all* combinations of these poses the two surfaces were separated along world Z by at least 105.74 mm for the kick and 29.43 mm for the jab. The remainder uses the measured delay table. No input keeps the defender still. The timing task uses a visible cue and the game clock, with no measurement of hardware latency.

The local Godot 4.7.2 project passed 96 combinations of input, assist and action. Replaying those input ticks at nine update rates from 24 to 240 Hz gave the same 864 endpoints. In both clips, 14 joint positions per actor at 240 Hz agreed with source interpolation to within 0.0014 mm. This comparison checks import and playback at those samples. It does not bound every vertex between frames.

## Can an early heel signal predict the encounter?

We held out all seven raw roundhouse takes and fit on 15 other kicks from the same performer. On the first heel rise of at least 18 cm we used only observations through that key. The target was time to closest approach of that heel to a fixed point during the next second. The point was the opening head center from the paired scene. Several other kicks passed far from it. All seven triggered.

| Forecast | Mean absolute error | Worst error |
| --- | ---: | ---: |
| Median training delay of 17 ticks | 54.76 ms | 100 ms |
| Constant velocity from four observations | 131.81 ms | 232 ms |
| Ridge on distance, speed, closing speed and knee rise | 60.12 ms | 129.01 ms |

The [ridge experiment](../scripts/heel_forecast_pilot.py) beat the median on four takes but lost on mean error. On the edited G8 clip the actual closest heel came 95.8 ms **after** the first frozen head intersection with the foot. Even perfect prediction of that proxy would have timed the wrong event. The pilot uses the measured table. The forecast remains an isolated negative result. G8 and its edits share a performance. This development split provides no evidence of transfer to unseen performers or of improved animation quality.

## Run the isolated tests

Copy both spar scripts to the root of a fresh Godot 4.7 project. From there, run the [synthetic regression](../scripts/godot_spar_pilot_check.gd) with an editor build. Check for the success line with 432 cases and no errors.

```sh
godot --headless --path . --quit-after 10 --script res://godot_spar_pilot_check.gd
```

For custom playback, bind an audited pair of equal-length 60 Hz clips. Call `setup(last_frame, rows)` once. Each row has an integer `lag`, a `first` contact frame on the quarter-frame grid and a `stop` one frame earlier. Use −1 for both times on clear rows. Provide every lag from −12 to +10 and 130 for a stationary defender. The pilot requires a clear zero-delay row, a contact for the frozen case, and no stops before frame 34. Additional delays up to +32 are accepted for the offline study. The host must verify that the table matches both assets and that the compressed section is clear. The driver validates the table format only.

Call `restart(wait_frames, buffer_early)`, `advance(delta_seconds)` and `tap()` on the same simulation clock. Check return values and seek both animations manually at `attack / 60` and `defense / 60`. On `ended`, a negative `outcome.first` denotes a clean escape.

Run `python -m pytest -q tests/test_heel_forecast_pilot.py` from the repository root with NumPy and pytest installed. The tests use synthetic 60 Hz positions in metres, Y up. We also verified that the implementation reproduced the frozen study predictions locally. The recordings, contact maps, Godot project and rendered evidence are local study outputs excluded from this source snapshot.

Adapted E21, G8, E10 and E1 from the [Open Motion Project at ACCAD, The Ohio State University](https://accad.osu.edu/research/motion-lab/mocap-system-and-data), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). [Quaternius Universal Base Characters](https://quaternius.com/packs/universalbasecharacters.html), CC0.
