import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

export function createRigPreview(canvas) {
  const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  const scene = new THREE.Scene();
  const floor = new THREE.GridHelper(12, 24, 0x9bd5c3, 0x7dafa4);
  floor.material.transparent = true;
  floor.material.opacity = 0.4;
  floor.material.depthWrite = false;
  floor.visible = false;
  scene.add(floor);
  scene.add(new THREE.HemisphereLight(0xfffcf4, 0x879995, 2));
  const key = new THREE.DirectionalLight(0xfffaf2, 2);
  key.position.set(3, 5, 4);
  scene.add(key);
  const camera = new THREE.PerspectiveCamera(36, 1, 0.01, 1000);
  const controls = new OrbitControls(camera, canvas);
  const loader = new GLTFLoader();
  let model,
    mixer,
    action,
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
    model = mixer = action = null;
  }
  controls.addEventListener('change', paint);
  new ResizeObserver(paint).observe(canvas);
  return {
    clear,
    frame(seconds) {
      if (mixer) {
        action.paused = false;
        mixer.setTime(seconds);
      }
      paint();
    },
    async load(url, clipIndex) {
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
      }
      const center = bounds.getCenter(new THREE.Vector3());
      const size = bounds.getSize(new THREE.Vector3());
      if (clipIndex !== undefined) {
        floor.position.set(center.x, 0, center.z);
        floor.scale.setScalar(Math.max(1, (Math.max(size.x, size.z) + 2) / 12));
        floor.visible = true;
      }
      const aspect = canvas.clientWidth / Math.max(1, canvas.clientHeight);
      const distance = Math.max(size.y, size.x / Math.max(aspect, 0.2), 0.1) * 1.8 + size.z / 2;
      controls.target.copy(center);
      camera.position.copy(center).add(new THREE.Vector3(0.08 * distance, 0.06 * distance, distance));
      camera.near = Math.max(0.001, distance / 1000);
      camera.far = Math.max(50, distance * 30);
      controls.update();
      paint();
    }
  };
}
