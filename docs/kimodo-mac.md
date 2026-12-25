# Refine a gray mannequin sequence with Kimodo on Apple Silicon

In [Studio](http://127.0.0.1:8768/animate), select an installed gray mannequin and **Run → roll → stand**. With the optional worker installed, **Refine with NVIDIA Kimodo** starts checked. Set each duration and generate. Uncheck it to run the fast procedural preset. A failed refinement reports an error and leaves your previous clip in place.

Strep supplies full-body key poses at selected points in the timed motion. The worker runs [NVIDIA Kimodo SOMA RP v1.2](https://huggingface.co/nvidia/Kimodo-SOMA-RP-v1.2) with an empty text input. It uses no text encoder service or Llama weights. This option applies only to the mannequin preset. Free-form prompts and PNGs keep their existing generation path.

## Install the optional worker

First [set up Studio and both gray mannequins](uploaded-character-motion.md#gray-human-mannequins). The preset works independently of the SprongMotion download. Keep the existing Studio Python environment separate. Run the following in a fresh shell from the Strep repository root with Git, curl, uv and native arm64 Python 3.12. The tested versions were Python 3.12.16 and uv 0.11.22.

Setup uses the network and downloads roughly 1.13 GB of model weights plus code and Python packages. Review [the upstream source license](https://github.com/nv-tlabs/kimodo/blob/e1c219c99b4b94ba48be1fb6a1cbc64ecee4c954/LICENSE) and [the model license](https://huggingface.co/nvidia/Kimodo-SOMA-RP-v1.2/blob/0e3c89024d896064b6851201373f7834784a386b/LICENSE). The source, licenses, environment and weights stay in the ignored `.local/realism` directory. These instructions assume a fresh installation.

```sh
set -e
base="$PWD/.local/realism"
mkdir -p "$base"
git clone --no-checkout https://github.com/nv-tlabs/kimodo.git "$base/kimodo"
git -C "$base/kimodo" -c core.autocrlf=false checkout --detach e1c219c99b4b94ba48be1fb6a1cbc64ecee4c954
uv venv --python python3.12 "$base/py"
py="$base/py/bin/python"

wheel="torch-2.10.0-2-cp312-none-macosx_11_0_arm64.whl"
curl -fLSs --retry 2 -o "$base/$wheel" \
  "https://files.pythonhosted.org/packages/d3/54/a2ba279afcca44bbd320d4e73675b282fcee3d81400ea1b53934efca6462/$wheel"
echo "13ec4add8c3faaed8d13e0574f5cd4a323c11655546f91fbe6afa77b57423574  $base/$wheel" | shasum -a 256 -c -
uv pip install --python "$py" "$base/$wheel" \
  numpy==2.5.5 scipy==1.18.1 safetensors==0.8.0 hydra-core==1.3.8 omegaconf==2.3.1 \
  transformers==5.1.0 peft==0.22.0 accelerate==1.16.0 huggingface-hub==1.33.0 \
  einops==0.8.2 pydantic==2.14.4 packaging==26.4 tqdm==4.70.2 pillow==13.0.0 \
  trimesh==5.2.6 bvhio==1.5.4 clarabel==0.11.1

"$base/py/bin/hf" download nvidia/Kimodo-SOMA-RP-v1.2 \
  --revision 0e3c89024d896064b6851201373f7834784a386b \
  --local-dir "$base/Kimodo-SOMA-RP-v1.2"
"$py" -I scripts/kimodo_worker.py --verify
"$py" -I -c 'import torch; assert torch.backends.mps.is_available(), "Apple MPS unavailable"'
```

Restart Studio from its usual environment and reload the page. A successful refined generation shows **Strep + NVIDIA Kimodo 1.2** alongside the frame count. A missing checkbox means Studio did not detect the installation. Check the directory names, interpreter, model files and MPS test above.

To run the end-to-end regression on both mannequins, use `STREP_TEST_KIMODO_MPS=1 python -m pytest -q tests/test_kimodo_refinement.py` in the Studio test environment. The default tests exercise timing, guide validation, rotation limits and worker failure handling without the model. See [measurements and remaining contact issues](uploaded-character-motion.md#refinement-on-apple-silicon) for the comparison at default timings.

## What the worker checks

The [worker](../scripts/kimodo_worker.py) verifies the upstream Python source and SOMA assets, model configuration, six normalization arrays and safetensors weights against pinned SHA-256 digests before loading the model. The `--verify` command runs these checks without importing PyTorch. A mismatch means the local files differ from the tested revision. Restore the matching checkout or download that revision again before retrying.

Studio starts a separate Python process with `-I` and offline Hugging Face access. It loads the model on the CPU, moves it to Apple MPS and allows PyTorch to use the CPU for unsupported operations. Refinement uses 30 diffusion steps, guidance weight 1.7 and seed 26. The 30 Hz guide includes the timeline endpoint. The worker returns the SOMA skeleton and motion to Strep for transfer and target-specific floor checks. Full-body conditioning can drift from the guide. Review the contacts and the transition through the shoulders before using a clip.
