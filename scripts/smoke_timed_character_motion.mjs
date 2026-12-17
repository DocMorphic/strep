// Run against a provisioned Studio and two local character files.
// node scripts/smoke_timed_character_motion.mjs <rig.glb> <image.png> <output> [Studio URL]
import assert from 'node:assert/strict';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { basename, join } from 'node:path';
import { createHash } from 'node:crypto';

const [rig, image, output, url = 'http://127.0.0.1:8768/animate'] = process.argv.slice(2);
if (!rig || !image || !output) throw Error('Provide the character GLB, transparent PNG and output directory.');
const { chromium } = await import(process.env.STREP_PLAYWRIGHT_MODULE || 'playwright');
const browser = await chromium.launch({
  executablePath: process.env.STREP_CHROMIUM_BINARY || undefined,
  args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader']
});
const page = await browser.newPage({ viewport: { width: 1370, height: 850 }, deviceScaleFactor: 1 });
page.setDefaultTimeout(90000);
const errors = [];
page.on('pageerror', (error) => errors.push(error.message));
const prompts = ['Run forward.', 'Do a forward roll.', 'Get back up and stand.'];
const parts = page.locator('#parts .part');
const digest = (data) => createHash('sha256').update(data).digest('hex');

async function generate(kind, runSeconds, movements = prompts) {
  await parts.locator('.part-seconds').nth(0).fill(String(runSeconds));
  const seconds = [runSeconds, 1.5, 1.5];
  const boundaries = [0, runSeconds * 20, (runSeconds + 1.5) * 20, (runSeconds + 3) * 20];
  const schedule = movements.map((prompt, i) => ({
    prompt, seconds: seconds[i], seed: 27 + i, start_frame: boundaries[i], end_frame: boundaries[i + 1]
  }));
  const posted = page.waitForResponse((response) =>
    response.url().endsWith('/api/character-motion') && response.request().method() === 'POST');
  await page.locator('#generate').click();
  const response = await posted;
  const data = await response.json();
  assert.ok(response.ok(), JSON.stringify(data));
  const request = response.request().postDataJSON();
  assert.equal(request.kind, kind);
  assert.deepEqual(request.segments, schedule.map(({prompt, seconds}) => ({prompt, seconds})));
  assert.equal(request.seed, 27);
  assert.ok(!('prompt' in request) && !('seconds' in request));
  assert.deepEqual(data.segments, schedule);
  assert.equal(data.fps, 20);
  assert.equal(data.frames, boundaries.at(-1));
  if (kind === 'rig') {
    assert.equal(data.floor.sample_hz, 240);
    assert.equal(data.floor.samples, data.frames * 12 + 1);
    assert.ok(data.floor.minimum_y_m >= 0);
    assert.ok(data.floor.maximum_lift_m >= 0);
  } else {
    assert.equal(data.floor, undefined);
  }
  await page.waitForFunction((last) => {
    const seek = document.getElementById('seek');
    return !seek.disabled && Number(seek.max) === last;
  }, data.frames - 1);
  for (const [i, part] of schedule.entries()) {
    for (const frame of [part.start_frame, part.end_frame - 1]) {
      await seek(frame);
      assert.equal(await page.locator('#activePart').innerText(), 'Part ' + (i + 1) + ' · ' + part.prompt);
    }
  }
  return data;
}

async function seek(frame) {
  await page.locator('#seek').evaluate((slider, frame) => {
    slider.value = String(frame);
    slider.dispatchEvent(new Event('input', { bubbles: true }));
  }, frame);
  await page.evaluate(() => new Promise(requestAnimationFrame));
}

async function download(id, name) {
  const link = page.locator(id);
  await link.waitFor({state: 'visible'});
  const received = page.waitForEvent('download');
  await link.click();
  const file = await received;
  assert.equal(await file.failure(), null);
  const path = join(output, name);
  await file.saveAs(path);
  return readFile(path);
}

function gltf(bytes) {
  assert.equal(bytes.toString('utf8', 0, 4), 'glTF');
  return JSON.parse(bytes.toString('utf8', 20, 20 + bytes.readUInt32LE(12)));
}

function firstInversion(reply) {
  const head = reply.joint_names.indexOf('head'), pelvis = reply.joint_names.indexOf('pelvis');
  assert.ok(head >= 0 && pelvis >= 0);
  return reply.joint_positions.findIndex((pose) => pose[head][1] < pose[pelvis][1]);
}

