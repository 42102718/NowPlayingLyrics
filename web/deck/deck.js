// 3D 唱盤版面：封面變成一台即時畫的黑膠唱盤 (three.js)。
// 模型是 Blender 做的寫實唱盤 (木頭材質已烘焙)，金屬 / 黑膠的質感在這裡用名稱對應重新設定。
// 這首歌的封面 = 唱片標籤，播放時 33⅓ 轉；暫停時唱片慢慢停、唱臂抬起擺回架上。
// 只在選了「3D 唱盤」版面時載入；沒在動就不畫 (省顯示卡)，視窗被蓋住 / 最小化時瀏覽器也會停。
import * as THREE from 'three';
import { GLTFLoader } from '/vendor/three/GLTFLoader.js';
import { RGBELoader } from '/vendor/three/RGBELoader.js';

window.deckLoaded = true;
const RPM = 100 / 3;
const PARK = THREE.MathUtils.degToRad(26);   // 唱臂收回架上要往外擺的角度
const LIFT = 0.016;                           // 唱臂抬起 (弧度，唱針離開唱片約 4 mm)
const LABEL_R = 0.0498, REC_R = 0.1515;
const UP = new THREE.Vector3(0, 1, 0);

let S = null;   // 場景狀態 (第一次 start 時建立)

function grooveTextures(N = 1024) {
  // 黑膠的溝紋 (法線) 和同心圓方向的異向反光 (anisotropy 方向)，用唱片的平面 UV
  const nrm = new Uint8Array(N * N * 4), ani = new Uint8Array(N * N * 4);
  const tracks = [0.066, 0.083, 0.099, 0.114, 0.13];  // 曲目之間的空白帶 (公尺)
  for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
    const x = (i + 0.5) / N - 0.5, y = (j + 0.5) / N - 0.5;
    const r = Math.hypot(x, y) * 2 * REC_R, k = (j * N + i) * 4;
    const ux = r > 0 ? x / Math.hypot(x, y) : 1, uy = r > 0 ? y / Math.hypot(x, y) : 0;
    let slope = 0, strength = 0;
    if (r > 0.0536 && r < 0.147) {
      strength = 255;
      slope = 0.18 * Math.sin(r * 2 * Math.PI / 0.0011);                 // 細溝紋
      for (const g of tracks) { const d = (r - g) / 0.0007; if (Math.abs(d) < 1.5) { slope += 0.5 * -d * Math.exp(-d * d); strength = 70; } }
    }
    nrm[k] = 128 + 127 * (-slope * ux); nrm[k + 1] = 128 + 127 * (-slope * uy); nrm[k + 2] = 255; nrm[k + 3] = 255;
    ani[k] = 128 + 127 * -uy; ani[k + 1] = 128 + 127 * ux; ani[k + 2] = strength; ani[k + 3] = 255;   // 切線方向 = 繞圓
  }
  const mk = (d) => { const t = new THREE.DataTexture(d, N, N); t.colorSpace = THREE.NoColorSpace; t.generateMipmaps = true;
    t.minFilter = THREE.LinearMipmapLinearFilter; t.magFilter = THREE.LinearFilter; t.anisotropy = 8; t.needsUpdate = true; return t; };
  return { normal: mk(nrm), aniso: mk(ani) };
}

function brushedTexture(N = 512) {
  // 面板的細拉絲 (只拿來調粗糙度)
  const d = new Uint8Array(N * N * 4);
  for (let j = 0; j < N; j++) {
    let v = Math.random();
    for (let i = 0; i < N; i++) {
      v = v * 0.985 + Math.random() * 0.015;
      const g = 150 + 70 * (v - 0.5) + 25 * (Math.random() - 0.5);
      const k = (j * N + i) * 4; d[k] = 255; d[k + 1] = g; d[k + 2] = 0; d[k + 3] = 255;
    }
  }
  const t = new THREE.DataTexture(d, N, N); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(3, 3);
  t.colorSpace = THREE.NoColorSpace; t.generateMipmaps = true; t.minFilter = THREE.LinearMipmapLinearFilter; t.needsUpdate = true;
  return t;
}

