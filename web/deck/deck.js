// 3D 唱盤版面：封面變成一台即時畫的黑膠唱盤 (three.js)，而且它就是播放器本身：
//  · 唱臂的位置 = 歌曲進度 (從最外圈慢慢走到內圈)；從別的地方跳轉時唱臂會抬起、移過去、再放下
//  · 點唱片 = 播放 / 暫停；拖唱臂到某一圈 = 跳到那裡 (暫停中放上去就開始播)；拖回架上 = 暫停
//  · 換歌 = 唱臂收回、舊唱片拿走、印著新封面的唱片放上來、唱針落下
//  · 打光帶一點主題色，唱片表面淡淡映著目前這句歌詞
// 模型是 Blender 做的寫實唱盤 (木頭材質已烘焙)，金屬 / 黑膠的質感在這裡用名稱對應重新設定。
// 只在選了「3D 唱盤」版面時載入；沒在動就不畫 (省顯示卡)，視窗被蓋住 / 最小化時瀏覽器也會停。
import * as THREE from 'three';
import { GLTFLoader } from '/vendor/three/GLTFLoader.js';
import { RGBELoader } from '/vendor/three/RGBELoader.js';

window.deckLoaded = true;
const RPM = 100 / 3;
const PARK = THREE.MathUtils.degToRad(22.5); // 唱臂收在架上時，相對 Blender 擺放角度往外擺多少 (正上方看剛好落在架子的托槽上)
const LIFT = 0.016;                           // 唱臂抬起 (弧度，唱針離開唱片約 4 mm)
const LABEL_R = 0.0498, REC_R = 0.1515;
const R_OUT = 0.1445, R_IN = 0.062;           // 有溝紋的範圍：歌從外圈 R_OUT 播到內圈 R_IN
const UP = new THREE.Vector3(0, 1, 0), Z = new THREE.Vector3(0, 0, 1);
const host = () => window.deckHost;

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

const CAM_TARGET = new THREE.Vector3(0.012, 0.072, -0.004), CAM_BASE = new THREE.Vector3(0.62, 0.43, 0.68);

