# Guard, posture and timing at contact

A jab and cross played correctly in the engine while the guard exposed the palms on 121 of 127 raised-hand samples. The previous [bag experiment](bag-pilot.md) checked contact. Review at full speed also exposed an excessive bow after the cross, weak strikes and an awkward [prone start](recovery-pilot.md). Those takes remain rejected for visual quality. The edits below are review candidates on one rig. No model weights changed.

## Which way does the palm face?

The guard adjustment had aimed each thumb across the body and forward. With knuckles up, this rolled the palms toward the target. For the revised guard we aimed the palm inward and slightly back, projected the direction perpendicular to the forearm, then rolled it downward through extension. The wrists move a few degrees in guard and straighten at contact. We also reduced shoulder protraction at rest, retimed the hip turn and brought the torso back earlier.

Run the [orientation probe](../scripts/strike_guard_probe.py) with local comparison rigs. The last animation should strike toward world +Z with +Y up, anatomical left along +X and palms down in the reference T-pose.

```sh
python scripts/strike_guard_probe.py previous.glb revised.glb
```

For each unique stored key time, transform the reference hand's axes into the current pose using the current world rotation times the transpose of the reference world rotation. Knuckles point along +X on the left and −X on the right, and palms point along −Y on both sides before this transform. Count a hand as raised when its transformed knuckle axis has Y above 0.70. For those samples, count exposed palms when Z exceeds 0.70 and inward palms when the component toward the opposite side exceeds 0.70. These independent tests do not check hand height. Shoulder and head pitch use the angle from vertical to the pelvis-to-joint vector projected into the YZ plane. Shoulders use the midpoint of the two upper-arm origins.

| Jab and cross, 150 keys per clip | Previous | Revised |
| --- | ---: | ---: |
| Exposed / raised hands | 121 / 127 | 0 / 267 |
| Inward / raised hands | 4 / 127 | 266 / 267 |
| Median / maximum shoulder pitch | 9.83° / 38.05° | 8.22° / 25.79° |
| Median / maximum head pitch | 5.67° / 31.48° | 1.46° / 19.51° |

These are key counts. Nonuniform key spacing changes their meaning. A guard may also be open by design. A turning kick needs a moving reference to evaluate palm direction during the turn. Do not apply a fixed-axis pitch threshold to prone poses or a sprint.

## Does the strike slow down before it lands?

We reconstructed the moving skin and the cylinder used in the full-speed comparison at 1,440 Hz, including the authored hit times. The numbers below estimate how fast the first touching skin point approaches the bag along its surface normal. Sampling rate, target placement and animation interpolation affect the estimate. The bag has 45 kg mass, a 53,000 N/m spring and 230 N·s/m damping.

| Strike | Previous | Revised |
| --- | ---: | ---: |
| Jab | 1.79 m/s | 3.50 m/s |
| Cross | 2.96 m/s | 5.26 m/s |
| Turning back kick | 2.71 m/s | 4.79 m/s |

The punches used identical placement. The revised kick extended farther, so we moved the bag 67 mm forward and 7 mm toward −X. At the old placement the new kick compressed the simulated surface by 82 mm, beyond the 40 mm visible dent limit. The old kick missed at the new placement by about 25 mm. In a separate check independent of the bag, peak forward ankle speed rose from 4.78 to 9.01 m/s using centered differences at 240 Hz. None of these measurements establish perceived power or physical force.

The revised kick has 60 Hz bag keys. The other three target tracks have 720 Hz keys. A separate 480 Hz body audit on the punch found over 2 mm of clearance across the tested nonadjacent pairs. A small gap of up to 9 mm remains between foot and deformed bag near release. The cross still starts contact with its elbow bent.

## A separate prone start

The earlier transition blended through a kneel and turned approximately 60°. The replacement draws a foot under the hips while the rear toes still support the launch. The new 106-key take at 60 Hz exits approximately straight ahead, compared with 166 keys for the earlier diagonal take. It changes direction and staging as well as duration. A 480 Hz sweep cleared the floor and 93 selected pairs. A separate check found calf and thigh overlap near the knees on frames 25.625–47.375 and 90.25–95. The obstacle timing table for the earlier take does not apply here.

The priority for the next review is perceived impact and weight transfer at game speed. All motions are local adaptations of E1, E4, G5, A10 and mirrored C27 take 2 from the [Open Motion Project at ACCAD, The Ohio State University](https://accad.osu.edu/research/motion-lab/mocap-system-and-data), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/), on a [Quaternius](https://quaternius.com/packs/universalbasecharacters.html) comparison rig. The public probe measures guard and pitch only. The recordings, edited clips, scene-specific fits and rendered comparisons remain outside this source snapshot.
