// 3D 唱盤版面：整個視窗就是一台即時畫的黑膠唱盤 (three.js)，它就是播放器本身：
//  · 防塵蓋打開立在後面，歌詞顯示在蓋子上 (目前這句最亮，換句時往上捲)
//  · 唱臂的位置 = 歌曲進度；點唱片 = 播放 / 暫停；拖唱臂到某一圈 = 跳到那裡；拖回架上 = 暫停
//  · 底座：START = 播放 / 暫停，旁邊兩顆 = 上一首 / 下一首，正面的旋鈕 = 音量、
//    一排按鈕 = 歌詞 / 舞台 / 點歌 / 電量 / 設定，玻璃後面的顯示窗 = 時間和進度
//  · 換歌 = 唱臂收回、舊唱片拿走、印著新封面的唱片放上來、唱針落下
//  · 拖曳空白處 = 360 度轉著看，滾輪 = 拉近拉遠，雙擊 = 回到正面
// 模型是 Blender 做的寫實唱盤 (木頭材質已烘焙)，金屬 / 黑膠的質感在這裡用名稱對應重新設定。
// 只在選了「3D 唱盤」版面時載入；沒在動就不畫 (省顯示卡)，視窗被蓋住 / 最小化時瀏覽器也會停。
import * as THREE from 'three';
import { GLTFLoader } from '/vendor/three/GLTFLoader.js';
import { RGBELoader } from '/vendor/three/RGBELoader.js';
import { mood, DAY, MODES, makeSpec, lampFromCover, route, WORKER_SRC } from '/deck/relight.js?v=3';

window.deckLoaded = true;
const RPM = 100 / 3;
let PARK = THREE.MathUtils.degToRad(26);   // 唱臂收在架上時，相對 Blender 擺放角度往外擺多少 (載入模型後照托槽的位置重算)
// 唱臂的漫反射照度 (球諧 9 項 × RGB，three.js 世界座標，已乘餘弦卷積：E(n) = Σ c_i·Y_i(n))：Blender 在唱臂位置拍的「只拍漫反射看得到的燈」全景算的
// (反射用的全景裡有幾盞只打反光的燈，拿它算漫反射 → 黑色唱頭被照成灰的；Blender 裡那幾盞燈根本不照亮東西)
const ARM_SH = { open: [36.3732, 34.4802, 32.5469, 13.2432, 12.6788, 12.053, 11.7223, 10.6415, 9.2924, -24.9375, -24.0286, -22.9358, -8.0002, -7.7137, -7.4117, 2.9831, 2.6888, 2.3253, -5.2582, -5.2521, -5.2648, -5.9713, -5.3435, -4.5534, 8.9636, 8.6026, 8.2318],
  closed: [36.1335, 34.149, 32.1666, 14.8748, 14.1683, 13.3906, 10.2628, 9.4334, 8.3269, -24.3777, -23.4486, -22.3848, -8.698, -8.3903, -8.0418, 2.9283, 2.6598, 2.3096, -4.9697, -5.03, -5.0987, -5.5232, -4.9572, -4.2414, 8.6319, 8.2916, 7.9498] };
const ARM_U = { dk: { value: 0 }, c: { value: 1 }, sh: { value: Array.from({ length: 9 }, () => new THREE.Vector3()) } };
const ARM_SH0 = { open: ARM_SH.open, closed: ARM_SH.closed };   // 原本 (白天) 的
const setArmSH = k => { const c = ARM_SH[k] || ARM_SH.open; ARM_U.sh.value.forEach((v, i) => v.set(c[i * 3], c[i * 3 + 1], c[i * 3 + 2])); };
setArmSH('open');   // ARM_U：three.js 直射燈的倍數、色調前的對比 (見唱臂材質那段；照 Blender 的物理設定 = 0、1)、漫反射照度
const LIFT = 0.016;                           // 唱臂抬起 (弧度，唱針離開唱片約 4 mm)
const LABEL_R = 0.0498, REC_R = 0.1515;
const R_OUT = 0.1445, R_IN = 0.062;           // 有溝紋的範圍：歌從外圈 R_OUT 播到內圈 R_IN
const LID_OPEN = THREE.MathUtils.degToRad(78); // 防塵蓋打開的角度
const UP = new THREE.Vector3(0, 1, 0), Z = new THREE.Vector3(0, 0, 1), X = new THREE.Vector3(1, 0, 0);
const ICON_FONT = '"Segoe Fluent Icons","Segoe MDL2 Assets"';
const host = () => window.deckHost;
const uiFont = () => getComputedStyle(document.body).fontFamily || 'sans-serif';

let S = null;
// 照片模式：即時畫零件的環境反射 / 主燈強度 (跟 Blender 的真實照片比對調出來的)
// 封套：照片裡是白紙的光影，乘上封面編碼後的顏色 / SLEEVE_ALB (跟 Blender 直接拍封面比對過，AgX 色調下這樣最接近)
const ROOM_ENV = 0.6, ROOM_SUN = 1.0, SLEEVE_ALB = 1.0;
// Blender 的顯示轉換 (AgX + 「Medium High Contrast」) 整條匯出成 33³ 的 3D LUT (agx_lut.json，由 Blender 自己算)：
// 即時畫的唱臂用這條，色調就跟照片一模一樣 (three.js 內建的 AgX 只是近似，而且沒有 Medium High Contrast)
const AGX = { lut: { value: null }, on: { value: 0 } };
const AGX_GLSL = `uniform highp sampler3D agxLut; uniform float agxOn;
  vec3 agxBlender(vec3 c){ vec3 u = clamp((log2(max(c, vec3(1e-10))) + 12.47393) / 25.0, 0.0, 1.0); return texture(agxLut, u * (32.0 / 33.0) + 0.5 / 33.0).rgb; }
  vec3 agxDec(vec3 c){ return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c)); }`;
function loadAgx() {
  fetch('/deck/agx_lut.json').then(r => r.ok ? r.json() : null).then(d => { if (!d) return;
    const b = Uint8Array.from(atob(d.rgb), c => c.charCodeAt(0)), N = d.n, a = new Uint8Array(N * N * N * 4);
    for (let i = 0; i < N * N * N; i++) { a[i * 4] = b[i * 3]; a[i * 4 + 1] = b[i * 3 + 1]; a[i * 4 + 2] = b[i * 3 + 2]; a[i * 4 + 3] = 255; }
    const t = new THREE.Data3DTexture(a, N, N, N); t.format = THREE.RGBAFormat; t.type = THREE.UnsignedByteType;
    t.minFilter = t.magFilter = THREE.LinearFilter; t.wrapS = t.wrapT = t.wrapR = THREE.ClampToEdgeWrapping; t.unpackAlignment = 1; t.needsUpdate = true;
    AGX.lut.value = t; AGX.on.value = 1; ARM_U.c.value = 1; if (S) { S.full = true; kick(); } }).catch(() => {});
}
let sleeveU = null, sleeveFront = null, nextU = null, nextSl = null;
const DEPTH = new THREE.MeshBasicMaterial({ colorWrite: false });
let STATIC = DEPTH, NRMAT = null;
// 唱片上會跟著轉的東西：灰塵、棉絮、很淡的細刮痕 (照片不會轉，拍進照片裡就會浮在原地)。
// R = 灰塵 (哪個方向都看得到一點)，G = 刮痕 (有反光的地方才亮)。亮多少照那個點的照片亮度算 → 早上、晚上、檯燈換顏色都自動對得上
let dustCv = null;
function dustTex(seed = 11) {
  const N = 2048, cv = dustCv ||= document.createElement('canvas'); cv.width = cv.height = N;
  const g = cv.getContext('2d'), px = N / (2 * REC_R), C = N / 2, rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647, A = Math.PI * 2;
  g.fillStyle = '#000'; g.fillRect(0, 0, N, N); g.globalCompositeOperation = 'lighter'; g.lineCap = 'round';
  const rr = () => Math.sqrt(LABEL_R ** 2 + rnd() * (REC_R ** 2 - LABEL_R ** 2)) * 0.985;
  // 刮痕：收進封套、手擦過留下的，大多順著溝槽、微微斜一點
  for (let i = 0; i < 150; i++) { const r0 = rr(), a0 = rnd() * A, len = (0.004 + rnd() ** 2 * 0.035) / r0, sl = (rnd() - 0.5) * (rnd() < 0.2 ? 0.02 : 0.005), n = 14, pk = 0.12 + rnd() ** 3 * 0.6;
    for (let j = 0; j < n; j++) { const f = j / n, q = (j + 1) / n, P = t => { const R = Math.min(REC_R * 0.99, Math.max(LABEL_R, r0 + sl * t)) * px, b = a0 + len * t; return [C + R * Math.cos(b), C + R * Math.sin(b)]; };
      g.strokeStyle = `rgba(0,${Math.round(255 * pk * Math.sin(Math.PI * (f + q) / 2))},0,1)`; g.lineWidth = 0.9 + rnd() * 0.5; g.beginPath(); g.moveTo(...P(f)); g.lineTo(...P(q)); g.stroke(); } }
  // 灰塵：很小很多，幾顆大一點
  for (let i = 0; i < 420; i++) { const R = rr() * px, a = rnd() * A, s = 0.55 + rnd() ** 5 * 1.7, v = Math.round(255 * (0.2 + 0.7 * rnd() ** 2)); g.fillStyle = `rgb(${v},0,0)`; g.beginPath(); g.ellipse(C + R * Math.cos(a), C + R * Math.sin(a), s, s * (0.6 + 0.4 * rnd()), rnd() * 3, 0, A); g.fill(); }
  // 棉絮
  for (let i = 0; i < 7; i++) { const R = rr() * px, a = rnd() * A, x = C + R * Math.cos(a), y = C + R * Math.sin(a), l = (0.0012 + rnd() * 0.003) * px, b = rnd() * A, k = (rnd() - 0.5) * l;
    g.strokeStyle = `rgba(${120 + rnd() * 90 | 0},0,0,1)`; g.lineWidth = 0.9; g.beginPath(); g.moveTo(x, y); g.quadraticCurveTo(x + Math.cos(b) * l / 2 - Math.sin(b) * k, y + Math.sin(b) * l / 2 + Math.cos(b) * k, x + Math.cos(b) * l, y + Math.sin(b) * l); g.stroke(); }
  const t = new THREE.CanvasTexture(cv); t.colorSpace = THREE.NoColorSpace; t.flipY = false; t.anisotropy = 8; t.format = THREE.RGFormat; t.internalFormat = 'RG8'; t.generateMipmaps = true; t.minFilter = THREE.LinearMipmapLinearFilter; return t;
}
const DUST_GLSL = `uniform sampler2D dT; uniform float dK; uniform vec4 dR, dO;
  // c = 現在的顏色，b = 唱片自己的亮度；轉得快時順著圓周糊開 (真的相機、眼睛都會)
  vec3 dust(vec3 c, vec3 b, vec3 p){ vec2 d = p.xz - dO.xz; float l = length(d);
    if (dK <= 0.0 || abs(p.y - dO.y) > 0.0035 || l > dO.w * 0.985 || l < ${LABEL_R} + 0.0012) return c;
    vec2 m = vec2(0.0), q = vec2(d.x * dR.x - d.y * dR.y, d.x * dR.y + d.y * dR.x);
    vec2 gx = dFdx(q) / (2.0 * dO.w), gy = dFdy(q) / (2.0 * dO.w);
    for (int i = 0; i < 8; i++) { float a = (float(i) - 3.5) / 8.0 * dR.z; vec2 t = q + vec2(-q.y, q.x) * a; m += textureGrad(dT, t / (2.0 * dO.w) + 0.5, gx, gy).rg; }
    m *= 0.125 * dK; float th = atan(q.y, q.x);
    c *= 1.0 + dR.w * (0.6 * sin(th + 1.0) + 0.4 * sin(2.0 * th + l * 60.0));   // 唱片不是完全平的：轉的時候反光跟著微微起伏
    return c + b * (5.0 * m.g + 6.0 * m.r) + 0.012 * m.r * min(1.0, dot(b, vec3(40.0))); }`;
const NOTHING = new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: false });   // 不畫的物件 (子物件照常畫)   // 只寫深度：照片裡已經有的零件，用來擋住後面即時畫的東西   // 場景狀態 (第一次 start 時建立)

async function grooveTextures(N = 1024) {
  // 黑膠的溝紋 (法線) 和同心圓方向的異向反光 (anisotropy 方向)，用唱片的平面 UV
  const nrm = new Uint8Array(N * N * 4), ani = new Uint8Array(N * N * 4);
  const tracks = [0.066, 0.083, 0.099, 0.114, 0.13];  // 曲目之間的空白帶 (公尺)
  for (let j = 0; j < N; j++) { await breathe(); for (let i = 0; i < N; i++) {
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
  } }
  const mk = (d) => { const t = new THREE.DataTexture(d, N, N); t.colorSpace = THREE.NoColorSpace; t.generateMipmaps = true;
    t.minFilter = THREE.LinearMipmapLinearFilter; t.magFilter = THREE.LinearFilter; t.anisotropy = 8; t.needsUpdate = true; return t; };
  return { normal: mk(nrm), aniso: mk(ani) };
}

