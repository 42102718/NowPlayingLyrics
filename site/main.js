// Hummi 介紹頁：一鏡到底。唱盤 → 唱針 → 鑽進溝槽 → 桌上的螢幕 → 螢幕裡的 Hummi → 晚上的房間 → 桌上的手機 → 下雨的窗。
// 整頁共用一首歌：唱盤、膠囊、歌詞、浮動歌詞、舞台都看同一個播放位置。
import { makeSea } from '/sea.js';
import { makeGlass } from '/glass.js';
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
const REPO = '42102718/NowPlayingLyrics';

// ───── 歌 (詞曲都是自己寫的)：64 拍、16 小節、48 秒，一句兩小節 ─────
const DUR = 48, BEAT = .75, LINE = 6;
const SONGS = [
  {title: '跟著哼', art: '/img/cover-a.avif', accent: '#ffb48a',
   lines: ['把今天放在唱盤上', '針一落下，字就亮了', '唱到哪裡，它跟到哪裡', '漏掉的那句，它替你記', '窗外慢慢暗下來', '檯燈自己打開', '不會唱也沒有關係', '你先跟著哼'],
   chords: [[41, 57, 60, 64], [40, 55, 59, 62], [38, 57, 60, 65], [36, 55, 59, 64]],
   tune: [[[0, 1.5, 72], [1.5, .5, 74], [2, 2, 76], [5, 1, 74], [6, 1.6, 71]], [[0, 1, 69], [1, 1, 72], [2, 2.5, 74], [5, .5, 72], [5.5, 2, 67]],
          [[0, 1, 76], [1, 1, 79], [2, 1.5, 76], [4, 1, 74], [5, 2.4, 72]], [[0, .5, 74], [.5, 1.5, 76], [2, 1, 72], [3, 1, 69], [4, 3, 67]]]},
  {title: '晚一點再睡', art: '/img/cover-b.avif', accent: '#9fdcf0',
   lines: ['再聽一首就好', '剛剛也是這麼說', '螢幕上方一顆小小的光', '正在唱我想說的話', '遊戲還沒有打完', '歌詞浮在雲的旁邊', '明天的事明天再想', '晚一點再睡'],
   chords: [[45, 55, 60, 64], [41, 57, 60, 64], [36, 55, 59, 64], [43, 55, 59, 62]],
   tune: [[[0, 2, 76], [2, 1, 74], [3, 1, 72], [4, 3, 69]], [[0, 1, 67], [1, 1, 69], [2, 2, 72], [5, 2.5, 71]],
          [[0, 1.5, 79], [1.5, 1.5, 76], [3, 1, 74], [4, 1, 76], [5, 2.5, 72]], [[0, 1, 69], [1, 1, 72], [2, 1.5, 69], [4, 3.2, 67]]]},
];
let song = 0, playing = !calm, at = 0, stamp = performance.now(), vol = .7, offset = 0;
const pos = () => Math.min(DUR, at + (playing ? (performance.now() - stamp) / 1000 : 0));
const idxAt = t => Math.max(0, Math.min(7, Math.floor(t / LINE)));
const lineNow = () => idxAt(pos() + offset);
const fmt = s => `${s / 60 | 0}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
function seek(t){ at = Math.max(0, Math.min(DUR - .05, t)); stamp = performance.now(); Snd.restart(); }
function toggle(){ at = pos(); stamp = performance.now(); playing = !playing; Snd.restart(); paint(); }
function skip(d){ song = (song + d + SONGS.length) % SONGS.length; at = 0; stamp = performance.now(); playing = true; Snd.restart(); loadSong(); }

// ───── 聲音：瀏覽器當場演奏，沒有音檔 ─────
const Snd = {
  on: false, ctx: null, bus: null, next: 0,
  init(){
    const c = this.ctx = new AudioContext(); this.out = c.createGain(); this.out.gain.value = 0;
    const lp = c.createBiquadFilter(); lp.type = 'lowpass'; lp.frequency.value = 5200; const comp = c.createDynamicsCompressor();
    this.out.connect(lp).connect(comp).connect(c.destination);
    // 一點殘響 (房間)
    const n = c.sampleRate * 1.8, ir = c.createBuffer(2, n, c.sampleRate);
    for (let ch = 0; ch < 2; ch++){ const d = ir.getChannelData(ch); for (let i = 0; i < n; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / n) ** 3; }
    this.rev = c.createConvolver(); this.rev.buffer = ir; const rg = c.createGain(); rg.gain.value = .16; this.rev.connect(rg).connect(this.out);
    // 唱片的沙沙聲
    const cr = c.createBuffer(1, c.sampleRate * 4, c.sampleRate), d = cr.getChannelData(0);
    for (let i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * .012 + (Math.random() < .00007 ? (Math.random() * 2 - 1) * .5 : 0);
    const s = c.createBufferSource(); s.buffer = cr; s.loop = true; this.dust = c.createGain(); this.dust.gain.value = 0; s.connect(this.dust).connect(this.out); s.start();
    this.noise = c.createBuffer(1, c.sampleRate / 2, c.sampleRate); const nd = this.noise.getChannelData(0); for (let i = 0; i < nd.length; i++) nd[i] = Math.random() * 2 - 1;
  },
  set(v){ if (v && !this.ctx) this.init(); this.on = v; if (v) this.ctx.resume(); this.vol(); this.restart(); },
  vol(){ if (this.ctx) this.out.gain.setTargetAtTime(this.on ? vol * .9 : 0, this.ctx.currentTime, .06); },
  restart(){ if (!this.ctx) return; const t = this.ctx.currentTime;
    if (this.bus){ const b = this.bus; b.gain.setTargetAtTime(0, t, .03); setTimeout(() => b.disconnect(), 300); }
    this.bus = this.ctx.createGain(); this.bus.connect(this.out); this.bus.connect(this.rev);
    this.dust.gain.setTargetAtTime(playing ? 1 : 0, t, .1); this.next = Math.ceil(pos() / (BEAT / 2) - .001); },
  tick(){ if (!this.on || !playing || !this.bus) return; const p = pos(), t0 = this.ctx.currentTime - p;
    while (this.next * BEAT / 2 < Math.min(DUR, p + (document.hidden ? 1.6 : .35))){ this.step(this.next, Math.max(this.ctx.currentTime, t0 + this.next * BEAT / 2)); this.next++; } },
  tone(f, t, len, g, type = 'sine', a = .008, bus = this.bus){ const c = this.ctx, o = c.createOscillator(), e = c.createGain(); o.type = type; o.frequency.value = f;
    e.gain.setValueAtTime(0, t); e.gain.linearRampToValueAtTime(g, t + a); e.gain.exponentialRampToValueAtTime(.0004, t + len); o.connect(e).connect(bus); o.start(t); o.stop(t + len + .05); return o; },
  hit(t, g, hp, len){ const c = this.ctx, s = c.createBufferSource(), f = c.createBiquadFilter(), e = c.createGain(); s.buffer = this.noise; f.type = 'highpass'; f.frequency.value = hp;
    e.gain.setValueAtTime(g, t); e.gain.exponentialRampToValueAtTime(.0004, t + len); s.connect(f).connect(e).connect(this.bus); s.start(t); s.stop(t + len); },
  step(i, t){ const S = SONGS[song], hz = m => 440 * 2 ** ((m - 69) / 12), bar = i / 8 | 0, k = i % 8, ch = S.chords[bar % 4], up = bar >= 8;
    if (k === 0 || k === 5) ch.slice(1).forEach((m, j) => { this.tone(hz(m), t + j * .012, 2.3, .075); this.tone(hz(m) * 2, t + j * .012, .5, .018); });   // 電鋼琴
    if (k === 0 || k === 3) this.tone(hz(ch[0]), t, 1.3, .25, 'sine', .02);
    if (k === 0 || k === 5){ const o = this.tone(120, t, .22, .4); o.frequency.exponentialRampToValueAtTime(42, t + .12); }
    if (k === 2 || k === 6) this.hit(t, .075, 1700, .17);
    if (k % 2 || up) this.hit(t + (k % 2 ? .04 : 0), .022, 7500, .05);
    if (i % 16 === 0) for (const [b, l, m] of S.tune[(i / 16 | 0) % 4]){   // 主旋律：像在哼
      const s = t + b * BEAT, len = l * BEAT, c = this.ctx, o = c.createOscillator(), v = c.createOscillator(), vg = c.createGain(), f = c.createBiquadFilter(), e = c.createGain();
      o.type = 'triangle'; o.frequency.value = hz(m - (up ? 0 : 12)); v.frequency.value = 5.2; vg.gain.setValueAtTime(0, s); vg.gain.linearRampToValueAtTime(4, s + .35); v.connect(vg).connect(o.detune); vg.gain.value = 0;
      f.type = 'lowpass'; f.frequency.value = 950; e.gain.setValueAtTime(0, s); e.gain.linearRampToValueAtTime(.17, s + .07); e.gain.setValueAtTime(.15, s + len * .75); e.gain.linearRampToValueAtTime(0, s + len + .12);
      o.connect(f).connect(e).connect(this.bus); o.start(s); v.start(s); o.stop(s + len + .2); v.stop(s + len + .2); } },
  pluck(m){ if (this.on) { const t = this.ctx.currentTime; this.tone(440 * 2 ** ((m - 69) / 12), t, .9, .16, 'triangle', .004, this.out); this.tone(880 * 2 ** ((m - 69) / 12), t, .4, .06, 'sine', .004, this.rev); } },
};
setInterval(() => Snd.tick(), 90);
const sndBtn = $('#snd');
const sound = v => { Snd.set(v); document.body.classList.toggle('sounding', v); sndBtn.setAttribute('aria-pressed', v); $('span', sndBtn).textContent = v ? '聲音開著' : '開聲音'; };
sndBtn.onclick = () => sound(!Snd.on);

// ───── 鏡頭：捲動多少 = 走到哪 (單位：幾個螢幕高) ─────
const cap = $('#cap'), ln = $('.ln', cap), big = $('#big'), st = $('#st'), fl = $('#float'), seekEl = $('.seek input'), root = document.body;
const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x)), ss = (a, b, x) => { x = clamp((x - a) / (b - a)); return x * x * (3 - 2 * x); }, mix = (a, b, k) => a + (b - a) * k;
const Y = {lyr: [1.5, 2.45], full: 4.35, game: [5.35, 6], sty: [6.85, 7.5], live: [8.35, 8.95], out: 9.75, wide: 11.4}, NA = 108, NN = 48, NP = 44, NG = 48, small = Math.min(innerWidth, innerHeight) < 700;
// 鑽溝槽時房間的鏡頭停著，所以後面整段往後推 1.7；到了晚上的房間再接手機和窗戶
const DIVE = [2.35, 4.05], END = 18.5, NIGHT = {push: [13.1, 14.25], back: [15.15, 16.05]}, room = y => Math.min(Y.wide, y < DIVE[0] ? y : y < DIVE[1] ? DIVE[0] : y - DIVE[1] + DIVE[0]);
const ph = $('#ph'), dive = $('#dive'), glass = $('#glass'), rows = $$('.five li'), PHW = 360, PHH = 791;
const reel = $('#reel'), rx = reel.getContext('2d', {alpha: false}), deckEl = $('#cover-wrap'), desk = $('#desk'), film = $('#film'), layCap = $('.l-cap'), layGame = $('.l-game'), laySty = $('.l-sty'), layLive = $('.l-live'), win = $('.mainwin'), slats = $$('.slat');
let VW = 0, VH = 0, ys = 0, scene = 'top', capHold = false, deckOK = false, deckRect = null, corners = null, drawn = -1, drawnSong = -1, heard = 0, lastT = performance.now(), hi = {};
const Frames = (() => {   // 先抓骨架 (每 6 格一張)，再補齊；只留附近幾格解開的圖
  const blob = new Map(), bmp = new Map(), busy = new Set(), order = []; for (const st of [6, 3, 1]) for (let i = 0; i < NA + NN + NP + NG; i++) if (i % st === 0 && !order.includes(i)) order.push(i);
  const url = i => i < NA ? `/film/a/${String(i).padStart(3, '0')}.avif` : i < NA + NN ? `/film/n/${String(i - NA).padStart(3, '0')}.avif` : i < NA + NN + NP ? `/film/p/${String(i - NA - NN).padStart(3, '0')}.avif` : `/film/g/${String(i - NA - NN - NP).padStart(3, '0')}.avif`; let run = 0;
  const next = async () => { const i = order.shift(); if (i === undefined) return; try { blob.set(i, await (await fetch(url(i))).blob()); } catch {} next(); };
  const dec = async i => { if (bmp.has(i) || busy.has(i) || !blob.has(i) || busy.size > 3) return; busy.add(i); try { bmp.set(i, await createImageBitmap(blob.get(i), small ? {resizeWidth: 1280, resizeQuality: 'medium'} : undefined)); } catch {} busy.delete(i); };
  return {start(){ if (!run++) for (let k = 0; k < 6; k++) next(); }, first(i){ order.splice(order.indexOf(i), 1); order.unshift(i); }, count: () => blob.size,
    get(i, dir){ for (const k of [0, 1, 2, 3, 4, 5, 6, -1, -2]) dec(i + k * (dir < 0 ? -1 : 1)); if (bmp.size > 26) for (const [k, b] of bmp) if (Math.abs(k - i) > 10){ b.close(); bmp.delete(k); if (bmp.size <= 20) break; }
      const E = [0, NA, NA + NN, NA + NN + NP, NA + NN + NP + NG], z = E.findLastIndex(e => e <= i), lo = E[z], up = E[z + 1]; for (let d = 0; d < 12; d++) for (const j of [i - d, i + d]) if (j >= lo && j < up && bmp.has(j)) return [j, bmp.get(j)]; for (let d = 1; d < 7; d++) for (const j of [i - d, i + d]) if (j >= lo && j < up) dec(j); return null; }}; })();
const cover = fx => { const s = Math.max(VW / 3, VH / 2), w = s * 3, h = s * 2; return [clamp(VW / 2 - fx * w, VW - w, 0), (VH - h) / 2, w, h]; };
function solve(w, h, x, y, q){   // 把 (x,y,w,h) 的方框貼到四個角：投影矩陣
  const [[x0, y0], [x1, y1], [x2, y2], [x3, y3]] = q, dx1 = x1 - x2, dx2 = x3 - x2, dy1 = y1 - y2, dy2 = y3 - y2, sx = x0 - x1 + x2 - x3, sy = y0 - y1 + y2 - y3, D = dx1 * dy2 - dx2 * dy1, g = (sx * dy2 - dx2 * sy) / D, k = (dx1 * sy - sx * dy1) / D;
  const a = (x1 - x0 + g * x1) / w, d = (y1 - y0 + g * y1) / w, b = (x3 - x0 + k * x3) / h, e = (y3 - y0 + k * y3) / h, G = g / w, K = k / h;
  return `matrix3d(${a},${d},0,${G},${b},${e},0,${K},0,0,1,0,${x0 - a * x - b * y},${y0 - d * x - e * y},0,${1 - G * x - K * y})`; }
const quad = (c, r) => c.map(([u, v]) => [r[0] + u * r[2], r[1] + (1 - v) * r[3]]), covers = q => q[0][0] <= 0 && q[0][1] <= 0 && q[2][0] >= VW && q[2][1] >= VH && q[1][0] >= VW && q[3][0] <= 0;
let lastDraw = '', monQ = null, phQ = null;
function camera(y, dy, Y0){ const dir = Math.sign(dy);
  const inA = y < (Y.full + Y.out) / 2, full = y >= Y.full && y <= Y.out;
  let idx, fx, lift = 0; if (inA){ const t = y < Y.lyr[0] ? clamp((y - .1) / (Y.lyr[0] - .1)) : y < Y.lyr[1] ? 1 : 1 + 2 * clamp((y - Y.lyr[1]) / (Y.full - Y.lyr[1])); idx = Math.round(t <= 1 ? t * 43 : 43 + (t - 1) * 32); fx = t <= 1 ? mix(.5, .72, ss(0, 1, t)) : mix(.72, .5, ss(1, 1.5, t)); if (VW > VH) fx = .5; }
  else { const t = clamp((y - Y.out) / (Y.wide - Y.out)); idx = NA + Math.round(t * (NN - 1)); fx = VW > VH ? .5 : mix(.5, .3, ss(.2, 1, t));
    if (Y0 > NIGHT.push[0]){ const k = clamp((Y0 - NIGHT.push[0]) / (NIGHT.push[1] - NIGHT.push[0])) * (1 - clamp((Y0 - NIGHT.back[0]) / (NIGHT.back[1] - NIGHT.back[0]))), e = k * k * (3 - 2 * k); idx = NA + NN + Math.round(e * (NP - 1)); if (VW <= VH) { fx = mix(.3, .655, ss(0, .75, e)); lift = e * .115; } } }
  const got = Frames.get(idx, dir); let shown = idx;
  const c = cover(fx); c[1] -= lift * VH; let r = c; if (inA && deckRect && y < 1.1){ const k = ss(.1, 1, y); r = c.map((v, i) => mix(deckRect[i], v, k)); }
  if (!full && got){ shown = got[0]; let im = got[1]; const rest = Math.abs(dy) < .004; if (rest && shown === 43 && y >= Y.lyr[0] && y <= Y.lyr[1] && hi.a) im = hi.a; if (rest && (shown === NA + NN - 1 || shown === NA + NN) && hi.n) im = hi.n; if (rest && shown === NA + NN + NP - 1 && hi.p) im = hi.p;
    const spin = im === hi.a && hi.spin, sf = spin ? Math.floor(((playing ? performance.now() - spinAt : 0) / 1800 * spin.n) % spin.n) : 0, key = [shown, im === got[1], r.map(Math.round), sf, reel.width].join(); if (key !== lastDraw){ lastDraw = key; const d = reel.width / VW; rx.imageSmoothingQuality = 'high';
      if (r[0] > 0 || r[1] > 0 || lift){ rx.fillStyle = '#0a0503'; rx.fillRect(0, 0, reel.width, reel.height); } rx.drawImage(im, r[0] * d, r[1] * d, r[2] * d, r[3] * d);
      if (spin){ const b = spin.box; rx.drawImage(spin.cut[sf], (r[0] + b[0] * r[2]) * d, (r[1] + b[1] * r[3]) * d, b[2] * r[2] * d, b[3] * r[3] * d); } } }
  // 螢幕裡的東西貼到照片裡那台螢幕上；推到底就是整個視窗
  if (shown >= NA && corners && !full){ const j = shown - NA, q = quad(j < NN ? corners.nq[j] : corners.pq[j - NN], r); phQ = q; ph.style.display = ''; ph.style.transform = solve(PHW, PHH, 0, 0, q); } else ph.style.display = 'none';
  let on = y > 2.9; if (on && corners && shown >= NA + NN){ const c0 = corners.p[shown - NA - NN]; on = c0.every(v => v[2] > .25 && v[0] < 3) && c0.some(v => v[0] < 1.05); } desk.style.display = on && corners ? '' : 'none'; desk.classList.toggle('full', full);
  if (on && corners){ if (full){ desk.style.transform = ''; desk.style.clipPath = ''; desk.style.filter = ''; return; }
    const inP = shown >= NA + NN, cs = shown < NA ? corners.a : inP ? corners.p : corners.n, j = shown < NA ? shown : inP ? shown - NA - NN : shown - NA, q = quad(cs[j], r); let e = 0; monQ = q;
    if (shown < NA){ let k = 107; while (k > 44 && covers(quad(cs[k], c))) k--; e = ss(k + 1, 107, j); } else if (!inP){ let k = 0; while (k < NN && covers(quad(cs[k], c))) k++; e = 1 - ss(0, k, j); }
    const V = [[0, 0], [VW, 0], [VW, VH], [0, VH]], p = q.map((a, i) => [mix(a[0], V[i][0], e), mix(a[1], V[i][1], e)]), w = mix(Math.min(VW, VH * 1.6), VW, e), h = mix(Math.min(VH, VW / 1.6), VH, e), x = (VW - w) / 2, yy = (VH - h) / 2;
    desk.style.transform = solve(w, h, x, yy, p); desk.style.clipPath = `inset(${yy}px ${x}px)`; desk.style.filter = shown < NA ? `brightness(${mix(.8, 1, e)})` : `brightness(${mix(.92, 1, e)})`; }
}
let spinAt = 0;
const show = (el, o) => { el.classList.toggle('on', o > .01); el.style.opacity = o; };
function snap(i){   // 窗戶那一站：把房間 (連螢幕上的歌詞) 畫成一張圖，讓雨滴去折射
  const k = Math.min(1, 1600 / reel.width), c = snap.c ||= document.createElement('canvas'), x = c.getContext('2d'); c.width = reel.width * k; c.height = reel.height * k; x.drawImage(reel, 0, 0, c.width, c.height);
  if (monQ){ const s = c.width / VW, [a, b, , d] = monQ.map(p => [p[0] * s, p[1] * s]); x.setTransform((b[0] - a[0]) / 1600, (b[1] - a[1]) / 1600, (d[0] - a[0]) / 1000, (d[1] - a[1]) / 1000, a[0], a[1]); x.fillStyle = '#0b0a10'; x.fillRect(0, 0, 1600, 1000); const im = $('.back'); if (im.complete){ x.drawImage(im, 0, 50, 2400, 1500, 0, 0, 1600, 1000); }
    x.fillStyle = '#fff3e6'; x.textAlign = 'center'; x.font = '700 124px "Chiron Hei HK",sans-serif'; x.fillText(SONGS[song].lines[i], 800, 440, 1480); }
  if (phQ){ const s = c.width / VW, [a, b, , d] = phQ.map(p => [p[0] * s, p[1] * s]), im = $('.ph-art'); x.setTransform((b[0] - a[0]) / PHW, (b[1] - a[1]) / PHW, (d[0] - a[0]) / PHH, (d[1] - a[1]) / PHH, a[0], a[1]); x.fillStyle = '#4a2c1b'; x.fillRect(0, 0, PHW, PHH); if (im.complete) x.drawImage(im, 26, 85, 308, 308); } return c; }
// 情境畫面旁邊的真實截圖：點一下放大
const REAL = {groove: ['', '這是情境畫面'], game: ['float', '我浮在你的畫面上，就是這個樣子。字的顏色跟著封面走。'], live: ['stage', '我的舞台，霓虹效果。背景會跟著音樂動。'], phone: ['remote', '你在手機上打開我，看到的就是這樣。'], rain: ['jp', '日文歌我這樣給你看：上面是讀音，下面是翻譯。']}, real = $('#real'), shot = $('#shot');
function showReal(s){ const r = REAL[s]; real.classList.toggle('on', !!r); if (!r) return; real.dataset.s = s; real.classList.toggle('only', !r[0]); real.disabled = !r[0]; $('span', real).textContent = r[0] ? 'Hummi 實際畫面' : r[1]; if (r[0]) $('img', real).src = `/img/real-${r[0]}-s.avif`; }
real.onclick = () => { const r = REAL[real.dataset.s]; $('img', shot).src = `/img/real-${r[0]}.avif`; $('p', shot).textContent = r[1]; shot.showModal(); };
shot.onclick = () => shot.close();
let G, rmode = 'kana'; const mk = (f, ...a) => { try { return f(...a); } catch (e){ console.warn('[site] 3D', e); return null; } };   // 閒下來才準備；先捲到就當場準備
const readyGlass = () => { if (G === undefined){ G = mk(makeGlass, glass, $('.t-rain')); G?.mode(rmode); } };
const gv = $('#gv'), gx = gv.getContext('2d', {alpha: false}); let gkey = '';
function extra(y, now, beat, i){
  if (y > 13) readyGlass();
  const d = ss(2.5, 2.8, y) * (1 - ss(3.95, 4.2, y)), on = d > .01; dive.style.display = on ? '' : 'none'; dive.style.opacity = d;
  const z = y < 3.4 ? 1 + 2.4 * ss(2.1, 2.8, y) : 1 + 1.4 * (1 - ss(3.9, 4.6, y)); if (z > 1.001){ const c = cover(VW > VH ? .5 : .72); reel.style.transformOrigin = `${c[0] + .81 * c[2]}px ${c[1] + .59 * c[3]}px`; reel.style.transform = `scale(${z})`; } else reel.style.transform = '';
  if (on || y > 2 && y < 5){ const j = Math.round(clamp((y - 2.6) / 1.3) * (NG - 1)), f = Frames.get(NA + NN + NP + j, y - (extra.y ?? y)); extra.y = y; if (on && f && gkey !== f[0] + '|' + gv.width){ gkey = f[0] + '|' + gv.width; const c = cover(VW > VH ? .5 : .665), d = gv.width / VW; gx.imageSmoothingQuality = 'high'; gx.drawImage(f[1], c[0] * d, c[1] * d, c[2] * d, c[3] * d); } }
  if (on){ const m = ss(2.98, 3.4, y), a = ss(2.7, 2.85, y); rows.forEach((e, j) => { const k = j - 2, ok = j === 2, w = VW > VH ? 1 : .45; e.style.opacity = a * (ok ? mix(.62, 1, m) : .55 * (1 - ss(.45, 1, m))); e.style.transform = `translate(-50%,-50%) translate(${k * w * 4.5 * (1 - m) * (j % 2 ? -1 : 1)}vw,${k * 10.5 * (1 - m)}svh) scale(${ok ? mix(.62, 1, m) : mix(.62, .5, m)})`; }); }
  show($('.t-grv'), ss(2.85, 3.1, y) * (1 - ss(3.8, 3.98, y))); show($('.t-ph'), ss(13.8, 14.2, y) * (1 - ss(15.15, 15.4, y))); show($('.t-rain'), ss(16.35, 16.7, y) * (1 - ss(17.55, 17.8, y))); show($('.t-get'), ss(18, 18.4, y));
  ph.style.pointerEvents = y > 14 && y < 15.2 ? 'auto' : 'none';
  const g = ss(15.95, 16.2, y); glass.style.display = g > 0 ? '' : 'none'; glass.style.opacity = g; if (g > 0 && G){ const key = [lastDraw, song, i].join('|'); G.draw(now, {fog: ss(16, 16.55, y) * (1 - ss(17.65, 18.2, y)), write: ss(16.4, 16.6, y) * (1 - ss(17.5, 17.75, y)), src: key === extra.k ? snap.c : snap(i), key, VW, VH}); extra.k = key; }
}
function stage(y, Y0){
  show($('.t-top'), 1 - ss(.12, .5, y)); show($('.t-lyr'), ss(1.2, 1.55, y) * (1 - ss(2.1, 2.3, Y0))); $('.shade').style.opacity = Math.max(1 - ss(.2, .6, y), ss(1, 1.5, y) * (1 - ss(2.1, 2.3, Y0)), ss(18, 18.4, Y0) * .8, VW > VH ? 0 : ss(13.6, 14.1, Y0) * (1 - ss(15.15, 15.5, Y0)));
  deckEl.style.opacity = deckOK ? 1 - ss(.02, .1, y) : 0; deckEl.style.visibility = y > .12 ? 'hidden' : '';
  // 主視窗縮進膠囊
  const s = ss(4.45, 4.95, y), g = clamp((y - Y.game[0]) / (Y.game[1] - Y.game[0])), sl = clamp((y - Y.sty[0]) / (Y.sty[1] - Y.sty[0])), li = clamp((y - Y.live[0]) / (Y.live[1] - Y.live[0]));
  layCap.classList.toggle('on', y < 6.05); layGame.classList.toggle('on', g > 0 && sl < 1); laySty.classList.toggle('on', sl > 0 && li < 1); layLive.classList.toggle('on', li > 0);
  win.style.transform = `translate(-50%,${mix(-50, 0, s)}%) translateY(${mix(0, -VH / 2 + 14, s)}px) scale(${mix(1, .3, s)},${mix(1, .07, s)})`; win.style.opacity = 1 - ss(.72, 1, s); $('.l-cap .copy').style.opacity = ss(4.7, 5, y);
  const e = 1 - (1 - g) ** 3; layGame.style.clipPath = g < 1 ? `inset(${mix(50, 0, e)}% ${mix(50, 0, e)}% round ${mix(24, 0, e)}px)` : ''; $('.l-game .copy').style.opacity = fl.style.opacity = ss(.7, 1, g) * (1 - ss(.1, .5, sl));
  slats.forEach((b, i) => { const k = 1 - (1 - clamp(sl * 1.8 - i * .2)) ** 3, o = clamp(li * 1.8 - (4 - i) * .2) ** 2; b.style.transform = `translateY(${(1 - k) * 100 - o * 100}%)`; });
  { const o = ss(.75, 1, sl) * (1 - ss(0, .2, li)); laySty.style.setProperty('--s', o); $('.l-sty .copy').style.opacity = o; }
  st.style.opacity = $('.l-live .copy').style.opacity = $('.chat').style.opacity = ss(.4, .9, li); $$('.l-live .copy, .chat').forEach(x => x.style.opacity = Math.min(x.style.opacity, 1 - ss(9.7, 9.9, y)));
  const hold = y > 4.85 && y < Y.game[0]; if (hold !== capHold){ capHold = hold; cap.classList.toggle('big', hold); open(cap.matches(':hover')); }
  const S = Y0 < 1 ? 'top' : Y0 < 2.4 ? 'lyrics' : Y0 < 4.6 ? 'groove' : y < 5.7 ? 'capsule' : y < 7.2 ? 'game' : y < 8.7 ? 'styles' : Y0 < 12.4 ? 'live' : Y0 < 15.7 ? 'phone' : Y0 < 17.8 ? 'rain' : 'get'; if (S !== scene){ scene = S; $$('.go a').forEach(a => a.classList.toggle('at', a.hash === '#' + S)); showReal(S); }
}
function size(){ VW = innerWidth; VH = $('.view').clientHeight; const d = Math.min(devicePixelRatio, 2); reel.width = VW * d; reel.height = VH * d; gv.width = VW * d; gv.height = VH * d; gkey = ''; lastDraw = ''; readDeck(); }
function readDeck(){ const v = window.hummiDeckStats?._s()?.camera?.view; deckRect = v?.enabled ? [-v.offsetX, 0, v.fullWidth, 0] : null; if (deckRect){ const h = v.fullWidth * 2 / 3; deckRect[1] = -v.offsetY + v.fullHeight / 2 - h / 2; deckRect[3] = h; } }
addEventListener('resize', () => setTimeout(size, 60));

// ───── 每一格 ─────
big.innerHTML = '<ol></ol>';
function loadSong(){ const S = SONGS[song]; document.documentElement.style.setProperty('--accent', S.accent); $$('.cv').forEach(i => i.src = S.art); $('#cover').src = S.art; deckEl.style.color = S.accent; $('.ti').textContent = S.title; $('.t1').textContent = fmt(DUR);
  $('ol', big).replaceChildren(...S.lines.map((t, i) => { const li = document.createElement('li'), b = document.createElement('button'); b.textContent = t; b.onclick = () => { seek(i * LINE - offset); if (!playing) toggle(); }; li.append(b); return li; })); drawn = -1; paint(); }
function paint(){ root.classList.toggle('playing', playing); deckEl.classList.toggle('paused', !playing); }
function drawLine(i){ const L = SONGS[song].lines; ln.textContent = L[i]; $('b', fl).textContent = L[i]; $('span', fl).textContent = L[i + 1] || '';
  const li = $$('li', big); li.forEach((e, j) => e.classList.toggle('on', j === i)); const e = li[i]; if (e) $('ol', big).style.transform = `translateY(${-(e.offsetTop + e.offsetHeight / 2)}px)`;
  st.replaceChildren(...[...L[i]].map((c, j) => { const s = document.createElement('span'); s.textContent = c; s.style.setProperty('--i', j); return s; })); }
let sea = null; try { sea = makeSea(layGame); } catch (e){ console.warn('[site] 海面', e); }
function loop(now){
  const dt = Math.min(.1, (now - lastT) / 1000), p = pos(), i = lineNow(); if (playing && p >= DUR) skip(1); if (playing) heard += dt; lastT = now;
  const ty = clamp(-film.getBoundingClientRect().top / VH, 0, END), d = ty - ys; ys = calm || Math.abs(d) < .0006 ? ty : ys + d * (1 - Math.exp(-dt * 11));
  const yr = room(ys), beat = playing && !calm ? (1 - (p % BEAT) / BEAT) ** 3 : 0; camera(yr, d, ys); stage(yr, ys); extra(ys, now, beat, i); if (scene === 'phone') phone(p);
  if (i !== drawn || song !== drawnSong){ drawn = i; drawnSong = song; drawLine(i); }
  if (scene === 'lyrics') $('.on button', big)?.style.setProperty('--p', `${clamp(((p + offset) % LINE) / (LINE * .72)) * 104}%`);
  if (cap.classList.contains('open')){ if (!seekEl.matches(':active')) seekEl.value = p / DUR * 1000; seekEl.style.setProperty('--p', p / DUR * 100 + '%'); $('.t0').textContent = fmt(p); $('.heard b').textContent = `${heard / 60 | 0} 分 ${heard % 60 | 0} 秒`; }
  if (layLive.classList.contains('on')) layLive.style.setProperty('--b', beat.toFixed(2)); if (sea && layGame.classList.contains('on') && !(calm && sea.once)){ sea(now, beat); sea.once = 1; }
  requestAnimationFrame(loop);
}
// 方向鍵：直接走到下一站
const STOP = [0, 1.8, 3.5, 6.65, 8, 9.5, 11, 14.65, 17.1, 18.5]; let go = 0;
const glide = y1 => { const y0 = scrollY / VH, t0 = performance.now(), T = clamp(Math.abs(y1 - y0) * 620, 700, 2600), id = ++go; const f = n => { if (id !== go) return; const k = clamp((n - t0) / T), e = k < .5 ? 4 * k ** 3 : 1 - (-2 * k + 2) ** 3 / 2; scrollTo(0, mix(y0, y1, e) * VH); if (k < 1) requestAnimationFrame(f); }; calm ? scrollTo(0, y1 * VH) : requestAnimationFrame(f); };
['wheel', 'touchstart', 'pointerdown'].forEach(n => addEventListener(n, () => go++, {passive: true, capture: true}));
const PLACE = {top: 0, lyrics: 1.8, groove: 3.5, capsule: 6.65, game: 8, styles: 9.5, live: 11, phone: 14.65, rain: 17.1, get: END}, goTo = id => id in PLACE ? glide(PLACE[id]) : document.getElementById(id)?.scrollIntoView({behavior: 'smooth'});
$$('a[href^="#"]').forEach(a => a.addEventListener('click', e => { e.preventDefault(); goTo(a.hash.slice(1)); }));
addEventListener('keydown', e => { if (e.target.closest('input,#float,summary') || e.ctrlKey || e.altKey || e.metaKey) return; const d = {ArrowDown: 1, PageDown: 1, ArrowUp: -1, PageUp: -1}[e.key], y = scrollY / VH; if (!d || (y > END - .05 && (d > 0 || y > END + .2))) return;
  const n = d > 0 ? STOP.find(s => s > y + .05) : STOP.findLast(s => s < y - .05); if (n !== undefined){ e.preventDefault(); glide(n); } });

// ───── 膠囊 ─────
let shutT = 0, pg = 0; const pgs = $$('.pg'), dots = $$('.dots button');
const open = v => { v = v || capHold; cap.classList.toggle('open', v); $('.cap-line').setAttribute('aria-expanded', v); if (!v) turn(0); };
const turn = n => { n = (n + 4) % 4; pgs.forEach((e, i) => { e.classList.toggle('on', i === n); e.classList.toggle('was', i < n); }); dots.forEach((e, i) => e.classList.toggle('on', i === n)); pg = n; };
cap.addEventListener('pointerenter', e => { if (e.pointerType === 'mouse'){ clearTimeout(shutT); open(true); } });
cap.addEventListener('pointerleave', e => { if (e.pointerType === 'mouse') shutT = setTimeout(() => open(false), 260); });
$('.cap-line').onclick = () => open(true);
cap.addEventListener('focusout', e => { if (!cap.contains(e.relatedTarget) && !cap.matches(':hover')) open(false); });
addEventListener('pointerdown', e => { if (!cap.contains(e.target)) open(false); });
dots.forEach((d, i) => d.onclick = () => turn(i));
$$('[data-act]').forEach(b => b.onclick = () => b.dataset.act === 'snd' ? sound(!Snd.on) : b.dataset.act === 'play' ? toggle() : skip(b.dataset.act === 'next' ? 1 : -1));
seekEl.oninput = () => seek(seekEl.value / 1000 * DUR);
$$('.go a').forEach(a => a.addEventListener('click', () => { if (matchMedia('(hover:none)').matches) setTimeout(() => open(false), 50); }));
{ let x0 = null, wheelAt = 0; const box = $('.pages');   // 左右滑換頁
  box.addEventListener('pointerdown', e => { if (!e.target.closest('input,button')) x0 = e.clientX; });
  addEventListener('pointerup', e => { if (x0 !== null && Math.abs(e.clientX - x0) > 30) turn(pg + (e.clientX < x0 ? 1 : -1)); x0 = null; });
  cap.addEventListener('wheel', e => { if (Math.abs(e.deltaX) > Math.abs(e.deltaY)){ e.preventDefault(); if (performance.now() - wheelAt > 450 && Math.abs(e.deltaX) > 12){ wheelAt = performance.now(); turn(pg + Math.sign(e.deltaX)); } } }, {passive: false}); }
function clock(){ const d = new Date(); $('.clk b').textContent = d.toLocaleTimeString('zh-TW', {hour: '2-digit', minute: '2-digit', hour12: false}); $('.clk span').textContent = d.toLocaleDateString('zh-TW', {month: 'long', day: 'numeric', weekday: 'long'});
  const y = d.getFullYear(), m = d.getMonth(), f = new Date(y, m, 1).getDay(), n = new Date(y, m + 1, 0).getDate(), c = $('.cal'); c.innerHTML = [...'日一二三四五六'].map(x => `<i>${x}</i>`).join('') + '<span></span>'.repeat(f) + Array.from({length: n}, (_, i) => `<span${i + 1 === d.getDate() ? ' class="td"' : ''}>${i + 1}</span>`).join(''); }
clock(); setInterval(clock, 10000);

// ───── 歌詞快慢 ─────
const off = $('#off'); const setOff = () => { offset = off.value / 10; off.style.setProperty('--p', (+off.value + 20) / 40 * 100 + '%'); $('output').textContent = offset ? `${offset > 0 ? '提早' : '延後'} ${Math.abs(offset).toFixed(1)} 秒` : '剛好'; }; off.oninput = setOff; setOff();

{ let s = null; const box = fl.parentElement, put = (x, y) => { fl.style.left = Math.max(12, Math.min(88, x)) + '%'; fl.style.top = Math.max(14, Math.min(92, y)) + '%'; };
  fl.onpointerdown = e => { fl.setPointerCapture(e.pointerId); fl.classList.add('drag'); s = {x: e.clientX, y: e.clientY, l: parseFloat(fl.style.left || 50), t: parseFloat(fl.style.top || 30)}; };
  fl.onpointermove = e => { if (s) put(s.l + (e.clientX - s.x) / box.clientWidth * 100, s.t + (e.clientY - s.y) / box.clientHeight * 100); };
  fl.onpointerup = fl.onpointercancel = () => { s = null; fl.classList.remove('drag'); };
  fl.onkeydown = e => { const k = {ArrowLeft: [-3, 0], ArrowRight: [3, 0], ArrowUp: [0, -3], ArrowDown: [0, 3]}[e.key]; if (k){ e.preventDefault(); e.stopPropagation(); put(parseFloat(fl.style.left || 50) + k[0], parseFloat(fl.style.top || 30) + k[1]); } }; }

// ───── 風格：點一個就展開 ─────
slats.forEach(b => { const f = () => slats.forEach(x => x.classList.toggle('on', x === b)); b.onclick = f; b.onpointerenter = e => { if (e.pointerType === 'mouse') f(); }; });

// ───── 桌上的手機、窗上的字 ─────
const five = ['[00:12.00] 唱到哪裡它跟到哪裡', '唱到哪里，它跟到哪里', '唱到哪裡，它跟到哪裡', '唱到那裡 它跟到那裡', '唱到哪裡，它跟到…']; rows.forEach((e, i) => e.textContent = five[i]);
const phSeek = $('.ph-seek'), phOl = $('.ph-l ol'), phT = $('.ph-t'), phTabs = $$('#ph nav button'), phP = $$('.ph-p'), phVol = $('.ph-vol input'); let phLine = -1, phSong = -1;
phTabs.forEach((b, i) => b.onclick = () => { phTabs.forEach((x, j) => x.classList.toggle('on', i === j)); phP.forEach((x, j) => x.classList.toggle('on', i === j)); });
phSeek.oninput = () => seek(phSeek.value / 1000 * DUR); phVol.oninput = () => { vol = phVol.value / 100; phVol.style.setProperty('--p', phVol.value + '%'); if (!Snd.on) sound(true); else Snd.vol(); }; phVol.style.setProperty('--p', '70%');
function phone(p){ const i = lineNow(); if (song !== phSong){ phSong = song; phLine = -1; $('.ti2').textContent = SONGS[song].title; $('.ph-top time').textContent = new Date().toLocaleTimeString('zh-TW', {hour: '2-digit', minute: '2-digit', hour12: false}); phOl.replaceChildren(...SONGS[song].lines.map((t, j) => { const li = document.createElement('li'), b = document.createElement('button'); b.textContent = t; b.onclick = () => { seek(j * LINE - offset); if (!playing) toggle(); }; li.append(b); return li; })); }
  if (i !== phLine){ phLine = i; [...phOl.children].forEach((e, j) => e.className = j === i ? 'on' : ''); } if (!phSeek.matches(':active')) phSeek.value = p / DUR * 1000; phSeek.style.setProperty('--p', p / DUR * 100 + '%'); phT.firstElementChild.textContent = fmt(p); }
$$('.t-rain .fx button').forEach(b => b.onclick = () => { if (b.dataset.r === 'next') return G?.next(); $$('.t-rain .fx button').forEach(x => x.classList.toggle('on', x === b)); G?.mode(rmode = b.dataset.r); });

// ───── 舞台和聊天室 ─────
$$('.l-live .fx button').forEach(b => b.onclick = () => { $$('.l-live .fx button').forEach(x => x.classList.toggle('on', x === b)); st.dataset.fx = b.dataset.fx; drawLine(lineNow()); });
{ const ol = $('.chat ol'), inp = $('.chat input'), say = (who, text, color, bot) => { const li = document.createElement('li'), b = document.createElement('b'); b.textContent = who; b.style.setProperty('--c', color); li.append(b, text); if (bot) li.className = 'bot'; ol.append(li); while (ol.children.length > 9) ol.firstChild.remove(); };
  const TALK = [['阿凱', '這首好舒服', '#9fdcf0'], ['Mori', '副歌要來了', '#ffb48a'], ['小滿', '跟著哼了哈哈', '#c8e6a0'], ['Rin', '字幕也太好看', '#e6b0e0'], ['阿凱', '下一首！', '#9fdcf0'], ['豆漿', '剛下班，來聽歌', '#ffe08a']]; let i = 0;
  const next = () => say(...TALK[i++ % TALK.length]); next(); next(); setInterval(() => { if (scene === 'live' && !document.hidden) next(); }, 3600);
  $('#chat').onsubmit = e => { e.preventDefault(); const v = inp.value.trim(); if (!v) return; say('你', v, '#fff'); inp.value = ''; inp.placeholder = '打 !song 試試';
    if (/^[!！]song$/i.test(v)) setTimeout(() => say('Hummi', `現在播的是「${SONGS[song].title}」`, SONGS[song].accent, true), 450); }; }

// ───── 3D 唱盤：直接用程式裡那一台 (web/deck) ─────
const GO = {'#btn-lyrmenu': 'lyrics', '#btn-stage': 'live', '#btn-queue': 'live', '#btn-devices': 'more', '#btn-settings': 'styles'};
window.deckHost = {pos, dur: () => DUR, playing: () => playing, key: () => SONGS[song].title, seek, toggle, fmt, title: () => SONGS[song].title, artist: () => 'Hummi', lines: () => SONGS[song].lines, synced: () => true, idx: lineNow,
  skip, vol: () => vol, setVol: v => { vol = Math.max(0, Math.min(1, v)); if (!Snd.on) sound(true); else Snd.vol(); }, click: s => goTo(GO[s]), find(){}};
const store = (k, v) => { try { v === undefined ? 0 : localStorage.setItem(k, v); return localStorage.getItem(k); } catch { return null; } };
const setLight = v => { store('deckLight', v); $$('[data-l]').forEach(b => b.classList.toggle('on', b.dataset.l === v)); };
let washT = 0;
$$('[data-l]').forEach(b => b.onclick = () => { const v = b.dataset.l, w = $('.wash'), gen = () => window.hummiDeckStats?._s()?.photo?.gen; if (b.classList.contains('on')) return;
  setLight(v); w.dataset.m = v; w.classList.add('on'); clearInterval(washT); const g = gen(), t = performance.now(); washT = setInterval(() => { if (gen() !== g || performance.now() - t > 9000){ clearInterval(washT); w.classList.remove('on'); } }, 80); });
deckEl.addEventListener('wheel', e => e.stopPropagation(), {capture: true, passive: true});   // 唱盤會把滾輪拿去調音量，這裡留給換頁
async function startDeck(){
  if (innerWidth < 900 || navigator.connection?.saveData || !document.createElement('canvas').getContext('webgl2')){ $$('.light').forEach(e => e.hidden = true); return; }
  setLight('dusk'); store('deckHintN', '9'); store('deckLid', 'open');
  try { const m = await import('/deck/deck.js'); await m.start();
    for (let i = 0; i < 80 && !window.hummiDeckStats?._s()?.photo; i++) await new Promise(r => setTimeout(r, 100));
    await new Promise(r => setTimeout(r, 900)); readDeck(); deckOK = true; lastDraw = ''; let off = false;
    setInterval(() => { const v = ys > .2; if (v !== off){ off = v; window.deckPerf = {game: false, hidden: v}; dispatchEvent(new Event('deckperf')); } if (!v) readDeck(); }, 250);
  } catch (e){ console.warn('[site] 3D 唱盤載入失敗，改看照片', e); }
}

// ───── 最新版本 ─────
fetch(`https://api.github.com/repos/${REPO}/releases/latest`).then(r => r.ok ? r.json() : null).then(r => { const a = r?.assets?.find(x => x.name.endsWith('.exe')); if (!a) return;
  $$('[data-dl]').forEach(e => e.href = a.browser_download_url); $$('[data-size]').forEach(e => e.textContent = Math.round(a.size / 1e6) + ' MB'); $$('[data-ver]').forEach(e => e.textContent = 'Hummi ' + r.tag_name.replace(/^v/, '')); }).catch(() => {});

