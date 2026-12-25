import {
  defaultImageRig,
  imageJoints,
  imageBones,
  prepareImageCharacter,
  renderImagePose
} from './character-image-rig.mjs';
import { layoutImageSheet, exportImageSpriteSheet } from './character-image-export.mjs';

const $ = (id) => document.getElementById(id);
const svgNS = 'http://www.w3.org/2000/svg';
const modelPins = { pelvis: 'pelvis', neck: 'neck', head: 'head' };
for (const [side, prefix] of [
  ['left', 'l_'],
  ['right', 'r_']
]) {
  for (const part of ['Shoulder', 'Elbow', 'Wrist', 'Hip', 'Knee', 'Ankle'])
    modelPins[side + part] = prefix + part.toLowerCase();
}
let asset,
  clip,
  preview,
  ticket = 0,
  running = false,
  installed = false,
  kimodoAvailable = false,
  playing = false;
let startTime = 0,
  viewFrame = -1,
  animationRequest;
const urls = new Set();
const bodies = [...document.querySelectorAll('#mannequins button')];
const presetDurations = [...document.querySelectorAll('#runRollTiming input')];
let lastPromptMode = $('singleMode');
const partRows = () => [...$('parts').children];
const standingPrompt = 'Rise from the floor to stand upright and stay standing.';
const hybridLabel = 'SprongMotion + Kimodo 1.2';
const canRefinePrompt = () => installed && kimodoAvailable && !!asset?.body && !$('runRollMode').checked;
const motionFps = 20;
function partFrames(seconds) {
  const tenths = Math.round(seconds * 10);
  if (!Number.isFinite(seconds) || seconds < 0.5 || seconds > 10 || Math.abs(seconds * 10 - tenths) >= 1e-8)
    return NaN;
  return tenths * (motionFps / 10);
}

