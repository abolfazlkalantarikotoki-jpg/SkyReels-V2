import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

// ===========================================================================
// SHADOW KNIGHT — playable 3D dark-fantasy RPG (Android WebView / Web)
// Phase 1: Procedural 3D models · Phase 2: Base color · Phase 3: PBR textures
// (normal + ORM + emissive maps embedded in the GLBs)
// ===========================================================================
const ASSETS = './models/';
const $ = (s) => document.querySelector(s);
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

const state = {
  level: 85, hp: 8200, maxHp: 8200, mp: 3500, maxMp: 3500,
  gold: 2750000, gem: 12500, potions: 50,
  kills: 0, questGoal: 5, questDone: false, questsDone: 0,
  skin: 'obsidian',
  inventory: [
    { id: 'sword', icon: '⚔', name: 'شمشیر سایه‌زن', qty: 1, type: 'weapon', slot: 'weapon' },
    { id: 'shield', icon: '🛡', name: 'سپر نگهبان', qty: 1, type: 'armor', slot: 'offhand' },
    { id: 'potion', icon: '🧪', name: 'شفابخش سرخ', qty: 50, type: 'consumable' },
    { id: 'helm', icon: '🪖', name: 'کلاهخود شاخ‌دار', qty: 1, type: 'armor', slot: 'helm' },
    { id: 'chest', icon: '🛡', name: 'زرهٔ obsidian', qty: 1, type: 'armor', slot: 'chest' },
    { id: 'ring', icon: '💍', name: 'انگشتر ارکانه', qty: 1, type: 'armor', slot: 'ring' },
    { id: 'mana', icon: '💧', name: 'معجون مانا', qty: 30, type: 'consumable' },
    { id: 'goldore', icon: '🪙', name: 'شمش طلا', qty: 2, type: 'material' },
    { id: 'gem', icon: '💎', name: 'بلور سایه', qty: 4, type: 'material' },
    { id: 'boots', icon: '🥾', name: 'پوتین زرهی', qty: 1, type: 'armor', slot: 'boots' },
    { id: 'scroll', icon: '📜', name: 'طومار بیداری', qty: 3, type: 'consumable' },
    { id: 'gloves', icon: '🧤', name: 'دستکش آهنین', qty: 1, type: 'armor', slot: 'gloves' },
    { id: 'pendant', icon: '📿', name: 'گردنبند قلعه', qty: 1, type: 'armor', slot: 'amulet' },
    { id: 'rune', icon: '✦', name: 'سنگ رون', qty: 8, type: 'material' },
    { id: 'leather', icon: '🟤', name: 'چرم زرهی', qty: 12, type: 'material' },
    { id: 'herb', icon: '🌿', name: 'گیاه درمان', qty: 19, type: 'material' },
    { id: 'key', icon: '🗝', name: 'کلید قلعه', qty: 1, type: 'material' },
    { id: 'crystal', icon: '🔮', name: 'کریستال آسمان', qty: 2, type: 'material' },
  ],
  equipped: { helm: true, chest: true, weapon: true, offhand: true },
  selectedItem: 0,
  sound: true,
  autocam: false,
  quality: 'high',
};

const input = { x: 0, y: 0, keys: new Set(), attack: 0, skills: [0, 0, 0], potion: 0 };

// ---------------------------------------------------------------------------
// Save / load
// ---------------------------------------------------------------------------
const SAVE_KEY = 'shadow_knight_save_v1';
function save() {
  try {
    const { inventory, equipped, gold, gem, potions, kills, questDone, questsDone, skin, sound, quality } = state;
    localStorage.setItem(SAVE_KEY, JSON.stringify({ inventory, equipped, gold, gem, potions, kills, questDone, questsDone, skin, sound, quality }));
  } catch (e) {}
}
function load() {
  try {
    const d = JSON.parse(localStorage.getItem(SAVE_KEY) || 'null');
    if (d) Object.assign(state, d);
  } catch (e) {}
}
load();

