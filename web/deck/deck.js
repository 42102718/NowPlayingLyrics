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
const UP = new THREE.Vector3(0, 1, 0), Z = new THREE.Vector3(0, 0, 1), X = new THREE.Vector3(1, 0, 0);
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

// 畫在 canvas 上的貼圖 (印字、按鍵圖示、顯示窗、蓋子上的歌詞)
function canvasTex(w, h) {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  return { c, g: c.getContext('2d'), t };
}
async function build(wrap) {
  const canvas = document.createElement('canvas');
  canvas.id = 'deck-canvas';
  wrap.appendChild(canvas);
  const tip = document.createElement('div');
  tip.id = 'deck-tip';
  wrap.appendChild(tip);
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, stencil: true, powerPreference: 'low-power' });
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

  // ── 防塵蓋 (Blender 做的煙燻壓克力，後緣鉸鏈，打開 78 度)：歌詞印在蓋子內側 ──
  const acrylic = new THREE.MeshPhysicalMaterial({ color: 0x15151a, transparent: true, opacity: 0.32, roughness: 0.07, metalness: 0,
    clearcoat: 1, clearcoatRoughness: 0.06, envMapIntensity: 1.4, depthWrite: false, side: THREE.DoubleSide });
  const lidParts = [];
  nodes['Lid Hinge'].traverse(o => { if (o.isMesh) { o.material = acrylic; o.castShadow = false; o.renderOrder = 3; lidParts.push(o); } });
  const lidCv = canvasTex(2048, Math.round(2048 * 0.344 / 0.444));
  const lyric = new THREE.Mesh(new THREE.PlaneGeometry(0.444, 0.344),
    new THREE.MeshBasicMaterial({ map: lidCv.t, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false, side: THREE.DoubleSide }));
  lyric.rotation.x = Math.PI / 2;     // 面向蓋子內側 (打開後朝前)，字的上方 = 蓋子前緣 = 打開後的上方
  lyric.renderOrder = 4;
  nodes['Lid Lyric Anchor'].add(lyric);
  model.updateMatrixWorld(true);
  scene.attach(lyric);     // 歌詞固定在蓋子打開時的位置：蓋子關上，歌詞就浮在唱盤上方空出來的地方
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
  const knobCtrl = addCtrl({ objs: [knob], dir: IN, depth: 0, tip: '音量：上下拖曳或滾滾輪 (只調播放器自己)', label: '音量', knob: true });
  addCtrl({ objs: [nodes['Start Button']], dir: DOWN, depth: 0.0018, tip: '播放 / 暫停 (空白鍵)', label: '播放 / 暫停', act: () => host()?.toggle() });
  addCtrl({ objs: [nodes['Btn 33']], dir: DOWN, depth: 0.0018, tip: '上一首 (Ctrl + ←)', label: '上一首', act: () => host()?.skip(-1) });
  addCtrl({ objs: [nodes['Btn 45']], dir: DOWN, depth: 0.0018, tip: '下一首 (Ctrl + →)', label: '下一首', act: () => host()?.skip(1) });
  const lidOpen = localStorage.getItem('deckLid') !== 'closed';
  const lidCtrl = addCtrl({ objs: [hinge], dir: IN, depth: 0, lid: true, act: () => toggleLid(S) });

  // ── 照片模式：不會動的部分是 Blender Cycles 先拍好的照片 (17 個角度 × 蓋子打開 / 關上 / 拿掉)，
  //    會動的零件全部即時畫在照片上：唱臂、唱片、音量旋鈕、按鍵、升降桿、電源燈、蓋子 (開關途中)、歌詞、顯示窗、音量燈。
  //    其他零件照樣放在場景裡，但只寫深度 (不畫顏色)：會動的東西被前面的零件擋住時，看起來才對。
  let photo = null;
  const tints = [];
  if (MODE !== 'live') {
    const meta = await fetch('/deck/photo_open_meta.json').then(r => r.ok ? r.json() : null).catch(() => null);
    if (meta) {
      const moving = new Set(), add = o => o && o.traverse(n => moving.add(n));
      const under = [swing, record, nodes['Start Button'], nodes['Btn 33'], nodes['Btn 45'], nodes['LED'], nodes['Cue Lever'], nodes['Cue Knob']];
      [...under, nodes['Vol Knob'], lyric, dispMesh, ringMesh, ...['Lyrics', 'Stage', 'Queue', 'Devices', 'Settings'].map(n => nodes['Key ' + n])].forEach(add);
      const depthOnly = new THREE.MeshBasicMaterial({ colorWrite: false });
      scene.traverse(o => {
        if (!o.isMesh || moving.has(o) || o === ground || lidParts.includes(o)) return;
        if (o.parent === nodes['Display Glass'] || o === nodes['Display Glass']) { o.visible = false; return; }
        o.material = depthOnly; o.castShadow = false; o.receiveShadow = false;
      });
      // 蓋子關著時，蓋子底下的零件要透過煙燻壓克力看：這些零件在 stencil 記一筆，再用蓋子的形狀把那些地方壓暗
      const marked = new Set();
      for (const o of under) o?.traverse(n => { if (n.isMesh) marked.add(n.material); });
      for (const m of marked) Object.assign(m, { stencilWrite: true, stencilRef: 1, stencilFunc: THREE.AlwaysStencilFunc, stencilZPass: THREE.ReplaceStencilOp });
      // 顏色和濃度是從 Cycles 照片量出來的：蓋子底下的東西大約剩 6 成亮，再罩一層淡淡的橄欖色霧
      const tintMat = new THREE.MeshBasicMaterial({ color: 0x38362a, transparent: true, opacity: 0.4, depthWrite: false, toneMapped: false, side: THREE.DoubleSide,
        stencilWrite: true, stencilRef: 1, stencilFunc: THREE.EqualStencilFunc, stencilZPass: THREE.ZeroStencilOp });
      for (const o of lidParts) {   // 跟蓋子同一個位置的「影子分身」(蓋子本身藏起來時它還在)
        const t = new THREE.Mesh(o.geometry, tintMat);
        t.position.copy(o.position); t.quaternion.copy(o.quaternion); t.scale.copy(o.scale);
        t.renderOrder = 5; t.visible = false; o.parent.add(t); tints.push(t);
      }
      dispMesh.material.blending = THREE.AdditiveBlending; dispMesh.material.transparent = true;
      ringMesh.material.blending = THREE.AdditiveBlending;
      ground.visible = false;
      // 光線方向跟照片的主燈一致 (Blender 的 TT Key Light 在左前方)
      sun.position.set(-0.7, 0.55, 0.45).multiplyScalar(2);
      rim.intensity = 0.6;
      const layer = [0, 1].map(z => { const im = document.createElement('img'); im.className = 'deck-photo'; im.alt = ''; im.style.zIndex = 2 - z; im.style.opacity = 1 - z; wrap.insertBefore(im, canvas); return im; });
      const c = (meta.frames.length - 1) / 2;
      photo = { meta, layer, center: c, wi: c, ti: c, acc: 0, cur: null, ready: null, loading: null };
    }
  }

  if (photo) {
    const i = Math.round(photo.center), set = lidOpen ? 'open' : 'closed', im = photo.layer[0];
    im.src = `/deck/photo_${set}_${String(i).padStart(2, '0')}.webp`;
    await im.decode().catch(() => {});
    photo.cur = { set, i, key: set + i };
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

  // 鏡頭繞著整台 (含打開的蓋子) 的中心轉
  const target = photo ? new THREE.Vector3(...photo.meta.target) : new THREE.Vector3(pc.x, pb.max.y + 0.134, pc.z - 0.03);

  return { wrap, canvas, tip, renderer, scene, camera, spin, pivot, swing, pivotQ0, swingQ0, label, box, hemi, rim, diamond,
           record, recWorld0, recMats, recO: 1, recC, recTop, table, pivotW, armY, mats, photo,
           lidCv, dispCv, ringCv, knob, knobCtrl, ctrls, target, hinge, hingeQ0, lidParts, tints, lidCtrl,
           lid: { open: lidOpen, k: lidOpen ? 1 : 0 }, cue,
           ang: 0, vel: 0, armA: PARK, lift: 1, t: performance.now(), raf: 0, active: true, playing: false,
           drag: null, press: null, orbit: null, knobDrag: null, swap: null, songKey: '', accent: '', accentColor: null,
           lyr: { key: '', lines: [], synced: false, idx: -1, pos: 0, title: '', artist: '', dirty: true },
           dispKey: '', vol: null, view: { ...VIEW0, taz: VIEW0.az, tel: VIEW0.el, tzoom: 1 }, artKey: '' };
}
// 預設從正前方稍微往下看 (跟照片同一個角度)
const VIEW0 = { az: 0, el: THREE.MathUtils.degToRad(17), zoom: 1 };
// 哪一種畫法：live = 全部即時 (可 360 度轉)；photo = 正面照片 + 即時疊上會動的；look = 多角度照片，滑鼠左右移動就跟著轉
const MODE = new URLSearchParams(location.search).get('deck') || window.deckMode || 'look';
const LOOK_RANGE = THREE.MathUtils.degToRad(20);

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
    // 先畫到 canvas 再上傳：直接拿 <img> 上傳有時會失敗 (WebGL INVALID_OPERATION)，標籤變成一片黑
    const cv = document.createElement('canvas'); cv.width = cv.height = 512;
    cv.getContext('2d').drawImage(img, 0, 0, 512, 512);
    const tex = new THREE.CanvasTexture(cv);
    tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 4;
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
function recordOffset(k, closed) {
  // k = 0 在盤上，1 = 拿走了 (蓋子關著：原地淡出淡入)
  if (closed) return new THREE.Vector3();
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
  const off = recordOffset(recK, s.lid.k < 1);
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

  // 蓋子：照片模式要先換成「沒有蓋子」的照片，即時畫的蓋子才開始轉
  const ld = s.lid, lt = ld.open ? 1 : 0, P = s.photo;
  if (ld.k !== lt && (!P || P.cur?.set === 'none')) ld.k = calm ? lt : lt > ld.k ? Math.min(1, ld.k + dt / 0.95) : Math.max(0, ld.k - dt / 0.95);
  const e = ld.k * ld.k * (3 - 2 * ld.k);
  s.hinge.quaternion.copy(s.hingeQ0).multiply(new THREE.Quaternion().setFromAxisAngle(X, LID_OPEN * (1 - e)));
  // 升降桿：唱臂抬起時扳上來
  if (s.cue) s.cue.o.quaternion.copy(s.cue.q0).multiply(new THREE.Quaternion().setFromAxisAngle(s.cue.ax, s.cue.ang * smooth(s.lift)));
  if (P) {
    // 左右看：一張一張翻過去 (像翻頁動畫)，鏡頭永遠跟著「畫面上那張照片」的角度，即時畫的零件才不會錯位
    P.acc += dt;
    if (P.wi !== P.ti && P.acc >= 0.034) { P.acc = 0; P.wi += Math.sign(P.ti - P.wi); }
    const set = ld.k !== lt ? 'none' : ld.open ? 'open' : 'closed', key = set + P.wi;
    if (P.ready) {
      const [a, b] = P.layer;
      b.style.zIndex = 2; b.style.opacity = 1; a.style.zIndex = 1; a.style.opacity = 0;
      P.layer = [b, a]; P.cur = P.ready; P.ready = null; P.loading = null;
    }
    if (!P.loading && P.cur?.key !== key) loadPhoto(s, set, P.wi);
    const live = P.cur?.set === 'none';
    for (const o of s.lidParts) o.visible = live;
    for (const t of s.tints) t.visible = P.cur?.set === 'closed';
  }

  // 鏡頭
  const v = s.view;
  v.az = approach(v.az, v.taz, 0.12); v.el = approach(v.el, v.tel, 0.12); v.zoom = approach(v.zoom, v.tzoom, 0.15);
  placeCamera(s);
  s.renderer.render(s.scene, s.camera);

  const moving = s.vel !== 0 || s.armA !== tgtA || s.lift !== liftT || s.swap || s.drag || s.orbit || keysMoving
    || L.pos !== tgtPos || Math.abs(led.emissiveIntensity - ledT) > 0.01 || ld.k !== lt
    || (P && (P.wi !== P.ti || P.loading || P.ready || P.cur?.key !== (ld.k !== lt ? 'none' : ld.open ? 'open' : 'closed') + P.wi))
    || Math.abs(v.az - v.taz) > 1e-4 || Math.abs(v.el - v.tel) > 1e-4 || Math.abs(v.zoom - v.tzoom) > 1e-4;
  if (moving) s.raf = requestAnimationFrame(frame);
}

