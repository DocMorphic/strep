# Full-body motion and timing recovery

After the [rejected kick comparison](effort-transfer-pilot.md), we separated two questions. Can a mannequin follow a human performance through foot plants, turns and changes of stance? Can a fitted model recover the timing of a performance after a deliberate distortion?

## Full-body playback

The local development set includes five individual kicks, two evasions and three combinations built from separate recordings. It uses adaptations of the Male 2 martial arts kicks, punches and walks and turns from the [Open Motion Project at ACCAD, The Ohio State University](https://accad.osu.edu/research/motion-lab/mocap-system-and-data), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). The motion was sampled at 120 Hz, fitted to the same male mannequin at 60 Hz and checked at 240 Hz. Credits and terms for the [Quaternius rig](https://quaternius.com/packs/universalbasecharacters.html) are separate.

The kick fitter estimates foot orientation from the heel, toe and fifth metatarsal. It follows segment directions in flight, fits leg reach on the ground and penalizes horizontal motion of the lowest part of the sole while allowing a pivot. Fingers are posed procedurally. For combinations, the incoming stance is aligned to the outgoing feet. Local rotations blend over an overlap, followed by leg fitting. Selected arm paths were adjusted to clear the body.

On all ten clips, the sampled minimum height stayed above the floor. The largest gap from the lowest mesh vertex to the ground was 20.7 mm. Godot 4.7.2 replay matched eight joint positions within 0.002 mm at 60 Hz with animation optimization disabled and import sampling at 240 Hz. Residual support motion is visible in the measurements. The spinning kick reached 0.26 m/s at the 95th percentile of horizontal speed of the lowest right sole vertex on consecutive samples within 10 mm of the floor. Contact can shift during a pivot. These checks do not establish balance, collision freedom, perceived impact or game usability.

## Learned timing

The [offline Python pilot](../scripts/kick_timing_pilot.py) fits a small regression from clean examples. It has no dependency on a pretrained generator or a saved checkpoint. None of the ten clips above uses its predicted timing.

1. Use the pelvis, both shoulders, both knees and both heels in metres with Z up. Normalize median knee-to-heel distance to 0.465 m. Select the first through last 0.16 m heel rise above each heel's minimum. Skip incomplete lifts and unresolved holds.
2. Sample 65 landmarks at equal distances through the seven-marker path. Fit log traversal speed from curvature, body geometry and movement directions. The fit has 15 coefficients plus an intercept and uses ridge regularization.
3. Predict a common time map for every bone. Preserve start and end times. Smooth the log interval changes over 25 ms and ease the correction over 80 ms at the boundaries. Limit local playback to 0.5–2×.

For the first test, group all 22 non-calibration ACCAD kick takes from one performer into nine technique families. Fit on eight families and evaluate the ninth, rotating through all nine. Apply four synthetic timing changes to each take. The instantaneous time multiplier is one plus or minus 0.65 times a cosine, with one cycle at phase zero or two cycles at phase π/2. Resample at 60 Hz. Measure mean absolute timestamp error at the original 65 landmarks, averaging over warps and then over takes. The retrieval baseline averages normalized landmark times from the three closest training paths by standardized feature distance. The speed limits and retrieval baseline were follow-up checks.

For the external test, freeze a fit on all 22 ACCAD takes. Use the five preselected CMU clips 74_03 through 74_06 and 135_04, with no cropping. The BVH foot and hip joints substitute for heel and waist markers. The detector abstained on 74_03 because the lift reached the clip boundary. Four clips from two subject IDs remained. The data used in this project was obtained from [mocap.cs.cmu.edu](http://mocap.cs.cmu.edu/). The database was created with funding from NSF EIA-0196217. We used [Bruce Hahne's BVH conversion](https://github.com/una-dinosauria/cmu-mocap/tree/09a07f54f3bbb58797325f009282d0b2048a2871).

| Mean absolute timing error | ACCAD held-out families | CMU external check |
| --- | ---: | ---: |
| Distorted, left unchanged | 48.34 ms | 64.23 ms |
| Bounded retrieval | 29.55 ms | 80.81 ms |
| Bounded regression | 25.94 ms | 71.07 ms |
| Error added by bounded regression on clean input | 11.31 ms | 63.00 ms |

**Keep the timing model experimental.** On the external set it improved one of four scored takes and worsened the mean. Different joint definitions, performers and merging several lifts into a single interval may contribute. On 135_04, three lifts were merged into 4.25 seconds. Keep this failure visible and use new clips for the next test. Studio defaults, trained production weights and release criteria are unchanged.