async function build(wrap) {
  const canvas = document.createElement('canvas');
  canvas.id = 'deck-canvas';
  wrap.appendChild(canvas);
  const tip = document.createElement('div');
  tip.id = 'deck-tip';
  wrap.appendChild(tip);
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
  const hemi = new THREE.HemisphereLight(0xf4f6ff, 0x3a332c, 0.5);   // 柔和的補光 (會帶一點主題色)
  scene.add(hemi);
  const rim = new THREE.DirectionalLight(0xffffff, 1.3);             // 後方的輪廓光 = 主題色
  rim.position.set(0.55, 0.4, -0.95).multiplyScalar(2);
  scene.add(rim);

  const sun = new THREE.DirectionalLight(0xfff4e6, 2.6);
  sun.position.set(-0.75, 0.62, -0.45).multiplyScalar(2);
  sun.castShadow = true;
  Object.assign(sun.shadow.camera, { left: -0.45, right: 0.45, top: 0.45, bottom: -0.45, near: 0.5, far: 4 });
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
  model.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(model);
  // 地上的影子：離唱盤越遠越淡，畫布邊緣不會出現切齊的影子邊
  const shadowMat = new THREE.ShadowMaterial({ opacity: 0.24 });
  shadowMat.onBeforeCompile = sh => {
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec2 vGround;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvGround = position.xy;');
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec2 vGround;')
      .replace('#include <fog_fragment>', '#include <fog_fragment>\ngl_FragColor.a *= 1.0 - smoothstep(0.2, 0.36, length(vGround * vec2(0.9, 1.15)));');
  };
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(3, 3), shadowMat);
  ground.rotation.x = -Math.PI / 2; ground.position.y = box.min.y; ground.receiveShadow = true;
  scene.add(ground);

  const record = nodes['Record'];
  const spin = ['Platter', 'Slipmat', 'Record', 'Spindle'].map(n => nodes[n]).filter(Boolean)
    .map(o => ({ o, q0: o.quaternion.clone() }));
  const pivot = nodes['Tonearm Pivot'], swing = nodes['Arm Swing'], diamond = nodes['Diamond'];
  const pivotQ0 = pivot.quaternion.clone(), swingQ0 = swing.quaternion.clone();
  const recC = new THREE.Vector3(); record.getWorldPosition(recC);
  const recTop = new THREE.Box3().setFromObject(record).max.y;
  const recPos0 = record.position.clone(), recWorld0 = recC.clone();

  // 唱臂角度 ↔ 唱針離唱片中心多遠：從架上往內掃一遍建表 (只取一路變小的那段)
  const setPivot = a => { pivot.quaternion.copy(pivotQ0).premultiply(new THREE.Quaternion().setFromAxisAngle(UP, a)); pivot.updateMatrixWorld(true); };
  const table = [], p = new THREE.Vector3();
  for (let a = PARK; a > -0.8; a -= 0.004) {
    setPivot(a); diamond.getWorldPosition(p);
    const r = Math.hypot(p.x - recC.x, p.z - recC.z);
    if (table.length && r >= table[table.length - 1][1]) break;
    table.push([a, r]);
  }
  const pivotW = new THREE.Vector3(); pivot.getWorldPosition(pivotW);
  setPivot(PARK);
  const armY = (() => { diamond.getWorldPosition(p); return p.y + 0.012; })();

  // 唱片標籤 = 封面
  const label = new THREE.Mesh(new THREE.CircleGeometry(LABEL_R, 72),
    new THREE.MeshPhysicalMaterial({ color: 0xffffff, roughness: 0.55, clearcoat: 0.15 }));
  label.rotation.x = -Math.PI / 2;
  label.position.y = 0.00125;
  label.receiveShadow = true;
  record.add(label);
  // 唱片 (含標籤) 用自己的一份材質，換歌淡出時不會連帶別的零件一起變透明
  const recMats = [];
  record.traverse(n => { if (n.isMesh) { n.material = n.material.clone(); recMats.push(n.material); } });

  // 唱片表面映著的歌詞 (不跟著唱片轉：倒影是固定的)
  const lyrCanvas = document.createElement('canvas'); lyrCanvas.width = lyrCanvas.height = 1024;
  const lyrTex = new THREE.CanvasTexture(lyrCanvas); lyrTex.colorSpace = THREE.SRGBColorSpace; lyrTex.anisotropy = 8;
  const lyric = new THREE.Mesh(new THREE.PlaneGeometry(2 * REC_R, 2 * REC_R),
    new THREE.MeshBasicMaterial({ map: lyrTex, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false }));
  lyric.rotation.x = -Math.PI / 2;
  lyric.position.set(recC.x, recTop + 0.0006, recC.z);
  lyric.renderOrder = 2;
  scene.add(lyric);

  return { wrap, canvas, tip, renderer, scene, camera, spin, pivot, swing, pivotQ0, swingQ0, label, box, hemi, rim, diamond,
           record, recPos0, recWorld0, recMats, recO: 1, recC, recTop, table, pivotW, armY, lyric, lyrCanvas, lyrTex,
           ang: 0, vel: 0, armA: PARK, lift: 1, t: performance.now(), raf: 0, active: true, playing: false,
           drag: null, press: null, swap: null, songKey: '', accent: '',
           lyr: { cur: '', next: null, o: 0 },
           look: { x: 0, y: 0, tx: 0, ty: 0 }, artKey: '' };
}

// ── 唱臂角度和歌曲進度 ──
function angForR(s, r) {
  const T = s.table;
  if (r >= T[0][1]) return T[0][0];
  for (let i = 1; i < T.length; i++) if (T[i][1] <= r) {
    const [a0, r0] = T[i - 1], [a1, r1] = T[i];
    return a0 + (a1 - a0) * (r0 - r) / (r0 - r1);
  }
  return T[T.length - 1][0];
}
const rForProgress = k => R_OUT - Math.min(1, Math.max(0, k)) * (R_OUT - R_IN);
function progress() {
  const h = host(); if (!h) return 0;
  const d = h.dur(); return d > 0 ? h.pos() / d : 0;
}

