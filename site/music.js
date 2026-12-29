// 兩首輕快的小曲，瀏覽器當場演奏，沒有音檔。詞、曲、和弦、音色都是自己寫的。
// 每顆音先算成一小段波形存起來，播的時候只是放出來：不管同時幾顆音，都不太吃處理器。
export const DUR = 32, BEAT = .5;   // 64 拍、16 小節，一分鐘 120 拍
const hz = m => 440 * 2 ** ((m - 69) / 12), S = 2 / 3, TAU = Math.PI * 2;   // S = 搖擺的後半拍
// 一小節：[低音, 電鋼琴的音…]
const TUNES = [
  {feel: 'bossa', bars: [[38, 53, 57, 60, 64], [43, 53, 57, 59, 64], [36, 52, 55, 59, 62], [33, 55, 58, 61, 65], [38, 53, 57, 60, 64], [34, 56, 60, 62, 67], [40, 55, 59, 62, 64], [33, 55, 58, 61, 64]], end: [[36, 52, 55, 59, 62], [36, 52, 57, 62, 67]],
   lead: [[[0, .5, 69], [.5, .5, 72], [1.5, 1, 76], [2.5, .5, 74], [3.5, 1, 74], [5, .5, 71], [5.5, .5, 69], [6.5, 1.2, 71]], [[0, .5, 67], [.5, .5, 71], [1.5, 1, 74], [2.5, .5, 71], [3.5, 1, 73], [5, .5, 76], [5.5, .5, 73], [6.5, 1.2, 70]],
          [[0, .5, 69], [.5, .5, 72], [1.5, 1, 77], [2.5, .5, 76], [3.5, 1, 74], [5, .5, 72], [5.5, .5, 74], [6.5, 1.2, 79]], [[0, .5, 79], [.5, .5, 76], [1.5, 1, 74], [2.5, .5, 71], [3.5, 1, 73], [5, 1, 70], [6.5, 1.2, 69]]],
   fin: [[0, .5, 76], [.5, .5, 79], [1.5, 1, 76], [2.5, .5, 74], [3.5, 1, 71], [5, .5, 69], [5.5, 2, 67]]},
  {feel: 'swing', bars: [[41, 57, 60, 64, 67], [40, 56, 62, 67], [33, 55, 59, 60, 64], [43, 58, 62, 65, 69], [41, 57, 60, 64, 67], [34, 56, 62, 64, 72], [33, 55, 59, 60, 64], [40, 56, 59, 62, 65]], end: [[33, 55, 59, 60, 64], [33, 54, 59, 60, 64]],
   lead: [[[S, .3, 76], [1 + S, .3, 76], [2 + S, .8, 79], [4, .5, 80], [4 + S, .4, 79], [5 + S, .8, 76], [7, .6, 74]], [[S, .3, 72], [1 + S, .3, 72], [2 + S, .8, 76], [4, .5, 77], [4 + S, .4, 74], [5 + S, .8, 70], [7, .6, 69]],
          [[S, .3, 72], [1 + S, .3, 72], [2 + S, .8, 81], [4, .5, 80], [4 + S, .4, 76], [5 + S, .8, 74], [7, .6, 72]], [[S, .3, 76], [1 + S, .3, 74], [2 + S, .8, 72], [4, .5, 71], [4 + S, .4, 68], [5 + S, .8, 71], [7, .6, 74]]],
   fin: [[S, .3, 76], [1 + S, .3, 74], [2 + S, .8, 72], [4, .5, 71], [4 + S, .4, 72], [5 + S, 1.6, 69]]}];
