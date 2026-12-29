// 兩首慢搖擺的小曲，瀏覽器當場演奏，沒有音檔。詞、曲、和弦、音色都是自己寫的。
// 每顆音先算成一小段波形存起來，播的時候只是放出來：不管同時幾顆音，都不太吃處理器。
export const DUR = 48, BEAT = .75;   // 64 拍、16 小節
const hz = m => 440 * 2 ** ((m - 69) / 12), S = 2 / 3, TAU = Math.PI * 2;   // S = 搖擺的後半拍
// 一小節：[低音, 電鋼琴的音…]
const TUNES = [
  {bars: [[38, 53, 57, 60, 64], [43, 53, 57, 59, 64], [36, 52, 55, 59, 62], [33, 55, 58, 61, 65], [38, 53, 57, 60, 64], [34, 56, 60, 62, 67], [40, 55, 59, 62, 64], [33, 55, 58, 61, 64]], end: [[36, 52, 55, 59, 62], [36, 52, 57, 62, 67]],
   lead: [[[S, .6, 69], [1 + S, 1, 72], [3, 1.4, 76], [4 + S, .6, 74], [5 + S, 1.9, 71]], [[S, .6, 67], [1 + S, .9, 71], [3, 1.4, 74], [4 + S, .6, 73], [5 + S, 1.8, 77]],
          [[S, .9, 76], [2, .6, 74], [2 + S, 1.6, 72], [4 + S, .6, 74], [5 + S, .6, 76], [6 + S, 1.2, 79]], [[S, 1.3, 74], [2 + S, 1.2, 71], [4 + S, .6, 70], [5 + S, 2, 67]]], fin: [[S, 1.3, 76], [2 + S, 1.2, 74], [4 + S, 3, 67]]},
  {bars: [[41, 57, 60, 64, 67], [40, 56, 62, 67], [33, 55, 59, 60, 64], [43, 58, 62, 65, 69], [41, 57, 60, 64, 67], [34, 56, 62, 64, 72], [33, 55, 59, 60, 64], [40, 56, 59, 62, 65]], end: [[33, 55, 59, 60, 64], [33, 54, 59, 60, 64]],
   lead: [[[1, .6, 72], [1 + S, 1.3, 76], [3 + S, .9, 79], [5, .6, 80], [5 + S, 2, 76]], [[S, .6, 71], [1 + S, 1.8, 72], [4 + S, .6, 74], [5 + S, .6, 70], [6 + S, 1.2, 69]],
          [[S, .6, 69], [1 + S, .6, 72], [2 + S, 1.6, 76], [4 + S, .6, 74], [5 + S, 2, 76]], [[S, 1.2, 72], [2 + S, 1.2, 71], [4 + S, .6, 68], [5 + S, 2, 71]]], fin: [[S, 1.2, 72], [2 + S, 1.2, 71], [4 + S, 3, 64]]}];
const COMP = [[[0, 1.5, 1], [1 + S, 1.9, .72]], [[S, 1.6, .85], [2 + S, 1.1, .7]], [[0, 2.6, .95], [3 + S, .5, .6]], [[1, 1.4, .8], [2 + S, 1.2, .7]]];   // 電鋼琴的切分
const seeded = n => { const x = Math.sin(n * 127.1 + 11.7) * 43758.5; return x - Math.floor(x); };   // 每次播都一樣的「手感」
function score(k){   // 整首排成一串 [秒, 樂器, 音, 力度, 長度]
  const T = TUNES[k], ev = [], add = (bar, b, ...r) => ev.push([Math.max(0, (bar * 4 + b) * BEAT + (seeded(ev.length + k * 999) - .5) * .014), ...r]);
  for (let n = 0; n < 16; n++){ const last = n >= 14, B = last ? T.end[n - 14] : T.bars[n % 8], nx = n === 15 ? null : n >= 13 ? T.end[n - 13] : T.bars[(n + 1) % 8], r = B[0], up = n >= 8;
    for (const [b, l, v] of n === 15 ? [[0, 3.6, .9]] : COMP[(n * 3 + (up ? 1 : 0)) % 4]) B.slice(1).forEach((m, j) => add(n, b + j * .014, 'ep', m, v * (.82 + .12 * j), l));
    if (n === 15) add(n, 0, 'bass', r, 1, 3.6);
    else if (!up){ add(n, 0, 'bass', r, 1, 1.9); add(n, 2, 'bass', r + (n % 2 ? 7 : 12) - (r > 40 && n % 2 === 0 ? 5 : 0), .8, 1.5); if (nx && n % 2) add(n, 3 + S, 'bass', nx[0] + (n % 4 === 1 ? 1 : -1), .62, .4); }   // 前半：一小節兩下
    else [r, B[1] - 12 > r + 9 ? B[1] - 24 : B[1] - 12, r + 7, nx[0] + (nx[0] > r ? -1 : 1)].forEach((m, b) => add(n, b, 'bass', m, b % 2 ? .82 : .95, .92));   // 後半：走路低音
    if (n < 15){ for (const [b, v] of [[0, .7], [1, 1], [1 + S, .5], [2, .7], [3, 1], [3 + S, .5]]) if (up || b % 1 === 0) add(n, b, 'ride', 0, v * (up ? 1 : .72)); add(n, 1, 'hat', 0, .8); add(n, 3, 'hat', 0, .8); add(n, 1, 'tap', 0, .8); add(n, 3, 'tap', 0, 1); if (n % 4 === 3) add(n, 3 + S, 'tap', 0, .5);
      for (const b of [0, 2]){ add(n, b, 'swish', 0, .8); add(n, b, 'kick', 0, b ? .55 : .8); } } else add(n, 0, 'ride', 0, .8);
    if (n % 2 === 0) for (const [b, l, m] of last ? T.fin : T.lead[(n / 2) % 4]) add(n, b, 'vib', m, .9 - (b % 1 ? .1 : 0), l); }
  return ev.sort((a, b) => a[0] - b[0]); }