async function brushedTexture(N = 512) {
  // 面板的細拉絲 (只拿來調粗糙度)
  const d = new Uint8Array(N * N * 4);
  for (let j = 0; j < N; j++) {
    await breathe(); let v = Math.random();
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

async function materials() {
  const P = (o) => new THREE.MeshPhysicalMaterial(o);
  const g = await grooveTextures(), brushed = await brushedTexture();
  return {
    'TT Vinyl': P({ color: 0x060606, roughness: 0.3, metalness: 0, normalMap: g.normal, normalScale: new THREE.Vector2(0.6, 0.6),
                    anisotropy: 0.5, anisotropyMap: g.aniso, clearcoat: 0.25, clearcoatRoughness: 0.35, specularIntensity: 0.6 }),
    'TT Black Lacquer': P({ color: 0x161618, metalness: 0.25, roughness: 0.42, roughnessMap: brushed, clearcoat: 0.12, clearcoatRoughness: 0.3 }),
    'TT Brushed Aluminium': P({ color: 0xd4d5d9, metalness: 1, roughness: 0.28, anisotropy: 0.5 }),
    'TT Platter': P({ color: 0xcfd0d4, metalness: 1, roughness: 0.24, anisotropy: 0.5 }),
    'TT Chrome': P({ color: 0xf0f0f3, metalness: 1, roughness: 0.07 }),
    'TT Black Matte': P({ color: 0x121212, roughness: 0.7 }),
    'TT Rubber': P({ color: 0x0c0c0c, roughness: 0.88 }),
    'TT Gloss Black Plastic': P({ color: 0x0b0b0c, roughness: 0.14, clearcoat: 1, clearcoatRoughness: 0.08 }),
    'TT Cartridge Red': P({ color: 0xa8121a, roughness: 0.28, clearcoat: 0.6, clearcoatRoughness: 0.15 }),
    'TT Diamond': P({ color: 0xffffff, roughness: 0.02, metalness: 0, ior: 2.4 }),
    'TT Gold Pin': P({ color: 0xd6a744, metalness: 1, roughness: 0.25 }),
    'TT Wire R': P({ color: 0xb8322a, roughness: 0.5 }), 'TT Wire W': P({ color: 0xdedede, roughness: 0.5 }),
    'TT Wire G': P({ color: 0x2f8a3c, roughness: 0.5 }), 'TT Wire B': P({ color: 0x2a58c8, roughness: 0.5 }),
    'TT Print White': P({ color: 0xe6e6e6, roughness: 0.6 }),
    'TT LED': P({ color: 0x111111, emissive: 0xffffff, emissiveIntensity: 0 }),
    'TT Print Dark': P({ color: 0x111113, roughness: 0.55 }),
    'TT Knob Face': P({ color: 0x1a1a1c, metalness: 0.6, roughness: 0.35 }),
    'TT Knob Mark': P({ color: 0xeeeeee, roughness: 0.4 }),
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

// 小圖用處理器畫：用顯示卡畫的話，第一次畫模糊、光暈時瀏覽器要現場編程式，整個畫面會停 0.3 秒
const CPU2D = { willReadFrequently: true };
// 畫在 canvas 上的貼圖 (印字、按鍵圖示、顯示窗、蓋子上的歌詞)
function canvasTex(w, h) {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  return { c, g: c.getContext('2d', CPU2D), t };
}
// 載入時的工作切成小段，段跟段之間讓畫面先走一格 (不用 setTimeout：分頁在背景時它會被放慢到一秒一次)
const rest = () => new Promise(r => { const c = new MessageChannel(); c.port1.onmessage = () => { c.port1.close(); r(); }; c.port2.postMessage(0); });
let breathAt = 0;
async function breathe(ms = 8) { if (performance.now() - breathAt < ms) return; await rest(); breathAt = performance.now(); }
// 一個一個零件編：一次編整台要停 0.1 秒
async function compileSlow(R, root, cam, target = root) {
  const L = []; root.traverse(o => { if (o.isMesh && o.material) L.push(o); });
  await drained(R); let n = R.info.programs.length;
  for (const o of L) { try { R.compile({ traverse: f => f(o), traverseVisible() {} }, cam, target); } catch (e) { console.warn('[deck] precompile', e); } await breathe();
    if (R.info.programs.length > n + 2) { n = R.info.programs.length; await drained(R); } }   // 一次交代太多支，隊伍滿了就要停下來等
}
// 全景 → 各種粗糙度的反射圖：用到的兩支程式先在背景編好再算
async function envReady(pm, R, tex) {
  pm._setSize(tex.image.width / 4); const rt = pm._allocateTargets(), g = new THREE.PlaneGeometry(1, 1), cam = new THREE.OrthographicCamera(); pm.compileEquirectangularShader();
  R.setRenderTarget(rt); for (const m of [pm._equirectMaterial, pm._blurMaterial]) R.compile(new THREE.Mesh(g, m), cam); R.setRenderTarget(null);
  await settle(R); const out = pm.fromEquirectangular(tex, rt).texture; await rest(); return out;
}
async function build(wrap) {
  const canvas = document.createElement('canvas');
  canvas.id = 'deck-canvas';
  wrap.appendChild(canvas);
  const tip = document.createElement('div');
  tip.id = 'deck-tip';
  wrap.appendChild(tip);
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, stencil: true, powerPreference: 'low-power', preserveDrawingBuffer: true });   // 保留上一格：閒置時只重畫唱片那一塊
  BC ??= renderer.extensions.has('EXT_texture_compression_bptc');
  // 顯示卡驅動重新啟動：貼圖都不見了、也沒有留副本 → 重新載入整頁 (一分鐘最多一次)
  canvas.addEventListener('webglcontextrestored', () => { try { if (Date.now() - (+sessionStorage.deckLost || 0) < 60000) return; sessionStorage.deckLost = Date.now(); } catch { return; } location.reload(); });
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.AgXToneMapping;
  renderer.toneMappingExposure = 1.0;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  loadAgx();
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(30, 16 / 10, 0.02, 20);

  const [gltf, env] = await Promise.all([
    new GLTFLoader().loadAsync('/deck/turntable.glb'),
    new RGBELoader().loadAsync('/deck/env.hdr'),
  ]);
  await breathe(); neutralize(env, 0.8); await breathe();
  env.mapping = THREE.EquirectangularReflectionMapping;
  const pm = new THREE.PMREMGenerator(renderer);
  scene.environment = await envReady(pm, renderer, env);
  scene.environmentIntensity = 0.6;
  scene.environmentRotation.y = THREE.MathUtils.degToRad(240);
  env.dispose(); pm.dispose();
  const hemi = new THREE.HemisphereLight(0xf4f6ff, 0x3a332c, 0.5);   // 柔和的補光 (會帶一點主題色)
  scene.add(hemi);
  const rim = new THREE.DirectionalLight(0xffffff, 1.6);             // 後方的輪廓光 = 主題色
  rim.position.set(0.55, 0.4, -0.95).multiplyScalar(2);
  scene.add(rim);

  const sun = new THREE.DirectionalLight(0xfff4e6, 2.6);
  sun.position.set(-0.75, 0.62, -0.45).multiplyScalar(2);
  sun.castShadow = true;
  Object.assign(sun.shadow.camera, { left: -0.6, right: 0.6, top: 0.6, bottom: -0.6, near: 0.5, far: 4 });
  sun.shadow.mapSize.set(2048, 2048); sun.shadow.bias = -0.0004; sun.shadow.normalBias = 0.002; sun.shadow.radius = 3;
  scene.add(sun);

  const model = gltf.scene;
  const mats = await materials();
  const nodes = {};
  model.traverse(o => {
    nodes[o.name.replace(/_/g, ' ')] = o;
    if (!o.isMesh) return;
    o.castShadow = o.receiveShadow = true;
    const name = (o.material.name || '').replace(/\.\d+$/, '');
    if (name === 'TT Vinyl') planarUV(o.geometry);
    if (mats[name]) o.material = mats[name];
    else if (name.startsWith('TT Walnut')) {
      // 黑染木頭 (Blender 已經染好、烘焙進貼圖)：補上一層半霧面的漆
      const w = o.material;
      o.material = new THREE.MeshPhysicalMaterial({ map: w.map, roughnessMap: w.roughnessMap, normalMap: w.normalMap,
        normalScale: new THREE.Vector2(1.2, -1.2), roughness: 1, metalness: 0, clearcoat: 0.55, clearcoatRoughness: 0.22, envMapIntensity: 0.9 });
    }
  });
  scene.add(model);
  model.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(model);
  const plinth = nodes['Plinth'];
  const pb = new THREE.Box3().setFromObject(plinth), pc = pb.getCenter(new THREE.Vector3()), ps = pb.getSize(new THREE.Vector3());

  // 地上的影子：離唱盤越遠越淡，轉到哪個角度都不會出現切齊的影子邊
  const shadowMat = new THREE.ShadowMaterial({ opacity: 0.26 });
  shadowMat.onBeforeCompile = sh => {
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec2 vGround;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvGround = position.xy;');
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec2 vGround;')
      .replace('#include <fog_fragment>', '#include <fog_fragment>\ngl_FragColor.a *= 1.0 - smoothstep(0.24, 0.5, length(vGround * vec2(0.85, 1.0)));');
  };
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(4, 4), shadowMat);
  ground.rotation.x = -Math.PI / 2; ground.position.set(pc.x, box.min.y, pc.z); ground.receiveShadow = true;
  scene.add(ground);

  const record = nodes['Record'];
  const spin = ['Platter', 'Slipmat', 'Record', 'Spindle'].map(n => nodes[n]).filter(Boolean)
    .map(o => ({ o, q0: o.quaternion.clone() }));
  const pivot = nodes['Tonearm Pivot'], swing = nodes['Arm Swing'], diamond = nodes['Diamond'];
  const pivotQ0 = pivot.quaternion.clone(), swingQ0 = swing.quaternion.clone();
  const recC = new THREE.Vector3(); record.getWorldPosition(recC);
  const recTop = new THREE.Box3().setFromObject(record).max.y;
  const recWorld0 = recC.clone();

  // 唱臂收在架上：用模型量 (不用猜角度) —— 唱臂管要剛好從托槽正上方經過，放下來時管底貼著托槽的墊子
  const setPivot = a => { pivot.quaternion.copy(pivotQ0).premultiply(new THREE.Quaternion().setFromAxisAngle(UP, a)); pivot.updateMatrixWorld(true); };
  let restDrop = 0;
  {
    const tube = nodes['Arm Tube'], pad = nodes['Arm Rest Pad'];
    if (tube?.isMesh && pad) {
      scene.updateMatrixWorld(true);
      const pw = new THREE.Vector3(); pivot.getWorldPosition(pw);
      const padB = new THREE.Box3().setFromObject(pad), pc = padB.getCenter(new THREE.Vector3());
      const pos = tube.geometry.attributes.position, v = new THREE.Vector3();
      let fd = -1, ymin = 1e9, ymax = -1e9; const pts = [];
      for (let i = 0; i < pos.count; i++) {
        v.fromBufferAttribute(pos, i).applyMatrix4(tube.matrixWorld); pts.push(v.clone());
        fd = Math.max(fd, Math.hypot(v.x - pw.x, v.z - pw.z));
        ymin = Math.min(ymin, v.y); ymax = Math.max(ymax, v.y);
      }
      // 管子尾端那一圈的中心 (取最遠的單一點會偏到管壁上，角度差 1 度)
      const ring = pts.filter(q => Math.hypot(q.x - pw.x, q.z - pw.z) > fd - 0.006), far = new THREE.Vector3();
      ring.forEach(q => far.add(q)); far.divideScalar(ring.length);
      const angOf = q => Math.atan2(-(q.z - pw.z), q.x - pw.x);
      let a = angOf(pc) - angOf(far); a = Math.atan2(Math.sin(a), Math.cos(a));
      if (Math.abs(a) < 0.8) PARK = a;
      // 抬起 / 放下是繞 Arm Swing 的 Z 軸轉：量轉一點點，托槽那一點會降多少，算出要放下的角度
      setPivot(PARK); swing.updateMatrixWorld(true);
      const r = Math.hypot(pc.x - pw.x, pc.z - pw.z), dir = Math.atan2(-(pc.z - pw.z), pc.x - pw.x);
      const tp = new THREE.Vector3(pw.x + Math.cos(dir) * r, (ymin + ymax) / 2, pw.z - Math.sin(dir) * r);
      const tl = swing.worldToLocal(tp.clone()), yAt = ang => {
        swing.quaternion.copy(swingQ0).multiply(new THREE.Quaternion().setFromAxisAngle(Z, ang)); swing.updateMatrixWorld(true);
        return swing.localToWorld(tl.clone()).y; };
      const slope = (yAt(0) - yAt(-0.01)) / 0.01;
      const gap = (ymin + ymax) / 2 - (ymax - ymin) / 2 - padB.max.y;   // 管底 - 墊子上緣
      swing.quaternion.copy(swingQ0); swing.updateMatrixWorld(true);
      if (slope > 1e-4 && gap > 0 && gap < 0.01) restDrop = gap / slope;
    }
  }
  // 唱臂角度 ↔ 唱針離唱片中心多遠：從架上往內掃一遍建表 (只取一路變小的那段)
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
  const recMats = [], armMats = [];   // armMats：唱臂的材質 (自己帶全景，蓋子開 / 關時跟著換)
  record.traverse(n => { if (n.isMesh) { n.material = n.material.clone(); recMats.push(n.material); } });

  // ── 防塵蓋 (Blender 做的煙燻壓克力，後緣鉸鏈，打開 78 度)：歌詞印在蓋子內側 ──
  const acrylic = new THREE.MeshPhysicalMaterial({ color: 0x15151a, transparent: true, opacity: 0.32, roughness: 0.07, metalness: 0,
    clearcoat: 1, clearcoatRoughness: 0.06, envMapIntensity: 1.4, depthWrite: false, side: THREE.DoubleSide });
  const lidParts = []; let lidRefl0 = null;
  nodes['Lid Hinge'].traverse(o => { if (o.isMesh) { o.material = acrylic; o.castShadow = false; o.renderOrder = 3; lidParts.push(o); } });
  const lidCv = canvasTex(2048, Math.round(2048 * 0.344 / 0.444));
  const lyric = new THREE.Mesh(new THREE.PlaneGeometry(0.444, 0.344),
    new THREE.MeshBasicMaterial({ map: lidCv.t, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false, side: THREE.DoubleSide }));
  lyric.rotation.x = Math.PI / 2;     // 面向蓋子內側 (打開後朝前)，字的上方 = 蓋子前緣 = 打開後的上方
  lyric.renderOrder = 23;   // 在蓋子的玻璃層 (20~22) 之後：刻字自己發光，不會被自己的玻璃壓暗
  nodes['Lid Lyric Anchor'].add(lyric);
  const hinge = nodes['Lid Hinge'], hingeQ0 = hinge.quaternion.clone();

  // ── 底座正面：顯示窗、音量旋鈕 + 燈、五顆功能鍵 (都是 Blender 模型，網頁只換上會變的內容) ──
  const dispCv = canvasTex(1300, Math.round(1300 * 0.0334 / 0.207)); dispCv.t.flipY = false;
  const dispMesh = nodes['Display Screen'];
  dispMesh.material = new THREE.MeshBasicMaterial({ map: dispCv.t, toneMapped: false });
  nodes['Display Glass'].traverse(o => { if (o.isMesh) { o.material = new THREE.MeshPhysicalMaterial({ color: 0x101012, transparent: true, opacity: 0.38,
    roughness: 0.04, metalness: 0, clearcoat: 1, clearcoatRoughness: 0.02, envMapIntensity: 1.6 }); o.castShadow = false; } });
  const ringCv = canvasTex(512, 512); ringCv.t.flipY = false;
  const ringMesh = nodes['Vol Ring'];
  ringMesh.material = new THREE.MeshBasicMaterial({ map: ringCv.t, transparent: true, toneMapped: false, depthWrite: false });
  ringMesh.castShadow = false;

  // 上方三顆鍵的圖示：Blender 匯出時掉到地上 (位置沒跟著鍵)，這裡放回鍵帽頂面的正中間
  for (const n of ['Start Button', 'Btn 33', 'Btn 45']) {
    const b = nodes[n], ic = nodes[n + ' Icon']; if (!b || !ic) continue;
    b.remove(ic);
    const cap = new THREE.Box3().setFromObject(b), ib = new THREE.Box3().setFromObject(ic);
    const want = new THREE.Vector3((cap.min.x + cap.max.x) / 2, cap.max.y + 0.00015, (cap.min.z + cap.max.z) / 2);
    const have = new THREE.Vector3((ib.min.x + ib.max.x) / 2, ib.min.y, (ib.min.z + ib.max.z) / 2);
    ic.position.add(want.sub(have)); scene.add(ic); ic.updateMatrixWorld(true); b.attach(ic);
    ic.material = ic.material.clone(); ic.material.color.set(n === 'Start Button' ? 0xe8e6e0 : 0x16161a);
  }

  // 前面五顆鍵：鍵帽上不印圖示 (真的音響鍵帽是素的，功能印在下面)
  for (const n of ['Lyrics', 'Stage', 'Queue', 'Devices', 'Settings']) { const ic = nodes['Key ' + n + ' Icon']; if (ic) ic.visible = false; }

  const ctrls = [];
  const addCtrl = (c) => {
    c.objs = c.objs.map(o => ({ o, p0: o.getWorldPosition(new THREE.Vector3()) }));
    c.k = 0; c.down = false; ctrls.push(c);
    for (const { o } of c.objs) o.traverse(n => { if (n.isMesh) n.userData.ctrl = c; });
    return c;
  };
  const IN = new THREE.Vector3(0, 0, -1), DOWN = new THREE.Vector3(0, -1, 0);
  [['Lyrics', '歌詞', '歌詞不對或不準：重新找、手動搜尋、對齊時間', '#btn-lyrmenu'],
   ['Stage', '舞台', '全螢幕歌詞演出，唱歌台、OBS 用 (S)', '#btn-stage'],
   ['Queue', '點歌', '直播點歌單', '#btn-queue'],
   ['Devices', '電量', '耳機、滑鼠、鍵盤、手把的電量 (D)', '#btn-devices'],
   ['Settings', '設定', '設定 (Ctrl + ,)', '#btn-settings']].forEach(([n, label, tipText, sel]) => {
    const o = nodes['Key ' + n]; if (!o) return;
    addCtrl({ objs: [o], dir: IN, depth: 0.0022, tip: tipText, label, act: () => host()?.click(sel) });
  });
  const knob = nodes['Vol Knob'];
  const knobCtrl = addCtrl({ objs: [knob], dir: IN, depth: 0, tip: '音量：按住旋鈕繞圈轉，或滾滾輪', label: '音量', knob: true });
  addCtrl({ objs: [nodes['Start Button']], dir: DOWN, depth: 0.0018, tip: '播放 / 暫停 (空白鍵)', label: '播放 / 暫停', act: () => host()?.toggle() });
  addCtrl({ objs: [nodes['Btn 33']], dir: DOWN, depth: 0.0018, tip: '上一首 (Ctrl + ←)', label: '上一首', act: () => host()?.skip(-1) });
  addCtrl({ objs: [nodes['Btn 45']], dir: DOWN, depth: 0.0018, tip: '下一首 (Ctrl + →)', label: '下一首', act: () => host()?.skip(1) });
  const lidOpen = localStorage.getItem('deckLid') !== 'closed';
  const lidCtrl = addCtrl({ objs: [hinge], dir: IN, depth: 0, lid: true, act: () => toggleLid(S) });

  // ── 照片模式：唱盤擺在客廳胡桃木矮櫃上，Blender Cycles 從 -12° 到 +12° 每 1° 拍一張 (蓋子打開 / 關上 / 拿掉 三組)。
  //    照片用 WebGL 畫在最底層，相鄰兩張依角度交叉淡化；會動的零件即時畫在上面，跟照片在同一個畫面一起換，不會錯位。
  //    平常只有唱臂、標籤、旋鈕上的白線、電源燈、升降桿、歌詞是即時畫的；按鍵按下去、換唱片的時候，那個零件才暫時換成即時畫
  //    (照片裡的材質比即時畫的真實很多，能用照片就用照片)。
  let photo = null;
  const tints = [];
  let wallLyric = null, wallCv = null, recShadow = null, mark = null, lidRefl = null, plateShadowRef = null;
  let roomEnvs = null;
  if (MODE !== 'live') {
    const meta = await fetch('/deck/room_open_meta.json').then(r => r.ok ? r.json() : null).catch(() => null);
    if (meta) {
      // 換光用的資料：一開始就用現在時間的光 (封面的顏色等封面載好再換)
      mood.meta = await fetch('/deck/mood.json').then(r => r.ok ? r.json() : null).catch(() => null);
      if (mood.meta) { mood.spec = moodWant(); moodLive(null); }
      // 左右轉的時候不能直接把相鄰兩張照片疊在一起 (近的唱盤跟遠的牆位移不一樣 → 虛影)：
      // 把兩張照片各自從「拍它的那個角度」投影回 3D 形狀上 (唱盤模型 + 簡單的牆、木櫃、封套)，
      // 再從現在的角度看 → 兩張的東西都落在同一個位置，再混合就不會有虛影
      const projU = { a: { value: null }, b: { value: null }, w: { value: 0 }, mA: { value: new THREE.Matrix4() }, mB: { value: new THREE.Matrix4() },
        la: { value: null }, lb: { value: null }, ka: { value: null }, kb: { value: null }, kpx: { value: new THREE.Vector2(1, 1) }, useLid: { value: 0 }, exact: { value: 0 }, shift: { value: new THREE.Vector3() },
        // 蓋子每一面的透光色：用 Blender 照片量出來的 (開 / 關兩組都是 紅 0.9、綠 0.82、藍 0.71 倍於原本的 LID_T，偏暖的煙燻棕)
        // 照片裡的蓋子不受這個影響 (反光那層會補回來)，只影響即時畫的蓋子和透過蓋子看到的零件
        tmax: { value: new THREE.Vector3(0.523, 0.470, 0.413) },
        edge: { value: new THREE.Color(0x1a1512) }, fade: { value: new THREE.Vector4() }, rect: { value: new THREE.Vector4(0, 0, 1, 1) },
        // 唱臂動起來 (改成即時畫) 時：照片裡那支收好的唱臂換成「沒有唱臂」的小塊 (xK = 1)
        xa: { value: null }, xb: { value: null }, xla: { value: null }, xlb: { value: null }, xcrop: { value: new THREE.Vector4(0, 0, 1, 1) }, xK: { value: 0 },
        armT: { value: null }, armPx: { value: new THREE.Vector2(1, 1) }, armOn: { value: 0 } };
      // 照片像素 → 0..1 的 sRGB 編碼值 (蓋子那兩層用編碼後的值算：畫面緩衝區裡存的就是編碼後的值)
      const ENC = `vec3 enc(vec3 c){ return mix(c * 12.92, 1.055 * pow(max(c, vec3(0.0)), vec3(1.0 / 2.4)) - 0.055, step(vec3(0.0031308), c)); }
        vec2 uvOf(mat4 m, vec3 p){ vec4 c = m * vec4(p, 1.0); return c.xy / c.w * 0.5 + 0.5; }
        bool inside(vec2 u){ return u.x >= 0.0 && u.y >= 0.0 && u.x <= 1.0 && u.y <= 1.0; }
        uniform sampler2D xa, xb, xla, xlb; uniform vec4 xcrop; uniform float xK;
        vec3 tx(sampler2D n, sampler2D x, vec2 u){ vec2 c = (u - xcrop.xy) / xcrop.zw; vec3 p = texture2D(n, u).rgb; return xK > 0.0 && inside(c) ? mix(p, texture2D(x, c).rgb, xK * smoothstep(0.0, 0.14, 1.0 - c.x) * smoothstep(0.0, 0.01, min(c.x, min(c.y, 1.0 - c.y)))) : p; }   // 右緣慢慢接回去：斜陽下唱臂的影子會伸出這一塊，切齊會有一條直線`;
      STATIC = new THREE.ShaderMaterial({
        uniforms: { ...projU, ...FX, ...LB },
        // shift：按鍵按下去時，照片跟著按鍵一起往下移 (按下去的按鍵還是 Blender 照片本身，不會換成顏色對不上的即時材質)
        // centroid：抗鋸齒時邊緣像素在形狀真的蓋到的那部分取位置 (不然斜斜看的平面會被外推到好幾公分外，跑到蓋子後面去 → 用錯照片，一條亮線)
        vertexShader: 'uniform vec3 shift; centroid varying vec3 vW; void main(){ vec4 w = modelMatrix * vec4(position, 1.0); vW = w.xyz - shift; gl_Position = projectionMatrix * viewMatrix * w; }',
        fragmentShader: `uniform sampler2D a, b, la, lb, ka, kb; uniform float w, useLid, exact; uniform mat4 mA, mB; uniform vec3 edge; uniform vec4 fade, rect; centroid varying vec3 vW;
          ${ENC}
          ${FX_GLSL}
          ${LQ_GLSL}
          ${DUST_GLSL}
          vec3 dec(vec3 c){ return mix(c / 12.92, pow((max(c, vec3(0.0)) + 0.055) / 1.055, vec3(2.4)), step(vec3(0.04045), c)); }
          // 視窗比照片寬 / 高時，照片外面：把照片最邊緣那排往外延伸 (牆往上、桌面往下)，沿著邊緣模糊，越遠暗一點
          vec3 ext(sampler2D A, sampler2D B, float w, vec2 v){
            vec2 c = clamp(v, 0.0, 1.0), d = v - c; float far = length(d);
            vec2 along = abs(d.x) > abs(d.y) ? vec2(0.0, 1.0) : vec2(1.0, 0.0);
            float spread = 0.01 + far * 0.25; vec3 sum = vec3(0.0);
            for (int i = -3; i <= 3; i++) { vec2 u = clamp(c + along * spread * float(i) / 3.0, 0.0, 1.0); sum += mix(texture2D(A, u).rgb, texture2D(B, u).rgb, w); }
            return sum / 7.0 * (1.0 - 0.22 * smoothstep(0.0, 1.0, far));
          }
          // 照片裡靠邊的一小段也慢慢換成模糊的版本，接縫才看不出來 (只在有往外延伸的那兩邊)
          float edgeK(vec2 v, vec4 fd){
            float k = 1.0;
            if (fd.x > 0.0) k = min(k, smoothstep(0.0, 0.08, min(v.x, 1.0 - v.x)));
            if (fd.y > 0.0) k = min(k, smoothstep(0.0, 0.08, min(v.y, 1.0 - v.y)));
            return k;
          }
          // 照片裡這個點前面有蓋子 → 用沒有蓋子的照片 (蓋子另外畫)；沒有 → 用有蓋子的照片 (含蓋子的影子、擋掉的光)
          // 遮罩存的是蓋子離拍照相機多遠 (÷10 m)，跟這個點自己的距離比：蓋子立在唱片後面時唱片照樣用有蓋子的照片，邊緣也準
          float lz(mat4 m, vec3 p){ return (m * vec4(p, 1.0)).w / 10.0; }
          uniform vec2 kpx; uniform vec3 bLo[5], bHi[5]; uniform mat4 hInv;
          bool lidFront(sampler2D k, vec2 u, float z){ return texture2D(k, u).r < z - 0.0004; }
          // 這張照片裡看不看得到這個點 (0..1)：遮罩比畫面粗，四格一起比再內插，邊緣才不會是階梯；再往外縮半格，避開照片裡蓋子邊緣的糊邊
          float seen(sampler2D k, vec2 u, float z){
            vec2 p = u * kpx - 0.5, f = fract(p); p = (floor(p) + 0.5) / kpx; vec2 d = 1.0 / kpx;
            vec4 o = step(vec4(z - 0.0004), vec4(texture2D(k, p).r, texture2D(k, p + vec2(d.x, 0.0)).r, texture2D(k, p + vec2(0.0, d.y)).r, texture2D(k, p + d).r));
            return clamp(mix(mix(o.x, o.y, f.x), mix(o.z, o.w, f.x), f.y) * 2.0 - 1.0, 0.0, 1.0);
          }
          // 現在的畫面上，這個點前面有沒有蓋子 (用蓋子五片板子的形狀算，不靠遮罩 → 邊緣跟畫出來的蓋子完全對齊)
          float lidHit(vec3 W){
            vec3 o = (hInv * vec4(cameraPosition, 1.0)).xyz, d = (hInv * vec4(W, 1.0)).xyz - o;
            for (int i = 0; i < 5; i++) { vec3 a = (bLo[i] - o) / d, b = (bHi[i] - o) / d, lo = min(a, b), hi = max(a, b); float t0 = max(lo.x, max(lo.y, lo.z)), t1 = min(hi.x, min(hi.y, hi.z)); if (t1 > t0 && t0 > 0.0 && t0 < 0.999) return 1.0; }
            return 0.0;
          }
          // 邊緣的像素只蓋到一部分 → 取四點算比例 (跟抗鋸齒的取樣位置一樣)；蓋子那層等一下會把這一格染暗約一半，權重先除回來
          float lidNow(vec3 W){
            vec3 X = dFdx(W), Y = dFdy(W);
            float c = 0.25 * (lidHit(W - 0.125 * X - 0.375 * Y) + lidHit(W + 0.375 * X - 0.125 * Y) + lidHit(W - 0.375 * X + 0.125 * Y) + lidHit(W + 0.125 * X + 0.375 * Y));
            return c * 0.5 / (c * 0.5 + 1.0 - c);
          }
          void main(){
            vec2 ua = uvOf(mA, vW), ub = uvOf(mB, vW);
            bool ia = inside(ua), ib = inside(ub);
            vec2 qa = clamp(ua, 0.0, 1.0), qb = clamp(ub, 0.0, 1.0);
            float k = ia && ib ? w : ia ? 0.0 : ib ? 1.0 : -1.0;
            vec3 c = edge;
            // useLid = 權重：照片模式 1；蓋子在動時照角度從 0 慢慢到 1 (光影跟著蓋子位置漸變，不會一下子跳)
            if (k >= 0.0) {
              if (exact > 0.5 && useLid > 0.0) c = mix(mix(tx(a, xa, qa), tx(la, xla, qa), useLid), mix(tx(b, xb, qb), tx(lb, xlb, qb), useLid), k);
              else {
                c = mix(tx(a, xa, qa), tx(b, xb, qb), k);   // 沒有蓋子的
                // 蓋子旁邊的牆：兩張照片裡只有一張看得到 → 就用那一張 (含蓋子的影子)；都看不到才用沒有蓋子的
                float now = useLid >= 1.0 && lbOn <= 0.0 ? lidNow(vW) : 0.0;
                if (useLid > 0.0 && now < 1.0) {
                  float va = (1.0 - k) * seen(ka, qa, lz(mA, vW)), vb = k * seen(kb, qb, lz(mB, vW)), v = va + vb;
                  if (v > 0.0) c = mix(c, (va * tx(la, xla, qa) + vb * tx(lb, xlb, qb)) / v, useLid * (1.0 - now) * min(1.0, v * 200.0));
                }
              }
            }
            if (dK > 0.0) c = dust(c, exact > 0.5 && useLid > 0.0 && lidFront(ka, clamp(ua, 0.0, 1.0), lz(mA, vW)) ? tx(a, xa, clamp(ua, 0.0, 1.0)).rgb * 0.22 : c, vW);   // 蓋子蓋著：灰塵在壓克力裡面，照「沒蓋子的亮度 × 透光」算，不跟著蓋子上的反光變亮
            if (lbOn > 0.0) c = dec(clamp((enc(c) + 0.03) * lqAt(vW) - 0.03, 0.0, 1.0));   // 蓋子在動：Blender 拍好的「這個開合角度擋掉多少光」
            if (fK > 0.0) { vec3 f = fxAt(vW);
              // 蓋子關著又不在照片角度上：這裡用的是沒蓋子的照片，後面還會再染一次蓋子的顏色 → 倒影先補亮回來
              if (exact < 0.5) f = mix(f, max(f, vec3(0.0)) * vec3(1.9, 2.1, 2.3) + min(f, vec3(0.0)), fL * step(0.999, useLid));
              c = dec(fxMix(enc(c), f)); }   // 唱臂的影子、倒影、反射過去的光
            vec2 v = (gl_FragCoord.xy - rect.xy) / rect.zw;   // 照片外面：跟背景一樣往外延伸
            float ek = edgeK(v, fade);
            if (ek < 1.0) { vec3 e = useLid >= 1.0 ? ext(la, lb, w, v) : useLid > 0.0 ? mix(ext(a, b, w, v), ext(la, lb, w, v), useLid) : ext(a, b, w, v); c = mix(e, c, ek); }
            gl_FragColor = vec4(c, 1.0);
            #include <colorspace_fragment>
          }`,
        toneMapped: false });
      // 每張照片：有蓋子 c = 沒蓋子 n × 透光 T + 反光 R。T 最多是壓克力本身的透光率，多出來的亮就是反光
      const lidMat = mode => new THREE.ShaderMaterial({
        uniforms: projU,
        vertexShader: `varying vec3 vW, vN; void main(){ vec4 w = modelMatrix * vec4(position, 1.0); vW = w.xyz;
          vN = normalize(mat3(modelMatrix) * normal); gl_Position = projectionMatrix * viewMatrix * w; }`,
        fragmentShader: `uniform sampler2D a, b, la, lb, armT; uniform vec2 armPx; uniform float w, armOn; uniform mat4 mA, mB; uniform vec3 tmax; varying vec3 vW, vN;
          ${ENC}
          // 透光 T 照物理算 (跟 Blender 裡的蓋子材質一樣)：外表面依角度反射掉 F (菲涅耳，IOR 1.49)，剩下的穿過兩面各染一次色
          // 反光 R = 有蓋子 − T × 沒蓋子，可正可負 (負的部分另外一層減掉)
          float fresnel(float ci){ float e = 1.49, s2 = (1.0 - ci * ci) / (e * e), ct = sqrt(max(0.0, 1.0 - s2));
            float rs = (ci - e * ct) / (ci + e * ct), rp = (e * ci - ct) / (e * ci + ct); return 0.5 * (rs * rs + rp * rp); }
          vec3 Tlid(){ float ci = clamp(abs(dot(normalize(vN), normalize(cameraPosition - vW))), 0.0, 1.0);
            return pow((1.0 - fresnel(ci)) * tmax * tmax, vec3(1.0 / 2.2)); }   // 用編碼後的值算，所以取 1/2.2 次方
          void layer(sampler2D n, sampler2D l, sampler2D xn, sampler2D xl, vec2 u, vec3 T, out vec3 R){
            vec3 nc = enc(tx(n, xn, u)), lc = enc(tx(l, xl, u));
            // 光追貼圖的唱臂：顏色已經是「蓋子裡面比較暗的光」，照片那邊要扣的也只有蓋子裡的亮度 (約一半)，不然唱臂前面那層霧霧的反光會被扣光、變成黑黑一條
            // 螢幕顏色先換回光的強度 (hi) 再加：亮點才不會被霧光壓掉。係數是拿 Blender 的標準答案擬合的
            R = lc - T * nc;
            vec4 am = armOn > 0.0 ? texture2D(armT, gl_FragCoord.xy * armPx) : vec4(0.0);
            if (am.a > 0.01) { vec3 aL = am.rgb / am.a, aq = min(1.02 * aL / (1.0 + aL), vec3(1.0)), ac = enc(aq), lq = min(tx(l, xl, u), vec3(1.0)), nq = min(tx(n, xn, u), vec3(1.0)), hk = vec3(1.2);
              vec3 L = lq / (hk - lq), y = vec3(0.2154, 0.2323, 0.2512) * aq / (hk - aq) + max(L - vec3(0.0748, 0.0776, 0.0878) * nq / (hk - nq), 0.45 * L);   // 反光不會是負的 (後面很亮時別扣過頭)
              vec3 F = enc(min(hk * y / (1.0 + y), vec3(1.0)));
              if (armOn < 1.5) { if (am.a >= 0.5) R = mix(lc, F, am.a) - T * ac; } else R = mix(R, F - T * ac, am.a); }   // 輪廓上只蓋到一半的格子：成品 = 照片和唱臂照比例混 (先扣掉亮牆再混會變一圈黑點)；armOn 2 = 兩個角度之間，後面的照片還沒有蓋子，照原本的混
          }
          void main(){
            vec2 ua = uvOf(mA, vW), ub = uvOf(mB, vW);
            bool ia = inside(ua), ib = inside(ub);
            vec3 T = (ia || ib) ? Tlid() : vec3(1.0), Ra = vec3(0.0), Rb = vec3(0.0);
            if (ia) layer(a, la, xa, xla, ua, T, Ra);
            if (ib) layer(b, lb, xb, xlb, ub, T, Rb);
            float k = ia && ib ? w : ia ? 0.0 : ib ? 1.0 : 0.0;
            vec3 R = mix(Ra, Rb, k);
            // alpha：乘的那層乘 1、加 / 減的那層加減 0，畫布才不會被扣成透明 (不然會透出後面網頁的底色)
            gl_FragColor = vec4(${['T', 'max(R, 0.0)', 'max(-R, 0.0)'][mode]}, ${mode ? '0.0' : '1.0'});
          }`,
        transparent: true, depthWrite: false, toneMapped: false, side: THREE.DoubleSide,
        blending: THREE.CustomBlending, blendEquation: mode === 2 ? THREE.ReverseSubtractEquation : THREE.AddEquation,
        blendSrc: mode ? THREE.OneFactor : THREE.ZeroFactor, blendDst: mode ? THREE.OneFactor : THREE.SrcColorFactor,
        // 同一個像素只算一次 (蓋子有好幾面，光線會穿過兩三面)：stencil 2 → 3 → 4
        stencilWrite: true, stencilRef: 2 + Math.max(0, mode - 1), stencilFunc: mode ? THREE.EqualStencilFunc : THREE.NotEqualStencilFunc,
        stencilZPass: mode ? THREE.IncrementStencilOp : THREE.ReplaceStencilOp });
      const lidMats = [lidMat(0), lidMat(1), lidMat(2)];
      for (const o of lidParts) for (const [m, ro] of [[lidMats[0], 20], [lidMats[1], 21], [lidMats[2], 22]]) {
        const t = new THREE.Mesh(o.geometry, m);
        t.position.copy(o.position); t.quaternion.copy(o.quaternion); t.scale.copy(o.scale);
        t.renderOrder = ro; t.visible = false; t.userData.lidLayer = true; t.userData.mode = ro - 20; o.parent.add(t); tints.push(t);
      }
      // 蓋子開關途中 (沒有那個角度的照片)：一樣的物理算法即時畫
      //   透光：上面那層 T (跟照片同一個公式)；反光：壓克力表面反射房間的全景 (Blender 在唱臂位置拍的 360 度)
      const reflMat = new THREE.MeshStandardMaterial({ color: 0x000000, roughness: 0.035, metalness: 0, side: THREE.DoubleSide,
        transparent: true, depthWrite: false, blending: THREE.CustomBlending, blendEquation: THREE.AddEquation,
        blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor });   // 每個表面都會反光，直接加
      // 只有蓋子外殼朝外的那些面反射房間；朝蓋子裡面的面照到的是暗暗的唱盤，不是亮的房間
      const lidCU = { value: new THREE.Vector3() }, innerU = { value: 0 };
      reflMat.onBeforeCompile = sh => {
        sh.uniforms.lidC = lidCU; sh.uniforms.innerK = innerU;
        sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vLW, vLN;')
          .replace('#include <project_vertex>', '#include <project_vertex>\nvLW = (modelMatrix * vec4(transformed, 1.0)).xyz; vLN = normalize(mat3(modelMatrix) * objectNormal);');
        sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform vec3 lidC; uniform float innerK; varying vec3 vLW, vLN;')
          .replace('#include <dithering_fragment>', '#include <dithering_fragment>\ngl_FragColor.rgb *= max(innerK, smoothstep(-0.05, 0.15, dot(normalize(vLN), normalize(vLW - lidC))));');
      };
      reflMat.userData.lidC = lidCU; reflMat.userData.innerK = innerU;   // 蓋子斜的時候，內側那面朝著房間，也會反光
      reflMat.userData.isLidRefl = true; lidRefl = reflMat;
      // 透光：每一片壓克力是 4 mm 的板子 (兩個表面)，視線穿過幾面就乘幾次 (穿過上蓋再穿過前板的地方比較暗，跟照片一樣)
      const liveT = new THREE.ShaderMaterial({
        uniforms: projU,
        vertexShader: `varying vec3 vW, vN; void main(){ vec4 w = modelMatrix * vec4(position, 1.0); vW = w.xyz;
          vN = normalize(mat3(modelMatrix) * normal); gl_Position = projectionMatrix * viewMatrix * w; }`,
        fragmentShader: `uniform vec3 tmax; varying vec3 vW, vN;
          float fresnel(float ci){ float e = 1.49, s2 = (1.0 - ci * ci) / (e * e), ct = sqrt(max(0.0, 1.0 - s2));
            float rs = (ci - e * ct) / (ci + e * ct), rp = (e * ci - ct) / (e * ci + ct); return 0.5 * (rs * rs + rp * rp); }
          void main(){ float ci = clamp(abs(dot(normalize(vN), normalize(cameraPosition - vW))), 0.0, 1.0);
            // 斜著穿過板子：路徑變長，吸收變多 (折射後的角度)
            float ct = sqrt(max(0.05, 1.0 - (1.0 - ci * ci) / (1.49 * 1.49)));
            gl_FragColor = vec4(pow((1.0 - fresnel(ci)) * pow(tmax, vec3(1.0 / ct)), vec3(1.0 / 2.2)), 1.0); }`,
        transparent: true, depthWrite: false, toneMapped: false, side: THREE.DoubleSide,
        blending: THREE.CustomBlending, blendEquation: THREE.AddEquation, blendSrc: THREE.ZeroFactor, blendDst: THREE.SrcColorFactor });
      { const bb = new THREE.Box3(); scene.updateMatrixWorld(true); lidParts.forEach(o => bb.expandByObject(o)); reflMat.userData.lidC0 = hinge.worldToLocal(bb.getCenter(new THREE.Vector3())); }
      for (const o of lidParts) for (const [m, ro] of [[liveT, 20], [reflMat, 21]]) {
        const t = new THREE.Mesh(o.geometry, m);
        t.position.copy(o.position); t.quaternion.copy(o.quaternion); t.scale.copy(o.scale);
        t.renderOrder = ro; t.visible = false; t.userData.lidLayer = true; t.userData.mode = 'live'; o.parent.add(t); tints.push(t);
      }
      const lidPanels = [];   // 每一面自己的資料：倒影要知道自己是哪一面、有多大
      for (const [i, o] of lidParts.entries()) { const { P, list } = lidBakeMats()(i), ar = []; o.geometry.computeBoundingBox(); P.pLo.value.copy(o.geometry.boundingBox.min); P.pHi.value.copy(o.geometry.boundingBox.max);
        o.updateMatrix(); const hb = o.geometry.boundingBox.clone().applyMatrix4(o.matrix); LB.bLo.value[i].copy(hb.min); LB.bHi.value[i].copy(hb.max); lidPanels.push({ o, P, ar, on: false, hb });
        for (const [m, ro] of list) {
        const t = new THREE.Mesh(o.geometry, m); if (m.userData.armR) ar.push(t); t.layers.enable(6);
        t.position.copy(o.position); t.quaternion.copy(o.quaternion); t.scale.copy(o.scale);
        t.renderOrder = ro; t.visible = false; t.userData.lidLayer = true; t.userData.mode = 'bake'; o.parent.add(t); tints.push(t);
      } }
      lidRefl0 = lidPanels;
      // 每張照片裡蓋子在哪、離相機多遠 (從拍那張照片的角度畫蓋子，存距離 ÷10 m；沒蓋子的地方 = 1 = 10 m)
      const maskScene = new THREE.Scene(), maskMat = new THREE.ShaderMaterial({ side: THREE.DoubleSide,
        vertexShader: 'varying float vz; void main(){ vec4 c = projectionMatrix * modelViewMatrix * vec4(position, 1.0); vz = c.w; gl_Position = c; }',
        fragmentShader: 'varying float vz; void main(){ gl_FragColor = vec4(vz / 10.0, 0.0, 0.0, 1.0); }' });
      { const f = (meta.core?.[0] || 1); projU.kpx.value.set(Math.round(1120 / f), Math.round(1120 / f * meta.h / meta.w)); }
      const maskMeshes = lidParts.map(o => { const m = new THREE.Mesh(o.geometry, maskMat); m.matrixAutoUpdate = false; maskScene.add(m); return { m, o }; });
      const mkRT = () => new THREE.WebGLRenderTarget(Math.round(1120 / (meta.core?.[0] || 1)), Math.round(1120 / (meta.core?.[0] || 1) * meta.h / meta.w), { depthBuffer: true, type: THREE.HalfFloatType, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter })   // 中間原本那塊維持 1120 寬;
      const masks = { rt: [mkRT(), mkRT()], key: ['', ''], scene: maskScene, meshes: maskMeshes };
      // 房間的形狀 (跟 Blender 的 render_room.py 一樣；用 Blender 的座標，外面轉成 three 的 y 朝上)
      const room = new THREE.Group(); room.rotation.x = -Math.PI / 2; scene.add(room);
      const prox = (geo, pos, rot) => { const m = new THREE.Mesh(geo, STATIC); m.position.set(...pos); if (rot) m.rotation.set(...rot); room.add(m); return m; };
      prox(new THREE.PlaneGeometry(5, 3), [0, 0.42, 1.0], [Math.PI / 2, 0, 0]);   // 牆 (正面朝 -y)
      prox(new THREE.BoxGeometry(1.9, 0.76, 0.6), [0, 0.04, -0.3]);                                   // 木櫃
      // 靠牆的封套：Blender 裡正面四個角的位置 (左上、右上、左下、右下)
      const sg = new THREE.BufferGeometry();
      sg.setAttribute('position', new THREE.Float32BufferAttribute([0.4798, 0.4061, 0.2999, 0.7786, 0.3452, 0.3747, 0.5407, 0.3364, -0.0002, 0.8395, 0.2755, 0.0746], 3));
      sg.setAttribute('uv', new THREE.Float32BufferAttribute([0, 1, 1, 1, 0, 0, 1, 0], 2));
      sg.setIndex([0, 2, 1, 2, 3, 1]); sg.computeVertexNormals();
      const sl = prox(sg, [0, 0, 0]);
      room.traverse(o => { if (o.isMesh) o.material.side = THREE.DoubleSide; });
      // 封套正面印「現在這首歌」的封面：照片裡的封套是白紙 (只有光影)，乘上封面的顏色
      sleeveU = { cover: { value: null }, tint: { value: new THREE.Color(0x4b3a8c) }, alb: { value: SLEEVE_ALB } };
      const front = new THREE.ShaderMaterial({ uniforms: { ...projU, ...sleeveU, bLo: LB.bLo, bHi: LB.bHi, hInv: LB.hInv }, side: THREE.DoubleSide, toneMapped: false,
        vertexShader: 'centroid varying vec3 vW; varying vec2 vUv; void main(){ vUv = uv; vec4 w = modelMatrix * vec4(position, 1.0); vW = w.xyz; gl_Position = projectionMatrix * viewMatrix * w; }',
        fragmentShader: STATIC.fragmentShader.replace(DUST_GLSL, '').replace(/if \(dK > 0\.0\) c = dust\(.*/, '')   // 封套不用唱片的灰塵；多那張就 17 張貼圖，超過顯示卡上限 16、封面會畫不出來
          .replace('varying vec3 vW;', 'varying vec3 vW; varying vec2 vUv; uniform sampler2D cover; uniform vec3 tint; uniform float alb;')
          .replace('gl_FragColor = vec4(c, 1.0);', 'c *= enc(cover_on() ? texture2D(cover, vUv).rgb : tint) / alb; gl_FragColor = vec4(c, 1.0);')
          .replace('void main(){', 'bool cover_on(){ return COVER_ON; }\n          void main(){') });
      front.defines = { COVER_ON: 'false' };
      sleeveFront = front;
      sl.material = front; sl.userData.keep = true;
      // 換歌接力：下一首的封套排在後面，快播完時沿著封套自己的方向往上滑出來一截 (window.hummiNext，index.html 算好的 0→1)
      const upv = new THREE.Vector3(0.4798 - 0.5407, 0.4061 - 0.3364, 0.2999 + 0.0002);
      nextU = { cover: { value: null }, tint: { value: new THREE.Color(0x4b3a8c) }, alb: { value: SLEEVE_ALB }, peek: { value: 0 }, upv: { value: upv }, off: { value: new THREE.Vector3() } };
      const back = new THREE.ShaderMaterial({ uniforms: { ...front.uniforms, ...nextU }, side: THREE.DoubleSide, toneMapped: false, transparent: true,
        // 光影：露出來的地方，照片裡是牆角 (很暗)。改拿前面那張封套紙面上「對稱的位置」的光 (離上緣一樣遠)，兩張看起來在同一盞燈下
        vertexShader: 'uniform vec3 upv, off; uniform float peek; centroid varying vec3 vW; varying vec2 vUv; void main(){ vUv = uv; vec4 w = modelMatrix * vec4(position, 1.0); vW = (modelMatrix * vec4(position - off + upv * (1.97 - 2.0 * uv.y - peek), 1.0)).xyz; gl_Position = projectionMatrix * viewMatrix * w; }',
        fragmentShader: front.fragmentShader.replace('uniform float alb;', 'uniform float alb; uniform float peek;')
          .replace('/ alb; gl_FragColor = vec4(c, 1.0);', `/ alb;
            float up = vUv.y - (1.0 - peek); if (up < 0.0) discard;                          // 離前面那張封套的上緣多遠 (0 = 剛好露出來的地方)
            c *= 0.86 * (1.0 - 0.45 * exp(-max(up, 0.0) / 0.018));             // 貼著前面那張的地方比較暗 (接觸陰影)
            gl_FragColor = vec4(c, smoothstep(0.0, 0.02, peek));`) });
      back.defines = { COVER_ON: 'true' };
      nextSl = prox(sg, [0, 0, 0]); nextSl.material = back; nextSl.userData.keep = true; nextSl.visible = false; nextSl.userData.up = upv;
      if (label.material.map) { sleeveU.cover.value = label.material.map; front.defines.COVER_ON = 'true'; }
      // 旋鈕上的白線 (照片裡沒有，跟著音量轉)
      mark = nodes['Vol Knob Mark'] || null;
      const always = new Set(), add = (set, o) => o && o.traverse(n => set.add(n));
      const under = [swing, nodes['LED'], nodes['Cue Lever'], nodes['Cue Knob']];
      [...under, label, lyric, dispMesh, ringMesh, mark].forEach(o => add(always, o));
      const keyRoots = [...['Lyrics', 'Stage', 'Queue', 'Devices', 'Settings'].map(n => nodes['Key ' + n]), nodes['Start Button'], nodes['Btn 33'], nodes['Btn 45']];
      scene.traverse(o => {
        if (!o.isMesh || always.has(o) || o === ground || lidParts.includes(o) || o.userData.lidLayer || o.userData.keep) return;
        if (o.parent === nodes['Display Glass'] || o === nodes['Display Glass']) { o.visible = false; return; }
        o.userData.real = o.material; o.material = STATIC; o.castShadow = false; o.receiveShadow = false;
      });
      // 按鍵 / 按鈕：每個一份自己的照片材質 (同一組照片，只有 shift 不一樣)
      for (const c of ctrls) if (c.depth) {
        const m = new THREE.ShaderMaterial({ uniforms: { ...projU, ...FX, ...LB, shift: { value: new THREE.Vector3() } }, vertexShader: STATIC.vertexShader, fragmentShader: STATIC.fragmentShader, toneMapped: false });
        c.shiftU = m.uniforms.shift;
        for (const { o } of c.objs) o.traverse(n => { if (n.isMesh && n.userData.real) { n.material = m; n.userData.photoMat = m; } });
      }
      // 換唱片：唱片拿掉之後，底下 (轉盤、止滑墊、轉軸) 用 Blender 拍的「沒有唱片」照片 (只拍轉盤那一塊)
      // 原本是用有唱片的照片硬投影到轉盤上 → 唱片擋住的地方沒有資料，會借到唱片邊緣、蓋子的顏色 (後面那道淺色弧)
      {
        // 顯示卡一個材質最多 16 張貼圖：這裡多了 4 張「沒有唱片」的照片，要把唱臂光影那 4 張拿掉 (換唱片時唱臂已經收好)，不然整個編不過、轉盤畫不出來
        const fs = STATIC.fragmentShader.replace(FX_GLSL, '').replace(/if \(fK > 0\.0\) \{ vec3 f = [\s\S]*?c = dec\(fxMix\(enc\(c\), f\)\); \}/, '')
          .replace('uniform sampler2D a, b, la, lb, ka, kb;', 'uniform sampler2D a, b, la, lb, ka, kb, na, nb, nla, nlb; uniform vec4 crop; uniform float nrK;')
          .replace('          void main(){', `          vec2 cuv(vec2 u){ return (u - crop.xy) / crop.zw; }
          vec3 pickN(sampler2D n, sampler2D l, sampler2D k, vec2 u, float z){
            vec3 c = texture2D(n, cuv(u)).rgb;
            if (useLid > 0.0 && (exact > 0.5 || !lidFront(k, u, z))) c = mix(c, texture2D(l, cuv(u)).rgb, useLid);
            return c;
          }
          void main(){`)
          .replace('vec3 c = k < 0.0 ? edge : mix(ca, cb, k);', `vec3 c = k < 0.0 ? edge : mix(ca, cb, k);
            if (nrK > 0.0 && k >= 0.0 && inside(cuv(ua)) && inside(cuv(ub))) c = mix(c, mix(pickN(na, nla, ka, ua, lz(mA, vW)), pickN(nb, nlb, kb, ub, lz(mB, vW)), k), nrK);`);
        NRMAT = new THREE.ShaderMaterial({ uniforms: { ...projU, ...LB, na: { value: null }, nb: { value: null }, nla: { value: null }, nlb: { value: null },
          crop: { value: new THREE.Vector4(0, 0, 1, 1) }, nrK: { value: 0 } }, vertexShader: STATIC.vertexShader, fragmentShader: fs, toneMapped: false });
        fetch('/deck/norec_meta.json').then(r => r.ok ? r.json() : null).then(m => {
          if (!m) return; const [x, y, w, h] = m.crop; NRMAT.uniforms.crop.value.set(x, 1 - y - h, w, h); NRMAT.userData.ok = true; }).catch(() => {});
      }
      const liveGroup = root => { const meshes = []; root?.traverse(n => { if (n.isMesh && n.userData.real && n !== label) meshes.push(n); }); return { meshes, on: false }; };
      for (const r of [...keyRoots, record, nodes['Slipmat']]) if (r) r.userData.live = liveGroup(r);
      // 照片裡不會動的零件 (只拿來投影照片、擋住後面)：合成一個網格一次畫完 (原本每格要畫 300 多次)
      // 原本的零件留著給滑鼠點 (圖層 1：鏡頭不畫，但點得到、上面的滑過亮光照樣畫)
      {
        const skip = new Set(); for (const r of [...keyRoots, record, nodes['Slipmat'], knob, ...spin.map(x => x.o || x)]) r?.traverse?.(n => skip.add(n));
        scene.updateMatrixWorld(true);
        const pos = [], idx = []; const v = new THREE.Vector3(); let base = 0;
        scene.traverse(o => {
          if (!o.isMesh || o.material !== STATIC || skip.has(o)) return;
          let vis = true; for (let p = o; p; p = p.parent) if (!p.visible) vis = false; if (!vis) return;
          const g = o.geometry, pa = g.attributes.position;
          for (let i = 0; i < pa.count; i++) { v.fromBufferAttribute(pa, i).applyMatrix4(o.matrixWorld); pos.push(v.x, v.y, v.z); }
          if (g.index) for (let i = 0; i < g.index.count; i++) idx.push(base + g.index.getX(i));
          else for (let i = 0; i < pa.count; i++) idx.push(base + i);
          base += pa.count; o.layers.set(1);
        });
        const mg = new THREE.BufferGeometry();
        mg.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); mg.setIndex(idx);
        const merged = new THREE.Mesh(mg, STATIC); merged.matrixAutoUpdate = false; merged.frustumCulled = false; merged.layers.enable(5); scene.add(merged);   // 圖層 5 = 會擋住唱臂的東西 (只畫深度)
      }
      // 先把會換成真材質的零件 (按鍵、唱片) 和即時畫的蓋子都編譯好：不然第一次按鍵、換唱片、開蓋子時才編譯，會卡一下
      {
        const groups = [...keyRoots, record, nodes['Slipmat']].map(r => r?.userData.live).filter(Boolean);
        for (const g of groups) for (const m of g.meshes) m.material = m.userData.real;
        const hidden = []; scene.traverse(o => { if (!o.visible) { hidden.push(o); o.visible = true; } });
        await compileSlow(renderer, scene, camera);
        for (const o of hidden) o.visible = false;
        for (const g of groups) for (const m of g.meshes) m.material = m.userData.photoMat || STATIC;
      }
      // 照片模式的影子只有唱臂、唱片、按鍵動的時候才重算 (每格都算很吃顯示卡)
      renderer.shadowMap.autoUpdate = false; renderer.shadowMap.needsUpdate = true;
      // 唱臂落在 (照片裡的) 唱片上的影子
      recShadow = new THREE.Mesh(new THREE.CircleGeometry(REC_R, 96), new THREE.ShadowMaterial({ opacity: 0.3 }));
      recShadow.rotation.x = -Math.PI / 2; recShadow.position.set(recC.x, recTop + 0.0004, recC.z); recShadow.receiveShadow = true; scene.add(recShadow);
      // 唱臂、唱頭落在 (照片裡的) 金屬面板上的影子：照片是拿掉唱臂拍的，沒有這一層唱頭停在架上時像浮在空中
      // 面板上緣在 8.0 cm (Blender 量的)；比唱片、轉盤低，被它們擋住的地方自然不會畫
      const plateShadow = new THREE.Mesh(new THREE.PlaneGeometry(ps.x * 0.97, ps.z * 0.97),
        new THREE.ShadowMaterial({ opacity: 0.3, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 }));
      plateShadow.rotation.x = -Math.PI / 2; plateShadow.position.set(pc.x, 0.0801, pc.z); plateShadow.receiveShadow = true; scene.add(plateShadow); plateShadowRef = plateShadow;
      dispMesh.material.blending = THREE.AdditiveBlending; dispMesh.material.transparent = true;
      ringMesh.material.blending = THREE.AdditiveBlending;
      ground.visible = false;
      // 燈光跟照片一致：左前方的主燈、晚上的暖色調
      // 照片裡最強的光是左邊的窗 (Blender: -1.7, 0.15, 1.05)，影子往右後方落
      sun.position.set(-1.7, 1.05, -0.15).normalize().multiplyScalar(2); sun.color.set(0xfff0dc);
      // 影子不用窗光算 (窗很大、光很軟，影子是一大片很淡的，不會是一條長長的硬影子)：
      // 另外一盞只負責影子的燈 (幾乎不發光) 從上方偏左前照下來 = 房間頂上的燈 + 柔光箱，唱頭、唱臂的影子落在正下方
      sun.castShadow = false;
      const shadowLight = new THREE.DirectionalLight(0xffffff, 0.0001);
      shadowLight.position.set(-0.3, 1.0, 0.25).normalize().multiplyScalar(2); shadowLight.castShadow = true;
      Object.assign(shadowLight.shadow.camera, { left: -0.4, right: 0.4, top: 0.4, bottom: -0.4, near: 0.5, far: 4 });
      shadowLight.shadow.mapSize.set(512, 512); shadowLight.shadow.bias = -0.0004; shadowLight.shadow.normalBias = 0.002;
      scene.add(shadowLight);
      rim.intensity = 0.5; scene.environmentIntensity = 0.45;
      // 金屬零件的反射：Blender 在唱臂位置拍的 360 度房間全景 (映出牆、檯燈、木櫃、燈箱)，蓋子開 / 關各一張
      // Blender 的全景跟 three.js 差 90 度 (材質的 envMapRotation 轉回來)；不要左右翻：在拍全景的位置放鏡面球，Blender 跟網頁逐格比對過
      // (以前左右翻了 → 金屬映出房間另一邊 (亮的窗、燈)，唱臂一片白、像塑膠)
      const pm2 = new THREE.PMREMGenerator(renderer);
      const loadEnv = url => new RGBELoader().loadAsync(url).then(async t => {
        t.mapping = THREE.EquirectangularReflectionMapping; t.needsUpdate = true;
        const r = await envReady(pm2, renderer, t); t.dispose(); return r;
      }).catch(() => null);
      const envOf = async L => mood.spec.mix.length ? envReady(pm2, renderer, await moodEnv(mood.spec, L)) : loadEnv(`/deck/room_env_${L}.hdr`);
      roomEnvs = { open: await envOf('open').catch(() => null), closed: await envOf('closed').catch(() => null) };
      pm2.dispose();
      if (roomEnvs.open) {
        scene.environment = roomEnvs[lidOpen ? 'open' : 'closed'] || roomEnvs.open;
        setArmSH(lidOpen ? 'open' : 'closed');
        // 即時畫的黑膠 (換唱片時) 跟照片裡的黑膠對過：照片裡是半亮面、反射壓低 (Blender: 粗糙度 0.3、反射 0.3、沿溝紋的各向異性)
        const recN = record.getObjectByName('Record'), recM = recN?.userData.real || recN?.material;   // 平常是照片材質，真的材質收在 userData.real
        if (recM?.isMeshStandardMaterial) { recM.color.setHex(0x0c0a09); recM.roughness = 0.4; recM.clearcoat = 0.15; recM.specularIntensity = 0.3;
          recM.envMap = scene.environment; recM.envMapRotation.set(0, Math.PI / 2, 0); recM.envMapIntensity = lidOpen ? 0.4 : 1.0; recM.userData.envFollow = true; }   // 關蓋的全景是在蓋子裡拍的，比較暗，要多一點
        // 唱臂：照 Blender 的物理設定畫 (光、色調都跟照片同一套)，每一項都跟 Blender 同角度、同姿勢光追的參考圖逐點對過：
        //  · 光：只用 Blender 在唱臂位置拍的 360 度房間全景 (含「反射看得到」的燈)，強度 1；three.js 自己的平行光不加 (armDK = 0)
        //  · 色調：Blender 的 AgX + Medium High Contrast 整條 LUT (AGX)
        //  · 材質：Blender 的數值 (粗糙度取 Blender 雜訊範圍的平均)；各向異性換算：Cycles alpha_x = a/√(1-0.9k)、alpha_y = a·√(1-0.9k)
        //    → three.js 粗糙度 = √alpha_y、各向異性 = √((alpha_x - alpha_y)/(1 - alpha_y))  (直接填 0.85 會把反射拉成一大片白)
        //  · three.js 的「金屬多重散射補償」拿整個全景的平均亮度均勻加上去：這個房間有幾盞很亮的燈 → 整支唱臂蒙一層灰 (暗處 73 vs Blender 7)；
        //    Cycles 是照方向算的，不會這樣 → 唱臂拿掉這一項
        const cyc = (r, k) => { const a = r * r, q = Math.sqrt(1 - 0.9 * k), ax = a / q, ay = a * q; return [Math.sqrt(ay), Math.sqrt(Math.max(0, (ax - ay) / (1 - ay)))]; };
        const [alR, alK] = cyc(0.45, 0.5);   // TT Brushed Aluminium：粗糙度平均約 0.25，但還疊了 3000 倍的細凹凸 (比一個像素還細 = 等於更粗糙)；跟 Blender 對過，配重正面 0.45 / 0.5 最像
        const msChunk = THREE.ShaderChunk.lights_physical_pars_fragment.replace('reflectedLight.indirectSpecular += multiScattering * cosineWeightedIrradiance;', '');
        const armK = sh => { sh.uniforms.armDK = ARM_U.dk; sh.uniforms.armC = ARM_U.c; sh.uniforms.armSH = ARM_U.sh; sh.uniforms.agxLut = AGX.lut; sh.uniforms.agxOn = AGX.on;
          sh.fragmentShader = 'uniform float armDK, armC; uniform vec3 armSH[9];\n' + AGX_GLSL + '\nvec3 armIrr(vec3 n){ return max(vec3(0.0), armSH[0]*0.282095 + armSH[1]*(0.488603*n.y) + armSH[2]*(0.488603*n.z) + armSH[3]*(0.488603*n.x) + armSH[4]*(1.092548*n.x*n.y) + armSH[5]*(1.092548*n.y*n.z) + armSH[6]*(0.315392*(3.0*n.z*n.z-1.0)) + armSH[7]*(1.092548*n.x*n.z) + armSH[8]*(0.546274*(n.x*n.x-n.y*n.y))); }' + '\n' + sh.fragmentShader
            .replace('#include <lights_physical_pars_fragment>', msChunk)
            .replace('#include <lights_fragment_end>', 'iblIrradiance = armIrr(inverseTransformDirection(geometryNormal, viewMatrix));\n#include <lights_fragment_end>')
            .replace('#include <aomap_fragment>', '#include <aomap_fragment>\nreflectedLight.directDiffuse *= armDK; reflectedLight.directSpecular *= armDK;')
            .replace('#include <tonemapping_fragment>', 'gl_FragColor.rgb = 0.18 * pow(max(gl_FragColor.rgb, vec3(1e-6)) / 0.18, vec3(armC));\n#if defined( TONE_MAPPING )\ngl_FragColor.rgb = agxOn > 0.5 ? agxDec(agxBlender(gl_FragColor.rgb)) : toneMapping(gl_FragColor.rgb);\n#endif'); };
        const armDone = new Map(); armMats.length = 0;
        swing.traverse(n => { if (!n.isMesh || !n.material?.isMeshPhysicalMaterial) return;
          let m = n.material;
          const cw = n.name === 'Counterweight' || n.name === 'Collar_Lock_Ring', cap = n.name === 'Gimbal_Cap';
          if (cw) { if (!armDone.has('cw')) armDone.set('cw', m.clone()); m = n.material = armDone.get('cw'); }
          if (cap) m = n.material = m.clone();
          if (armDone.get(m.uuid)) return; armDone.set(m.uuid, true);
          const al = cw || cap || m.metalness === 1 && m.anisotropy > 0 || Math.abs(m.roughness - 0.28) < 1e-3 && m.metalness === 1;
          if (al) { m.color.setRGB(0.8, 0.8, 0.82); m.metalness = 1; m.roughness = alR; m.anisotropy = alK; }   // 拉絲鋁 (配重、萬向節蓋、唱頭上蓋…)
          else if (n.name === 'Arm_Tube' || /^Cart_Screw_\d$/.test(n.name) || n.name === 'Cue_Lever') { m.color.setRGB(0.92, 0.92, 0.93); m.metalness = 1; m.roughness = 0.1; m.anisotropy = 0; }   // TT Chrome：0.03 + 0~0.14
          else if (n.name === 'Stylus_Housing' || n.name === 'Stylus_Grip') { m.color.setRGB(0.55, 0.02, 0.04); m.metalness = 0; m.roughness = 0.345; m.clearcoat = 0.5; m.clearcoatRoughness = 0.03; m.specularIntensity = 1; }
          else if (n.name === 'Headshell' || n.name === 'Cartridge') { m.color.setRGB(0.018, 0.018, 0.02); m.metalness = 0; m.roughness = 0.345; m.clearcoat = 0.3; m.clearcoatRoughness = 0.03; m.specularIntensity = 1; }   // 亮面黑塑膠：0.22 + 0~0.25
          else if (/^(Counterweight_Band|Headshell_Slot_\d)$/.test(n.name)) { m.color.setRGB(0.02, 0.02, 0.02); m.metalness = 0; m.roughness = 0.85; }   // 橡膠
          else if (m.color.r < 0.06 && m.metalness < 0.5 && !/^Cart_Wire/.test(n.name)) { m.color.setRGB(0.03, 0.03, 0.032); m.metalness = 0.2; m.roughness = 0.56; m.anisotropy = 0; m.clearcoat = 0; }   // TT Black Matte
          m.envMapIntensity = 1;
          m.envMap = scene.environment; m.envMapRotation.set(0, Math.PI / 2, 0); armMats.push(m);
          m.onBeforeCompile = armK; m.customProgramCacheKey = () => 'armK'; m.needsUpdate = true; });
        // 拉絲鋁：Blender 用「繞零件自己的 Z 軸一圈一圈」的刷紋 (切線 = 徑向)；three.js 預設從 UV 推方向，平的端面會映出一整片怪顏色
        // → 照 Blender 算每個頂點的切線 (Blender 的 Z = glTF 的 Y)
        swing.traverse(o => { if (!o.isMesh || !(o.material?.anisotropy > 0) || o.geometry.attributes.tangent) return;
          const pa = o.geometry.attributes.position, t = new Float32Array(pa.count * 4);
          for (let i = 0; i < pa.count; i++) { const x = pa.getX(i), z = pa.getZ(i), l = Math.hypot(x, z);
            t.set(l > 1e-7 ? [z / l, 0, -x / l, 1] : [1, 0, 0, 1], i * 4); }
          o.geometry.setAttribute('tangent', new THREE.BufferAttribute(t, 4)); });
        if (lidRefl) { lidRefl.envMap = scene.environment; lidRefl.envMapRotation.set(0, Math.PI / 2, 0); lidRefl.envMapIntensity = LID_REFL[lidOpen ? 1 : 0]; }
        scene.environmentRotation.set(0, Math.PI / 2, 0); scene.environmentIntensity = ROOM_ENV;
        sun.intensity = ROOM_SUN; hemi.intensity = 0; rim.intensity = 0;   // 燈都在全景裡了；不要主題色的光 (真的房間裡沒有紫光)
      }
      // 蓋子關上時：歌詞像投影機一樣投在後面的牆上 (牆在 Blender 的 y = 0.42)
      wallCv = canvasTex(2048, 1024);
      wallLyric = new THREE.Mesh(new THREE.PlaneGeometry(0.72, 0.36),
        new THREE.MeshBasicMaterial({ map: wallCv.t, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false }));
      wallLyric.position.set(0, 0.345, -0.417); wallLyric.renderOrder = 6; scene.add(wallLyric);   // 往下一點：窄長視窗上方不會切到歌名
      // 照片畫在最底層：一個貼滿照片範圍的方塊，兩張照片依角度混合
      const bgMat = new THREE.ShaderMaterial({
        uniforms: { a: { value: null }, b: { value: null }, w: { value: 0 }, edge: { value: new THREE.Color(0x1a1512) }, fade: { value: new THREE.Vector4() }, rect: { value: new THREE.Vector4(0, 0, 1, 1) } },
        vertexShader: 'void main(){ gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
        fragmentShader: `uniform sampler2D a, b; uniform float w; uniform vec3 edge; uniform vec4 fade, rect;
          // 視窗比照片寬 / 高時，照片外面：把照片最邊緣那排往外延伸 (牆往上、桌面往下)，沿著邊緣模糊，越遠暗一點
          vec3 ext(sampler2D A, sampler2D B, float w, vec2 v){
            vec2 c = clamp(v, 0.0, 1.0), d = v - c; float far = length(d);
            vec2 along = abs(d.x) > abs(d.y) ? vec2(0.0, 1.0) : vec2(1.0, 0.0);
            float spread = 0.01 + far * 0.25; vec3 sum = vec3(0.0);
            for (int i = -3; i <= 3; i++) { vec2 u = clamp(c + along * spread * float(i) / 3.0, 0.0, 1.0); sum += mix(texture2D(A, u).rgb, texture2D(B, u).rgb, w); }
            return sum / 7.0 * (1.0 - 0.22 * smoothstep(0.0, 1.0, far));
          }
          // 照片裡靠邊的一小段也慢慢換成模糊的版本，接縫才看不出來 (只在有往外延伸的那兩邊)
          float edgeK(vec2 v, vec4 fd){
            float k = 1.0;
            if (fd.x > 0.0) k = min(k, smoothstep(0.0, 0.08, min(v.x, 1.0 - v.x)));
            if (fd.y > 0.0) k = min(k, smoothstep(0.0, 0.08, min(v.y, 1.0 - v.y)));
            return k;
          }
          void main(){
            vec2 v = (gl_FragCoord.xy - rect.xy) / rect.zw;
            vec3 c = (v.x < 0.0 || v.y < 0.0 || v.x > 1.0 || v.y > 1.0) ? ext(a, b, w, v) : mix(texture2D(a, v).rgb, texture2D(b, v).rgb, w);
            float ek = edgeK(v, fade); if (ek < 1.0) c = mix(ext(a, b, w, v), c, ek);
            gl_FragColor = vec4(c, 1.0);
            #include <colorspace_fragment>
          }`,
        depthTest: false, depthWrite: false, toneMapped: false });
      const bgQuad = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), bgMat);
      const bgScene = new THREE.Scene(); bgScene.add(bgQuad);
      const bgCam = new THREE.OrthographicCamera(0, 1, 0, -1, -1, 1);
      renderer.autoClear = false;
      const F = meta.frames, c = (F.length - 1) / 2;
      photo = { meta, center: c, step: F[1].az - F[0].az, f: c, lidSet: lidOpen ? 'open' : 'closed', bgMat, bgQuad, bgScene, bgCam, cache: new Map(), lo: new Map(), loq: [], loBusy: 0, nr: new Map(), na: new Map(), naLo: new Map(), naLoBusy: 0, projU, vp: [], cams: [], masks, upq: [] };
      // 照片的解析度：照視窗實際顯示的大小 (視窗改大小時 resize 會再調)；原圖 3072 px，視窗不大時解碼、上傳都省很多，左右轉才跟得上
      const vw = Math.max(innerWidth || 0, 800) * (devicePixelRatio || 1) * (PERF().game ? 1 : 1.5);
      photo.texW = Math.min(meta.w, Math.max(1280, Math.ceil(vw / (meta.core?.[0] || 1) / 160) * 160)); photo.gen = 0;
      photo.keep = photo.texW <= 1600 ? 8 : photo.texW <= 2400 ? 6 : 5;
      {
        const pc = new THREE.PerspectiveCamera(meta.vfov, meta.w / meta.h, camera.near, camera.far), T = new THREE.Vector3(...meta.target);
        for (let j = 0; j < F.length; j++) {
          const az = (j - c) * photo.step;
          pc.position.set(T.x + meta.dist * Math.cos(meta.el) * Math.sin(az), T.y + meta.dist * Math.sin(meta.el), T.z + meta.dist * Math.cos(meta.el) * Math.cos(az));
          pc.lookAt(T); pc.updateMatrixWorld(); pc.updateProjectionMatrix();
          photo.vp.push(new THREE.Matrix4().multiplyMatrices(pc.projectionMatrix, pc.matrixWorldInverse));
          photo.cams.push(pc.clone());
        }
      }
      // 第一張照片先載好再開始
      const i = Math.round(c);
      await Promise.all([needPhoto(renderer, photo, 'none', i).p, needPhoto(renderer, photo, 'none', i + 1).p,
        needPhoto(renderer, photo, photo.lidSet, i).p, needPhoto(renderer, photo, photo.lidSet, i + 1).p]);
      for (const e of photo.upq.splice(0)) uploadPhoto(renderer, photo, e);   // 第一次：直接全部上傳
      // 照片四周的顏色：視窗比例跟照片不同時，空出來的地方用這個顏色接起來
      const e0 = photo.cache.get(photo.lidSet + i);
      if (e0?.tex?.image instanceof ImageBitmap) {   // 傳進顯示卡後原圖就放掉了：沒有圖就用預設的顏色
        const cv = document.createElement('canvas'); cv.width = 32; cv.height = 20;
        const g = cv.getContext('2d'); g.drawImage(e0.tex.image, 0, 0, 32, 20); const d = g.getImageData(0, 0, 32, 20).data;
        let r = 0, gg = 0, bb = 0, n = 0;
        for (let y = 0; y < 20; y++) for (let x = 0; x < 32; x++) if (x === 0 || y === 0 || x === 31 || y === 19) { const k = (y * 32 + x) * 4; r += d[k]; gg += d[k + 1]; bb += d[k + 2]; n++; }
        photo.bgMat.uniforms.edge.value.setRGB(r / n / 255, gg / n / 255, bb / n / 255, THREE.SRGBColorSpace);
        projU.edge.value.copy(photo.bgMat.uniforms.edge.value);
        photo.edgeCss = `rgb(${r / n | 0},${gg / n | 0},${bb / n | 0})`;
      }
    }
  }

  // 升降桿：繞著底座轉 (抬起唱臂時扳上來)
  let cue = null;
  if (nodes['Cue Lever'] && nodes['Cue Base']) {
    // 桿子從底座往前伸：在底座那一端裝一個轉軸，桿子 + 圓頭一起繞它扳上來
    const lv = nodes['Cue Lever'], kb = nodes['Cue Knob'], lb = new THREE.Box3().setFromObject(lv);
    const hub = new THREE.Group(); hub.position.set((lb.min.x + lb.max.x) / 2, lb.min.y + 0.003, lb.min.z + 0.003);
    scene.add(hub); hub.updateMatrixWorld(true); hub.attach(lv); if (kb) hub.attach(kb);
    cue = { o: hub, q0: hub.quaternion.clone(), ax: new THREE.Vector3(1, 0, 0), ang: -0.38 };
  }
  // 唱臂收好、躺在托槽上 (暫停時大部分時間都是這樣)：用照片裡 Blender 光線追蹤渲的唱臂 —— 即時畫的金屬再怎麼調都看得出是 CG；
  // 唱臂一動 (抬起、拖曳、播放) 才換成即時畫，同時照片裡那一塊換成「沒有唱臂」的版本 (noarm_*.avif)
  let armBake = null;
  if (photo) {
    const meshes = [];
    for (const r of [swing, nodes['Cue Lever'], nodes['Cue Knob']]) r?.traverse(n => { if (n.isMesh) meshes.push(n); });
    armBake = { meshes, real: meshes.map(n => n.material), on: false, ok: false, shadow: plateShadowRef };
    // 圖層：0 = 一般，(1 = 只給滑鼠點的零件，鏡頭不畫)，3 = 即時畫的唱臂 (另外畫、加上鏡頭景深再疊回來)，4 = 蓋子 (要疊在唱臂上面)
    for (const n of meshes) n.layers.set(3);
    for (const o of [...lidParts, ...tints, lyric]) o.layers.set(4);   // 蓋子上的歌詞跟蓋子同一層：留在圖層 0 會先畫、再被蓋子的煙燻色蓋掉 → 一轉動歌詞就幾乎看不見
    for (const t of tints) if (t.userData.mode === 'bake') t.layers.enable(6);
    camera.layers.enable(3); camera.layers.enable(4);
    scene.traverse(o => { if (o.isLight && o.shadow) o.shadow.camera.layers.enable(3); });
    fetch('/deck/noarm_meta.json').then(r => r.ok ? r.json() : null).then(m => {
      if (!m) return; const [x, y, w, h] = m.crop; photo.projU.xcrop.value.set(x, 1 - y - h, w, h); armBake.ok = true; kick(); }).catch(() => {});
  }

  // 鏡頭繞著整台 (含打開的蓋子) 的中心轉
  const target = photo ? new THREE.Vector3(...photo.meta.target) : new THREE.Vector3(pc.x, pb.max.y + 0.134, pc.z - 0.03);

  return { wrap, canvas, tip, renderer, scene, camera, spin, pivot, swing, pivotQ0, swingQ0, restDrop, label, box, hemi, rim, diamond,
           nrMeshes: spin.filter(x => x.o !== record).flatMap(x => { const a = []; x.o.traverse(n => { if (n.isMesh) a.push(n); }); return a; }),
           record, recWorld0, recMats, armMats, armBake, armU: ARM_U, agx: AGX, recO: 1, recC, recTop, table, pivotW, armY, mats, photo,
           lidCv, dispCv, ringCv, knob, knobCtrl, ctrls, target, hinge, hingeQ0, lidParts, lidPanels: lidRefl0, tints, lidCtrl, roomEnvs, lidRefl,
           lid: { open: lidOpen, k: lidOpen ? 1 : 0 }, cue, wallLyric, wallCv, recShadow, mark, lyric, slipmat: nodes['Slipmat'], hover: null,
           ang: 0, vel: 0, armA: PARK, lift: 1, t: performance.now(), raf: 0, active: true, playing: false,
           drag: null, press: null, orbit: null, knobDrag: null, swap: null, songKey: '', accent: '', accentColor: null,
           lyr: { key: '', lines: [], synced: false, idx: -1, pos: 0, title: '', artist: '', dirty: true },
           dispKey: '', vol: null, view: { ...VIEW0, taz: VIEW0.az, tel: VIEW0.el, tzoom: 1 }, artKey: '' };
}
// 預設從正前方稍微往下看 (跟照片同一個角度)
const VIEW0 = { az: 0, el: THREE.MathUtils.degToRad(17), zoom: 1 };
// 哪一種畫法：live = 全部即時 (可 360 度轉)；photo = 正面照片 + 即時疊上會動的；look = 多角度照片，滑鼠左右移動就跟著轉
const MODE = new URLSearchParams(location.search).get('deck') || window.deckMode || 'look';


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

