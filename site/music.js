// 兩首流行小曲，瀏覽器當場演奏，沒有音檔。詞、曲、和弦、音色都是自己寫的，主旋律是合成的哼唱聲。
// 每顆音先算成一小段波形存起來，播的時候只是放出來：不管同時幾顆音，都不太吃處理器。
export const DUR = 32, BEAT = .5;   // 64 拍、16 小節，一分鐘 120 拍
const hz = m => 440 * 2 ** ((m - 69) / 12), TAU = Math.PI * 2;
// 前 8 小節是主歌 (樂器少)，後 8 小節是副歌 (全部進來)。一小節：[低音, 和弦…]
const F = [41, 57, 60, 64, 67], G = [43, 55, 59, 62, 67], E = [40, 55, 59, 62, 64], A = [45, 55, 60, 64, 67], A0 = [45, 57, 60, 64, 69];
const TUNES = [
  {feel: 'dance', bars: [F, E, A, G], end: [F, G, A, A0],   // 城市流行：四四拍重拍、跳八度的低音
   hook: [[0, .5, 76], [.75, .5, 76], [1.5, .4, 74], [2, .9, 72], [3.5, .4, 69], [4, .5, 72], [4.75, .5, 72], [5.5, .4, 74], [6, 1.5, 71]],
   ans: [[0, .5, 76], [.75, .5, 76], [1.5, .4, 79], [2, .9, 76], [3.5, .4, 74], [4, .5, 74], [4.75, .5, 72], [5.5, .4, 71], [6, 1.5, 67]],
   ans2: [[0, .5, 76], [.75, .5, 76], [1.5, .4, 79], [2, .9, 81], [3.5, .4, 79], [4, .5, 76], [4.75, .5, 74], [5.5, .4, 72], [6, 1.5, 74]],
   fin: [[0, .5, 76], [.75, .5, 74], [1.5, .4, 72], [2, 3, 69]]},
  {feel: 'half', bars: [F, G, E, A], end: [F, G, A, A0],   // 慢一半的重拍，合成器跟著大鼓呼吸
   hook: [[0, .7, 79], [1, .5, 76], [1.75, 1, 74], [3.5, .4, 72], [4, .7, 74], [5, .5, 76], [5.75, 1.6, 74]],
   ans: [[0, .7, 79], [1, .5, 76], [1.75, 1, 74], [3.5, .4, 71], [4, .7, 72], [5, .5, 71], [5.75, 1.6, 69]],
   ans2: [[0, .7, 79], [1, .5, 76], [1.75, 1, 74], [3.5, .4, 71], [4, .4, 72], [4.5, .4, 74], [5, .5, 76], [5.75, 1.6, 81]],
   fin: [[0, .7, 76], [1, .5, 74], [1.75, 2.4, 69]]}];
