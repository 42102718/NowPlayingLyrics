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

window.deckLoaded = true;
const RPM = 100 / 3;
const PARK = THREE.MathUtils.degToRad(22.5); // 唱臂收在架上時，相對 Blender 擺放角度往外擺多少 (正上方看剛好落在架子的托槽上)
const LIFT = 0.016;                           // 唱臂抬起 (弧度，唱針離開唱片約 4 mm)
const LABEL_R = 0.0498, REC_R = 0.1515;
const R_OUT = 0.1445, R_IN = 0.062;           // 有溝紋的範圍：歌從外圈 R_OUT 播到內圈 R_IN
const LID_OPEN = THREE.MathUtils.degToRad(78); // 防塵蓋打開的角度
const UP = new THREE.Vector3(0, 1, 0), Z = new THREE.Vector3(0, 0, 1);
const ICON_FONT = '"Segoe Fluent Icons","Segoe MDL2 Assets"';
const host = () => window.deckHost;
const uiFont = () => getComputedStyle(document.body).fontFamily || 'sans-serif';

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
    'TT LED': P({ color: 0x111111, emissive: 0xffffff, emissiveIntensity: 0 }),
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

// 畫在 canvas 上的貼圖 (印字、按鍵圖示、顯示窗、蓋子上的歌詞)
function canvasTex(w, h) {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  return { c, g: c.getContext('2d'), t };
}
function printPlane(text, wM, hM, { font = uiFont(), icon = false, color = '#e8e8e8' } = {}) {
  // 底座上的印字 / 圖示：有受光的平面 (像真的印上去)，不是發光貼紙
  const px = 1400, ct = canvasTex(Math.round(wM * px), Math.round(hM * px));
  const g = ct.g;
  g.fillStyle = color; g.textAlign = 'center'; g.textBaseline = 'middle';
  g.font = `${icon ? 400 : 600} ${Math.round(hM * px * (icon ? 0.78 : 0.72))}px ${icon ? ICON_FONT : font}`;
  g.fillText(text, ct.c.width / 2, ct.c.height / 2 + (icon ? 0 : ct.c.height * 0.04));
  ct.t.needsUpdate = true;
  return new THREE.Mesh(new THREE.PlaneGeometry(wM, hM),
    new THREE.MeshStandardMaterial({ map: ct.t, transparent: true, roughness: 0.6, metalness: 0, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2 }));
}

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
  const camera = new THREE.PerspectiveCamera(30, 16 / 10, 0.02, 20);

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
  const mats = materials();
  const nodes = {};
  model.traverse(o => {
    nodes[o.name.replace(/_/g, ' ')] = o;
    if (!o.isMesh) return;
    o.castShadow = o.receiveShadow = true;
    const name = (o.material.name || '').replace(/\.\d+$/, '');
    if (name === 'TT Vinyl') planarUV(o.geometry);
    if (mats[name]) o.material = mats[name];
    else if (name.startsWith('TT Walnut')) {
      // 黑染木頭：沿用烘焙好的木紋、粗糙度和凹凸，只把顏色染深，上一層半霧面的漆
      const w = o.material;
      o.material = new THREE.MeshPhysicalMaterial({ map: w.map, roughnessMap: w.roughnessMap, normalMap: w.normalMap,
        normalScale: new THREE.Vector2(1.2, -1.2), color: new THREE.Color(0.13, 0.12, 0.115), roughness: 0.85, metalness: 0,
        clearcoat: 0.55, clearcoatRoughness: 0.22, envMapIntensity: 0.9 });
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

  // ── 防塵蓋：煙燻壓克力，後緣鉸鏈，打開斜立在唱盤後面；歌詞印在蓋子內側 ──
  const lidW = ps.x + 0.004, lidD = ps.z + 0.004, lidH = box.max.y - pb.max.y + 0.014, T = 0.004;
  const acrylic = new THREE.MeshPhysicalMaterial({ color: 0x15151a, transparent: true, opacity: 0.3, roughness: 0.03, metalness: 0,
    clearcoat: 1, clearcoatRoughness: 0.02, envMapIntensity: 1.5, depthWrite: false, side: THREE.DoubleSide });
  const edge = acrylic.clone(); edge.opacity = 0.55;   // 壓克力的切邊看起來比較厚、比較深
  const lid = new THREE.Group();
  lid.position.set(pc.x, pb.max.y, pb.min.z - 0.002);
  const slab = (w, h, d, x, y, z, m) => { const o = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), m); o.position.set(x, y, z); o.renderOrder = 3; lid.add(o); return o; };
  slab(lidW, T, lidD, 0, lidH - T / 2, lidD / 2, acrylic);                 // 頂板
  slab(lidW, lidH, T, 0, lidH / 2, lidD - T / 2, edge);                    // 前
  slab(lidW, lidH, T, 0, lidH / 2, T / 2, edge);                           // 後
  slab(T, lidH, lidD, -lidW / 2 + T / 2, lidH / 2, lidD / 2, edge);        // 左
  slab(T, lidH, lidD, lidW / 2 - T / 2, lidH / 2, lidD / 2, edge);         // 右
  const lidCv = canvasTex(2048, Math.round(2048 * lidD / lidW));
  const lyric = new THREE.Mesh(new THREE.PlaneGeometry(lidW - 0.02, lidD - 0.02),
    new THREE.MeshBasicMaterial({ map: lidCv.t, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false, side: THREE.DoubleSide }));
  lyric.rotation.x = Math.PI / 2;                       // 面向蓋子內側 (打開後朝前)，字的上方 = 蓋子前緣 = 打開後的上方
  lyric.position.set(0, lidH - T - 0.0006, lidD / 2);
  lyric.renderOrder = 4;
  lid.add(lyric);
  lid.rotation.x = -LID_OPEN;
  scene.add(lid);
  // 鉸鏈
  const hingeM = mats['TT Brushed Aluminium'];
  for (const sx of [-0.3, 0.3]) {
    const hg = new THREE.Mesh(new THREE.BoxGeometry(0.03, 0.022, 0.008), hingeM);
    hg.position.set(pc.x + sx * ps.x, pb.max.y - 0.006, pb.min.z - 0.004); hg.castShadow = true; scene.add(hg);
  }

  // ── 底座正面：音量旋鈕、一排功能鍵、玻璃後面的顯示窗 ──
  const fz = pb.max.z, fy = pb.min.y + ps.y * 0.56, alu = mats['TT Brushed Aluminium'];
  const ctrls = [];
  const addCtrl = (c) => {
    c.objs = c.objs.map(o => ({ o, p0: o.getWorldPosition(new THREE.Vector3()) }));
    c.k = 0; c.down = false; ctrls.push(c);
    for (const { o } of c.objs) o.traverse(n => { if (n.isMesh) n.userData.ctrl = c; });
    return c;
  };
  const toScene = (o) => { scene.add(o); o.updateMatrixWorld(true); return o; };

  // 顯示窗
  const dW = ps.x * 0.45, dH = dW / 6.2, dX = pc.x + ps.x * 0.25;
  const bezel = toScene(new THREE.Mesh(new THREE.BoxGeometry(dW + 0.006, dH + 0.006, 0.0016),
    new THREE.MeshPhysicalMaterial({ color: 0x050505, roughness: 0.55, metalness: 0.3 })));
  bezel.position.set(dX, fy, fz + 0.0002);
  const dispCv = canvasTex(1300, Math.round(1300 * dH / dW));
  const disp = toScene(new THREE.Mesh(new THREE.PlaneGeometry(dW, dH), new THREE.MeshBasicMaterial({ map: dispCv.t, toneMapped: false })));
  disp.position.set(dX, fy, fz + 0.0011);
  const glass = toScene(new THREE.Mesh(new THREE.PlaneGeometry(dW + 0.002, dH + 0.002), new THREE.MeshPhysicalMaterial({
    color: 0x101012, transparent: true, opacity: 0.38, roughness: 0.04, metalness: 0, clearcoat: 1, clearcoatRoughness: 0.02, envMapIntensity: 1.6 })));
  glass.position.set(dX, fy, fz + 0.0016);

  // 功能鍵：鋁製圓鍵，鍵面刻圖示，下面印字
  const keys = [
    ['', '歌詞', '歌詞不對或不準：重新找、手動搜尋、對齊時間', '#btn-lyrmenu'],
    ['', '舞台', '全螢幕歌詞演出，唱歌台、OBS 用 (S)', '#btn-stage'],
    ['', '點歌', '直播點歌單', '#btn-queue'],
    ['', '電量', '耳機、滑鼠、鍵盤、手把的電量 (D)', '#btn-devices'],
    ['', '設定', '設定 (Ctrl + ,)', '#btn-settings'],
  ];
  const kr = 0.0085, kStep = 0.031, kx0 = pc.x - ps.x * 0.5 + 0.083;
  keys.forEach(([glyph, name, tipText, sel], i) => {
    const x = kx0 + i * kStep;
    const g = new THREE.Group(); g.position.set(x, fy + 0.006, fz + 0.002);
    const cap = new THREE.Mesh(new THREE.CylinderGeometry(kr, kr, 0.006, 40), alu);
    cap.rotation.x = Math.PI / 2; cap.castShadow = true; g.add(cap);
    const ic = printPlane(glyph, kr * 1.5, kr * 1.5, { icon: true, color: '#2a2a2e' });
    ic.position.z = 0.0031; g.add(ic);
    toScene(g);
    const lb = toScene(printPlane(name, 0.026, 0.0075));
    lb.position.set(x, fy - 0.0125, fz + 0.0004);
    addCtrl({ objs: [g], dir: new THREE.Vector3(0, 0, -1), depth: 0.0022, tip: tipText, label: name, act: () => host()?.click(sel) });
  });

  // 音量旋鈕：有刻度線的鋁旋鈕，外圈一圈主題色的燈表示音量
  const knobX = pc.x - ps.x * 0.5 + 0.034, kR = 0.0145;
  const ringCv = canvasTex(512, 512);
  const ring = toScene(new THREE.Mesh(new THREE.PlaneGeometry(kR * 3.1, kR * 3.1),
    new THREE.MeshBasicMaterial({ map: ringCv.t, transparent: true, toneMapped: false, depthWrite: false })));
  ring.position.set(knobX, fy, fz + 0.0005);
  const knob = new THREE.Group(); knob.position.set(knobX, fy, fz + 0.0065);
  const kb = new THREE.Mesh(new THREE.CylinderGeometry(kR, kR * 1.04, 0.011, 64), alu); kb.rotation.x = Math.PI / 2; kb.castShadow = true; knob.add(kb);
  const kface = new THREE.Mesh(new THREE.CircleGeometry(kR * 0.86, 64), new THREE.MeshPhysicalMaterial({ color: 0x1a1a1c, metalness: 0.6, roughness: 0.35 }));
  kface.position.z = 0.00552; knob.add(kface);
  const kmark = new THREE.Mesh(new THREE.BoxGeometry(0.0015, kR * 0.6, 0.0004), new THREE.MeshBasicMaterial({ color: 0xffffff, toneMapped: false }));
  kmark.position.set(0, kR * 0.5, 0.0058); knob.add(kmark);
  toScene(knob);
  const knobCtrl = addCtrl({ objs: [knob], dir: new THREE.Vector3(0, 0, -1), depth: 0, tip: '音量：上下拖曳或滾滾輪 (只調播放器自己)', label: '音量', knob: true });

  // 面板上的實體鍵：START = 播放 / 暫停，原本的 33 / 45 轉速鍵 = 上一首 / 下一首 (印字換成圖示)
  const topKey = (nodeName, txtName, glyph, tipText, label, act) => {
    const o = nodes[nodeName]; if (!o) return;
    if (nodes[txtName]) nodes[txtName].visible = false;   // 原本的 33 / 45 印字
    // 圖示直接印在鍵面上 (跟著鍵一起按下去)
    const kb = new THREE.Box3().setFromObject(o), kc = kb.getCenter(new THREE.Vector3()), ks = kb.getSize(new THREE.Vector3());
    const sz = Math.min(ks.x, ks.z) * (glyph.length > 1 ? 0.36 : 0.85);
    const ic = printPlane(glyph, glyph.length > 1 ? sz * 2 : sz, sz, { icon: true, color: '#26262a' });
    ic.rotation.x = -Math.PI / 2;
    ic.position.copy(o.worldToLocal(new THREE.Vector3(kc.x, kb.max.y + 0.0002, kc.z)));
    ic.quaternion.premultiply(o.getWorldQuaternion(new THREE.Quaternion()).invert());
    ic.scale.divide(o.getWorldScale(new THREE.Vector3()));
    o.add(ic);
    addCtrl({ objs: [o], dir: new THREE.Vector3(0, -1, 0), depth: 0.0018, tip: tipText, label, act });
  };
  topKey('Start Button', 'Txt Start', '', '播放 / 暫停 (空白鍵)', '播放 / 暫停', () => host()?.toggle());
  topKey('Btn 33', 'Txt 33', '', '上一首 (Ctrl + ←)', '上一首', () => host()?.skip(-1));
  topKey('Btn 45', 'Txt 45', '', '下一首 (Ctrl + →)', '下一首', () => host()?.skip(1));

  // 鏡頭繞著整台 (含打開的蓋子) 的中心轉
  const target = new THREE.Vector3(pc.x, pb.max.y + 0.1, pc.z - 0.07);

  return { wrap, canvas, tip, renderer, scene, camera, spin, pivot, swing, pivotQ0, swingQ0, label, box, hemi, rim, diamond,
           record, recWorld0, recMats, recO: 1, recC, recTop, table, pivotW, armY, mats,
           lid, lidCv, dispCv, ringCv, knob, knobCtrl, ctrls, target,
           ang: 0, vel: 0, armA: PARK, lift: 1, t: performance.now(), raf: 0, active: true, playing: false,
           drag: null, press: null, orbit: null, knobDrag: null, swap: null, songKey: '', accent: '', accentColor: null,
           lyr: { key: '', lines: [], synced: false, idx: -1, pos: 0, title: '', artist: '', dirty: true },
           dispKey: '', vol: null, view: { ...VIEW0, taz: VIEW0.az, tel: VIEW0.el, tzoom: 1 }, artKey: '' };
}
const VIEW0 = { az: 0.5, el: 0.36, zoom: 1 };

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

