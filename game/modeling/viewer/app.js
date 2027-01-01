import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

const $ = (s) => document.querySelector(s);
const state = {
  catalog: null,
  current: null,
  filter: 'all',
  autoRotate: true,
  wireframe: false,
  explode: false,
  showGrid: true,
  lightPreset: 0,
  selectedPart: null,
  meshes: [],
  explodeAmount: 0,
};

const CATEGORY_LABELS = {
  all: 'همه',
  character: 'شخصیت',
  environment: 'محیط',
  equipment: 'تجهیزات',
  scene: 'صحنه',
};

// ---------------------------------------------------------------------------
// Three.js setup
// ---------------------------------------------------------------------------
const canvas = $('#canvas');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.25;
renderer.outputColorSpace = THREE.SRGBColorSpace;

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(42, 1, 0.05, 500);
camera.position.set(3.6, 2.8, 4.6);

const controls = new OrbitControls(camera, canvas);
controls.enableDamping = true;
controls.dampingFactor = 0.06;
controls.minDistance = 0.7;
controls.maxDistance = 45;
controls.maxPolarAngle = Math.PI * 0.92;
controls.target.set(0, 1.1, 0);

const pmrem = new THREE.PMREMGenerator(renderer);
scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
scene.environmentIntensity = 0.65;

const hemi = new THREE.HemisphereLight(0xbfb5d8, 0x241d2a, 0.85);
scene.add(hemi);
const key = new THREE.DirectionalLight(0xfff0d6, 2.6);
key.position.set(4, 7, 5);
scene.add(key);
const rimCool = new THREE.DirectionalLight(0x8b6bff, 1.9);
rimCool.position.set(-5, 4, -4);
scene.add(rimCool);
const fillWarm = new THREE.PointLight(0xffa447, 18, 24, 2);
fillWarm.position.set(-3, 2.5, 3);
scene.add(fillWarm);
const arcane = new THREE.PointLight(0x9d5cff, 12, 16, 2);
arcane.position.set(2, 1.5, -2.5);
scene.add(arcane);

// Floor
const grid = new THREE.GridHelper(24, 24, 0x8d6c37, 0x38303f);
grid.material.transparent = true;
grid.material.opacity = 0.45;
scene.add(grid);
const disc = new THREE.Mesh(
  new THREE.CircleGeometry(11.9, 64),
  new THREE.MeshStandardMaterial({ color: 0x141019, roughness: 0.95, metalness: 0.05 })
);
disc.rotation.x = -Math.PI / 2;
disc.position.y = -0.01;
scene.add(disc);
const ring = new THREE.Mesh(
  new THREE.RingGeometry(2.4, 2.48, 64),
  new THREE.MeshBasicMaterial({ color: 0xd7ab57, transparent: true, opacity: 0.55, side: THREE.DoubleSide })
);
ring.rotation.x = -Math.PI / 2;
ring.position.y = 0.002;
scene.add(ring);

const modelRoot = new THREE.Group();
scene.add(modelRoot);
const loader = new GLTFLoader();

