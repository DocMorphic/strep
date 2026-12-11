// Run against a provisioned, running Studio. No mock routes or preset motion files.
// node scripts/smoke_character_motion.mjs [URL] [rigged-GLB] [output-directory]
import assert from 'node:assert/strict';
import {mkdir, readFile, writeFile} from 'node:fs/promises';
import {resolve, join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';

const root = fileURLToPath(new URL('../', import.meta.url));
const [url = 'http://127.0.0.1:8768/animate', rigPath = join(root, 'assets/characters/cesium-man/CesiumMan.glb'),
  output = join(root, 'reports', 'character-motion-smoke', new Date().toISOString().replaceAll(':', '-'))] = process.argv.slice(2);
const destination = resolve(output);
const source = await readFile(rigPath);
const {chromium} = await import(process.env.STREP_PLAYWRIGHT_MODULE || 'playwright');
const browser = await chromium.launch({
  executablePath: process.env.STREP_CHROMIUM_BINARY || undefined,
  args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
});
await mkdir(destination, {recursive: true});
const page = await browser.newPage({viewport: {width: 1280, height: 820}, deviceScaleFactor: 1});
page.setDefaultTimeout(30000);
const pageErrors = [];
page.on('pageerror', e => pageErrors.push(String(e)));

async function promptAndGenerate(kind, prompt, seconds) {
  await page.locator('#prompt').fill(prompt);
  await page.locator('#seconds').fill(String(seconds));
  await page.locator('#seed').fill('7');
  const responsePromise = page.waitForResponse(r => r.url().endsWith('/api/character-motion') && r.request().method() === 'POST', {timeout: 100000});
  await page.locator('#generate').click();
  const response = await responsePromise, body = await response.json();
  assert.ok(response.ok(), JSON.stringify(body));
  assert.equal(response.request().postDataJSON().prompt, prompt);
  assert.equal(response.request().postDataJSON().kind, kind);
  assert.ok(body.backend && body.fps > 0 && body.frames === Math.round(seconds * body.fps));
  await page.waitForFunction(() => !document.getElementById('seek').disabled);
  return body;
}

async function testTransport() {
  const max = Number(await page.locator('#seek').getAttribute('max'));
  assert.ok(max > 1);
  const play = page.locator('#play');
  if (/pause/i.test(await play.innerText())) await play.click();
  await seek(0);
  await play.click();
  await page.waitForFunction(() => Number(document.getElementById('seek').value) > 0);
  if (/pause/i.test(await play.innerText())) await play.click();
  await seek(Math.floor(max / 2));
}
async function seek(frame) {
  await page.locator('#seek').evaluate((slider, v) => {
    slider.value = String(v);
    slider.dispatchEvent(new Event('input', {bubbles: true}));
  }, frame);
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
}
async function download(id, filename) {
  const target = page.locator(id);
  await target.waitFor({state: 'visible', timeout: 90000});
  const received = page.waitForEvent('download');
  await target.click();
  const file = await received;
  assert.equal(await file.failure(), null);
  const path = join(destination, filename);
  await file.saveAs(path);
  return readFile(path);
}
async function readActiveProfile(id) {
  const response = await page.request.get(new URL('/api/characters/' + id, url).href);
  assert.ok(response.ok(), await response.text());
  return response.json();
}

async function checkRetainedExport(kind, links) {
  const canvas = page.locator(kind === 'image' ? '#spriteCanvas' : '#threeCanvas');
  const prompt = await page.locator('#prompt').inputValue();
  const timeline = page.locator('#seek');
  const before = await canvas.screenshot();
  const frame = await timeline.inputValue();
  const max = await timeline.getAttribute('max');
  const readLinks = () => page.evaluate(async ids => Promise.all(ids.map(async id => {
    const link = document.querySelector(id);
    if (!link || link.hidden || !link.href) throw Error('Missing previous download ' + id);
    const response = await fetch(link.href);
    if (!response.ok) throw Error('Download unavailable: ' + id);
    const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', await response.arrayBuffer()));
    return [link.href, Array.from(digest).join(',')];
  })), links);
  const exports = await readLinks();
  for (const [invalid, serverRejected] of [['界'.repeat(180), false], ['Jump\u0000and land.', true]]) {
    await page.locator('#prompt').evaluate((field, value) => {
      field.value = value;
      field.dispatchEvent(new Event('input', {bubbles: true}));
    }, invalid);
    const rejection = serverRejected ? page.waitForResponse(r =>
      r.url().endsWith('/api/character-motion') && r.request().method() === 'POST') : null;
    await page.locator('#generate').click();
    if (rejection) assert.equal((await rejection).status(), 400);
    await page.waitForFunction(() => {
      const status = document.getElementById('status');
      return status.classList.contains('error') && /512 UTF-8 bytes/.test(status.textContent) &&
        !document.getElementById('play').disabled;
    });
    assert.equal(await timeline.getAttribute('max'), max);
    assert.equal(await timeline.inputValue(), frame);
    assert.deepEqual(await canvas.screenshot(), before, 'Rejected input must preserve the rendered pose');
    assert.deepEqual(await readLinks(), exports, 'Rejected input must preserve the original downloadable bytes');
  }
  await testTransport();
  await page.locator('#prompt').fill(prompt);
}

async function checkOptionalMapping(id, originalProfileId) {
  const role = 'LeftToeBase';
  const original = await readActiveProfile(id);
  if (!original.roles.some(r => r.name === role && !r.required) ||
      !Object.hasOwn(original.profile.mapping, role) || !Object.hasOwn(original.profile.axis_alignment_xyzw ?? {}, role))
    return 'Skipped: the supplied rig has no mapped toe with an axis override.';
  const restoreId = originalProfileId || original.profile_id;
  const raw = await page.request.get(new URL('/files/character-assets/' + id + '/profiles/' + restoreId + '.json', url).href);
  assert.ok(raw.ok(), await raw.text());
  const profileJSON = await raw.text();
  assert.equal(createHash('sha256').update(profileJSON).digest('hex'), restoreId);
  let candidateId;
  const trackCandidate = async response => {
    if (response.ok() && response.url().endsWith('/api/characters/profile') && response.request().method() === 'POST')
      candidateId = (await response.json()).profile_id;
  };
  page.on('response', trackCandidate);
  try {
    await page.locator('#mappingPanel').evaluate(el => {el.open = true;});
    await page.locator('#mapping select[data-role="' + role + '"]').selectOption('');
    const savedPromise = page.waitForResponse(r => r.url().endsWith('/api/characters/profile') && r.request().method() === 'POST');
    await promptAndGenerate('rig', 'A person raises both forearms.', 1);
    const saved = await savedPromise;
    assert.ok(saved.ok(), await saved.text());
    const changed = await saved.json();
    candidateId = changed.profile_id;
    assert.ok(!Object.hasOwn(changed.profile.mapping, role));
    assert.ok(!Object.hasOwn(changed.profile.axis_alignment_xyzw, role));
    const active = await readActiveProfile(id);
    assert.equal(active.profile_id, candidateId);
    assert.deepEqual(active.profile, changed.profile);
  } finally {
    page.off('response', trackCandidate);
    const active = await readActiveProfile(id);
    if (active.profile_id !== restoreId) {
      // Preserve concurrent changes if another Studio window edited this rig.
      assert.ok(active.profile_id === candidateId || active.profile_id === original.profile_id,
        'Another profile was activated during the test; leaving it in place.');
      const restored = await page.request.post(new URL('/api/characters/profile', url).href, {
        headers:{'Origin':new URL(url).origin,'Content-Type':'application/json'},
        data:'{"asset_id":' + JSON.stringify(id) + ',"profile":' + profileJSON + '}',
      });
      assert.ok(restored.ok(), await restored.text());
      assert.equal((await restored.json()).profile_id, restoreId);
      assert.equal((await readActiveProfile(id)).profile_id, restoreId);
    }
  }
  return role + ' cleared with its axis override; original profile restored.';
}
function decodeGLB(bytes) {
  assert.equal(bytes.toString('ascii', 0, 4), 'glTF');
  assert.equal(bytes.readUInt32LE(4), 2);
  assert.equal(bytes.readUInt32LE(8), bytes.length);
  const size = bytes.readUInt32LE(12);
  return {doc: JSON.parse(bytes.toString('utf8', 20, 20 + size)), binary: bytes.subarray(28 + size)};
}
function nonconstantRotations({doc, binary}, animation) {
  let varying = 0;
  for (const channel of animation.channels) {
    if (channel.target.path !== 'rotation') continue;
    const sampler = animation.samplers[channel.sampler];
    const accessor = doc.accessors[sampler.output], view = doc.bufferViews[accessor.bufferView];
    assert.equal(accessor.componentType, 5126);
    assert.equal(accessor.type, 'VEC4');
    const start = (view.byteOffset || 0) + (accessor.byteOffset || 0);
    const stride = view.byteStride || 16;
    const q0 = [0,1,2,3].map(d => binary.readFloatLE(start + 4*d));
    for (let frame = 1; frame < accessor.count; frame++) {
      const q = [0,1,2,3].map(d => binary.readFloatLE(start + frame*stride + 4*d));
      // q and -q encode the same rotation.
      if (Math.abs(q.reduce((sum, x, i) => sum + x*q0[i], 0)) < 0.99999) {varying++; break;}
    }
  }
  return varying;
}

// This original front-facing art is the uploaded *rest* image, never animation input.
function drawMechanic() {
  const c = document.createElement('canvas');
  c.width = c.height = 384;
  const g = c.getContext('2d'); g.scale(3.84, 3.84); g.lineCap='round'; g.lineJoin='round';
  function stroke(points, width, color) {
    g.beginPath(); points.forEach(([x,y],i) => i ? g.lineTo(x,y) : g.moveTo(x,y)); g.lineWidth=width; g.strokeStyle=color; g.stroke();
  }
  function poly(points,color) {g.beginPath();points.forEach(([x,y],i)=>i?g.lineTo(x,y):g.moveTo(x,y));g.closePath();g.fillStyle=color;g.fill();}
  function oval(x,y,rx,ry,color) {g.beginPath();g.ellipse(x,y,rx,ry,0,0,Math.PI*2);g.fillStyle=color;g.fill();}
  const ink='#29394b', teal='#387c83', light='#65ada5', gold='#f5b858', skin='#bd795c', dark='#44384a';
  for(const dir of [-1,1]) {
    const x = t=>50+dir*t;
    stroke([[x(6),53],[x(10),72],[x(13),91]],8,ink);
    stroke([[x(6.5),54],[x(10),72],[x(12.8),87]],5.8,teal);
    stroke([[x(10),70.5],[x(10.3),72.2]],6.5,light);
    poly([[x(10),87.5],[x(15.7),86.8],[x(18.9),90.6],[x(20.3),92.3],[x(19.2),94.2],[x(9.8),94]],ink);
    stroke([[x(11),93.1],[x(19),93.1]],1.2,gold);
    stroke([[x(9.5),29],[x(23),39],[x(34),49]],6.4,ink);
    stroke([[x(10),29],[x(22),38.4]],4.7,teal);
    stroke([[x(24),40.2],[x(32),47.7]],4.4,skin);
    stroke([[x(28),44],[x(30),45.7]],4.9,gold);
    oval(x(34.5),49.8,3.8,3,ink);
    oval(x(34.5),49.2,3.3,2.4,'#e5e9d8');
  }
  poly([[42,26.8],[48,25],[52,25],[58.5,26.5],[62,29],[59.7,39],[58.2,53.8],[54,57.4],[46,57.4],[41.8,53.8],[40,39],[38,29]],ink);
  poly([[43,28],[49,27],[56.5,27.7],[59,29.3],[57.1,50.7],[42.9,50.7],[41,29.4]],teal);
  poly([[44,27],[47,26.5],[49.1,48],[46.3,49.8]],gold);
  g.fillStyle=ink;g.fillRect(42.4,48.4,15,3.7);
  g.fillStyle=gold;g.fillRect(48.5,48.6,3,2.7);
  poly([[51,32],[56,32],[55.2,36.4],[53.5,37.5],[51,36]],light);
  oval(50,22.5,4.4,4.5,skin);
  oval(50,15.4,7.8,8.5,dark);oval(50,16.3,6.6,7.1,skin);
  oval(43.6,17.4,1.3,2,skin);oval(56.4,17.4,1.3,2,skin);
  oval(47.7,16.9,.65,.82,ink);oval(52.4,16.9,.65,.82,ink);
  stroke([[49,20.2],[50.3,20.5],[51.6,20]],.42,dark);
  oval(49.5,11.3,8.4,6.4,'#d67539');oval(48.8,10.5,6.4,5.2,'#ec9047');
  poly([[42,12],[54,11.2],[59.2,12.6],[58.4,14],[42.1,14.4]],gold);
  return c.toDataURL('image/png').split(',')[1];
}

try {
  await page.goto(url);
  const art = await page.evaluate(drawMechanic);
  await writeFile(join(destination,'character-rest.png'), Buffer.from(art,'base64'));
  await page.locator('#file').setInputFiles({name:'Workshop-mechanic.png', mimeType:'image/png', buffer:Buffer.from(art,'base64')});
  await page.locator('#pinView').waitFor({state:'visible'});
  await page.screenshot({path:join(destination,'png-joint-placement.png')});
  const imageMotion = await promptAndGenerate('image','A person stands still and raises both hands high over their head, then lowers both arms.',3);
  assert.equal(imageMotion.joint_positions.length,imageMotion.frames);
  await testTransport();
  await page.locator('#spriteCanvas').waitFor({state:'visible'});
  await page.screenshot({path:join(destination,'png-animation-studio.png')});
  await page.locator('#makeSheet').click();
  const atlas = await download('#sheet','animation-atlas.png');
  const json = JSON.parse((await download('#manifest','animation-frames.json')).toString());
  assert.equal(json.frames.length, imageMotion.frames);
  assert.equal(json.fps, imageMotion.fps);
  const proof = await page.evaluate(async ({art,atlas,manifest})=>{
    async function image(base64) {return createImageBitmap(await(await fetch('data:image/png;base64,'+base64)).blob());}
    const original=await image(art), bitmap=await image(atlas);
    if(bitmap.width!==manifest.width||bitmap.height!==manifest.height)throw Error('PNG dimensions disagree with atlas metadata');
    const frameCanvas=document.createElement('canvas');
    frameCanvas.width=manifest.frameWidth;frameCanvas.height=manifest.frameHeight;
    const c=frameCanvas.getContext('2d',{willReadFrequently:true});
    function readFrame(i){
      const f=manifest.frames[i];c.clearRect(0,0,f.width,f.height);c.drawImage(bitmap,f.x,f.y,f.width,f.height,0,0,f.width,f.height);
      return c.getImageData(0,0,f.width,f.height).data;
    }
    const first=readFrame(0);
    let largest=0, motionFrame=0, visible=0, clear=0;
    for(let i=3;i<first.length;i+=4){if(first[i]>0)visible++;else clear++;}
    for(let i=1;i<manifest.frames.length;i++){
      const frame=readFrame(i);let error=0;
      for(let j=0;j<frame.length;j+=16)error+=Math.abs(first[j]-frame[j])+Math.abs(first[j+1]-frame[j+1])+Math.abs(first[j+3]-frame[j+3]);
      if(error>largest){largest=error;motionFrame=i;}
    }
    const comparison=document.createElement('canvas');comparison.width=1020;comparison.height=415;
    const g=comparison.getContext('2d');g.fillStyle='#f6f5f0';g.fillRect(0,0,1020,415);
    const parts=[{name:'Uploaded artwork',image:original},{name:'Generated · first frame',i:0},{name:'Generated · '+(motionFrame/manifest.fps).toFixed(2)+' s',i:motionFrame}];
    for(let i=0;i<parts.length;i++){
      const part=parts[i], x=14+i*336;
      g.fillStyle='#ffffff';g.fillRect(x,16,320,329);
      if(part.image)g.drawImage(original,x+5,23,310,310);
      else {
        const f=manifest.frames[part.i], scale=Math.min(310/f.width,310/f.height);
        g.drawImage(bitmap,f.x,f.y,f.width,f.height,x+(320-f.width*scale)/2,23+(310-f.height*scale)/2,f.width*scale,f.height*scale);
      }
      g.fillStyle='#263544';g.font='600 17px system-ui';g.fillText(part.name,x+6,377);
    }
    return {image:comparison.toDataURL('image/png').split(',')[1],largest,motionFrame,visible,clear};
  }, {art,atlas:atlas.toString('base64'),manifest:json});
  assert.ok(proof.largest>1000&&proof.visible>100&&proof.clear>100, 'Actual PNG frames must differ and preserve transparency');
  await writeFile(join(destination,'character-before-and-after.png'),Buffer.from(proof.image,'base64'));
  await checkRetainedExport('image', ['#sheet','#manifest']);
  await page.locator('#file').setInputFiles(rigPath);
  await page.locator('#threeCanvas').waitFor({state:'visible'});
  const imported = await readActiveProfile(createHash('sha256').update(source).digest('hex'));
  const rigMotion = await promptAndGenerate('rig','A person bends their knees and swings both arms forward to jump, then lands.',3);
  await testTransport();
  await seek(0);
  const firstRender=await page.locator('#threeCanvas').screenshot();
  await seek(Math.floor((rigMotion.frames-1)*.7));
  const laterRender=await page.locator('#threeCanvas').screenshot({path:join(destination,'rig-animation-preview.png')});
  assert.notDeepEqual(firstRender,laterRender,'The 3D browser preview should change with the timeline');
  await page.screenshot({path:join(destination,'rig-animation-studio.png')});
  const generated=await download('#download','character-animated.glb');
  const decoded=decodeGLB(generated), before=decodeGLB(source);
  assert.deepEqual(decoded.doc.meshes,before.doc.meshes);
  assert.deepEqual(decoded.doc.skins,before.doc.skins);
  const prior=before.doc.animations?.length??0;
  assert.equal(decoded.doc.animations.length,prior+1);
  const rotating=nonconstantRotations(decoded,decoded.doc.animations[prior]);
  assert.ok(rotating>=4,'At least four bones should have genuinely changing animation tracks');
  await checkRetainedExport('rig', ['#download']);
  const optionalMapping = await checkOptionalMapping(imported.id, imported.profile_id);
  assert.deepEqual(pageErrors,[]);
  const summary={image:{backend:imageMotion.backend,frames:imageMotion.frames,fps:imageMotion.fps,comparedFrame:proof.motionFrame},
    rig:{backend:rigMotion.backend,frames:rigMotion.frames,fps:rigMotion.fps,rotatingBones:rotating,sha256:createHash('sha256').update(generated).digest('hex')},
    rejectedPromptsPreserved:['PNG and frame data','GLB'],optionalMapping,output:destination};
  await writeFile(join(destination,'checks.json'),JSON.stringify(summary,null,2));
  console.log(JSON.stringify(summary,null,2));
} catch(error) {
  const status=await page.locator('#status').textContent({timeout:2000}).catch(()=>'');
  const engine=await page.locator('#engine').textContent({timeout:2000}).catch(()=>'');
  console.error(JSON.stringify({status,engine,pageErrors},null,2));
  await page.screenshot({path:join(destination,'failed-page.png')}).catch(()=>{});
  throw error;
} finally {await browser.close();}
