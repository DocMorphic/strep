# Keeping a fast parry readable on a game clock

A backfist passes within 10 mm of a rising forearm for **14.52 ms** in this two-character study. At 30 Hz, only 111 of 256 evenly spaced display phases sampled that approach. A 50 ms hold let all 256 sample it. Speeding up the recovery by at most 12.5% preserved the original finish at 2.05 seconds. The extra time on the pose is measurable. Whether a player prefers that timing remains open.

The [Godot clock](../scripts/godot_parry_pilot.gd) runs both actors from a single authored cue. An [independent marker test](../scripts/parry_midpoint_probe.py) found that learned interpolation lost to a fixed cubic during the fast part of the backfist. Neither experiment changes the production generator. The source snapshot excludes recordings, rigs, derived clips and the local interactive study.

## Event delivery and displayed poses

The scene has 124 keys per actor, indexed 0 to 123 at 60 Hz. The cue at 40.25 has 2.266 mm clearance. Both players get the same fractional pose. Raw advances continuously. Crisp and Heavy stop both actors at the cue, then resume at the previous speed. Fit catches up after the stop.

| Mode | Hold | Last game tick | Peak playback rate |
| --- | ---: | ---: | ---: |
| Raw | 0 ms | 123 | 1× |
| Crisp | 50 ms | 126 | 1× |
| Heavy | 100 ms | 129 | 1× |
| Fit | 50 ms | 123 | 1.125× |

For Fit, from game tick 43.25 through 79.25, set u = (tick − 43.25) / 36. Subtract 3 × (1 − 3u² + 2u³) from the game tick to obtain the source pose. This reduces the delay to zero with matching playback rates at the ends of the catch-up interval. Entering and leaving the freeze deliberately changes speed abruptly.

Call `setup(last_key, cue_frame)` once. The clock needs at least 39 further ticks after a positive cue so every mode works. Use `restart(mode)` to start a new playback. Each update, call `advance(game_seconds)` once and seek both animations to `pose() / 60.0` seconds with manual updates. Handle the returned cue flag once. A step crossing the whole hold still returns true and advances through the remaining time. A hitch may hide every held pose. Use `seek(game_tick)` for silent review. Seeking back before the cue arms a new crossing.

The [standalone regression](../scripts/godot_parry_pilot_check.gd) shifts the first update by (i + ½) / 256 of one interval for i from 0 to 255. Subsequent intervals are uniform. It counts whether any update ends with the sampled pose inside the measured 10 mm window, using the conservative interval 39.82663 through 40.69778. It checks cue delivery separately.

| Updates per second | Raw phases showing the approach | Each held mode |
| ---: | ---: | ---: |
| 24 | 89 / 256 | 256 / 256 |
| 30 | 111 / 256 | 256 / 256 |
| 50 | 186 / 256 | 256 / 256 |
| 59 | 219 / 256 | 256 / 256 |
| 60 | 223 / 256 | 256 / 256 |
| 90, 120, 144, 240 | 256 / 256 each | 256 / 256 each |

All 9,216 trials delivered the cue exactly once. These trials simulate clock updates with no hardware presentation or latency measurement. To reproduce them with Godot 4.7.2 from the project root, run

```sh
mkdir -p reports
study=$(mktemp -d "$PWD/reports/parry-check.XXXXXX")
touch "$study/project.godot"
cp scripts/godot_parry_pilot.gd scripts/godot_parry_pilot_check.gd "$study/"
godot --headless --path "$study" --script res://godot_parry_pilot_check.gd
```

## Why both characters use one clock

Freezing only the defender let the attack continue through the raised guard. At 1,920 samples per second, we found 82 instants with intersecting triangles in two groups between ticks 40.4375 and 43.125. The worst sample had 65 crossing triangle pairs at 42.1875. This happened during the initial hold in each of Crisp, Heavy and Fit. Holding only the attacker produced no sampled intersections but let the guard move away from the fist. The synchronized version preserves the authored pairing throughout.

## Where the strike passes the guard

The local scene pairs two separately recorded actions. The attacker loads the rear leg, plants the lead foot and recoils. The defender steps back and raises a forearm. The closest point falls 143 mm from the elbow along the forearm. The gap stays positive, with an estimated minimum of 1.83 mm near frame 40.22. Across two-key intervals on either side, the same attacking knuckle slows from 8.54 to 3.61 m/s and changes direction by 32°. These are averages on a choreographed path. No impulse was measured.