function resize() {
  const w = canvas.clientWidth || 1;
  const h = canvas.clientHeight || 1;
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe($('#stage'));
resize();

// ---------------------------------------------------------------------------
// Catalog UI
// ---------------------------------------------------------------------------
function formatNum(n) {
  return Number(n).toLocaleString('en-US');
}

function initCatalog(cat) {
  state.catalog = cat;
  $('#model-count').textContent = cat.models.length;
  $('#total-tris').textContent = formatNum(cat.models.reduce((s, m) => s + m.triangles, 0));

  const filters = $('#filters');
  for (const key of Object.keys(CATEGORY_LABELS)) {
    const b = document.createElement('button');
    b.className = 'filter' + (key === 'all' ? ' active' : '');
    b.textContent = CATEGORY_LABELS[key];
    b.onclick = () => {
      state.filter = key;
      filters.querySelectorAll('.filter').forEach((x) => x.classList.remove('active'));
      b.classList.add('active');
      renderModelList();
    };
    filters.appendChild(b);
  }
  renderModelList();
  loadModel(cat.models[0].id);
}

function renderModelList() {
  const list = $('#model-list');
  list.innerHTML = '';
  const items = state.catalog.models.filter(
    (m) => state.filter === 'all' || m.category === state.filter
  );
  for (const m of items) {
    const btn = document.createElement('button');
    btn.className = 'model-card' + (state.current?.id === m.id ? ' active' : '');
    btn.innerHTML = `
      <div class="mc-top">
        <span class="mc-name">${m.name_fa}</span>
        <span class="mc-cat">${CATEGORY_LABELS[m.category] || m.category}</span>
      </div>
      <div class="mc-meta">
        <span>▲ ${formatNum(m.triangles)} مثلث</span>
        <span>◈ ${m.parts} قطعه</span>
      </div>`;
    btn.onclick = () => loadModel(m.id);
    list.appendChild(btn);
  }
}

function partColor(hex) {
  const c = Math.round(hex * 255).toString(16).padStart(2, '0');
  return '#' + c + c + c;
}

function materialSwatch(name) {
  switch (name) {
    case 'obsidian': return '#1b1a22';
    case 'dark_steel': return '#353843';
    case 'steel': return '#8b92a3';
    case 'silver_trim': return '#c7cbd6';
    case 'gold': case 'banner_gold': return '#d7ab57';
    case 'cape_black': return '#15121b';
    case 'cape_purple': return '#4a1d70';
    case 'arcane': case 'eye_glow': return '#a855ff';
    case 'window_glow': return '#ffb347';
    case 'maple_red': return '#a62c22';
    case 'maple_dark': return '#6e1e1b';
    case 'water': return '#2e5e82';
    case 'potion_red': return '#d92330';
    case 'glass': return '#9ec0d8';
    default: return '#66606e';
  }
}

function showInspector(m) {
  $('#info-name').textContent = m.name_fa;
  $('#info-desc').textContent = m.description_fa;
  $('#info-scale').textContent = '📏 ' + m.scale_note;
  const size = m.size.map((v) => v.toFixed(1)).join(' × ');
  const stats = [
    ['مثلث‌ها', formatNum(m.triangles)],
    ['رأس‌ها', formatNum(m.vertices)],
    ['تعداد قطعات', formatNum(m.parts)],
    ['ابعاد (متر)', size],
  ];
  $('#info-stats').innerHTML = stats.map(
    ([k, v]) => `<div class="stat"><div class="k">${k}</div><div class="v">${v}</div></div>`
  ).join('');
  $('#dl-glb').href = '../' + m.glb;
  $('#dl-glb').download = m.id + '.glb';
  $('#dl-obj').href = '../' + m.obj;
  $('#dl-obj').download = m.id + '.obj';
  $('#parts-count').textContent = m.parts + ' قطعه';

  const pl = $('#parts-list');
  pl.innerHTML = '';
  for (const p of m.parts_meta) {
    const row = document.createElement('div');
    row.className = 'part-row';
    row.dataset.part = p.name;
    row.innerHTML = `
      <span class="part-name"><span class="part-swatch" style="background:${materialSwatch(p.material)}"></span>${p.name_fa}</span>
      <span class="part-tris">${formatNum(p.triangles)}▲</span>`;
    row.onclick = () => selectPart(p.name);
    pl.appendChild(row);
  }
}

// ---------------------------------------------------------------------------
// Model loading & manipulation
// ---------------------------------------------------------------------------
let loadToken = 0;

function clearModel() {
  modelRoot.traverse((o) => {
    if (o.isMesh) {
      o.geometry.dispose();
      if (Array.isArray(o.material)) o.material.forEach((m) => m.dispose());
      else o.material?.dispose();
    }
  });
  modelRoot.clear();
  state.meshes = [];
  state.selectedPart = null;
  state.explodeAmount = 0;
}

function loadModel(id) {
  const m = state.catalog.models.find((x) => x.id === id);
  if (!m) return;
  const token = ++loadToken;
  state.current = m;
  state.explode = false;
  $('#btn-explode').classList.remove('active');
  $('#loading').classList.remove('hidden');
  $('#stage-title').textContent = m.name_fa;
  $('#stage-sub').textContent = m.description_fa;
  $('#inspector').scrollTop = 0;
  showInspector(m);
  renderModelList();

  loader.load('../' + m.glb, (gltf) => {
    if (token !== loadToken) return;
    clearModel();
    const root = gltf.scene;
    modelRoot.add(root);

    // Fit model into the viewer stage while preserving authored geometry in the file
    const box = new THREE.Box3().setFromObject(root);
    const size = box.getSize(new THREE.Vector3());
    const center = box.getCenter(new THREE.Vector3());
    const maxDim = Math.max(size.x, size.y, size.z) || 1;
    const targetSize = m.category === 'scene' ? 7.5 : 3.4;
    const s = targetSize / maxDim;
    root.scale.setScalar(s);
    root.position.set(-center.x * s, -box.min.y * s, -center.z * s);

    // Collect meshes and record their original local positions for explode
    root.updateMatrixWorld(true);
    root.traverse((o) => {
      if (!o.isMesh) return;
      o.material = o.material.clone();
      o.material.wireframe = state.wireframe;
      o.userData.basePos = o.position.clone();
      o.userData.baseMaterial = o.material;
      const partBox = new THREE.Box3().setFromObject(o);
      const pc = partBox.getCenter(new THREE.Vector3());
      const bc = box.getCenter(new THREE.Vector3());
      const dir = pc.clone().sub(bc);
      if (dir.lengthSq() < 1e-6) dir.set(Math.random() - 0.5, 0.3, Math.random() - 0.5);
      dir.normalize();
      o.userData.explodeDir = dir;
      state.meshes.push(o);
    });

    resetCamera(targetSize);
    $('#loading').classList.add('hidden');
  }, undefined, (err) => {
    console.error(err);
    $('#loading').textContent = 'خطا در بارگذاری مدل';
  });
}

function resetCamera(targetSize = 3.4) {
  const d = targetSize * 1.45;
  camera.position.set(d * 0.72, d * 0.58, d * 0.95);
  controls.target.set(0, targetSize * 0.44, 0);
  controls.update();
}

function selectPart(name) {
  // Restore previously selected part
  for (const mesh of state.meshes) {
    if (mesh.material !== mesh.userData.baseMaterial) {
      mesh.material.dispose();
      mesh.material = mesh.userData.baseMaterial;
    }
    mesh.material.wireframe = state.wireframe;
  }
  state.selectedPart = state.selectedPart === name ? null : name;
  document.querySelectorAll('.part-row').forEach((r) =>
    r.classList.toggle('active', r.dataset.part === state.selectedPart)
  );
  if (state.selectedPart) {
    const mesh = state.meshes.find((x) => x.name === state.selectedPart);
    if (mesh) {
      const hi = mesh.userData.baseMaterial.clone();
      hi.emissive = new THREE.Color(0x8b3dff);
      hi.emissiveIntensity = 0.85;
      hi.wireframe = state.wireframe;
      mesh.material = hi;
    }
  }
}

// ---------------------------------------------------------------------------
// Toolbar
// ---------------------------------------------------------------------------
$('#btn-rotate').onclick = (e) => {
  state.autoRotate = !state.autoRotate;
  e.currentTarget.classList.toggle('active', state.autoRotate);
};
$('#btn-wire').onclick = (e) => {
  state.wireframe = !state.wireframe;
  e.currentTarget.classList.toggle('active', state.wireframe);
  for (const m of state.meshes) m.material.wireframe = state.wireframe;
};
$('#btn-explode').onclick = (e) => {
  state.explode = !state.explode;
  e.currentTarget.classList.toggle('active', state.explode);
};
$('#btn-grid').onclick = (e) => {
  state.showGrid = !state.showGrid;
  e.currentTarget.classList.toggle('active', state.showGrid);
  grid.visible = state.showGrid;
  ring.visible = state.showGrid;
};
$('#btn-light').onclick = (e) => {
  state.lightPreset = (state.lightPreset + 1) % 2;
  if (state.lightPreset === 0) {
    e.currentTarget.textContent = '☀ نور: استودیو';
    key.color.setHex(0xfff0d6); key.intensity = 2.6;
    rimCool.color.setHex(0x8b6bff); rimCool.intensity = 1.9;
    fillWarm.intensity = 18; arcane.intensity = 12;
    scene.environmentIntensity = 0.65;
  } else {
    e.currentTarget.textContent = '🌇 نور: غروب شهر';
    key.color.setHex(0xffa85c); key.intensity = 3.2;
    rimCool.color.setHex(0x5a45c8); rimCool.intensity = 2.2;
    fillWarm.intensity = 32; arcane.intensity = 22;
    scene.environmentIntensity = 0.4;
  }
};
$('#btn-reset').onclick = () => resetCamera();
$('#btn-grid').classList.add('active');

// Concept art modal
document.querySelectorAll('.thumb').forEach((t) => {
  t.onclick = () => {
    const which = t.dataset.concept;
    $('#modal-img').src = which === 'hero'
      ? '../concepts/hero_knight_reference.png'
      : '../concepts/town_reference.png';
    $('#modal-caption').textContent = which === 'hero'
      ? 'مرجع طراحی قهرمان — شوالیهٔ سایه'
      : 'مرجع طراحی محیط — میدان شهر و قلعهٔ کوهستان';
    $('#concept-modal').hidden = false;
  };
});
document.querySelectorAll('[data-close]').forEach((el) => {
  el.onclick = () => { $('#concept-modal').hidden = true; };
});
window.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') $('#concept-modal').hidden = true;
});

// ---------------------------------------------------------------------------
// Render loop
// ---------------------------------------------------------------------------
const clock = new THREE.Clock();
function animate() {
  requestAnimationFrame(animate);
  const dt = Math.min(clock.getDelta(), 0.05);

  if (state.autoRotate && !state.selectedPart) modelRoot.rotation.y += dt * 0.28;
  const targetExplode = state.explode ? 0.55 : 0;
  state.explodeAmount += (targetExplode - state.explodeAmount) * Math.min(1, dt * 7);
  if (state.explodeAmount > 0.001 || state.explode) {
    for (const m of state.meshes) {
      m.position.copy(m.userData.basePos).addScaledVector(
        m.userData.explodeDir, state.explodeAmount
      );
    }
  }

  controls.update();
  renderer.render(scene, camera);
}

fetch('../catalog.json')
  .then((r) => r.json())
  .then(initCatalog)
  .catch((e) => {
    $('#loading').textContent = 'خطا در خواندن فهرست مدل‌ها: ' + e.message;
    console.error(e);
  });
animate();