// ── 換歌接力：後面那張封套露出多少。換歌後前面那張換成同一張封面，後面這張就縮回去 ──
function stepNext(s, dt, calm) {
  const n = window.hummiNext, st = s.next || (s.next = { k: 0, url: '' });
  if (n && n.url !== st.url && !s.swap) {
    const N = Math.min(1024, Math.max(256, n.img.naturalWidth)), cv = document.createElement('canvas'); cv.width = cv.height = N;
    cv.getContext('2d').drawImage(n.img, 0, 0, N, N);
    nextU.cover.value?.dispose();
    const tex = new THREE.CanvasTexture(cv); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8;
    nextU.cover.value = tex; st.url = n.url; st.k = 0;
  }
  // 換歌了：等前面那張換成新封面 (swap 進到 in) 才縮回去，看起來就是後面那張往前補上
  const k0 = st.k, want = n && n.url === st.url ? n.k : (s.swap && s.swap.phase !== 'in' ? st.k : 0);
  st.k = calm ? 0 : st.k + (want - st.k) * Math.min(1, dt * (want < st.k ? 4 : 6)); if (Math.abs(want - st.k) < 0.002) st.k = want;
  const on = st.k > 0.002; nextU.peek.value = st.k * NEXT_PEEK;
  if (on) nextSl.position.copy(nextSl.userData.up).multiplyScalar(st.k * NEXT_PEEK).y -= 0.006;   // 離牆 6 mm 以上，不會插進牆裡 (被前面那張擋住的部分在 shader 裡就不畫了)
  nextU.off.value.copy(nextSl.position); nextSl.visible = on;
  if (!on && !n && nextU.cover.value && !s.swap) { nextU.cover.value.dispose(); nextU.cover.value = null; st.url = ''; }
  if (k0 !== st.k || want !== st.k) s.full = true;
}
const NEXT_PEEK = 0.24;   // 最多露出封套高度的幾成

// ── 封面 → 唱片標籤 ──
function setArt(s, force) {
  if (s.swap && s.swap.phase === 'out' && !force) return;   // 換歌中：舊唱片拿走後才換標籤
  const img = document.getElementById('cover');
  if (s.artKey && img && !img.complete) return;   // 新封面還在下載：先留著舊的 (不閃一下空白標籤)，載好會再叫一次
  const key = img && img.complete && img.naturalWidth > 2 ? img.src : '';
  if (key === s.artKey) return;
  s.artKey = key;
  const m = s.label.material;
  if (m.map) { m.map.dispose(); m.map = null; }
  if (key) {
    // 先畫到 canvas 再上傳：直接拿 <img> 上傳有時會失敗 (WebGL INVALID_OPERATION)，標籤變成一片黑
    // 封面也印在靠牆的封套上 (畫面上很大)：用原圖的解析度 (最多 1024)，不然封套上的圖是糊的
    const N = Math.min(1024, Math.max(512, img.naturalWidth));
    const cv = document.createElement('canvas'); cv.width = cv.height = N;
    const g2 = cv.getContext('2d', CPU2D); g2.imageSmoothingQuality = 'high'; g2.drawImage(img, 0, 0, N, N);
    const tex = new THREE.CanvasTexture(cv);
    tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8;
    m.map = tex; MS.cover = lampFromCover(cv);
  } else MS.cover = null;
  labelTint(s);
  m.needsUpdate = true;
  if (sleeveU) { sleeveU.cover.value = m.map; const on = m.map ? 'true' : 'false'; if (sleeveFront.defines.COVER_ON !== on) { sleeveFront.defines.COVER_ON = on; sleeveFront.needsUpdate = true; } }
  kick();
}

// ── 主題色：補光、輪廓光、蓋子上的歌詞、顯示窗、音量燈、電源燈 ──
function readAccent() {
  const probe = document.createElement('i');
  probe.style.cssText = 'position:absolute;visibility:hidden;color:var(--accent)';
  document.body.appendChild(probe);
  const c = getComputedStyle(probe).color; probe.remove();
  return c;
}
const accentHex = s => s.accentColor ? '#' + s.accentColor.getHexString(THREE.SRGBColorSpace) : '#b9a6ff';
function applyAccent(s) {
  const css = readAccent();
  if (css === s.accent) return;
  s.accent = css;
  const m = css.match(/[\d.]+/g); if (!m) return;
  const a = new THREE.Color().setRGB(m[0] / 255, m[1] / 255, m[2] / 255, THREE.SRGBColorSpace);
  s.accentColor = a;
  s.hemi.color.set(0xf4f6ff).lerp(a, 0.3);
  s.rim.color.copy(a);
  s.mats['TT LED'].emissive.copy(a);
  s.lyr.dirty = true; s.dispKey = ''; s.vol = -1;
  drawDisplay(s); drawVolume(s);
  kick();
}

// ── 歌詞：兩種樣子 ──
//   lid  = 蓋子內側貼了一層透明投影膜 (像透明螢幕)：字是膜發出來的光，膜本身有一點點霧 (亮的時候看得出有一片膜)
//   wall = 蓋子關上時，投影機投在後面的牆上：光照到牆才看得到，所以字帶著牆的顏色；中間亮四周暗、對焦有一點點柔
function drawLyrics(s, cv, style) {
  const L = s.lyr, { c, t } = cv, W = c.width, H = c.height; let g = cv.g;
  const key = JSON.stringify([L.title, L.artist, uiFont(), document.fonts.check(`600 20px ${uiFont()}`, `${L.title}${L.artist}`), L.synced && !!L.lines.length || [accentHex(s), L.lines.length]]);   // 有時間軸的歌：底圖只有歌名，換顏色不用重畫
  if (cv.key === key) return; cv.key = key;
  g.clearRect(0, 0, W, H);
  if (s.drew && s.renderer.properties.get(t).__webglTexture) cv.row = 0; else { t.needsUpdate = true; cv.row = null; }
  const font = uiFont(), col = accentHex(s), wall = style === 'wall', pad = W * (wall ? 0.1 : 0.07);
  const fit = (text, size, weight, maxW) => {
    g.font = `${weight} ${size}px ${font}`;
    const w = g.measureText(text).width;
    if (w > maxW) { size *= maxW / w; g.font = `${weight} ${size}px ${font}`; }
    return size;
  };
  g.textAlign = 'center'; g.textBaseline = 'middle';
  if (wall) {
    // 投影機：黑色也不是全黑，牆上看得到投出來的那一塊長方形 (很淡)；投影機放得比較低 → 上寬下窄 (梯形)
    // 中間亮、四角暗一點；邊緣有一點點失焦
    const tw = W * 0.86, bw = W * 0.8, y0 = H * 0.06, y1 = H * 0.94;
    const q = 8, m = document.createElement('canvas'); m.width = W / q; m.height = H / q; const o = g; g = m.getContext('2d', CPU2D); g.scale(1 / q, 1 / q);
    g.filter = `blur(${36 / q}px)`;   // 邊緣要軟：晚上牆暗，硬邊看起來像破圖 (反正是糊的，用 1/8 大小算再放大，快很多)
    g.beginPath(); g.moveTo((W - tw) / 2, y0); g.lineTo((W + tw) / 2, y0); g.lineTo((W + bw) / 2, y1); g.lineTo((W - bw) / 2, y1); g.closePath();
    const sy = H / W, rg = g.createRadialGradient(W / 2, H / 2, 0, W / 2, H / 2, W * 0.5);
    rg.addColorStop(0, 'rgba(235,240,255,0.032)'); rg.addColorStop(1, 'rgba(235,240,255,0.014)');
    g.fillStyle = rg; g.fill(); g = o; g.imageSmoothingQuality = 'high'; g.drawImage(m, 0, 0, W, H);
    g.filter = 'blur(1px)';   // 投在灰泥牆上的字：比螢幕上的軟一點
  } else {
    // 投影膜：沒有邊框，四邊柔柔地淡掉；膜被自己的光微微照亮 (像透明螢幕亮著時的那層霧)
    const fx = W * 0.05, fy = H * 0.05, lg = g.createLinearGradient(0, 0, 0, H);
    lg.addColorStop(0, 'rgba(255,248,240,0)'); lg.addColorStop(fy / H, 'rgba(255,248,240,0.022)'); lg.addColorStop(1 - fy / H, 'rgba(255,248,240,0.022)'); lg.addColorStop(1, 'rgba(255,248,240,0)');
    g.fillStyle = lg; g.fillRect(fx, 0, W - fx * 2, H);
    // 左右兩邊：一條條越來越淡 (左右也柔柔地淡掉，沒有邊線)
    g.fillStyle = lg;
    for (const left of [true, false]) for (let i = 0; i < 24; i++) { g.globalAlpha = left ? i / 24 : 1 - i / 24; g.fillRect(left ? fx * i / 24 : W - fx + fx * i / 24, 0, fx / 24 + 1, H); }
    g.globalAlpha = 1;
  }
  if (L.title) {
    g.shadowBlur = 0; g.fillStyle = wall ? 'rgba(255,240,225,0.5)' : 'rgba(255,255,255,0.42)';
    const head = L.artist ? `${L.title}  ·  ${L.artist}` : L.title;
    fit(head, H * (wall ? 0.06 : 0.045), 600, W - pad * 2);
    g.fillText(head, W / 2, H * (wall ? 0.1 : 0.115));   // 蓋子：再往上會被蓋子前緣的折線切過去
  }
  if (!L.synced || !L.lines.length) {
    const big = L.title || '等待播放…';
    g.fillStyle = col; g.shadowColor = col; g.shadowBlur = H * 0.02;
    fit(big, H * (wall ? 0.14 : 0.1), 700, W - pad * 2); g.fillText(big, W / 2, H * 0.4);
    if (L.title) {
      const sub = L.lines.length ? '這首的歌詞沒有時間軸' : '找不到這首的歌詞';
      g.shadowBlur = 0; g.fillStyle = 'rgba(255,255,255,0.4)';
      fit(sub, H * (wall ? 0.055 : 0.04), 500, W - pad * 2); g.fillText(sub, W / 2, H * 0.55);
    }
    g.filter = 'none';
    return;
  }
  g.globalAlpha = 1; g.shadowBlur = 0; g.filter = 'none';
}
// 底圖一次傳進顯示卡要 30 毫秒 → 切成一條一條，一格傳一條 (歌名整行在第一條裡，不會看到半個字)
function pumpStrip(s) {
  for (const cv of [s.lidCv, s.wallCv]) {
    if (!cv || cv.row == null) continue; if (!gpuFree(s)) return true;
    const R = s.renderer, gl = R.getContext(), W = cv.c.width, H = cv.c.height, h = Math.min(256, H - cv.row), k = pumpStrip.cv ||= document.createElement('canvas');
    if (k.width !== W || k.height !== h) { k.width = W; k.height = h; } const g = k.getContext('2d', CPU2D); g.clearRect(0, 0, W, h); g.drawImage(cv.c, 0, -cv.row);
    R.state.activeTexture(gl.TEXTURE0); R.state.bindTexture(gl.TEXTURE_2D, R.properties.get(cv.t).__webglTexture);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); gl.pixelStorei(gl.UNPACK_ALIGNMENT, 4); gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, H - cv.row - h, gl.RGBA, gl.UNSIGNED_BYTE, k);
    cv.row += h; if (cv.row >= H) cv.row = null; gl.generateMipmap(gl.TEXTURE_2D); R.state.unbindTexture(); return true;
  }
  return false;
}
function mixHex(a, b, t) {   // 兩個顏色 (#rrggbb 或 rgb()) 混合
  const p = c => { const cv = mixHex.cv || (mixHex.cv = document.createElement('canvas').getContext('2d', CPU2D)); cv.fillStyle = c; const v = cv.fillStyle;
    return v[0] === '#' ? [1, 3, 5].map(i => parseInt(v.slice(i, i + 2), 16)) : v.match(/\d+/g).slice(0, 3).map(Number); };
  const x = p(a), y = p(b); return `rgb(${x.map((v, i) => Math.round(v + (y[i] - v) * t)).join(',')})`;
}
function drawLid(s) {
  // 背景 + 歌名：換歌、換顏色時才畫 (兩張都畫好，開關蓋子時不用重畫)
  drawLyrics(s, s.lidCv, 'lid');
  s.wallDue = !!s.wallCv;   // 兩張都很大：牆上那張下一格再畫，不要擠在同一格
  for (const st of ['lid', 'wall']) clearLines(s, st);
}