try {
  await mkdir(output, {recursive: true});
  await page.goto(url);
  const setup = await page.request.get(new URL('/api/character-motion', url).href);
  const { mannequins: examples } = await setup.json();
  if (examples?.male && examples?.female) {
    await page.locator('#mannequins [data-body=male][aria-pressed=true]').waitFor();
    await page.locator('#mannequins [data-body=female]').click();
    await page.locator('#mannequins [data-body=female][aria-pressed=true]').waitFor();
    assert.equal(await page.locator('#mappingPanel[open]').count(), 0);
  }
  await page.locator('#file').setInputFiles(rig);
  await page.locator('#threeCanvas').waitFor({state: 'visible'});
  assert.equal(await page.locator('#mannequins [aria-pressed=true]').count(), 0);
  await page.locator('#timedMode').check();
  await page.locator('#addPart').click();
  for (const [i, prompt] of prompts.entries()) await parts.locator('.part-prompt').nth(i).fill(prompt);
  for (const i of [1, 2]) await parts.locator('.part-seconds').nth(i).fill('1.5');
  await page.locator('#seed').fill('27');
  const generated = await generate('rig', 2);
  const stem = basename(rig).replace(/\.glb$/i, '').replaceAll('_', '-');
  const bytes = await download('#download', stem + '-timed.glb');
  const zip = await download('#godotZip', stem + '-godot.zip');
  const { unzipSync } = await import('../assets/viewer/node_modules/three/examples/jsm/libs/fflate.module.js');
  const files = unzipSync(zip);
  const name = Object.keys(files).find((key) => key.endsWith('.glb'));
  assert.match(name, /^[a-zA-Z0-9_-]+-animated\.glb$/);
  assert.deepEqual(Object.keys(files).sort(), [name, name + '.import']);
  assert.deepEqual(Buffer.from(files[name]), bytes);
  assert.deepEqual(Buffer.from(files[name + '.import']),
    await readFile(new URL('./godot_prompt_animation.cfg', import.meta.url)));
  const original = gltf(await readFile(rig)), exported = gltf(bytes);
  const prior = original.animations || [];
  assert.deepEqual(exported.animations.slice(0, -1), prior);
  assert.deepEqual(exported.meshes, original.meshes);
  assert.deepEqual(exported.skins, original.skins);
  assert.equal(generated.animation_index, prior.length);
  assert.deepEqual(exported.animations.at(-1).extras.strep_timeline,
    {fps: generated.fps, frames: generated.frames, segments: generated.segments});

  if (process.env.STREP_CAPTURE_TIMED_FRAMES === '1') {
    const canvas = page.locator('#threeCanvas');
    const box = await canvas.boundingBox();
    // Orbit to profile so forward movement and the rotation remain distinguishable.
    const x = box.x + box.width / 2, y = box.y + box.height / 2;
    await page.mouse.move(x, y); await page.mouse.down();
    await page.mouse.move(x + box.height * 0.23, y + 5, {steps: 12});
    await page.mouse.up();
    await mkdir(join(output, 'frames'), {recursive: true});
    for (let frame = 0; frame < generated.frames; frame += 2) {
      await seek(frame);
      await canvas.screenshot({path: join(output, 'frames', String(frame).padStart(3, '0') + '.png')});
    }
  }

  const longerRig = await generate('rig', 3);
  const longerBytes = await download('#download', stem + '-run-3s.glb');
  const longer = gltf(longerBytes);
  assert.deepEqual(longer.animations.slice(0, -1), prior);
  assert.deepEqual(longer.animations.at(-1).extras.strep_timeline,
    {fps: longerRig.fps, frames: longerRig.frames, segments: longerRig.segments});

  const ending = 'Rise from the floor to stand upright and stay standing.';
  const last = parts.nth(2);
  const movement = last.locator('.part-prompt');
  const preset = page.getByRole('button', {name: 'Get up and stand'});
  const restore = last.getByRole('button', {name: 'Restore previous prompt'});
  assert.equal(await preset.count(), 1);
  await preset.click();
  assert.equal(await movement.inputValue(), ending);
  assert.equal(await last.locator('.part-seconds').inputValue(), '1.5');
  assert.equal(await page.locator('#timingTotal').innerText(), '6 s total');
  await movement.fill('Stand up and wave.');
  await page.locator('#addPart').click();
  assert.equal(await movement.inputValue(), 'Stand up and wave.');
  assert.equal(await preset.count(), 1);
  await restore.click();
  assert.equal(await movement.inputValue(), prompts[2]);
  await parts.last().locator('.remove-part').click();
  await preset.click();
  const standing = await generate('rig', 2, [...prompts.slice(0, -1), ending]);
  const standingGLB = gltf(await download('#download', stem + '-stand.glb'));
  assert.deepEqual(standingGLB.animations.at(-1).extras.strep_timeline.segments, standing.segments);
  await restore.click();
  assert.equal(await movement.inputValue(), prompts[2]);
  await page.locator('#file').setInputFiles(image);
  await page.locator('#pinView').waitFor({state: 'visible'});
  const twoSeconds = await generate('image', 2);
  assert.equal(await page.locator('#godotZip').isVisible(), false);
  await page.locator('#makeSheet').click();
  const manifest = JSON.parse(await download('#manifest', 'image-frames.json'));
  assert.deepEqual(manifest.segments, twoSeconds.segments);
  assert.equal(manifest.frames.length, twoSeconds.frames);
  const atlas = await download('#sheet', 'image-sprites.png');
  assert.equal(atlas.readUInt32BE(0), 0x89504e47);
  const threeSeconds = await generate('image', 3);
  assert.notDeepEqual(twoSeconds.joint_positions[50], threeSeconds.joint_positions[50]);
  const inversions = [twoSeconds, threeSeconds].map(firstInversion);
  for (const [i, reply] of [twoSeconds, threeSeconds].entries()) {
    const roll = reply.segments[1];
    assert.ok(inversions[i] >= roll.start_frame && inversions[i] < roll.end_frame,
      'The first inversion should land inside its specified roll interval');
  }
  assert.deepEqual(errors, []);
  const checks = {
    rig: {file: basename(rig), sha256: digest(bytes), originalClips: prior.length,
          frames: generated.frames, segments: generated.segments, retimedSha256: digest(longerBytes)},
    sprite: {file: basename(image), frames: manifest.frames.length, atlasSha256: digest(atlas)},
    runTimingChange: {rollStarts: [twoSeconds.segments[1].start_frame, threeSeconds.segments[1].start_frame],
                      firstUpsideDownFrame: inversions, fps: twoSeconds.fps}
  };
  await writeFile(join(output, 'browser-checks.json'), JSON.stringify(checks, null, 2) + '\n');
  console.log(JSON.stringify(checks, null, 2));
} finally {
  await browser.close();
}