// ── 蓋子上的歌詞：目前這句在中間偏上最亮，前後幾句淡淡的；換句時整排往上捲 ──
function drawLid(s) {
  const L = s.lyr, { c, g, t } = s.lidCv, W = c.width, H = c.height;
  g.clearRect(0, 0, W, H);
  t.needsUpdate = true;
  const font = uiFont(), col = accentHex(s), pad = W * 0.07;
  const fit = (text, size, weight, maxW) => {
    g.font = `${weight} ${size}px ${font}`;
    const w = g.measureText(text).width;
    if (w > maxW) { size *= maxW / w; g.font = `${weight} ${size}px ${font}`; }
    return size;
  };
  g.textAlign = 'center'; g.textBaseline = 'middle';
  // 上方小字：歌名 · 歌手
  if (L.title) {
    g.shadowBlur = 0; g.fillStyle = 'rgba(255,255,255,0.42)';
    fit(L.artist ? `${L.title}  ·  ${L.artist}` : L.title, H * 0.045, 600, W - pad * 2);
    g.fillText(L.artist ? `${L.title}  ·  ${L.artist}` : L.title, W / 2, H * 0.07);
  }
  if (!L.synced || !L.lines.length) {
    // 沒有同步歌詞：歌名大大地印在中間
    const big = L.title || '等待播放…';
    g.fillStyle = col; g.shadowColor = col; g.shadowBlur = H * 0.02;
    fit(big, H * 0.1, 700, W - pad * 2); g.fillText(big, W / 2, H * 0.36);
    if (L.title) {
      g.shadowBlur = 0; g.fillStyle = 'rgba(255,255,255,0.4)';
      fit(L.lines.length ? '這首的歌詞沒有時間軸' : '找不到這首的歌詞', H * 0.04, 500, W - pad * 2);
      g.fillText(L.lines.length ? '這首的歌詞沒有時間軸' : '找不到這首的歌詞', W / 2, H * 0.48);
    }
    return;
  }
  const cy = H * 0.43, lh = H * 0.105, base = H * 0.07;
  const from = Math.floor(L.pos) - 3, to = Math.ceil(L.pos) + 4;
  for (let i = Math.max(0, from); i <= Math.min(L.lines.length - 1, to); i++) {
    const d = i - L.pos, ad = Math.abs(d);
    if (d < -2.6 || d > 3.6) continue;                      // 上面留給歌名，不要疊到
    const text = (L.lines[i] || '').trim() || '♪';
    const cur = Math.max(0, 1 - ad);                        // 1 = 正在唱的這句
    const y = cy + d * lh;
    const size = fit(text, base * (0.78 + 0.22 * cur), 700, W - pad * 2);
    void size;
    if (cur > 0.02) {
      g.globalAlpha = cur; g.fillStyle = col; g.shadowColor = col; g.shadowBlur = H * 0.025;
      g.fillText(text, W / 2, y);
    }
    const edge = d < 0 ? Math.min(1, (2.6 + d) / 0.8) : 1;  // 最上面那句捲出去時淡掉
    g.globalAlpha = (1 - cur) * Math.max(0, 0.42 - ad * 0.1) * edge; g.shadowBlur = 0; g.fillStyle = '#ffffff';
    if (g.globalAlpha > 0.01) g.fillText(text, W / 2, y);
  }
  g.globalAlpha = 1; g.shadowBlur = 0;
}

