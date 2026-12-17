# Windows wave experiment handoff

This branch preserves the Windows experiment on source base
`4aa7dd4dd6e21dbb25e5c9b345ee1897b6d6c50e`. It intentionally does not replace
newer Mac work on `main`. At collection, `origin/main` was
`618356d` and included CPU prompt generation, uploaded-character export,
timed sequences and newer floor checks. Use that line for the wider product;
keep this branch isolated when reproducing historical wave results.

`historical/` contains the exact, byte-preserved `run.py` and `worker.py`
from these ignored Windows report directories:

- `wave-region-curve-v2`: last completed optimizer experiment.
- `wave-region-curve-replay-v4`: last completed independent replay.
- `wave-region-constraints-v1` and `v2`: stricter separation attempts stopped
  by the available-memory guard, not failed feasibility proofs.
- `wave-region-constraints-replay-v1`: prepared verifier, never executed;
  its study path must point to a completed new constraint experiment.

These are historical source copies. Do not execute them directly under this
directory: their original root calculation expects `reports/<study>/`.
`portable.py` stages them into a fresh workspace without changing their bytes.

## Private data and preservation

The separately supplied private archive stores original files by SHA-256 under
`wave/objects/`. `manifest.json` binds each original Windows path, readable
logical path, byte size and object digest. `windows-path-map.json` is the
separate original-path mapping. `launches.json` contains the literal original
shell commands and worker arguments. The argument hash is checked against
each archived guard protocol. Historical protocols did not capture the literal
interpreter executable path; that omission is explicit.

`collect.py` follows absolute JSON file references and relative hash-bound
files from the four requested studies. The private handoff additionally
includes the original CesiumMan rig/license/profile, raw seed-77 wave motion,
transferred animation and upstream generation records. Models and text-encoder
weights are excluded. None is needed for this replay or correction search.

All original files remain unchanged. The portable launcher verifies every
archive object, copies the designated source methods, and rewrites paths only
in working `request.json` copies. `relocation.json` records those changes.
Historical nested input hashes remain historical evidence. The exact original
launcher creates a fresh request binding all inputs used in the new execution.
Saved raw expected results and motion files are not rewritten.
Three earlier method versions referenced by transitive historical requests are
preserved separately in `historical_versions` and `historical-version-recovery.json`.
Their exact hashes were recovered from Git; they do not replace the methods
used by the latest four studies.

## Mac replay commands

Extract the private ZIP to a new folder. It contains `wave/` and a `source/`
snapshot of the designated handoff commit, recorded in `SOURCE-COMMIT.txt`.
Install CPython 3.10.21 and the six pinned dependencies; Python dependencies
are the only downloads required for the saved-motion replay. Exact available
package URLs/checksums are listed in the private `dependency-downloads.json`.
No account, Kimodo model, CUDA or Windows executable is used by this replay.

```sh
cd /path/to/extracted-handoff/source
uv venv --python 3.10.21 .venv
uv pip install --python .venv/bin/python -r research/wave/requirements.txt
SOURCE_COMMIT=$(cat SOURCE-COMMIT.txt)
.venv/bin/python research/wave/portable.py verify ../wave
.venv/bin/python research/wave/portable.py prepare --bundle ../wave --output ../fresh-replay --experiment replay --source-commit "$SOURCE_COMMIT"
.venv/bin/python research/wave/portable.py run ../fresh-replay
```

Windows uses `.venv/Scripts/python.exe` for the same Python commands. Output
folders must be new; no archived result is overwritten. `sitecustomize.py`
blocks reads from the old Windows checkout and network connections during
execution, recording file access. This is a fallback-read check, not an OS
sandbox or a claim that Python/runtime files are bundled.

The successful replay must independently serialize the candidate, preserve
unpermitted channels/keys, recompute 439 scalar motion samples and all 46
complete before/after geometry audits, and reproduce these remaining failures:

| Time (seconds) | Proper crossings | Introduced pairs |
| --- | ---: | ---: |
| 1.8333333730697632 | 18 | 18 |
| 1.8416666984558105 | 18 | 18 |
| 1.850000023841858 | 8 | 8 |

Expected exported GLB SHA-256:
`c6fab9ef496842d7cebcb64a91b1fa7dd946caa71df099af6bcf7ad2f6b34248`.
The replay retains strict historical comparisons. A Mac/BLAS rounding mismatch
must be reported, not silently tolerated. The private verification receipt
states the platform actually tested; Windows relocation testing alone does
not establish Mac numerical equivalence.

## Continue the search

To rerun the last completed optimizer, prepare another new output with
`--experiment curve`, then `run` it. To retry the interrupted stricter search,
use `--experiment constraints`. These retain the historical 1 GiB worker
limit, 600 MiB minimum available RAM, 30-second admission for constraints,
and 1,800-second execution limit. Full configuration is in the archive.
The initial optimizer checkpoint is retained as evidence, but restarting
SLSQP from it would be a new protocol, not an exact continuation.

The next experiment adds smooth complete-region separation inequalities at
all 46 times, preserving 3 mm guidance, 25-degree original-relative caps,
40-degree/second correction speed and 5 mm floor depth. The last completed
candidate remains rejected: clearing one frame is insufficient. Verify any
new output with the prepared constraints replay after changing its study
path in a fresh copy. Do not relax acceptance or rebase the original motion.

## Wider project and separate review packets

The whole project remains offline general-purpose humanoid animation authoring,
including broad action prompts, editing, controls, scene/partner contact,
rig transfer, transitions and game exports. Fourteen release capabilities
remain unapproved in this historical Windows matrix. Numerical passes do
not replace action correctness, human ratings or timed animator cleanup.

The 65-clip developer review and two-clip original/corrected crawl review are
separate private ZIPs. On Mac, extract one, run `python3 serve.py` from its
folder, and open the printed URL in a WebGL browser. Windows `.cmd` launchers
are conveniences; do not run them on Mac. Enter your own ratings and export
the JSON; leave cleanup unperformed unless you actually edit. Review keys
and prefilled human ratings are not supplied.

Historical Kimodo generation/text encoding used the Windows CUDA/offload
environment. Recreating that stage requires separately licensed/downloaded
model weights and the source revisions in the saved generation record.
It has not been validated on Mac here. Native Windows executables and prior
Windows Godot captures do not prove Mac engine imports. Godot review/export
checks need a Mac build and a fresh audit. The saved-motion numerical wave
experiment itself has no Windows/CUDA dependency.

One detached Windows commit, `c1b783dce11ff4619de88f35965ff75d31cb35f9`, was
not on a remote ref. It is preserved on `handoff/windows-replay-c1b783d`.
It changes scene-pair replay and its tests; it is not automatically merged
into this historical wave branch or current Mac main.
