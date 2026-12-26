# Does the striker react when the bag pushes back?

The [faster strikes](strike-guard-pilot.md) still looked unconvincing at contact. A miss and a hit used the same character motion. This experiment separates three changes on one rig. First, revise the approach. Then let the simulated contact shorten the reach. Finally, test a brief pause in playback.

## What changed in the movement?

The punch starts extending earlier and spreads the return over more frames. The kick presents the heel closer to the center of the bag. For each revised take we exported two motions, one with the bag response and one with that response set to zero. Both start from the same revised trajectory. The stance, bag placement and 60 Hz authoring clock stay fixed within each pair.

| Largest opening over two frames near impact | Earlier clip | Revised in air | Revised on bag | Peak loss of forward reach vs air |
| --- | ---: | ---: | ---: | ---: |
| Jab elbow | 62.33° | 45.00° | 44.60° | 15.95 mm at wrist |
| Cross elbow | 64.06° | 41.00° | 39.09° | 33.00 mm at wrist |
| Kicking knee | 50.93° | 51.09° | 51.09° | 27.29 mm at ankle |

We used the decrease in angle between successive limb segments from key i to i+2. Both keys had to be within the inclusive window from eight frames before to nine after frames 41, 65 and 44 respectively. Forward reach is world +Z. The peak differences occurred at keys 44, 68 and 46. Most of the elbow smoothing came from the revised approach. The revised knee opens equally fast in air and on the bag.

The tradeoff is visible in the first touching skin point's approach along the bag normal. At 1,440 Hz the jab went from 3.50 to 2.85 m/s, the cross from 5.26 to 3.94 m/s and the kick from 4.79 to 5.08 m/s. The earlier kick had 60 Hz bag keys and the revision has 720 Hz keys. We have no evidence yet of a preference for these changes.

## Reproducing the response calculation

[The NumPy solver](../scripts/strike_response.py) takes a callback that applies candidate offsets to the original unloaded motion, resets the target and returns one signed force trace per limb. At each iteration it convolves the force along the strike axis with the impulse response of an underdamped spring. The kernel ends at 260 ms. The solver samples the result on the animation clock, applies 68% of the difference and repeats until the maximum change is below 0.05 mm. It fails after 12 evaluations by default. The preset masses, natural frequencies and decay rates are animation controls.

```python
from scripts.strike_response import JAB, CROSS, fit_recoil

# For 150 keys, simulate returns two rows of 1,789 samples at 720 Hz.
offsets_m = fit_recoil(simulate, [JAB, CROSS], key_count=150)
```

In this scene we sampled the moving skin at 240 Hz and interpolated it into a 720 Hz pendulum simulation. The same 45 kg bag used a 53,000 N/m spring and 230 N·s/m damping. We distributed punch response through elbow, shoulder and torso. For the kick we solved the legs around a moving pelvis while retaining the planted foot path. Replaying both scene fits through the solver reproduced the saved offset arrays exactly. Recomputing the response from the exported motions left a maximum difference below 0.047 mm. That measures consistency with the simulation. Actual force and human perception remain unverified.

## Review and limitations

Continuous playback compares the revised motion with and without resistance. A separate playback mode holds the actor and bag together at peak simulated force for two extra frames on the jab and three on each other hit. Audio can be muted independently. The Godot replay covered 409 frames from two views and matched the sampled right wrist or ankle positions within 0.001 mm. The three contact windows each had less than 1.4 mm of estimated absolute separation or penetration at the modeled dent. The 480 Hz body check cleared the floor and 93 selected nonadjacent pairs. In the kick, local mesh overlap at the bent knee remains before and after the strike, and at the elbows near the beginning and end.

The local animation exports contain baked character motion only. The rig-specific posing, pendulum simulation, audio and player stay outside the source snapshot. These are review candidates on one rig. No model was trained and no release threshold changed. The motions adapt E1, E4 and G5 from the [Open Motion Project at ACCAD, The Ohio State University](https://accad.osu.edu/research/motion-lab/mocap-system-and-data), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/), on a [Quaternius comparison rig](https://quaternius.com/packs/universalbasecharacters.html).