function materials() {
  const P = (o) => new THREE.MeshPhysicalMaterial(o);
  const g = grooveTextures();
  return {
    'TT Vinyl': P({ color: 0x060606, roughness: 0.3, metalness: 0, normalMap: g.normal, normalScale: new THREE.Vector2(0.6, 0.6),
                    anisotropy: 0.5, anisotropyMap: g.aniso, clearcoat: 0.25, clearcoatRoughness: 0.35, specularIntensity: 0.6 }),
    'TT Black Lacquer': P({ color: 0x161618, metalness: 0.25, roughness: 0.42, roughnessMap: brushedTexture(), clearcoat: 0.12, clearcoatRoughness: 0.3 }),
    'TT Brushed Aluminium': P({ color: 0xd4d5d9, metalness: 1, roughness: 0.28, anisotropy: 0.5 }),
    'TT Platter': P({ color: 0xcfd0d4, metalness: 1, roughness: 0.24, anisotropy: 0.5 }),
    'TT Chrome': P({ color: 0xf0f0f3, metalness: 1, roughness: 0.07 }),
    'TT Black Matte': P({ color: 0x121212, roughness: 0.7 }),
    'TT Rubber': P({ color: 0x0c0c0c, roughness: 0.88 }),
    'TT Gloss Black Plastic': P({ color: 0x0b0b0c, roughness: 0.14, clearcoat: 1, clearcoatRoughness: 0.08 }),
    'TT Cartridge Red': P({ color: 0xa8121a, roughness: 0.28, clearcoat: 0.6, clearcoatRoughness: 0.15 }),
    'TT Diamond': P({ color: 0xffffff, roughness: 0.02, metalness: 0, transmission: 0.6, ior: 2.4 }),
    'TT Gold Pin': P({ color: 0xd6a744, metalness: 1, roughness: 0.25 }),
    'TT Wire R': P({ color: 0xb8322a, roughness: 0.5 }), 'TT Wire W': P({ color: 0xdedede, roughness: 0.5 }),
    'TT Wire G': P({ color: 0x2f8a3c, roughness: 0.5 }), 'TT Wire B': P({ color: 0x2a58c8, roughness: 0.5 }),
    'TT Print White': P({ color: 0xe6e6e6, roughness: 0.6 }),
    'TT LED': P({ color: 0x330000, emissive: 0xff2a14, emissiveIntensity: 3 }),
    'TT Slipmat Felt': P({ color: 0x18181a, roughness: 0.95, sheen: 0.4, sheenRoughness: 0.8, sheenColor: 0x333333 }),
  };
}

function neutralize(tex, k, cap = 12, sat = 0.25) {
  // 環境光是很暖的室內 (平均偏橘，還有一盞很亮的暖色燈)：先壓掉燈的極亮點，再把白平衡往中性拉 k (1 = 完全中性)，
  // 不然金屬糊開的反射會被那盞燈染成整片黃銅色
  const d = tex.image.data, half = d instanceof Uint16Array;
  const get = half ? THREE.DataUtils.fromHalfFloat : (v) => v, put = half ? THREE.DataUtils.toHalfFloat : (v) => v;
  const px = new Float32Array(d.length), sum = [0, 0, 0];
  for (let i = 0; i < d.length; i += 4) {
    const r = get(d[i]), g = get(d[i + 1]), b = get(d[i + 2]), mx = Math.max(r, g, b), s = mx > cap ? cap / mx : 1;
    px[i] = r * s; px[i + 1] = g * s; px[i + 2] = b * s;
    sum[0] += px[i]; sum[1] += px[i + 1]; sum[2] += px[i + 2];
  }
  const m = (sum[0] + sum[1] + sum[2]) / 3;
  const gain = sum.map(s => Math.pow(m / Math.max(s, 1e-6), k));
  for (let i = 0; i < d.length; i += 4) {
    const r = px[i] * gain[0], g = px[i + 1] * gain[1], b = px[i + 2] * gain[2];
    const L = 0.2126 * r + 0.7152 * g + 0.0722 * b;   // 房間本身是咖啡色木頭牆：再把顏色淡掉，只留明暗
    d[i] = put(L + (r - L) * sat); d[i + 1] = put(L + (g - L) * sat); d[i + 2] = put(L + (b - L) * sat);
  }
  tex.needsUpdate = true;
}

function planarUV(geo) {
  // 唱片的 UV：從正上方投影 (給溝紋 / 異向反光用)
  const p = geo.attributes.position, uv = new Float32Array(p.count * 2);
  for (let i = 0; i < p.count; i++) { uv[2 * i] = p.getX(i) / (2 * REC_R) + 0.5; uv[2 * i + 1] = p.getZ(i) / (2 * REC_R) + 0.5; }
  geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
}