// ---------------------------------------------------------------------------
// Web Audio (zero-asset procedural SFX)
// ---------------------------------------------------------------------------
let actx = null;
function beep(freq, dur, type = 'sine', gain = 0.08, slide = 0) {
  if (!state.sound) return;
  try {
    actx = actx || new (window.AudioContext || window.webkitAudioContext)();
    if (actx.state === 'suspended') actx.resume();
    const o = actx.createOscillator(), g = actx.createGain();
    o.type = type; o.frequency.setValueAtTime(freq, actx.currentTime);
    if (slide) o.frequency.exponentialRampToValueAtTime(Math.max(40, freq + slide), actx.currentTime + dur);
    g.gain.setValueAtTime(gain, actx.currentTime);
    g.gain.exponentialRampToValueAtTime(0.0001, actx.currentTime + dur);
    o.connect(g); g.connect(actx.destination); o.start(); o.stop(actx.currentTime + dur);
  } catch (e) {}
}
const sfx = {
  slash: () => beep(420, 0.16, 'sawtooth', 0.06, -320),
  bolt: () => beep(780, 0.22, 'sine', 0.07, -520),
  nova: () => beep(180, 0.45, 'triangle', 0.10, 360),
  storm: () => beep(320, 0.35, 'sawtooth', 0.08, 260),
  hit: () => beep(110, 0.12, 'square', 0.05, -60),
  heal: () => beep(540, 0.28, 'sine', 0.07, 320),
  level: () => beep(660, 0.4, 'triangle', 0.08, 440),
};

// ---------------------------------------------------------------------------
// Three.js world
// ---------------------------------------------------------------------------
const canvas = $('#world');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' });
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.6));
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.18;
renderer.outputColorSpace = THREE.SRGBColorSpace;

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x2a2733);
scene.fog = new THREE.FogExp2(0x2d2836, 0.011);
const camera = new THREE.PerspectiveCamera(58, 1, 0.1, 220);

// PBR image-based lighting (Phase 3): without an environment map the metallic
// obsidian/steel/gold materials and the normal maps read almost flat.
{
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.62;
  pmrem.dispose();
}

// Sky dome gradient
{
  const skyGeo = new THREE.SphereGeometry(150, 24, 16);
  const pos = skyGeo.attributes.position;
  const colors = [];
  const top = new THREE.Color(0x2b2a44), mid = new THREE.Color(0x6b5c63), bot = new THREE.Color(0xb08862);
  for (let i = 0; i < pos.count; i++) {
    const h = clamp((pos.getY(i) / 150 + 0.15) / 1.15, 0, 1);
    const c = h < 0.45 ? bot.clone().lerp(mid, h / 0.45) : mid.clone().lerp(top, (h - 0.45) / 0.55);
    colors.push(c.r, c.g, c.b);
  }
  skyGeo.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
  scene.add(new THREE.Mesh(skyGeo, new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.BackSide, fog: false })));
}

scene.add(new THREE.HemisphereLight(0xd7c8e8, 0x2b222d, 1.15));
const sun = new THREE.DirectionalLight(0xffd2a1, 2.35);
sun.position.set(14, 22, 12);
scene.add(sun);
const rim = new THREE.DirectionalLight(0x9a6bff, 1.15);
rim.position.set(-12, 9, -14);
scene.add(rim);
const fountainGlow = new THREE.PointLight(0xff9f45, 14, 18, 2);
fountainGlow.position.set(-3.6, 2.4, 2.0);
scene.add(fountainGlow);
const arcaneGlow = new THREE.PointLight(0xa855ff, 10, 14, 2);
arcaneGlow.position.set(3.8, 2.4, 2.2);
scene.add(arcaneGlow);

// Outer ground to avoid void beyond the plaza disc
const outerGround = new THREE.Mesh(
  new THREE.CircleGeometry(110, 48),
  new THREE.MeshStandardMaterial({ color: 0x24202a, roughness: 0.95 })
);
outerGround.rotation.x = -Math.PI / 2;
outerGround.position.y = -0.03;
scene.add(outerGround);

const loader = new GLTFLoader();
// Embedded-GLB bridge: inside the Android APK models travel as base64 in
// js/glb-data.js (window.__GLB) because file:// pages cannot fetch().
function glbBuffer(file) {
  const b64 = window.__GLB && window.__GLB[file];
  if (!b64) return null;
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return bytes.buffer;
}
window.__glTFBuffer = glbBuffer;
const loadGLB = (file) => new Promise((res, rej) => {
  const buf = glbBuffer(file);
  if (buf) { loader.parse(buf, '', (g) => res(g.scene), rej); return; }
  loader.load(ASSETS + file, (g) => res(g.scene), undefined, rej);
});

let hero = null, heroParts = null;
const enemies = [], projectiles = [], effects = [];
let camYaw = 0.35, camDist = 6.0, camHeight = 3.3;
const heroPos = new THREE.Vector3(0, 0, 3.4);
let heroYaw = Math.PI; // facing into the square / castle
let walkPhase = 0, attackPhase = 0;
let elapsed = 0;

function makePivot(name, pivot, meshList) {
  const g = new THREE.Group();
  g.position.copy(pivot);
  for (const m of meshList) {
    m.position.sub(pivot);
    g.add(m);
  }
  return g;
}

