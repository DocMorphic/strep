# Running across a gap to a higher landing

The same run, jump and walk can land on four different levels. In this study the landing deck starts **1.84 m** beyond the launch edge. A simple cubic lift kept the character above the destination. Refitting the push-off, flight and landing also brought the estimated body path closer to a gravity arc. The improvement grew with the height of the step.

These are four discrete adaptations of one capture. The measured result concerns the main flight. The short running step still has a weak gravity fit, and the game feel awaits player review.

## How to compare the motion

The source is C19, run to jump to walk. We used the original level-ground retarget as a negative control. On a 38 cm rise its leading foot entered the deck by frame 55.3125 and sampled penetration reached 374 mm by 63.5. We then made a revised level clip, correcting deep knee and arm crossings and reducing foot movement. This revised clip is the starting point for the height comparison.

**Cubic lift** adds a vertical offset of h × u²(3 − 2u) to every joint in the revised level take. Here h is the rise in metres and u advances from zero to one over keys 24–63 at 60 Hz. This reaches the right height with zero added speed at either end. Gravity during flight provides an independent reason to prefer a different path.

**Full body** gives the pelvis a deeper preload at higher rises. Its initial vertical offset changes at a constant rate through the main flight, with smooth transitions on either side. The solver penalizes changes in horizontal velocity and deviation from gravity in a weighted body centroid. Stance targets stay on the appropriate deck. In the air we ease each ankle into the new height before planting, solve both legs and penalize sudden changes in knee rotation. The first version snapped into near extension before contact and folded the right elbow into the upper arm. We revised the ankle paths, eased leg extension, reduced elbow flexion and smoothed the shoulder rotation. An exploratory 76 cm rise needed more upward speed and had sharper knee motion. We kept it out of the comparison.

To measure the result, fit initial position and velocity by least squares with fixed acceleration (0, −9.81, 0) m/s². Report the root mean square of 3D position differences over the same 0.65 seconds for every take. The [flight probe](../scripts/ledge_flight_probe.py) estimates the centroid using weights on the head, pelvis, shoulders and limb segments. The solver used a related estimate, so we also tested the centre of volume of the largest closed skinned surface, assuming uniform density.

| Rise | Segment RMS at 240 Hz, cubic → full body | Volume RMS at 480 Hz, cubic → full body | Worst foot excursion after fitting |
| --- | ---: | ---: | ---: |
| 0 cm | 1.89 → 1.89 mm | 5.59 → 5.59 mm | 5.12 mm |
| 18 cm | 6.87 → 2.01 mm | 9.08 → 5.72 mm | 5.04 mm |
| 38 cm | 14.44 → 2.22 mm | 15.81 → 5.86 mm | 4.94 mm |
| 58 cm | 22.10 → 2.52 mm | 23.11 → 6.00 mm | 4.66 mm |

The segment fit uses 157 samples per trajectory. The volume estimate is sensitive to changing skin volume, local folds and unknown mass distribution. The short approach step lasts only about 79 ms. At 38 cm a free quadratic on the volume centroid gave vertical acceleration of −2.90 m/s² on that step and −10.15 m/s² during the main jump. The main-flight improvement alone cannot establish realistic loading, balance or forces.

## Contact and engine checks

The two decks occupy Z ≤ 1.86 m and Z ≥ 3.70 m. At a 38 cm rise the left foot leaves a 10 mm band around the launch deck at about key 24.17. Both feet reenter the band above the landing deck around 62.91. Knee flexion then increases from 49.5° to 98.3° on the left and 44.6° to 90.9° on the right. The motion continues into a walk.

- We tracked the lowest foot material point across each 480 Hz step before reselecting it. The largest accumulated horizontal displacement from stance start fell from 22.12 mm on the original level export to 4.94 mm on the 38 cm adaptation. Using a 12 mm band gives 8.79 mm. Following each fixed vertex through its continuous stay in the 10 mm band gives 13.29 mm. Pivots contribute to these measurements.
- Under native interpolation every fitted export retained a positive gap from both platform solids. The smallest lower bound was 4.37 mm. The 38 cm jump cleared the vertical face by at least 275.91 mm. The floor margin means the feet never literally meet the deck.
- We checked 93 selected self-contact pairs using swept triangles and skin interpolation bounds. A close pass between the feet required 3,840 Hz refinement over keys 107.25–107.375. The refined gap was at least 2.04 mm across the four exports. Neighboring joint folds and intersections within regions remain.
- The standalone Godot 4.7.2 comparison uses the same camera and clock for both panels. A fresh import replayed all four heights at 240 Hz, 589 poses per character per height. All 65 bone origins agreed with the respective GLB trajectories within 0.0023 mm over 4,712 character samples. This test caught a draft scoring error where the reference used quintic easing while playback used cubic. The corrected cubic values above agree with both Godot and the separate geometry audit.

To run the comparison with matching Y-up, metre-scale GLBs on the comparison rig, put the intended take last in each animation list. Use the same timeline on both sides. The CLI measures flight only. The development snapshot excludes recordings, rigs, generated GLBs, player and local scene.

```sh
python scripts/ledge_flight_probe.py jump0.glb jump38.glb 0.38 --first 24 --last 63
```

## Did the heel estimator transfer to jumps?

We refit the [skip experiment's](stride-pilot.md) three estimators with **only** 12,573 valid rows from A1–A12. Those takes include standing, reaching, lifting, crouching and crawling. We excluded all running, jumping, hopping and skipping motions from the new fit. C18 and C19 had appeared in training for the older experiment. We reused no weights. This is a new split of familiar recordings from one performer.

| Held-out motion | Scored samples | Mean absolute heel height error, offset | Rigid template | Ridge |
| --- | ---: | ---: | ---: | ---: |
| C18 hop | 484 | 12.06 mm | 11.97 mm | 16.08 mm |
| C19 jump | 371 | 11.37 mm | 11.25 mm | 15.25 mm |

Ridge failed all six comparisons under the previous decision rule. Each take required at least 10% lower height error, no higher 95th percentile and at most 5% worse mean 3D error relative to the best simple reference for that metric. A second decoder and estimator implementation reproduced all 18 summary values within 0.000001 mm. The [transfer probe](../scripts/ledge_heel_probe.py) excludes missing markers and all-zero sentinels. Unobserved heels cannot be scored. The experiment did not change any key in the clips. There was no generative post-training or production integration.

```sh
python -m pip install numpy==2.2.6 c3d==0.6.0
python scripts/ledge_heel_probe.py path/to/Male2General_c3d.zip path/to/Male2Running_c3d.zip
```

Motion adapted from the [Open Motion Project at ACCAD, The Ohio State University](https://accad.osu.edu/research/motion-lab/mocap-system-and-data), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). The comparison rig uses [Universal Base Characters by Quaternius](https://quaternius.com/packs/universalbasecharacters.html), CC0.
