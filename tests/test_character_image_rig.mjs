import test from 'node:test';
import assert from 'node:assert/strict';
import {
  defaultImageRig, validateImageRig, poseImageRig, prepareImageCharacter, renderImagePose, imagePoseBounds,
} from '../scripts/character-image-rig.mjs';
import {layoutImageSheet} from '../scripts/character-image-export.mjs';

function example() {
  const width = 96, height = 96, data = new Uint8ClampedArray(width * height * 4);
  function paint(x0, y0, x1, y1, color) {
    for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) data.set(color, (y * width + x) * 4);
  }
  paint(44, 24, 53, 56, [200, 0, 0, 255]);
  paint(78, 45, 85, 52, [0, 170, 80, 128]);
  paint(11, 45, 18, 52, [23, 50, 180, 255]);
  return {width, height, data};
}
function centroid(frame, channel, value) {
  let n = 0, sx = 0, sy = 0;
  for (let y = 0; y < frame.height; y++) for (let x = 0; x < frame.width; x++) {
    const i = (y * frame.width + x) * 4;
    if (frame.data[i + channel] === value && frame.data[i + 3]) {n++; sx += x; sy += y;}
  }
  assert.ok(n > 0, 'expected texture color to survive');
  return [sx / n, sy / n];
}
const dist = ([x, y], [a, b]) => Math.hypot(x - a, y - b);

test('validates landmark edits and isolates defaults', () => {
  const rig = defaultImageRig();
  rig.joints.head[0] = -1;
  assert.throws(() => validateImageRig(rig), /inside/);
  assert.equal(defaultImageRig().joints.head[0], 0.5);
  rig.joints.head = rig.joints.neck;
  assert.throws(() => validateImageRig(rig), /Separate/);
});

test('target directions rotate only that branch and preserve pixel bone lengths on nonsquare images', () => {
  const rig = defaultImageRig(), aspect = 2;
  const p = poseImageRig(rig, {directions: {leftWrist: [0, -1]}}, aspect).joints;
  const a = rig.joints.leftElbow, b = rig.joints.leftWrist;
  assert.ok(Math.abs(p.leftWrist[0] - a[0]) < 1e-8);
  assert.ok(Math.abs((a[1] - p.leftWrist[1]) - Math.hypot((b[0] - a[0]) * aspect, b[1] - a[1])) < 1e-8);
  assert.ok(dist(p.rightWrist, rig.joints.rightWrist) < 1e-8);
  assert.throws(() => poseImageRig(rig, {directions: {leftWrist: [0, 0]}}), /direction/);
  assert.throws(() => poseImageRig(rig, {angles: {noSuchBone: 1}}), /angle/);
});

test('fully transparent, opaque and oversized uploads fail early', () => {
  const image = example();
  image.data.fill(255);
  assert.throws(() => prepareImageCharacter(image), /transparent background/);
  image.data.fill(0);
  assert.throws(() => prepareImageCharacter(image), /visible cutout/);
  assert.throws(() => prepareImageCharacter({...image, width: 1025}), /1024/);
});

test('identity reproduces RGBA bytes, even after the caller edits the source', () => {
  const image = example();
  image.data.set([1, 2, 3, 0], 0);
  const bytes = new Uint8ClampedArray(image.data);
  const character = prepareImageCharacter(image);
  image.data.fill(0);
  assert.deepEqual(renderImagePose(character).data, bytes);
  assert.deepEqual(renderImagePose(character, {angles: {leftWrist: 0}}).data, bytes);
});

test('local elbow motion deforms wrist texture independently with stable torso, opposite arm and alpha', () => {
  const character = prepareImageCharacter(example());
  const rest = renderImagePose(character);
  const bent = renderImagePose(character, {angles: {leftWrist: -Math.PI / 2}});
  assert.ok(dist(centroid(rest, 1, 170), centroid(bent, 1, 170)) > 15);
  assert.ok(dist(centroid(rest, 0, 200), centroid(bent, 0, 200)) < 0.15);
  assert.ok(dist(centroid(rest, 2, 180), centroid(bent, 2, 180)) < 0.15);
  for (let i = 0; i < bent.data.length; i += 4) {
    if (bent.data[i + 1] === 170) assert.equal(bent.data[i + 3], 128);
  }
});

test('all cropped and translated poses share a padded sprite origin when exported', () => {
  const character = prepareImageCharacter(example());
  const poses = [{}, {offset: [-0.5, 0.25]}];
  const bounds = imagePoseBounds(character, poses[1]);
  assert.ok(bounds.left < 0);
  const sheet = layoutImageSheet(character, poses, {columns: 2, fps: 24});
  assert.equal(sheet.fps, 24);
  assert.equal(sheet.sourceOrigin[0], -bounds.left);
  assert.equal(sheet.frames[1].x, sheet.frameWidth);
  const viewport = {left: -sheet.sourceOrigin[0], top: -sheet.sourceOrigin[1], width: sheet.frameWidth, height: sheet.frameHeight};
  const base = centroid(renderImagePose(character, {}, viewport), 0, 200);
  const moved = centroid(renderImagePose(character, poses[1], viewport), 0, 200);
  assert.ok(dist([base[0] - 48, base[1] + 24], moved) < 0.1);
  assert.throws(() => layoutImageSheet(character, [], {}), /between/);
  assert.throws(() => layoutImageSheet(character, Array(241).fill({})), /240/);
  assert.throws(() => layoutImageSheet(character, poses, {fps: 0}), /frame rate/);
  assert.throws(() => renderImagePose(character, {}, {width: 9000}), /bounds/);
});

test('long clips preserve every frame in a single bounded, proportionally downscaled atlas', () => {
  const width = 384, height = 336;
  const data = new Uint8ClampedArray(width * height * 4);
  data[(width * 20 + 20) * 4 + 3] = 255;
  const character = prepareImageCharacter({width, height, data});
  const sheet = layoutImageSheet(character, Array(200).fill({}), {fps: 20});
  assert.equal(sheet.frames.length, 200);
  assert.ok(sheet.scale < 1);
  assert.ok(sheet.width <= 8192 && sheet.height <= 8192 && sheet.width * sheet.height <= 16777216);
  assert.ok(Math.abs(sheet.frameWidth / width - sheet.frameHeight / height) <= 1 / height);
  assert.equal(sheet.frames[199].width, sheet.frameWidth);
  assert.equal(sheet.frames[199].height, sheet.frameHeight);
  assert.deepEqual(sheet.sourceRegion, {left: 0, top: 0, width, height});
});