// 手機裝不了 Windows 程式：按鈕改成把網址傳到電腦
if (matchMedia('(hover:none)').matches && innerWidth < 900) $$('.btn[data-dl]').forEach(b => { b.textContent = '把網址傳到電腦'; b.removeAttribute('data-dl');
  b.onclick = async e => { e.preventDefault(); const url = location.origin + location.pathname; try { if (navigator.share) await navigator.share({title: document.title, url}); else { await navigator.clipboard.writeText(url); b.textContent = '網址複製好了'; } } catch {} }; });

const img = async (u, o) => createImageBitmap(await (await fetch(u)).blob(), o);
size(); ys = clamp(scrollY / VH, 0, END); loadSong(); Frames.first(0); Frames.start(); requestAnimationFrame(loop);
fetch('/film/corners.json').then(r => r.json()).then(async c => { corners = c; if (!small){ hi.a = await img('/film/hi-a.avif'); hi.n = await img('/film/hi-n.avif'); hi.p = await img('/film/hi-p.avif'); } else hi.a = await img('/film/a/043.avif'); const s = c.spin; if (s){ const im = await img('/film/spin.avif'), cut = await Promise.all(Array.from({length: s.n}, (_, i) => createImageBitmap(im, i % 6 * s.w, (i / 6 | 0) * s.h, s.w, s.h))); im.close(); hi.spin = {...s, cut}; }
  document.fonts.load('40px "Zen Kurenaido"', '雨夜歌'); document.fonts.load('40px "Nanum Pen Script"', '창밖'); for (const b of [hi.n, hi.p, hi.a]) if (b) rx.drawImage(b, 0, 0, 1, 1); lastDraw = '';
  setTimeout(() => { sea?.(performance.now(), 0); setTimeout(readyGlass, 2200); $$('#desk img').forEach(i => i.decode().catch(() => {})); }, 2500);   /* 先暖好，第一次捲到才不會頓 */ }).catch(e => console.warn('[site]', e));
if (location.hash) setTimeout(() => scrollTo(0, (PLACE[location.hash.slice(1)] ?? 0) * VH), 60);
startDeck();