const STAB = [[[0, .5, 1], [1 + S, .9, .8]], [[1 + S, .35, .8], [3, .35, .7]], [[0, .4, .9], [2 + S, .9, .85]], [[S, .35, .75], [1 + S, .35, .9], [3 + S, .3, .6]]];   // 搖擺：電鋼琴短短地點
const seeded = n => { const x = Math.sin(n * 127.1 + 11.7) * 43758.5; return x - Math.floor(x); };   // 每次播都一樣的「手感」
function score(k){   // 整首排成一串 [秒, 樂器, 音, 力度, 長度]
  const T = TUNES[k], ev = [], add = (bar, b, ...r) => ev.push([Math.max(0, (bar * 4 + b) * BEAT + (seeded(ev.length + k * 999) - .5) * .009), ...r]);
  for (let n = 0; n < 16; n++){ const end = n >= 14, B = end ? T.end[n - 14] : T.bars[n % 8], nx = n === 15 ? B : n >= 13 ? T.end[n - 13] : T.bars[(n + 1) % 8], r = B[0], up = n >= 8, stop = n === 15, fifth = r > 38 ? r - 5 : r + 7;
    if (T.feel === 'bossa'){
      if (stop){ add(n, 0, 'bass', r, 1, 3.4); B.slice(1).forEach((m, j) => add(n, j * .05, 'gtr', m, .95, 3.6)); add(n, 0, 'rim', 0, .8); add(n, 0, 'kick', 0, .8); }
      else { add(n, 0, 'bass', r, 1, 1.35); add(n, 1.5, 'bass', fifth, .7, .42); add(n, 2, 'bass', fifth, .9, 1.35); add(n, 3.5, 'bass', nx[0], .72, .42);
        for (const [b, l, v] of n % 2 ? [[.5, .4, .75], [1.5, .4, .9], [3, .8, .85]] : [[0, .4, .9], [1, .4, .8], [2.5, .9, .95]]) B.slice(1).forEach((m, j) => add(n, b + j * .012, 'gtr', m, v, l));
        for (const b of n % 2 ? [1, 2.5] : [0, 1.5, 3]) add(n, b, 'rim', 0, .85);
        for (let b = 0; b < 4; b += .5) add(n, b, 'shaker', 0, b % 1 ? .62 : b % 2 ? .95 : .75); if (up) for (const b of [.75, 1.75, 2.75, 3.75]) add(n, b, 'shaker', 0, .34);
        for (const [b, v] of [[0, .8], [1.5, .45], [2, .8], [3.5, .45]]) add(n, b, 'kick', 0, v); if (up) B.slice(2).forEach(m => add(n, 0, 'ep', m, .34, 3.4)); } }
    else if (stop){ add(n, 0, 'bass', r, 1, 3.4); B.slice(1).forEach((m, j) => add(n, j * .02, 'ep', m, .95, 3.4)); add(n, 0, 'ride', 0, .9); add(n, 0, 'kick', 0, .8); add(n, 1, 'snap', 0, .8); }
    else { const w = [r, B[1] - 12 > r + 9 ? B[1] - 24 : B[1] - 12, fifth, nx[0] + (nx[0] > r ? -1 : 1)]; w.forEach((m, b) => add(n, b, 'bass', m, b % 2 ? .85 : 1, .88)); if (n % 4 === 3) add(n, 2 + S, 'bass', w[2], .55, .3);   // 走路低音
      for (const [b, l, v] of STAB[(n * 3 + (up ? 1 : 0)) % 4]) B.slice(1).forEach((m, j) => add(n, b + j * .01, 'ep', m, v * (.85 + .1 * j), l));
      for (const [b, v] of [[0, .75], [1, 1], [1 + S, .55], [2, .75], [3, 1], [3 + S, .55]]) add(n, b, 'ride', 0, v); for (const b of [1, 3]){ add(n, b, 'hat', 0, .8); add(n, b, 'snap', 0, up ? 1 : .8); }
      add(n, 0, 'kick', 0, .8); add(n, 2, 'kick', 0, .6); if (up) add(n, n % 2 ? 3 + S : 1 + S, 'tap', 0, .55); if (n % 4 === 3) for (const b of [2 + S, 3, 3 + S]) add(n, b, 'tap', 0, .6 + b * .1); }
    if (n % 2 === 0) for (const [b, l, m] of end ? T.fin : T.lead[(n / 2) % 4]) add(n, b, 'vib', m, .92 - (b % 1 ? .08 : 0), l); }
  return ev.sort((a, b) => a[0] - b[0]); }
