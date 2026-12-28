# Footwork in the step-in combination

Review of the [tracked shield take](shield-tracking-pilot.md) favored its naturalness and flagged the legs. Checking the transfer against the athlete exposed a persistent crouch. At key 20 the advancing knee was still bent 46.9° where the source extended to 12.2°. The earlier floor check passed because it only tested how the foot met the floor.

We kept all 95 keys. A 48 mm upward translation of the pelvis and shield preserves the upper body's motion relative to the pad. Both contacts still peak at keys 41 and 53. A simultaneous fit over each leg's trajectory adjusted the ankle path and knee bend while sharing one horizontal placement per support interval. The rotation of the foot around the supporting patch can still change. We also reduced the upward toe pitch in flight and lowered the lead sole's peak clearance from 209 to 177 mm.

## Comparing the transfer with the same performance

The [leg probe](../scripts/leg_transfer_probe.py) takes two time-aligned arrays of hip, knee and ankle joint centers in metres. The reference uses the FEP, FEO and TIO channels on each side of the [B0367 capture](https://doi.org/10.6084/m9.figshare.12925757.v1), S01 E02 T01. We mapped the axes to X, Z, −Y, converted to metres, Gaussian filtered positions with a 1.15 sample standard deviation and sampled cubic splines at 60 Hz starting at source index 412. Target positions come from the decoded thigh, calf and foot joint origins on the comparison rig. We use the angle between the hip-to-knee and knee-to-ankle vectors. A straight leg has zero bend.

| Mean absolute knee bend error | Previous | Revised |
| --- | ---: | ---: |
| Lead leg | 24.43° | 3.45° |
| Rear leg | 16.17° | 3.73° |

| Peak acceleration in m/s² | Source | Previous | Revised |
| --- | ---: | ---: | ---: |
| Lead ankle | 38.9 | 117.9 | 61.6 |
| Rear ankle | 64.6 | 181.9 | 78.4 |
| Lead knee | 40.7 | 60.7 | 45.6 |
| Rear knee | 45.4 | 122.5 | 73.4 |

Acceleration uses the norm of the second position difference times 60². It depends on sampling and joint placement. The revised rear knee still accelerates faster than the reference. The largest remaining bend differences are 11.2° on the lead side and 9.8° on the rear during recovery. The optimization reached its iteration budget on the rear leg. We evaluated the resulting motion after solving for the rig's exact segment lengths.

## Checks and scope

The initial smoother fit increased near-floor drift to 9.2 mm. Including the interval on either side of each plant brought the maximum down to 2.6 mm, compared with 3.3 mm for the previous take. We integrated the horizontal displacement of the current lowest skin vertex while both endpoints were within 10 mm of the floor at 480 Hz. A pivot can change the measured vertex. The new clip cleared the sampled floor and 93 selected nonadjacent pairs. Godot replayed the same three camera views for each version. The recorded hand trajectories agreed within 0.001 mm after accounting for the translation.

The public probe measures transfer error. The original data, rig-specific placement, local solver and review renders remain outside the source snapshot. This single performance informed both the fit and the checks. No model parameters changed and the revised take is pending review.