function updatePresetTotal() {
  const total = presetDurations.reduce((sum, input) => sum + Math.round(input.valueAsNumber * 10), 0);
  const last = presetDurations.at(-1);
  last.setCustomValidity('');
  const valid = presetDurations.every((input) => input.validity.valid);
  if (valid && total > 100) last.setCustomValidity('Shorten the preset to 10 seconds total or less.');
  $('runRollTotal').classList.toggle('error', !valid || total > 100);
  $('runRollTotal').textContent = valid
    ? total / 10 + ' s total · 10 s maximum'
    : 'Use 0.1 s steps. Allow at least 0.6 s to run, 0.8 s to roll and 0.6 s to stand.';
}
function updateTiming() {
  const timed = $('timedMode').checked;
  const preset = $('runRollMode').checked;
  $('runRollOption').hidden = !asset?.body;
  $('runRollMode').disabled = !asset?.body || running;
  $('runRollTiming').hidden = !preset;
  $('kimodoOption').hidden = !preset || !kimodoAvailable;
  $('kimodoRefinement').disabled = !preset || !kimodoAvailable || running;
  $('hybridOption').hidden = !canRefinePrompt();
  $('hybridRefinement').disabled = !canRefinePrompt() || running;
  for (const input of presetDurations) input.disabled = !preset || running;
  if (preset) updatePresetTotal();
  $('singlePrompt').hidden = $('singleDuration').hidden = timed || preset;
  $('timedPrompt').hidden = !timed;
  $('promptOptions').hidden = preset;
  $('prompt').disabled = $('seconds').disabled = timed || preset || running;
  $('seed').disabled = preset || running;
  $('singleMode').disabled = $('timedMode').disabled = running;
  const rows = partRows();
  let end = 0;
  for (const [i, row] of rows.entries()) {
    const label = 'Part ' + (i + 1);
    row.setAttribute('aria-label', label);
    row.querySelector('.part-number').textContent = label;
    const remove = row.querySelector('.remove-part');
    remove.setAttribute('aria-label', 'Remove part ' + (i + 1));
    remove.disabled = rows.length <= 2 || running;
    const prompt = row.querySelector('.part-prompt');
    const duration = row.querySelector('.part-seconds');
    prompt.disabled = duration.disabled = !timed || running;
    row.querySelector('.stand-preset').disabled = !timed || running;
    const start = end;
    end = start + partFrames(duration.valueAsNumber);
    row.querySelector('.part-range').textContent = Number.isFinite(end)
      ? start / motionFps + '–' + end / motionFps + ' s'
      : '';
  }
  $('addPart').disabled = running || rows.length >= 8;
  const overLimit = end > 10 * motionFps;
  $('timingTotal').classList.toggle('error', overLimit);
  $('timingTotal').textContent = Number.isFinite(end)
    ? end / motionFps + ' s total' + (overLimit ? ' · 10 s maximum' : '')
    : 'Use 0.5–10 s per part in 0.1 s steps.';
}
function addPart(prompt, seconds, placeholder = 'Describe the movement') {
  const row = $('partTemplate').content.firstElementChild.cloneNode(true);
  const action = row.querySelector('.part-prompt');
  action.value = prompt;
  action.placeholder = placeholder;
  const preset = row.querySelector('.stand-preset');
  preset.title = standingPrompt;
  // Keep the original text with its row, even if another part is added later.
  let original;
  preset.onclick = () => {
    const apply = original === undefined;
    if (apply) {
      original = action.value;
      action.value = standingPrompt;
    } else {
      action.value = original;
      original = undefined;
    }
    action.rows = apply ? 3 : 1; // Fallback for browsers without field-sizing.
    preset.parentElement.classList.toggle('applied', apply);
    preset.textContent = apply ? 'Restore previous prompt' : 'Get up and stand';
    preset.title = apply ? original : standingPrompt;
    action.focus();
  };
  row.querySelector('.part-seconds').value = seconds;
  row.querySelector('.remove-part').onclick = () => {
    const neighbor = row.nextElementSibling || row.previousElementSibling;
    row.remove();
    updateTiming();
    neighbor.querySelector('.part-prompt').focus();
  };
  $('parts').append(row);
  return action;
}
function changeMode() {
  if (!$('runRollMode').checked) lastPromptMode = $('timedMode').checked ? $('timedMode') : $('singleMode');
  if ($('timedMode').checked && !partRows().length) {
    const prompt = $('prompt').value;
    addPart(prompt, prompt.trim() ? $('seconds').value : 2, 'Run forward');
    addPart('', 1, 'Roll forward');
  }
  controls();
}
$('singleMode').onchange = $('timedMode').onchange = $('runRollMode').onchange = changeMode;
$('runRollTiming').oninput = updatePresetTotal;
$('kimodoRefinement').onchange = $('hybridRefinement').onchange = controls;
$('parts').oninput = (e) => {
  if (e.target.matches('.part-seconds')) updateTiming();
};
$('addPart').onclick = () => {
  const action = addPart('', 1);
  updateTiming();
  action.focus();
};
updateTiming();

function motionRequest() {
  if ($('runRollMode').checked) {
    return {
      kind: 'rig',
      preset: $('runRollMode').value,
      asset_id: asset.info.id,
      ...(kimodoAvailable && $('kimodoRefinement').checked ? { refine: 'kimodo' } : {}),
      durations: presetDurations.map((input) => input.valueAsNumber)
    };
  }
  const base = { kind: asset.kind, seed: Number($('seed').value) };
  if (canRefinePrompt() && $('hybridRefinement').checked) {
    // Use the immutable saved profile and leave any pending mapping edits untouched.
    const info = asset.info;
    const edited = [...$('mapping').querySelectorAll('select')].some(
      (field) => field.value !== String(mappedNode(info, field.dataset.role) ?? '')
    );
    if (!info.profile_id || edited) throw Error('Restore the default mannequin mapping or uncheck refinement.');
    Object.assign(base, { refine: 'hybrid', asset_id: info.id, profile_id: info.profile_id });
  }
  const validPrompt = (prompt) => prompt && new TextEncoder().encode(prompt).length <= 512;
  if (!$('timedMode').checked) {
    const prompt = $('prompt').value.trim();
    if (!validPrompt(prompt)) throw Error('Enter a movement of up to 512 UTF-8 bytes.');
    return { ...base, prompt, seconds: Number($('seconds').value) };
  }
  const segments = partRows().map((row, i) => {
    const prompt = row.querySelector('.part-prompt').value.trim();
    const seconds = row.querySelector('.part-seconds').valueAsNumber;
    if (!validPrompt(prompt)) throw Error('Enter a movement of up to 512 UTF-8 bytes for part ' + (i + 1) + '.');
    if (!Number.isFinite(partFrames(seconds))) throw Error('Use 0.5–10 s in 0.1 s steps for part ' + (i + 1) + '.');
    return { prompt, seconds };
  });
  if (segments.length < 2 || segments.length > 8) throw Error('Use 2–8 timed parts.');
  if (segments.reduce((frames, part) => frames + partFrames(part.seconds), 0) > 10 * motionFps)
    throw Error('Shorten the timed parts to 10 seconds total or less.');
  return { ...base, segments };
}