async function buildWorld() {
  const [town, castle, islandA, islandB, heroGLB, houseA, houseB] = await Promise.all([
    loadGLB('town_square.glb'), loadGLB('gothic_castle.glb'),
    loadGLB('floating_island.glb'), loadGLB('floating_island.glb'),
    loadGLB('hero_knight.glb'), loadGLB('town_house_a.glb'), loadGLB('town_house_b.glb'),
  ]);

  scene.add(town);
  castle.scale.setScalar(1.25);
  castle.position.set(0, -4.0, -44);
  scene.add(castle);
  islandA.scale.setScalar(0.85); islandA.position.set(-16, 17, -30); scene.add(islandA);
  islandB.scale.setScalar(0.65); islandB.position.set(17, 20, -36); scene.add(islandB);
  houseA.position.set(-13.5, 0, 6); houseA.rotation.y = 1.45; scene.add(houseA);
  houseB.position.set(13.5, 0, 6); houseB.rotation.y = -1.45; scene.add(houseB);

  // Hero + articulated limb pivots
  hero = new THREE.Group();
  const heroModel = heroGLB;
  hero.add(heroModel);
  hero.position.copy(heroPos);
  hero.rotation.y = heroYaw;
  scene.add(hero);

  const all = [];
  heroModel.traverse((o) => { if (o.isMesh) all.push(o); });
  const pick = (pred) => all.filter((m) => pred(m.name));
  heroParts = {
    legL: makePivot('legL', new THREE.Vector3(-0.18, 0.95, 0),
      pick((n) => /_(thigh|greave|sabaton|knee)(-1)$/.test(n) || /^thigh_plate_-1$/.test(n))),
    legR: makePivot('legR', new THREE.Vector3(0.18, 0.95, 0),
      pick((n) => /_(thigh|greave|sabaton|knee)_1$/.test(n) || /^thigh_plate_1$/.test(n))),
    armL: makePivot('armL', new THREE.Vector3(-0.36, 1.45, 0),
      pick((n) => /^(upper_arm|elbow|elbow_spike|forearm|gauntlet)_-1$/.test(n))),
    armR: makePivot('armR', new THREE.Vector3(0.36, 1.45, 0),
      pick((n) => /^(upper_arm|elbow|elbow_spike|forearm|gauntlet)_1$/.test(n) || n.startsWith('sword_'))),
    cape: makePivot('cape', new THREE.Vector3(0, 1.50, -0.15),
      pick((n) => n.startsWith('cape_'))),
  };
  for (const g of Object.values(heroParts)) heroModel.add(g);
  applySkin();

  // Spawn shadow creatures
  for (let i = 0; i < 4; i++) spawnEnemy(i);
  requestAnimationFrame(loop);
}

// Phase 3 PBR quality switch: high keeps the baked normal maps, medium turns
// them off (cheaper fragment shader on low-end phones).
let pbrHigh = true;
function setQuality(high) {
  pbrHigh = !!high;
  scene.traverse((o) => {
    if (!o.isMesh) return;
    const mats = Array.isArray(o.material) ? o.material : [o.material];
    for (const m of mats) {
      if (!m || !m.isMeshStandardMaterial) continue;
      if (m.userData.nrm0 === undefined) m.userData.nrm0 = m.normalScale ? m.normalScale.clone() : null;
      if (m.normalMap) {
        if (high) { if (m.userData.nrm0) m.normalScale.copy(m.userData.nrm0); }
        else m.normalScale.set(0, 0);
      }
      m.needsUpdate = true;
    }
  });
  if (window.renderer) window.renderer.setPixelRatio(window.devicePixelRatio ? Math.min(window.devicePixelRatio, high ? 1.6 : 1.0) : 1);
}
window.setQuality = setQuality;

function applySkin() {
  if (!hero) return;
  const tints = {
    obsidian: new THREE.Color(0xffffff),
    crimson: new THREE.Color(0xd9a0a0),
    arcane: new THREE.Color(0xbca8ff),
  };
  const c = tints[state.skin] || tints.obsidian;
  hero.traverse((o) => {
    if (!o.isMesh) return;
    if (o.material?.name === 'obsidian' || o.material?.name === 'dark_steel') o.material.color.copy(c);
  });
}

