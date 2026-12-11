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

## Rigged 3D characters

Upload a self-contained, single-skin humanoid GLB (up to 32 MiB). The existing Strep importer checks the rig and proposes a bone mapping. Review or assign the required bones in **Character bone mapping** before generating. The exporter maps the generated joint rotations and pelvis movement to the supplied character. It reopens the GLB and compares every stored pose with the intended transfer. The downloadable file retains the character's original mesh, materials, skin and existing clips, then adds a new animation. The input limits for scales, compression, morphs and supported rigs are described in [Studio character support](studio-characters-v1.md).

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