// ── 封面 → 唱片標籤 ──
function setArt(s, force) {
  if (s.swap && s.swap.phase === 'out' && !force) return;   // 換歌中：舊唱片拿走後才換標籤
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

// ── 主題色：補光和輪廓光帶一點，歌詞倒影用它 ──
function readAccent() {
  const probe = document.createElement('i');
  probe.style.cssText = 'position:absolute;visibility:hidden;color:var(--accent)';
  document.body.appendChild(probe);
  const c = getComputedStyle(probe).color; probe.remove();
  return c;
}
function applyAccent(s) {
  const css = readAccent();
  if (css === s.accent) return;
  s.accent = css;
  const m = css.match(/[\d.]+/g); if (!m) return;
  const a = new THREE.Color().setRGB(m[0] / 255, m[1] / 255, m[2] / 255, THREE.SRGBColorSpace);
  s.accentColor = a;
  s.hemi.color.set(0xf4f6ff).lerp(a, 0.3);
  s.rim.color.copy(a);
  drawLyric(s, s.lyr.cur);
  kick();
}

// ── 歌詞倒影：沿著唱片靠鏡頭那側的弧線排，字頭朝唱片中心 ──
function drawLyric(s, text) {
  const N = s.lyrCanvas.width, g = s.lyrCanvas.getContext('2d'), pxm = N / (2 * REC_R);
  g.clearRect(0, 0, N, N);
  s.lyrTex.needsUpdate = true;
  if (!text) return;
  const font = getComputedStyle(document.body).fontFamily || 'sans-serif';
  const r = 0.121 * pxm;
  let size = 0.0112 * pxm;
  g.font = `600 ${size}px ${font}`;
  let w = g.measureText(text).width;
  const maxW = r * 1.9;                                    // 最多排大約 110 度
  if (w > maxW) { size *= maxW / w; g.font = `600 ${size}px ${font}`; w = g.measureText(text).width; }
  // 排在靠鏡頭那側、偏左 (唱頭都在右前方走，不會壓到字)
  const cam = CAM_BASE, phi = Math.atan2(cam.z - s.recC.z, cam.x - s.recC.x) + THREE.MathUtils.degToRad(36);
  const col = s.accentColor ? '#' + s.accentColor.getHexString() : '#b9a6ff';
  g.fillStyle = col; g.shadowColor = col; g.shadowBlur = size * 0.5;
  g.textBaseline = 'alphabetic';
  let a = phi + w / r / 2;
  for (const ch of text) {
    const cw = g.measureText(ch).width, am = a - cw / r / 2;
    g.save();
    g.translate(N / 2 + Math.cos(am) * r, N / 2 + Math.sin(am) * r);
    g.rotate(am - Math.PI / 2);
    g.fillText(ch, -cw / 2, 0);
    g.restore();
    a -= cw / r;
  }
}

// ── 換歌：唱臂收回 → 舊唱片拿走 → 新唱片放上來 → 唱針落下 ──
// 唱片拿起來往左後方移一小段、同時淡出 (不飛出畫面：畫布邊緣會把它切掉)
const AWAY = new THREE.Vector3(-0.8, 0, -0.6).normalize();
const smooth = k => k * k * (3 - 2 * k);
function recordOffset(k) {
  // k = 0 在盤上，1 = 拿走了
  const up = smooth(Math.min(1, k * 2.5)) * 0.03, slide = smooth(Math.max(0, (k - 0.2) / 0.8));
  return AWAY.clone().multiplyScalar(0.11 * slide).setY(up);
}
function recordFade(s, k) {
  // 拿起來之後慢慢淡掉；放回來時從淡到實
  const o = 1 - smooth(Math.max(0, (k - 0.3) / 0.7));
  if (o === s.recO) return;
  s.recO = o;
  for (const m of s.recMats) {
    const tr = o < 1;
    if (m.transparent !== tr) { m.transparent = tr; m.needsUpdate = true; }
    m.opacity = o;
  }
  s.record.traverse(n => { if (n.isMesh) n.castShadow = o > 0.6; });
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

  // 換歌的唱片動畫
  let recK = 0;
  const sw = s.swap;
  if (sw) {
    const clear = s.armA >= PARK - 0.01 && s.lift === 1;   // 唱臂已經收回架上，才拿唱片
    if (sw.phase === 'wait' && (clear || calm)) sw.phase = 'out';
    if (sw.phase === 'out') {
      sw.k = calm ? 1 : Math.min(1, sw.k + dt / 0.75);
      if (sw.k === 1) { sw.hold += dt; const img = document.getElementById('cover');
        if (img.src !== s.artKey || sw.hold > 0.6 || calm) { setArt(s, true); sw.phase = 'in'; } }
    } else if (sw.phase === 'in') {
      sw.k = calm ? 0 : Math.max(0, sw.k - dt / 0.8);
      if (sw.k === 0) s.swap = null;
    }
    recK = sw.phase === 'wait' ? 0 : sw.k;
  }
  const off = recordOffset(recK);
  s.record.position.copy(s.record.parent.worldToLocal(s.recWorld0.clone().add(off)));
  recordFade(s, recK);

  // 唱臂：播放中跟著進度；暫停 / 換歌時收回架上；拖曳時跟著滑鼠
  const tgtPlay = angForR(s, rForProgress(progress()));
  let tgtA, wantDown;
  if (s.drag) { tgtA = s.drag.a; wantDown = false; }
  else if (s.swap) { tgtA = PARK; wantDown = false; }
  else if (s.playing) { tgtA = tgtPlay; wantDown = true; }
  else { tgtA = PARK; wantDown = false; }
  const far = Math.abs(tgtA - s.armA) > 0.006;
  const liftT = wantDown && !far ? 0 : 1;
  const stepTo = (cur, tgt, sec) => calm ? tgt : (tgt > cur ? Math.min(tgt, cur + dt / sec) : Math.max(tgt, cur - dt / sec));
  s.lift = stepTo(s.lift, liftT, liftT ? 0.28 : 0.4);
  if (s.drag) s.armA += (tgtA - s.armA) * (calm ? 1 : 1 - Math.exp(-dt / 0.05));
  else if (!far || s.lift === 1) {
    // 要移很遠就先抬起來再移 (等抬好了才動)；跟著進度的小移動直接走
    const d = tgtA - s.armA, v = Math.min(0.9, Math.abs(d) * 5 + 0.05) * dt;
    s.armA = calm || Math.abs(d) <= v ? tgtA : s.armA + Math.sign(d) * v;
  }
  const ease = k => k * k * (3 - 2 * k);
  s.pivot.quaternion.copy(s.pivotQ0).premultiply(new THREE.Quaternion().setFromAxisAngle(UP, s.armA));
  s.swing.quaternion.copy(s.swingQ0).multiply(new THREE.Quaternion().setFromAxisAngle(Z, LIFT * ease(s.lift)));

  // 歌詞倒影：換句時淡出再淡入；換歌時跟著唱片一起拿走
  const L = s.lyr;
  if (L.next !== null) { L.o = calm ? 0 : Math.max(0, L.o - dt / 0.22); if (L.o === 0) { drawLyric(s, L.next); L.cur = L.next; L.next = null; } }
  else if (L.cur && L.o < 1) L.o = calm ? 1 : Math.min(1, L.o + dt / 0.45);
  s.lyric.material.opacity = 0.5 * L.o * (1 - Math.min(1, recK * 3));
  s.lyric.position.set(s.recC.x + off.x, s.recTop + 0.0006 + off.y, s.recC.z + off.z);

  // 鏡頭：滑鼠在上面時稍微轉一點角度
  const lk = s.look;
  lk.x += (lk.tx - lk.x) * (1 - Math.exp(-dt / 0.25)); lk.y += (lk.ty - lk.y) * (1 - Math.exp(-dt / 0.25));
  placeCamera(s);
  s.renderer.render(s.scene, s.camera);

  const moving = s.vel !== 0 || s.armA !== tgtA || s.lift !== liftT || s.swap || s.drag || L.next !== null || (L.cur && L.o < 1)
    || Math.abs(lk.x - lk.tx) > 1e-3 || Math.abs(lk.y - lk.ty) > 1e-3;
  if (moving) s.raf = requestAnimationFrame(frame);
}

function placeCamera(s) {
  const base = CAM_BASE.clone().sub(CAM_TARGET);
  const r = base.length() * 0.97;
  const az = Math.atan2(base.x, base.z) + s.look.x * 0.22, el = Math.asin(base.y / base.length()) + s.look.y * 0.1;
  s.camera.position.set(CAM_TARGET.x + r * Math.cos(el) * Math.sin(az), CAM_TARGET.y + r * Math.sin(el), CAM_TARGET.z + r * Math.cos(el) * Math.cos(az));
  s.camera.lookAt(CAM_TARGET);
}

function kick() { if (S && S.active && !S.raf) { S.t = performance.now(); S.raf = requestAnimationFrame(frame); } }

function resize() {
  const s = S; if (!s) return;
  const w = s.canvas.clientWidth, h = s.canvas.clientHeight, wh = s.wrap.clientHeight, ww = s.wrap.clientWidth;
  if (!w || !h || !wh) return;
  s.renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
  s.renderer.setSize(w, h, false);
  s.camera.aspect = w / h;
  // 唱盤在原本那格裡的大小不變：畫布比格子大多少，視角就放大多少
  const base = THREE.MathUtils.degToRad(ww / wh < 1.2 ? 33 : 28.6);
  s.camera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(Math.tan(base / 2) * h / wh));
  s.camera.updateProjectionMatrix();
  kick();
}