// ---------------------------------------------------------------------------
// Enemies & combat
// ---------------------------------------------------------------------------
function createEnemyMesh() {
  const g = new THREE.Group();
  const body = new THREE.Mesh(
    new THREE.IcosahedronGeometry(0.58, 1),
    new THREE.MeshStandardMaterial({ color: 0x17121f, roughness: 0.65, metalness: 0.3,
      emissive: 0x2a1044, emissiveIntensity: 0.55, flatShading: true })
  );
  body.position.y = 0.78; g.add(body);
  const eyeMat = new THREE.MeshBasicMaterial({ color: 0xd06bff });
  for (const s of [-1, 1]) {
    const e = new THREE.Mesh(new THREE.SphereGeometry(0.075, 8, 6), eyeMat);
    e.position.set(s * 0.18, 0.90, 0.49); g.add(e);
    const horn = new THREE.Mesh(new THREE.ConeGeometry(0.11, 0.45, 5),
      new THREE.MeshStandardMaterial({ color: 0x2a1f36, metalness: 0.7, roughness: 0.4 }));
    horn.position.set(s * 0.30, 1.35, -0.05); horn.rotation.z = -s * 0.35; g.add(horn);
  }
  const ring = new THREE.Mesh(new THREE.TorusGeometry(0.65, 0.025, 6, 18),
    new THREE.MeshBasicMaterial({ color: 0x9d5cff, transparent: true, opacity: 0.65 }));
  ring.rotation.x = Math.PI / 2; ring.position.y = 0.06; g.add(ring);
  g.userData.ring = ring;
  return g;
}
function spawnEnemy(slot) {
  const angle = (slot / 4) * Math.PI * 2 + 0.6;
  const r = 7.5 + (slot % 2) * 2;
  const mesh = createEnemyMesh();
  mesh.position.set(Math.cos(angle) * r, 0, Math.sin(angle) * r - 1);
  scene.add(mesh);
  enemies.push({ mesh, hp: 1200, maxHp: 1200, atkTimer: 0, slot, dead: false, respawn: 0 });
}

function screenPos(worldVec) {
  const p = worldVec.clone().project(camera);
  return { x: (p.x * 0.5 + 0.5) * window.innerWidth, y: (-p.y * 0.5 + 0.5) * window.innerHeight, vis: p.z < 1 };
}
function showDamage(worldVec, amount, cls = '') {
  const s = screenPos(worldVec.clone().add(new THREE.Vector3(0, 1.4, 0)));
  if (!s.vis) return;
  const el = document.createElement('div');
  el.className = 'dmg-num ' + cls;
  el.textContent = (cls === 'heal' ? '+' : '') + Math.round(amount);
  el.style.left = s.x + 'px'; el.style.top = s.y + 'px';
  $('#damage-layer').appendChild(el);
  setTimeout(() => el.remove(), 900);
}
function ringVFX(pos, color = 0xb66cff) {
  const m = new THREE.Mesh(
    new THREE.RingGeometry(0.25, 0.42, 28),
    new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.85, side: THREE.DoubleSide })
  );
  m.rotation.x = -Math.PI / 2; m.position.copy(pos).add(new THREE.Vector3(0, 0.12, 0));
  scene.add(m);
  effects.push({ mesh: m, life: 0.55, max: 0.55, type: 'ring' });
}
function slashVFX(pos, yaw) {
  const m = new THREE.Mesh(
    new THREE.TorusGeometry(1.45, 0.07, 6, 22, Math.PI * 0.85),
    new THREE.MeshBasicMaterial({ color: 0xcf8bff, transparent: true, opacity: 0.9 })
  );
  m.position.copy(pos).add(new THREE.Vector3(0, 1.1, 0));
  m.rotation.set(Math.PI / 2.6, yaw, 0);
  scene.add(m);
  effects.push({ mesh: m, life: 0.32, max: 0.32, type: 'slash' });
}

function damageEnemy(e, amount, arcane = false) {
  if (e.dead) return;
  e.hp -= amount;
  showDamage(e.mesh.position, amount, arcane ? 'arcane' : '');
  sfx.hit();
  if (e.hp <= 0) {
    e.dead = true; e.mesh.visible = false; e.respawn = 9;
    ringVFX(e.mesh.position, 0xffb347);
    const goldGain = 12500 + Math.floor(Math.random() * 7500);
    state.gold += goldGain;
    state.gem += 3;
    state.kills++;
    showToast('سایه‌زده شکست خورد · +' + goldGain.toLocaleString('en-US') + ' طلا');
    if (!state.questDone && state.kills >= state.questGoal) {
      state.questDone = true; state.questsDone++;
      state.gold += 50000; state.gem += 50;
      showToast('ماموریت اصلی تکمیل شد! +۵۰٬۰۰۰ طلا');
      sfx.level();
    }
    save(); updateHUD();
  }
}