// ── 歌詞每一句是一片小圖 (只在出現時畫一次)；捲動只改位置、大小、透明度 ──
// 原本每格重畫整張 2048 px 的大圖再上傳顯示卡，一格要 20~35 ms，換句時會掉格
const WALL_TINT = new THREE.Color(1.0, 0.825, 0.675);   // 牆的顏色 (Blender 牆的材質 0.2 / 0.165 / 0.135 的比例)：投影的白光照在牆上看到的就是這個顏色
const LINE = {
  lid: { W: 2048, H: Math.round(2048 * 0.344 / 0.444), pw: 0.444, cy: 0.43, lh: 0.105, base: 0.07, up: 2.6, down: 3.6, pad: 0.07 },
  wall: { W: 2048, H: 1024, pw: 0.72, cy: 0.52, lh: 0.17, base: 0.115, up: 1.6, down: 1.6, pad: 0.1 },
};
function lineTex(s, st, text, cur) {
  const P = LINE[st], wall = st === 'wall', W = P.W, H = P.H, base = P.base * H;   // 兩種 (目前 / 其他句) 同樣大小畫，縮放才對得齊
  const h = Math.ceil(base * 1.7), c = document.createElement('canvas'); c.width = W; c.height = h;
  const g = c.getContext('2d', CPU2D), col = accentHex(s), font = uiFont(), maxW = W - P.pad * W * 2, y = h / 2;
  g.textAlign = 'center'; g.textBaseline = 'middle';
  g.font = `700 ${base}px ${font}`; const tw = g.measureText(text).width; let size = base;
  if (tw > maxW) { size *= maxW / tw; g.font = `700 ${size}px ${font}`; }
  if (wall) g.filter = 'blur(0.6px)';   // 投影機的對焦不會像螢幕那麼銳利
  else {
    // 字做在壓克力裡：壓克力背面再反射一次 → 字的下方有一個很淡、稍微錯開的影子 (厚度造成的雙影)
    g.save(); g.filter = 'blur(1.5px)'; g.globalAlpha = 0.13; g.fillStyle = cur ? mixHex(col, '#ffffff', 0.6) : '#ffffff';
    g.fillText(text, W / 2 + base * 0.02, y + base * 0.07); g.restore();
  }
  if (cur) {
    // 牆上：白光 (顏色由牆決定，見 WALL_TINT)，鏡頭的散光讓字周圍有一點點光暈
    if (wall) { g.fillStyle = '#ffffff'; g.shadowColor = 'rgba(255,255,255,0.16)'; g.shadowBlur = H * 0.01; g.fillText(text, W / 2, y); }
    else {
      // 目前這句：近白色的字 + 一圈很淡的主題色光 (主題色很深時也看得清楚，不會糊成一團)
      const glow = mixHex(col, '#ffffff', 0.35);
      g.fillStyle = glow; g.shadowColor = glow; g.shadowBlur = H * 0.008; g.globalAlpha = 0.4; g.fillText(text, W / 2, y);
      g.shadowBlur = 0; g.globalAlpha = 1; g.fillStyle = mixHex(col, '#ffffff', 0.85); g.fillText(text, W / 2, y);
    }
  } else { g.fillStyle = '#ffffff'; g.fillText(text, W / 2, y); }
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  return { t, h, size };
}
// 上一格交代的事顯示卡做完了沒：還沒做完又送大圖，會停下來等它 (剛打開時最明顯)
function gpuFree(s) {
  const gl = s.renderer.getContext(), f = s.upF; if (f && gl.getSyncParameter(f, gl.SYNC_STATUS) !== gl.SIGNALED && performance.now() - s.upAt < 300) return false;
  if (f) gl.deleteSync(f); s.upF = null; return true;
}
function upMark(s) { const gl = s.renderer.getContext(); if (s.upF) return; s.upF = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0); s.upAt = performance.now(); gl.flush(); }
function clearLines(s, st) {
  const pool = (s.lines ||= {})[st]; if (!pool) return;
  for (const e of pool.values()) for (const m of [e.cur, e.norm]) { m.removeFromParent(); m.material.map.dispose(); m.material.dispose(); m.geometry.dispose(); }
  pool.clear();
}
function updateLines(s, st, parent) {
  const pool = ((s.lines ||= {})[st] ||= new Map()), L = s.lyr, P = LINE[st], wall = st === 'wall';
  const po = parent.material.opacity, show = L.synced && L.lines.length && po > 0.001;
  const want = new Set();
  if (show) for (let i = Math.max(0, Math.floor(L.pos - P.up)); i <= Math.min(L.lines.length - 1, Math.ceil(L.pos + P.down)); i++) want.add(i);
  for (const [i, e] of pool) if (!want.has(i)) { for (const m of [e.cur, e.norm]) { m.removeFromParent(); m.material.map.dispose(); m.material.dispose(); m.geometry.dispose(); } pool.delete(i); }
  const ph = P.pw * P.H / P.W; let made = false;
  for (const i of [...want].sort((a, b) => Math.abs(a - L.pos) - Math.abs(b - L.pos))) {   // 目前這句先畫
    let e = pool.get(i);
    if (!e) {
      if (made || !s.drew || !gpuFree(s)) { s.moreLines = true; continue; }   // 一格只畫一句：剛打開、換歌時要畫好幾句，擠在一起會停一下
      made = true;
      const text = (L.lines[i] || '').trim() || '♪';
      const mk = cur => { const { t, h, size } = lineTex(s, st, text, cur);
        const m = new THREE.Mesh(new THREE.PlaneGeometry(P.pw, P.pw * h / P.W), new THREE.MeshBasicMaterial({ map: t, color: wall ? WALL_TINT : 0xffffff, transparent: true, blending: THREE.AdditiveBlending,
          depthWrite: false, toneMapped: false, side: parent.material.side }));
        m.renderOrder = parent.renderOrder; m.layers.mask = parent.layers.mask; m.userData.size = size; m.raycast = () => {};   // 滑鼠穿過去，點到的是蓋子
        parent.add(m); return m; };
      e = { cur: mk(true), norm: mk(false) }; pool.set(i, e);
    }
    const d = i - L.pos, ad = Math.abs(d), cur = Math.max(0, 1 - ad);
    const y = (P.cy + d * P.lh) * P.H, ly = (0.5 - y / P.H) * ph;
    const edge = d < 0 ? Math.min(1, (P.up + d) / 0.8) : Math.min(1, (P.down - d) / 0.8);
    const vis = d >= -P.up && d <= P.down;
    const sc = 0.72 + 0.28 * cur;   // 目前這句大、其他句小
    e.cur.position.set(0, ly, 0.0002); e.cur.scale.setScalar(sc);
    e.norm.position.set(0, ly, 0.0001); e.norm.scale.setScalar(sc);
    const hot = wall ? 1 - 0.35 * Math.min(1, (ly / (ph / 2)) ** 2) : 1;   // 投影機中間最亮，越往上下越暗
    e.cur.material.opacity = vis ? po * cur * (wall ? 0.82 : 1) * hot : 0;
    e.norm.material.opacity = vis ? po * (1 - cur) * Math.max(0, (wall ? 0.5 : 0.42) - ad * 0.1) * Math.max(0, edge) * hot : 0;
    e.cur.visible = e.cur.material.opacity > 0.003; e.norm.visible = e.norm.material.opacity > 0.003;
  }
}

// ── 顯示窗：目前時間、進度條、總長度 (點陣的液晶質感) ──
// 七段數字 (斜一點，像真的 VFD)：每個位置先畫全部的段 (沒亮)，再畫亮的段
const SEG = { '0': 'abcdef', '1': 'bc', '2': 'abdeg', '3': 'abcdg', '4': 'bcfg', '5': 'acdfg', '6': 'acdefg', '7': 'abc', '8': 'abcdefg', '9': 'abcdfg', '-': 'g', ' ': '' };
function drawSeg(g, str, x, y, w, h, t, lit) {
  const sl = w * 0.18, hh = h / 2;
  const P = (px, py) => [x + px + sl * (1 - py / h), y + py];
  const segs = {
    a: [[t, 0], [w - t, 0], [w - t * 1.6, t], [t * 1.6, t]], d: [[t * 1.6, h - t], [w - t * 1.6, h - t], [w - t, h], [t, h]],
    g: [[t, hh], [t * 1.6, hh - t / 2], [w - t * 1.6, hh - t / 2], [w - t, hh], [w - t * 1.6, hh + t / 2], [t * 1.6, hh + t / 2]],
    f: [[0, t], [t, t * 1.6], [t, hh - t], [0, hh - t / 2]], e: [[0, hh + t / 2], [t, hh + t], [t, h - t * 1.6], [0, h - t]],
    b: [[w, t], [w, hh - t / 2], [w - t, hh - t], [w - t, t * 1.6]], c: [[w, hh + t / 2], [w, h - t], [w - t, h - t * 1.6], [w - t, hh + t]] };
  const poly = pts => { g.beginPath(); pts.forEach(([px, py], i) => { const [X, Y] = P(px, py); i ? g.lineTo(X, Y) : g.moveTo(X, Y); }); g.closePath(); g.fill(); };
  for (const ch of str) {
    if (ch === ':') {
      for (const on of [false, true]) { lit(on && str.trim() !== '--:--'); if (!on || str.trim() !== '--:--') { poly([[w * 0.12, h * 0.28], [w * 0.12 + t, h * 0.28], [w * 0.12 + t, h * 0.28 + t], [w * 0.12, h * 0.28 + t]]); poly([[w * 0.12, h * 0.66], [w * 0.12 + t, h * 0.66], [w * 0.12 + t, h * 0.66 + t], [w * 0.12, h * 0.66 + t]]); } }
      x += w * 0.42; continue;
    }
    const on = SEG[ch] ?? '';
    lit(false); for (const k in segs) poly(segs[k]);
    lit(true); for (const k of on) poly(segs[k]);
    x += w * 1.28;
  }
}
function drawDisplay(s) {
  const h = host(); if (!h) return;
  const d = h.dur() || 0, p = h.pos() || 0, k = d ? Math.min(1, p / d) : 0;
  const { c, g, t } = s.dispCv, W = c.width, H = c.height;
  const key = `${h.fmt(p)}|${h.fmt(d)}|${Math.round(k * 300)}|${s.playing}|${s.accent}`;
  if (key === s.dispKey) return;
  s.dispKey = key;
  // 真空螢光顯示器 (VFD)：七段數字、沒亮的段也隱約看得到 (真的 VFD 永遠看得到淡淡的 88:88)、螢光會暈開一點
  const col = accentHex(s), font = uiFont();
  g.globalAlpha = 1; g.shadowBlur = 0; g.fillStyle = '#020203'; g.fillRect(0, 0, W, H);
  const dh = H * 0.56, dw = dh * 0.5, th = dh * 0.11, y0 = H * 0.24;
  const time = v => (d ? h.fmt(v) : '--:--').padStart(5, ' ');
  const lit = (on) => { g.fillStyle = col; g.globalAlpha = on ? 0.95 : 0.045; g.shadowColor = col; g.shadowBlur = on ? H * 0.06 : 0; };
  drawSeg(g, time(p), W * 0.04, y0, dw, dh, th, lit);
  drawSeg(g, time(d), W * 0.96 - (4 * 1.28 + 0.42 - 0.28) * dw, y0, dw, dh, th, lit);
  // 進度：一格一格的段 (VFD 的條狀顯示)
  const n = 34, bx = W * 0.3, bw = W * 0.4, cw = bw / n, by = H * 0.56, bh = H * 0.14;
  for (let i = 0; i < n; i++) { lit(d && (i + 0.5) / n <= k); g.fillRect(bx + i * cw + cw * 0.18, by, cw * 0.64, bh); }
  // 狀態小字：播放 / 暫停 (亮的是現在的狀態)
  g.font = `600 ${Math.round(H * 0.15)}px ${font}`; g.textBaseline = 'middle'; g.textAlign = 'left';
  lit(s.playing); g.fillText('▶ PLAY', bx, H * 0.33);
  lit(!s.playing && !!d); g.fillText('❚❚ PAUSE', bx + bw * 0.36, H * 0.33);
  g.textAlign = 'right'; lit(!!d); g.fillText('TIME', bx + bw, H * 0.33);
  g.shadowBlur = 0;
  // 螢光在玻璃裡暈開 (Bloom)：把亮的部分模糊後再疊一次，很淡
  const bl = s.dispBloom || (s.dispBloom = document.createElement('canvas'));
  bl.width = W; bl.height = H; const bg = bl.getContext('2d', CPU2D); bg.clearRect(0, 0, W, H); bg.drawImage(c, 0, 0);
  g.save(); g.globalCompositeOperation = 'lighter'; g.globalAlpha = 0.28; g.filter = `blur(${Math.round(H * 0.07)}px)`; g.drawImage(bl, 0, 0); g.restore();
  // 螢光管前面的細網 (控制柵極)
  g.globalAlpha = 0.22; g.fillStyle = '#000';
  for (let y = 0; y < H; y += 4) g.fillRect(0, y, W, 1.4);
  for (let x = 0; x < W; x += 4) g.fillRect(x, 0, 1.4, H);
  // 前面那片深色玻璃：上緣一條細的亮邊、斜斜一道很淡的反光 (房間的窗)
  g.globalAlpha = 1;
  const rf = g.createLinearGradient(W * 0.15, 0, W * 0.55, H);
  rf.addColorStop(0, 'rgba(255,250,240,0)'); rf.addColorStop(0.45, 'rgba(255,250,240,0.045)'); rf.addColorStop(0.62, 'rgba(255,250,240,0.012)'); rf.addColorStop(1, 'rgba(255,250,240,0)');
  g.fillStyle = rf; g.fillRect(0, 0, W, H);
  const eg = g.createLinearGradient(0, 0, 0, H * 0.08);
  eg.addColorStop(0, 'rgba(255,250,240,0.10)'); eg.addColorStop(1, 'rgba(255,250,240,0)');
  g.fillStyle = eg; g.fillRect(0, 0, W, H * 0.08);
  t.needsUpdate = true;
  kick();
}

// ── 音量：旋鈕轉到對應角度，外圈的燈亮到對應的長度 ──
const KNOB_SPAN = THREE.MathUtils.degToRad(270);
function drawVolume(s) {
  const h = host(), v = h?.vol();
  if (v === s.vol) return;
  s.vol = v;
  const k = v == null ? 0 : v;
  s.knob.rotation.z = KNOB_SPAN / 2 - k * KNOB_SPAN;
  const { c, g, t } = s.ringCv, N = c.width, cx = N / 2, r = N * 0.43;
  g.clearRect(0, 0, N, N);
  const a0 = Math.PI / 2 + (Math.PI * 2 - KNOB_SPAN) / 2;     // 從左下開始，順時針轉到右下
  g.lineCap = 'round';
  for (let i = 0; i <= 20; i++) {
    const a = a0 + KNOB_SPAN * i / 20, on = v != null && i / 20 <= k + 1e-6;
    // 刻度本身照片裡就有 (印在面板上的白色刻度)：這裡只畫「亮著的」那幾格，像刻度底下透出來的小燈，不要再疊一圈發光的白點
    if (!on) continue;
    g.globalAlpha = 0.55; g.strokeStyle = accentHex(s); g.lineWidth = N * 0.016;
    g.shadowColor = accentHex(s); g.shadowBlur = N * 0.012;
    g.beginPath(); g.moveTo(cx + Math.cos(a) * r * 0.86, cx + Math.sin(a) * r * 0.86); g.lineTo(cx + Math.cos(a) * r, cx + Math.sin(a) * r); g.stroke();
  }
  g.globalAlpha = 1;
  t.needsUpdate = true;
  kick();
}

// ── 換歌：唱臂收回 → 舊唱片拿走 → 新唱片放上來 → 唱針落下 ──
// 唱片拿起來往左後方移一小段、同時淡出
const smooth = k => k * k * (3 - 2 * k);
// 換唱片 (像真的唱盤)：唱臂收回 → 轉盤停下來 → 唱片從轉軸上抬起一點 → 淡出 (像電影剪接) → 新的那張淡入 → 放下 → 轉盤轉起來 → 唱臂回到溝紋
// k：0 = 在盤上，0~0.35 抬起，0.35~1 淡出；放回來時倒過來
function recordOffset() { return new THREE.Vector3(); }
// 唱片用照片畫 (跟平常一模一樣)，換的時候「有唱片的照片」和「沒有唱片的照片」交疊淡換；標籤 (封面) 跟著淡出淡入
function recordFade(s, k) {
  const o = 1 - smooth(Math.min(1, k));
  if (NRMAT) NRMAT.uniforms.nrK.value = 1 - o;
  if (o === s.recO) return;
  s.recO = o;
  const m = s.label.material; if (m.transparent !== o < 1) { m.transparent = o < 1; m.needsUpdate = true; } m.opacity = o;
}

function frame(now) {
  const s = S;
  s.raf = 0;
  if (!s.active) return;
  if (PERF().hidden) return;   // 主視窗看不到 (最小化、被全螢幕遊戲蓋住)：一格都不畫；看得到時後端會通知 → kick
  s.vsync ||= 16.7; s.last ||= 0; s.lastFull ||= 0;
  // 量螢幕一格多久 (60 / 144 / 240Hz)；沒到該畫的時間就只等下一格 (很便宜，不畫)
  if (s.tick) { const d = now - s.tick; if (d > 2 && d < 60) s.vsync = d < s.vsync ? s.vsync * 0.7 + d * 0.3 : s.vsync * 0.995 + d * 0.005; }
  s.tick = now;
  if (!s.full && s.interval && !(s.drag || s.orbit || s.press || s.knobDrag) && now - s.last < s.interval - s.vsync * 0.5) { s.raf = requestAnimationFrame(frame); return; }
  let fullFrame = s.full || !!s.lidFade?.t; s.full = false; s.last = now;
  const dt = Math.max(0, Math.min(0.1, (now - s.t) / 1000)); s.t = Math.max(s.t, now);   // 時間不會倒退 (不同來源的時間戳差一點點時，負的 dt 會讓動畫爆掉)
  // 剛切回來：看不到的時候唱臂、換唱片都停著，這時才從頭演會慢好幾秒 → 前幾格直接跳到現在該有的樣子
  // (播放中一定每格都在畫，中間斷掉就是剛剛看不到；暫停時本來就不畫，不能這樣判斷，要靠 s.awayAt)
  if ((s.awayAt && now - s.awayAt > 1200) || (s.seenPlay && now - s.seenAt > 1200)) {
    s.snap = 4; if (s.swap) { s.swap = null; setArt(s, true); }
  }
  s.awayAt = 0; s.seenAt = now; s.seenPlay = s.playing;
  const calm = s.snap > 0 || matchMedia('(prefers-reduced-motion: reduce)').matches;
  const approach = (cur, tgt, tau) => calm ? tgt : cur + (tgt - cur) * (1 - Math.exp(-dt / tau));

  // 轉速：慢慢轉起來 / 慢慢停 (順時針 = 繞 Y 負方向)
  const vt = s.playing && !s.swap ? -RPM / 60 * 2 * Math.PI : 0;   // 換唱片時轉盤要先停
  s.vel = approach(s.vel, vt, s.swap && vt === 0 ? 0.3 : 0.45);   // 換唱片：踩煞車，停得比較快
  if (Math.abs(s.vel - vt) < 1e-3) s.vel = vt;
  s.ang = (s.ang + s.vel * dt) % (2 * Math.PI);
  const qs = new THREE.Quaternion().setFromAxisAngle(UP, s.ang);
  for (const { o, q0 } of s.spin) o.quaternion.copy(q0).premultiply(qs);
  if (s.photo) { FX.dT.value ||= dustTex(); FX.dK.value = s.dustK ?? 1; FX.dO.value.set(s.recC.x, s.recTop, s.recC.z, REC_R); FX.dR.value.set(Math.cos(s.ang), Math.sin(s.ang), s.vel / 60, s.warpK ?? 0.05); }

  // 換歌的唱片動畫
  let recK = 0;
  const sw = s.swap;
  if (sw) {
    const clear = s.armA >= PARK - 0.01 && (s.lift === 1 || s.rest === 1) && Math.abs(s.vel) < 0.02;   // 唱臂收回架上、轉盤停了，才拿唱片
    sw.wt = (sw.wt || 0) + dt;
    const nrOk = !s.photo || s.photo.nrReady || sw.wt > 3;   // 沒有唱片的照片好了才拿 (最多等 3 秒)
    if (sw.phase === 'wait' && (clear || calm) && nrOk) sw.phase = 'out';
    if (sw.phase === 'out') {
      sw.k = calm ? 1 : Math.min(1, sw.k + dt / 1.2);
      if (sw.k === 1) { sw.hold += dt; const img = document.getElementById('cover');
        if (img.src !== s.artKey || sw.hold > 0.6 || calm) { setArt(s, true); sw.phase = 'in'; } }
    } else if (sw.phase === 'in') {
      sw.k = calm ? 0 : Math.max(0, sw.k - dt / 1.2);
      if (sw.k === 0) s.swap = null;
    }
    recK = sw.phase === 'wait' ? 0 : sw.k;
  }
  if (nextSl) stepNext(s, dt, calm);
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
  // 回到架上：放下來靠在托槽上 (真的唱盤收好時唱臂是躺在托槽裡，不是懸在半空)
  const parkHere = !s.drag && tgtA === PARK && !far;
  const liftT = parkHere || (wantDown && !far) ? 0 : 1, restT = parkHere ? 1 : 0;
  const stepTo = (cur, tgt, sec) => calm ? tgt : (tgt > cur ? Math.min(tgt, cur + dt / sec) : Math.max(tgt, cur - dt / sec));
  // 光追的唱臂 (照片) ↔ 即時畫的唱臂：0.25 秒交叉淡化；要動之前先淡成即時畫的 (淡完才抬起來)，躺回托槽後再淡回照片
  const B = s.armBake?.ok ? s.armBake : null;
  const bakeT = B ? (B.force != null ? (B.force ? 0 : 1) : (parkHere && s.rest === 1 && s.lift === 0 ? 0 : 1)) : 1;
  const naWait = !!s.photo && !(s.photo.naReady === true && naAll(s.photo) && s.passOk);   // 「沒有唱臂」的小塊還沒好 (剛開)：先照舊用照片，好了再淡成即時畫的
  if (B) { const xT = naWait ? 0 : bakeT; B.x = (s.drag || calm) && !naWait ? xT : stepTo(B.x ?? 0, xT, 0.25); setArmBake(s, B.x); }
  const hold = B && bakeT === 1 && (B.x < 1 || naWait);   // 「沒有唱臂」的小塊還沒好：唱臂先別離開托架 (不然照片裡那支會露出來)
  if (s.snap && !hold) s.snap--;   // 照片還沒好就先等，好了再跳
  if (!hold) { s.lift = stepTo(s.lift, liftT, liftT ? 0.28 : 0.4); s.rest = stepTo(s.rest || 0, restT, 0.4); }
  if (s.drag) s.armA = approach(s.armA, tgtA, 0.05);
  else if (!hold && (!far || (s.lift === 1 && !s.rest))) {
    // 要移很遠就先抬起來再移 (等抬好了才動)；跟著進度的小移動直接走
    const d = tgtA - s.armA, v = Math.min(0.9, Math.abs(d) * 5 + 0.05) * dt;
    s.armA = calm || Math.abs(d) <= v ? tgtA : s.armA + Math.sign(d) * v;
  }
  // 真的唱盤唱針在溝裡會跟著唱片動：中心孔一點點偏心 → 唱臂每轉一圈左右擺一下；唱片微微翹 → 唱臂每轉一圈上下起伏兩下
  // (幅度很小，看得出來在動但不會晃眼)；唱針放下、轉速穩了才有
  const ride = s.lift === 0 && !s.rest && !s.drag && !s.swap ? Math.min(1, Math.abs(s.vel) / (RPM / 60 * 2 * Math.PI)) : 0;
  s.ride = calm ? 0 : approach(s.ride || 0, ride, 0.4);
  const wob = s.ride * 0.003 * Math.sin(s.ang + 0.7), bob = s.ride * 0.0005 * (1 - Math.cos(2 * s.ang)) * (0.8 + 0.2 * Math.sin(3 * s.ang + 1.3));   // 只往上 (唱針不會陷進唱片)
  s.pivot.quaternion.copy(s.pivotQ0).premultiply(new THREE.Quaternion().setFromAxisAngle(UP, s.armA + wob));
  s.swing.quaternion.copy(s.swingQ0).multiply(new THREE.Quaternion().setFromAxisAngle(Z, LIFT * smooth(s.lift) - s.restDrop * smooth(s.rest) + bob));

  // 按鍵按下去 / 彈回來
  let keysMoving = false;
  for (const c of s.ctrls) {
    if (!c.depth) continue;
    const kt = c.down ? 1 : c === s.hoverCtl ? 0.22 : 0;   // 手指放上去：按鍵先往下沉一點點 (還沒按到底)
    if (c.k !== kt) {
      c.k = calm ? kt : (kt > c.k ? Math.min(kt, c.k + dt / 0.05) : Math.max(kt, c.k - dt / 0.12));
      for (const { o, p0 } of c.objs) o.position.copy(o.parent.worldToLocal(p0.clone().addScaledVector(c.dir, c.depth * c.k)));
      c.shiftU?.value.copy(c.dir).multiplyScalar(c.depth * c.k);
      keysMoving = true;
    }
  }

  // 電源燈：播放中亮
  const led = s.mats['TT LED'];
  const ledT = s.playing ? 2.2 : 0.25;
  led.emissiveIntensity = approach(led.emissiveIntensity, ledT, 0.2);

  // 蓋子上的歌詞：捲到目前這句
  const L = s.lyr, tgtPos = Math.max(0, L.idx);
  if (Math.abs(tgtPos - L.pos) > 3.5) L.pos = tgtPos;     // 跳很遠 (拖曳 / 換歌) 直接到
  if (L.pos !== tgtPos) { L.pos = approach(L.pos, tgtPos, 0.16); if (Math.abs(L.pos - tgtPos) < 0.002) L.pos = tgtPos; }
  if (L.dirty) { if (s.drew && gpuFree(s)) { L.dirty = false; drawLid(s); } }   // 第一格先只畫唱盤，歌詞下一格再加
  else if (s.wallDue && gpuFree(s)) { s.wallDue = false; drawLyrics(s, s.wallCv, 'wall'); s.full = true; }

  // 蓋子：照片模式要先換成「沒有蓋子」的照片，即時畫的蓋子才開始轉
  const ld = s.lid, lt = ld.open ? 1 : 0, P = s.photo;
  if (ld.k !== lt) ld.k = calm ? lt : lt > ld.k ? Math.min(1, ld.k + dt / 1.1) : Math.max(0, ld.k - dt / 1.1);
  const e = ld.k * ld.k * (3 - 2 * ld.k);
  s.hinge.quaternion.copy(s.hingeQ0).multiply(new THREE.Quaternion().setFromAxisAngle(X, LID_OPEN * (1 - e)));
  // 歌詞：蓋子打開 = 刻在蓋子裡發光；關上 = 投影在牆上 (開關途中交換)
  s.lyric.material.opacity = Math.max(0, (e - 0.7) / 0.3);
  if (s.wallLyric) s.wallLyric.material.opacity = Math.max(0, 1 - e / 0.3) * 0.9;
  updateLines(s, 'lid', s.lyric); if (s.wallLyric) updateLines(s, 'wall', s.wallLyric);
  const more = pumpStrip(s) || !!s.wallDue || !!s.moreLines || L.dirty; s.moreLines = false; if (more) s.full = true;   // 還有沒畫好的：下一格接著畫
  if (s.lidRefl?.userData.lidC0) { s.hinge.updateWorldMatrix(true, false); s.lidRefl.userData.lidC.value.copy(s.lidRefl.userData.lidC0).applyMatrix4(s.hinge.matrixWorld);
    s.lidRefl.envMapIntensity = LID_REFL[0] + (LID_REFL[1] - LID_REFL[0]) * e;
    s.lidRefl.userData.innerK.value = 4 * e * (1 - e) * LID_INNER; }
  // 升降桿：唱臂抬起時扳上來
  if (s.cue) s.cue.o.quaternion.copy(s.cue.q0).multiply(new THREE.Quaternion().setFromAxisAngle(s.cue.ax, s.cue.ang * smooth(s.lift)));
  let photoBusy = false;
  if (P) {
    // 左右看：角度平滑地轉 (最快每秒 45 度；轉動途中用小圖，不用等大圖)，停下來時剛好落在某一張照片上
    const want = ld.k !== lt ? null : ld.open ? 'open' : 'closed';   // 蓋子在動 = 蓋子即時畫 (null)
    const fT = Math.max(0, Math.min(P.meta.frames.length - 1, P.center + s.view.taz / P.step)), maxV = 45 / (P.step * 180 / Math.PI) * dt;
    let fN = P.f + Math.max(-maxV, Math.min(maxV, (fT - P.f) * (1 - Math.exp(-dt / 0.16))));
    if (Math.abs(fT - fN) < 0.002) fN = fT;
    updateLidBake(s, want === null, e);
    photoBusy = showPhotos(s, want, fN, ld.open ? 'open' : 'closed', e);   // 蓋子在動：先把停下來要用的那組載好
    // 平常是照片、動的時候才即時畫：按鍵按下去、換唱片
    // 換唱片：唱片本身藏起來 (只留標籤)，轉盤、止滑墊、轉軸改用「有 / 沒有唱片」兩組照片交疊的材質
    const swapping = !!s.swap && s.swap.phase !== 'wait' && !!NRMAT?.userData.ok && !!P.nrReady;   // 照片沒好：唱片照舊，只換標籤
    if (swapping !== !!s.nrOn) {
      s.nrOn = swapping;
      for (const n of s.nrMeshes) n.material = swapping ? NRMAT : (n.userData.photoMat || STATIC);
      // 唱片本身不畫 (不能藏起來：標籤是它的子物件，會一起不見)；標籤留著跟著淡出淡入
      const keep = new Set(); s.label.traverse(n => keep.add(n));
      s.record.traverse(n => { if (!n.isMesh || keep.has(n)) return;
        if (swapping) { n.userData.preNR = n.material; n.material = NOTHING; } else if (n.userData.preNR) { n.material = n.userData.preNR; n.userData.preNR = null; } });
      if (!swapping) for (const [k, t] of s.photo.nr) { t?.dispose(); s.photo.nr.delete(k); }   // 換完就釋放
    }
    s.recShadow.visible = !swapping;
    // 蓋子：照片裡有 → 照片拆出來的透光 + 反光；在動 → 透光一樣、反光改即時算 (原本的灰色塑膠材質不再用)
    for (const o of s.lidParts) o.visible = false;
    for (const t of s.tints) t.visible = P.lidSet ? typeof t.userData.mode === 'number' : t.userData.mode === (LB.lbOn.value ? 'bake' : 'live') && !t.material.userData.armR;
    // 停在照片角度上：照片本身已經有蓋子，蓋子那幾層只疊在照片裡沒有的即時 3D 東西上 (唱臂、標籤…，它們畫的時候在 stencil 記 1)
    if (P.lidSet && P.exact !== s.exactOn) { s.exactOn = P.exact;
      for (const t of s.tints) if (t.userData.mode === 0) { const m = t.material;
        m.stencilFunc = P.exact ? THREE.EqualStencilFunc : THREE.NotEqualStencilFunc; m.stencilRef = P.exact ? 1 : 2;
        m.stencilZPass = P.exact ? THREE.IncrementStencilOp : THREE.ReplaceStencilOp; } }
    if (P.exact) {   // 每格檢查 (材質中途會換，例如換唱片)；很便宜
      s.scene.traverse(o => { const m = o.isMesh && o.material; if (m && m.isMeshStandardMaterial && !m.stencilWrite) {
        m.stencilWrite = true; m.stencilRef = 1; m.stencilFunc = THREE.AlwaysStencilFunc; m.stencilZPass = THREE.ReplaceStencilOp; } }); }
  }

  // 唱臂：光追貼圖好了就用，還沒好先用即時算的
  if (B) {
    const bk = !PERF().liveArm && updateArmBake(s, s.armA + wob, s.armE ? s.armE(e) : e), use = bk ? s.armBake.bk.mats : null;
    if (B.use !== use) { B.use = use; if (!B.on) B.meshes.forEach((n, i) => { n.material = use?.[i] || B.real[i]; }); if (B.shadow) B.shadow.visible = !B.on && !use; fullFrame = true; }
    if (use) s.recShadow.visible = false; else FX.fK.value = 0;
  }

  // 鏡頭
  const v = s.view;
  v.az = approach(v.az, v.taz, 0.12); v.el = approach(v.el, v.tel, 0.12); v.zoom = approach(v.zoom, v.tzoom, 0.15);
  placeCamera(s);
  if (P) {
    const shKey = `${s.armA.toFixed(4)}|${s.lift.toFixed(3)}|${(s.rest || 0).toFixed(3)}|${recK.toFixed(3)}|${ld.k.toFixed(3)}|${keysMoving ? s.t : 0}|${s.cue ? smooth(s.lift).toFixed(3) : ''}`;
    const shChanged = shKey !== s.shKey;
    if (shChanged) { s.shKey = shKey; s.renderer.shadowMap.needsUpdate = true; }
    // 只剩唱片在轉 (平常播歌時)：畫面上會變的只有唱片和唱臂那一塊，其他地方留著上一格 → 顯示卡少畫八成以上的像素
    const quiet = !fullFrame && !shChanged && !s.swap && !s.drag && !s.orbit && !keysMoving && L.pos === tgtPos && ld.k === lt && !photoBusy
      && v.az === v.taz && v.el === v.tel && v.zoom === v.tzoom && s.dirty && now - s.lastFull < 1000;
    const R = s.renderer;
    if (!quiet) lidFadeGrab(s, P, R, now);
    if (quiet) { const d = s.dirty; R.setScissor(d.x, d.y, d.w, d.h); R.setScissorTest(true); }
    gpuBegin(s);
    R.clear(); R.render(P.bgScene, P.bgCam);
    if (s.armBake?.on || PERF().game || !armDof(s, P, R, quiet)) R.render(s.scene, s.camera);
    if (!quiet) lidFadeDraw(s, P, R, now);
    gpuEnd(s, quiet ? s.dirty.k : 1);
    s.drew = true; if (more) upMark(s); else s.calmed = true;
    if (quiet) R.setScissorTest(false);
    else { s.lastFull = now; s.dirty = dirtyRect(s); }
  } else { gpuBegin(s); s.renderer.render(s.scene, s.camera); gpuEnd(s, 1); s.drew = true; }

  const busy = more || s.armA !== tgtA || s.lift !== liftT || (s.rest || 0) !== restT || (B && B.x !== bakeT) || s.swap || s.drag || s.orbit || keysMoving
    || L.pos !== tgtPos || Math.abs(led.emissiveIntensity - ledT) > 0.01 || ld.k !== lt
    || photoBusy || !!s.lidFade?.t
    || Math.abs(v.az - v.taz) > 1e-4 || Math.abs(v.el - v.tel) > 1e-4 || Math.abs(v.zoom - v.tzoom) > 1e-4;
  // 下一格：有在動 → 最多 60 fps (不跟著 144 / 240Hz 螢幕跑)；只剩唱片在轉 → 30 fps；什麼都沒動 → 不畫
  // 打遊戲時 (後端偵測到全螢幕遊戲)：45 / 20 fps，把顯示卡讓給遊戲
  const game = PERF().game;
  // ||=：這一格途中 kick() 可能已經排過下一格了；再排一次的話每格都會翻倍 (一瞬間重畫幾十次 → 卡 0.1 秒)
  if (busy || s.vel !== vt) { s.interval = 1000 / (game ? 45 : 60); s.raf ||= requestAnimationFrame(frame); }
  else if (s.vel !== 0) { s.interval = 1000 / (game ? 20 : 30); s.raf ||= requestAnimationFrame(frame); }
  else s.interval = 0;
}