const SCORE = TUNES.map((_, k) => score(k));
const GAIN = {ep: .14, gtr: .27, bass: .2, vib: .22, ride: .16, hat: .14, tap: .24, kick: .19, shaker: .36, rim: .2, snap: .27}, PAN = {ep: -.16, gtr: -.24, vib: .14, ride: .34, hat: -.3, tap: .06, shaker: .3, rim: .1, snap: -.08};
const LEN = {ep: 3.2, gtr: 2.2, bass: 2.4, vib: 3, ride: 1.7, hat: .12, tap: .22, kick: .3, shaker: .13, rim: .09, snap: .16}, RATE = 24000, wide = new Set(['ride', 'hat', 'tap', 'shaker', 'rim', 'snap']);
function wave(kind, m, rate){   // 一顆音的波形
  const n = Math.floor(LEN[kind] * rate), d = new Float32Array(n), f = hz(m), w = TAU * f / rate; let lp = 0, hp = 0, z = 0;
  if (kind === 'ep'){ const dk = .8 + (f / 300) * .55; for (let i = 0; i < n; i++){ const t = i / rate, y = Math.sin(w * i + Math.sin(w * i) * (.95 * Math.exp(-t * 4.5) + .16)) * Math.exp(-t * dk), q = Math.sin(w * 1.0016 * i) * Math.exp(-t * dk * .8) * .35, tine = f * 7 < rate * .42 ? Math.sin(w * 7 * i) * Math.exp(-t * 26) * .05 : 0; d[i] = (y + q + y * y * .16 + tine) * Math.min(1, t / .004); } }   // 電鋼琴：音叉 + 一點拾音器的不對稱
  else if (kind === 'vib') for (let i = 0; i < n; i++){ const t = i / rate; d[i] = (Math.sin(w * i) * Math.exp(-t * 1.5) + Math.sin(w * 3.99 * i) * Math.exp(-t * 6) * .16 + (f * 9.9 < rate * .45 ? Math.sin(w * 9.9 * i) * Math.exp(-t * 22) * .05 : 0)) * (.84 + .16 * Math.cos(TAU * 4.6 * t)) * Math.min(1, t / .003); }   // 顫音琴
  else if (kind === 'bass'){ const L = rate / f - 1, N = Math.ceil(L) + 2, b = new Float32Array(N); let p = 0; for (let i = 0; i < N; i++){ lp += (Math.random() * 2 - 1 - lp) * .16; b[i] = lp * 2.2; } let o = 0;   // 撥弦：一條會慢慢變悶的弦
    for (let i = 0; i < n; i++){ const t = i / rate, r = (p - L + N * 2) % N, a = r | 0, x = b[a] + (b[(a + 1) % N] - b[a]) * (r - a); o = o + (x - o) * .5; b[p] = o * .9965; p = (p + 1) % N; z += (x - z) * .22; d[i] = (z * .8 + Math.sin(w * i) * Math.exp(-t * 1.9) * .62 + Math.sin(w * 2 * i) * Math.exp(-t * 4) * .12) * Math.min(1, t / .006); } }
  else if (kind === 'gtr'){ const L = rate / f - .5, N = Math.ceil(L) + 2, b = new Float32Array(N); let p = 0, o = 0; for (let i = 0; i < N; i++){ lp += (Math.random() * 2 - 1 - lp) * .34; b[i] = lp; } const q = Math.max(1, L * .18 | 0), c = b.slice(); for (let i = 0; i < N; i++) b[i] = (c[i] - c[(i + N - q) % N]) * .9;   // 尼龍吉他：同一條弦，彈的位置靠近琴橋
    for (let i = 0; i < n; i++){ const t = i / rate, r = (p - L + N * 2) % N, a = r | 0, x = b[a] + (b[(a + 1) % N] - b[a]) * (r - a); o += (x - o) * .667; b[p] = o * .9925; p = (p + 1) % N; z += (x - z) * .55; d[i] = (z * 1.1 + Math.sin(w * i) * Math.exp(-t * 4.5) * .16) * Math.min(1, t / .002); } }
  else if (kind === 'rim') for (let i = 0; i < n; i++){ const t = i / rate; d[i] = (Math.sin(TAU * 1720 * t) + Math.sin(TAU * 2610 * t) * .5) * Math.exp(-t * 95) * Math.min(1, t / .0006); }
  else if (kind === 'snap') for (let i = 0; i < n; i++){ const t = i / rate, r = Math.random() * 2 - 1; lp += (r - lp) * .3; hp += (lp - hp) * .17; d[i] = (lp - hp) * 1.7 * (Math.exp(-t * 52) + (t > .011 ? Math.exp(-(t - .011) * 60) * .7 : 0)) * Math.min(1, t / .001); }
  else if (kind === 'kick') for (let i = 0; i < n; i++){ const t = i / rate; d[i] = Math.sin(TAU * (52 * t + 2.2 * (1 - Math.exp(-t * 34)))) * Math.exp(-t * 15) * Math.min(1, t / .004); }
  else { const P = [3120, 4070, 5230, 6480, 7710, 9150].map(x => TAU * x / rate); for (let i = 0; i < n; i++){ const t = i / rate, r = Math.random() * 2 - 1; lp += (r - lp) * .62; hp += (lp - hp) * (kind === 'tap' ? .11 : kind === 'shaker' ? .42 : .5); const s = lp - hp;
      d[i] = kind === 'ride' ? P.reduce((a, x, j) => a + Math.sin(x * i + j), 0) * .1 * (Math.exp(-t * 16) + .16 * Math.exp(-t * 2.6)) + s * (.5 * Math.exp(-t * 30) + .24 * Math.exp(-t * 3)) : kind === 'shaker' ? s * Math.min(1, t / .022) ** 1.5 * Math.exp(-Math.max(0, t - .022) * 38) : s * Math.exp(-t * (kind === 'hat' ? 46 : 24)) * Math.min(1, t / .002); } }
  for (let i = 0, k = Math.min(n, rate * .03 | 0); i < k; i++) d[n - 1 - i] *= i / k; return d; }