function doAttack() {
  if (input.attack > 0 || !hero) return;
  input.attack = 0.42; attackPhase = 0;
  sfx.slash();
  const fwd = new THREE.Vector3(-Math.sin(heroYaw), 0, -Math.cos(heroYaw));
  slashVFX(heroPos, heroYaw);
  for (const e of enemies) {
    if (e.dead) continue;
    const d = e.mesh.position.clone().sub(heroPos);
    if (d.length() < 3.4 && d.normalize().dot(fwd) > -0.15) damageEnemy(e, 820 + state.level * 8);
  }
}

const SKILLS = [
  { cost: 180, name: 'تیر سایه', cd: 0.7, fn: () => {
      sfx.bolt();
      const target = enemies.filter((e) => !e.dead).sort((a, b) =>
        a.mesh.position.distanceTo(heroPos) - b.mesh.position.distanceTo(heroPos))[0];
      const dir = target ? target.mesh.position.clone().sub(heroPos).setY(0.95).normalize()
        : new THREE.Vector3(-Math.sin(heroYaw), 0, -Math.cos(heroYaw));
      const m = new THREE.Mesh(new THREE.SphereGeometry(0.22, 10, 8),
        new THREE.MeshBasicMaterial({ color: 0xc880ff }));
      m.position.copy(heroPos).add(new THREE.Vector3(0, 1.15, 0));
      scene.add(m);
      projectiles.push({ mesh: m, dir, life: 1.4, dmg: 1050 });
    } },
  { cost: 600, name: 'انفجار ارکانه', cd: 2.4, fn: () => {
      sfx.nova(); ringVFX(heroPos, 0xd06bff); ringVFX(heroPos, 0x8b45ff);
      for (const e of enemies) if (!e.dead && e.mesh.position.distanceTo(heroPos) < 6.5)
        damageEnemy(e, 1450, true);
    } },
  { cost: 900, name: 'طوفان شمشیر', cd: 3.2, fn: () => {
      sfx.storm(); ringVFX(heroPos, 0xffd27a); slashVFX(heroPos, heroYaw);
      input.attack = 0.6; attackPhase = 0;
      for (const e of enemies) if (!e.dead && e.mesh.position.distanceTo(heroPos) < 4.6)
        damageEnemy(e, 2100, true);
    } },
];

function castSkill(i) {
  const sk = SKILLS[i];
  if (input.skills[i] > 0) return;
  if (state.mp < sk.cost) return showToast('مانا کافی نیست');
  state.mp -= sk.cost; input.skills[i] = sk.cd;
  sk.fn(); updateHUD();
}
function usePotion() {
  if (input.potion > 0) return;
  if (state.potions <= 0) return showToast('شفابخش تمام شد');
  if (state.hp >= state.maxHp) return showToast('سلامتی کامل است');
  state.potions--; state.hp = Math.min(state.maxHp, state.hp + 2200);
  input.potion = 1.2; sfx.heal();
  showDamage(heroPos.clone().add(new THREE.Vector3(0, 1.8, 0)), 2200, 'heal');
  updateHUD(); save();
}

// ---------------------------------------------------------------------------
// Input (joystick, swipe camera, keyboard)
// ---------------------------------------------------------------------------
const joyZone = $('#joystick-zone'), knob = $('#joy-knob');
let joyPointer = null;
function updateJoy(e) {
  const r = joyZone.getBoundingClientRect();
  const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
  let dx = e.clientX - cx, dy = e.clientY - cy;
  const dist = Math.hypot(dx, dy), max = 38;
  if (dist > max) { dx = dx / dist * max; dy = dy / dist * max; }
  knob.style.transform = `translate(${dx}px, ${dy}px)`;
  input.x = dx / max; input.y = dy / max;
}
joyZone.addEventListener('pointerdown', (e) => { joyPointer = e.pointerId; joyZone.setPointerCapture(e.pointerId); updateJoy(e); });
joyZone.addEventListener('pointermove', (e) => { if (e.pointerId === joyPointer) updateJoy(e); });
const endJoy = (e) => { if (e.pointerId === joyPointer) { joyPointer = null; input.x = 0; input.y = 0; knob.style.transform = ''; } };
joyZone.addEventListener('pointerup', endJoy); joyZone.addEventListener('pointercancel', endJoy);

let camPointer = null, lastX = 0;
canvas.addEventListener('pointerdown', (e) => { camPointer = e.pointerId; lastX = e.clientX; });
canvas.addEventListener('pointermove', (e) => {
  if (e.pointerId === camPointer) { camYaw -= (e.clientX - lastX) * 0.007; lastX = e.clientX; }
});
canvas.addEventListener('pointerup', () => { camPointer = null; });
canvas.addEventListener('pointercancel', () => { camPointer = null; });