// 蓋子即時畫的 ↔ 照片裡的：兩種的顏色、反光差一點，直接換會整片跳一下 → 換的那一刻留住上一格畫面，0.4 秒內淡掉
const LID_FADE = 400;
function lidFadeGrab(s, P, R, now, ms) {   // ms：換光時指定淡多久 (蓋子狀態沒變也要留)
  const F = s.lidFade ||= { set: P.lidSet, t: 0 }, c = s.canvas;
  if (F.t && F.tex && (F.tex.image.width !== c.width || F.tex.image.height !== c.height || Math.abs(s.view.az - F.az) > 0.02)) F.t = 0;   // 視窗大小變了、轉了角度：舊畫面對不上，直接換
  if (F.set === P.lidSet && !ms) return;
  F.set = P.lidSet; F.ms = ms || LID_FADE;
  if (!s.lastFull || s.orbit) return;
  if (!F.tex || F.tex.image.width !== c.width || F.tex.image.height !== c.height) { F.tex?.dispose(); F.tex = new THREE.FramebufferTexture(c.width, c.height); F.tex.minFilter = F.tex.magFilter = THREE.NearestFilter; }
  R.copyFramebufferToTexture(F.tex); F.t = now; F.az = s.view.az;
}
function fadeMat(F) {
  if (!F.sc) {
    F.mat = new THREE.ShaderMaterial({ uniforms: { t: { value: null }, px: { value: new THREE.Vector2() } }, vertexShader: 'void main(){ gl_Position = vec4(position.xy, 0.0, 1.0); }',
      fragmentShader: 'uniform sampler2D t; uniform vec2 px; void main(){ gl_FragColor = texture2D(t, gl_FragCoord.xy * px); }', depthTest: false, depthWrite: false, toneMapped: false, transparent: true,
      blending: THREE.CustomBlending, blendSrc: THREE.ConstantAlphaFactor, blendDst: THREE.OneMinusConstantAlphaFactor });
    const q = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), F.mat); q.frustumCulled = false; F.sc = new THREE.Scene(); F.sc.add(q);
  }
}
function lidFadeDraw(s, P, R, now) {
  const F = s.lidFade; if (!F?.t) return;
  const x = (now - F.t) / (F.ms || LID_FADE); if (x >= 1) { F.t = 0; F.tex.dispose(); F.tex = null; return; }
  fadeMat(F);
  F.mat.uniforms.t.value = F.tex; F.mat.uniforms.px.value.set(1 / s.canvas.width, 1 / s.canvas.height); F.mat.blendAlpha = 1 - x * x * (3 - 2 * x);
  R.render(F.sc, P.bgCam);
}

// 唱片 + 唱臂在畫面上的範圍 (畫布座標，下面是 0)：閒置時只重畫這塊
function dirtyRect(s) {
  const W = s.canvas.clientWidth, H = s.canvas.clientHeight, b = new THREE.Box3(), c = new THREE.Vector3();
  for (const { o } of s.spin) b.expandByObject(o);
  b.expandByObject(s.pivot);
  let x0 = W, y0 = H, x1 = 0, y1 = 0;
  for (let i = 0; i < 8; i++) {
    c.set(i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z).project(s.camera);
    const x = (c.x + 1) / 2 * W, y = (c.y + 1) / 2 * H;
    x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
  }
  const pad = 0.03 * Math.max(W, H);   // 唱臂會微微擺動、陰影在旁邊
  x0 = Math.max(0, Math.floor(x0 - pad)); y0 = Math.max(0, Math.floor(y0 - pad)); x1 = Math.min(W, Math.ceil(x1 + pad)); y1 = Math.min(H, Math.ceil(y1 + pad));
  if (x1 <= x0 || y1 <= y0) return null;
  return { x: x0, y: y0, w: x1 - x0, h: y1 - y0, k: (x1 - x0) * (y1 - y0) / (W * H) };
}

// 效能量測 (除錯用)：hummiDeckStats.start() → 等幾秒 → hummiDeckStats.read()
// 顯示卡每一格實際花幾毫秒 (EXT_disjoint_timer_query)、每秒畫幾格、平均重畫了畫面的幾成
const STATS = { on: false };
function gpuBegin(s) {
  if (!STATS.on) return;
  const gl = s.renderer.getContext(), ext = STATS.ext;
  STATS.frames++;
  if (!ext || STATS.cur) return;
  STATS.cur = gl.createQuery(); gl.beginQuery(ext.TIME_ELAPSED_EXT, STATS.cur);
}
function gpuEnd(s, k) {
  if (!STATS.on) return;
  STATS.area += k; if (k < 1) STATS.partial++;
  const gl = s.renderer.getContext(), ext = STATS.ext;
  if (ext && STATS.cur) { gl.endQuery(ext.TIME_ELAPSED_EXT); STATS.pending.push(STATS.cur); STATS.cur = null; }
  if (ext) STATS.pending = STATS.pending.filter(q => {
    if (!gl.getQueryParameter(q, gl.QUERY_RESULT_AVAILABLE)) return true;
    if (!gl.getParameter(ext.GPU_DISJOINT_EXT)) { STATS.gpu += gl.getQueryParameter(q, gl.QUERY_RESULT) / 1e6; STATS.gpuN++; }
    gl.deleteQuery(q); return false;
  });
}
window.hummiDeckStats = {
  mood: () => { const P = S?.photo, K = S?.armBake?.bk, st = m => [...m.values()].filter(e => e.mv !== mood.v).length;   // 換光的狀態 (測試用)
    return { key: mood.spec.key, dom: mood.spec.dom, v: mood.v, on: !!mood.meta, sw: MS.sw ? [MS.sw.left, MS.sw.got.length] : null, bad: MS.bad, cover: MS.cover, stale: P ? [st(P.lo), P.lo.size, st(P.naLo), P.naLo.size, K ? Object.keys(K.tex).filter(k => K.tv[k] !== mood.v).length : -1, S.lidBake?.set?.mv === mood.v] : null }; },
  start() { Object.assign(STATS, { on: true, t0: performance.now(), frames: 0, partial: 0, area: 0, gpu: 0, gpuN: 0, pending: [], cur: null,
    ext: S?.renderer.getContext().getExtension('EXT_disjoint_timer_query_webgl2') || null }); kick(); return 'started'; },
  read() { const sec = (performance.now() - STATS.t0) / 1000;
    return { seconds: +sec.toFixed(1), fps: +(STATS.frames / sec).toFixed(1), partialFrames: STATS.partial, frames: STATS.frames,
      avgArea: STATS.frames ? +(STATS.area / STATS.frames).toFixed(3) : 0, gpuMsPerFrame: STATS.gpuN ? +(STATS.gpu / STATS.gpuN).toFixed(3) : null,
      gpuMsPerSecond: STATS.gpuN ? +(STATS.gpu / STATS.gpuN * STATS.frames / sec).toFixed(2) : null, vsyncMs: +(S?.vsync || 0).toFixed(2),
      game: !!PERF().game, hidden: !!PERF().hidden, pixelRatio: S?.renderer.getPixelRatio() }; },
  stop() { STATS.on = false; },
  _s: () => S,   // 除錯：查效能用
};

// 載入後先把「之後才會用到」的著色器編好 (第一次開關蓋子、第一次換唱片時，編譯會卡住畫面 0.2 秒)
// 即時畫的唱臂加上鏡頭景深 (跟 Blender 拍照片的鏡頭一樣：60mm f/3.2，對焦在整台中心)：
// 照片裡離對焦面遠一點的地方 (例如後面的配重) 本來就是糊的，即時畫的唱臂每個地方都銳利 → 一看就是貼上去的 CG
// 作法：唱臂 (圖層 3) 另外畫到一張圖 (含深度)，每個像素照它的深度算模糊圈大小，從周圍取樣模糊後疊回畫面；蓋子 (圖層 4) 最後才畫
// 播放中的唱臂 = 立體模型 (會動) + Blender 光追拍好的樣子 (貼上去)：
// Blender 在每個角度 × 唱臂從架上到最內圈的每個位置各拍一張 (arm_bake.py)，網頁把最接近的幾張從「拍它的那個鏡頭、那個姿勢」投影回立體唱臂上再混合
// → 金屬映出底座、唱片、房間都是光追算的，移動時形狀又是真的在動，不會一格一格跳、也沒有虛影
// 唱臂對周圍的影響 (影子、紅色唱頭在唱片上的倒影、配重反射到面板的光) 另外一組 (armfx_*)，疊在照片上
// 蓋子開關途中：蓋子是真的在轉的 3D，光影是 Blender 在 25 個開合角度拍好的 (render: lid_bake.py，打包: lid_pack.py)
//   lidr = 壓克力表面的反光，貼在蓋子上跟著轉；lidq = 蓋子讓底下、周圍變暗多少 (比例)
const LB = { lbOn: { value: 0 }, lbW: { value: 0 }, lqT: { value: null }, lrA: { value: null }, lrB: { value: null }, lbM: { value: new THREE.Matrix4() }, lbBox: { value: new THREE.Vector4() },
  lqA: { value: new THREE.Vector4() }, lqB: { value: new THREE.Vector4() }, lbP: { value: [new THREE.Matrix4(), new THREE.Matrix4()] },
  lbC: { value: new THREE.Vector3() }, lpOn: { value: 0 }, lpC: { value: null }, lpD: { value: null }, lpPx: { value: new THREE.Vector2(1, 1) },
  raT: { value: null }, raG: { value: 1 }, raL: { value: 0.14 }, raE: { value: new THREE.Vector3(0.03, 0.025, 0.02) }, raW: { value: new THREE.Vector3(0.55, 0.45, 0.36) }, hInv: { value: new THREE.Matrix4() },
  bLo: { value: [0, 1, 2, 3, 4].map(() => new THREE.Vector3()) }, bHi: { value: [0, 1, 2, 3, 4].map(() => new THREE.Vector3()) } };
// 唱臂蓋到的範圍 (含模糊的邊)：蓋子在唱臂「後面」的那幾面要先畫、再疊唱臂；在前面的最後畫。兩邊用同一個範圍、同一個深度分，每一面剛好染一次
const ARM_AREA = `float armZ(sampler2D c, sampler2D d, vec2 px){ vec2 uv = gl_FragCoord.xy * px; float z = 2.0;
    // 取樣一定要落在格子正中央：落在兩格交界，兩次畫會各選一邊 → 零星幾顆亮點
    for (int i = 0; i < 18; i++) { int k = i - (i / 9) * 9; vec2 u = uv + vec2(float(k - (k / 3) * 3 - 1), float(k / 3 - 1)) * (i < 9 ? 1.0 : 2.0) * px; float q = texture2D(d, u).x; if (q < 1.0 && texture2D(c, u).a > 0.004) z = min(z, q); } return z; }`;
const LID_PRE = `uniform float lpOn; uniform sampler2D lpC, lpD; uniform vec2 lpPx; ${ARM_AREA}
  void pre(bool z){ if (lpOn < 0.5) return; float a = armZ(lpC, lpD, lpPx); if (a > 1.5 || (!z && gl_FragCoord.z <= a)) discard; }`;
const LQ_GLSL = `uniform sampler2D lqT; uniform float lbOn, lbW; uniform mat4 lbM; uniform vec4 lbBox, lqA, lqB;
  vec3 lqAt(vec3 p){ vec4 c = lbM * vec4(p, 1.0); vec2 u = (c.xy / c.w * 0.5 + 0.5 - lbBox.xy) / lbBox.zw, q = clamp(u, 0.0, 1.0), d = abs(u - q);
    vec3 v = mix(texture2D(lqT, lqA.xy + q * lqA.zw).rgb, texture2D(lqT, lqB.xy + q * lqB.zw).rgb, lbW) * 2.0;
    return mix(v, vec3(1.0), smoothstep(0.0, 0.15, max(d.x, d.y))); }`;
LB.t1 = new THREE.Matrix4();
const RAW0 = LB.raW.value.toArray();
let LIDBAKE_MATS = null;
function lidBakeMats() {
  if (LIDBAKE_MATS) return LIDBAKE_MATS;
  const vs = 'varying vec3 vW, vN; void main(){ vec4 w = modelMatrix * vec4(position, 1.0); vW = w.xyz; vN = normalize(mat3(modelMatrix) * normal); gl_Position = projectionMatrix * viewMatrix * w; }';
  // 透光：跟 Blender 的蓋子一樣，朝外的面反射掉 F、每穿過一面染一次色
  const T = new THREE.ShaderMaterial({ uniforms: LB, vertexShader: vs, fragmentShader: `varying vec3 vW, vN; ${LID_PRE}
      void main(){ pre(false); float ci = clamp(abs(dot(normalize(vN), normalize(cameraPosition - vW))), 0.0, 1.0), e = 1.49, s2 = (1.0 - ci * ci) / (e * e), ct = sqrt(max(0.0, 1.0 - s2));
        float rs = (ci - e * ct) / (ci + e * ct), rp = (e * ci - ct) / (e * ci + ct), F = gl_FrontFacing ? 0.5 * (rs * rs + rp * rp) : 0.0;
        gl_FragColor = vec4(pow((1.0 - F) * vec3(0.523, 0.470, 0.413), vec3(1.0 / 2.2)), 1.0); }`,
    transparent: true, depthWrite: false, toneMapped: false, side: THREE.DoubleSide, blending: THREE.CustomBlending, blendEquation: THREE.AddEquation, blendSrc: THREE.ZeroFactor, blendDst: THREE.SrcColorFactor });
  // 反光只畫在最前面那一面：先只寫深度，再畫剛好在那個深度的
  const Z = new THREE.ShaderMaterial({ vertexShader: vs, uniforms: LB, fragmentShader: `${LID_PRE} void main(){ pre(true); gl_FragColor = vec4(0.0); }`, colorWrite: false, depthWrite: true, transparent: true, side: THREE.DoubleSide, toneMapped: false });
  // 反光分兩種跟法：刮痕、指紋、邊邊黏在蓋子上；窗戶、燈是鏡子裡的倒影，蓋子轉的時候會在表面上滑過去
  // 兩格之間：黏著蓋子對不起來、照鏡子的規則對得起來 → 用鏡子的 (不然燈會變成兩道淡淡的)
  const refl = (neg, P) => new THREE.ShaderMaterial({ uniforms: { ...LB, ...P }, vertexShader: vs, fragmentShader: `uniform sampler2D lrA, lrB; uniform float lbW; uniform mat4 lbM, lbP[2], wl[2]; uniform vec4 lbBox; uniform vec3 lbC, pLo, pHi; varying vec3 vW, vN; ${LID_PRE}
      vec3 at(sampler2D t, vec2 u){ vec3 v = (texture2D(t, clamp(u, 0.0, 1.0)).rgb * 255.0 - 128.0) / 127.0; v *= step(vec3(0.006), abs(v)); return sign(v) * pow(abs(v), vec3(1.0 / 0.7)); }
      vec2 uvAt(vec3 p){ vec4 c = lbM * vec4(p, 1.0); return (c.xy / c.w * 0.5 + 0.5 - lbBox.xy) / lbBox.zw; }
      // 倒影裡的東西 X 在第 i 格出現在哪：對那一格的面做鏡像，再投影到拍照的鏡頭；落在這一面外面就不算
      vec2 mir(int i, vec3 X, mat4 P, mat4 L, out float ok){ vec3 p = (P * vec4(vW, 1.0)).xyz, n = normalize(mat3(P) * vN), Y = X - 2.0 * dot(X - p, n) * n, d = Y - lbC;
        vec3 q = (L * vec4(lbC + d * (dot(p - lbC, n) / dot(d, n)), 1.0)).xyz, m = max(pLo - q, q - pHi) - 9.0 * step(pHi - pLo, vec3(0.01)); ok = 1.0 - smoothstep(-0.006, -0.003, max(m.x, max(m.y, m.z))); return uvAt(Y); }
      void main(){ pre(false); vec3 a = at(lrA, uvAt((lbP[0] * vec4(vW, 1.0)).xyz)), b = at(lrB, uvAt((lbP[1] * vec4(vW, 1.0)).xyz)), r = mix(a, b, lbW), d = normalize(vW - cameraPosition), v = reflect(d, normalize(vN));
        const vec3 wp = vec3(-0.35, 0.75, -0.3), wn = vec3(0.312, -0.541, 0.781);   // 蓋子上那塊亮的 = Blender 的長條柔光燈 (TT Softbox)
        float t = dot(wp - vW, wn) / dot(v, wn); if (t < 0.1) t = 2.0; vec3 X = vW + v * min(t, 6.0);
        float oa, ob; vec3 ma = at(lrA, mir(0, X, lbP[0], wl[0], oa)), mb = at(lrB, mir(1, X, lbP[1], wl[1], ob));
        // 有一格剛好滑出這一面 → 只用還在的那格
        float wa = (1.0 - lbW) * oa, wb = lbW * ob, ws = wa + wb; vec3 e0 = abs(a - b), e1 = abs(ma - mb) * oa * ob;
        float g = smoothstep(0.04, 0.14, max(e0.r, max(e0.g, e0.b)) - max(e1.r, max(e1.g, e1.b))) * smoothstep(0.0, 0.1, max(oa, ob));
        r = mix(r, (ma * wa + mb * wb) / max(ws, 1e-4), ws > 1e-3 ? g : 0.0); gl_FragColor = vec4(max(${neg ? '-r' : 'r'}, 0.0), 0.0); }`,
    transparent: true, depthWrite: false, depthFunc: THREE.LessEqualDepth, toneMapped: false, side: THREE.DoubleSide,
    blending: THREE.CustomBlending, blendEquation: neg ? THREE.ReverseSubtractEquation : THREE.AddEquation, blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor });
  // 唱臂、配重在蓋子裡的倒影：拍蓋子的時候沒有唱臂 (唱臂會動)，所以從鏡子裡的鏡頭把立體唱臂再畫一次，照角度反射多少光加上去，順便擋掉它後面原本映出來的牆
  const armR = (neg, P) => new THREE.ShaderMaterial({ uniforms: { ...LB, ...P }, vertexShader: vs, fragmentShader: `uniform sampler2D raT; uniform float raG, raL; uniform vec3 raE, raW, bLo[5], bHi[5]; uniform mat4 raM, hInv; uniform vec4 raB; uniform int self; varying vec3 vW, vN; ${LID_PRE}
      float fr(float ci){ float e = 1.49, s2 = (1.0 - ci * ci) / (e * e), ct = sqrt(max(0.0, 1.0 - s2)), rs = (ci - e * ct) / (ci + e * ct), rp = (e * ci - ct) / (e * ci + ct); return 0.5 * (rs * rs + rp * rp); }
      vec3 tone(vec3 y){ vec3 c = 1.2 * y / (1.0 + y); return mix(c * 12.92, 1.055 * pow(max(c, vec3(0.0)), vec3(1.0 / 2.4)) - 0.055, step(vec3(0.0031308), c)); }
      void main(){ pre(false); vec4 c = raM * vec4(vW, 1.0); vec2 u = c.xy / c.w * 0.5 + 0.5; if (c.w <= 0.0 || u.x < 0.0 || u.y < 0.0 || u.x > 1.0 || u.y > 1.0) discard;
        vec4 A = texture2D(raT, raB.xy + u * raB.zw); if (A.a < 0.01) discard;
        // 前面還隔著幾片壓克力
        vec3 o = (hInv * vec4(cameraPosition, 1.0)).xyz, d = (hInv * vec4(vW, 1.0)).xyz - o; float n = 0.0;
        for (int i = 0; i < 5; i++) { if (i == self) continue; vec3 a = (bLo[i] - o) / d, b = (bHi[i] - o) / d, lo = min(a, b), hi = max(a, b); float t0 = max(lo.x, max(lo.y, lo.z)), t1 = min(hi.x, min(hi.y, hi.z)); if (t1 > t0 && t0 > 0.0 && t0 < 0.999) n += 1.0; }
        const vec3 tm = vec3(0.523, 0.470, 0.413); vec3 k = pow(tm, vec3(2.0 * n)); float ci = abs(dot(normalize(vN), normalize(cameraPosition - vW)));
        vec3 q = min(A.rgb / A.a, vec3(1.0)), bg = raW * pow(tm, vec3(2.0 * n + 2.0)), L = bg / (1.2 - bg);
        vec3 y = max(L + k * (fr(ci) * raG * A.a) * ((raL > 0.0 ? A.rgb / A.a * raL * vec3(0.9, 1.0, 1.15) : q / (1.2 - q)) - raE / (1.2 - raE)), vec3(0.0)), r = tone(y) - tone(L); gl_FragColor = vec4(max(${neg ? '-r' : 'r'}, 0.0), 0.0); }`,
    transparent: true, depthWrite: false, toneMapped: false, side: THREE.FrontSide,
    blending: THREE.CustomBlending, blendEquation: neg ? THREE.ReverseSubtractEquation : THREE.AddEquation, blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor });
  LIDBAKE_MATS = i => { const P = { pLo: { value: new THREE.Vector3() }, pHi: { value: new THREE.Vector3() }, wl: { value: [new THREE.Matrix4(), new THREE.Matrix4()] },
      raM: { value: new THREE.Matrix4() }, raB: { value: new THREE.Vector4() }, self: { value: i }, bLo: LB.bLo, bHi: LB.bHi, hInv: LB.hInv };
    const a = [armR(false, P), armR(true, P)]; a.forEach(m => { m.userData.armR = true; });
    return { P, list: [[T, 20], [a[0], 22], [a[1], 23], [Z, 24], [refl(false, P), 25], [refl(true, P), 26]] }; };
  return LIDBAKE_MATS;
}
// 停下來的時候先把最近那個左右角度的 25 格載好 (每格畫面上傳一張)；打遊戲時不載，開關蓋子用即時畫的
function updateLidBake(s, moving, e) {
  const P = s.photo, K = s.lidBake ||= { m: null, up: [], busy: false, set: null, next: null };
  if (K.m === null) { K.m = 0; fetch('/deck/lid_meta.json').then(r => r.ok ? r.json() : 0).then(m => { K.m = m; kick(); }).catch(() => {}); }
  s.hinge.updateWorldMatrix(true, false); LB.hInv.value.copy(s.hinge.matrixWorld).invert();   // 房間那層要知道蓋子現在在哪 (停著時也要)
  if (!K.m) { LB.lbOn.value = 0; return; }
  const m = K.m, az = (P.f - P.center) * P.step * 180 / Math.PI; let ai = 0; m.az.forEach((a, i) => { if (Math.abs(a - az) < Math.abs(m.az[ai] - az)) ai = i; });
  if (K.up.length && !(moving && K.on)) { const [N, j, bmp] = K.up.shift(); const t = new THREE.Texture(bmp); t.flipY = false; t.colorSpace = THREE.NoColorSpace; t.minFilter = THREE.LinearFilter; t.generateMipmaps = false; t.needsUpdate = true;
    s.renderer.initTexture(t); drop(t); if (j < 0) N.q = t; else N.r[j] = t;
    if (++N.n === m.k.length + 1) { const old = K.set; K.set = N; K.next = null; if (old) { old.q.dispose(); old.r.forEach(x => x.dispose()); } }
    kick(); }
  if (K.set && !K.warm && !moving && s.armBake?.use && !PERF().game) { K.warm = true; armMirror(s, s.renderer); s.armMir.at = performance.now(); }   // 倒影用的材質先編好，第一次開關蓋子才不會卡一下
  const settled = !moving && naAll(P) && performance.now() - (P.tazT || 0) > 500 && Math.abs(P.f - P.center - s.view.taz / P.step) < 1e-2;
  if (settled && !PERF().game && !K.next && !MS.sw && (K.set?.ai !== ai || K.set.mv !== mood.v)) {
    const N = K.next = { ai, mv: mood.v, r: [], q: null, n: 0 }, g = m.gap, fail = () => { K.up = K.up.filter(u => u[0] !== N); setTimeout(() => { if (K.next === N) { K.next = null; kick(); } }, 3000); };
    loadBmp(`/deck/lidq_${ai}.avif`, { imageOrientation: 'flipY' }).then(b => { K.up.push([N, -1, b]); kick(); }).catch(fail);
    const [w, h] = mood.spec.dom !== 'day' && mood.meta?.rcell || m.rcell;
    loadBmp(`/deck/lidr_${ai}.avif`, { imageOrientation: 'flipY' }, m.k.map((_, j) => [(j % m.cols) * (w + 2 * g) + g, Math.floor(j / m.cols) * (h + 2 * g) + g, w, h])).then(bs => { bs.forEach((b, j) => K.up.push([N, j, b])); kick(); }).catch(fail);
  }
  if (moving && !LB.lbOn.value && K.on == null) K.on = !!K.set && !s.swap;   // 開始動的那一刻決定，途中不換。剛轉過來、這個角度的還沒載好 → 先用手上那組 (反光位置差一點，還是比即時畫的像得多)
  if (!moving) K.on = null;
  LB.lbOn.value = moving && K.on ? 1 : 0; if (!LB.lbOn.value) return;
  const S0 = K.set, n = m.k.length, x = Math.max(0, Math.min(n - 1.0001, e * (n - 1))), j = Math.floor(x); LB.lbW.value = x - j;
  LB.lqT.value = S0.q; LB.lrA.value = S0.r[j]; LB.lrB.value = S0.r[j + 1]; LB.lbM.value.copy(P.vp[Math.round(P.center + m.az[S0.ai] * Math.PI / 180 / P.step)]); LB.lbBox.value.set(...m.crop);
  const [qw, qh] = m.qcell, [QW, QH] = m.qsize, g = m.gap; [LB.lqA, LB.lqB].forEach((u, i) => { const c = j + i; u.value.set(((c % m.cols) * (qw + 2 * g) + g) / QW, 1 - (Math.floor(c / m.cols) * (qh + 2 * g) + g + qh) / QH, qw / QW, qh / QH); });
  // 現在蓋子上的點 → 拍那張的時候它在哪
  const hq = s.hinge.quaternion.clone(); s.hinge.updateWorldMatrix(true, false); const inv = s.hinge.matrixWorld.clone().invert(); s.hingeNow = s.hinge.matrixWorld.clone(); LB.hInv.value.copy(inv);
  [0, 1].forEach(i => { s.hinge.quaternion.copy(s.hingeQ0).multiply(new THREE.Quaternion().setFromAxisAngle(X, LID_OPEN * (1 - m.k[j + i]))); s.hinge.updateWorldMatrix(false, false); LB.lbP.value[i].multiplyMatrices(s.hinge.matrixWorld, inv); });
  // 每一面在那兩格的位置 (反過來：世界 → 那一面自己的座標)
  [0, 1].forEach(i => { for (const L of s.lidPanels) { L.o.updateWorldMatrix(false, false); L.P.wl.value[i].multiplyMatrices(LB.lbP.value[i], LB.t1.multiplyMatrices(s.hingeNow, L.o.matrix)).invert(); } });
  s.hinge.quaternion.copy(hq); s.hinge.updateWorldMatrix(false, true);
  const T = P.meta.target, D = P.meta.dist, el = P.meta.el, a = m.az[S0.ai] * Math.PI / 180; LB.lbC.value.set(T[0] + D * Math.cos(el) * Math.sin(a), T[1] + D * Math.sin(el), T[2] + D * Math.cos(el) * Math.cos(a));
}
const FX = { dT: { value: null }, dK: { value: 0 }, dR: { value: new THREE.Vector4(1, 0, 0, 0) }, dO: { value: new THREE.Vector4(0, 0, 0, 1) }, fA: { value: null }, fB: { value: null }, fC: { value: null }, fD: { value: null }, fK: { value: 0 }, fL: { value: 0 }, fW: { value: new THREE.Vector4() },
  fM: { value: [new THREE.Matrix4(), new THREE.Matrix4()] }, fR: { value: [new THREE.Vector2(1, 0), new THREE.Vector2(1, 0)] }, fP: { value: new THREE.Vector4() },
  fO: { value: new THREE.Vector4() }, fBox: { value: [0, 1, 2, 3].map(() => new THREE.Vector4()) }, fCell: { value: [0, 1, 2, 3].map(() => new THREE.Vector4()) } };
const FX_GLSL = `uniform sampler2D fA, fB, fC, fD; uniform float fK, fL; uniform vec4 fW, fP, fO; uniform mat4 fM[2]; uniform vec2 fR[2]; uniform vec4 fBox[4], fCell[4];
  vec3 fxS(sampler2D t, sampler2D u, int i, mat4 m, vec3 p){ vec4 c = m * vec4(p, 1.0); vec2 q = (c.xy / c.w * 0.5 + 0.5 - fBox[i].xy) / fBox[i].zw;
    if (q.x <= 0.0 || q.y <= 0.0 || q.x >= 1.0 || q.y >= 1.0) return vec3(0.0);
    vec2 e = fCell[i].xy + q * fCell[i].zw; vec3 a = fL < 1.0 ? texture2D(t, e).rgb : vec3(0.0), b = fL > 0.0 ? texture2D(u, e).rgb : vec3(0.0); return mix(a, b, fL) - 128.0 / 255.0; }
  // 查唱片上的光影時不要查到唱片邊緣那圈亮邊 (轉過來會變成一顆黑點)
  vec2 inR(vec2 q){ vec2 d = q - fO.xz; float l = length(d), m = fO.w - 0.006; return l > m ? fO.xz + d * m / l : q; }
  // 唱片上的影子、倒影跟著唱臂繞底座轉 (兩個位置中間也對得準)；底座、面板上的光不轉，只混合
  vec3 fxAt(vec3 p){ if (fK <= 0.0) return vec3(0.0);
    vec3 a = p, b = p; vec2 d = p.xz - fP.xz;
    if (p.y > fO.y && distance(p.xz, fO.xz) < fO.w - 0.006) {
      a.xz = fP.xz + vec2(fR[0].x * d.x + fR[0].y * d.y, -fR[0].y * d.x + fR[0].x * d.y);
      b.xz = fP.xz + vec2(fR[1].x * d.x + fR[1].y * d.y, -fR[1].y * d.x + fR[1].x * d.y);
      a.xz = inR(a.xz); b.xz = inR(b.xz); }
    vec3 c = vec3(0.0);
    if (fW.x > 0.0) c += fW.x * fxS(fA, fC, 0, fM[0], a); if (fW.y > 0.0) c += fW.y * fxS(fA, fC, 1, fM[0], b);
    if (fW.z > 0.0) c += fW.z * fxS(fB, fD, 2, fM[1], a); if (fW.w > 0.0) c += fW.w * fxS(fB, fD, 3, fM[1], b);
    return sign(c) * max(vec3(0.0), abs(c) - 1.2 / 255.0) * fK; }
  // 暗 = 照比例變暗 (影子)，亮 = 直接加 (倒影、反射的光)；c 是螢幕編碼值
  vec3 fxMix(vec3 c, vec3 f){ return clamp(c * (1.0 + min(f, vec3(0.0)) * 255.0 / 128.0) + max(f, vec3(0.0)) * 1.2, 0.0, 1.0); }`;