async function build(wrap) {
  const canvas = document.createElement('canvas');
  canvas.id = 'deck-canvas';
  wrap.appendChild(canvas);
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: 'low-power' });
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.AgXToneMapping;
  renderer.toneMappingExposure = 1.0;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(28.6, 4 / 3, 0.02, 10);

  const [gltf, env] = await Promise.all([
    new GLTFLoader().loadAsync('/deck/turntable.glb'),
    new RGBELoader().loadAsync('/deck/env.hdr'),
  ]);
  neutralize(env, 0.8);
  env.mapping = THREE.EquirectangularReflectionMapping;
  const pm = new THREE.PMREMGenerator(renderer);
  scene.environment = pm.fromEquirectangular(env).texture;
  scene.environmentIntensity = 0.6;
  scene.environmentRotation.y = THREE.MathUtils.degToRad(240);
  env.dispose(); pm.dispose();
  scene.add(new THREE.HemisphereLight(0xf4f6ff, 0x3a332c, 0.5));   // 柔和的白色補光 (像攝影棚的柔光箱)

  const sun = new THREE.DirectionalLight(0xfff4e6, 2.6);
  sun.position.set(-0.75, 0.62, -0.45).multiplyScalar(2);
  sun.castShadow = true;
  Object.assign(sun.shadow.camera, { left: -0.4, right: 0.4, top: 0.4, bottom: -0.4, near: 0.5, far: 4 });
  sun.shadow.mapSize.set(2048, 2048); sun.shadow.bias = -0.0004; sun.shadow.normalBias = 0.002; sun.shadow.radius = 3;
  scene.add(sun);

  const model = gltf.scene;
  const mats = materials();
  const nodes = {};
  model.traverse(o => {
    nodes[o.name.replace(/_/g, ' ')] = o;
    if (!o.isMesh) return;
    o.castShadow = o.receiveShadow = true;
    const name = (o.material.name || '').replace(/\.\d+$/, '');
    if (name === 'TT Vinyl') planarUV(o.geometry);
    if (mats[name]) o.material = mats[name];
    else if (name.startsWith('TT Walnut')) { o.material.envMapIntensity = 0.7; o.material.normalScale?.set(1, -1); }
  });
  scene.add(model);
  const box = new THREE.Box3().setFromObject(model);
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(3, 3), new THREE.ShadowMaterial({ opacity: 0.22 }));
  ground.rotation.x = -Math.PI / 2; ground.position.y = box.min.y; ground.receiveShadow = true;
  scene.add(ground);

  const spin = ['Platter', 'Slipmat', 'Record', 'Spindle'].map(n => nodes[n]).filter(Boolean)
    .map(o => ({ o, q0: o.quaternion.clone() }));
  const pivot = nodes['Tonearm Pivot'], swing = nodes['Arm Swing'];
  const pivotQ0 = pivot && pivot.quaternion.clone(), swingQ0 = swing && swing.quaternion.clone();

  // 唱片標籤 = 封面
  const label = new THREE.Mesh(new THREE.CircleGeometry(LABEL_R, 72),
    new THREE.MeshPhysicalMaterial({ color: 0xffffff, roughness: 0.55, clearcoat: 0.15 }));
  label.rotation.x = -Math.PI / 2;
  label.position.y = 0.00125;
  label.receiveShadow = true;
  nodes['Record']?.add(label);

  return { wrap, canvas, renderer, scene, camera, spin, pivot, swing, pivotQ0, swingQ0, label, box,
           ang: 0, vel: 0, arm: 1, lift: 1, t: performance.now(), raf: 0, active: true, playing: false,
           look: { x: 0, y: 0, tx: 0, ty: 0 }, artKey: '' };
}

function setArt(s) {
  const img = document.getElementById('cover');
  const key = img && img.complete && img.naturalWidth > 2 ? img.src : '';
  if (key === s.artKey) return;
  s.artKey = key;
  const m = s.label.material;
  if (m.map) { m.map.dispose(); m.map = null; }
  if (key) {
    const tex = new THREE.Texture(img);
    tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 4; tex.needsUpdate = true;
    m.map = tex; m.color.set(0xffffff);
  } else m.color.set(0x4b3a8c);
  m.needsUpdate = true;
  kick();
}

