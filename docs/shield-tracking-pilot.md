# A step-in combination with a tracked shield

The [bag response study](strike-response-pilot.md) failed review for motion and sound. Exclude that pass from training and game selection. The review did not rank individual modes or strikes.

The next silent study uses the first combination from S01-E02-T01 of [Szczęsna, Błaszczyszyn and Pawlyta's B0367 capture](https://doi.org/10.6084/m9.figshare.12925757.v1) (CC0). The [data descriptor](https://www.nature.com/articles/s41597-021-00801-5) identifies S01 as Gyaku-Zuki, a karate reverse punch, and E02 as the shield condition. We used the first 45 marker channels, including the six shield markers. The 1,821 source samples run at 200 Hz. We mapped millimetres to metres along X, Z, −Y.

## How well does the shield follow the markers?

[The estimator](../scripts/shield_tracking.py) fits a rigid pose independently at each sample. It uses a median marker template and retains deviations from the fitted surface. For an independent check, we calibrated on samples 0–411, then froze the template for three subsequent windows from the same recording. The baseline uses the mean horizontal edge of the shield and mean upward edge projected perpendicular to it for orientation. Both methods reconstruct six markers about their centroid. The baseline also uses a median local template from the calibration window.

| Zero-based inclusive samples | Baseline P95 error | Rigid fit P95 error | Rigid fit worst frame |
| --- | ---: | ---: | ---: |
| 412–725 | 8.85 mm | 8.43 mm | 23.83 mm |
| 726–994 | 10.82 mm | 10.39 mm | 28.59 mm |
| 995–1289 | 9.68 mm | 9.52 mm | 29.20 mm |

Each frame's error is the root mean square of the six Euclidean distances. Calibration is frozen in this table only. The visual adaptation used the full recording to calibrate. In its first window the median error was 0.34 mm and the peak reached 23.80 mm at sample 590, near the rear strike. Deformation and measurement error can both contribute. The rigid fit offers a modest improvement. The markers alone cannot determine exact surface contact or force.

## What was animated?

We preserved source speed and sampled 95 character keys starting at source index 412. The local retarget adjusted reach, foot placement and hand closure for one Quaternius rig. The pad follows the recorded motion with scale and placement adjustments. A mechanical mount and local pad compression were authored for the visualization. The two peak hand depths against the undeformed face occurred at keys 41 and 53. There are no playback holds or audio effects.

A 480 Hz check of the exported motion cleared the floor and 93 selected nonadjacent pairs. In consecutive samples with the sole below 10 mm, the largest excursion estimated by integrating the lowest skin point's horizontal displacement was 3.3 mm after fitting, down from 17.1 mm in the first foot placement pass. This measure can change which point it follows. Three Godot views replayed the same 95 keys. All 285 frames decoded with the expected presentation times.

The public code estimates shield poses from marker positions. The capture, character, scene-specific fitting and playback remain local. The new clip is unreviewed. No model parameters changed.