// ── 顯示窗：目前時間、進度條、總長度 (點陣的液晶質感) ──
function drawDisplay(s) {
  const h = host(); if (!h) return;
  const d = h.dur() || 0, p = h.pos() || 0, k = d ? Math.min(1, p / d) : 0;
  const { c, g, t } = s.dispCv, W = c.width, H = c.height;
  const key = `${h.fmt(p)}|${h.fmt(d)}|${Math.round(k * 300)}|${s.playing}|${s.accent}`;
  if (key === s.dispKey) return;
  s.dispKey = key;
  const col = accentHex(s), font = uiFont();
  g.globalAlpha = 1; g.fillStyle = '#020203'; g.fillRect(0, 0, W, H);
  g.font = `500 ${Math.round(H * 0.46)}px ${font}`; g.fillStyle = col; g.globalAlpha = 0.95; g.textBaseline = 'middle';
  g.textAlign = 'left'; g.fillText(d ? h.fmt(p) : '--:--', W * 0.035, H * 0.53);
  g.textAlign = 'right'; g.fillText(d ? h.fmt(d) : '--:--', W * 0.965, H * 0.53);
  const bx = W * 0.22, bw = W * 0.56, by = H * 0.5 - 5;
  g.globalAlpha = 0.16; g.fillRect(bx, by, bw, 10); g.globalAlpha = 0.95; g.fillRect(bx, by, bw * k, 10);
  g.globalAlpha = 0.18; g.fillStyle = '#000';
  for (let y = 0; y < H; y += 4) g.fillRect(0, y, W, 1.4);
  for (let x = 0; x < W; x += 4) g.fillRect(x, 0, 1.4, H);
  g.globalAlpha = 1;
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
    g.strokeStyle = on ? accentHex(s) : 'rgba(255,255,255,0.18)'; g.lineWidth = N * 0.022;
    g.shadowColor = accentHex(s); g.shadowBlur = on ? N * 0.03 : 0;
    g.beginPath(); g.moveTo(cx + Math.cos(a) * r * 0.86, cx + Math.sin(a) * r * 0.86); g.lineTo(cx + Math.cos(a) * r, cx + Math.sin(a) * r); g.stroke();
  }
  t.needsUpdate = true;
  kick();
}

