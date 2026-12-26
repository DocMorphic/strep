# Testing contact against a moving bag

A two-punch combination can land twice on one target and miss the second punch on a lighter one. We reproduced that difference with a fitted animation and a hanging cylinder in Godot 4.7.2. **The starting distance mattered enough to rule out playing this clip unchanged at arbitrary ranges.** These are development results on two performances. We have no player judgments for them.

## The same animation against three targets

For the combination, we joined a left jab to a right cross, repaired short marker gaps and adjusted the guard, stance, elbow extension, wrist rotation and gaze. A separate turning kick needed ankle clearance during the crossover and a planted-foot pivot. Both use a closed hand pose. We sampled the imported skeleton and reconstructed the skinned hand or foot patches at 240 Hz. The [Godot pilot](../scripts/godot_bag_pilot.gd) integrates the bag at 720 Hz with linear interpolation between patch samples. The character animation is fixed throughout each row of this comparison.

| Motion | Mass | Placement | Contacts | Peak centre displacement | Peak compression |
| --- | ---: | --- | --- | ---: | ---: |
| Jab and cross | 45 kg | Fitted | Jab, cross | 45.0 cm | 31.1 mm |
| Jab and cross | 22 kg | Fitted | Jab | 30.9 cm | 16.6 mm |
| Jab and cross | 45 kg | 27.5 cm farther | None | 0 | 0 |
| Turning back kick | 45 kg | Fitted | Heel | 37.2 cm | 34.0 mm |
| Turning back kick | 22 kg | Fitted | Heel | 52.9 cm | 28.8 mm |
| Turning back kick | 45 kg | 27.5 cm farther | None | 0 | 0 |

The lighter bag moved away faster after the jab. With no second hit, its peak displacement was smaller. Nine update rates from 24 to 240 Hz gave the same events and final bag state as the 720 Hz run in all six setups. Against an independent calculation on the GLB over each clip, the largest centre error was 0.023 mm or less. Fourteen sampled bone origins agreed to within 0.002 mm. These comparisons concern numerical agreement on one machine.

The bag is a damped pendulum with a fixed pivot 1.68 m above its centre. It has a radius of 19 cm and a height of 1.15 m. The deepest point in each patch drives a unilateral spring with velocity damping. A local Gaussian dent has a 75 mm standard deviation and a 40 mm display limit. In the 45 kg replays, raising the bag and dent sampling rate from 60 to 720 Hz reduced the largest estimated opening during contact from 9.7 to 1.6 mm or less. The high-rate check sampled the moving skin and nearby triangle interiors at 1,440 Hz. A local gap estimate cannot certify exact surface contact. The bag has no axial spin, free chain, cap response or feedback into the fighter. Its parameters are illustrative. No forces were measured.

## Where the fixed motion broke down

We moved the initial bag position from −30 through +30 mm in 1 mm steps at 22, 30, 35, 40 and 45 kg. This made 610 perturbations of two motions. At 45 kg, only **7 of 61** distances let both punches land in sequence with compression at most 40 mm. Those offsets ran from −5 through +1 mm. The kick passed at 40 of 61 distances. These counts depend on the chosen grid, model and limits.

We then tested a [geometric reach adjustment](../scripts/bag_reach_pilot.py) for the punches. At each authored strike window, a smooth ramp moves the wrist goal by the initial change in target distance. The shoulder lies on the intersection of two spheres centred on the clavicle base and wrist goal. Swinging the forearm and upper arm together preserves elbow bend while keeping the hand's world orientation. Footwork remains unchanged. This assumes a known initial displacement and uses no future bag motion or mass.

At ±5, 10, 20 and 30 mm across the five masses, we required the contact sequence at the original placement for each mass, including any miss, and a requested dent within the 40 mm display limit. The visual dent uses 1.05 times compression. The unmodified combination matched in 10 of 40 cases. The adjustment matched in all 40. Peak compression stayed within 0.18 mm of each reference. **All four shortened motions failed the self-contact check.** The rear arm crossed the torso during preparation. This disqualified the 20 corresponding mass and distance combinations. The four lengthened motions had no sampled intersections in the tested regions. None of the adjustments went into playback.

The check used 240 Hz samples of selected arm versus torso, arm versus arm and leg versus leg triangles, excluding the shoulder seam and mixed boundaries. Eight ambiguous time intervals near cross entry at 40 kg resolved at 960 Hz. On the original combination, the near-ground contact patch moved by up to 13 mm during a pivot. The checks leave uncertainty between samples and around joint seams.

## Does the contact patch need a learned model?

On this particular character, three bones contribute to the foot. A separate ridge fit estimated 400 right-foot points from shin and toe transforms expressed in the foot frame. We fit 845 poses from seven other kick recordings. The held-out back kick was already familiar from animation work. All takes share the actor, rig and fitting process.

On 71 correlated samples within 100 mm of the bag at 480 Hz, mean absolute distance error was 0.958 mm with a rigid foot, 0.927 mm with a separate toe segment and below 0.001 mm with the fit. All methods identified the same 27 contact samples. The fitted function effectively recovered this rig's linear blend skinning. The demo uses direct skinning. This test offers no evidence of improved animation quality or transfer to a different character.

## Running the isolated checks

Copy both Godot scripts into the root of a fresh Godot 4.7 project. With the editor binary, run the [synthetic regression](../scripts/godot_bag_pilot_check.gd) from that directory. Check for the success line and no script errors. The test covers 30 timing cases and a short glancing pulse between render frames.

```sh
godot --headless --path . --quit-after 10 --script res://godot_bag_pilot_check.gd
```

For custom input, register each patch once with `add_patch(label, samples)`. Supply an array of equally sized PackedVector3Array values in world metres with Y up, one per 240 Hz instant. Keep the points in a consistent order and the samples immutable. All patches need the same duration. Call `restart(rest_center, mass_kg)` before playback, then `advance(delta_seconds)` with bounded updates of at most one second. Check each return value. The final patch pose holds after the last input. Read the centre, axis, local contact, depth and hit list on the same simulation tick. The driver models shallow side-wall contacts only. The visual examples are local study outputs, excluded from the repository.

From the repository root, run `python -m pytest -q tests/test_bag_reach_pilot.py` with NumPy, SciPy and pytest installed. The tests cover the correction geometry and invalid inputs. Use independent skin checks before accepting changes to a performance.

Adapted E1, E4 and G5 from the [Open Motion Project at ACCAD, The Ohio State University](https://accad.osu.edu/research/motion-lab/mocap-system-and-data), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). [Quaternius Universal Base Characters](https://quaternius.com/packs/universalbasecharacters.html), CC0.