function placeCamera(s) {
  const v = s.view, cam = s.camera, t = s.target;
  let dist;
  if (s.photo) {   // 照片模式：跟 Blender 拍那張照片的鏡頭一模一樣
    const m = s.photo.meta; dist = m.dist; v.el = v.tel = m.el;
    v.az = m.frames[s.photo.cur ? s.photo.cur.i : Math.round(s.photo.center)].az;
  }
  else {
    // 整台 (含打開的蓋子) 大約是半徑 0.3 m 的球：依視窗比例算出剛好放得下的距離
    const vf = THREE.MathUtils.degToRad(cam.fov) / 2, hf = Math.atan(Math.tan(vf) * cam.aspect);
    dist = 0.3 / Math.sin(Math.min(vf, hf)) * v.zoom;
  }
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
  if (s.photo) {
    // 照片等比例放進視窗 (不裁切)，鏡頭的畫面範圍對齊照片：即時畫的零件才會剛好疊在照片上
    const m = s.photo.meta, k = Math.min(w / m.w, h / m.h), dw = m.w * k, dh = m.h * k, ox = (w - dw) / 2, oy = (h - dh) / 2;
    s.camera.fov = m.vfov; s.camera.aspect = m.w / m.h;
    s.camera.setViewOffset(dw, dh, -ox, -oy, w, h);
    for (const im of s.photo.layer) Object.assign(im.style, { left: `${ox}px`, top: `${oy}px`, width: `${dw}px`, height: `${dh}px` });
  } else s.camera.aspect = w / h;
  s.camera.updateProjectionMatrix();
  kick();
}

