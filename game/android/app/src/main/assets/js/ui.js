import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

const $ = (s) => document.querySelector(s);
const state = window.state;

// ---------------------------------------------------------------------------
// 3D character preview inside inventory
// ---------------------------------------------------------------------------
const avCanvas = $('#avatar-canvas');
const avRenderer = new THREE.WebGLRenderer({ canvas: avCanvas, antialias: true, alpha: true });
avRenderer.setPixelRatio(Math.min(devicePixelRatio || 1, 1.5));
avRenderer.toneMapping = THREE.ACESFilmicToneMapping;
avRenderer.toneMappingExposure = 1.25;
avRenderer.outputColorSpace = THREE.SRGBColorSpace;

const avScene = new THREE.Scene();
const avCam = new THREE.PerspectiveCamera(36, 1, 0.05, 30);
avCam.position.set(0.3, 1.2, 3.9);
avCam.lookAt(0, 0.98, 0);
{
  const pm = new THREE.PMREMGenerator(avRenderer);
  avScene.environment = pm.fromScene(new RoomEnvironment(), 0.04).texture;
  avScene.environmentIntensity = 0.7;
  pm.dispose();
}
avScene.add(new THREE.HemisphereLight(0xd9c8f0, 0x1d1525, 1.6));
const avKey = new THREE.DirectionalLight(0xffd6a5, 2.4); avKey.position.set(2.5, 4, 3); avScene.add(avKey);
const avRim = new THREE.DirectionalLight(0xa855ff, 2.0); avRim.position.set(-2, 2, -3); avScene.add(avRim);

const pedestal = new THREE.Group();
pedestal.add(new THREE.Mesh(new THREE.CylinderGeometry(0.75, 0.85, 0.08, 32),
  new THREE.MeshStandardMaterial({ color: 0x241c2d, metalness: 0.7, roughness: 0.4 })));
const runeRing = new THREE.Mesh(new THREE.TorusGeometry(0.72, 0.02, 6, 40),
  new THREE.MeshBasicMaterial({ color: 0xd9ad5b }));
runeRing.rotation.x = Math.PI / 2; runeRing.position.y = 0.055;
pedestal.add(runeRing);
avScene.add(pedestal);

let avHero = null;
{
  const avLoader = new GLTFLoader();
  const onHero = (g) => {
    avHero = g.scene;
    avScene.add(avHero);
    window.applySkin && window.applySkin();
  };
  const buf = window.__glTFBuffer && window.__glTFBuffer('hero_knight.glb');
  if (buf) avLoader.parse(buf, '', onHero, () => {});
  else avLoader.load('./models/hero_knight.glb', onHero);
}
function resizeAvatar() {
  const w = avCanvas.clientWidth || 200, h = avCanvas.clientHeight || 400;
  avRenderer.setSize(w, h, false);
  avCam.aspect = w / h; avCam.updateProjectionMatrix();
}
new ResizeObserver(resizeAvatar).observe(avCanvas);
resizeAvatar();
let avAngle = 0;
function avatarLoop() {
  requestAnimationFrame(avatarLoop);
  if (avHero && !$('#menu').classList.contains('hidden')) {
    avAngle += 0.008;
    avHero.rotation.y = avAngle;
    avHero.traverse((o) => {
      if (o.isMesh && (o.material?.name === 'obsidian' || o.material?.name === 'dark_steel')) {
        const c = { obsidian: 0xffffff, crimson: 0xd9a0a0, arcane: 0xbca8ff }[state.skin] || 0xffffff;
        o.material.color.setHex(c);
      }
    });
    avRenderer.render(avScene, avCam);
  }
}
avatarLoop();
window.refreshAvatar = resizeAvatar;

// ---------------------------------------------------------------------------
// Inventory grid & actions
// ---------------------------------------------------------------------------
function renderInventory() {
  const grid = $('#inv-grid');
  if (!grid) return;
  grid.innerHTML = '';
  state.inventory.forEach((it, i) => {
    const cell = document.createElement('div');
    cell.className = 'inv-cell' + (i === state.selectedItem ? ' selected' : '');
    const equipped = state.equipped[it.slot] && it.id !== 'potion';
    cell.innerHTML = `<span>${it.icon}</span><span class="nm">${it.name}</span>` +
      (it.qty > 1 ? `<span class="qty">${it.qty}</span>` : '') +
      (equipped ? '<span style="position:absolute;top:1px;right:3px;font-size:8px;color:#d9ad5b">✦</span>' : '');
    cell.onclick = () => { state.selectedItem = i; renderInventory(); };
    grid.appendChild(cell);
  });
  $('#inv-cap').textContent = `${state.inventory.length} / 24`;
  document.querySelectorAll('.slot').forEach((s) =>
    s.classList.toggle('equipped', !!state.equipped[s.dataset.slot]));
}
window.renderInventory = renderInventory;
renderInventory();

function selected() { return state.inventory[state.selectedItem]; }
function msg(t) { window.showToast && window.showToast(t); }