**Why sampling alone failed.** Removing the authored deflection made the fist cross the moving forearm for about 0.72 ms. The two surrounding 480 Hz samples had gaps of 0.50 and 2.10 mm. With the defender frozen in the opening pose, the unopposed fist also hit the head. Moving the head already cleared that path without the deflection. The control cannot isolate the block as the sole reason the head stayed safe.

For the final pair we started with 985 poses per actor at 480 Hz. We tested synchronized moving triangle chords and bounded skinned vertex deviation from those chords under local translation interpolation and quaternion slerp. Adaptive subdivision narrowed the closest gap and the two crossings of the 10 mm threshold. These numerical bounds apply to these meshes and clocks. We found one continuous approach and no intersections between actors. The floor clearance stayed above 5.67 mm with at least one foot per actor below 8.89 mm. The nearest support point moved at most 5.3 mm horizontally during a plant, but one fixed vertex on the pivoting foot moved 15.36 mm. Local joint folds remain and the striking forearm has a sharp change in angular step at frame 41.

We disabled mesh compression, animation optimization and automatic levels of detail. After a fresh Godot import all 65 bone origins per actor matched the source reconstruction within 0.0006 mm on the 480 Hz grid. CPU skinning the imported data gave maximum vertex differences under 0.100 mm with stored weights and 0.0054 mm with normalized weights. Both variants reproduced the same seven samples inside 10 mm, with 2.280 and 2.266 mm gaps at the cue. A separate scene replay checked 6,832 paired playback samples. Apply fresh checks after changing rigs, transforms, interpolation or blends.

## Could a learned correction recover the fast hand motion?

Use the original [Male 2 punches](https://accad.osu.edu/sites/accad.osu.edu/files/Male2MartialArtsPunches_c3d.zip) and [walks and turns](https://accad.osu.edu/sites/accad.osu.edu/files/MartialArtsWalksTurns_c3d.zip) C3D archives. The [probe](../scripts/parry_midpoint_probe.py) checks their hashes and prints JSON. In Python 3.12, run

```sh
python -m pip install numpy==2.2.6 c3d==0.6.0
python scripts/parry_midpoint_probe.py Male2MartialArtsPunches_c3d.zip MartialArtsWalksTurns_c3d.zip
```

The test reconstructs missing 120 Hz RFIN positions from even 60 Hz keys within each recording. For a held-out odd index use the positions A, B, C, D at offsets −3, −1, +1 and +3. Require valid data at all five indices. Fast means B and C are over 40 mm apart. The target never selects the fast subset.

Start with (B + C) / 2. Fit two shared weights for A − 2B + C and B − 2C + D, pooling XYZ over 6,679 windows from 28 other takes. The ridge penalty is 0.001 times the mean diagonal of the Gram matrix. Exclude all blocks, backfists and extra takes marked t2 from fitting. The fitted weights were −0.06754 and −0.06590. Setting both to −1/16 gives the uniform Catmull–Rom midpoint.

| Held-out motion | Targets | Linear mean error in mm | Cubic | Ridge |
| --- | ---: | ---: | ---: | ---: |
| E12 right backfist | 140 | 1.2804 | 0.8929 | 0.8917 |
| E12 fast | 16 | 3.9219 | 1.7803 | 1.7999 |
| E13 right high block | 181 | 0.4729 | 0.2612 | 0.2601 |
| E13 fast | 8 | 2.9697 | 0.9688 | 0.9400 |

**Ridge failed the preset criterion** of lower mean Euclidean error than the stronger simple baseline in every row. It beat cubic on only six of the sixteen fast backfist targets. Reversing which keys were retained also lost the overall backfist comparison. The overall gains of about 0.001 mm are smaller than the source coordinate increments. These are overlapping windows from one performer. We kept cubic as the reference for this raw-marker task and left character playback unchanged. See [synthetic tests](../tests/test_parry_midpoint_probe.py).

The scene adapts E12 backfist right and E13 block right high from the [Open Motion Project at ACCAD, The Ohio State University](https://accad.osu.edu/research/motion-lab/mocap-system-and-data), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). Changes include marker repair, retargeting, stance, grip, foot placement, timing, deflection and recovery. The [Quaternius base character](https://quaternius.com/packs/universalbasecharacters.html) is CC0.