window.addEventListener('keydown', (e) => {
  input.keys.add(e.code);
  if (e.code === 'Space') doAttack();
  if (e.code === 'Digit1') castSkill(0);
  if (e.code === 'Digit2') castSkill(1);
  if (e.code === 'Digit3') castSkill(2);
  if (e.code === 'KeyQ') usePotion();
  if (e.code === 'KeyI') toggleMenu();
});
window.addEventListener('keyup', (e) => input.keys.delete(e.code));

// ---------------------------------------------------------------------------
// HUD & minimap
// ---------------------------------------------------------------------------
let toastTimer = 0;
function showToast(msg) {
  const t = $('#toast'); t.textContent = msg; t.classList.add('show');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove('show'), 2200);
}
function updateHUD() {
  window.__hudReady = true;
  $('#hud-level').textContent = state.level;
  $('#menu-level').textContent = state.level;
  $('#hp-fill').style.width = (state.hp / state.maxHp * 100) + '%';
  $('#mp-fill').style.width = (state.mp / state.maxMp * 100) + '%';
  $('#hp-text').textContent = Math.round(state.hp) + ' / ' + state.maxHp;
  $('#mp-text').textContent = Math.round(state.mp) + ' / ' + state.maxMp;
  $('#hud-gold').textContent = state.gold.toLocaleString('en-US');
  $('#hud-gem').textContent = state.gem.toLocaleString('en-US');
  $('#potion-count').textContent = state.potions;
  $('#menu-hp').textContent = Math.round(state.hp);
  $('#menu-mp').textContent = Math.round(state.mp);
  $('#menu-atk').textContent = (8250 + (state.level - 85) * 120).toLocaleString('en-US');
  $('#menu-def').textContent = (6720 + (state.level - 85) * 90).toLocaleString('en-US');
  $('#menu-kills').textContent = state.kills;
  $('#menu-quests').textContent = state.questsDone;
  $('#menu-gold').textContent = state.gold.toLocaleString('en-US');
  $('#menu-gem').textContent = state.gem.toLocaleString('en-US');
  $('#quest-prog').textContent = state.questDone ? 'تکمیل شد ✓' : `سایه‌زده‌ها: ${state.kills} / ${state.questGoal}`;
  $('#quest-desc').textContent = state.questDone ? 'ماموریت بعدی: صعود به قلعهٔ سایه‌ها' : 'سایه‌زده‌های میدان را نابود کنید';
  $('#quest-box').classList.toggle('done', state.questDone);
  const qEl = $('#menu-quest-text');
  if (qEl) qEl.textContent = state.questDone ? 'تکمیل شد — پاداش دریافت گردید' : `۵ سایه‌زده را شکست دهید (${state.kills} / 5)`;
  if (window.renderInventory) window.renderInventory();
}

let mapTick = 0;
function drawMinimap() {
  const c = $('#minimap-canvas'), ctx = c.getContext('2d');
  const W = c.width, R = W / 2;
  ctx.clearRect(0, 0, W, W);
  ctx.save(); ctx.beginPath(); ctx.arc(R, R, R - 2, 0, Math.PI * 2); ctx.clip();
  const grad = ctx.createRadialGradient(R, R, 4, R, R, R);
  grad.addColorStop(0, '#3a3540'); grad.addColorStop(1, '#17141d');
  ctx.fillStyle = grad; ctx.fillRect(0, 0, W, W);
  // Plaza & fountain
  ctx.strokeStyle = '#8d6b33'; ctx.lineWidth = 2;
  ctx.beginPath(); ctx.arc(R, R, 42, 0, Math.PI * 2); ctx.stroke();
  ctx.fillStyle = '#5d86a6'; ctx.beginPath(); ctx.arc(R, R, 7, 0, Math.PI * 2); ctx.fill();
  // Houses
  ctx.fillStyle = '#7b5a3a';
  for (const [x, y] of [[-42, -20], [-44, 20], [42, -20], [44, 20], [-20, 44], [20, 44]]) {
    ctx.fillRect(R + x - 7, R + y - 6, 14, 12);
  }
  // Enemies
  ctx.fillStyle = '#c86bff';
  for (const e of enemies) if (!e.dead) {
    ctx.beginPath(); ctx.arc(R + e.mesh.position.x * 2.7, R + e.mesh.position.z * 2.7, 3, 0, Math.PI * 2); ctx.fill();
  }
  // Hero arrow
  const hx = R + heroPos.x * 2.7, hy = R + heroPos.z * 2.7;
  ctx.save(); ctx.translate(hx, hy); ctx.rotate(-heroYaw);
  ctx.fillStyle = '#ffd166'; ctx.beginPath(); ctx.moveTo(0, -7); ctx.lineTo(5, 6); ctx.lineTo(-5, 6); ctx.closePath(); ctx.fill();
  ctx.restore(); ctx.restore();
}