function score(k){   // 整首排成一串 [秒, 樂器, 音, 力度, 長度]
  const T = TUNES[k], ev = [], add = (bar, b, ...r) => ev.push([(bar * 4 + b) * BEAT, ...r]);
  for (let n = 0; n < 16; n++){ const B = n >= 12 ? T.end[n - 12] : T.bars[n % 4], r = B[0], ch = B.slice(1), up = n >= 8, mid = n >= 4, stop = n === 15, build = n === 7;
    if (stop){ ch.forEach(m => { add(n, 0, 'pad', m, 1, 3.2); add(n, 0, 'ep', m, .9, 3.4); }); add(n, 0, 'sub', r - 12, 1, 3); add(n, 0, 'kick', 0, 1); add(n, 0, 'clap', 0, .8); continue; }
    if (T.feel === 'dance'){
      for (let b = 0; b < 4; b++) if (mid && !(build && b > 1)) add(n, b, 'kick', 0, up ? 1 : .8);
      for (const b of [1, 3]) add(n, b, 'clap', 0, up ? 1 : mid ? .8 : .55);
      if (build) for (let b = 2; b < 4; b += .25) add(n, b, 'clap', 0, .25 + (b - 2) * .3);   // 進副歌前的滾奏
      for (let b = 0; b < 4; b += .5) add(n, b, 'hat', 0, b % 1 ? .9 : .5); if (up) for (let b = .5; b < 4; b++) add(n, b, 'open', 0, .8); if (up) for (let b = .25; b < 4; b += .5) add(n, b, 'hat', 0, .32);
      const L = r - 12; if (mid) for (const [b, o, l] of [[0, 0, .4], [.5, 12, .22], [.75, 0, .22], [1.5, 12, .3], [2, 0, .4], [2.5, 12, .22], [2.75, 0, .22], [3.25, 7, .22], [3.5, 12, .3]]) add(n, b, 'bass', L + o, o === 12 ? .8 : 1, l); else add(n, 0, 'bass', L, .9, 1.6);
      for (const [b, l] of up ? [[0, .3], [.75, .3], [1.5, .3], [2.5, .3], [3.25, .3]] : [[0, 1.3], [1.5, 1.9]]) ch.forEach(m => add(n, b, up ? 'stab' : 'ep', m, .9, l)); if (up) ch.forEach(m => add(n, 0, 'pad', m, .6, 3.8));
    } else {
      if (mid || n % 2 === 0) add(n, 0, 'kick', 0, 1); if (mid) for (const b of n % 2 ? [1.5, 2.75] : [1.75]) add(n, b, 'kick', 0, .85); if (mid) add(n, 2, 'snare', 0, 1); else add(n, 2, 'clap', 0, .6);
      for (let b = 0; b < 4; b += .5) add(n, b, 'hat', 0, b % 1 ? .55 : .85); if (up && n % 2) for (const b of [3.25, 3.375, 3.75, 3.875]) add(n, b, 'hat', 0, .5); if (build) for (let b = 2; b < 4; b += .25) add(n, b, 'snare', 0, .2 + (b - 2) * .28);
      if (mid){ add(n, 0, 'sub', r - 12, 1, 1.6); add(n, n % 2 ? 2.75 : 1.75, 'sub', r - 12, .85, n % 2 ? 1.1 : 2); }
      ch.forEach((m, j) => { add(n, 0, 'pad', m, up ? 1 : .55, 3.8); if (!up) add(n, j * .5, 'ep', m, .9, 1.4); }); if (up) for (let b = 0; b < 4; b += .5) add(n, b, 'pluck', ch[[0, 2, 1, 3, 2, 1, 3, 2][b * 2]] + 12, .6, .4); }
    if (n % 2 === 0) for (const [b, l, m] of n === 14 ? T.fin : [T.hook, T.ans, T.hook, T.ans2][(n / 2) % 4]){ add(n, b, 'hum', m - (up ? 0 : 12), 1, l); if (up){ add(n, b, 'hum', m - 12, .5, l); add(n, b, 'pluck', m, .75, l); } } }
  return ev.sort((a, b) => a[0] - b[0]); }