const SCORE = TUNES.map((_, k) => score(k));
const GAIN = {ep: .15, bass: .2, vib: .23, ride: .2, hat: .15, tap: .3, swish: .17, kick: .17}, PAN = {ep: -.16, vib: .14, ride: .34, hat: -.3, tap: .06, swish: -.1};
const LEN = {ep: 3.2, bass: 2.4, vib: 3, ride: 1.7, hat: .12, tap: .22, swish: .72, kick: .3}, RATE = 24000, wide = new Set(['ride', 'hat', 'tap', 'swish']);
function wave(kind, m, rate){   // 一顆音的波形
  const n = Math.floor(LEN[kind] * rate), d = new Float32Array(n), f = hz(m), w = TAU * f / rate; let lp = 0, hp = 0, z = 0;
  if (kind === 'ep'){ const dk = .8 + (f / 300) * .55; for (let i = 0; i < n; i++){ const t = i / rate, y = Math.sin(w * i + Math.sin(w * i) * (.95 * Math.exp(-t * 4.5) + .16)) * Math.exp(-t * dk), q = Math.sin(w * 1.0016 * i) * Math.exp(-t * dk * .8) * .35, tine = f * 7 < rate * .42 ? Math.sin(w * 7 * i) * Math.exp(-t * 26) * .05 : 0; d[i] = (y + q + y * y * .16 + tine) * Math.min(1, t / .004); } }   // 電鋼琴：音叉 + 一點拾音器的不對稱
  else if (kind === 'vib') for (let i = 0; i < n; i++){ const t = i / rate; d[i] = (Math.sin(w * i) * Math.exp(-t * 1.5) + Math.sin(w * 3.99 * i) * Math.exp(-t * 6) * .16 + (f * 9.9 < rate * .45 ? Math.sin(w * 9.9 * i) * Math.exp(-t * 22) * .05 : 0)) * (.84 + .16 * Math.cos(TAU * 4.6 * t)) * Math.min(1, t / .003); }   // 顫音琴
  else if (kind === 'bass'){ const L = rate / f - 1, N = Math.ceil(L) + 2, b = new Float32Array(N); let p = 0; for (let i = 0; i < N; i++){ lp += (Math.random() * 2 - 1 - lp) * .16; b[i] = lp * 2.2; } let o = 0;   // 撥弦：一條會慢慢變悶的弦
    for (let i = 0; i < n; i++){ const t = i / rate, r = (p - L + N * 2) % N, a = r | 0, x = b[a] + (b[(a + 1) % N] - b[a]) * (r - a); o = o + (x - o) * .5; b[p] = o * .9965; p = (p + 1) % N; z += (x - z) * .22; d[i] = (z * .8 + Math.sin(w * i) * Math.exp(-t * 1.9) * .62 + Math.sin(w * 2 * i) * Math.exp(-t * 4) * .12) * Math.min(1, t / .006); } }
  else if (kind === 'kick') for (let i = 0; i < n; i++){ const t = i / rate; d[i] = Math.sin(TAU * (52 * t + 2.2 * (1 - Math.exp(-t * 34)))) * Math.exp(-t * 15) * Math.min(1, t / .004); }
  else { const P = [3120, 4070, 5230, 6480, 7710, 9150].map(x => TAU * x / rate); for (let i = 0; i < n; i++){ const t = i / rate, r = Math.random() * 2 - 1; lp += (r - lp) * .62; hp += (lp - hp) * (kind === 'swish' ? .16 : kind === 'tap' ? .11 : .5); const s = lp - hp;
      d[i] = kind === 'ride' ? P.reduce((a, x, j) => a + Math.sin(x * i + j), 0) * .1 * (Math.exp(-t * 16) + .16 * Math.exp(-t * 2.6)) + s * (.5 * Math.exp(-t * 30) + .24 * Math.exp(-t * 3)) : kind === 'swish' ? s * Math.sin(Math.PI * Math.min(1, t / .72)) ** 1.6 : s * Math.exp(-t * (kind === 'hat' ? 46 : 24)) * Math.min(1, t / .002); } }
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
