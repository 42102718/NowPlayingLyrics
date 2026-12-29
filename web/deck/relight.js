// 換光：早上 / 白天 / 傍晚 / 晚上，檯燈可以跟著封面的顏色
//   每張照片只多存一小張「在那種光下的樣子」(Blender 光追)。在背景執行緒把原本的高解析照片乘上「小圖換光後 ÷ 小圖換光前」：
//   細節 (木紋、字、刮痕) 來自原本的大圖，影子、反光、顏色來自小圖。算好的新照片直接交給原本的流程，畫面那邊完全不用多做事。
//   乘的時候用光的強度算 (螢幕顏色 → 光 → 螢幕顏色，表在 relight.json，跟 Blender 的色調曲線同一條)，所以兩種光可以直接相加、漸變。
const WARM = [1.45, 0.88, 0.44], LAMP_DAY = [1, 0.72, 0.45];   // 晚上檯燈的暖黃；原本照片裡檯燈的顏色
export const MODES = ['auto', 'morning', 'day', 'dusk', 'night'];
export const DAY = { key: 'day', base: 1, mix: [], dom: 'day', w: { day: 1 }, lamp: WARM };
export const mood = { meta: null, spec: DAY, v: 0 };

// 幾點是哪種光 (小時)：中間慢慢換，分 6 小步 (每一步都是重新合成的照片，再淡過去)
const CLOCK = [[0, 'night'], [5, 'night'], [6.5, 'morning'], [9.5, 'morning'], [11, 'day'], [15, 'day'], [16.75, 'dusk'], [17.75, 'dusk'], [19, 'night'], [24, 'night']];
export function weightsAt(h) {
  let i = 0; while (i < CLOCK.length - 2 && h >= CLOCK[i + 1][0]) i++;
  const [h0, a] = CLOCK[i], [h1, b] = CLOCK[i + 1]; if (a === b) return { [a]: 1 };
  const t = Math.round((h - h0) / (h1 - h0) * 6) / 6; return t <= 0 ? { [a]: 1 } : t >= 1 ? { [b]: 1 } : { [a]: 1 - t, [b]: t };
}
// lampCol：封面色 (null = 暖黃)；tint：off = 不跟封面、night = 只有晚上、always = 整天
export function makeSpec(mode, tint, lampCol, h) {
  if (!mood.meta) return DAY;
  const w = mode === 'auto' ? weightsAt(h) : { [mode]: 1 }, col = tint !== 'off' && lampCol || null, all = tint === 'always' && col;
  const m = {}, add = (k, c, s) => { const o = m[k] ||= [0, 0, 0]; for (let i = 0; i < 3; i++) o[i] += c[i] * s; };
  if (w.morning) add('morning', [1, 1, 1], w.morning);
  if (w.dusk) add('dusk', [1, 1, 1], w.dusk);
  if (w.night) { add('nightr', [1, 1, 1], w.night); add('lamp', col || WARM, w.night); }
  if (all) { const d = w.day || 0, o = (w.morning || 0) + (w.dusk || 0); if (d) { add('lamp', col, 0.9 * d); add('lamp', LAMP_DAY, -d); } if (o) add('lamp', col, 0.45 * o); }
  const mix = Object.entries(m).map(([k, c]) => [k, c.map(x => +x.toFixed(3))]), base = +(w.day || 0).toFixed(3);
  if (!mix.length) return DAY;
  return { key: JSON.stringify([base, mix]), base, mix, w, dom: Object.entries(w).sort((a, b) => b[1] - a[1])[0][0], lamp: col || WARM };
}
// 封面 → 檯燈的顏色：找最鮮豔的那群顏色的色相，配成一盞染色的燈 (亮度跟暖黃那盞差不多)；黑白封面 = 用暖黃
export function lampFromCover(img) {
  const N = 32, cv = document.createElement('canvas'); cv.width = cv.height = N; const g = cv.getContext('2d', { willReadFrequently: true });
  let d; try { g.drawImage(img, 0, 0, N, N); d = g.getImageData(0, 0, N, N).data; } catch { return null; }
  const B = Array.from({ length: 24 }, () => 0); let tot = 0;
  for (let i = 0; i < d.length; i += 4) {
    const r = d[i] / 255, gg = d[i + 1] / 255, b = d[i + 2] / 255, mx = Math.max(r, gg, b), c = mx - Math.min(r, gg, b); if (c < 0.12) continue;
    const h = (mx === r ? (gg - b) / c + 6 : mx === gg ? (b - r) / c + 2 : (r - gg) / c + 4) % 6 * 4, k = c * c * mx; tot += k;
    B[Math.floor(h) % 24] += k * (1 - h % 1); B[(Math.floor(h) + 1) % 24] += k * (h % 1);
  }
  if (tot / (N * N) < 0.006) return null;
  let hi = 0; B.forEach((x, i) => { const s = j => B[(j + 24) % 24]; if (s(i) + (s(i - 1) + s(i + 1)) / 2 > s(hi) + (s(hi - 1) + s(hi + 1)) / 2) hi = i; });
  const h = hi / 4, hue = [Math.abs(h - 3) - 1, 2 - Math.abs(h - 2), 2 - Math.abs(h - 4)].map(x => Math.max(0, Math.min(1, x)));
  const c = hue.map(x => 0.3 + x * x * 1.1), l = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2], k = Math.min(0.85 / l, 1.7 / Math.max(...c));
  return c.map(x => +(x * k).toFixed(2));
}