function armBakeMat(U, cue) {
  return new THREE.ShaderMaterial({ uniforms: { ...U, un: { value: new THREE.Matrix4() }, cue: { value: cue ? 1 : 0 }, op: { value: 1 } },
    vertexShader: 'uniform mat4 un; varying vec3 vP; void main(){ vec4 w = modelMatrix * vec4(position, 1.0); vP = (un * w).xyz; gl_Position = projectionMatrix * viewMatrix * w; }',
    fragmentShader: `uniform sampler2D aA, aB, aC, aD; uniform float aL, op, cue, lit, hk; uniform vec4 aW; uniform mat4 aM[4], aM0[2]; uniform vec4 aBox[4], aCell[4]; varying vec3 vP;
      vec3 sm(sampler2D t, sampler2D u, int i, mat4 m){ vec4 c = m * vec4(vP, 1.0); vec2 q = clamp((c.xy / c.w * 0.5 + 0.5 - aBox[i].xy) / aBox[i].zw, 0.0, 1.0);
        vec2 e = aCell[i].xy + q * aCell[i].zw; if (lit < 0.5) return mix(texture2D(t, e).rgb, texture2D(u, e).rgb, aL);
        // 先換回光的強度，後面的混合、抗鋸齒、景深都用光的強度算 (直接平均螢幕顏色，細細的亮點會被沖淡)
        vec3 a = aL < 1.0 ? texture2D(t, e).rgb : vec3(0.0), b = aL > 0.0 ? texture2D(u, e).rgb : vec3(0.0); return mix(a / (hk - a), b / (hk - b), aL); }
      void main(){ vec3 c = vec3(0.0);
        if (aW.x > 0.0) c += aW.x * sm(aA, aC, 0, cue > 0.5 ? aM0[0] : aM[0]); if (aW.y > 0.0) c += aW.y * sm(aA, aC, 1, cue > 0.5 ? aM0[0] : aM[1]);
        if (aW.z > 0.0) c += aW.z * sm(aB, aD, 2, cue > 0.5 ? aM0[1] : aM[2]); if (aW.w > 0.0) c += aW.w * sm(aB, aD, 3, cue > 0.5 ? aM0[1] : aM[3]);
        gl_FragColor = vec4(c, op); if (lit > 0.5) return;
        #include <colorspace_fragment>
      }`, toneMapped: false, stencilWrite: true, stencilRef: 1, stencilFunc: THREE.AlwaysStencilFunc, stencilZPass: THREE.ReplaceStencilOp });
}
function loadArmBake(s) {
  const B = s.armBake; if (!B || B.bk) return;
  const skip = () => { if (!s.passOk) { s.passOk = true; kick(); } }; setTimeout(skip, 12000);   // 再慢也不等超過 12 秒
  fetch('/deck/arm_meta.json').then(r => r.ok ? r.json() : null).then(m => {
    if (!m) return skip();
    const V = () => [0, 1, 2, 3].map(() => new THREE.Vector4()), t = s.photo.meta;
    const U = { aA: { value: null }, aB: { value: null }, aC: { value: null }, aD: { value: null }, aL: { value: 0 }, lit: { value: 0 }, hk: { value: 1.02 }, aW: { value: new THREE.Vector4() },
      aM: { value: [0, 1, 2, 3].map(() => new THREE.Matrix4()) }, aM0: { value: [new THREE.Matrix4(), new THREE.Matrix4()] }, aBox: { value: V() }, aCell: { value: V() } };
    const inSwing = new Set(); s.swing.traverse(n => inSwing.add(n));
    const M = armBakeMat(U, false), C = armBakeMat(U, true), T = new THREE.Vector3(...t.target);
    // 拍的時候的鏡頭：跟照片同一台 (同仰角、同距離)，只是角度少一點
    const vp = m.az.map(d => { const a = d * Math.PI / 180, c = new THREE.PerspectiveCamera(t.vfov, t.w / t.h, 0.1, 10);
      c.position.set(T.x + t.dist * Math.cos(t.el) * Math.sin(a), T.y + t.dist * Math.sin(t.el), T.z + t.dist * Math.cos(t.el) * Math.cos(a)); c.lookAt(T); c.updateMatrixWorld();
      return new THREE.Matrix4().multiplyMatrices(c.projectionMatrix, c.matrixWorldInverse); });
    // 唱臂角度 0、放平時每個零件的位置 (拍的時候就是從這裡轉)
    const q = [s.pivot.quaternion.clone(), s.swing.quaternion.clone(), s.cue?.o.quaternion.clone()];
    s.pivot.quaternion.copy(s.pivotQ0); s.swing.quaternion.copy(s.swingQ0); if (s.cue) s.cue.o.quaternion.copy(s.cue.q0); s.scene.updateMatrixWorld(true);
    const w0 = s.swing.matrixWorld.clone(), c0 = s.cue?.o.matrixWorld.clone();
    s.pivot.quaternion.copy(q[0]); s.swing.quaternion.copy(q[1]); if (s.cue) s.cue.o.quaternion.copy(q[2]); s.scene.updateMatrixWorld(true);
    const K = { m, U, vp, w0, c0, M, C, mats: B.meshes.map(n => inSwing.has(n) ? M : C), tex: {}, hi: {}, up: [], on: false, t1: new THREE.Matrix4() };
    FX.fP.value.set(s.pivotW.x, 0, s.pivotW.z, 0); FX.fO.value.set(s.recC.x, s.recTop - 0.004, s.recC.z, REC_R);
    B.bk = K; kick(); prePass(s);
  }).catch(skip);
}
// 小圖 (三分之一大)：每個角度 × 兩組蓋子全部載好放著 → 左右轉、開關蓋子、唱臂走到哪裡都不用等；停下來才換現在這兩個角度的大圖
const armSrc = (K, k, full) => [`/deck/${k}.avif`, { imageOrientation: 'flipY', ...(full ? { strip: 1 } : { resizeWidth: Math.round(K.m.size[k.split('_')[0]][0] / 3), resizeQuality: 'high' }) }];
function armTex(k, bmp) { const t = new THREE.Texture(bmp); t.flipY = false; t.colorSpace = k.startsWith('armfx') ? THREE.NoColorSpace : THREE.SRGBColorSpace;
  t.minFilter = THREE.LinearFilter; t.generateMipmaps = false; t.needsUpdate = true; return t; }
