# Animate an uploaded character on a Mac

Open **Characters → Animate an uploaded character** in Studio, or go directly to `http://127.0.0.1:8768/animate`. Upload your character, check its joints, enter an English description, and select **Generate animation**. The page uses SprongMotion-14M on the local CPU. Generation takes a prompt, duration (0.5–10 seconds) and seed, and returns a finite clip at 20 fps. Try a different seed or rephrase the prompt if the motion misses the action.

## Set up

On macOS with Python 3.12, Git, curl, a C11 compiler and npm, run the following from the project root. Setup downloads the pinned runtime source, 33 MB model, notices and browser viewer dependencies. Generation can then run offline.

```sh
python3.12 -m venv .local/character-motion
.local/character-motion/bin/python -m pip install -r requirements-ci.txt
npm ci --ignore-scripts --prefix assets/viewer
.local/character-motion/bin/python scripts/sprong_motion.py setup
.local/character-motion/bin/python scripts/action_studio_server.py --port 8768
```

The installer verifies the pinned runtime revision and model checksum, compiles the CPU executable, and retains the license files under `.local/sprong-motion/`. The original Kimodo research pipeline has its own setup and evidence. [SprongMotion model and limitations](https://huggingface.co/SegerEnd/SprongMotion-14M) · [CPU runtime and license](https://github.com/SegerEnd/sprongmotion-runtime)

## Gray human mannequins

When the two example rigs are installed, Studio opens with a matte gray human. Use **Male** or **Female** to change the mannequin, or **Change character** to load your own file. Switching bodies keeps the prompt and durations. Generate again to see the motion on the selected body. The camera follows the mannequin across the floor while you play or scrub. You can still orbit and zoom.

The examples use the [Quaternius Universal Base Characters Standard pack](https://quaternius.com/packs/universalbasecharacters.html). The source checkout omits the model files. On another machine, extract the pack and point the installer at the **Godot - UE** directory containing both `Superhero_*_FullBody.gltf` and `.bin` pairs. Run the command from the project root and reload Studio.

```sh
.local/character-motion/bin/python scripts/prompt_mannequins.py "/path/to/Base Characters/Godot - UE"
```

The installer checks the source hashes, keeps the geometry and skin, and replaces textures and vertex colors with a single gray material. It stores the two GLBs in the local character library. The downloaded GLB and Godot ZIP use the same material. Uploads keep their own materials, and Studio still supports file uploads without the examples.

## Refining a prompt on Apple Silicon

With [Kimodo installed](kimodo-mac.md), select a gray mannequin and keep its default mapping. Choose **Single prompt** or **Timed parts**, check **Refine with Kimodo** and generate. Leave the box unchecked for the usual 20 fps SprongMotion clip. Refined clips use 60 fps. The status shows which adjustments Strep applied.

Strep usually uses the SprongMotion draft for the lower body and blends in Kimodo’s upper-body motion, reducing the blend near hand support. For some prompts Strep also adjusts individual joints. A standing wave gets an elbow lift, a delayed wrist turn and opening fingers. A boxing punch can get a closed fist, and a stationary bow or squat can get a planted stance. These adjustments depend on wording and the generated pose. Review the result for missed actions, sliding and intersections.

Try these three-second examples with **Seed** set to **7**.

- **Single prompt** — “A person stands still and waves with their left hand.” Add “enthusiastically” after “waves” for a broader sweep. Use “once” or “twice” to specify the number of cycles. In the exported clips, the middle fingertip moved 31 cm side to side for the relaxed wave and 42 cm for the broad wave on the male mannequin. With “right hand” on the female mannequin the spans were 27 and 37 cm. These are world X ranges from 0.7 to 2.2 seconds, sampled at 60 Hz.
- **Timed parts** — “Stand still upright with arms at sides.” (0.6 s), “Bend both knees and squat down low.” (1.2 s), “Stand back up straight.” (1.2 s). The fit adjusts knee bend and foot angle using the heel and forefoot skin. For a single squat-and-rise prompt that starts too low, Strep can retry with a standing lead-in. Explicit timed parts keep their schedule.

### Crouch idle, walk and return

Select **Refine with Kimodo** on either gray mannequin. For a three-second example, use seed 7 and try one of these prompts.

- “A person stays still in a low crouch.”
- “A person walks forward while crouching low.”
- “A person walks slowly forward in a low crouch, looking straight ahead.”

For **Timed parts**, try “Stand still upright.” (0.6 s), “Bend both knees and crouch down low.” (1.1 s) and “Stand back up straight.” (1.3 s). On the male mannequin the hips reached their lowest point at the requested 1.70 s, previously 1.45 s.

The original walking draft leaned forward with raised hands. The upright contact check missed the foot plants, and the hunched poses guided Kimodo. Strep now sets the hip height from leg length, keeps the head facing forward and swings the arms opposite the legs before sending poses to Kimodo. For a walk, the draft supplies the lead foot and cadence. Strep shortens the stride, plants each foot and rolls it over the ball of the foot at push-off. The clip has root motion and needs a separate loop edit for continuous playback.

On the male mannequin, the second prompt gave these medians across 181 samples of the exported GLB at 60 Hz. Head pitch uses the head joint’s forward direction relative to the reference pose. Wrist distance is the vertical gap between the head joint and the higher wrist.

| Measurement | Before (86961d69) | Revised |
| --- | ---: | ---: |
| Head pitch down | 67.1° | 1.3° |
| Pelvis above the floor | 75.8 cm | 52.9 cm |
| Wrist below the head | 11.8 cm | 41.6 cm |

These adjustments target unarmed crouches lasting at least 1.8 s. The status shows **Crouch idle**, **Crouch enter**, **Crouch return** or **Crouch walk** when applied. Requests such as aiming a rifle or walking backward use general refinement. A forward walk also needs at least 25 cm of forward travel and two clear passes of one foot past the other in the draft. The [export test](../tests/test_crouch_export.py) checks idle and forward walking on both gray mannequins. Other rigs, directions and seeds can give different results.

### Standing back up from a squat

For one stationary squat that starts and ends upright, Strep aligns the lowest hip position with the start of the stand-up part. It eases the knees into extension and limits hip twist as the legs straighten. When both arms reach forward for balance, Strep delays their release until the body is rising. The adjustment requires a complete squat in the draft. It skips repeated dips and requests for a hold or pause.

On the three-second example above, both the SprongMotion draft and the previous refinement started rising at 1.50 s. The revised animation reached the bottom at 1.80 s on both mannequins. In the last quarter of the rise, measured by recovered hip height, the largest knee bend after straightening fell from 8.3° in the previous refinement to under 0.1°. Changing the descent and rise to 0.9 and 1.5 s, then 1.5 and 0.9 s, moved the bottom to 1.50 and 2.10 s respectively. Regenerating with different durations also changed the draft's depth.

At the original timing, the pelvis traveled the same vertical distance with and without refinement (56.0 cm male, 53.8 cm female). The largest heel gap fell from 87.2 to 6.3 mm on the male mannequin and 83.2 to 6.5 mm on the female mannequin, including the 6 mm floor margin. At 60 Hz we measured the lowest point of each heel and took the maximum across both feet and all samples. We assigned vertices to their strongest joint and used foot and toe vertices behind a line 23% of the way from the ankle to the front of the foot in the rest pose. The exporter separately checked the whole mesh at 240 Hz. These two examples measure vertical clearance on a flat floor. They do not measure lateral slip or establish performance on other rigs.

## Run → roll → stand

Select either gray mannequin, choose **Run → roll → stand**, and select **Generate animation**. The preset runs straight ahead for 2 seconds, rolls forward for 1.5 seconds and rises from a squat over 1.5 seconds. Adjust any of the three durations in 0.1 s steps, up to 10 seconds total. The minimum durations are 0.6, 0.8 and 0.6 seconds respectively. Changing the run time adds or removes strides at the beginning, keeping the last step aligned with the roll.

The preset exports 60 fps motion using the two examples’ original skeleton mappings. The fast version runs without a model. On Apple Silicon you can [install the optional Kimodo worker](kimodo-mac.md) to generate motion between key poses. **Refine with NVIDIA Kimodo** starts checked when installed. Uncheck it to compare the fast version at the same timing. Both versions are calibrated for the two gray mannequins.

### Refinement on Apple Silicon

At the default timing, Strep gives [NVIDIA Kimodo](https://research.nvidia.com/labs/sil/projects/kimodo/) 18 full-body poses from the selected mannequin’s fast clip. The model generates the sequence at 30 Hz. Strep limits changes in joint angles near contacts and fits the result back to that mannequin at 60 Hz. The hands swing inward across the chest, one knee leads during the tuck and the heels land at different times. Strep checks hand clearance against the body, adjusts the limbs during ground contact and smooths the estimated center of mass through flight and landing.

The following measurements compare the fast version at `f0b5a83f` with refinement on the two default five-second clips. Run `python scripts/measure_run_roll.py fast.glb refined.glb` on each pair to repeat the checks. The script samples the exported animation at 120 Hz and estimates the center of mass from weighted body segments. Backward travel is the greatest retreat from a previous forward position during the rise. Flight acceleration is the mean of quadratic fits to complete flights at least eight samples long with all skin above 3 cm.

| Fast → refined | Male | Female |
|---|---:|---:|
| Vertical acceleration in flight (m/s²) | −12.89 → −9.98 | −12.66 → −10.98 |
| Mean near-floor foot speed during the run (cm/s) | 4.14 → 3.98 | 5.85 → 4.25 |
| Backward travel during the rise (cm) | 16.0 → 3.7 | 17.2 → 4.9 |
| Mean near-floor foot speed during the rise (cm/s) | 1.33 → 0.63 | 1.26 → 0.42 |
| Mean near-floor left hand speed in the roll (cm/s) | 17.5 → 22.4 | 13.8 → 18.8 |

The left hand moves faster during its brief support interval. The wrists still release quickly around 2.63 seconds. In Godot 4.7.2 the dense [floor probe](../scripts/godot_prompt_floor_probe.gd) found zero samples below the floor in 4,801 samples per refined clip at 960 Hz. Minimum clearance was about 5.95 mm on both bodies. These checks cover one sequence on a flat floor. They cannot establish perceptual quality, contact forces or performance on other rigs.

For visual reference we reviewed human runs and shoulder rolls from the [Carnegie Mellon Motion Capture Database](https://mocap.cs.cmu.edu/) using the [BVH conversion by Bruce Hahne](https://github.com/una-dinosauria/cmu-mocap/blob/09a07f54f3bbb58797325f009282d0b2048a2871/READMEFIRST.txt). The data used in this project was obtained from mocap.cs.cmu.edu. The database was created with funding from NSF EIA-0196217. The local example generates its own motion without loading those recordings.

### Fast preset compared with the timed prompt

The controller drives opposing arm and knee swings, bends the toes during push-off and uses the skinned foot to estimate forward travel. On the final step the runner reaches for the floor, brings the knees in and rolls along the upper back. Two-joint inverse kinematics adjusts the ankles and wrists during support. The pelvis turns to stagger the feet for the rise. The exporter checks the whole mesh again between stored poses.

These measurements compare the original seed 27 example below, with foot fitting enabled, to the preset on the same gray bodies. Run `python scripts/measure_run_roll.py old.glb new.glb` on the five-second exports to repeat the 120 Hz comparisons. The script measures the last animation on each character. Near-floor means within 3 cm of the Y = 0 plane. Horizontal speed tracks the same skin vertex across each interval. These are geometric measurements, not contact forces or ratings of realism.

| Measure | Male, original → preset | Female, original → preset |
| --- | ---: | ---: |
| Mean near-floor foot speed during the run | 29.3 → 4.1 cm/s | 23.3 → 5.8 cm/s |
| Mean distance from the farther knee to the chest while inverted | 70.6 → 37.6 cm | 70.8 → 36.6 cm |
| Time with back near the floor during the roll | 0.058 → 0.383 s | 0.067 → 0.350 s |
| Largest whole-body gap during the rise | 10.1 → 0.84 cm | 11.1 → 0.83 cm |
| 95th percentile near-floor foot speed during the rise | 2.8 → 6.7 cm/s | 2.5 → 6.8 cm/s |

The run has more vertical clearance in flight, and the feet still shift slightly as the character stands. In a separate Godot 4.7.2 import, the [floor probe](../scripts/godot_prompt_floor_probe.gd) with `--dense --require-clear` found no penetration across 4,801 samples per preset clip at 960 Hz. The smallest clearances were 5.93 and 5.94 mm. During the transition from hands to back the whole mesh briefly cleared the ground by up to 4.5 and 3.8 cm. These measurements cover the default timings on a flat floor.

To render a matched review, import each Godot ZIP in a fresh project alongside [the review script](../scripts/godot_motion_review.gd). From the project root run `godot --resolution 1920x1080 --script res://godot_motion_review.gd -- --compare --frames frames old.glb new.glb` with the actual filenames and a new output folder. The script captures PNGs at 60 fps. Each side follows its own direction of travel.

## Timing individual movements

Choose **Timed parts** in the editor and give each part a movement and a duration. To replay the [gray mannequin comparison](prompt-foot-contact.md#gray-human-mannequins), enter the following and set **Seed** to **27**.

| Time in the exported clip | Movement | Seconds |
| --- | --- | --- |
| 0–2 s | Run forward. | 2 |
| 2–3.5 s | Do a forward roll. | 1.5 |
| 3.5–5 s | Get back up and stand. | 1.5 |

If your character falls back down, try **Get up and stand** on the last part. This inserts “Rise from the floor to stand upright and stay standing.” You can edit the wording or choose **Restore previous prompt**. The duration stays the same. Regenerating can change earlier movements too.

Use 2–8 parts, each at least 0.5 seconds, in 0.1-second steps, up to 10 seconds total. SprongMotion generates the parts on one continuous timeline with the neighboring motion as context. The editor checks the model's actual frame boundaries. Scrubbing shows which instruction owns the selected frame. The GLB animation stores the instructions and frame ranges in `extras.strep_timeline`. The sprite-sheet JSON stores them in `segments`. The start frame is inclusive and the end frame is exclusive. A final GLB key sets the exact requested playback length for game engines. Run the setup command again after upgrading from the single-prompt CPU backend so Studio can use the updated runtime bridge.

## Rigged 3D characters

Upload a self-contained, single-skin humanoid GLB (up to 32 MiB). The existing Strep importer checks the rig and proposes a bone mapping. Review or assign the required bones in **Character bone mapping** before generating. The exporter maps the generated joint rotations and pelvis movement to the supplied character. It reopens the GLB and compares every stored pose with the intended transfer. The downloadable file retains the character's original mesh, materials, skin and existing clips, then adds a new animation. The input limits for scales, compression, morphs and supported rigs are described in [Studio character support](studio-characters-v1.md).

Studio fits the new motion to a flat floor at world Y = 0. The grid in the preview marks that floor. When the source motion and shoe geometry give a clear indication of support, Studio adjusts the legs to reduce sliding on the planted foot. During a deep dip, the fit can change the pose and its timing inside a part while keeping the requested duration. The exporter checks the whole mesh at 240 Hz, including between keys. Review foot plants, sliding and any gap between the character and the floor in your engine. [Floor clearance](prompt-mesh-floor.md) · [Foot contact in Godot](prompt-foot-contact.md)

### Import into Godot

Choose **Download Godot ZIP**. Extract the GLB and its matching `.glb.import` file together into a fresh folder in your project before Godot scans it. The ZIP uses the same GLB as **Download animated GLB**. It tells Godot to keep the clip’s original frame rate and turn off animation optimization. Default key reduction can make a foot dip below the floor again.

If you already imported the GLB, keep your existing import file. In the Import dock, set **Animation → FPS** to **60** for either version of the preset or a Kimodo-refined prompt, and **20** for a SprongMotion-only prompt. Under **Advanced → AnimationPlayer → Optimizer** turn **Enabled** off and reimport. These options apply to all animations in that GLB, so check existing clips that use a different frame rate. [Godot playback measurements](prompt-foot-contact.md#keeping-the-animation-keys-in-godot)

## 2D characters

Upload a front-facing transparent PNG with a visible humanoid and space between the limbs. Align the 15 joint pins to the artwork by dragging, or focus a pin and use the arrow keys. The editor fits the image into a 384-pixel working area on its longest side. It deforms the original artwork using the generated motion viewed from the front. Turns, overlapping limbs and artwork hidden behind a moving limb can produce distortion. Flat artwork cannot supply hidden surfaces.

Play or scrub the result, then choose **Export PNG sprite sheet**. Download the PNG and its JSON frame data. The JSON includes frame rectangles, playback rate, image rig, scale, and the original pelvis trajectory in metres. The sprite stays centered horizontally so the game can apply its own travel. Longer clips may use smaller frame rectangles to fit one sheet.

## Verification

The optional browser smoke exercise submits prompts to a running Studio, uploads original transparent artwork and a rigged GLB, checks scrubbing and compares the exported frames, mesh, skin and animation tracks. Install Playwright and its Chromium browser separately for this exercise. Pass a GLB following the Studio import requirements with a recognized mapping (the default fixture is the separately acquired CesiumMan). The smoke writes its results under ignored `reports/`.

```sh
node scripts/smoke_character_motion.mjs http://127.0.0.1:8768/animate assets/characters/cesium-man/CesiumMan.glb
```

On an Apple M1 Max, two three-second browser requests produced 60 frames each. The PNG export preserved transparency and showed different arm poses. The 3D export retained its original animation and added a clip with 14 changing rotation tracks on the test character. A separately generated wave on the same rig imported into Godot 4.7.2 and showed 14 moving bones across 41 sampled poses. These checks cover generation, file identity, playback and export; motion realism and broader character coverage need separate evaluation.

A fresh GitHub checkout at `d9cdc8aa` passed both browser workflows on the same Mac after running the setup commands above. The only external character input was the uploaded CesiumMan GLB. The downloaded animation matched the earlier browser run byte for byte.

Three additional 3D uploads passed on the same Mac. In a clean checkout, Studio recognized 18 bones on KayKit's Skeleton Minion without manual edits. The prompt “A skeleton takes a step forward and waves with its left hand” produced a three-second clip and kept the character's 95 existing animations. Both Quaternius Superhero rigs mapped 19 bones and exported a two-second clip with 14 changing rotation tracks each. The exporter verified the original character data in both files.

On the prompt “Run forward, roll, then get back up,” a five-second KayKit export at seed 27 showed a short lead-in, a forward roll and a return to standing. Across the 100 exported frames, the pelvis traveled 0.96 m horizontally, the head passed below the pelvis for 25 frames, and the head-to-pelvis line finished 13° from vertical. The run-up was slight. The requested sequence works as a first pass and still calls for an animator's timing judgment.

Before floor fitting was added, the timed example above retained all 95 original animations. A subsequent [mesh audit](character-motion-research.md) found the character’s head went 1.17 m through the floor during the roll. Godot 4.7.2 played the new clip for exactly 5.00 seconds. The pelvis advanced 2.96 m during the first two seconds, and the skeleton changed which foot led seven times. Its head first passed below its pelvis at 2.55 s, compared with 0.90 s in the earlier single-prompt clip at the same seed. The pelvis rose another 0.16 m during recovery. When only the run duration increased to 3 s, the exported skeleton traveled 4.15 m before the roll and first inverted at 3.60 s.

In a separate paired test on seeds 0–9 with the shorter instructions “run forward”, “roll forward”, “get back up”, all ten timed exports passed the run and roll checks. Five also passed the recovery check. Five dipped upside down again late in recovery. With one sentence and the same seeds, none passed the two-second run check. The checks measure motion on the exported rig. The run needs at least 1 m travel, alternating foot leads and no inversion. The roll needs at least three inverted frames. Recovery needs at least 0.12 m of pelvis rise, no late inversion and a final torso within 25° of upright. The test uses one rig and one sequence.

Changing the second instruction to a sideways roll also moved some bones during the earlier run by up to 17 cm at seed 27. Today's timing controls preserve the schedule. Preserving an approved pose or foot plant through a subsequent edit needs a separate constraint. [NVIDIA comparison and evaluation protocol](nvidia-motion-comparison.md)

Replay the original timing comparison with floor fitting disabled on the KayKit file using the Studio Python environment.

```sh
.local/character-motion/bin/python scripts/benchmark_timed_run_roll.py /path/to/Skeleton_Minion.glb
```

The command prints the individual seeds, thresholds, export hashes and measurements as JSON. To verify the browser controls and both download formats, run `node scripts/smoke_timed_character_motion.mjs <rig.glb> <character.png> <output-directory>` against the local Studio with Playwright available.