function frame(now) {
  const s = S;
  s.raf = 0;
  if (!s.active) return;
  const dt = Math.min(0.1, (now - s.t) / 1000); s.t = now;
  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
  // 轉速：慢慢轉起來 / 慢慢停 (順時針 = 繞 Y 負方向)
  const vt = s.playing ? -RPM / 60 * 2 * Math.PI : 0;
  s.vel = calm ? vt : s.vel + (vt - s.vel) * (1 - Math.exp(-dt / 0.45));
  if (Math.abs(s.vel - vt) < 1e-3) s.vel = vt;
  s.ang = (s.ang + s.vel * dt) % (2 * Math.PI);
  const qs = new THREE.Quaternion().setFromAxisAngle(UP, s.ang);
  for (const { o, q0 } of s.spin) o.quaternion.copy(q0).premultiply(qs);
  // 唱臂：暫停 → 先抬起再擺回架上；播放 → 先擺過來再放下
  const armT = s.playing ? 0 : 1, liftT = s.playing ? 0 : 1;
  const step = (cur, tgt, sec) => calm ? tgt : (tgt > cur ? Math.min(tgt, cur + dt / sec) : Math.max(tgt, cur - dt / sec));
  if (s.playing) { s.arm = step(s.arm, armT, 0.9); if (s.arm === 0) s.lift = step(s.lift, liftT, 0.35); }
  else { s.lift = step(s.lift, liftT, 0.3); if (s.lift === 1) s.arm = step(s.arm, armT, 0.9); }
  const ease = k => k * k * (3 - 2 * k);
  if (s.pivot) s.pivot.quaternion.copy(s.pivotQ0).premultiply(new THREE.Quaternion().setFromAxisAngle(UP, PARK * ease(s.arm)));
  if (s.swing) s.swing.quaternion.copy(s.swingQ0).multiply(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 0, 1), LIFT * ease(s.lift)));
  // 鏡頭：滑鼠在上面時稍微轉一點角度
  const L = s.look;
  L.x += (L.tx - L.x) * (1 - Math.exp(-dt / 0.25)); L.y += (L.ty - L.y) * (1 - Math.exp(-dt / 0.25));
  placeCamera(s);
  s.renderer.render(s.scene, s.camera);
  const moving = s.vel !== 0 || s.arm !== armT || s.lift !== liftT || Math.abs(L.x - L.tx) > 1e-3 || Math.abs(L.y - L.ty) > 1e-3;
  if (moving) s.raf = requestAnimationFrame(frame);
}

function placeCamera(s) {
  const target = new THREE.Vector3(0.012, 0.072, -0.004);
  const base = new THREE.Vector3(0.62, 0.43, 0.68).sub(target);
  const r = base.length() * 0.97;
  const az = Math.atan2(base.x, base.z) + s.look.x * 0.22, el = Math.asin(base.y / base.length()) + s.look.y * 0.1;
  s.camera.position.set(target.x + r * Math.cos(el) * Math.sin(az), target.y + r * Math.sin(el), target.z + r * Math.cos(el) * Math.cos(az));
  s.camera.lookAt(target);
}

function kick() { if (S && S.active && !S.raf) { S.t = performance.now(); S.raf = requestAnimationFrame(frame); } }

function resize() {
  const s = S; if (!s) return;
  const w = s.wrap.clientWidth, h = s.wrap.clientHeight;
  if (!w || !h) return;
  s.renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
  s.renderer.setSize(w, h, false);
  s.camera.aspect = w / h;
  s.camera.fov = w / h < 1.2 ? 33 : 28.6;
  s.camera.updateProjectionMatrix();
  kick();
}

let loading = null, want = false;
export function start() {
  want = true;
  const wrap = document.getElementById('cover-wrap');
  if (S) { S.active = true; wrap.classList.add('deck-on'); resize(); setArt(S); S.playing = !wrap.classList.contains('paused'); kick(); return Promise.resolve(); }
  if (loading) return loading;
  loading = build(wrap).then(s => {
    S = s;
    s.playing = !wrap.classList.contains('paused');
    s.arm = s.lift = s.playing ? 0 : 1;
    new MutationObserver(() => { const p = !wrap.classList.contains('paused'); if (p !== S.playing) { S.playing = p; kick(); } })
      .observe(wrap, { attributes: true, attributeFilter: ['class'] });
    const img = document.getElementById('cover');
    img.addEventListener('load', () => setArt(S));
    new MutationObserver(() => setArt(S)).observe(img, { attributes: true, attributeFilter: ['src'] });
    new ResizeObserver(resize).observe(wrap);
    wrap.addEventListener('pointermove', e => {
      const r = wrap.getBoundingClientRect();
      S.look.tx = ((e.clientX - r.left) / r.width - 0.5) * 2; S.look.ty = ((e.clientY - r.top) / r.height - 0.5) * 2; kick();
    });
    wrap.addEventListener('pointerleave', () => { S.look.tx = S.look.ty = 0; kick(); });
    document.addEventListener('visibilitychange', kick);
    S.active = want;
    if (want) wrap.classList.add('deck-on');
    resize(); setArt(S); kick();
  }).catch(e => {
    console.warn('[deck] 3D 唱盤載入失敗，改用一般封面', e);
    document.getElementById('deck-canvas')?.remove();
    loading = null;
  });
  return loading;
}

export function stop() {
  want = false;
  if (S) { S.active = false; if (S.raf) cancelAnimationFrame(S.raf); S.raf = 0; }
  document.getElementById('cover-wrap')?.classList.remove('deck-on');
}