$('#inv-equip').onclick = () => {
  const it = selected(); if (!it) return;
  if (!it.slot) return msg('این آیتم قابل تجهیز نیست');
  state.equipped[it.slot] = !state.equipped[it.slot];
  msg(state.equipped[it.slot] ? `${it.name} تجهیز شد` : `${it.name} برداشته شد`);
  window.saveState && window.saveState(); renderInventory();
};
$('#inv-use').onclick = () => {
  const it = selected(); if (!it) return;
  if (it.id === 'potion' || it.id === 'mana') {
    if (it.qty <= 0) return msg('تعداد کافی نیست');
    it.qty--;
    if (it.id === 'potion') state.hp = Math.min(state.maxHp, state.hp + 2200);
    else state.mp = Math.min(state.maxMp, state.mp + 1500);
    state.potions = (state.inventory.find((x) => x.id === 'potion') || {}).qty || 0;
    msg(`${it.name} استفاده شد`);
  } else if (it.type === 'material') {
    msg('این مادهٔ ساخت است');
  } else msg('از این آیتم می‌توان در منوی تجهیزات استفاده کرد');
  window.saveState && window.saveState();
  window.state && updateAll(); renderInventory();
};
$('#inv-sell').onclick = () => {
  const it = selected(); if (!it) return;
  if (it.slot && state.equipped[it.slot]) return msg('ابتدا آیتم را از تجهیزات خارج کنید');
  const price = it.type === 'weapon' ? 25000 : it.type === 'armor' ? 18000 : 1200;
  state.gold += price;
  if (it.qty > 1) it.qty--; else state.inventory.splice(state.selectedItem, 1);
  state.selectedItem = Math.min(state.selectedItem, state.inventory.length - 1);
  state.potions = (state.inventory.find((x) => x.id === 'potion') || {}).qty || 0;
  msg(`فروخته شد · +${price.toLocaleString('en-US')} طلا`);
  window.saveState && window.saveState(); updateAll(); renderInventory();
};
$('#inv-drop').onclick = () => {
  const it = selected(); if (!it) return;
  if (it.qty > 1) it.qty--; else state.inventory.splice(state.selectedItem, 1);
  state.selectedItem = Math.min(state.selectedItem, state.inventory.length - 1);
  state.potions = (state.inventory.find((x) => x.id === 'potion') || {}).qty || 0;
  msg('آیتم حذف شد'); window.saveState && window.saveState(); updateAll(); renderInventory();
};

function updateAll() {
  if (window.updateHUD) window.updateHUD();
}

// ---------------------------------------------------------------------------
// Menu tabs
// ---------------------------------------------------------------------------
const tabPanels = ['tab-skills', 'tab-quests', 'tab-map', 'tab-settings'];
document.querySelectorAll('.nav-btn').forEach((btn) => {
  btn.onclick = () => {
    document.querySelectorAll('.nav-btn').forEach((b) => b.classList.remove('active'));
    btn.classList.add('active');
    const tab = btn.dataset.tab;
    const main = tab === 'character' || tab === 'equipment';
    $('.menu-body').classList.toggle('hidden', !main);
    for (const p of tabPanels) $('#' + p).classList.toggle('hidden', 'tab-' + tab !== p);
    if (tab === 'equipment') {
      document.querySelector('.tab[data-sub="equipment"]').click();
    }
  };
});
document.querySelectorAll('.tab').forEach((t) => {
  t.onclick = () => {
    document.querySelectorAll('.tab').forEach((x) => x.classList.remove('active'));
    t.classList.add('active');
    for (const s of ['equipment', 'appearance', 'stats'])
      $('#sub-' + s).classList.toggle('hidden', s !== t.dataset.sub);
  };
});
document.querySelectorAll('.app-btn').forEach((b) => {
  b.onclick = () => {
    document.querySelectorAll('.app-btn').forEach((x) => x.classList.remove('active'));
    b.classList.add('active'); state.skin = b.dataset.skin;
    window.applySkin && window.applySkin();
    window.saveState && window.saveState();
    msg('آرایش ظاهری تغییر یافت');
  };
});
$('#btn-details').onclick = () => {
  document.querySelector('.tab[data-sub="stats"]').click();
  msg('جزئیات کامل آمار نمایش داده شد');
};
$('#btn-play').onclick = () => window.toggleMenu(false);
$('#btn-reset-save').onclick = () => {
  localStorage.removeItem('shadow_knight_save_v1');
  location.reload();
};
$('#set-sound').checked = state.sound;
$('#set-sound').onchange = (e) => { state.sound = e.target.checked; window.saveState && window.saveState(); };
$('#set-autocam').checked = state.autocam;
$('#set-autocam').onchange = (e) => { state.autocam = e.target.checked; };
$('#set-quality').onchange = (e) => {
  const high = e.target.value === 'بالا';
  state.quality = high ? 'high' : 'medium';
  window.setQuality && window.setQuality(high);
  window.saveState && window.saveState();
  msg('کیفیت گرافیک به‌روزرسانی شد');
};
if (state.quality === 'medium') $('#set-quality').value = 'متوسط';
