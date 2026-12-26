# Leaving a crouch on input

A character runs, brakes onto one knee, scans, then sprints. During the scan the player can choose when to move. Waiting for the scan to finish added up to 1.4 seconds of idle motion. Cutting directly to the push-off pose turned the head by as much as 10.3° in one update. The [Godot pilot](../scripts/godot_kneel_pilot.gd) keeps the current upper-body pose at release and fades its difference from the start of the exit while the legs begin to move.

## Fitting the movement

This local study adapted C26 and C27 take 2 from the [ACCAD Open Motion Project at The Ohio State University](https://accad.osu.edu/research/motion-lab/mocap-system-and-data), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). The [running archive](https://accad.osu.edu/sites/accad.osu.edu/files/Male2Running_c3d.zip) contains the source recordings. The [Quaternius mannequin](https://quaternius.com/packs/universalbasecharacters.html) is CC0. The source recordings, character, fitted clip, demo and weights are separate from this code.

We trimmed the 120 Hz captures, estimated missing markers, aligned travel to +Z and fitted a single 60 Hz clip. Aligning the right foot alone left 149 mm of discontinuity at the left toe between the last braking pose and launch key 9. The shared crouch constrains the right forefoot, left toes, left knee and right fingertips. The right heel stays raised. We adjusted the pelvis, knee spread, arm paths and finger poses, then layered breathing and head turns over the crouch. Only the scan repeats. Both ends of the clip are running poses.

## Playback

The driver assumes one imported instance with one AnimationPlayer, one Strep animation of 289 frame intervals and a Skeleton3D with the upper body rooted at spine_01. It takes control of the player. Add the actor to the scene tree before calling `attach(actor)`. Advance with `advance(delta)`. A single `release()` during the scan starts the sprint. Earlier and repeated requests return false. Pass false as the second argument of `attach` for the wait baseline.

The scan runs from frame 116 up to frame 200, wrapping before 200. Release starts at 208, skipping eight quiet frames after the scan. The source clock starts at double speed and returns smoothly to normal over 100 ms. That ramp advances the action by three more frames. In each upper-body bone's local coordinates, multiply the moving scan rotation by the inverse of its rotation at 208. Fade that difference to identity over ten frames using spherical interpolation and a cubic smoothstep. Left-multiply the moving exit rotation by this fading difference. The lower body follows the exit directly.

On the one fitted character, we compared all 84 integer release phases at 240 Hz. Ordinary interpolation between absolute poses displaced the lowest point on the right hand by up to 17.23 mm from the original exit at the same clock time. The relative rotation method reduced that deviation to 2.42 mm. Its largest immediate position change across eight joint origins was 0.51 mm. These comparisons use finite skin samples and do not establish collision freedom.

Godot 4.7.2 reproduced an independent calculation at 14 joints within 0.002 mm and 0.0001° across 168 half-frame phases and 41 samples per release. Import sampling was 240 Hz with animation optimisation disabled. Across 336 trials at 30, 60, 90 and 144 updates per second, the pelvis travelled 2 m forward in 1.005 seconds of animation time from input. The wait baseline took 1.205 to 2.588 seconds. The advantage includes skipping the quiet frames and accelerating the exit. These timings exclude device latency and say nothing about player preference.

## Marker recovery experiment

The front right waist marker disappeared for 77 and 90 samples at the source boundaries. Its true position during the kneel is unknown. A separate ridge regression fitted to 17 running recordings predicted the missing position from nearby markers. On artificial one-sided gaps in eight unseen recordings, adding a correction from six visible neighbouring frames gave a mean error of 12.60 mm versus 18.44 mm for the best simple baseline. The jump and box pickup each worsened by more than the preselected 5 mm limit. Without the correction the error averaged 8.45 mm.

Both learned versions lost on average to a simple baseline on each additional ACCAD archive of evasions, punches and kicks. The corrected version reached 17.62 mm on the kick archive versus 10.16 mm for the training mean in a local pelvis frame. These recordings may share the same performer. We kept the fitted animation's rigid marker reconstruction and left the predictor out of playback.

## Reproducing the driver check

Copy the two scripts to an empty Godot project and run the [synthetic regression](../scripts/godot_kneel_pilot_check.gd) with a standard Godot 4.7.2 editor binary.

```sh
godot --headless --path . --quit-after 10 --script res://godot_kneel_pilot_check.gd
```

Check for the success line and absence of script errors. The test constructs a small animated skeleton to check wraparound, release, offset order, lower-body timing, terminal state and the baseline. The actual character measurements above require the separate fitted asset. The driver has no controller physics, terrain response or blends to surrounding locomotion. Studio behaviour, production weights and release criteria remain unchanged.
