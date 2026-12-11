import {imagePoseBounds, renderImagePose} from './character-image-rig.mjs';

export const imageSheetLimits = Object.freeze({maxFrames: 240, maxSide: 8192, maxPixels: 16777216});

export function layoutImageSheet(character, poses, {fps = 12, columns} = {}) {
  const {maxFrames, maxSide, maxPixels} = imageSheetLimits;
  if (!Array.isArray(poses) || !poses.length || poses.length > maxFrames)
    throw Error('A sprite sheet needs between 1 and ' + maxFrames + ' frames.');
  if (!Number.isFinite(fps) || fps < 1 || fps > 120) throw Error('Choose a frame rate from 1 to 120.');
  let left = 0, top = 0, right = character.width, bottom = character.height;
  for (const pose of poses) {
    const bounds = imagePoseBounds(character, pose);
    left = Math.min(left, bounds.left); top = Math.min(top, bounds.top);
    right = Math.max(right, bounds.right); bottom = Math.max(bottom, bounds.bottom);
  }
  const w = right - left, h = bottom - top;
  if (w > 4096 || h > 4096 || w * h > 4194304) throw Error('The posed image exceeds the maximum frame dimensions.');
  const layouts = [];
  for (let count = 1; count <= poses.length; count++) {
    if (columns !== undefined && count !== columns) continue;
    const rows = Math.ceil(poses.length / count);
    const scale = Math.min(1, maxSide / (w * count), maxSide / (h * rows),
      Math.sqrt(maxPixels / (count * rows * w * h)));
    const frameWidth = Math.max(1, Math.floor(w * scale)), frameHeight = Math.max(1, Math.floor(h * scale));
    const width = frameWidth * count, height = frameHeight * rows;
    if (width <= maxSide && height <= maxSide && width * height <= maxPixels)
      layouts.push({columns: count, rows, width, height, frameWidth, frameHeight, scale});
  }
  if (!layouts.length) throw Error('Choose a column count between 1 and the number of frames.');
  // Retain original resolution when possible, then minimize unused space.
  layouts.sort((a, b) => b.scale - a.scale || a.width * a.height - b.width * b.height ||
    Math.abs(a.width - a.height) - Math.abs(b.width - b.height));
  const atlas = layouts[0], scaleX = atlas.frameWidth / w, scaleY = atlas.frameHeight / h;
  const frames = poses.map((_, i) => ({
    x: (i % atlas.columns) * atlas.frameWidth, y: Math.floor(i / atlas.columns) * atlas.frameHeight,
    width: atlas.frameWidth, height: atlas.frameHeight,
  }));
  return {
    format: 'strep-character-image-sheet-v1', fps, ...atlas, scaleX, scaleY,
    sourceRegion: {left, top, width: w, height: h}, sourceOrigin: [-left * scaleX, -top * scaleY], frames,
  };
}

function makeCanvas(width, height) {
  const canvas = typeof OffscreenCanvas === 'function'
    ? new OffscreenCanvas(width, height)
    : globalThis.document?.createElement('canvas');
  if (!canvas) throw Error('A browser canvas is required for PNG export.');
  canvas.width = width;
  canvas.height = height;
  return canvas;
}

export async function exportImageSpriteSheet(character, poses, options = {}) {
  const manifest = layoutImageSheet(character, poses, options);
  const canvas = makeCanvas(manifest.width, manifest.height);
  const ctx = canvas.getContext('2d');
  if (!ctx) throw Error('The browser could not allocate the sprite-sheet canvas.');
  const region = manifest.sourceRegion;
  const scaled = manifest.frameWidth !== region.width || manifest.frameHeight !== region.height;
  const scratch = scaled ? makeCanvas(region.width, region.height) : null;
  const sourceCtx = scratch?.getContext('2d');
  if (scaled && !sourceCtx) throw Error('The browser could not allocate the sprite-frame canvas.');
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = 'high';
  let lastYield = performance.now();
  for (let i = 0; i < poses.length; i++) {
    const frame = renderImagePose(character, poses[i], region);
    const {x, y} = manifest.frames[i];
    const pixels = new ImageData(frame.data, frame.width, frame.height);
    if (scaled) {
      sourceCtx.putImageData(pixels, 0, 0);
      ctx.drawImage(scratch, x, y, manifest.frameWidth, manifest.frameHeight);
    } else {
      ctx.putImageData(pixels, x, y);
    }
    if (performance.now() - lastYield > 20) {
      await new Promise(resolve => setTimeout(resolve, 0));
      lastYield = performance.now();
    }
  }
  const blob = typeof canvas.convertToBlob === 'function'
    ? await canvas.convertToBlob({type: 'image/png'})
    : await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
  if (!blob?.size || blob.type !== 'image/png') throw Error('The browser could not encode the PNG sprite sheet.');
  return {blob, manifest};
}