function pumpArmBake(s) {
  const K = s.armBake?.bk; if (!K) return;
  const cur = s.lid.open ? 'open' : 'closed', az = (s.photo.f - s.photo.center) * s.photo.step * 180 / Math.PI;
  K.tv ||= {};   // 小圖是哪一次換光載的 (舊了就在背景重載，好了才換掉)
  const put = (map, k, full) => {
    const nv = mood.v; if (!map[k]) map[k] = null; if (!full) K.tv[k] = nv; K.busy = (K.busy || 0) + 1;
    loadBmp(...armSrc(K, k, full)).then(bmp => {
        K.busy--; if (!(k in map) || nv !== mood.v) { bmp.close(); if (full && map[k] === null) delete map[k]; kick(); return; }
        K.up.push([map, k, armTex(k, bmp), nv]); kick();
      }).catch(() => { K.busy--; setTimeout(() => { if (map[k] === null) delete map[k]; if (!full && K.tv[k] === nv) K.tv[k] = -1; kick(); }, 1000); });
  };
  if (K.up.length) { const [map, k, t, nv] = K.up[0], ok = k in map && nv === mood.v; if (ok && !upTex(s.renderer, t)) kick(); else if (K.up.shift(), ok) { const old = map[k]; map[k] = t; if (old) { old.dispose(); old.image?.close?.(); } } else { t.dispose(); t.image.close(); if (map === K.hi && map[k] === null) delete map[k]; } if (K.up.length) kick(); }   // 一格最多上傳一張
  while ((K.busy || 0) < 3) {
    let best = null, bd = 1e9;
    for (const L of ['open', 'closed']) K.m.az.forEach((a, i) => { for (const f of ['arm', 'armfx']) { const k = `${f}_${L}_${String(i).padStart(2, '0')}`; if (k in K.tex && K.tv[k] === mood.v) continue;
      const d = Math.abs(a - az) + (L === cur ? 0 : 100); if (d < bd) { bd = d; best = k; } } });
    if (!best) break; put(K.tex, best, false);
  }
  // 大圖：停下來才載；離開了就放掉
  const want = new Set(); if (K.near && (s.lid.k === 0 || s.lid.k === 1)) for (const i of K.near) for (const f of ['arm', 'armfx']) want.add(`${f}_${cur}_${String(i).padStart(2, '0')}`);
  if (s.lid.k > 0 && s.lid.k < 1) K.mv = performance.now();   // 蓋子停好、淡入結束 (0.4 秒) 後才上傳大圖
  const still = performance.now() - (s.photo.tazT || 0) > 300 && performance.now() - (K.mv || 0) > 700 && Math.abs(s.photo.f - s.photo.center - s.view.taz / s.photo.step) < 1e-2;
  const lidMv = s.lid.k > 0 && s.lid.k < 1;   // 蓋子在動：手上的大圖先留著 (不然唱臂會突然變糊)
  if (still && !PERF().game && K.near) for (const i of K.near) want.add(`arm_${cur === 'open' ? 'closed' : 'open'}_${String(i).padStart(2, '0')}`);   // 另一種蓋子狀態的唱臂也先載好
  if (still && !PERF().game) for (const k of want) if (!(k in K.hi) && (K.busy || 0) < 3) put(K.hi, k, true);
  if (!lidMv) for (const k in K.hi) if (!want.has(k)) { const t = K.hi[k]; delete K.hi[k]; if (t) { t.dispose(); t.image?.close?.(); } }
}
const rotY = (o, a, c) => { const x = Math.cos(a), z = Math.sin(a); return o.set(x, 0, z, c.x - x * c.x - z * c.z, 0, 1, 0, 0, -z, 0, x, c.z + z * c.x - x * c.z, 0, 0, 0, 1); };
// 每格：選最接近的角度 × 位置 (各兩個)，算混合比例；圖還沒好就先用即時算的唱臂
function updateArmBake(s, ang, lidE) {
  const B = s.armBake, K = B?.bk; FX.fK.value = 0; if (!K || !s.photo) return false;
  const P = s.photo, m = K.m, az = (P.f - P.center) * P.step * 180 / Math.PI, U = K.U;
  const seg = (arr, v) => { const up = arr[1] > arr[0]; let i = 0; while (i < arr.length - 2 && (up ? v > arr[i + 1] : v < arr[i + 1])) i++;
    return [i, Math.max(0, Math.min(1, (v - arr[i]) / (arr[i + 1] - arr[i])))]; };
  const [ai, aw] = m.az.length > 1 ? seg(m.az, az) : [0, 0], [pi, pw] = seg(m.poses, ang), aj = Math.min(ai + 1, m.az.length - 1);
  const e = Math.max(0, Math.min(1, lidE)), n2 = i => String(i).padStart(2, '0');
  if (!K.none) { K.none = new THREE.DataTexture(new Uint8Array([128, 128, 128, 255]), 1, 1); K.none.needsUpdate = true; }
  K.near = aw < 1e-3 ? [ai] : aw > 0.999 ? [aj] : [ai, aj]; pumpArmBake(s);
  const get = (f, L, i, w) => { const k = `${f}_${L}_${n2(i)}`; return K.hi[k] || K.tex[k] || (w > 0 ? null : K.none); };
  const set = f => [get(f, 'open', ai, e * (1 - aw)), get(f, 'open', aj, e * aw), get(f, 'closed', ai, (1 - e) * (1 - aw)), get(f, 'closed', aj, (1 - e) * aw)];
  const A = set('arm'), F = set('armfx');
  if (A.some(t => !t) || F.some(t => !t)) return false;
  [U.aA.value, U.aB.value, U.aC.value, U.aD.value] = A; [FX.fA.value, FX.fB.value, FX.fC.value, FX.fD.value] = F;
  U.aL.value = FX.fL.value = 1 - e;
  U.aW.value.set((1 - aw) * (1 - pw), (1 - aw) * pw, aw * (1 - pw), aw * pw); FX.fW.value.copy(U.aW.value);
  [[ai, pi], [ai, pi + 1], [aj, pi], [aj, pi + 1]].forEach(([a, p], i) => {
    U.aM.value[i].multiplyMatrices(K.vp[a], rotY(K.t1, m.poses[p], s.pivotW));
    U.aBox.value[i].set(...m.arm[a][p].slice(0, 4)); U.aCell.value[i].set(...m.arm[a][p].slice(4));
    FX.fBox.value[i].set(...m.fx[a][p].slice(0, 4)); FX.fCell.value[i].set(...m.fx[a][p].slice(4)); });
  U.aM0.value[0].copy(K.vp[ai]); U.aM0.value[1].copy(K.vp[aj]); FX.fM.value[0].copy(K.vp[ai]); FX.fM.value[1].copy(K.vp[aj]);
  [pi, pi + 1].forEach((p, i) => { const d = m.poses[p] - ang; FX.fR.value[i].set(Math.cos(d), Math.sin(d)); });
  s.swing.updateWorldMatrix(true, false); K.M.uniforms.un.value.copy(s.swing.matrixWorld).invert().premultiply(K.w0);
  if (s.cue) { s.cue.o.updateWorldMatrix(true, false); K.C.uniforms.un.value.copy(s.cue.o.matrixWorld).invert().premultiply(K.c0); }
  FX.fK.value = B.x ?? 0;
  return true;
}
// 唱臂在蓋子每一面裡的倒影：鏡頭對那一面做鏡像，對準唱臂拍一小張 (一張大圖分 6 格)
const RA = 640;
function armMirror(s, R) {
  s.LB = LB; const M = s.armMir ||= { rt: new THREE.WebGLRenderTarget(RA * 3, RA * 2, { type: THREE.HalfFloatType, samples: 4 }), cam: new THREE.PerspectiveCamera(20, 1, 0.1, 10), box: new THREE.Box3(), c: new THREE.Vector3(), n: new THREE.Vector3(), p: new THREE.Vector3(), q: new THREE.Vector3(), sz: new THREE.Vector3(), cc: new THREE.Color() };
  if (s.noArmMir || !s.armBake.use) { for (const L of s.lidPanels) L.ar.forEach(t => { t.visible = false; }); return; }
  const keep = s.armBake.meshes.map(n => n.material); if (LB.raL.value) s.armBake.meshes.forEach((n, i) => { n.material = s.armBake.real[i]; });
  M.box.makeEmpty(); for (const n of s.armBake.meshes) if (n.visible) M.box.expandByObject(n);
  M.box.getCenter(M.c); const rad = M.box.getSize(M.sz).length() / 2; R.getClearColor(M.cc); const ca = R.getClearAlpha(), ac = R.autoClear; R.autoClear = false; 
  s.lidPanels.forEach((L, i) => {
    const h = L.hb, d = M.sz.copy(h.max).sub(h.min), ax = d.x < d.y && d.x < d.z ? 0 : d.y < d.z ? 1 : 2;
    M.n.set(0, 0, 0).setComponent(ax, 1).transformDirection(s.hinge.matrixWorld); h.getCenter(M.p).applyMatrix4(s.hinge.matrixWorld);
    let sc = M.q.copy(s.camera.position).sub(M.p).dot(M.n); if (sc < 0) { sc = -sc; M.n.negate(); }
    M.p.addScaledVector(M.n, d.getComponent(ax) / 2); sc -= d.getComponent(ax) / 2;
    L.on = sc > 0.02 && M.q.copy(M.c).sub(M.p).dot(M.n) > 0;   // 鏡頭和唱臂在這一面的同一側才看得到倒影
    L.ar.forEach(t => { t.visible = L.on; }); if (!L.on) return;
    const c = M.cam; c.position.copy(s.camera.position).addScaledVector(M.n, -2 * sc); const dist = c.position.distanceTo(M.c);
    c.fov = 2 * THREE.MathUtils.radToDeg(Math.asin(Math.min(0.9, rad / dist))); c.near = Math.max(0.05, dist - rad * 1.2); c.far = dist + rad * 1.2; c.up.set(0, 1, 0); c.lookAt(M.c); c.updateProjectionMatrix(); c.updateMatrixWorld(); c.layers.set(3);
    const x = i % 3, y = i > 2 ? 1 : 0; M.rt.viewport.set(x * RA, y * RA, RA, RA); M.rt.scissor.set(x * RA, y * RA, RA, RA); M.rt.scissorTest = true; R.setRenderTarget(M.rt);
    R.setClearColor(0x000000, 0); R.clear(true, true, false); R.render(s.scene, c);
    L.P.raM.value.multiplyMatrices(c.projectionMatrix, c.matrixWorldInverse); L.P.raB.value.set(x / 3, y / 2, 1 / 3, 1 / 2);
  });
  if (LB.raL.value) s.armBake.meshes.forEach((n, i) => { n.material = keep[i]; });
  LB.raT.value = M.rt.texture; R.setRenderTarget(null); R.setClearColor(M.cc, ca); R.autoClear = ac;
}
const DOF_AP = 0.06 / 1.2 / 3.2;   // 光圈直徑 (公尺)：Blender 鏡頭 60mm ÷ 照片外擴 1.2 倍 ÷ f/3.2
function dofInit(s, P, R) {
  let D = s.dof;
  const W = R.domElement.width, H = R.domElement.height;
  if (!D) {
    const rt = new THREE.WebGLRenderTarget(W, H, { type: THREE.HalfFloatType, samples: PERF().noMsaa ? 0 : 4, depthTexture: new THREE.DepthTexture(W, H) });
    const mat = new THREE.ShaderMaterial({ extensions: { fragDepth: true },
      uniforms: { fin: { value: 0 }, ipv: { value: new THREE.Matrix4() }, camP: { value: new THREE.Vector3() }, haze: { value: 0.003 }, gain: { value: new THREE.Vector3(0.75, 0.98, 1.36) }, hInv: LB.hInv, bLo: LB.bLo, bHi: LB.bHi, lrA: LB.lrA, lrB: LB.lrB, lbW: LB.lbW, lbM: LB.lbM, lbP: LB.lbP, lbBox: LB.lbBox, tC: { value: rt.texture }, tD: { value: rt.depthTexture }, px: { value: new THREE.Vector2() }, near: { value: 0.1 }, far: { value: 10 },
        raw: { value: 0 }, wide: { value: 0 }, hk: { value: 1.02 }, soft: { value: new THREE.Vector3(1, 1, 1) }, focus: { value: 2 }, k: { value: 1 }, base: { value: 0.8 }, rmax: { value: 8 }, op: { value: 1 }, agxLut: AGX.lut, agxOn: AGX.on },
      vertexShader: 'void main(){ gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: `#include <packing>
        uniform sampler2D tC, tD; uniform vec2 px; uniform float near, far, focus, k, base, rmax, op, raw, hk; uniform vec3 soft;
        uniform float fin, haze, lbW; uniform mat4 ipv, hInv, lbM, lbP[2]; uniform vec3 camP, gain, bLo[5], bHi[5]; uniform sampler2D lrA, lrB; uniform vec4 lbBox;
        // 蓋子在動、唱臂在壓克力後面：用光的強度算「穿過幾片 + 前面那片的反光」。直接拿螢幕顏色去乘，暗的地方會霧、亮點會不見
        vec3 lrAt(sampler2D t, vec3 p){ vec4 c = lbM * vec4(p, 1.0); vec3 v = (texture2D(t, clamp((c.xy / c.w * 0.5 + 0.5 - lbBox.xy) / lbBox.zw, 0.0, 1.0)).rgb * 255.0 - 128.0) / 127.0; return pow(max(v, vec3(0.0)), vec3(1.0 / 0.7)); }
        vec4 lidOver(vec4 c, vec2 uv){
          float z = 1.0; for (int i = 0; i < 9; i++) { vec2 u = uv + vec2(float(i - (i / 3) * 3 - 1), float(i / 3 - 1)) * px; if (texture2D(tC, u).a > 0.5) z = min(z, texture2D(tD, u).x); }
          if (z >= 1.0) return vec4(0.0);
          vec4 w = ipv * vec4(uv * 2.0 - 1.0, z * 2.0 - 1.0, 1.0); vec3 W = w.xyz / w.w, o = (hInv * vec4(camP, 1.0)).xyz, d = (hInv * vec4(W, 1.0)).xyz - o; float n = 0.0, t = 9.0;
          for (int i = 0; i < 5; i++) { vec3 a = (bLo[i] - o) / d, b = (bHi[i] - o) / d, lo = min(a, b), hi = max(a, b); float t0 = max(lo.x, max(lo.y, lo.z)), t1 = min(hi.x, min(hi.y, hi.z)); if (t1 > t0 && t0 > 0.0 && t0 < 1.0) { n += 1.0; t = min(t, t0); } }
          if (n < 0.5) return vec4(0.0);
          vec3 F = camP + (W - camP) * t, r = max(mix(lrAt(lrA, (lbP[0] * vec4(F, 1.0)).xyz), lrAt(lrB, (lbP[1] * vec4(F, 1.0)).xyz), lbW) - 0.12, vec3(0.0)); r = pow(r, vec3(2.2));
          vec3 q = clamp(c.rgb, 0.0, 1.0), y = q / (1.2 - q) * pow(vec3(0.523, 0.470, 0.413) * 0.98, vec3(2.0 * n)) * gain + haze + r / (1.2 - min(r, vec3(1.0)));
          y = 1.2 * y / (1.0 + y); return vec4(mix(y * 12.92, 1.055 * pow(y, vec3(1.0 / 2.4)) - 0.055, step(vec3(0.0031308), y)), smoothstep(0.6, 1.0, c.a)); }
        // 唱臂圖的深度裡也有擋在前面的底座 (顏色是空的)：那些點當成空白
        float dz(vec2 u){ return texture2D(tC, u).a < 0.004 ? 1.0 : texture2D(tD, u).x; }
        // 光追貼圖存的是「螢幕顏色」：先換回光的強度再糊 (真的鏡頭是先糊光線、底片才壓縮亮度，小亮點糊開還是亮的)
        vec4 tk(vec2 u){ return texture2D(tC, u); }   // 光追貼圖畫進來的時候就已經換成光的強度
        ${AGX_GLSL}
        float coc(float d){ if (d >= 1.0) return 0.0; float z = -perspectiveDepthToViewZ(d, near, far);
          return max(base, k * abs(z - focus) / z) * 0.5; }   // 半徑 (像素)
        void main(){
          vec2 uv = gl_FragCoord.xy * px;
          vec4 c0 = tk(uv); float d0 = dz(uv), r0 = coc(d0);
          // 先粗看附近最大的模糊圈 → 這個像素要取樣的範圍 (範圍跟著實際模糊大小，邊緣才不會一圈一圈)
          float R = r0;
          for (int i = 0; i < 12; i++) { float fi = float(i) + 0.5, rr = rmax * sqrt(fi / 12.0), th = fi * 2.39996;
            float d = dz(uv + vec2(cos(th), sin(th)) * rr * px); if (d < 1.0) { float r = coc(d); if (r + 1.0 >= rr) R = max(R, r); } }
          if (R < 0.3) { if (c0.a < 0.004) discard; R = 0.3; }
          vec4 acc = c0; float wsum = 1.0;
          for (int i = 0; i < 32; i++) {
            float fi = float(i) + 0.5, rr = R * sqrt(fi / 32.0), th = fi * 2.39996;
            vec2 u = uv + vec2(cos(th), sin(th)) * rr * px; float d = dz(u);
            // 唱臂上的點：它自己的模糊圈蓋得到這裡才算；空白處：一律算 (邊緣自然變半透明)
            float w = d >= 1.0 ? 1.0 : smoothstep(rr - 0.6, rr + 0.6, coc(d));
            acc += tk(u) * w; wsum += w;
          }
          vec4 c = acc / wsum * op;     // op：跟照片裡的唱臂交叉淡化 (整支一起淡，不會看到裡面的零件)
          if (c.a < 0.004) discard;
          gl_FragColor = vec4(c.rgb / c.a, 1.0); if (raw > 0.5) gl_FragColor.rgb *= hk / (1.0 + gl_FragColor.rgb);
          if (fin > 0.5) { vec4 f = lidOver(vec4(gl_FragColor.rgb, c.a), uv); if (f.a <= 0.0) discard; gl_FragColor = vec4(f.rgb * f.a, f.a); return; }
          if (raw > 0.5) { vec3 q = max(gl_FragColor.rgb, vec3(0.0)); gl_FragColor.rgb = mix(q * 12.92, 1.055 * pow(q, vec3(1.0 / 2.4)) - 0.055, step(vec3(0.0031308), q)); }   // 光追貼圖：已經是成品顏色
          else if (agxOn > 0.5) gl_FragColor.rgb = agxBlender(gl_FragColor.rgb);   // Blender 的顯示轉換 (輸出就是螢幕用的 sRGB)
          else {
          #include <tonemapping_fragment>
          #include <colorspace_fragment>
          }
          if (c0.a < 0.5) gl_FragColor.rgb *= soft;   // 形狀外面那圈模糊的邊：蓋子那幾層不會疊到它，在這裡染成透過蓋子看的顏色
          // 光追貼圖 + 蓋子關著：邊緣外圍前面也有霧霧的反光 (= 後面照片大半留著)，不然配重外圍一圈黑邊
          if (raw > 0.5 && c0.a < 0.5 && soft.x < 1.0) { gl_FragColor = vec4(gl_FragColor.rgb * 0.5 * c.a, 0.2 * c.a); return; }
          // 輪廓裡面那一圈：後面的照片已經透過蓋子了，不能混進來再被蓋子染一次 (一圈黑點) → 整格算唱臂
          if (raw > 0.5 && soft.x < 1.0) { gl_FragColor.a = 1.0; return; }
          gl_FragColor = vec4(gl_FragColor.rgb * c.a, c.a);
        }`,
      transparent: true, depthTest: false, depthWrite: false, toneMapped: true, premultipliedAlpha: true,
      blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor, blendSrcAlpha: THREE.OneFactor, blendDstAlpha: THREE.OneMinusSrcAlphaFactor });
    // 深度、「這裡是即時畫的東西」的記號 (蓋子要疊在上面)：只寫在唱臂真的蓋到的地方，不寫在模糊的邊上
    // (寫在邊上 → 照片裡已經有蓋子的地方又被染一次，唱臂外圍一圈黑點)
    const mark = new THREE.ShaderMaterial({ extensions: { fragDepth: true }, uniforms: mat.uniforms, vertexShader: mat.vertexShader,
      fragmentShader: 'uniform float wide; ' + ARM_AREA + 'uniform sampler2D tC, tD; uniform vec2 px; void main(){ gl_FragColor = vec4(0.0); if (wide > 0.5) { float a = armZ(tC, tD, px); if (a > 1.5) discard; gl_FragDepthEXT = a; return; } vec2 uv = gl_FragCoord.xy * px; if (texture2D(tC, uv).a < 0.5) discard; float d = 1.0; for (int i = 0; i < 9; i++) { vec2 u = uv + vec2(float(i - (i / 3) * 3 - 1), float(i / 3 - 1)) * px; if (texture2D(tC, u).a > 0.5) d = min(d, texture2D(tD, u).x); } gl_FragDepthEXT = d; gl_FragColor = vec4(0.0); }',
      colorWrite: false, depthTest: true, depthFunc: THREE.AlwaysDepth, depthWrite: true, toneMapped: false,
      stencilWrite: true, stencilRef: 1, stencilFunc: THREE.AlwaysStencilFunc, stencilZPass: THREE.ReplaceStencilOp });
    const quad = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), mat); quad.frustumCulled = false;
    const mk = new THREE.Mesh(quad.geometry, mark); mk.frustumCulled = false; mk.renderOrder = 1; quad.add(mk);
    const sc = new THREE.Scene(); sc.add(quad);
    D = s.dof = { rt, mat, quad, mk, sc, box: new THREE.Box3(), v: new THREE.Vector3(), cc: new THREE.Color(), occ: new THREE.MeshBasicMaterial({ colorWrite: false, side: THREE.DoubleSide }) };
  }
  return D;
}
function armDof(s, P, R, quiet) {
  const D = dofInit(s, P, R), W = R.domElement.width, H = R.domElement.height;
  if (D.rt.width !== W || D.rt.height !== H) D.rt.setSize(W, H);
  const cam = s.camera, U = D.mat.uniforms, pr = R.getPixelRatio();
  U.px.value.set(1 / W, 1 / H); U.near.value = cam.near; U.far.value = cam.far;
  U.focus.value = D.v.copy(s.target).applyMatrix4(cam.matrixWorldInverse).z * -1;
  const full = cam.view && cam.view.enabled ? cam.view.fullHeight : H / pr;
  U.k.value = (s.dofK ?? (s.armBake.use ? 0.7 : 2)) * DOF_AP / (U.focus.value - 0.05) * (full * pr / (2 * Math.tan(THREE.MathUtils.degToRad(cam.fov) / 2)));   // 模糊圈直徑 = k·|z − 對焦距離| / z (像素)
  // ×2：理論值 (同光圈、同焦距) 算出來比 Blender 照片清楚一倍 (Cycles 的景深雜訊被降噪抹得更糊)；跟 Blender 同角度的配重、唱頭逐格比過，2 倍最像，3 倍以上邊緣會出黑弧
  U.base.value = (s.dofBase ?? (s.armBake.use ? 0 : 0.75)) * pr;     // 照片本身的柔度 (Cycles 降噪 + 縮放)：即時畫的也要一樣柔
  U.rmax.value = Math.max(2, Math.min(14, (s.dofR ?? 6) * pr)); U.op.value = s.armBake.x ?? 1; U.raw.value = s.armBake.use ? 1 : 0; U.hk.value = s.dofH ?? 1.02; U.soft.value.set(1, 1, 1); if (P.exact && P.lidSet === 'closed') U.soft.value.set(0.53, 0.48, 0.43);
  if (LB.lbOn.value) { armMirror(s, R); s.armMir.at = performance.now(); }
  // 1. 一般的東西 (不含唱臂、蓋子)
  cam.layers.set(0); R.render(s.scene, cam);
  // 2. 唱臂畫到另一張圖
  R.getClearColor(D.cc); const ca = R.getClearAlpha();
  R.setRenderTarget(D.rt); R.setClearColor(0x000000, 0); R.clear(true, true, false);
  // 先把擋在前面的東西 (萬向節、升降桿…) 的深度畫進去：唱臂穿過底座的那段才會被擋住
  if (!s.noOcc) { const ov = s.scene.overrideMaterial; s.scene.overrideMaterial = D.occ; cam.layers.set(5); R.render(s.scene, cam); s.scene.overrideMaterial = ov; }
  const bu = s.armBake.bk?.U; if (bu) { bu.lit.value = 1; bu.hk.value = U.hk.value; }
  cam.layers.set(3); const ac = R.autoClear; R.autoClear = false; R.render(s.scene, cam); R.autoClear = ac; if (bu) bu.lit.value = 0;
  R.setRenderTarget(null); R.setClearColor(D.cc, ca);
  // 蓋子完全打開：蓋子整片在唱臂後面 → 先畫蓋子再疊唱臂 (唱臂邊緣半透明的地方才會透出染過色的背景，不會一圈亮點)；其他時候蓋子在唱臂前面，最後才畫
  const lidBack = s.lid.k === 1; D.mk.visible = !lidBack;
  if (lidBack) { cam.layers.set(4); R.render(s.scene, cam); }
  U.wide.value = LB.lbOn.value; if (LB.lbOn.value) { LB.lpC.value = D.rt.texture; LB.lpD.value = D.rt.depthTexture; LB.lpPx.value.set(1 / W, 1 / H); LB.lpOn.value = 1; cam.layers.set(6); R.render(s.scene, cam); LB.lpOn.value = 0; LB.lpC.value = LB.lpD.value = null; }   // 蓋子在唱臂後面的那幾面先畫
  // 3. 模糊後疊回來 (只畫唱臂附近那一塊)
  const P0 = P.bgQuad; D.quad.position.copy(P0.position); D.quad.scale.copy(P0.scale);
  let sx = 0, sy = 0, sw = W / pr, sh = H / pr;
  if (!quiet) {
    D.box.makeEmpty(); for (const n of s.armBake.meshes) if (n.visible) D.box.expandByObject(n);
    let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    for (let i = 0; i < 8; i++) { D.v.set(i & 1 ? D.box.max.x : D.box.min.x, i & 2 ? D.box.max.y : D.box.min.y, i & 4 ? D.box.max.z : D.box.min.z).project(cam);
      x0 = Math.min(x0, D.v.x); x1 = Math.max(x1, D.v.x); y0 = Math.min(y0, D.v.y); y1 = Math.max(y1, D.v.y); }
    const m = U.rmax.value / pr + 2, cw = W / pr, ch = H / pr;
    sx = Math.max(0, (x0 + 1) / 2 * cw - m); sy = Math.max(0, (y0 + 1) / 2 * ch - m);
    sw = Math.min(cw, (x1 + 1) / 2 * cw + m) - sx; sh = Math.min(ch, (y1 + 1) / 2 * ch + m) - sy;
    if (sw > 0 && sh > 0) { R.setScissor(sx, sy, sw, sh); R.setScissorTest(true); R.render(D.sc, P.bgCam); R.setScissorTest(false); }
  } else R.render(D.sc, P.bgCam);
  // 4. 蓋子
  if (!lidBack) { const L = P.projU; L.armT.value = D.rt.texture; L.armPx.value.set(1 / W, 1 / H); L.armOn.value = s.armBake.use && P.lidSet === 'closed' ? (P.exact ? 1 : 2) : 0;
    cam.layers.set(4); R.render(s.scene, cam); L.armOn.value = 0; L.armT.value = null;
    if (LB.lbOn.value && U.raw.value && !s.noFin && sw > 0 && sh > 0) {   // 蓋子後面的唱臂：最後用光的強度重算一次
      U.fin.value = 1; U.ipv.value.multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse).invert(); U.camP.value.copy(cam.position); D.mk.visible = false;
      R.setScissor(sx, sy, sw, sh); R.setScissorTest(true); R.render(D.sc, P.bgCam); R.setScissorTest(false); U.fin.value = 0; D.mk.visible = true; } }
  cam.layers.set(0); cam.layers.enable(3); cam.layers.enable(4);
  return true;
}
// x：0 = 照片裡光追的唱臂，1 = 即時畫的；中間 = 即時畫的半透明疊在照片上 (照片那邊同時換成沒有唱臂的，見 xK)
function setArmBake(s, x) {
  const B = s.armBake;
  if (B.xs === x) return; B.xs = x;
  const on = x === 0;
  if (on !== B.on) { B.on = on; B.meshes.forEach((n, i) => { n.material = on ? STATIC : B.use?.[i] || B.real[i]; n.castShadow = !on; }); s.renderer.shadowMap.needsUpdate = true; s.shKey = null; }
  if (B.bk) for (const m of [B.bk.M, B.bk.C]) { const t = x < 1 && !!PERF().game; if (m.transparent !== t) { m.transparent = t; m.needsUpdate = true; } m.uniforms.op.value = t ? x : 1; }
  if (!B.mats) { B.mats = [...new Set(B.real)]; B.op = B.mats.map(m => [m.transparent, m.opacity]); }
  const fade = x < 1 && PERF().game;   // 平常淡化在景深那一步整支一起做；打遊戲時沒有那一步 → 材質半透明
  B.mats.forEach((m, i) => { const t = fade || B.op[i][0]; if (m.transparent !== t) { m.transparent = t; m.needsUpdate = true; } m.opacity = fade ? x * B.op[i][1] : B.op[i][1]; });
  if (B.shadow) { B.shadow.visible = !on && !B.use; B.shadow.material.opacity = 0.3 * x; }   // 照片裡已經有唱臂的影子
  s.full = true; kick();
}
// 第一格之前先把著色程式交給顯示卡驅動在背景編好 (不然第一格要等一秒多，整個網頁凍住)；最多等 5 秒
async function precompile(s) {
  const R = s.renderer, add = (o, n, c = s.camera) => { try { R.compile(o, c, n); } catch (e) { console.warn('[deck] precompile', e); } };
  try {
    // 封面還沒放上去，先借一張空白的：有圖和沒圖是兩版程式，等一下用的是有圖的
    const lm = s.label.material, m0 = lm.map, blank = m0 ? null : new THREE.DataTexture(new Uint8Array([255, 255, 255, 255]), 1, 1), sleeve = [];
    if (blank) { blank.colorSpace = THREE.SRGBColorSpace; lm.map = blank; s.scene.traverse(o => { if (o.material?.defines?.COVER_ON === 'false') sleeve.push(o.material); }); for (const m of sleeve) m.defines.COVER_ON = 'true'; }
    await compileSlow(R, s.scene, s.camera); await rest(); if (s.photo) add(s.photo.bgScene, null, s.photo.bgCam); await rest();
    if (blank) { lm.map = null; for (const m of sleeve) m.defines.COVER_ON = 'false'; blank.dispose(); }
    if (s.photo?.masks) { R.setRenderTarget(s.photo.masks.rt[0]); add(s.photo.masks.scene); R.setRenderTarget(null); await rest(); }
    // 算影子用的程式 (three 自己在裡面做的材質，compile 不會編到)：有圖、沒圖 × 三種面各一支
    { const rt = new THREE.WebGLRenderTarget(4, 4), g = new THREE.PlaneGeometry(1, 1), map = new THREE.DataTexture(new Uint8Array(4), 1, 1), kinds = new Set(); map.colorSpace = THREE.SRGBColorSpace; R.setRenderTarget(rt);
      s.scene.traverse(o => { const m = o.material; if (o.isMesh && m && !Array.isArray(m)) kinds.add(`${m.map ? 1 : 0}${m.shadowSide ?? [THREE.BackSide, THREE.FrontSide, THREE.DoubleSide][m.side]}`); });
      for (const k of kinds) { add(new THREE.Mesh(g, new THREE.MeshDepthMaterial({ depthPacking: THREE.RGBADepthPacking, map: +k[0] ? map : null, side: +k[1] })), s.scene); await breathe(); }
      R.setRenderTarget(null); rt.dispose(); }
    const B = s.armBake;
    if (B) {   // 唱臂另外畫在一張高動態的圖上，用的是另一版程式
      const only = { traverse: f => B.meshes.forEach(f), traverseVisible() {} }, rt = new THREE.WebGLRenderTarget(4, 4, { type: THREE.HalfFloatType, samples: PERF().noMsaa ? 0 : 4 }), keep = B.meshes.map(n => n.material);
      R.setRenderTarget(rt); await compileSlow(R, only, s.camera, s.scene); B.meshes.forEach((n, i) => { n.material = B.real[i]; }); await compileSlow(R, only, s.camera, s.scene); B.meshes.forEach((n, i) => { n.material = keep[i]; });
      R.setRenderTarget(null); rt.dispose();
    }
    await settle(R);
    // 印字、紋路這些大圖先一張一張送進顯示卡，不要全部擠在第一格
    const T = new Set(), pick = m => { if (m) for (const v of [...Object.values(m), ...Object.values(m.uniforms || {}).map(u => u?.value)]) if (v?.isTexture && !v.isRenderTargetTexture && v.image instanceof HTMLCanvasElement) T.add(v); };
    s.scene.traverse(o => [o.material].flat().forEach(pick)); s.photo?.bgScene.traverse(o => pick(o.material));
    if (s.photo) { await rest(); FX.dT.value ||= dustTex(); T.add(FX.dT.value); await rest(); }
    for (const t of T) { R.initTexture(t); await new Promise(r => setTimeout(r, 4)); }
  } catch (e) { console.warn('[deck] precompile', e); }
  return s;
}
// 等驅動在背景編完，再一個一個問變數位置 (第一次問要等顯示卡，一次問完會卡一下)
const asked = new WeakSet();
// 等顯示卡把前面排隊的做完：隊伍還很長的時候去問它事情，整個畫面會跟著等
async function drained(R) {
  const gl = R.getContext(), f = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0); gl.flush(); if (!f) return;
  for (let i = 0; i < 100 && gl.getSyncParameter(f, gl.SYNC_STATUS) !== gl.SIGNALED; i++) await new Promise(r => setTimeout(r, 8)); gl.deleteSync(f);
}
async function settle(R) {
  for (let i = 0; i < 250 && !R.info.programs.every(p => asked.has(p) || p.isReady()); i++) await new Promise(r => setTimeout(r, 20));
  await drained(R);
  for (const p of [...R.info.programs]) if (!asked.has(p) && p.isReady()) { asked.add(p); p.getUniforms(); p.getAttributes(); await new Promise(r => setTimeout(r)); }
}
// 唱臂從照片換成立體的那一刻，會分好幾層各畫一次 (擋住它的底座、唱臂、蓋子、景深、蓋子裡的倒影)：每一層的燈光不同，要用另一版程式。
// 在背景先編好；編好之前唱臂先維持照片 (見 naWait)，不然換過去那一下整個畫面會停 0.15 秒
async function prePass(s) {
  const R = s.renderer, B = s.armBake, P = s.photo, cam = s.camera.clone(), rest = () => new Promise(r => setTimeout(r, 12));
  const one = async (o, layer, rt, m, mask) => { if (!s.renderer) return; const keep = o.material, t0 = R.getRenderTarget(); if (m) o.material = m; cam.layers.set(layer); if (mask) cam.layers.mask = mask; R.setRenderTarget(rt);
    try { R.compile({ traverse: f => f(o), traverseVisible() {} }, cam, s.scene); } finally { R.setRenderTarget(t0); o.material = keep; } await rest(); };
  try {
    for (let t0 = performance.now(); performance.now() - t0 < 7000 && (!naAll(P) || BMP?.jobs?.size); ) await new Promise(r => setTimeout(r, 40));   // 照片到齊前本來就用不到
    const D = dofInit(s, P, R), seen = new Set(), fresh = m => m && !seen.has(m) && seen.add(m); await rest();
    await one(new THREE.Mesh(B.meshes[0].geometry, D.occ), 5, D.rt);
    for (const [i, n] of B.meshes.entries()) { if (fresh(B.bk.mats[i])) await one(n, 3, D.rt, B.bk.mats[i]); if (fresh(B.real[i])) await one(n, 3, D.rt, B.real[i]); }
    // 蓋子那層：會受光的材質才有另一版；歌詞那種不受光的，每句都是新材質 → 用複製品編，正在畫的那份不要動 (一動就會馬上拿還沒編好的來畫)
    const lids = [], px = new THREE.DataTexture(new Uint8Array(4), 1, 1); px.colorSpace = THREE.SRGBColorSpace;
    s.scene.traverse(o => { if (o.isMesh && (o.layers.mask & 16) && (o.material.isMeshStandardMaterial || o.material.isShadowMaterial)) lids.push(o); });
    for (const o of lids) if (fresh(o.material)) await one(o, 4, null);
    for (const side of [THREE.FrontSide, THREE.BackSide]) await one(new THREE.Mesh(B.meshes[0].geometry, new THREE.MeshBasicMaterial({ map: px, side, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false })), 4, null);
    // 換唱片 (標籤淡出、唱片不畫)、開關蓋子 (途中的光影、換回照片的淡化)：以前是按下去才編，會停 0.15~0.25 秒
    const lab = s.label.clone(false); lab.material = s.label.material.clone(); lab.material.transparent = true; lab.material.map ||= px; const no = new THREE.Mesh(B.meshes[0].geometry, NOTHING), all = s.camera.layers.mask;
    s.keepMat = [lab.material];   // 留著：丟掉的話編好的程式也會跟著被丟掉
    for (const o of [lab, no]) for (const l of [null, 0, 3, 4]) { await one(o, l ?? 0, null, null, l === null ? all : 0); }
    for (const o of s.tints) if (o.userData.mode === 'bake' || o.userData.mode === 'live') await one(o, 4, null);
    fadeMat(s.lidFade ||= { set: P.lidSet, t: 0 }); R.compile(s.lidFade.sc, P.bgCam);
    R.compile(D.sc, P.bgCam); await settle(R);
  } catch (e) { console.warn('[deck] prepass', e); }
  s.passOk = true; kick();
}
function warmUp(s) {
  if (!s || !s.active) return;
  const vis = [], tmp = [];
  for (const o of [...(s.lidParts || []), ...(s.tints || [])]) { vis.push([o, o.visible]); o.visible = true; }
  // 唱臂現在用照片的話，即時畫的材質還沒編過：先編好 (按播放時才不會卡一下)
  if (s.armBake?.on) for (const [i, n] of s.armBake.meshes.entries()) { const m = new THREE.Mesh(n.geometry, s.armBake.real[i]); m.matrixAutoUpdate = false; n.updateWorldMatrix(true, false); m.matrix.copy(n.matrixWorld); s.scene.add(m); tmp.push(m); }
  const nm = s.nrMeshes?.[0];
  if (NRMAT && nm) { const m = new THREE.Mesh(nm.geometry, NRMAT); m.matrixAutoUpdate = false; nm.updateWorldMatrix(true, false); m.matrix.copy(nm.matrixWorld); s.scene.add(m); tmp.push(m); }
  try { s.renderer.compile(s.scene, s.camera); } catch (e) { console.warn('[deck] warm-up', e); }
  for (const [o, v] of vis) o.visible = v;
  for (const m of tmp) m.removeFromParent();
}

function placeCamera(s) {
  const v = s.view, cam = s.camera, t = s.target;
  let dist;
  if (s.photo) {   // 照片模式：跟 Blender 拍「畫面上這兩張照片」之間的角度一模一樣
    const P = s.photo, m = P.meta; dist = m.dist; v.el = v.tel = m.el;
    v.az = (P.f - P.center) * P.step;
  }
  else {
    // 整台 (含打開的蓋子) 大約是半徑 0.3 m 的球：依視窗比例算出剛好放得下的距離
    const vf = THREE.MathUtils.degToRad(cam.fov) / 2, hf = Math.atan(Math.tan(vf) * cam.aspect);
    dist = 0.3 / Math.sin(Math.min(vf, hf)) * v.zoom;
  }
  cam.position.set(t.x + dist * Math.cos(v.el) * Math.sin(v.az), t.y + dist * Math.sin(v.el), t.z + dist * Math.cos(v.el) * Math.cos(v.az));
  cam.lookAt(t);
}

// 省記憶體 (每 5 秒看一次)：
//   一段時間沒用到的：背景執行緒 (換光用的畫布、貼圖)、蓋子倒影的緩衝 → 還給系統，要用再開
//   視窗看不到 (最小化、被全螢幕遊戲蓋住) 或換成別的版面超過 30 秒 → 只留現在這個角度的圖和畫面；回來先看到同一個畫面，其他角度在背景補
function tidy() {
  const now = performance.now(), s = S;
  if (BMP && !BMP.jobs.size && now - BMP.at > 20000) { BMP.ws.forEach(w => w.terminate()); URL.revokeObjectURL(BMP.u); BMP = null; }
  if (!s) return;
  if (s.armMir?.at && now - s.armMir.at > 10000 && !LB.lbOn.value) { s.armMir.rt.dispose(); s.armMir.at = 0; }
  if (s.dof && PERF().game) s.dof.rt.dispose();   // 打遊戲時不用這張
  const off = PERF().hidden || !s.active; if (!off) { s.offAt = 0; return; }
  s.offAt ||= now; if (s.slim || now - s.offAt < 30000 || !s.photo) return;
  s.slim = true; if (s.raf) { cancelAnimationFrame(s.raf); s.raf = 0; }
  const P = s.photo, K = s.armBake?.bk, L = s.lidBake, far = k => Math.abs(+k.replace(/\D+/g, '') - P.f) > 1.01;
  for (const M of [P.lo, P.naLo]) for (const [k, e] of M) if (e.tex && !e.bmp && e.mv === e.nv && far(k)) { M.delete(k); e.tex.dispose(); }
  P.naAll = false; for (const [k, t] of P.nr) if (t) { P.nr.delete(k); t.dispose(); }
  if (K) for (const k in K.tex) if (K.tex[k] && !(K.near || []).some(i => k.endsWith('_' + pad2(i)))) { K.tex[k].dispose(); delete K.tex[k]; delete K.tv[k]; }
  if (L?.set && !LB.lbOn.value) { L.set.q.dispose(); L.set.r.forEach(t => t.dispose()); L.set = null; for (const k of ['lqT', 'lrA', 'lrB']) LB[k].value = null; }
  s.dof?.rt.dispose(); s.armMir?.rt.dispose(); s.lidFade?.tex?.dispose(); if (s.lidFade) { s.lidFade.tex = null; s.lidFade.t = 0; }
  s.renderer.setPixelRatio(1); s.renderer.setSize(16, 16, false);
}
setInterval(tidy, 5000);
// 回來：馬上照原本的大小重畫一格 (不等下一格，才不會閃一下空的)
function wake(s) { if (!s.slim || PERF().hidden || !s.active) return; s.slim = false; s.offAt = 0; resize(); if (s.raf) cancelAnimationFrame(s.raf); s.full = true; s.t = performance.now(); frame(s.t); }

const PERF = () => window.deckPerf || {};
function kick(soft) {
  if (!S || !S.active || S.boot) return;
  if (!soft) S.full = true;
  if (!S.raf && !PERF().hidden) { S.t = performance.now(); S.raf = requestAnimationFrame(frame); }
}

function resize() {
  const s = S; if (!s || s.slim) return;
  const w = s.canvas.clientWidth, h = s.canvas.clientHeight;
  if (!w || !h) return;
  // 平常多畫 1.5 倍再縮小 (超取樣)：即時畫的唱臂、標籤邊緣才不會一格一格的鋸齒；打遊戲時 1 倍解析度 (少畫一半以上的像素)
  s.renderer.setPixelRatio(PERF().game ? 1 : Math.min((devicePixelRatio || 1) * (PERF().ratio || 1.5), 3));
  s.renderer.setSize(w, h, false);
  { const r = s.renderer, p = r.getPixelRatio(); r.setViewport(0, 0, s.canvas.width / p, s.canvas.height / p); }   // three 把 2765.6 取整成 2766，跟畫布差一格：轉一下畫面會跳一個像素
  if (s.photo) {
    // 照片等比例放進視窗 (不裁切)，鏡頭的畫面範圍對齊照片：即時畫的零件才會剛好疊在照片上
    // 照片盡量填滿視窗；但唱盤 + 打開的蓋子一定要整個看得到 (窄視窗時照片縮小，四周用照片邊緣的顏色接起來)
    const P = s.photo, m = P.meta;
    // core：照片四周有多拍一圈 (真的牆和櫃子)，排版用中間原本那塊算，多出來的部分剛好補在視窗比例不同時的空位
    const cw = m.w * (m.core?.[0] || 1), ch = m.h * (m.core?.[1] || 1);
    const k = Math.min(Math.max(w / cw, h / ch), w / (cw * 0.5), h / (ch * 0.8));
    const dw = m.w * k, dh = m.h * k, ox = (w - dw) / 2, oy = (h - dh) / 2;
    s.camera.fov = m.vfov; s.camera.aspect = m.w / m.h;
    s.camera.setViewOffset(dw, dh, -ox, -oy, w, h);
    Object.assign(P.bgCam, { left: 0, right: w, top: 0, bottom: -h }); P.bgCam.updateProjectionMatrix();
    P.bgQuad.position.set(w / 2, -h / 2, 0); P.bgQuad.scale.set(w, h, 1);   // 貼滿視窗，照片外面在 shader 裡往外延伸
    P.bgMat.uniforms.fade.value.set(ox > 0.5 ? 0.06 : 0, oy > 0.5 ? 0.06 : 0, 0, 0);
    const pr = s.renderer.getPixelRatio();
    // 照片解析度跟著顯示大小 (差很多才換；拖拉視窗時停下來 0.35 秒後才重載)
    const need = Math.min(m.w, Math.max(1280, Math.ceil(dw * Math.min(PERF().game ? devicePixelRatio || 1 : s.renderer.getPixelRatio(), 3) / 160) * 160));   // 照片大小照畫布的像素算 (含超取樣)：照螢幕算的話，放大再縮小會糊一次 (銳利度 0.79 → 0.91)
    if (!P.cache.size) P.texW = need;   // 還沒載任何照片：直接用
    else if (need > P.texW * 1.08 || need < P.texW * 0.7) { clearTimeout(P.texT); P.texT = setTimeout(() => { P.texW = need; P.gen++; kick(); }, 350); }
    P.projU.fade.value.copy(P.bgMat.uniforms.fade.value); P.projU.rect.value.set(ox * pr, (h - oy - dh) * pr, dw * pr, dh * pr);
    P.bgMat.uniforms.rect.value.copy(P.projU.rect.value);
    if (P.edgeCss) s.wrap.style.setProperty('--deck-bg', P.edgeCss);
  } else s.camera.aspect = w / h;
  s.camera.updateProjectionMatrix();
  // 牆上的歌詞：窄視窗時整片縮小，長句子不會被視窗切掉 (投影機拉近一點的感覺)
  if (s.wallLyric) {
    placeCamera(s); s.camera.updateMatrixWorld(); const wl = s.wallLyric, half = LINE.wall.pw / 2, p = wl.position;
    const nx = x => new THREE.Vector3(x, p.y, p.z).project(s.camera).x, span = nx(half) - nx(-half);
    wl.scale.setScalar(span > 1.84 ? 1.84 / span : 1);
  }
  kick();
}

// 照片模式：照片在背景解碼、上傳成貼圖；只留目前角度附近幾張，其他的釋放掉 (不吃記憶體)
const pad2 = i => String(i).padStart(2, '0');
function roomSrc(P, set, i) { const tw = P.texW, th = Math.round(tw * P.meta.h / P.meta.w);
  return [`/deck/room_${set}_${pad2(i)}.avif`, tw < P.meta.w ? { imageOrientation: 'flipY', resizeWidth: tw, resizeHeight: th, resizeQuality: 'high', strip: 1 } : { imageOrientation: 'flipY', strip: 1 }]; }
function needPhoto(renderer, P, set, i) {
  i = Math.max(0, Math.min(P.meta.frames.length - 1, i));
  const key = set + i;
  let e = P.cache.get(key);
  // 解碼 (和縮小) 在背景執行緒做；上傳到顯示卡排隊，每格最多一張 (一次上傳好幾張大圖會卡住畫面)
  const load = e => {
    const gen = P.gen; e.gen = gen; e.loading = true;
    loadBmp(...roomSrc(P, set, i))
      .then(bmp => {
        e.loading = false;
        if (P.cache.get(key) !== e || e.gen !== gen) { bmp.close(); return; }
        e.bmp = bmp; P.upq.push(e); kick();
      }).catch(() => { e.loading = false; if (P.cache.get(key) === e && !e.tex) setTimeout(() => { if (P.cache.get(key) === e) { P.cache.delete(key); kick(); } }, 1000); });   // 失敗：1 秒後再試
  };
  if (!e) { e = { tex: null, set, i }; P.cache.set(key, e); load(e); }
  else if (e.gen !== P.gen && !e.loading && !e.bmp) load(e);   // 視窗大小變了：背景重載，舊的照片先繼續用
  return e;
}
// 轉動用的照片：每個角度都先載一份中等大小的
// 照片每 1 度一張、左右轉每秒最多 30 度 = 每秒要換 30 張；大圖一格只能上傳一張，跟不上就會停下來等 → 卡頓
// 所以轉動途中用這份，大圖只載要停下來的那個角度
// 以前是 800 寬：視窗上被放大 2.7 倍，一轉就整片糊掉 → 1440 寬 (放大 1.5 倍左右)；
// 只留「沒蓋子」和現在這組蓋子 (50 張約 290 MB 顯示記憶體)，另一組蓋子的用到才載
// 現在：用顯示卡的壓縮格式存 (BC7，見 relight.js)，一張原尺寸只要 6.6 MB → 轉的時候跟停著一樣清楚。顯示卡不支援才退回 1440 寬
const LO_W = 1440; let BC = null;
const loW = P => PERF().game && P.loW > 0 ? P.loW : BC ? Math.min(P.meta.w, P.texW) & ~3 : LO_W;
function loOpt(w, h, W) { if (!BC) return { imageOrientation: 'flipY', resizeWidth: w, resizeHeight: h, resizeQuality: 'high' };
  w = Math.max(4, Math.round(w / 4) * 4); h = Math.max(4, Math.round(h / 4) * 4); return { imageOrientation: 'flipY', bc: 1, ...(w === W ? {} : { resizeWidth: w, resizeHeight: h, resizeQuality: 'high' }) }; }
const roomLo = P => { const w = loW(P); return loOpt(w, Math.round(w * P.meta.h / P.meta.w), P.meta.w); };
function photoTex(b) {   // 解碼好的照片 → 貼圖
  const t = b.bc ? new THREE.CompressedTexture([{ data: b.bc, width: b.width, height: b.height }], b.width, b.height, THREE.RGBA_BPTC_Format) : new THREE.Texture(b);
  t.flipY = false; t.colorSpace = THREE.SRGBColorSpace; t.minFilter = t.magFilter = THREE.LinearFilter; t.generateMipmaps = false; t.needsUpdate = true; return t;
}
// 圖片的下載、解碼、縮小都在背景執行緒做：在主執行緒縮小一張照片要 50 毫秒，開關蓋子、左右轉的途中就會一頓一頓
// cut：再切成好幾小張 [[x, y, w, h], …] (回傳陣列)
let BMP = null;
// spec：現在是哪種光 (relight.js)：照片在背景執行緒先換好光再交出來
function loadBmp(url0, opt, cut, spec = mood.spec) {
  let { url, R } = route(url0, spec); if (opt.bc) R ||= { base: 1, mix: [], lut: new URL('/deck/relight.json', location.href).href }; const abs = new URL(url, location.href).href;
  const here = async () => { const r = await fetch(abs); if (!r.ok) throw 0; const b = await createImageBitmap(await r.blob(), cut ? {} : opt); if (!cut) return b;
    const o = await Promise.all(cut.map(c => createImageBitmap(b, ...c, opt))); b.close(); return o; };
  if (BMP === null) {
    try {
      const src = WORKER_SRC + `onmessage = async ({ data: [id, url, opt, cut, R] }) => { try { if (R) { const b = await relight(url, opt, R); if (b.bc) postMessage([id, b.bc, 'bc', b.W, b.H], [b.bc.buffer]); else if (b.o) postMessage([id, b.o, '', b.W, b.H], b.o.map(x => x[1])); else postMessage([id, b], [b]); return; } const r = await fetch(url); if (!r.ok) throw 0; let b = await createImageBitmap(await r.blob(), cut ? {} : opt);
        if (cut) { const o = []; for (const c of cut) o.push(await createImageBitmap(b, ...c, opt)); b.close(); postMessage([id, o], o); } else if (opt.strip && b.width * b.height > 1.5e6) { const o = await cutRows(b), W = b.width, H = b.height; b.close(); postMessage([id, o, '', W, H], o.map(x => x[1])); } else postMessage([id, b], [b]); } catch (e) { postMessage([id, null, R ? String(e) : '']); } }`;
      const u = URL.createObjectURL(new Blob([src], { type: 'text/javascript' })), mk = () => { const w = new Worker(u);
        w.onmessage = ({ data: [id, b, er, W, H] }) => { if (er === 'bc') { er = ''; b = { bc: b, width: W, height: H, close() { this.bc = null; } }; } else if (W) b = { strips: b, width: W, height: H, close() { this.strips.forEach(x => x[1].close()); this.strips.length = 0; } }; const j = BMP?.jobs.get(id); if (er && j?.bc && BC) { console.warn('[deck] BC7', er); BC = false; er = ''; } if (er) moodFail(er); else if (b) MS.bad = 0; if (!j) { [].concat(b || []).forEach(x => x.close()); return; } BMP.jobs.delete(id); b ? j.ok(b) : j.no(new Error('img')); };
        w.onerror = () => { const J = BMP?.jobs; BMP = false; if (J) for (const j of J.values()) j.here().then(j.ok, j.no); }; return w; };
      BMP = { ws: [mk(), mk()], n: 0, jobs: new Map(), u };
    } catch (e) { BMP = false; }
  }
  if (BMP) BMP.at = performance.now();
  if (!BMP) { moodOff(); if (opt.bc) { BC = false; return Promise.reject(new Error('bc7')); } return here(); }   // 開不了背景執行緒：照舊 (不換光)
  return new Promise((ok, no) => { const id = ++BMP.n; BMP.jobs.set(id, { ok, no, here, bc: opt.bc }); BMP.ws[id % 2].postMessage([id, abs, opt, cut, R]); });
}
function pumpLo(R, P, sets) {
  const n = P.meta.frames.length, W = loW(P);
  if (P.loW !== W) { P.loW = W; for (const e of P.lo.values()) e.mv = e.nv = -1; }   // 視窗大小變了：全部照新的大小重載 (先用舊的)
  // 用不到的那組蓋子 (例如蓋子打開時「關上」那組)：釋放 (蓋子在動的時候兩組都要用，不釋放)
  if (P.lidSet) for (const [k, e] of P.lo) if (!sets.some(set => k.startsWith(set) && /^\d+$/.test(k.slice(set.length)))) {
    P.lo.delete(k); if (e.tex) { e.tex.dispose(); e.tex.image?.close?.(); } e.bmp?.close?.();
  }
  for (let k = 0; k < 1 && P.loq.length; k++) {   // 一張約 6 MB：一格只傳一張 (一次傳好幾張會卡一下)
    const e = P.loq.shift(); if (P.lo.get(e.key) !== e) { e.bmp?.close(); continue; }
    const t = photoTex(e.bmp); R.initTexture(t); drop(t); const old = e.tex; e.tex = t; e.bmp = null; e.mv = e.nv; if (old) { old.dispose(); old.image?.close?.(); }
  }
  // 同時最多解碼 3 張，先載離目前角度近的
  const slow = mood.spec.mix.length && S.lid.k > 0 && S.lid.k < 1;   // 換過光的照片要用顯示卡合成：蓋子在動時只做停下來馬上要用的那一兩張，其他的停好再做
  while (P.loBusy < (slow ? 1 : 3)) {
    let best = null, bd = 1e9;
    for (const set of sets) for (let j = 0; j < n; j++) {
      const h = P.lo.get(set + j); if (h && (h.mv === mood.v || h.nv === mood.v)) continue;
      const d = Math.abs(j - P.f) + (set === 'none' ? 0 : 0.5); if (d < bd) { bd = d; best = [set, j]; }
    }
    if (!best || slow && bd > 1.6) break;
    const [set, j] = best, key = set + j, e = P.lo.get(key) || { key, tex: null }; e.nv = mood.v; P.lo.set(key, e); P.loBusy++; const nv = mood.v;
    loadBmp(`/deck/room_${set}_${String(j).padStart(2, '0')}.avif`, roomLo(P))
      .then(bmp => { P.loBusy--; if (e.nv !== nv) bmp.close(); else { e.bmp?.close(); if (!P.loq.includes(e)) P.loq.push(e); e.bmp = bmp; } kick(); })
      .catch(() => { P.loBusy--; setTimeout(() => { if (P.lo.get(key) === e && e.nv === nv) { if (e.tex) e.nv = -1; else P.lo.delete(key); kick(); } }, 1000); });
  }
}
// 「沒有唱臂」的小塊 (小的)：三組 × 每個角度，先載離目前角度近的；一格最多上傳一張
// 三組 × 每個角度的小圖都到齊了沒 (到齊後就一直留著)：沒到齊就開始淡，左右轉時會有一兩格照片裡的唱臂跑出來
function naAll(P) { return P.naAll ||= P.naLo.size >= 3 * P.meta.frames.length && [...P.naLo.values()].every(e => e.tex); }
function pumpNaLo(R, P) {
  const n = P.meta.frames.length, sc = BC ? 1 : LO_W / P.meta.w;
  for (const [k, e] of P.naLo) if (e.bmp) {
    const t = photoTex(e.bmp); R.initTexture(t); drop(t); const old = e.tex; e.tex = t; e.bmp = null; e.mv = e.nv; if (old) { old.dispose(); old.image?.close?.(); } break;
  }
  while (P.naLoBusy < 3 && !(mood.spec.mix.length && S.lid.k > 0 && S.lid.k < 1)) {
    let best = null, bd = 1e9;
    for (const set of ['none', P.lidSet || 'open', P.lidSet === 'closed' ? 'open' : 'closed']) for (let j = 0; j < n; j++) {
      const h = P.naLo.get(set + j); if (h && (h.mv === mood.v || h.nv === mood.v)) continue;
      const d = Math.abs(j - P.f) + (set === 'none' ? 0 : set === P.lidSet ? 0.5 : 30); if (d < bd) { bd = d; best = [set, j]; }
    }
    if (!best) break;
    const [set, j] = best, key = set + j, e = P.naLo.get(key) || { tex: null, bmp: null }; e.nv = mood.v; P.naLo.set(key, e); P.naLoBusy++; const nv = mood.v;
    const c = P.projU.xcrop.value, w = Math.max(8, Math.round(c.z * P.meta.w * sc)), h = Math.max(8, Math.round(c.w * P.meta.h * sc));
    loadBmp(`/deck/noarm_${set}_${String(j).padStart(2, '0')}.avif`, loOpt(w, h))
      .then(bmp => { P.naLoBusy--; if (e.nv !== nv) bmp.close(); else { e.bmp?.close(); e.bmp = bmp; } kick(); })
      .catch(() => { P.naLoBusy--; setTimeout(() => { if (P.naLo.get(key) === e && e.nv === nv) { if (e.tex) e.nv = -1; else P.naLo.delete(key); kick(); } }, 1000); });
  }
}
// 圖傳進顯示卡之後，原本那份 (解碼好的、一張 6~26 MB) 馬上放掉：留著等於每張存兩份 (全部加起來好幾百 MB)
const drop = t => { const i = t.image; t.image = { width: i.width, height: i.height }; i.close?.(); if (t.isCompressedTexture) t.mipmaps = []; t.addEventListener('dispose', unref); };
// 釋放一張圖：還指著它的地方一起清空 (就算那一項的比重是 0，畫的時候 three 也會想把它再傳一次)
const unref = ({ target: t }) => { t.removeEventListener('dispose', unref); const P = S?.photo; for (const U of [P?.projU, P?.bgMat.uniforms, LB, FX, S?.armBake?.bk?.U, NRMAT?.uniforms]) for (const k in U) if (U[k]?.value === t) U[k].value = null; };
// 上傳一張圖；大圖 (loadBmp 的 strip) 一次只傳一條，全部傳完才回傳 true
function upTex(R, t) {
  const im = t.image; if (!im.strips) { R.initTexture(t); drop(t); return true; }
  if (!im.made) { im.made = true; t.source.dataReady = false; R.initTexture(t); }   // 先只留空間
  const s = im.strips.shift(); if (s) {   // 不用 R.copyTextureToTexture：它每次都用 getParameter 問顯示卡，要停下來等 5~40 毫秒
    const gl = R.getContext(), st = R.state; st.activeTexture(gl.TEXTURE0); st.bindTexture(gl.TEXTURE_2D, R.properties.get(t).__webglTexture);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); gl.pixelStorei(gl.UNPACK_ALIGNMENT, 4);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, s[0], s[1].width, s[1].height, gl.RGBA, gl.UNSIGNED_BYTE, s[1]); st.unbindTexture(); s[1].close();
  }
  if (im.strips.length) return false; drop(t); return true;
}
function uploadPhoto(R, P, e) {
  let t = P.part?.e === e && P.part.t;
  if (!t) { t = new THREE.Texture(e.bmp); t.flipY = false; t.colorSpace = THREE.SRGBColorSpace; t.minFilter = THREE.LinearFilter; t.generateMipmaps = false; t.needsUpdate = true; P.part = { e, t, b: e.bmp }; }
  if (!upTex(R, t)) return false;
  P.part = null; const old = e.tex; e.tex = t; e.bmp = null;
  if (old) { old.dispose(); old.image?.close?.(); }
  return true;
}
function useEnv(s, want, env) {
  s.scene.environment = env; if (s.lidRefl) s.lidRefl.envMap = env;
  for (const m of s.recMats) if (m.userData.envFollow) { m.envMap = env; m.envMapIntensity = want === 'open' ? 0.4 : 1.0; }
  for (const m of s.armMats) m.envMap = env; setArmSH(want);
}

// ── 換光 (早上 / 白天 / 傍晚 / 晚上、檯燈跟著封面)：現在畫面上用到的圖全部在背景先換好光，一次換過去再慢慢淡，不會一塊一塊變 ──
const MS = { sw: null, bad: 0, cover: null, at: 0, env: new Map() };
const LS = k => { try { return localStorage.getItem(k); } catch { return null; } };
function moodWant() {
  const d = window.deckNow ? new Date(window.deckNow) : new Date(), md = LS('deckLight'), tn = LS('deckLamp');
  return makeSpec(MODES.includes(md) ? md : 'auto', ['off', 'night', 'always'].includes(tn) ? tn : 'night', MS.cover, d.getHours() + d.getMinutes() / 60);
}
function moodOff() { mood.meta = null; MS.sw = null; if (mood.spec !== DAY) { mood.spec = DAY; mood.v++; if (S?.photo) S.photo.gen++; moodLive(S); } }
function moodFail(e) { if (++MS.bad === 1) console.warn('[deck] 換光', e); if (MS.bad >= 8 && mood.meta) moodOff(); }   // 一直失敗 (顯示卡不支援…)：回到原本的光
// 即時畫的東西：唱片標籤的亮度和顏色、金屬反射的全景、漫反射
function moodLive(s) {
  const sp = mood.spec, M = mood.meta, sum = f => [0, 1, 2].map(i => sp.base * f(null, i) + sp.mix.reduce((a, [k, c]) => a + c[i] * f(k, i), 0));
  for (const L of ['open', 'closed']) ARM_SH[L] = Array.from({ length: 27 }, (_, j) => sp.base * ARM_SH0[L][j] + sp.mix.reduce((a, [k, c]) => a + c[j % 3] * (M?.sh[k][L][j] || 0), 0));
  MS.label = sum((k, i) => k ? M.label[k][i] : 1).map(x => Math.max(0.02, Math.min(1.6, x)));
  LB.raW.value.set(...RAW0.map((v, i) => Math.min(0.95, v * (sp.dom === 'day' ? 1 : M.wall[sp.dom][i]))));
  if (!s) return; labelTint(s); setArmSH(s.photo?.lidSet || (s.lid.open ? 'open' : 'closed'));
}
function labelTint(s) { const m = s.label.material; m.color.set(m.map ? 0xffffff : 0x4b3a8c); if (MS.label) { m.color.r *= MS.label[0]; m.color.g *= MS.label[1]; m.color.b *= MS.label[2]; } }
const envData = u => { if (!MS.env.has(u)) { const p = new RGBELoader().setDataType(THREE.FloatType).loadAsync(u).then(t => { const o = { d: t.image.data, w: t.image.width, h: t.image.height, flipY: t.flipY }; t.dispose(); return o; }); MS.env.set(u, p); p.catch(() => MS.env.delete(u)); } return MS.env.get(u); };
async function moodEnv(spec, L) {   // 幾種光的全景照比例相加
  const src = [...(spec.base ? [['day', [spec.base, spec.base, spec.base]]] : []), ...spec.mix], D = await Promise.all(src.map(([k]) => envData(`/deck/${k}_env_${L}.hdr`)));
  const o = new Float32Array(D[0].d.length); D.forEach((e, j) => { const c = src[j][1]; for (let i = 0; i < o.length; i += 4) { o[i] += e.d[i] * c[0]; o[i + 1] += e.d[i + 1] * c[1]; o[i + 2] += e.d[i + 2] * c[2]; } });
  for (let i = 0; i < o.length; i += 4) { o[i] = Math.max(0, o[i]); o[i + 1] = Math.max(0, o[i + 1]); o[i + 2] = Math.max(0, o[i + 2]); o[i + 3] = 1; }
  const t = new THREE.DataTexture(o, D[0].w, D[0].h, THREE.RGBAFormat, THREE.FloatType); t.flipY = D[0].flipY; t.colorSpace = THREE.LinearSRGBColorSpace; t.minFilter = t.magFilter = THREE.LinearFilter; t.mapping = THREE.EquirectangularReflectionMapping; t.needsUpdate = true; return t;
}
function moodTick(s) {   // 每 0.2 秒 (poll)：該換光了沒
  if (!mood.meta || !s.photo || MS.sw || PERF().game || PERF().hidden) return;   // 打遊戲時不換 (要重新合成照片)
  const now = performance.now(); if (now < MS.at) return; MS.at = now + 800;
  if (s.swap || s.drag || s.lid.k > 0 && s.lid.k < 1 || now - (s.photo.tazT || 0) < 400) return;
  const sp = moodWant(); if (sp.key === mood.spec.key) return;
  const P = s.photo, K = s.armBake?.bk, sw = MS.sw = { spec: sp, f: P.f, lid: P.lidSet, texW: P.texW, left: 0, got: [], t: now };
  const job = (args, tex, place, e) => { sw.left++; loadBmp(args[0], args[1], null, sp).then(b => { if (MS.sw !== sw) { b.close(); return; } sw.left--; sw.got.push({ b, tex, place, e }); kick(); }).catch(() => { if (MS.sw === sw) { MS.sw = null; MS.at = performance.now() + 5000; sw.got.forEach(g => g.b?.close()); } }); };
  const srgb = b => { const t = new THREE.Texture(b); t.flipY = false; t.colorSpace = THREE.SRGBColorSpace; t.minFilter = THREE.LinearFilter; t.generateMipmaps = false; t.needsUpdate = true; return t; };
  const near = i => Math.abs(i - P.f) < 1, kill = o => { if (o) { o.dispose(); o.image?.close?.(); } };
  for (const [key, e] of P.cache) if (e.tex && near(e.i) && (e.set === 'none' || e.set === P.lidSet)) job(roomSrc(P, e.set, e.i), srgb, t => { kill(e.tex); e.bmp?.close(); e.bmp = null; e.tex = t; e.gen = P.gen; e.loading = false; }, e);
  const X = [...P.lo.keys()].filter(k => near(+k.replace(/\D+/g, '')) && (k.startsWith('none') || k.startsWith(P.lidSet)));
  for (const key of X) { const set = key.replace(/\d+$/, ''), i = +key.slice(set.length), e = P.lo.get(key); if (!e.tex) continue;
    job([`/deck/room_${set}_${pad2(i)}.avif`, roomLo(P)], photoTex, t => { kill(e.tex); e.tex = t; e.mv = e.nv = mood.v; }); }
  for (const [key, t0] of P.na) if (t0) { const set = key.replace(/\d+$/, ''), i = +key.slice(set.length); if (near(i)) job([`/deck/noarm_${set}_${pad2(i)}.avif`, { imageOrientation: 'flipY' }], srgb, t => P.na.set(key, t)); }
  const cur = s.lid.open ? 'open' : 'closed';
  if (K) for (const [map, full] of [[K.hi, true], [K.tex, false]]) for (const k in map) if (map[k] && k.includes(cur) && (K.near || []).some(i => k.endsWith('_' + pad2(i)))) job(armSrc(K, k, full), b => armTex(k, b), t => { kill(map[k]); map[k] = t; if (!full) K.tv[k] = mood.v; });
  for (const L of ['open', 'closed']) { sw.left++; moodEnv(sp, L).then(t => { if (MS.sw === sw) { sw.left--; (sw.env ||= {})[L] = t; kick(); } }).catch(() => { if (MS.sw === sw) { MS.sw = null; MS.at = performance.now() + 5000; } }); }
}
// 每格：備好的圖一張一張上傳 (不卡畫面)；全部好了 → 留住現在的畫面、一次換掉、1.4 秒淡過去
function moodPump(s, P, R, want) {
  const sw = MS.sw; if (!sw) return;
  if (sw.lid !== P.lidSet || want !== P.lidSet || Math.abs(sw.f - P.f) > 0.01 || sw.texW !== P.texW || s.swap || PERF().game || performance.now() - sw.t > 20000) {   // 途中轉了角度、開了蓋子…：這批作廢，停下來再重來
    MS.sw = null; MS.at = performance.now() + 600; for (const g of sw.got) { if (g.t) { g.t.dispose(); g.t.image?.close?.(); } else g.b.close(); } for (const L in sw.env || {}) sw.env[L].dispose(); sw.rt?.forEach(r => r.dispose()); return; }
  const g = sw.got.find(x => !x.ok); if (g) { g.t ||= g.tex(g.b); g.ok = upTex(R, g.t); kick(); return; }
  for (const L in sw.env || {}) if (sw.env[L].isDataTexture) { const pm = MS.pm ||= new THREE.PMREMGenerator(R), rt = pm.fromEquirectangular(sw.env[L]); sw.env[L].dispose(); sw.env[L] = rt.texture; (sw.rt ||= []).push(rt); kick(); return; }
  if (sw.left) return;
  lidFadeGrab(s, P, R, performance.now(), 1400);
  MS.sw = null; mood.spec = sw.spec; mood.v++; P.gen++; P.upq = [];
  const keep = new Set(sw.got.map(x => x.e)); for (const [k, e] of P.cache) { e.bmp?.close(); e.bmp = null; if (!keep.has(e)) { P.cache.delete(k); if (e.tex) { e.tex.dispose(); e.tex.image?.close?.(); } } }
  for (const [k, t] of P.na) { P.na.delete(k); if (t) { t.dispose(); t.image?.close?.(); } }
  for (const [k, t] of P.nr) { P.nr.delete(k); t?.dispose(); }
  for (const x of sw.got) x.place(x.t);
  const K = s.armBake?.bk; if (K) for (const k in K.hi) if (!sw.got.some(x => x.t === K.hi[k])) { const t = K.hi[k]; delete K.hi[k]; if (t) { t.dispose(); t.image?.close?.(); } }
  if (sw.env) { const old = MS.rts; s.roomEnvs = { ...sw.env }; MS.rts = sw.rt; useEnv(s, P.lidSet || 'open', s.roomEnvs[P.lidSet || 'open']); old?.forEach(r => r.dispose()); }
  moodLive(s); s.wallKey = null; kick();
}
function showPhotos(s, want, fN, next, lidE) {
  const P = s.photo, R = s.renderer, n = P.meta.frames.length;
  const fT = Math.max(0, Math.min(n - 1, P.center + s.view.taz / P.step)), sets = [...new Set(['none', P.lidSet, want, next].filter(Boolean))];
  moodPump(s, P, R, want);
  if (s.calmed) pumpLo(R, P, sets);   // 剛打開：唱盤和歌詞先畫好，再去載其他角度
  // 停下來了沒：角度到了、而且滑鼠 0.15 秒沒再轉。轉動途中只用小圖，大圖一張 1~2 千萬像素，
  // 邊轉邊載邊上傳 (以前 7 秒傳了 1.5 GB) 每一格都會卡住畫面 → 停下來才載、才上傳
  const now = performance.now();
  if (s.view.taz !== P.lastTaz) { P.lastTaz = s.view.taz; P.tazT = now; }
  const settled = Math.abs(P.f - fT) < 1e-3 && now - (P.tazT || 0) > 150;
  // 排隊上傳大圖：先傳離要停下來的角度最近的那張
  P.upq = P.upq.filter(e => P.cache.get(e.set + e.i) === e);
  if (P.part && (!P.upq.includes(P.part.e) || P.part.e.bmp !== P.part.b)) { P.part.t.dispose(); P.part.b?.close?.(); P.part = null; }   // 傳到一半不要了
  if (P.upq.length && settled) {
    const cost = e => Math.abs(e.i - fT) - (e.set === 'none' || e.set === want ? 0.5 : 0);
    let best = 0; for (let k = 1; k < P.upq.length; k++) if (cost(P.upq[k]) < cost(P.upq[best])) best = k;
    if (P.part) best = P.upq.indexOf(P.part.e);   // 傳到一半的先傳完
    if (uploadPhoto(R, P, P.upq[best])) P.upq.splice(best, 1); else kick();
  }
  const clampI = i => Math.max(0, Math.min(n - 1, i));
  const T = (set, i) => { i = clampI(i); return P.cache.get(set + i)?.tex || P.lo.get(set + i)?.tex || null; };
  // 唱臂在即時畫的時候，照片裡的唱臂要用「沒有唱臂」的小塊蓋掉：那個角度的小塊還沒好就先不轉過去 (不然會看到兩支唱臂)
  const naHas = (set, i) => { i = clampI(i); return !!(P.na.get(set + i) || P.naLo.get(set + i)?.tex); };
  const armLive = !!s.armBake?.ok && (s.armBake.x ?? 0) > 0;
  const ready = (set, f) => { if (!set) return true; const i0 = Math.floor(f), w = f - i0;
    return !!T(set, i0) && (w < 1e-3 || !!T(set, i0 + 1))
      && (!armLive || (naHas(set, i0) && (w < 1e-3 || naHas(set, i0 + 1)))); };
  // 蓋子開始動：馬上改成即時畫的蓋子；停下來：那組照片好了才換回照片
  if (P.lidSet !== want && (!want || ready(want, P.f))) {
    P.lidSet = want;
    const env = want && s.roomEnvs?.[want];
    if (env) useEnv(s, want, env);   // 金屬反射：蓋子開 / 關的那張全景
  }
  // 角度：下一個位置有照片 (小圖也可以) 就往前走
  if (ready('none', fN) && ready(P.lidSet, fN)) P.f = fN;
  // 大圖：停下來之後才載，只載現在這個角度要用的 (沒蓋子的 + 現在這組蓋子)
  if (settled) for (const set of ['none', P.lidSet || want].filter(Boolean)) { needPhoto(R, P, set, Math.floor(fT)); needPhoto(R, P, set, Math.ceil(fT)); }
  const i0 = Math.min(n - 2, Math.floor(P.f)), w = P.f - i0;
  const okB = !!T('none', i0 + 1) && (!P.lidSet || !!T(P.lidSet, i0 + 1));
  const ia = T('none', i0) ? i0 : i0 + 1, ib = okB ? i0 + 1 : i0;
  const U = P.projU;
  U.a.value = T('none', ia); U.b.value = T('none', ib); U.w.value = okB ? w : 0;
  U.mA.value.copy(P.vp[ia]); U.mB.value.copy(P.vp[ib]);
  P.bgMat.uniforms.a.value = U.a.value; P.bgMat.uniforms.b.value = U.b.value; P.bgMat.uniforms.w.value = U.w.value;
  // 光影用哪一組有蓋子的照片、用多少：照片模式 = 那組、全部；蓋子在動 = 離得近的那組 (開 / 關)，越靠近越多
  let sh = P.lidSet, lw = 1;
  if (!sh && lidE != null && !LB.lbOn.value) {
    sh = lidE >= 0.5 ? 'open' : 'closed';
    const t = Math.min(1, Math.abs(lidE - 0.5) * 2); lw = t * t * (3 - 2 * t);
    if (!(T(sh, ia) && T(sh, ib))) lw = 0;
  }
  U.useLid.value = sh ? lw : 0;
  // 停在某張照片的角度上 (畫面的相機 = 拍照的相機)：直接用有蓋子的照片，不另外疊蓋子
  // (疊的做法在東西邊緣、抗鋸齒只蓋到半個像素的地方會對不準，留下一條細亮線；轉到兩張中間時才需要疊)
  P.exact = !!P.lidSet && lw >= 1 && U.w.value < 1e-4 && Math.abs(P.f - Math.round(P.f)) < 1e-4;
  U.exact.value = P.exact ? 1 : 0;
  if (sh && lw > 0) {
    U.la.value = T(sh, ia); U.lb.value = T(sh, ib);
    // 背景方塊也用有蓋子的照片 (只有沒被 3D 形狀蓋到的邊邊會看到)
    if (P.lidSet) { P.bgMat.uniforms.a.value = U.la.value; P.bgMat.uniforms.b.value = U.lb.value; }
    // 蓋子在這兩張照片裡擋住的範圍 (把蓋子擺到拍那組照片時的位置算)
    const M = P.masks;
    [ia, ib].forEach((j, k) => {
      const key = sh + j; if (M.key[k] === key) return;
      M.key[k] = key;
      const hq = s.hinge.quaternion.clone();
      s.hinge.quaternion.copy(s.hingeQ0).multiply(new THREE.Quaternion().setFromAxisAngle(X, sh === 'open' ? 0 : LID_OPEN));
      s.scene.updateMatrixWorld();
      for (const { m, o } of M.meshes) { m.matrix.copy(o.matrixWorld); m.matrixWorldNeedsUpdate = true; }
      s.hinge.quaternion.copy(hq); s.scene.updateMatrixWorld();
      const prev = R.getRenderTarget(), cc = R.getClearColor(new THREE.Color()), ca = R.getClearAlpha();
      R.setRenderTarget(M.rt[k]); R.setClearColor(0xffffff, 1); R.clear(); R.render(M.scene, P.cams[j]); R.setRenderTarget(prev); R.setClearColor(cc, ca);
    });
    U.ka.value = M.rt[0].texture; U.kb.value = M.rt[1].texture;
  }
  // 換唱片：沒有唱片的那塊照片 (小圖，直接上傳)，跟現在這兩張同角度、同一組蓋子
  if (s.swap && NRMAT) {
    const nr = (set, i) => { const key = set + i; let t = P.nr.get(key);
      if (t === undefined) { P.nr.set(key, null);
        loadBmp(`/deck/norec_${set}_${String(i).padStart(2, '0')}.avif`, { imageOrientation: 'flipY' }).then(bmp => {
          if (!P.nr.has(key)) { bmp.close(); return; }
          const tx = new THREE.Texture(bmp); tx.flipY = false; tx.colorSpace = THREE.SRGBColorSpace; tx.minFilter = THREE.LinearFilter; tx.generateMipmaps = false; tx.needsUpdate = true;
          R.initTexture(tx); drop(tx); P.nr.set(key, tx); kick(); }).catch(() => P.nr.delete(key)); }
      return t || null; };
    const N = NRMAT.uniforms;
    N.na.value = nr('none', ia); N.nb.value = nr('none', ib);
    if (sh && lw > 0) { N.nla.value = nr(sh, ia); N.nlb.value = nr(sh, ib); }
    P.nrReady = !!(N.na.value && N.nb.value && (!(sh && lw > 0) || (N.nla.value && N.nlb.value)));
  }
  // 「沒有唱臂」的小塊：每個角度、三組都先載一份小的 (全部才 2 MB，轉動時用)；停下來再換現在這兩個角度的大的
  if (s.armBake?.ok) {
    pumpNaLo(R, P);
    const hi = (set, i) => { const key = set + i; let t = P.na.get(key);
      if (t === undefined && settled) { P.na.set(key, null); const nv = mood.v;
        loadBmp(`/deck/noarm_${set}_${String(i).padStart(2, '0')}.avif`, { imageOrientation: 'flipY' }).then(bmp => {
          if (!P.na.has(key) || nv !== mood.v) { bmp.close(); if (P.na.get(key) === null) P.na.delete(key); kick(); return; }
          const tx = new THREE.Texture(bmp); tx.flipY = false; tx.colorSpace = THREE.SRGBColorSpace; tx.minFilter = THREE.LinearFilter; tx.generateMipmaps = false; tx.needsUpdate = true;
          R.initTexture(tx); drop(tx); P.na.set(key, tx); kick(); }).catch(() => P.na.delete(key)); }
      return t || null; };
    const naT = (set, i) => hi(set, i) || P.naLo.get(set + i)?.tex || null;
    const shl = sh && lw > 0 ? sh : null;
    U.xa.value = naT('none', ia); U.xb.value = naT('none', ib);
    if (shl) { U.xla.value = naT(shl, ia); U.xlb.value = naT(shl, ib); }
    P.naReady = !!(U.xa.value && U.xb.value && (!shl || (U.xla.value && U.xlb.value)));
    U.xK.value = P.naReady ? s.armBake.x ?? 0 : 0;
    for (const [k, t] of P.na) { const i = +k.replace(/\D+/g, '');
      if (Math.abs(i - P.f) > 1.5 && Math.abs(i - fT) > 1.5) { P.na.delete(k); t?.dispose(); t?.image?.close?.(); } }
  }
  // 另一組蓋子 (開 / 關)：現在這幾張大圖都好了、而且停著，才預先載同角度那張 (按下開關蓋子，停下來時馬上有照片接手)
  if (settled && !P.upq.length && [...P.cache.values()].every(e => e.tex && !e.loading)) for (const set of ['open', 'closed']) needPhoto(R, P, set, Math.round(fT));
  // 大圖：離要停的角度、或現在的角度太遠的釋放 (小圖全部留著)
  for (const [k, e] of P.cache) {
    const near = Math.min(Math.abs(e.i - fT), Math.abs(e.i - P.f));
    const keep = (sets.includes(e.set) || e.set === 'open' || e.set === 'closed') && near <= 1.5;
    if (!keep) { P.cache.delete(k); if (e.tex) { e.tex.dispose(); e.tex.image.close?.(); } e.bmp?.close(); }
  }
  return P.lidSet !== want || Math.abs(P.f - fT) > 1e-3 || P.upq.length > 0 || P.loq.length > 0 || P.loBusy > 0
    || !settled;   // 剛停下來、還在等那 0.15 秒：繼續跑，時間到才會開始載大圖
}
function toggleLid(s) {
  s.lid.open = !s.lid.open;
  showTip(s, null, ''); setHover(s, null); s.hoverCtl = null; kick();
  localStorage.setItem('deckLid', s.lid.open ? 'open' : 'closed');
  kick();
}

// ── 滑鼠 ──
// 即時畫的蓋子反光強度：跟 Blender 照片逐點對過 (關著 / 開著兩端都對到平均差 < 3)，中間照角度內插
const LID_REFL = [0.22, 1.0];
const LID_INNER = 0.6;   // 蓋子斜的時候內側面的反光 (兩端是 0，照片接得上)
const ray = new THREE.Raycaster(), ndc = new THREE.Vector2(), hitP = new THREE.Vector3();
ray.layers.enableAll();   // 合併後原本的零件在圖層 1 (鏡頭不畫)，滑鼠還是要點得到
function aim(s, e) {
  placeCamera(s); s.camera.updateMatrixWorld();
  const r = s.canvas.getBoundingClientRect();
  ndc.set((e.clientX - r.left) / r.width * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  ray.setFromCamera(ndc, s.camera);
}
function pointAt(s, e, y) {
  aim(s, e);
  return ray.ray.intersectPlane(new THREE.Plane(UP, -y), hitP) ? hitP.clone() : null;
}
function ctrlAt(s, e) {
  aim(s, e);
  const objs = s.ctrls.flatMap(c => c.objs.map(x => x.o));
  const hit = ray.intersectObjects(objs, true)[0];
  if (!hit) return null;
  // 被唱盤其他部分擋住就不算
  const block = ray.intersectObject(s.scene, true).find(h => h.object.visible && !(h.object.material?.transparent) && h.object.type === 'Mesh');
  if (block && block.distance < hit.distance - 0.002 && !block.object.userData.ctrl) return null;
  return hit.object.userData.ctrl || null;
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
  if (e) { s.tip.style.left = `${e.clientX - r.left}px`; s.tip.style.top = `${e.clientY - r.top}px`; }
  s.tip.classList.toggle('show', !!text);
}
// 滑到可以操作的零件上：按鍵微微下沉 (見 frame)，零件被一點點暖光照到 (像桌燈多照到一點，不是發光的介面效果)
const glowMat = new THREE.MeshBasicMaterial({ color: 0xfff1dc, transparent: true, opacity: 0.055, blending: THREE.AdditiveBlending,
  depthWrite: false, depthFunc: THREE.LessEqualDepth, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2, toneMapped: false });
function setHover(s, objs) {
  const key = objs ? objs.map(o => o.uuid).join() : '';
  if (key === (s.hoverKey || '')) return;
  s.hoverKey = key;
  for (const g of s.hoverGlow || []) g.removeFromParent();
  s.hoverGlow = [];
  for (const o of objs || []) o.traverse(n => {
    if (!n.isMesh || n.userData.isGlow || n.material?.blending === THREE.AdditiveBlending) return;
    const g = new THREE.Mesh(n.geometry, glowMat); g.userData.isGlow = true; g.renderOrder = 7; if (n.layers.isEnabled(3)) g.layers.set(3); n.add(g); s.hoverGlow.push(g);
  });
  kick();
}
// 前幾次打開：底下一條提示告訴你可以怎麼玩 (按任何地方或幾秒後就收起來)
function showHint(s) {
  const n = +(localStorage.getItem('deckHintN') || 0);
  if (n >= 4 || s.hint) return;
  localStorage.setItem('deckHintN', n + 1);
  const el = document.createElement('div'); el.id = 'deck-hint';
  el.innerHTML = (s.photo ? ['<b>滑鼠左右移</b> 換角度'] : ['<b>拖曳</b> 轉著看'])
    .concat(['<b>點蓋子</b> 開 / 關', '<b>拖唱臂</b> 跳到別段', '<b>點唱片</b> 播放 / 暫停', '<b>前面的按鍵</b> 歌詞、舞台、點歌、電量、設定'])
    .map(t => `<span>${t}</span>`).join('');
  s.wrap.appendChild(el); s.hint = el;
  requestAnimationFrame(() => el.classList.add('show'));
  s.hintTimer = setTimeout(() => hideHint(s), 9000);
}
function hideHint(s) {
  const el = s.hint; if (!el) return;
  clearTimeout(s.hintTimer); el.classList.remove('show'); setTimeout(() => el.remove(), 600); s.hint = null;
}
function setVolume(s, v) {
  const h = host(); if (!h || h.vol() == null) return;
  h.setVol(v); drawVolume(s);
}

function wire(s) {
  const c = s.wrap;
  c.addEventListener('pointerdown', e => {
    if (!s.active || e.button !== 0) return;
    hideHint(s);
    const ctl = ctrlAt(s, e);
    if (ctl?.knob) {
      // 跟真的旋鈕一樣：按住後繞著旋鈕中心畫圓 (順時針 = 大聲)，轉 270 度 = 0 → 100%
      const r = c.getBoundingClientRect(), p = s.knob.getWorldPosition(new THREE.Vector3()).project(s.camera);
      const cx = r.left + (p.x + 1) / 2 * r.width, cy = r.top + (1 - p.y) / 2 * r.height;
      s.knobDrag = { cx, cy, a: Math.atan2(e.clientX - cx, cy - e.clientY), v: host()?.vol() ?? 0 };
      c.setPointerCapture(e.pointerId); c.style.cursor = 'grabbing'; e.preventDefault(); return;
    }
    if (ctl) { ctl.down = true; s.press = { x: e.clientX, y: e.clientY, ctl }; kick(); return; }
    if (!s.swap && s.lid.k === 1 && overArm(s, e)) {
      s.drag = { a: s.armA, k: null };
      c.setPointerCapture(e.pointerId); c.style.cursor = 'grabbing'; e.preventDefault(); kick(); return;
    }
    // 其他地方：放開時沒移動 = 點一下 (點唱片 = 播放 / 暫停)；有拖 = 轉著看
    s.press = { x: e.clientX, y: e.clientY, rec: !s.swap && s.lid.k === 1 && overRecord(s, e), id: e.pointerId };
  });
  c.addEventListener('pointermove', e => {
    if (!s.active) return;
    if (s.knobDrag) {
      const K = s.knobDrag, dx = e.clientX - K.cx, dy = K.cy - e.clientY;
      if (dx * dx + dy * dy > 36) {   // 太靠近中心角度會亂跳，先不算
        const a = Math.atan2(dx, dy);
        let d = a - K.a; d -= Math.round(d / (2 * Math.PI)) * 2 * Math.PI;
        K.a = a; K.v = Math.max(0, Math.min(1, K.v + d / (1.5 * Math.PI)));
        setVolume(s, K.v);
      }
      showTip(s, e, `音量 ${Math.round((host()?.vol() ?? 0) * 100)}%`); return;
    }
    if (s.drag) {
      Object.assign(s.drag, dragTarget(s, e));
      const h = host(), d = h?.dur() || 0;
      showTip(s, e, s.drag.k === null ? '放回架上' : d ? `${h.fmt(s.drag.k * d)} / ${h.fmt(d)}` : '');
      kick(); return;
    }
    if (s.photo && MODE === 'look' && !s.press) {
      // 停在最近的一張照片上 (兩張中間會疊出重影)，換角度的途中才淡入淡出
      const P = s.photo, x = Math.max(-1, Math.min(1, e.clientX / innerWidth * 2 - 1));
      s.view.taz = Math.round(x * P.center) * P.step; kick();
    }
    if (!s.photo && s.press && !s.press.ctl && !s.orbit && Math.hypot(e.clientX - s.press.x, e.clientY - s.press.y) > 5) {
      s.orbit = { x: e.clientX, y: e.clientY }; s.press = null;
      try { c.setPointerCapture(e.pointerId); } catch {}
      c.style.cursor = 'grabbing'; showTip(s, null, '');
    }
    if (s.orbit) {
      const v = s.view;
      v.taz -= (e.clientX - s.orbit.x) * 0.0085;
      v.tel = Math.max(0.04, Math.min(1.35, v.tel + (e.clientY - s.orbit.y) * 0.006));
      s.orbit.x = e.clientX; s.orbit.y = e.clientY; kick(); return;
    }
    if (s.press) return;
    // 滑過去：顯示是什麼
    const ctl = ctrlAt(s, e);
    const open = s.lid.k === 1, arm = open && !ctl && !s.swap && overArm(s, e), rec = open && !ctl && !arm && !s.swap && overRecord(s, e);
    c.style.cursor = ctl?.knob ? 'grab' : ctl ? 'pointer' : arm ? 'grab' : rec ? 'pointer' : '';
    // 游標旁邊的小標籤：這是什麼、按了會怎樣
    let short = ctl?.lid ? (s.lid.open ? '關上蓋子' : '打開蓋子') : ctl?.knob ? '音量 · 按住繞圈轉' : ctl ? ctl.label
      : arm ? '拖曳 · 跳到別段' : rec ? (s.playing ? '點一下 · 暫停' : '點一下 · 播放') : '';
    // 蓋子的提示：剛滑上去時出現 1.2 秒就收起來 (蓋子上有歌詞，一直擋著會看不到)
    if (ctl?.lid) { s.lidTipAt ??= performance.now(); if (performance.now() - s.lidTipAt > 1200) short = ''; else clearTimeout(s.lidTipT), s.lidTipT = setTimeout(() => { if (s.lidTipAt) showTip(s, null, ''); }, 1250); }
    else { s.lidTipAt = null; clearTimeout(s.lidTipT); }
    showTip(s, e, short);
    const hc = ctl?.depth ? ctl : null; if (hc !== s.hoverCtl) { s.hoverCtl = hc; kick(); }
    setHover(s, ctl?.lid || ctl?.depth ? null : ctl ? ctl.objs.map(x => x.o) : arm ? [s.swing] : null);   // 按鍵用下沉表示；唱片本身不加光
    c.removeAttribute('title');   // 只用自己的小標籤 (不要再跳出瀏覽器的提示，兩個疊在一起)
  });
  const end = e => {
    if (!s.active) { s.press = null; s.orbit = null; s.knobDrag = null; return; }
    if (s.knobDrag) { s.knobDrag = null; c.style.cursor = ''; setTimeout(() => showTip(s, null, ''), 500); return; }
    if (s.drag) {
      const h = host(), k = s.drag.k, d = h?.dur() || 0;
      s.drag = null; c.style.cursor = ''; showTip(s, e, '');
      if (h && k !== null && d) { h.seek(k * d); if (!h.playing()) h.toggle(); }   // 唱針放上唱片 = 從那裡開始播
      else if (h && k === null && h.playing()) h.toggle();                          // 放回架上 = 暫停
      syncPlaying(s); kick(); return;
    }
    if (s.orbit) { s.orbit = null; c.style.cursor = ''; kick(); return; }
    const p = s.press; s.press = null;
    if (!p || e.type !== 'pointerup') { if (p?.ctl) { p.ctl.down = false; kick(); } return; }
    if (p.ctl) {
      p.ctl.down = false; kick();
      if (ctrlAt(s, e) === p.ctl) { s.eatClick = true; p.ctl.act?.(); setTimeout(() => syncPlaying(s), 50); }
    } else if (p.rec && overRecord(s, e)) { host()?.toggle(); syncPlaying(s); }
  };
  c.addEventListener('pointerup', end);
  c.addEventListener('pointercancel', end);
  // 按了底座上的鍵 (打開選單之類)：這次點擊不要再傳出去，不然選單會被「點到外面」關掉
  c.addEventListener('click', e => { if (s.eatClick) { s.eatClick = false; e.stopPropagation(); } });
  c.addEventListener('dblclick', e => {
    if (s.photo || !s.active || ctrlAt(s, e) || overRecord(s, e)) return;
    // 回到正面 (轉最近的那一圈回去)
    const v = s.view, k = Math.round((v.taz - VIEW0.az) / (2 * Math.PI));
    v.taz = VIEW0.az + k * 2 * Math.PI; v.tel = VIEW0.el; v.tzoom = 1; kick();
  });
  c.addEventListener('wheel', e => {
    if (!s.active) return;
    e.preventDefault(); e.stopPropagation();   // 不要傳到外面 (外面的滾輪 = 音量)
    if (ctrlAt(s, e)?.knob) { setVolume(s, (host()?.vol() ?? 0) + (e.deltaY > 0 ? -0.04 : 0.04)); return; }
    if (!s.photo) s.view.tzoom = Math.max(0.45, Math.min(1.6, s.view.tzoom * Math.exp(e.deltaY * 0.0012))); kick();
  }, { passive: false });
  c.addEventListener('pointerleave', () => {
    s.lidTipAt = null; clearTimeout(s.lidTipT);   // 下次滑回蓋子上提示再出現一次
    if (!s.drag && !s.knobDrag) { showTip(s, null, ''); setHover(s, null); s.hoverCtl = null; kick(); }
    if (s.photo) { s.view.taz = 0; kick(); }
  });
}

function syncPlaying(s) {
  const h = host();
  const p = h ? h.playing() : !s.wrap.classList.contains('paused');
  if (p !== s.playing) { s.playing = p; s.dispKey = ''; kick(); }
}

// 每 0.2 秒看一次：播放狀態、換歌、歌詞、時間、音量、主題色
let pollN = 0;
function poll() {
  const s = S; if (!s || !s.active) return;
  syncPlaying(s);
  const h = host();
  const key = h ? h.key() : '';
  if (key !== s.songKey) {
    const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
    applyAccent(s);   // 顏色跟著一起換，不要等一秒後歌詞又重畫一次
    if (s.songKey && key && !calm) { s.swap = { phase: 'wait', k: 0, hold: 0 }; s.drag = null; if (s.photo) s.photo.nrReady = false; }
    s.songKey = key; kick();
  }
  if (h) {
    const L = s.lyr, lines = h.lines(), synced = h.synced();
    const lk = `${key}|${synced}|${lines.length}|${lines[0] || ''}|${lines[lines.length - 1] || ''}`;
    if (lk !== L.key) { L.key = lk; L.lines = lines; L.synced = synced; L.title = h.title(); L.artist = h.artist(); L.pos = Math.max(0, h.idx()); L.dirty = true; kick(); }
    const idx = synced ? h.idx() : -1;
    if (idx !== L.idx) { L.idx = idx; kick(); }
    drawDisplay(s); drawVolume(s);
  }
  if (++pollN % 5 === 0) applyAccent(s);
  moodTick(s);
  // 播放中唱臂一直跟著進度在走；暫停時不用畫
  if (s.playing) kick(true);
}

let loading = null, want = false, timer = 0;
// 照片模式的唱盤會蓋滿整個視窗：後面網頁的背景 (會動的大片模糊色塊) 看不到，停掉省顯示卡
const coverBg = on => document.getElementById('bg')?.classList.toggle('deck-covered', on);
export function start() {
  want = true;
  const wrap = document.getElementById('cover-wrap');
  // 主頁每次收到播放狀態 (一秒好幾次) 都會再叫一次 start：已經在跑就什麼都不做
  // (以前每次都重做歌詞圖、重算大小，每一格都在重新上傳貼圖給顯示卡)
  if (S && S.active) return Promise.resolve();
  clearInterval(timer); timer = setInterval(poll, 200);
  if (loading && !S) return loading;
  if (S) { S.active = true; wrap.classList.add('deck-on'); coverBg(!!S.photo); wake(S); resize(); setArt(S); syncPlaying(S); applyAccent(S); S.lyr.dirty = true; kick(); return Promise.resolve(); }
  if (loading) return loading;
  loading = build(wrap).then(precompile).then(async s => {
    s.boot = true; S = s;   // boot：第一格要用的都備好之前先不畫
    syncPlaying(s);
    s.songKey = host()?.key() || '';
    s.armA = s.playing ? angForR(s, rForProgress(progress())) : PARK;
    s.lift = 0; s.rest = s.playing ? 0 : 1;   // 沒在播：唱臂躺在托槽上
    new MutationObserver(() => syncPlaying(S)).observe(wrap, { attributes: true, attributeFilter: ['class'] });
    const img = document.getElementById('cover');
    img.addEventListener('load', () => setArt(S)); img.addEventListener('error', () => setArt(S));
    new MutationObserver(() => setArt(S)).observe(img, { attributes: true, attributeFilter: ['src'] });
    new ResizeObserver(resize).observe(wrap);
    wire(s);
    document.addEventListener('visibilitychange', () => { if (document.hidden) S.awayAt ||= performance.now(); else { poll(); kick(); } });
    let perfKey = '';
    window.addEventListener('deckperf', () => {
      const k = `${!!PERF().game}${PERF().ratio || ''}|${!!PERF().hidden}`; if (k === perfKey || !S) return;
      const gameChanged = perfKey.split('|')[0] !== k.split('|')[0]; perfKey = k;
      if (PERF().hidden) { S.awayAt ||= performance.now(); if (S.raf) cancelAnimationFrame(S.raf); S.raf = 0; return; }
      poll();   // 先看是不是換歌了，再畫第一格
      S.dispKey = ''; wake(S); if (gameChanged) resize(); kick();
    });
    S.active = want;
    if (want) { wrap.classList.add('deck-on'); coverBg(!!S.photo); }
    resize(); setArt(S); await rest(); applyAccent(S); poll();
    { const R = S.renderer; for (const x of [S.label.material.map, S.dispCv.t, S.ringCv.t]) if (x) { await drained(R); R.initTexture(x); }
      if (S.lyr.dirty) {   // 蓋子和牆上的底圖都很大：先畫好、送好，不要擠在第一格
        S.lyr.dirty = false; drawLid(S); S.wallDue = false; await rest(); R.initTexture(S.lidCv.t); await drained(R);
        if (S.wallCv) { drawLyrics(S, S.wallCv, 'wall'); await rest(); R.initTexture(S.wallCv.t); } }
      await drained(R); }
    S.boot = false; kick(); if (want) showHint(S);
    loadArmBake(S);
    setTimeout(() => warmUp(S), 2500);   // 照片先載好、畫面穩了再編
  }).catch(e => {
    console.warn('[deck] 3D 唱盤載入失敗，改用一般版面', e);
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
    S.active = false; S.drag = null; S.orbit = null; S.knobDrag = null; S.press = null;
    if (S.raf) cancelAnimationFrame(S.raf); S.raf = 0;
    S.wrap.style.cursor = ''; S.wrap.removeAttribute('title'); S.tip.classList.remove('show');
  }
  document.getElementById('cover-wrap')?.classList.remove('deck-on');
  coverBg(false);
}