// ---------------------------------------------------------------------------
// Main loop
// ---------------------------------------------------------------------------
const clock = new THREE.Clock();
function loop() {
  requestAnimationFrame(loop);
  const dt = Math.min(clock.getDelta(), 0.05);
  elapsed += dt;

  // Movement input
  let mx = input.x, my = input.y;
  if (input.keys.has('KeyW') || input.keys.has('ArrowUp')) my -= 1;
  if (input.keys.has('KeyS') || input.keys.has('ArrowDown')) my += 1;
  if (input.keys.has('KeyA') || input.keys.has('ArrowLeft')) mx -= 1;
  if (input.keys.has('KeyD') || input.keys.has('ArrowRight')) mx += 1;
  const mag = Math.hypot(mx, my);
  if (mag > 1) { mx /= mag; my /= mag; }
  const fwd = new THREE.Vector3(-Math.sin(camYaw), 0, -Math.cos(camYaw));
  const right = new THREE.Vector3(Math.cos(camYaw), 0, -Math.sin(camYaw));
  const vel = fwd.clone().multiplyScalar(-my * 4.2).add(right.clone().multiplyScalar(mx * 4.2));
  const moving = Math.hypot(mx, my) > 0.08;
  if (moving) {
    heroPos.addScaledVector(vel, dt);
    const rad = Math.hypot(heroPos.x, heroPos.z);
    if (rad > 12.5) { heroPos.x *= 12.5 / rad; heroPos.z *= 12.5 / rad; }
    const targetYaw = Math.atan2(-vel.x, -vel.z);
    let diff = ((targetYaw - heroYaw + Math.PI * 3) % (Math.PI * 2)) - Math.PI;
    heroYaw += diff * Math.min(1, dt * 10);
    walkPhase += dt * 10;
  }
  if (hero) {
    hero.position.copy(heroPos);
    hero.rotation.y = heroYaw;
    if (heroParts) {
      const swing = moving ? Math.sin(walkPhase) * 0.48 : Math.sin(elapsed * 1.8) * 0.03;
      heroParts.legL.rotation.x = swing;
      heroParts.legR.rotation.x = -swing;
      heroParts.armL.rotation.x = -swing * 0.55;
      heroParts.armR.rotation.x = swing * 0.45;
      heroParts.cape.rotation.x = Math.sin(elapsed * 2.2) * 0.045 + (moving ? 0.12 : 0);
      hero.position.y = moving ? Math.abs(Math.sin(walkPhase)) * 0.045 : 0;
      if (input.attack > 0) {
        const p = 1 - input.attack / 0.42;
        heroParts.armR.rotation.x = -1.7 * Math.sin(Math.PI * clamp(p, 0, 1));
        heroParts.armR.rotation.z = -0.5 * Math.sin(Math.PI * clamp(p, 0, 1));
      } else heroParts.armR.rotation.z = 0;
    }
  }

  // Timers & regen
  for (let i = 0; i < 3; i++) input.skills[i] = Math.max(0, input.skills[i] - dt);
  input.attack = Math.max(0, input.attack - dt);
  input.potion = Math.max(0, input.potion - dt);
  state.mp = Math.min(state.maxMp, state.mp + dt * 14);
  document.querySelectorAll('.skill').forEach((b) => b.classList.toggle('cooldown',
    (b.dataset.skill !== undefined && input.skills[+b.dataset.skill] > 0) || (b.id === 'btn-potion' && input.potion > 0)));

  // Enemies AI
  for (const e of enemies) {
    if (e.dead) {
      e.respawn -= dt;
      if (e.respawn <= 0) {
        e.dead = false; e.hp = e.maxHp; e.mesh.visible = true;
        const a = Math.random() * Math.PI * 2, r = 8 + Math.random() * 3;
        e.mesh.position.set(Math.cos(a) * r, 0, Math.sin(a) * r);
      }
      continue;
    }
    const toHero = heroPos.clone().sub(e.mesh.position); toHero.y = 0;
    const dist = toHero.length();
    if (dist < 11 && dist > 1.65) {
      e.mesh.position.addScaledVector(toHero.normalize(), dt * 1.65);
      e.mesh.rotation.y = Math.atan2(-toHero.x, -toHero.z);
    }
    e.mesh.position.y = Math.sin(elapsed * 2.8 + e.slot) * 0.10;
    e.mesh.userData.ring.rotation.z += dt * 1.4;
    e.atkTimer -= dt;
    if (dist <= 1.9 && e.atkTimer <= 0) {
      e.atkTimer = 1.6;
      const dmg = 110 + state.level;
      state.hp = Math.max(0, state.hp - dmg);
      showDamage(heroPos, dmg); sfx.hit();
      updateHUD();
      if (state.hp <= 0) {
        state.hp = state.maxHp; state.mp = state.maxMp;
        state.gold = Math.max(0, state.gold - 10000);
        showToast('شکست خوردید · ۱۰٬۰۰۰ طلا از دست رفت');
        heroPos.set(0, 0, 3.4); updateHUD(); save();
      }
    }
  }

  // Projectiles
  for (let i = projectiles.length - 1; i >= 0; i--) {
    const p = projectiles[i]; p.life -= dt;
    p.mesh.position.addScaledVector(p.dir, dt * 15);
    for (const e of enemies) if (!e.dead && e.mesh.position.distanceTo(p.mesh.position) < 1.25) {
      damageEnemy(e, p.dmg, true); p.life = 0; ringVFX(p.mesh.position); break;
    }
    if (p.life <= 0) { scene.remove(p.mesh); projectiles.splice(i, 1); }
  }
  // Effects
  for (let i = effects.length - 1; i >= 0; i--) {
    const fx = effects[i]; fx.life -= dt;
    const t = 1 - fx.life / fx.max;
    fx.mesh.scale.setScalar(fx.type === 'ring' ? 1 + t * 7 : 1 + t * 0.5);
    fx.mesh.material.opacity = 0.9 * (1 - t);
    if (fx.life <= 0) { scene.remove(fx.mesh); fx.mesh.geometry.dispose(); effects.splice(i, 1); }
  }

  // Camera follow
  if (state.autocam) camYaw += dt * 0.18;
  const desired = new THREE.Vector3(
    heroPos.x + Math.sin(camYaw) * camDist,
    camHeight,
    heroPos.z + Math.cos(camYaw) * camDist
  );
  camera.position.lerp(desired, Math.min(1, dt * 7));
  camera.lookAt(heroPos.x, heroPos.y + 1.25, heroPos.z);
  renderer.render(scene, camera);

  if (++mapTick % 5 === 0) drawMinimap();
  if (++mapTick % 40 === 0) updateHUD();
}