const SCORE = TUNES.map((_, k) => score(k));
const GAIN = {ep: .15, pad: .11, stab: .2, pluck: .19, bass: .22, sub: .24, hum: .46, kick: .36, clap: .38, snare: .34, hat: .2, open: .17}, PAN = {ep: -.12, stab: .14, pluck: .22, hat: .18, open: -.16}, DUCK = new Set(['ep', 'pad', 'stab', 'pluck', 'bass']), WET = {hum: .5, pluck: .4, stab: .25, pad: .3, clap: .25, snare: .2, ep: .3};
const LEN = {ep: 2.6, pad: 2.3, stab: .5, pluck: .6, bass: 1, sub: 1.8, hum: 1.7, kick: .34, clap: .3, snare: .26, hat: .06, open: .26}, RATE = 24000, wide = new Set(['clap', 'snare', 'hat', 'open']);
const saw = (p, d) => { let v = 2 * p - 1; if (p < d){ const t = p / d; v -= t + t - t * t - 1; } else if (p > 1 - d){ const t = (p - 1) / d; v -= t * t + t + t + 1; } return v; };   // 不會有雜音的鋸齒波
function saws(f, rate, cents){ const v = cents.map((c, i) => ({p: (i * .37) % 1, d: f * 2 ** (c / 1200) / rate})); return () => { let s = 0; for (const o of v){ s += saw(o.p, o.d); o.p += o.d; if (o.p >= 1) o.p -= 1; } return s / v.length; }; }
const reson = (f, q, rate) => { const w = TAU * f / rate, a = Math.sin(w) / 2 / q, k = 1 / (1 + a), b1 = 2 * Math.cos(w) * k, b2 = (1 - a) * k; let x2 = 0, x1 = 0, y1 = 0, y2 = 0; return x => { const y = a * k * (x - x2) + b1 * y1 - b2 * y2; x2 = x1; x1 = x; y2 = y1; y1 = y; return y; }; };
function wave(kind, m, rate){   // 一顆音的波形
  const n = Math.floor(LEN[kind] * rate), d = new Float32Array(n), f = hz(m), w = TAU * f / rate, cut = c => 1 - Math.exp(-TAU * c / rate); let a = 0, b = 0, c = 0, ph = 0;
  if (kind === 'ep') for (let i = 0; i < n; i++){ const t = i / rate, y = Math.sin(w * i + Math.sin(w * i) * (1.1 * Math.exp(-t * 5) + .16)) * Math.exp(-t * 1.6); d[i] = (y + y * y * .16 + Math.sin(w * 1.003 * i) * Math.exp(-t * 1.4) * .3) * Math.min(1, t / .004); }
  else if (kind === 'pad' || kind === 'stab' || kind === 'pluck' || kind === 'bass'){ const o = saws(f, rate, {pad: [-11, -4, 5, 12], stab: [-8, 0, 9], pluck: [-5, 6], bass: [0]}[kind]);
    for (let i = 0; i < n; i++){ const t = i / rate, k = cut(kind === 'pad' ? 700 + 1500 * Math.min(1, t / .5) : kind === 'stab' ? 700 + 4200 * Math.exp(-t * 11) : kind === 'pluck' ? 500 + 5200 * Math.exp(-t * 13) : 180 + 2100 * Math.exp(-t * 12)), x = o() + (kind === 'bass' ? Math.sin(w * i) * .9 : 0); a += (x - a) * k; b += (a - b) * k;
      d[i] = b * (kind === 'pad' ? Math.min(1, t / .05) : Math.min(1, t / .003) * Math.exp(-t * {stab: 4, pluck: 6.5, bass: 1.6}[kind])) * (kind === 'bass' ? .8 : 1); } }
  else if (kind === 'sub') for (let i = 0; i < n; i++){ const t = i / rate; ph += f * (1 + 1.4 * Math.exp(-t * 55)) / rate; d[i] = Math.tanh(Math.sin(TAU * ph) * 1.9) * .8 * Math.exp(-t * 1.1) * Math.min(1, t / .003); }
  else if (kind === 'hum'){   // 哼唱：聲帶的聲音穿過嘴巴的三個共鳴，從「嗚」慢慢張開成「啊」；疊兩個人才不會單薄
    const R = [reson(340, 5, rate), reson(880, 8, rate), reson(2500, 9, rate)], O = [reson(720, 6, rate), reson(1180, 8, rate), reson(2750, 9, rate)]; let p1 = 0, p2 = .4;
    for (let i = 0; i < n; i++){ const t = i / rate, vib = Math.sin(TAU * 5.4 * t) * 14 * Math.min(1, Math.max(0, t - .22) / .3), sc = -90 * Math.exp(-t * 26), g = f * 2 ** ((vib + sc) / 1200) / rate; p1 = (p1 + g) % 1; p2 = (p2 + g * 1.0045) % 1; const s = saw(p1, g) * .6 + saw(p2, g) * .4; a += (s - a) * cut(2600); const x = a + (Math.random() - .5) * .05, e = Math.min(1, t / .16) * .75;
      d[i] = (a * .16 + (R[0](x) * 1.5 + R[1](x) * .8 + R[2](x) * .3) * (1 - e) + (O[0](x) * 1.3 + O[1](x) * .9 + O[2](x) * .4) * e) * Math.min(1, t / .028) * 1.1; } }
  else if (kind === 'kick') for (let i = 0; i < n; i++){ const t = i / rate; ph += (47 + 150 * Math.exp(-t * 38)) / rate; d[i] = Math.tanh(Math.sin(TAU * ph) * 1.7) * Math.exp(-t * 9.5) * Math.min(1, t / .001) + (Math.random() - .5) * .5 * Math.exp(-t * 400); }
  else { const B = kind === 'clap' ? reson(1250, 1.1, rate) : kind === 'snare' ? reson(2300, .6, rate) : null; for (let i = 0; i < n; i++){ const t = i / rate, r = Math.random() * 2 - 1;
      if (kind === 'clap'){ let e = Math.exp(-t * 17) * .55; for (const o of [0, .011, .023]) if (t >= o) e += Math.exp(-(t - o) * 210); d[i] = B(r) * e * 1.5; }
      else if (kind === 'snare') d[i] = B(r) * 1.3 * Math.exp(-t * 17) + (Math.sin(TAU * (188 * t + 1.6 * (1 - Math.exp(-t * 60)))) * .7) * Math.exp(-t * 26);
      else { a += (r - a) * .62; c = r - a; b += (c - b) * .3; d[i] = (c - b) * 1.5 * Math.exp(-t * (kind === 'hat' ? 75 : 13)) * Math.min(1, t / .001); } } }
  for (let i = 0, k = Math.min(n, rate * .03 | 0); i < k; i++) d[n - 1 - i] *= i / k; return d; }