// ── 滑鼠：點唱片 = 播放 / 暫停，拖唱臂 = 跳轉 ──
const ray = new THREE.Raycaster(), ndc = new THREE.Vector2(), hitP = new THREE.Vector3();
function pointAt(s, e, y) {
  placeCamera(s); s.camera.updateMatrixWorld();
  const r = s.canvas.getBoundingClientRect();
  ndc.set((e.clientX - r.left) / r.width * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  ray.setFromCamera(ndc, s.camera);
  return ray.ray.intersectPlane(new THREE.Plane(UP, -y), hitP) ? hitP.clone() : null;
}
function overArm(s, e) {
  const q = pointAt(s, e, s.armY); if (!q) return false;
  const d = new THREE.Vector3(), tipW = new THREE.Vector3();
  s.diamond.getWorldPosition(tipW);
  // 點到唱臂 (轉軸 → 唱頭那一段) 附近 1.4 cm 內就算抓到
  const ax = tipW.x - s.pivotW.x, az = tipW.z - s.pivotW.z, L2 = ax * ax + az * az;
  const t = Math.max(0, Math.min(1, ((q.x - s.pivotW.x) * ax + (q.z - s.pivotW.z) * az) / L2));
  d.set(s.pivotW.x + ax * t - q.x, 0, s.pivotW.z + az * t - q.z);
  return t > 0.12 && d.length() < 0.014;
}
function overRecord(s, e) {
  const q = pointAt(s, e, s.recTop); if (!q) return false;
  return Math.hypot(q.x - s.recC.x, q.z - s.recC.z) < REC_R;
}
function dragTarget(s, e) {
  // 滑鼠在唱片上 → 對應那一圈；拉到唱片外 → 慢慢回到架上
  const q = pointAt(s, e, s.recTop); if (!q) return { a: s.armA, k: null };
  const r = Math.hypot(q.x - s.recC.x, q.z - s.recC.z);
  if (r <= R_OUT + 0.006) { const rr = Math.max(R_IN, Math.min(R_OUT, r)); return { a: angForR(s, rr), k: (R_OUT - rr) / (R_OUT - R_IN) }; }
  const a0 = angForR(s, R_OUT), u = Math.min(1, (r - R_OUT) / 0.06);
  return { a: a0 + (PARK - a0) * u, k: null };
}
function showTip(s, e, text) {
  const r = s.wrap.getBoundingClientRect();
  s.tip.textContent = text;
  s.tip.style.left = `${e.clientX - r.left}px`; s.tip.style.top = `${e.clientY - r.top}px`;
  s.tip.classList.toggle('show', !!text);
}

function wire(s) {
  // 畫布比格子大 (讓影子散開)，不吃滑鼠，免得擋到下面的歌名；操作都聽原本那格
  const c = s.wrap;
  c.addEventListener('pointerdown', e => {
    if (!s.active || e.button !== 0 || s.swap) return;
    if (overArm(s, e)) {
      s.drag = { a: s.armA, k: null };
      c.setPointerCapture(e.pointerId); c.style.cursor = 'grabbing'; e.preventDefault(); kick();
    } else if (overRecord(s, e)) s.press = { x: e.clientX, y: e.clientY };
  });
  c.addEventListener('pointermove', e => {
    if (!s.active) return;
    if (s.drag) {
      Object.assign(s.drag, dragTarget(s, e));
      const h = host(), d = h?.dur() || 0;
      showTip(s, e, s.drag.k === null ? '放回架上' : d ? `${h.fmt(s.drag.k * d)} / ${h.fmt(d)}` : '');
      kick(); return;
    }
    const arm = !s.swap && overArm(s, e), rec = !arm && !s.swap && overRecord(s, e);
    c.style.cursor = arm ? 'grab' : rec ? 'pointer' : '';
    const t = arm ? '拖曳唱臂：跳到歌曲的其他位置 (拖回架上 = 暫停)' : rec ? (s.playing ? '點一下暫停' : '點一下播放') : '';
    if (t) c.title = t; else c.removeAttribute('title');
  });
  const end = e => {
    if (!s.active) { s.press = null; return; }
    if (s.drag) {
      const h = host(), k = s.drag.k, d = h?.dur() || 0;
      s.drag = null; c.style.cursor = ''; showTip(s, e, '');
      if (h && k !== null && d) { h.seek(k * d); if (!h.playing()) h.toggle(); }   // 唱針放上唱片 = 從那裡開始播
      else if (h && k === null && h.playing()) h.toggle();                          // 放回架上 = 暫停
      syncPlaying(s); kick();
    } else if (s.press && e.type === 'pointerup' && Math.hypot(e.clientX - s.press.x, e.clientY - s.press.y) < 6 && overRecord(s, e)) {
      host()?.toggle(); syncPlaying(s);
    }
    s.press = null;
  };
  c.addEventListener('pointerup', end);
  c.addEventListener('pointercancel', end);
  s.wrap.addEventListener('pointermove', e => {
    if (s.drag || !s.active) return;
    const r = s.wrap.getBoundingClientRect();
    s.look.tx = ((e.clientX - r.left) / r.width - 0.5) * 2; s.look.ty = ((e.clientY - r.top) / r.height - 0.5) * 2; kick();
  });
  s.wrap.addEventListener('pointerleave', () => { if (!s.drag) { s.look.tx = s.look.ty = 0; kick(); } });
}

function syncPlaying(s) {
  const h = host();
  const p = h ? h.playing() : !s.wrap.classList.contains('paused');
  if (p !== s.playing) { s.playing = p; kick(); }
}

// 每 0.2 秒看一次：播放狀態、換歌、換句、主題色
let pollN = 0;
function poll() {
  const s = S; if (!s || !s.active) return;
  syncPlaying(s);
  const h = host();
  const key = h ? h.key() : '';
  if (key !== s.songKey) {
    const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (s.songKey && key && !calm) { s.swap = { phase: 'wait', k: 0, hold: 0 }; s.drag = null; }
    s.songKey = key; kick();
  }
  const line = h ? h.line() : '';
  const L = s.lyr;
  if (line !== (L.next ?? L.cur)) { L.next = line; kick(); }
  if (++pollN % 5 === 0) applyAccent(s);
  // 播放中唱臂一直跟著進度在走；暫停時不用畫
  if (s.playing) kick();
}

let loading = null, want = false, timer = 0;
export function start() {
  want = true;
  const wrap = document.getElementById('cover-wrap');
  clearInterval(timer); timer = setInterval(poll, 200);
  if (S) { S.active = true; wrap.classList.add('deck-on'); resize(); setArt(S); syncPlaying(S); applyAccent(S); kick(); return Promise.resolve(); }
  if (loading) return loading;
  loading = build(wrap).then(s => {
    S = s;
    syncPlaying(s);
    s.songKey = host()?.key() || '';
    s.armA = s.playing ? angForR(s, rForProgress(progress())) : PARK;
    s.lift = s.playing ? 0 : 1;
    new MutationObserver(() => syncPlaying(S)).observe(wrap, { attributes: true, attributeFilter: ['class'] });
    const img = document.getElementById('cover');
    img.addEventListener('load', () => setArt(S));
    new MutationObserver(() => setArt(S)).observe(img, { attributes: true, attributeFilter: ['src'] });
    new ResizeObserver(resize).observe(wrap);
    wire(s);
    document.addEventListener('visibilitychange', kick);
    S.active = want;
    if (want) wrap.classList.add('deck-on');
    resize(); setArt(S); applyAccent(S); kick();
  }).catch(e => {
    console.warn('[deck] 3D 唱盤載入失敗，改用一般封面', e);
    document.getElementById('deck-canvas')?.remove();
    document.getElementById('deck-tip')?.remove();
    clearInterval(timer);
    loading = null;
  });
  return loading;
}

export function stop() {
  want = false;
  clearInterval(timer);
  if (S) {
    S.active = false; S.drag = null; if (S.raf) cancelAnimationFrame(S.raf); S.raf = 0;
    S.wrap.style.cursor = ''; S.wrap.removeAttribute('title'); S.tip.classList.remove('show');
  }
  document.getElementById('cover-wrap')?.classList.remove('deck-on');
}