function status(message, error = false) {
  $('status').textContent = message;
  $('status').classList.toggle('error', error);
}
async function request(path, options) {
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw Error(data.error || 'Local request failed.');
  return data;
}
const post = (path, body) =>
  request(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  });
function controls() {
  const preset = $('runRollMode').checked;
  $('generate').disabled = !asset || running || (preset ? !asset.body : !installed);
  $('mappingPanel').hidden = asset?.kind !== 'rig' || preset;
  if (preset) {
    $('engine').textContent = kimodoAvailable && $('kimodoRefinement').checked
      ? 'Strep + NVIDIA Kimodo 1.2 · Local'
      : 'Procedural motion · Standard mannequin rig';
  } else if (canRefinePrompt() && $('hybridRefinement').checked) {
    $('engine').textContent = hybridLabel + ' · Local';
  } else {
    $('engine').textContent = installed
      ? 'SprongMotion · Local CPU'
      : 'Install the local model with python3 scripts/sprong_motion.py setup';
  }
  $('engineDot').classList.toggle('ready', preset || installed);
  $('file').disabled = running;
  $('godotZip').disabled = running;
  for (const button of bodies) {
    button.disabled = running;
    button.setAttribute('aria-pressed', String(asset?.body === button.dataset.body));
  }
  document.querySelectorAll('.choose, #editPins, #mapping select').forEach((el) => {
    el.disabled = running;
  });
  $('play').disabled = $('seek').disabled = !clip || running;
  updateTiming();
}
function stop() {
  playing = false;
  cancelAnimationFrame(animationRequest);
  $('play').textContent = 'Play';
}
function resetClip() {
  stop();
  clip = null;
  viewFrame = -1;
  for (const url of urls) URL.revokeObjectURL(url);
  urls.clear();
  $('exports').hidden = $('sheet').hidden = $('manifest').hidden = true;
  $('download').hidden = $('godotZip').hidden = $('makeSheet').hidden = true;
  $('seek').value = $('seek').max = 0;
  $('time').textContent = '0.00 s';
  $('activePart').hidden = true;
  $('activePart').textContent = '';
  controls();
}
function showStage(id) {
  for (const name of ['empty', 'threeCanvas', 'pinView', 'spriteCanvas'])
    $(name).toggleAttribute('hidden', name !== id);
}
function element(name, attrs) {
  const el = document.createElementNS(svgNS, name);
  for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
  return el;
}
function drawPins() {
  const { rig, pixels, url } = asset;
  const { width: w, height: h } = pixels,
    view = $('pinView');
  showStage('pinView');
  $('pinHint').hidden = false;
  $('editPins').hidden = true;
  view.setAttribute('viewBox', [0, 0, w, h].join(' '));
  const img = element('image', { href: url, width: w, height: h });
  const lines = imageBones.map(() => element('line', { stroke: '#a7e8d2', 'stroke-width': 1.4 }));
  const pins = imageJoints.map((name) => {
    const pin = element('circle', {
      r: Math.max(3, Math.min(w, h) * 0.014),
      fill: '#b0f4db',
      stroke: '#182e27',
      'stroke-width': 1.4,
      tabindex: 0,
      role: 'button',
      'aria-label': name
    });
    const title = element('title', {});
    title.textContent = name;
    pin.append(title);
    function move(x, y) {
      rig.joints[name] = [Math.max(0, Math.min(1, x)), Math.max(0, Math.min(1, y))];
      update();
      status('Adjusted ' + name + '. Generate to use this pose.');
    }
    pin.onpointerdown = (event) => {
      if (!running) {
        pin.setPointerCapture(event.pointerId);
        pin.focus();
      }
    };
    pin.onpointermove = (event) => {
      if (running || !pin.hasPointerCapture(event.pointerId)) return;
      const p = new DOMPoint(event.clientX, event.clientY).matrixTransform(view.getScreenCTM().inverse());
      move(p.x / w, p.y / h);
    };
    pin.onkeydown = (event) => {
      const keys = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
      if (running || !keys[event.key]) return;
      event.preventDefault();
      const [x, y] = rig.joints[name],
        [dx, dy] = keys[event.key];
      move(x + dx / w, y + dy / h);
    };
    return pin;
  });
  function update() {
    imageJoints.forEach((name, i) => {
      const [x, y] = rig.joints[name];
      pins[i].setAttribute('cx', x * w);
      pins[i].setAttribute('cy', y * h);
    });
    imageBones.forEach(([a, b], i) => {
      const [ax, ay] = rig.joints[a],
        [bx, by] = rig.joints[b];
      for (const [key, value] of Object.entries({ x1: ax * w, y1: ay * h, x2: bx * w, y2: by * h }))
        lines[i].setAttribute(key, value);
    });
  }
  view.replaceChildren(img, ...lines, ...pins);
  update();
}
async function readImage(file) {
  const header = new DataView(await file.slice(0, 24).arrayBuffer());
  if (header.byteLength < 24 || header.getUint32(0) !== 0x89504e47 || header.getUint32(4) !== 0x0d0a1a0a)
    throw Error('Choose a valid PNG.');
  const w = header.getUint32(16),
    h = header.getUint32(20);
  if (!w || !h || w * h > 16000000) throw Error('Choose a PNG with at most 16 million pixels.');
  const scale = Math.min(1, 384 / Math.max(w, h)),
    canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(w * scale));
  canvas.height = Math.max(1, Math.round(h * scale));
  const bitmap = await createImageBitmap(file);
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height);
  const rig = defaultImageRig();
  prepareImageCharacter(pixels, rig);
  return { kind: 'image', pixels, rig, url: URL.createObjectURL(file) };
}
function mappedNode(info, role) {
  const mapped = info.profile.mapping[role];
  if (typeof mapped === 'string')
    return info.inventory.nodes.find((node) => node.skin_joint && node.name === mapped)?.index;
  return mapped;
}
function mappingPanel(info) {
  const nodes = info.inventory.nodes.filter((x) => x.skin_joint);
  const fields = info.roles.map((role) => {
    const field = document.createElement('label'),
      select = document.createElement('select');
    field.textContent = role.name + (role.required ? ' *' : '');
    select.dataset.role = role.name;
    select.replaceChildren(
      new Option('Choose bone', ''),
      ...nodes.map((node) => new Option(node.name || 'Node ' + node.index, String(node.index)))
    );
    select.value = String(mappedNode(info, role.name) ?? '');
    select.onchange = () => {
      status('Bone mapping changed. Generate to use it.');
    };
    field.append(select);
    return field;
  });
  $('mapping').replaceChildren(...fields);
  $('mappingPanel').open = info.roles.some((r) => r.required && info.profile.mapping[r.name] === undefined);
}
async function loadRig(url, index) {
  if (!preview) {
    const { createRigPreview } = await import('./character-motion-preview.mjs');
    preview = createRigPreview($('threeCanvas'));
  }
  return preview.load(url, index, Boolean(asset?.body));
}
async function loadFile(file, example = null) {
  if ((!file && !example) || running) return;
  if (!example && $('runRollMode').checked) lastPromptMode.checked = true;
  const id = ++ticket;
  resetClip();
  preview?.clear();
  if (asset?.url) URL.revokeObjectURL(asset.url);
  asset = null;
  controls();
  showStage('empty');
  $('mappingPanel').hidden = $('pins').hidden = $('replace').hidden = true;
  $('assetName').textContent = 'Preview';
  $('format').textContent = '';
  try {
    let next;
    if (example) {
      status('Opening gray mannequin…');
      const info = await request('/api/characters/' + example.id);
      next = { kind: 'rig', body: example.body, name: info.name, info };
    } else {
      if (file.size > 32 * 1024 * 1024) throw Error('Choose a file up to 32 MiB.');
      const type = file.name.split('.').pop().toLowerCase();
      if (!['glb', 'png'].includes(type)) throw Error('Choose a rigged GLB or a transparent PNG.');
      status('Opening ' + file.name + '…');
      if (type === 'png') {
        next = await readImage(file);
      } else {
        const info = await request('/api/characters/import', {
          method: 'POST',
          headers: { 'Content-Type': 'application/octet-stream', 'X-Filename': encodeURIComponent(file.name) },
          body: file
        });
        next = { kind: 'rig', info };
      }
      next.name = file.name;
    }
    if (id !== ticket) {
      if (next.url) URL.revokeObjectURL(next.url);
      return;
    }
    asset = next;
    $('assetName').textContent = asset.name;
    $('replace').hidden = false;
    $('format').textContent =
      asset.kind === 'image' ? asset.pixels.width + ' × ' + asset.pixels.height + ' px' : 'Rigged GLB';
    if (asset.kind === 'image') {
      $('pins').hidden = false;
      drawPins();
      status('Check the joint positions, then describe a movement.');
    } else {
      mappingPanel(asset.info);
      showStage('threeCanvas');
      status(example ? 'Choose a motion and set the timing.' : 'Check the bone mapping, then describe a movement.');
      await loadRig(asset.info.glb_url);
    }
  } catch (e) {
    if (id === ticket) status(e.message, true);
  }
  if (id === ticket) controls();
}
function imageAnimation(reply) {
  const indices = Object.fromEntries(imageJoints.map((n) => [n, reply.joint_names.indexOf(modelPins[n])]));
  if (Object.values(indices).some((i) => i < 0))
    throw Error('Generated skeleton is missing an image landmark.');
  const origin = reply.joint_positions[0][indices.pelvis];
  const neck = reply.joint_positions[0][indices.neck];
  const torso = Math.hypot(...neck.map((v, i) => v - origin[i]));
  const [hipPin, neckPin] = [asset.rig.joints.pelvis, asset.rig.joints.neck];
  const aspect = asset.pixels.width / asset.pixels.height;
  const imageTorso = Math.hypot((hipPin[0] - neckPin[0]) * aspect, hipPin[1] - neckPin[1]);
  const poses = reply.joint_positions.map((frame) => {
    const directions = {};
    for (const [a, b] of imageBones) {
      const p = frame[indices[a]],
        q = frame[indices[b]];
      const x = q[0] - p[0],
        y = p[1] - q[1];
      if (Math.hypot(x, y) > 1e-5) directions[b] = [x, y];
    }
    // Sideways/depth travel is supplied separately for use by a game engine.
    return { directions, offset: [0, ((origin[1] - frame[indices.pelvis][1]) * imageTorso) / torso] };
  });
  const character = prepareImageCharacter(asset.pixels, asset.rig);
  const layout = layoutImageSheet(character, poses, { fps: reply.fps });
  return {
    poses,
    character,
    region: layout.sourceRegion,
    root: reply.joint_positions.map((f) => f[indices.pelvis])
  };
}
function drawFrame(index) {
  if (!clip || index === viewFrame) return;
  viewFrame = index;
  $('seek').value = index;
  const seconds = index / clip.fps;
  $('time').textContent = seconds.toFixed(2) + ' s';
  if (clip.segments) {
    const part = clip.segments.findIndex((s) => index >= s.start_frame && index < s.end_frame);
    if (part >= 0) {
      $('activePart').textContent = 'Part ' + (part + 1) + ' · ' + clip.segments[part].prompt;
      $('activePart').hidden = false;
    }
  }
  if (!clip.poses) {
    preview?.frame(seconds);
    return;
  }
  const image = renderImagePose(clip.character, clip.poses[index], clip.region);
  const canvas = $('spriteCanvas');
  if (canvas.width !== image.width || canvas.height !== image.height) {
    canvas.width = image.width;
    canvas.height = image.height;
  }
  canvas.getContext('2d').putImageData(new ImageData(image.data, image.width, image.height), 0, 0);
}
function tick(t) {
  if (!playing || !clip) return;
  drawFrame(Math.floor(((t - startTime) * clip.fps) / 1000) % clip.frames);
  animationRequest = requestAnimationFrame(tick);
}
$('play').onclick = () => {
  if (playing) return stop();
  if (!clip) return;
  playing = true;
  $('play').textContent = 'Pause';
  startTime = performance.now() - (Math.max(viewFrame, 0) * 1000) / clip.fps;
  animationRequest = requestAnimationFrame(tick);
};
$('seek').oninput = () => {
  stop();
  drawFrame(Number($('seek').value));
};
$('editPins').onclick = () => {
  resetClip();
  drawPins();
  status('Adjust the joints, then generate again.');
};
$('generateForm').onsubmit = async (event) => {
  event.preventDefault();
  if ($('generate').disabled) return;
  let payload;
  try {
    payload = motionRequest();
  } catch (e) {
    status(e.message, true);
    return;
  }
  running = true;
  ticket++;
  stop();
  controls();
  try {
    if (payload.refine === 'hybrid') status('Generating with SprongMotion and refining with Kimodo…');
    else status(payload.refine ? 'Refining the preset with NVIDIA Kimodo…' : 'Generating motion on your CPU…');
    if (asset.kind === 'rig' && !payload.preset && !payload.refine) {
      const mapping = {};
      for (const field of $('mapping').querySelectorAll('select'))
        if (field.value !== '') mapping[field.dataset.role] = Number(field.value);
      const info = asset.info;
      const profile = { ...info.profile, mapping };
      if (profile.axis_alignment_xyzw) {
        profile.axis_alignment_xyzw = Object.fromEntries(
          Object.entries(profile.axis_alignment_xyzw).filter(
            ([role]) => mapping[role] !== undefined && mapping[role] === mappedNode(info, role)
          )
        );
      }
      const saved = await post('/api/characters/profile', { asset_id: info.id, profile });
      Object.assign(payload, { asset_id: info.id, profile_id: saved.profile_id });
    }
    const reply = await post('/api/character-motion', payload);
    const next = asset.kind === 'image' ? { ...reply, ...imageAnimation(reply), request: payload } : reply;
    resetClip();
    clip = next;
    if (asset.kind === 'image') {
      $('editPins').hidden = false;
      $('pinHint').hidden = true;
      showStage('spriteCanvas');
      $('makeSheet').hidden = false;
    } else {
      showStage('threeCanvas');
      $('download').href = reply.url;
      $('download').download = fileStem() + '-animated.glb';
      $('download').hidden = $('godotZip').hidden = false;
    }
    $('exports').hidden = false;
    $('seek').max = reply.frames - 1;
    if (asset.kind === 'rig') await loadRig(reply.url, reply.animation_index);
    drawFrame(0);
    const check = reply.floor ? ` Floor checked at ${reply.floor.sample_hz} Hz.` : '';
    let source = payload.preset ? 'Procedural preset ·' : 'Generated';
    if (reply.backend === 'kimodo-soma-rp-v1.2-guided') source = 'Strep + NVIDIA Kimodo 1.2 ·';
    if (reply.backend === 'sprong-kimodo-v1') source = `${hybridLabel} · ${reply.treatment} ·`;
    status(`${source} ${reply.frames} frames at ${reply.fps} fps.${check}`);
  } catch (e) {
    status(e.message, true);
  } finally {
    running = false;
    controls();
  }
};
function fileStem() {
  return asset.name.replace(/\.[^.]+$/, '');
}
$('godotZip').onclick = async () => {
  if (!clip?.url || running) return;
  running = true;
  controls();
  try {
    // Godot reads the sidecar on first import. Keep both names identical
    // apart from the .import extension, with no user-controlled ZIP paths.
    const stem = fileStem().replace(/[^a-zA-Z0-9_-]+/g, '-').slice(0, 80) || 'Character';
    const name = stem + '-animated.glb';
    const bytes = async (url) => {
      const response = await fetch(url);
      if (!response.ok) throw Error('Could not load the files for Godot.');
      return new Uint8Array(await response.arrayBuffer());
    };
    const [{ zipSync }, glb, settings] = await Promise.all([
      import('three/addons/libs/fflate.module.js'), bytes(clip.url), bytes('/godot_prompt_animation.cfg')
    ]);
    const sidecar = new TextDecoder().decode(settings).replace(/^animation\/fps=\d+/m, 'animation/fps=' + clip.fps);
    const zip = zipSync({ [name]: glb, [name + '.import']: new TextEncoder().encode(sidecar) }, { level: 0 });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob([zip], { type: 'application/zip' }));
    link.download = stem + '-godot.zip';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    status(`Extract both files into a fresh folder in your Godot project before importing. The settings keep the ${clip.fps} fps animation keys.`);
  } catch (e) {
    status(e.message, true);
  } finally {
    running = false;
    controls();
  }
};
function fileLink(id, blob, name) {
  const url = URL.createObjectURL(blob);
  urls.add(url);
  const link = $(id);
  link.href = url;
  link.download = name;
  link.hidden = false;
}
$('makeSheet').onclick = async () => {
  if (!clip?.poses || running) return;
  running = true;
  controls();
  $('makeSheet').disabled = true;
  status('Rendering the sprite sheet…');
  try {
    const { blob, manifest } = await exportImageSpriteSheet(clip.character, clip.poses, { fps: clip.fps });
    fileLink('sheet', blob, fileStem() + '-sprites.png');
    const meta = {
      ...manifest,
      ...(clip.segments ? { segments: clip.segments } : { prompt: clip.request.prompt }),
      seed: clip.seed,
      model: clip.backend,
      projection: 'Front XY, horizontal root travel in separate world-space metres',
      root_positions_m: clip.root,
      image_rig: asset.rig
    };
    fileLink(
      'manifest',
      new Blob([JSON.stringify(meta)], { type: 'application/json' }),
      fileStem() + '-frames.json'
    );
    $('makeSheet').hidden = true;
    status('Sprite sheet and frame data are ready.');
  } catch (e) {
    status(e.message, true);
  } finally {
    running = false;
    controls();
    $('makeSheet').disabled = false;
  }
};
document.querySelectorAll('.choose').forEach((el) => (el.onclick = () => $('file').click()));
$('file').onchange = (event) => {
  const file = event.target.files[0];
  event.target.value = '';
  loadFile(file);
};
$('stage').ondragover = (e) => {
  e.preventDefault();
  $('stage').classList.add('drag');
};
$('stage').ondragleave = () => $('stage').classList.remove('drag');
$('stage').ondrop = (e) => {
  e.preventDefault();
  $('stage').classList.remove('drag');
  loadFile(e.dataTransfer.files[0]);
};
try {
  const result = await request('/api/character-motion');
  installed = result.installed;
  kimodoAvailable = result.kimodo_refinement === true;
  $('kimodoRefinement').checked = kimodoAvailable;
  for (const button of bodies) {
    const body = button.dataset.body;
    const id = result.mannequins?.[body];
    if (!id) continue;
    $('mannequins').hidden = button.hidden = false;
    button.onclick = () => {
      if (asset?.body !== body) return loadFile(null, { id, body });
    };
  }
  controls();
  // Don't replace a file that the user dropped while Studio was starting.
  if (!ticket) await bodies.find((button) => !button.hidden)?.onclick();
} catch (e) {
  status(e.message, true);
}