// 照片模式：把要的那張先載入、解碼好，下一個畫面再跟即時畫的零件同時換上 (不會閃、不會錯位)
function loadPhoto(s, set, i) {
  const P = s.photo, key = set + i, im = P.layer[1];
  P.loading = key;
  im.src = `/deck/photo_${set}_${String(i).padStart(2, '0')}.webp`;
  im.decode().catch(() => {}).then(() => { if (P.loading === key && S === s) { P.ready = { set, i, key }; kick(); } });
}
function toggleLid(s) {
  s.lid.open = !s.lid.open;
  localStorage.setItem('deckLid', s.lid.open ? 'open' : 'closed');
  kick();
}

// 照片模式：依目前的左右角度挑最近的兩張照片疊著淡入淡出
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
      setVolume(s, s.knobDrag.v + (s.knobDrag.y - e.clientY) / 180);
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
      const P = s.photo, F = P.meta.frames, st = F[1].az - F[0].az;
      P.ti = Math.round(P.center + Math.max(-1, Math.min(1, e.clientX / innerWidth * 2 - 1)) * LOOK_RANGE / st);
      P.ti = Math.max(0, Math.min(F.length - 1, P.ti)); kick();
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
    c.style.cursor = ctl?.knob ? 'ns-resize' : ctl ? 'pointer' : arm ? 'grab' : rec ? 'pointer' : '';
    const t = ctl?.lid ? (s.lid.open ? '點一下關上蓋子' : '點一下打開蓋子') : ctl ? ctl.tip : arm ? '拖曳唱臂：跳到歌曲的其他位置 (拖回架上 = 暫停)' : rec ? (s.playing ? '點一下暫停' : '點一下播放') : '';
    showTip(s, e, ctl?.lid ? '' : ctl ? ctl.label : '');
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
    if (!s.drag && !s.knobDrag) showTip(s, null, '');
    if (s.photo) { s.photo.ti = Math.round(s.photo.center); kick(); }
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