// ---------------------------------------------------------------------------
// UI wiring (also used by ui.js if present)
// ---------------------------------------------------------------------------
const menu = $('#menu');
function toggleMenu(force) {
  const open = force !== undefined ? force : menu.classList.contains('hidden');
  menu.classList.toggle('hidden', !open);
  $('#hud').style.opacity = open ? '0.25' : '1';
  if (open && window.refreshAvatar) window.refreshAvatar();
  if (open) history.pushState({ menu: 1 }, '');
}
window.gameBack = () => {
  if (!menu.classList.contains('hidden')) { toggleMenu(false); return true; }
  return false;
};
window.addEventListener('popstate', () => toggleMenu(false));
window.state = state;
window.updateHUD = updateHUD;
window.renderer = renderer;
window.toggleMenu = toggleMenu;
window.showToast = showToast;
window.applySkin = applySkin;
window.saveState = save;

function resize() {
  const w = window.innerWidth, h = window.innerHeight;
  renderer.setSize(w, h, false);
  camera.aspect = w / h; camera.updateProjectionMatrix();
}
window.addEventListener('resize', resize);
resize();

$('#btn-attack').addEventListener('pointerdown', doAttack);
$('#btn-potion').addEventListener('pointerdown', usePotion);
document.querySelectorAll('.skill[data-skill]').forEach((b) =>
  b.addEventListener('pointerdown', () => castSkill(+b.dataset.skill)));
$('#btn-menu').addEventListener('pointerdown', () => toggleMenu(true));
$('#btn-bag').addEventListener('pointerdown', () => toggleMenu(true));
$('#btn-shop').addEventListener('pointerdown', () => showToast('فروشگاه در مرحلهٔ بعدی باز می‌شود'));
$('#btn-settings').addEventListener('pointerdown', () => toggleMenu(true));

buildWorld().then(() => { updateHUD(); drawMinimap(); setQuality(state.quality !== 'medium'); });