// 這個檔案在這種光下要怎麼拿：{ url } 直接換檔案、{ url, R } 要合成
export function route(url, spec) {
  if (!spec.mix.length || !mood.meta) return { url };
  const n = url.slice(url.lastIndexOf('/') + 1), dir = url.slice(0, url.length - n.length);
  if (/^(room|noarm|norec|arm)_(none|open|closed)_\d+\./.test(n)) return { url, R: { base: spec.base, mix: spec.mix.map(([k, c]) => [new URL(`${dir}${k}_${n}`, location.href).href, c]), lut: new URL(dir + 'relight.json', location.href).href } };
  if (/^(armfx|lidr|lidq)_/.test(n) && spec.dom !== 'day') return { url: `${dir}${spec.dom}_${n}` };   // 有正有負的差值不能用乘的：直接換成最接近的那種光拍的
  return { url };
}

// ── 背景執行緒裡跑的 (整段轉成字串送進去) ──
// 大圖 (600~900 萬像素) 一次傳進顯示卡要 60~100 毫秒，畫面會頓一下 → 切成一條一條 (約 100 萬像素)，中間讓畫面先走
export const WORKER_SRC = `let G = null, Q = Promise.resolve(); const nap = ms => new Promise(r => setTimeout(r, ms)), rows = (W, H) => { const h = Math.max(64, Math.ceil(1e6 / W)), o = []; for (let y = 0; y < H; y += h) o.push([y, Math.min(h, H - y)]); return o; };
const lock = f => { const p = Q.then(f); Q = p.catch(() => {}); return p; };   // 同一個畫布一次只合成一張
const cutRows = async b => { const o = []; for (const [y, h] of rows(b.width, b.height)) o.push([y, await createImageBitmap(b, 0, y, b.width, h)]); return o; };
const LUTS = new Map();
const get = async u => { const r = await fetch(u); if (!r.ok) throw new Error(u); return r; };
const lut = u => { if (!LUTS.has(u)) { const p = get(u).then(r => r.json()); LUTS.set(u, p); p.catch(() => LUTS.delete(u)); } return LUTS.get(u); };
function gl2(j) {
  if (G && !G.g.isContextLost()) return G;
  const c = new OffscreenCanvas(4, 4), g = c.getContext('webgl2', { alpha: false, antialias: false, depth: false, powerPreference: 'low-power' }); if (!g) throw new Error('webgl2');
  const b64 = s => Uint8Array.from(atob(s), x => x.charCodeAt(0)), F = b64(j.fwd), I = new Uint16Array(b64(j.inv).buffer), N = j.n, n3 = N * N * N, A = new Uint8Array(n3 * 4), B = new Float32Array(n3 * 4);
  for (let i = 0; i < n3; i++) for (let k = 0; k < 3; k++) { A[i * 4 + k] = F[i * 3 + k]; B[i * 4 + k] = I[i * 3 + k] / 65535; }
  const sh = (t, s) => { const o = g.createShader(t); g.shaderSource(o, s); g.compileShader(o); if (!g.getShaderParameter(o, g.COMPILE_STATUS)) throw new Error(g.getShaderInfoLog(o)); return o; };
  const p = g.createProgram(); g.attachShader(p, sh(g.VERTEX_SHADER, '#version 300 es\\nout vec2 u; void main(){ vec2 q = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2)); u = q; gl_Position = vec4(q * 2.0 - 1.0, 0.0, 1.0); }'));
  g.attachShader(p, sh(g.FRAGMENT_SHADER, \`#version 300 es
precision highp float; precision highp sampler3D; uniform sampler3D F, I; uniform sampler2D b, lo, m0, m1, m2, m3; uniform vec3 c[4]; uniform float w; uniform int n; in vec2 u; out vec4 o;
const float S = 32.0 / 33.0, H = 0.5 / 33.0, SP = 25.0;
// 小圖只有 8 位元、放大 2.7 倍：雙線性放大會有一格一格的網紋 → 用平滑的 B-spline
vec3 bs(sampler2D t, vec2 u){ vec2 z = vec2(textureSize(t, 0)), x = u * z - 0.5, f = fract(x); x -= f; vec2 f2 = f * f, f3 = f2 * f, w0 = (1.0 - f) * (1.0 - f) * (1.0 - f) / 6.0, w1 = (4.0 - 6.0 * f2 + 3.0 * f3) / 6.0, w3 = f3 / 6.0, w2 = 1.0 - w0 - w1 - w3, g0 = w0 + w1, g1 = w2 + w3, p = (x + w1 / g0 - 0.5) / z, q = (x + w3 / g1 + 1.5) / z;
  return g0.y * (g0.x * texture(t, p).rgb + g1.x * texture(t, vec2(q.x, p.y)).rgb) + g1.y * (g0.x * texture(t, vec2(p.x, q.y)).rgb + g1.x * texture(t, q).rgb); }
vec3 inv(vec3 x){ return texture(I, x * S + H).rgb; }
vec3 d(sampler2D t, vec3 l){ return exp2(clamp((inv(bs(t, u)) - l) * SP, -9.0, 9.0)); }
void main(){ vec3 l = inv(bs(lo, u)), r = vec3(w); r += c[0] * d(m0, l); if (n > 1) r += c[1] * d(m1, l); if (n > 2) r += c[2] * d(m2, l); if (n > 3) r += c[3] * d(m3, l);
  vec3 y = inv(texture(b, u).rgb) + log2(max(r, vec3(0.002))) / SP, z = texture(F, clamp(y, 0.0, 1.0) * S + H).rgb;
  float k = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715)))) - 0.5; o = vec4(z + k / 255.0, 1.0); }\`));
  g.linkProgram(p); if (!g.getProgramParameter(p, g.LINK_STATUS)) throw new Error(g.getProgramInfoLog(p)); g.useProgram(p);
  const U = x => g.getUniformLocation(p, x), T = [];
  const t3 = (i, f, ty, a) => { g.activeTexture(g.TEXTURE0 + i); g.bindTexture(g.TEXTURE_3D, g.createTexture()); g.texImage3D(g.TEXTURE_3D, 0, f, N, N, N, 0, g.RGBA, ty, a);
    for (const [q, v] of [[g.TEXTURE_MIN_FILTER, g.LINEAR], [g.TEXTURE_MAG_FILTER, g.LINEAR], [g.TEXTURE_WRAP_S, g.CLAMP_TO_EDGE], [g.TEXTURE_WRAP_T, g.CLAMP_TO_EDGE], [g.TEXTURE_WRAP_R, g.CLAMP_TO_EDGE]]) g.texParameteri(g.TEXTURE_3D, q, v); };
  t3(0, g.RGBA8, g.UNSIGNED_BYTE, A); t3(1, g.RGBA16F, g.FLOAT, B);
  ['F', 'I', 'b', 'lo', 'm0', 'm1', 'm2', 'm3'].forEach((x, i) => g.uniform1i(U(x), i));
  return G = { c, g, U, T, p, sh };
}
// 顯示卡壓縮格式 (BC7，模式 6)：照片在顯示卡裡佔 1/4 的記憶體，看起來一樣 → 左右轉的時候每個角度都能用原尺寸，不會一轉就糊
// 每 4×4 像素一格：找這 16 個顏色的主軸 → 兩個端點 (8 位元) + 每點 16 階；再用最小平方修一次端點
async function bcProg() {   // 編好之前不問結果：一問，整個瀏覽器的畫面都要停下來等
  if (G.b) return G.b; const { g } = G, p = g.createProgram(), sh = (t, s) => { const o = g.createShader(t); g.shaderSource(o, s); g.compileShader(o); return o; };
  g.attachShader(p, sh(g.VERTEX_SHADER, '#version 300 es\\nvoid main(){ gl_Position = vec4(vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2)) * 2.0 - 1.0, 0.0, 1.0); }'));
  g.attachShader(p, sh(g.FRAGMENT_SHADER, \`#version 300 es
precision highp float; precision highp int; precision highp sampler3D; uniform sampler3D F, I; uniform highp sampler2D b, lo, m0, m1, m2, m3; uniform vec3 c[4]; uniform float w; uniform int n; out uvec4 o;
const float S = 32.0 / 33.0, H = 0.5 / 33.0, SP = 25.0;
// 小圖只有 8 位元、放大 2.7 倍：雙線性放大會有一格一格的網紋 → 用平滑的 B-spline
vec3 bs(sampler2D t, vec2 u){ vec2 z = vec2(textureSize(t, 0)), x = u * z - 0.5, f = fract(x); x -= f; vec2 f2 = f * f, f3 = f2 * f, w0 = (1.0 - f) * (1.0 - f) * (1.0 - f) / 6.0, w1 = (4.0 - 6.0 * f2 + 3.0 * f3) / 6.0, w3 = f3 / 6.0, w2 = 1.0 - w0 - w1 - w3, g0 = w0 + w1, g1 = w2 + w3, p = (x + w1 / g0 - 0.5) / z, q = (x + w3 / g1 + 1.5) / z;
  return g0.y * (g0.x * texture(t, p).rgb + g1.x * texture(t, vec2(q.x, p.y)).rgb) + g1.y * (g0.x * texture(t, vec2(p.x, q.y)).rgb + g1.x * texture(t, q).rgb); }
vec3 inv(vec3 x){ return texture(I, x * S + H).rgb; }
vec3 d(sampler2D t, vec2 u, vec3 l){ return exp2(clamp((inv(bs(t, u)) - l) * SP, -9.0, 9.0)); }
vec3 px(ivec2 q, ivec2 sz){ q.y = sz.y - 1 - q.y; vec3 s = texelFetch(b, q, 0).rgb; if (n == 0) return s * 255.0; vec2 u = (vec2(q) + 0.5) / vec2(sz);
  vec3 l = inv(bs(lo, u)), r = vec3(w); r += c[0] * d(m0, u, l); if (n > 1) r += c[1] * d(m1, u, l); if (n > 2) r += c[2] * d(m2, u, l); if (n > 3) r += c[3] * d(m3, u, l);
  vec3 y = inv(s) + log2(max(r, vec3(0.002))) / SP; return texture(F, clamp(y, 0.0, 1.0) * S + H).rgb * 255.0; }
uvec4 qz(vec3 e){ e = clamp(e, 0.0, 255.0); vec3 a = clamp(floor(e / 2.0 + 0.5), 0.0, 127.0), k = clamp(floor((e - 1.0) / 2.0 + 0.5), 0.0, 127.0), x = a * 2.0 - e, y = k * 2.0 + 1.0 - e; return dot(x, x) <= dot(y, y) ? uvec4(uvec3(a), 0u) : uvec4(uvec3(k), 1u); }
vec3 uq(uvec4 e){ return vec3(e.rgb * 2u + e.a); }
void main(){
  ivec2 q = ivec2(gl_FragCoord.xy) * 4, sz = textureSize(b, 0); vec3 C[16], m = vec3(0.0);
  for (int i = 0; i < 16; i++) { C[i] = px(q + ivec2(i & 3, i >> 2), sz); m += C[i]; } m /= 16.0;
  vec3 xx = vec3(0.0), xy = vec3(0.0); for (int i = 0; i < 16; i++) { vec3 v = C[i] - m; xx += v * v; xy += v * v.yzx; }
  mat3 M = mat3(xx.x, xy.x, xy.z, xy.x, xx.y, xy.y, xy.z, xy.y, xx.z); vec3 a = xx.x > xx.y && xx.x > xx.z ? M[0] : xx.y > xx.z ? M[1] : M[2];
  for (int i = 0; i < 6; i++) { float k = max(abs(a.x), max(abs(a.y), abs(a.z))); if (k < 1e-6) break; a = M * (a / k); }
  float L = length(a); a = L < 1e-6 ? vec3(0.57735) : a / L; float t0 = 1e9, t1 = -1e9; for (int i = 0; i < 16; i++) { float t = dot(C[i] - m, a); t0 = min(t0, t); t1 = max(t1, t); }
  vec3 e0 = m + a * t0, e1 = m + a * t1;
  { vec3 v = e1 - e0; float vv = max(dot(v, v), 1e-6), A = 0.0, B = 0.0, D = 0.0; vec3 P = vec3(0.0), Q = vec3(0.0);
    for (int i = 0; i < 16; i++) { float s = floor(clamp(dot(C[i] - e0, v) / vv, 0.0, 1.0) * 15.0 + 0.5) / 15.0, r = 1.0 - s; A += r * r; B += r * s; D += s * s; P += r * C[i]; Q += s * C[i]; }
    float z = A * D - B * B; if (z > 1e-3) { e0 = (P * D - Q * B) / z; e1 = (Q * A - P * B) / z; } }
  uvec4 E0 = qz(e0), E1 = qz(e1); vec3 f0 = uq(E0), v = uq(E1) - f0; float vv = max(dot(v, v), 1e-6); uint X[16];
  for (int i = 0; i < 16; i++) X[i] = uint(clamp(dot(C[i] - f0, v) / vv, 0.0, 1.0) * 15.0 + 0.5);
  if (X[0] > 7u) { uvec4 s = E0; E0 = E1; E1 = s; for (int i = 0; i < 16; i++) X[i] = 15u - X[i]; }   // 第一點的最高位元規定是 0
  uint y = 0u, z = 0u; for (int i = 1; i < 8; i++) y |= X[i] << uint(4 * i); for (int i = 0; i < 8; i++) z |= X[i + 8] << uint(4 * i);
  o = uvec4(64u | E0.r << 7 | E1.r << 14 | E0.g << 21 | E1.g << 28, E1.g >> 4 | E0.b << 3 | E1.b << 10 | 127u << 17 | 127u << 24 | E0.a << 31, y | X[0] << 1 | E1.a, z); }\`));
  g.linkProgram(p); g.flush(); const kp = g.getExtension('KHR_parallel_shader_compile'); if (kp) for (let i = 0; i < 600 && !g.getProgramParameter(p, kp.COMPLETION_STATUS_KHR); i++) await nap(10);
  if (!g.getProgramParameter(p, g.LINK_STATUS)) throw new Error(g.getProgramInfoLog(p)); g.useProgram(p); const L = x => g.getUniformLocation(p, x);
  ['F', 'I', 'b', 'lo', 'm0', 'm1', 'm2', 'm3'].forEach((x, i) => g.uniform1i(L(x), i)); return G.b = { p, L, fb: g.createFramebuffer(), pbo: g.createBuffer() };
}
async function bc7(W, H, R, nm) {   // 一條一條算、非同步讀回來：中間讓畫面先走
  const { g } = G, B = await bcProg(), w = W >> 2, h = H >> 2, set = () => { g.useProgram(B.p); g.bindFramebuffer(g.FRAMEBUFFER, B.fb); };
  set(); g.uniform1i(B.L('n'), nm); g.uniform1f(B.L('w'), R.base); g.uniform3fv(B.L('c'), [0, 1, 2, 3].flatMap(i => R.mix[i]?.[1] || [0, 0, 0]));
  const rb = g.createRenderbuffer(); g.bindRenderbuffer(g.RENDERBUFFER, rb); g.renderbufferStorage(g.RENDERBUFFER, g.RGBA32UI, w, h); g.framebufferRenderbuffer(g.FRAMEBUFFER, g.COLOR_ATTACHMENT0, g.RENDERBUFFER, rb);
  g.viewport(0, 0, w, h); g.enable(g.SCISSOR_TEST); for (let y = 0; y < h; y += 136) { g.scissor(0, y, w, 136); g.drawArrays(g.TRIANGLES, 0, 3); g.flush(); if (y + 136 < h) await nap(4); } g.disable(g.SCISSOR_TEST);
  const n = w * h * 16, out = new Uint8Array(n); g.bindBuffer(g.PIXEL_PACK_BUFFER, B.pbo); g.bufferData(g.PIXEL_PACK_BUFFER, n, g.STREAM_READ); g.readPixels(0, 0, w, h, g.RGBA_INTEGER, g.UNSIGNED_INT, 0);
  const f = g.fenceSync(g.SYNC_GPU_COMMANDS_COMPLETE, 0); g.flush(); for (let i = 0; i < 400 && g.getSyncParameter(f, g.SYNC_STATUS) !== g.SIGNALED; i++) await nap(4); g.deleteSync(f);
  g.getBufferSubData(g.PIXEL_PACK_BUFFER, 0, out); g.bindBuffer(g.PIXEL_PACK_BUFFER, null); g.bindFramebuffer(g.FRAMEBUFFER, null); g.deleteRenderbuffer(rb); g.useProgram(G.p);
  if (g.isContextLost() || g.getError()) throw new Error('bc7'); return { bc: out, W, H };
}
async function relight(url, opt, R) {
  const [bb, j, ...ms] = await Promise.all([get(url).then(r => r.blob()), lut(R.lut), ...R.mix.map(m => get(m[0]).then(r => r.blob()).then(b => createImageBitmap(b)))]);
  const o = { ...opt }; delete o.imageOrientation; const nm = ms.length;
  const [b, lo] = await Promise.all([createImageBitmap(bb, o), nm ? createImageBitmap(bb, { resizeWidth: ms[0].width, resizeHeight: ms[0].height, resizeQuality: 'high' }) : createImageBitmap(new ImageData(1, 1))]);
  return lock(async () => {
  const { c, g, U, T } = gl2(j), W = b.width, H = b.height, big = (opt.strip || opt.bc) && W * H > 1.5e6, size = (w, h) => { if (c.width !== w || c.height !== h) { c.width = w; c.height = h; } };
  [b, lo, ...ms].forEach((x, i) => { g.activeTexture(g.TEXTURE2 + i); T[i] ||= g.createTexture(); g.bindTexture(g.TEXTURE_2D, T[i]); if (i || !big) g.texImage2D(g.TEXTURE_2D, 0, g.RGBA8, g.RGBA, g.UNSIGNED_BYTE, x); else g.texImage2D(g.TEXTURE_2D, 0, g.RGBA8, W, H, 0, g.RGBA, g.UNSIGNED_BYTE, null);
    for (const [q, v] of [[g.TEXTURE_MIN_FILTER, g.LINEAR], [g.TEXTURE_MAG_FILTER, g.LINEAR], [g.TEXTURE_WRAP_S, g.CLAMP_TO_EDGE], [g.TEXTURE_WRAP_T, g.CLAMP_TO_EDGE]]) g.texParameteri(g.TEXTURE_2D, q, v); if (i || !big) x.close(); });
  if (big) { for (const [y, h] of rows(W, H)) { const s = await createImageBitmap(b, 0, y, W, h); g.activeTexture(g.TEXTURE2); g.texSubImage2D(g.TEXTURE_2D, 0, 0, y, W, h, g.RGBA, g.UNSIGNED_BYTE, s); s.close(); g.flush(); await nap(6); } b.close(); }
  for (let i = 2 + ms.length; i < T.length; i++) if (T[i]) { g.deleteTexture(T[i]); T[i] = null; }
  if (opt.bc) return bc7(W, H, R, nm);
  g.uniform1i(U('n'), nm); g.uniform1f(U('w'), R.base); g.uniform3fv(U('c'), [0, 1, 2, 3].flatMap(i => R.mix[i]?.[1] || [0, 0, 0]));
  if (!big) { size(W, H); g.viewport(0, 0, W, H); g.drawArrays(g.TRIANGLES, 0, 3); return c.transferToImageBitmap(); }
  const o = []; for (const [y, h] of rows(W, H)) { size(W, h); g.viewport(0, y + h - H, W, H); g.drawArrays(g.TRIANGLES, 0, 3); o.push([y, c.transferToImageBitmap()]); await nap(6); }
  return { o, W, H };
  });
}
`;