// ── 換歌：唱臂收回 → 舊唱片拿走 → 新唱片放上來 → 唱針落下 ──
// 唱片拿起來往左後方移一小段、同時淡出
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
  const approach = (cur, tgt, tau) => calm ? tgt : cur + (tgt - cur) * (1 - Math.exp(-dt / tau));

  // 轉速：慢慢轉起來 / 慢慢停 (順時針 = 繞 Y 負方向)
  const vt = s.playing ? -RPM / 60 * 2 * Math.PI : 0;
  s.vel = approach(s.vel, vt, 0.45);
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
  if (s.drag) s.armA = approach(s.armA, tgtA, 0.05);
  else if (!far || s.lift === 1) {
    // 要移很遠就先抬起來再移 (等抬好了才動)；跟著進度的小移動直接走
    const d = tgtA - s.armA, v = Math.min(0.9, Math.abs(d) * 5 + 0.05) * dt;
    s.armA = calm || Math.abs(d) <= v ? tgtA : s.armA + Math.sign(d) * v;
  }
  s.pivot.quaternion.copy(s.pivotQ0).premultiply(new THREE.Quaternion().setFromAxisAngle(UP, s.armA));
  s.swing.quaternion.copy(s.swingQ0).multiply(new THREE.Quaternion().setFromAxisAngle(Z, LIFT * smooth(s.lift)));

  // 按鍵按下去 / 彈回來
  let keysMoving = false;
  for (const c of s.ctrls) {
    if (!c.depth) continue;
    const kt = c.down ? 1 : 0;
    if (c.k !== kt) {
      c.k = calm ? kt : (kt > c.k ? Math.min(1, c.k + dt / 0.05) : Math.max(0, c.k - dt / 0.12));
      for (const { o, p0 } of c.objs) o.position.copy(o.parent.worldToLocal(p0.clone().addScaledVector(c.dir, c.depth * c.k)));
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
  if (L.pos !== tgtPos) { L.pos = approach(L.pos, tgtPos, 0.16); if (Math.abs(L.pos - tgtPos) < 0.002) L.pos = tgtPos; L.dirty = true; }
  if (L.dirty) { L.dirty = false; drawLid(s); }

  // 鏡頭
  const v = s.view;
  v.az = approach(v.az, v.taz, 0.12); v.el = approach(v.el, v.tel, 0.12); v.zoom = approach(v.zoom, v.tzoom, 0.15);
  placeCamera(s);
  s.renderer.render(s.scene, s.camera);

  const moving = s.vel !== 0 || s.armA !== tgtA || s.lift !== liftT || s.swap || s.drag || s.orbit || keysMoving
    || L.pos !== tgtPos || Math.abs(led.emissiveIntensity - ledT) > 0.01
    || Math.abs(v.az - v.taz) > 1e-4 || Math.abs(v.el - v.tel) > 1e-4 || Math.abs(v.zoom - v.tzoom) > 1e-4;
  if (moving) s.raf = requestAnimationFrame(frame);
}

function placeCamera(s) {
  // 整台 (含打開的蓋子) 大約是半徑 0.33 m 的球：依視窗比例算出剛好放得下的距離
  const v = s.view, cam = s.camera;
  const vf = THREE.MathUtils.degToRad(cam.fov) / 2, hf = Math.atan(Math.tan(vf) * cam.aspect);
  const dist = 0.36 / Math.sin(Math.min(vf, hf)) * v.zoom;
  const t = s.target;
  cam.position.set(t.x + dist * Math.cos(v.el) * Math.sin(v.az), t.y + dist * Math.sin(v.el), t.z + dist * Math.cos(v.el) * Math.cos(v.az));
  cam.lookAt(t);
}

function kick() { if (S && S.active && !S.raf) { S.t = performance.now(); S.raf = requestAnimationFrame(frame); } }

function resize() {
  const s = S; if (!s) return;
  const w = s.canvas.clientWidth, h = s.canvas.clientHeight;
  if (!w || !h) return;
  s.renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
  s.renderer.setSize(w, h, false);
  s.camera.aspect = w / h;
  s.camera.updateProjectionMatrix();
  kick();
}

// ── 滑鼠 ──
const ray = new THREE.Raycaster(), ndc = new THREE.Vector2(), hitP = new THREE.Vector3();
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
function setVolume(s, v) {
  const h = host(); if (!h || h.vol() == null) return;
  h.setVol(v); drawVolume(s);
}

function wire(s) {
  const c = s.wrap;
  c.addEventListener('pointerdown', e => {
    if (!s.active || e.button !== 0) return;
    const ctl = ctrlAt(s, e);
    if (ctl?.knob) {
      s.knobDrag = { y: e.clientY, v: host()?.vol() ?? 0 };
      c.setPointerCapture(e.pointerId); c.style.cursor = 'ns-resize'; e.preventDefault(); return;
    }
    if (ctl) { ctl.down = true; s.press = { x: e.clientX, y: e.clientY, ctl }; kick(); return; }
    if (!s.swap && overArm(s, e)) {
      s.drag = { a: s.armA, k: null };
      c.setPointerCapture(e.pointerId); c.style.cursor = 'grabbing'; e.preventDefault(); kick(); return;
    }
    // 其他地方：放開時沒移動 = 點一下 (點唱片 = 播放 / 暫停)；有拖 = 轉著看
    s.press = { x: e.clientX, y: e.clientY, rec: !s.swap && overRecord(s, e), id: e.pointerId };
  });
  c.addEventListener('pointermove', e => {
    if (!s.active) return;
    if (s.knobDrag) {
      setVolume(s, s.knobDrag.v + (s.knobDrag.y - e.clientY) / 180);
      showTip(s, e, `音量 ${Math.round((host()?.vol() ?? 0) * 100)}%`); return;
    }
    if (s.drag) {
      Object.assign(s.drag, dragTarget(s, e));
      const h = host(), d = h?.dur() || 0;
      showTip(s, e, s.drag.k === null ? '放回架上' : d ? `${h.fmt(s.drag.k * d)} / ${h.fmt(d)}` : '');
      kick(); return;
    }
    if (s.press && !s.press.ctl && !s.orbit && Math.hypot(e.clientX - s.press.x, e.clientY - s.press.y) > 5) {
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
    const arm = !ctl && !s.swap && overArm(s, e), rec = !ctl && !arm && !s.swap && overRecord(s, e);
    c.style.cursor = ctl?.knob ? 'ns-resize' : ctl ? 'pointer' : arm ? 'grab' : rec ? 'pointer' : '';
    const t = ctl ? ctl.tip : arm ? '拖曳唱臂：跳到歌曲的其他位置 (拖回架上 = 暫停)' : rec ? (s.playing ? '點一下暫停' : '點一下播放') : '';
    showTip(s, e, ctl ? ctl.label : '');
    if (t) c.title = t; else c.removeAttribute('title');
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
    if (!s.active || ctrlAt(s, e) || overRecord(s, e)) return;
    // 回到正面 (轉最近的那一圈回去)
    const v = s.view, k = Math.round((v.taz - VIEW0.az) / (2 * Math.PI));
    v.taz = VIEW0.az + k * 2 * Math.PI; v.tel = VIEW0.el; v.tzoom = 1; kick();
  });
  c.addEventListener('wheel', e => {
    if (!s.active) return;
    e.preventDefault(); e.stopPropagation();   // 不要傳到外面 (外面的滾輪 = 音量)
    if (ctrlAt(s, e)?.knob) { setVolume(s, (host()?.vol() ?? 0) + (e.deltaY > 0 ? -0.04 : 0.04)); return; }
    s.view.tzoom = Math.max(0.45, Math.min(1.6, s.view.tzoom * Math.exp(e.deltaY * 0.0012))); kick();
  }, { passive: false });
  c.addEventListener('pointerleave', () => { if (!s.drag && !s.knobDrag) showTip(s, null, ''); });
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
    if (s.songKey && key && !calm) { s.swap = { phase: 'wait', k: 0, hold: 0 }; s.drag = null; }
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
  // 播放中唱臂一直跟著進度在走；暫停時不用畫
  if (s.playing) kick();
}

let loading = null, want = false, timer = 0;
export function start() {
  want = true;
  const wrap = document.getElementById('cover-wrap');
  clearInterval(timer); timer = setInterval(poll, 200);
  if (S) { S.active = true; wrap.classList.add('deck-on'); resize(); setArt(S); syncPlaying(S); applyAccent(S); S.lyr.dirty = true; kick(); return Promise.resolve(); }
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
    resize(); setArt(S); applyAccent(S); poll(); kick();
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
}