export class Band {
  constructor(c){   // c：AudioContext (或離線的，測試用)
    this.c = c; this.memo = new Map(); this.bus = null; this.k = 0; this.next = 0; this.out = c.createGain(); this.out.gain.value = 0;
    const low = c.createBiquadFilter(), air = c.createBiquadFilter(), comp = c.createDynamicsCompressor(), lim = c.createDynamicsCompressor(); low.type = 'highpass'; low.frequency.value = 30; air.type = 'highshelf'; air.frequency.value = 6500; air.gain.value = 2; comp.threshold.value = -12; comp.ratio.value = 2; comp.attack.value = .012; comp.release.value = .16; lim.threshold.value = -4; lim.ratio.value = 16; lim.attack.value = .002; lim.release.value = .09;
    this.out.connect(low).connect(air).connect(comp).connect(lim).connect(c.destination);
    const n = c.sampleRate * 1.7 | 0, ir = c.createBuffer(2, n, c.sampleRate); for (let ch = 0; ch < 2; ch++){ const d = ir.getChannelData(ch); let lp = 0; for (let i = 0; i < n; i++){ lp += (Math.random() * 2 - 1 - lp) * (.7 - .45 * i / n); d[i] = lp * (1 - i / n) ** 3 * Math.min(1, i / 700); } }
    this.rev = c.createConvolver(); this.rev.buffer = ir; const rg = c.createGain(); rg.gain.value = .5; this.rev.connect(rg).connect(this.out);
    const cr = c.createBuffer(1, c.sampleRate * 4, c.sampleRate), d = cr.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * .002 + (Math.random() < .00004 ? (Math.random() * 2 - 1) * .16 : 0);   // 很淡的唱片沙沙聲
    const s = c.createBufferSource(); s.buffer = cr; s.loop = true; this.dust = c.createGain(); this.dust.gain.value = 0; s.connect(this.dust).connect(this.out); s.start(); }
  note(kind, m){ const k = kind + m; let b = this.memo.get(k); if (!b){ const r = wide.has(kind) ? 44100 : RATE, d = wave(kind, m, r); b = this.c.createBuffer(1, d.length, r); b.copyToChannel(d, 0); this.memo.set(k, b); } return b; }
  async warm(){ if (this.warmed) return; this.warmed = true; for (const sc of SCORE) for (const e of sc) if (!this.memo.has(e[1] + e[2])){ this.note(e[1], e[2]); await new Promise(r => setTimeout(r, 4)); } }   // 一次算一顆，畫面不會頓
  start(song, p, t, on){ for (const b of [this.bus, this.send]) if (b){ b.gain.setTargetAtTime(0, t, .08); setTimeout(() => b.disconnect(), 700); } const c = this.c; this.k = song; this.bus = c.createGain(); this.bus.connect(this.out); this.send = c.createGain(); this.send.connect(this.rev);
    this.duck = c.createGain(); this.duck.connect(this.bus);   // 大鼓一下去，其他樂器讓一下：流行舞曲的呼吸感
    this.ch = {}; for (const k in GAIN){ const n = this.ch[k] = c.createStereoPanner(), dk = DUCK.has(k); n.pan.value = PAN[k] || 0; n.connect(dk ? this.duck : this.bus); if (WET[k]){ const g = c.createGain(); g.gain.value = WET[k]; n.connect(g).connect(this.send); } }
    this.dust.gain.setTargetAtTime(on ? 1 : 0, t, .1); this.next = SCORE[song].findIndex(e => e[0] >= p - .001); if (this.next < 0) this.next = 1e9; }
  run(p, now, ahead){ const L = SCORE[this.k], t0 = now - p; while (this.next < L.length && L[this.next][0] < p + ahead) this.play(L[this.next++], t0, now); }
  play([at, kind, m, v, len], t0, now){ const c = this.c, t = Math.max(now, t0 + at), s = c.createBufferSource(), g = c.createGain(); s.buffer = this.note(kind, m); g.gain.setValueAtTime(GAIN[kind] * v, t); if (len) g.gain.setTargetAtTime(0, t + len * BEAT, kind === 'pad' ? .07 : kind === 'hum' ? .05 : .035); s.connect(g).connect(this.ch[kind]); s.start(t); s.stop(t + Math.min(LEN[kind], len ? len * BEAT + .45 : 9));
    if (kind === 'kick'){ const q = this.duck.gain; q.setTargetAtTime(1 - .62 * v, t, .006); q.setTargetAtTime(1, t + .05, .085); } }
}
