import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';

// Optional browser integration test. Install Playwright/Chromium or point
// STREP_PLAYWRIGHT_MODULE and STREP_CHROMIUM_BINARY to an existing installation.
const playwright = await import(process.env.STREP_PLAYWRIGHT_MODULE ?? 'playwright').catch(error => {
  if (process.env.STREP_PLAYWRIGHT_MODULE || error.code !== 'ERR_MODULE_NOT_FOUND') throw error;
  return null;
});

test('exported PNG decodes with independent limb motion, correct alpha, and 200 addressable frames', {
  skip: !playwright && 'Playwright is unavailable',
}, async () => {
  const browser = await playwright.chromium.launch({executablePath: process.env.STREP_CHROMIUM_BINARY || undefined});
  try {
    const page = await browser.newPage();
    for (const suffix of ['rig', 'export']) {
      const file = 'character-image-' + suffix + '.mjs';
      const source = await readFile(new URL('../scripts/' + file, import.meta.url), 'utf8');
      await page.route('http://strep.test/' + file, route => route.fulfill({contentType: 'text/javascript', body: source}));
    }
    await page.route('http://strep.test/', route => route.fulfill({contentType: 'text/html', body: '<title>Strep sprite test</title>'}));
    await page.goto('http://strep.test/');
    const result = await page.evaluate(async () => {
      const {defaultImageRig, prepareImageCharacter} = await import('./character-image-rig.mjs');
      const {exportImageSpriteSheet} = await import('./character-image-export.mjs');
      const s = 384, canvas = new OffscreenCanvas(s, s), c = canvas.getContext('2d');
      const rig = defaultImageRig();
      c.lineWidth = 12; c.lineCap = 'round'; c.strokeStyle = '#30354d';
      for (const side of ['left', 'right']) for (const path of [['Shoulder','Elbow','Wrist'],['Hip','Knee','Ankle']]) {
        c.beginPath();
        for (const [i, part] of path.entries()) {
          const [x,y] = rig.joints[side + part];
          if (i) c.lineTo(x * s,y * s); else c.moveTo(x * s,y * s);
        }
        c.stroke();
      }
      c.fillStyle = '#cc0000'; c.fillRect(0.44 * s, 0.26 * s, 0.12 * s, 0.30 * s);
      c.fillStyle = 'rgba(0,200,30,.5)'; c.fillRect(0.84 * s, 0.49 * s, 0.035 * s, 0.035 * s);
      const character = prepareImageCharacter(c.getImageData(0, 0, s, s), rig);
      const poses = Array.from({length: 200}, (_, i) => ({angles: {leftWrist: -Math.PI * i / 398}}));
      const {blob, manifest: m} = await exportImageSpriteSheet(character, poses, {fps: 20});
      const image = await createImageBitmap(blob);
      const decoded = new OffscreenCanvas(image.width, image.height).getContext('2d');
      decoded.drawImage(image, 0, 0);
      function inspect(i) {
        const {x,y,width,height} = m.frames[i], pixels = decoded.getImageData(x,y,width,height).data;
        const values = {green: [0,0,0], red: [0,0,0]};
        let transparency = 0, partialAlpha = 0;
        for (let j = 0; j < pixels.length; j += 4) {
          const [r,g,b,a] = [pixels[j],pixels[j+1],pixels[j+2],pixels[j+3]];
          if (!a) transparency++;
          const bucket = r > 165 && g < 30 ? values.red : g > 120 && g > r + 60 && g > b + 50 ? values.green : null;
          if (!bucket) continue;
          if (bucket === values.green && a > 0 && a < 240) partialAlpha++;
          bucket[0] += (j / 4) % width; bucket[1] += Math.floor(j / 4 / width); bucket[2]++;
        }
        return {green: values.green.slice(0,2).map(n=>n/values.green[2]),red: values.red.slice(0,2).map(n=>n/values.red[2]),partialAlpha,transparency};
      }
      return {first: inspect(0),last: inspect(199),scale: m.scale,rects: m.frames.length,width: image.width,height: image.height, mime:blob.type};
    });
    const distance = (a,b) => Math.hypot(a[0]-b[0],a[1]-b[1]);
    assert.equal(result.mime, 'image/png');
    assert.equal(result.rects, 200);
    assert.ok(result.scale > 0 && result.scale < 1);
    assert.ok(result.width * result.height <= 16777216);
    assert.ok(result.first.transparency > 0 && result.last.transparency > 0);
    assert.ok(result.first.partialAlpha > 0 && result.last.partialAlpha > 0);
    assert.ok(distance(result.first.green, result.last.green) > 25);
    assert.ok(distance(result.first.red, result.last.red) < 1);
  } finally { await browser.close(); }
});
