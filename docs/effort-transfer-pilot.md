# Can an edit learned on hooks transfer to a kick?

This offline development pilot tests one way to add apparent effort to an existing clip. A small supervised model learned to predict a procedural edit from motion alone. The result on a retimed hook supports automatic timing within one family. The only reviewer rejected all three kick versions for game use. Studio, model checkpoints, release criteria and training admission are unchanged.

## What was fitted

The two sources are E6 right hook and E11 right body hook take 2 from the [Open Motion Project at ACCAD, The Ohio State University](https://accad.osu.edu/research/motion-lab/mocap-system-and-data), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). Adaptations include marker gap filling, rig fitting, posed fingers and a shared scripted windup and follow-through. The script supplied all target offsets. There are no independent recordings of harder strikes in this experiment.

For each endpoint, make seven three-second versions with different start offsets and rates. Sample the source at the nearest 60 Hz frame and hold the boundary poses. For each frame, measure the change in pelvis position and the rotation vectors of the world-space edits to pelvis, two spine joints, chest, neck and head. Keep all derived clips in the same development family.

Use frozen Kimodo SOMA RP v1.2 with dense 30 Hz pose constraints, empty text, zero noise input and diffusion step 999. Read 1,024 features per pose before the last body projection. Subtract the current features from those 4 and 10 frames before and after it. This requires future frames, so the editor works offline. Fit 4,096 × 21 coefficients by ridge regression without an intercept. The penalty is 0.05 times the mean squared input norm. Interpolate to 60 Hz, limit each component to its training range, smooth with a 1.6-frame Gaussian and fade at the clip ends.

## Retimed hook check

The middle hook blends the same two recordings. It starts 42 frames later and plays at 0.9×. It was excluded from fitting. The table gives root mean squared vector errors against the scripted edit across 181 samples. Chest error measures differences between rotation vectors. Lower error indicates closer imitation of the script.

| Method | Pelvis (mm) | Chest (degrees) |
| --- | ---: | ---: |
| No change | 44.02 | 7.35 |
| Copy aligned to peak wrist speed | 8.31 | 1.39 |
| Regression on pose changes alone | 3.59 | 0.56 |
| Regression on frozen Kimodo features | 2.64 | 0.46 |
| Copy given the exact time warp | 1.42 | 0.31 |

The last row and the pose-only comparison were added as follow-up diagnostics. If the time warp is known, copying the edit is a strong option. On a repeated still pose the Kimodo-based model incorrectly proposed up to 6.8 mm of pelvis motion and 0.83° of chest rotation. The pose-only model stayed still.

## Unseen action

One three-second SprongMotion and Kimodo kick, seed 7, was excluded from all fitting. Compare the source, the average endpoint edit aligned to peak right ankle speed and the learned edit. The two edits use the same leg reach constraints and two-bone inverse kinematics. Both preserve the intended ankle targets while the arms follow the chest.

Across 721 samples per export at 240 Hz, maximum ankle or toe displacement from the source stayed below 1.6 mm and minimum mesh height was about 6 mm. In Godot 4.7.2 at 60 Hz the maximum ankle difference was under 0.2 mm. The supporting ankle still moved horizontally about 59 mm from its frame 50 position through frame 100 in all three clips. This measures displacement during a pivot and cannot establish sole sliding or balance.

In a blind visual review, one reviewer chose none of the three kicks for power, believability or use without cleanup. This is one rejection of a shared performance across three treatments. It gives no ranking between them. The 60 Hz right ankle speed peaked at frame 65 near 6.99 m/s in each clip and fell to 0.80 m/s by the highest ankle position at frame 81. Maximum height is a pose landmark. No target contact was measured.

Keep all three as failed development examples. Do not scale this torso-only recipe on the strength of the hook reconstruction error. The [full-body follow-up](kick-timing-pilot.md) separates capture fitting from an experiment in learned timing.
