// Front-facing character. Anatomical left appears on the viewer's right.
const rest = {
  pelvis: [0.50, 0.53], neck: [0.50, 0.27], head: [0.50, 0.12],
  leftShoulder: [0.61, 0.28], leftElbow: [0.74, 0.39], leftWrist: [0.85, 0.50],
  rightShoulder: [0.39, 0.28], rightElbow: [0.26, 0.39], rightWrist: [0.15, 0.50],
  leftHip: [0.57, 0.54], leftKnee: [0.60, 0.72], leftAnkle: [0.63, 0.91],
  rightHip: [0.43, 0.54], rightKnee: [0.40, 0.72], rightAnkle: [0.37, 0.91],
};
export const imageBones = Object.freeze([
  ['pelvis', 'neck'], ['neck', 'head'],
  ...['left', 'right'].flatMap(side => [
    ['neck', side + 'Shoulder'], [side + 'Shoulder', side + 'Elbow'], [side + 'Elbow', side + 'Wrist'],
    ['pelvis', side + 'Hip'], [side + 'Hip', side + 'Knee'], [side + 'Knee', side + 'Ankle'],
  ]),
].map(Object.freeze));
export const imageJoints = Object.freeze(Object.keys(rest));
const boneNames = new Set(imageBones.map(([, end]) => end));

function pair(value) {
  return Array.isArray(value) && value.length === 2 && value.every(Number.isFinite);
}
function record(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}
export function defaultImageRig() {
  return validateImageRig({joints: rest});
}
export function validateImageRig(rig) {
  if (!record(rig?.joints) || Object.keys(rig.joints).some(name => !imageJoints.includes(name)))
    throw Error('A character rig needs named humanoid landmarks.');
  const joints = {};
  for (const name of imageJoints) {
    const point = rig.joints[name];
    if (!pair(point) || point.some(x => x < 0 || x > 1))
      throw Error('Place ' + name + ' inside the image.');
    joints[name] = [...point];
  }
  for (const [a, b] of imageBones) {
    if (Math.hypot(joints[a][0] - joints[b][0], joints[a][1] - joints[b][1]) < 0.005)
      throw Error('Separate the ' + a + ' and ' + b + ' landmarks.');
  }
  return {joints};
}

// Input directions are absolute image-plane directions (+x right, +y down).
// Angles add local clockwise radians to inherited parent rotation.
function solve(rig, pose, aspect) {
  if (!record(pose) || !Number.isFinite(aspect) || aspect <= 0)
    throw Error('Invalid 2D pose.');
  const {angles = {}, directions = {}, offset = [0, 0]} = pose;
  if (!record(angles) || !record(directions) || !pair(offset) || offset.some(x => Math.abs(x) > 2))
    throw Error('Invalid 2D pose controls.');
  for (const [name, angle] of Object.entries(angles))
    if (!boneNames.has(name) || !Number.isFinite(angle)) throw Error('Invalid angle for ' + name);
  for (const [name, dir] of Object.entries(directions))
    if (!boneNames.has(name) || !pair(dir) || Math.hypot(...dir) < 1e-8)
      throw Error('Invalid direction for ' + name);
  const base = rig.joints, joints = {pelvis: [base.pelvis[0] + offset[0], base.pelvis[1] + offset[1]]};
  const rotations = {pelvis: 0};
  for (const [a, b] of imageBones) {
    const dx = (base[b][0] - base[a][0]) * aspect, dy = base[b][1] - base[a][1];
    let rotation = rotations[a];
    if (directions[b]) rotation = Math.atan2(directions[b][1], directions[b][0]) - Math.atan2(dy, dx);
    rotation += angles[b] ?? 0;
    rotations[b] = rotation;
    const c = Math.cos(rotation), s = Math.sin(rotation);
    joints[b] = [joints[a][0] + (c * dx - s * dy) / aspect, joints[a][1] + s * dx + c * dy];
  }
  return {joints, rotations};
}
export function poseImageRig(rig, pose = {}, aspect = 1) {
  return {joints: solve(validateImageRig(rig), pose, aspect).joints};
}