export class Band {
  constructor(c){   // c：AudioContext (或離線的，測試用)
    this.c = c; this.memo = new Map(); this.bus = null; this.k = 0; this.next = 0; this.out = c.createGain(); this.out.gain.value = 0;
    const warm = c.createBiquadFilter(), low = c.createBiquadFilter(), comp = c.createDynamicsCompressor(); warm.type = 'highshelf'; warm.frequency.value = 4200; warm.gain.value = -2; low.type = 'highpass'; low.frequency.value = 32; comp.threshold.value = -16; comp.ratio.value = 2.4; comp.attack.value = .02; comp.release.value = .22;
    this.out.connect(warm).connect(low).connect(comp).connect(c.destination);
    const n = c.sampleRate * 1.6 | 0, ir = c.createBuffer(2, n, c.sampleRate); for (let ch = 0; ch < 2; ch++){ const d = ir.getChannelData(ch); let lp = 0; for (let i = 0; i < n; i++){ lp += (Math.random() * 2 - 1 - lp) * (.5 - .36 * i / n); d[i] = lp * (1 - i / n) ** 3.2 * Math.min(1, i / 500); } }   // 小酒吧大小的房間
    this.rev = c.createConvolver(); this.rev.buffer = ir; const rg = c.createGain(); rg.gain.value = .3; this.rev.connect(rg).connect(this.out);
    const cr = c.createBuffer(1, c.sampleRate * 4, c.sampleRate), d = cr.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * .006 + (Math.random() < .00005 ? (Math.random() * 2 - 1) * .28 : 0);   // 唱片的沙沙聲
    const s = c.createBufferSource(); s.buffer = cr; s.loop = true; this.dust = c.createGain(); this.dust.gain.value = 0; s.connect(this.dust).connect(this.out); s.start(); }
  note(kind, m){ const k = kind + m; let b = this.memo.get(k); if (!b){ const r = wide.has(kind) ? 44100 : RATE, d = wave(kind, m, r); b = this.c.createBuffer(1, d.length, r); b.copyToChannel(d, 0); this.memo.set(k, b); } return b; }
  async warm(){ if (this.warmed) return; this.warmed = true; for (const sc of SCORE) for (const e of sc) if (!this.memo.has(e[1] + e[2])){ this.note(e[1], e[2]); await new Promise(r => setTimeout(r, 4)); } }   // 一次算一顆，畫面不會頓
  start(song, p, t, on){ if (this.bus){ const b = this.bus; b.gain.setTargetAtTime(0, t, .08); setTimeout(() => b.disconnect(), 700); } const c = this.c; this.k = song; this.bus = c.createGain(); this.bus.connect(this.out); const send = c.createGain(); send.gain.value = 1; this.bus.connect(send).connect(this.rev);
    this.pan = {}; for (const [k, v] of Object.entries(PAN)){ const n = this.pan[k] = c.createStereoPanner(); n.pan.value = v; n.connect(this.bus); } this.dust.gain.setTargetAtTime(on ? 1 : 0, t, .1); this.next = SCORE[song].findIndex(e => e[0] >= p - .001); if (this.next < 0) this.next = 1e9; }
  run(p, now, ahead){ const L = SCORE[this.k], t0 = now - p; while (this.next < L.length && L[this.next][0] < p + ahead) this.play(L[this.next++], t0, now); }
  play([at, kind, m, v, len], t0, now){ const c = this.c, t = Math.max(now, t0 + at), s = c.createBufferSource(), g = c.createGain(), G = GAIN[kind] * v; s.buffer = this.note(kind, m); g.gain.setValueAtTime(G, t); if (len) g.gain.setTargetAtTime(0, t + len * BEAT, kind === 'vib' ? .22 : kind === 'ep' ? .12 : .06); s.connect(g).connect(this.pan[kind] || this.bus); s.start(t); s.stop(t + Math.min(LEN[kind], len ? len * BEAT + 1.1 : 9)); }
}
