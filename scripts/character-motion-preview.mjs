import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

function groundGrid() {
  // Long grid lines that cross the camera can disappear on WebGL drivers.
  // Keep the grid fixed in world space and draw each cell edge separately.
  const points = [];
  for (let a = -6; a <= 6; a += 0.5) {
    for (let b = -6; b < 6; b += 0.5) {
      points.push(a, 0, b, a, 0, b + 0.5, b, 0, a, b + 0.5, 0, a);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(points, 3));
  const material = new THREE.LineBasicMaterial({
    color: 0x7dafa4, transparent: true, opacity: 0.4, depthWrite: false
  });
  return new THREE.LineSegments(geometry, material);
}

export function createRigPreview(canvas) {
  const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  const scene = new THREE.Scene();
  const floor = groundGrid();
  floor.visible = false;
  scene.add(floor);
  scene.add(new THREE.HemisphereLight(0xfffcf4, 0x879995, 2));
  const key = new THREE.DirectionalLight(0xfffaf2, 2);
  key.position.set(3, 5, 4);
  scene.add(key);
  const camera = new THREE.PerspectiveCamera(36, 1, 0.01, 1000);
  const controls = new OrbitControls(camera, canvas);
  const loader = new GLTFLoader();
  const lastRoot = new THREE.Vector3();
  const step = new THREE.Vector3();
  let model,
    mixer,
    action,
    follow,
    version = 0;
  function paint() {
    if (!canvas.clientWidth || !canvas.clientHeight) return;
    renderer.setSize(canvas.clientWidth, canvas.clientHeight, false);
    camera.aspect = canvas.clientWidth / canvas.clientHeight;
    camera.updateProjectionMatrix();
    renderer.render(scene, camera);
  }
  function release(object) {
    object?.traverse((child) => {
      child.geometry?.dispose();
      child.skeleton?.dispose();
      for (const material of [].concat(child.material || [])) {
        for (const item of Object.values(material)) if (item?.isTexture) item.dispose();
        material.dispose();
      }
    });
  }
  function clear() {
    version++;
    floor.visible = false;
    if (model) {
      mixer?.stopAllAction();
      mixer?.uncacheRoot(model);
      scene.remove(model);
      release(model);
    }
    model = mixer = action = follow = null;
  }
  controls.addEventListener('change', paint);
  new ResizeObserver(paint).observe(canvas);
  return {
    clear,
    frame(seconds) {
      if (mixer) {
        action.paused = false;
        mixer.setTime(seconds);
        if (follow) {
          // Keep the floor steady through jumps and rolls. Moving the camera
          // and orbit target together preserves any manual orbit, pan or zoom.
          follow.getWorldPosition(step).sub(lastRoot);
          lastRoot.add(step);
          step.y = 0;
          controls.target.add(step);
          camera.position.add(step);
        }
      }
      paint();
    },
    async load(url, clipIndex, mannequin = false) {
      clear();
      const request = version;
      const gltf = await loader.loadAsync(url);
      if (request !== version) {
        release(gltf.scene);
        return;
      }
      model = gltf.scene;
      scene.add(model);
      const bounds = new THREE.Box3().setFromObject(model, true);
      if (clipIndex !== undefined) {
        const clip = gltf.animations[clipIndex];
        if (!clip) throw Error('The generated animation is missing from this file.');
        mixer = new THREE.AnimationMixer(model);
        action = mixer.clipAction(clip);
        action.setLoop(THREE.LoopOnce, 1);
        action.clampWhenFinished = true;
        action.play();
        // Keep moving characters in frame. Light-weight bounds use animated bones.
        const position = new THREE.Vector3();
        for (let i = 0; i <= 12; i++) {
          mixer.setTime((clip.duration * i) / 12);
          model.updateMatrixWorld(true);
          model.traverse((node) => {
            if (node.isBone) bounds.expandByPoint(node.getWorldPosition(position));
          });
        }
        action.reset().play();
        mixer.setTime(0);
        if (mannequin) follow = model.getObjectByName('pelvis');
      }
      const center = bounds.getCenter(new THREE.Vector3());
      const size = bounds.getSize(new THREE.Vector3());
      if (clipIndex !== undefined) {
        floor.position.set(center.x, 0, center.z);
        floor.scale.setScalar(Math.max(1, (Math.max(size.x, size.z) + 2) / 12));
        floor.visible = true;
      }
      const aspect = canvas.clientWidth / Math.max(1, canvas.clientHeight);
      const direction = new THREE.Vector3(0.08, 0.06, 1);
      let distance = Math.max(size.y, size.x / Math.max(aspect, 0.2), 0.1) * 1.8 + size.z / 2;
      if (follow) {
        // The pelvis travels inside a stationary mesh node. Its cached bounds
        // can leave the camera long before the skinned vertices do.
        model.traverse((node) => {
          if (node.isSkinnedMesh) node.frustumCulled = false;
        });
        follow.getWorldPosition(lastRoot);
        center.x = lastRoot.x;
        center.z = lastRoot.z;
        direction.set(0.78, 0.10, 0.62).normalize();
        distance = Math.max(size.y, 1.9) * 2.1 / Math.min(1, Math.max(aspect, 0.3));
      }
      controls.target.copy(center);
      camera.position.copy(center).addScaledVector(direction, distance);
      camera.near = Math.max(0.001, distance / 1000);
      camera.far = Math.max(50, distance * 30);
      controls.update();
      paint();
    }
  };
}