function skinWeights(x, y, segments, softness) {
  const distances = segments.map(([ax, ay, dx, dy, len2], index) => {
    const t = Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / len2));
    return {index, d: (x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2};
  }).sort((a, b) => a.d - b.d).slice(0, 3);
  const nearest = distances[0].d;
  const weights = distances.map(({index, d}) => [index, Math.exp(-(d - nearest) / softness)]);
  const sum = weights.reduce((n, [, weight]) => n + weight, 0);
  return weights.map(([index, weight]) => [index, weight / sum]);
}

export function prepareImageCharacter(imageData, inputRig = defaultImageRig()) {
  const {width, height, data} = imageData ?? {};
  if (![width, height].every(n => Number.isInteger(n) && n >= 2 && n <= 1024) ||
      !(data instanceof Uint8ClampedArray || data instanceof Uint8Array) || data.length !== width * height * 4)
    throw Error('Use an RGBA image between 2 and 1024 pixels on each side.');
  const rig = validateImageRig(inputRig);
  const segments = imageBones.map(([a, b]) => {
    const [ax, ay] = rig.joints[a], [bx, by] = rig.joints[b];
    const dx = (bx - ax) * width, dy = (by - ay) * height;
    return [ax * width, ay * height, dx, dy, dx * dx + dy * dy];
  });
  const step = Math.max(2, Math.ceil(Math.max(width, height) / 78));
  const nx = Math.ceil(width / step), ny = Math.ceil(height / step);
  const occupied = new Uint8Array(nx * ny);
  let transparent = false, visible = false;
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
    if (data[(y * width + x) * 4 + 3] === 0) transparent = true;
    else {
      visible = true;
      occupied[Math.floor(y / step) * nx + Math.floor(x / step)] = 1;
    }
  }
  if (!visible || !transparent) throw Error('Use a visible cutout on a transparent background.');
  const vertices = [], cells = [], indices = new Map();
  const softness = 2 * Math.max(1, Math.min(width, height) * 0.025) ** 2;
  function vertex(ix, iy) {
    const id = iy * (nx + 1) + ix;
    if (indices.has(id)) return indices.get(id);
    const x = Math.min(ix * step, width), y = Math.min(iy * step, height);
    const index = vertices.push({x, y, weights: skinWeights(x, y, segments, softness)}) - 1;
    indices.set(id, index);
    return index;
  }
  for (let iy = 0; iy < ny; iy++) for (let ix = 0; ix < nx; ix++) {
    if (occupied[iy * nx + ix]) cells.push([
      vertex(ix, iy), vertex(ix + 1, iy), vertex(ix + 1, iy + 1), vertex(ix, iy + 1),
    ]);
  }
  return {width, height, data: new Uint8ClampedArray(data), rig, vertices, cells};
}

function deformed(character, pose) {
  const {width, height, rig, vertices} = character;
  const {joints, rotations} = solve(rig, pose, width / height);
  const transforms = imageBones.map(([a, b]) => {
    const c = Math.cos(rotations[b]), s = Math.sin(rotations[b]);
    const x = width * rig.joints[a][0], y = height * rig.joints[a][1];
    return [c, s, width * joints[a][0] - c * x + s * y, height * joints[a][1] - s * x - c * y];
  });
  const identity = transforms.every(([c, s, x, y]) =>
    Math.abs(c - 1) + Math.abs(s) + Math.abs(x) + Math.abs(y) < 1e-8);
  if (identity) return null;
  return vertices.map(({x, y, weights}) => {
    let px = 0, py = 0;
    for (const [index, weight] of weights) {
      const [c, s, tx, ty] = transforms[index];
      px += weight * (c * x - s * y + tx);
      py += weight * (s * x + c * y + ty);
    }
    return {x: px, y: py};
  });
}

export function imagePoseBounds(character, pose = {}) {
  const verts = deformed(character, pose) ?? character.vertices;
  let left = Infinity, top = Infinity, right = -Infinity, bottom = -Infinity;
  for (const {x, y} of verts) {
    left = Math.min(left, x); top = Math.min(top, y);
    right = Math.max(right, x); bottom = Math.max(bottom, y);
  }
  return {left: Math.floor(left), top: Math.floor(top), right: Math.ceil(right), bottom: Math.ceil(bottom)};
}

// Piecewise-affine inverse texture mapping. Keep source texels crisp for pixel art.
// Transparent texels never erase previously drawn overlapping parts of the cutout.
function triangle(src, dst, source, target, region) {
  const [a, b, c] = target;
  const abx = b.x - a.x, aby = b.y - a.y, acx = c.x - a.x, acy = c.y - a.y;
  const det = abx * acy - aby * acx;
  if (Math.abs(det) < 1e-8) return;
  const x0 = Math.max(region.left, Math.ceil(Math.min(a.x, b.x, c.x) - 0.5));
  const x1 = Math.min(region.left + dst.width - 1, Math.floor(Math.max(a.x, b.x, c.x) - 0.5));
  const y0 = Math.max(region.top, Math.ceil(Math.min(a.y, b.y, c.y) - 0.5));
  const y1 = Math.min(region.top + dst.height - 1, Math.floor(Math.max(a.y, b.y, c.y) - 0.5));
  const [p, q, r] = source;
  for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) {
    const dx = x + 0.5 - a.x, dy = y + 0.5 - a.y;
    const u = (dx * acy - dy * acx) / det, v = (abx * dy - aby * dx) / det;
    if (u < -1e-7 || v < -1e-7 || u + v > 1 + 1e-7) continue;
    const sx = Math.min(src.width - 1, Math.max(0, Math.floor(p.x + u * (q.x - p.x) + v * (r.x - p.x))));
    const sy = Math.min(src.height - 1, Math.max(0, Math.floor(p.y + u * (q.y - p.y) + v * (r.y - p.y))));
    const i = 4 * (sy * src.width + sx);
    if (!src.data[i + 3]) continue;
    const j = 4 * ((y - region.top) * dst.width + x - region.left);
    dst.data[j] = src.data[i]; dst.data[j + 1] = src.data[i + 1];
    dst.data[j + 2] = src.data[i + 2]; dst.data[j + 3] = src.data[i + 3];
  }
}

export function renderImagePose(character, pose = {}, region = {}) {
  const {left = 0, top = 0, width = character.width, height = character.height} = region;
  if (![left, top, width, height].every(Number.isSafeInteger) || width < 1 || height < 1 ||
      width > 4096 || height > 4096 || width * height > 4194304)
    throw Error('Invalid image frame bounds.');
  const dst = {width, height, data: new Uint8ClampedArray(width * height * 4)};
  const posed = deformed(character, pose);
  if (posed === null) {
    const x0 = Math.max(0, left), x1 = Math.min(character.width, left + width);
    if (x1 <= x0) return dst;
    for (let y = Math.max(0, top); y < Math.min(character.height, top + height); y++) {
      const start = (y * character.width + x0) * 4;
      dst.data.set(character.data.subarray(start, start + (x1 - x0) * 4), ((y - top) * width + x0 - left) * 4);
    }
    return dst;
  }
  const viewport = {left, top};
  for (const [a, b, c, d] of character.cells) {
    triangle(character, dst, [character.vertices[a], character.vertices[b], character.vertices[c]],
      [posed[a], posed[b], posed[c]], viewport);
    triangle(character, dst, [character.vertices[a], character.vertices[c], character.vertices[d]],
      [posed[a], posed[c], posed[d]], viewport);
  }
  return dst;
}
