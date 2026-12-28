// Hummi 介紹頁。整頁共用一首歌：唱盤、膠囊、歌詞、浮動歌詞、舞台都看同一個播放位置。
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
const REPO = '42102718/NowPlayingLyrics';

// ───── 歌 (詞曲都是自己寫的)：64 拍、16 小節、48 秒，一句兩小節 ─────
const DUR = 48, BEAT = .75, LINE = 6;
const SONGS = [
  {title: '跟著哼', art: '/img/cover-a.svg', accent: '#ffb48a',
   lines: ['把今天放在唱盤上', '針一落下，字就亮了', '唱到哪裡，它跟到哪裡', '漏掉的那句，它替你記', '窗外慢慢暗下來', '檯燈自己打開', '不會唱也沒有關係', '你先跟著哼'],
   chords: [[41, 57, 60, 64], [40, 55, 59, 62], [38, 57, 60, 65], [36, 55, 59, 64]],
   tune: [[[0, 1.5, 72], [1.5, .5, 74], [2, 2, 76], [5, 1, 74], [6, 1.6, 71]], [[0, 1, 69], [1, 1, 72], [2, 2.5, 74], [5, .5, 72], [5.5, 2, 67]],
          [[0, 1, 76], [1, 1, 79], [2, 1.5, 76], [4, 1, 74], [5, 2.4, 72]], [[0, .5, 74], [.5, 1.5, 76], [2, 1, 72], [3, 1, 69], [4, 3, 67]]]},
  {title: '晚一點再睡', art: '/img/cover-b.svg', accent: '#9fdcf0',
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

// ───── 每一格：只更新看得到的那頁 ─────
const cap = $('#cap'), ln = $('.ln', cap), big = $('#big'), st = $('#st'), fl = $('#float'), seekEl = $('.seek input'), root = document.body;
let scene = 'top', drawn = -1, drawnSong = -1, heard = 0, lastT = performance.now();
big.innerHTML = '<ol></ol>';
function loadSong(){ const S = SONGS[song]; document.documentElement.style.setProperty('--accent', S.accent); $$('.cv').forEach(i => i.src = S.art); $('#cover').src = S.art; $('#cover-wrap').style.color = S.accent;
  $('.ti').textContent = S.title; $('.t1').textContent = fmt(DUR);
  $('ol', big).replaceChildren(...S.lines.map((t, i) => { const li = document.createElement('li'), b = document.createElement('button'); b.textContent = t; b.onclick = () => { seek(i * LINE - offset); if (!playing) toggle(); }; li.append(b); return li; }));
  drawn = -1; paint(); }
function paint(){ root.classList.toggle('playing', playing); $('#cover-wrap').classList.toggle('paused', !playing); }
function drawLine(i){ const L = SONGS[song].lines; ln.textContent = L[i]; $('b', fl).textContent = L[i]; $('span', fl).textContent = L[i + 1] || '';
  const li = $$('li', big); li.forEach((e, j) => e.classList.toggle('on', j === i)); const e = li[i]; if (e) $('ol', big).style.transform = `translateY(${-(e.offsetTop + e.offsetHeight / 2)}px)`;
  st.replaceChildren(...[...L[i]].map((c, j) => { const s = document.createElement('span'); s.textContent = c; s.style.setProperty('--i', j); return s; })); }
function loop(now){
  const p = pos(), i = lineNow(); if (playing && p >= DUR) skip(1);
  if (playing) heard += Math.min(.5, (now - lastT) / 1000); lastT = now;
  if (i !== drawn || song !== drawnSong){ drawn = i; drawnSong = song; drawLine(i); }
  if (scene === 'lyrics'){ const b = $('.on button', big); b?.style.setProperty('--p', `${Math.min(103, Math.max(0, ((p + offset) % LINE) / (LINE * .72) * 103))}%`); }
  if (cap.classList.contains('open')){ if (!seekEl.matches(':active')) seekEl.value = p / DUR * 1000; seekEl.style.setProperty('--p', p / DUR * 100 + '%'); $('.t0').textContent = fmt(p); $('.heard b').textContent = `${heard / 60 | 0} 分 ${heard % 60 | 0} 秒`; }
  const beat = playing && !calm ? (1 - (p % BEAT) / BEAT) ** 3 : 0;
  if (scene === 'live') $('.ring').style.setProperty('--b', beat); else if (scene === 'get') $('.g-ic').style.setProperty('--b', beat); else if (scene === 'game') Game.frame(now, beat);
  requestAnimationFrame(loop);
}

// ───── 膠囊 ─────
let shutT = 0, pg = 0; const pgs = $$('.pg'), dots = $$('.dots button');
const open = v => { v = v || scene === 'capsule'; cap.classList.toggle('open', v); $('.cap-line').setAttribute('aria-expanded', v); if (!v) turn(0); };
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

// ───── 遊戲：開飛機撿光點，每顆都是音階裡的一個音 ─────
const Game = (() => {
  const cv = $('#sky'), g = cv.getContext('2d'), box = cv.parentElement; let W = 0, H = 0, d = 1, t = 0, last = 0, px = 0, py = 0, tx = 0, ty = 0, man = false, n = 0, step = 0, orbs = [], bits = [], trail = [];
  const NOTES = [72, 74, 76, 79, 81, 84, 81, 79, 76, 74];
  const size = () => { d = Math.min(2, devicePixelRatio); W = box.clientWidth; H = box.clientHeight; cv.width = W * d; cv.height = H * d; if (!px){ px = W * .3; py = H * .5; } };
  new ResizeObserver(size).observe(box);
  box.addEventListener('pointermove', e => { const r = box.getBoundingClientRect(); tx = e.clientX - r.left; ty = e.clientY - r.top; man = true; });
  box.addEventListener('pointerleave', () => man = false);
  const hill = (k, x) => Math.sin(x * .0021 * k + k * 3) * 46 + Math.sin(x * .0053 * k + k) * 20;
  const frame = (now, beat) => {
    const dt = Math.min(.05, (now - last) / 1000 || .016); last = now; if (!calm) t += dt; if (!W) return;
    if (!man){ tx = W * (.4 + .16 * Math.sin(t * .5)); ty = H * (.38 + .1 * Math.sin(t * .9)); }
    const ox = px, oy = py; px += (tx - px) * (1 - Math.exp(-dt * 7)); py += (ty - py) * (1 - Math.exp(-dt * 7));
    g.setTransform(d, 0, 0, d, 0, 0); const s = g.createLinearGradient(0, 0, 0, H); s.addColorStop(0, '#f3b288'); s.addColorStop(.45, '#d9718080'.slice(0, 7)); s.addColorStop(1, '#6a4a8c'); g.fillStyle = s; g.fillRect(0, 0, W, H);
    g.fillStyle = '#ffe0a8'; g.beginPath(); g.arc(W * .74, H * .36, H * .15 * (1 + beat * .025), 0, 7); g.fill();
    ['#b35a7f', '#7e4478', '#52315f', '#2b1a40'].forEach((c, k) => { const sp = [14, 34, 76, 170][k], y0 = H * [.66, .74, .83, .93][k]; g.fillStyle = c; g.beginPath(); g.moveTo(0, H); for (let x = 0; x <= W + 12; x += 12) g.lineTo(x, y0 + hill(k + 1, x + t * sp) * (.7 + k * .18)); g.lineTo(W, H); g.fill(); });
    if (orbs.length < 7 && Math.random() < dt * 1.9) orbs.push({x: W + 30, y: H * (.2 + Math.random() * .5), v: 120 + Math.random() * 90, r: 9 + Math.random() * 5, a: Math.random() * 6});
    for (const o of orbs){ if (!calm) o.x -= o.v * dt; const y = o.y + Math.sin(t * 2 + o.a) * 12, r = o.r * (1 + beat * .18); g.fillStyle = '#fff3c955'; g.beginPath(); g.arc(o.x, y, r * 2, 0, 7); g.fill(); g.fillStyle = '#fff6d8'; g.beginPath(); g.arc(o.x, y, r, 0, 7); g.fill();
      if (Math.hypot(o.x - px, y - py) < o.r + 30){ o.hit = 1; n++; $('.score').textContent = `撿到 ${n} 顆`; Snd.pluck(NOTES[step++ % NOTES.length]); for (let j = 0; j < 14; j++){ const a = j / 14 * 6.283, v = 90 + Math.random() * 170; bits.push({x: o.x, y, vx: Math.cos(a) * v, vy: Math.sin(a) * v, l: 1}); } } }
    orbs = orbs.filter(o => !o.hit && o.x > -40);
    for (const b of bits){ b.x += b.vx * dt; b.y += b.vy * dt; b.vx *= .96; b.vy *= .96; b.l -= dt * 1.7; g.globalAlpha = Math.max(0, b.l); g.fillStyle = '#fff3c9'; g.beginPath(); g.arc(b.x, b.y, 4 * b.l + .5, 0, 7); g.fill(); } g.globalAlpha = 1; bits = bits.filter(b => b.l > 0);
    trail.push([px - 22, py + 3]); if (trail.length > 38) trail.shift(); trail.forEach(p => p[0] -= 190 * dt);
    g.lineCap = 'round'; for (let i = 1; i < trail.length; i++){ g.strokeStyle = `rgba(255,255,255,${i / trail.length * .6})`; g.lineWidth = i / trail.length * 4; g.beginPath(); g.moveTo(...trail[i - 1]); g.lineTo(...trail[i]); g.stroke(); }
    g.save(); g.translate(px, py); g.rotate(Math.max(-.6, Math.min(.6, (py - oy) * .05))); g.scale(1.25, 1.25 * (1 - Math.min(.35, Math.abs(py - oy) * .03)));   // 紙飛機
    g.fillStyle = '#fff'; g.beginPath(); g.moveTo(34, 0); g.lineTo(-26, -20); g.lineTo(-14, 0); g.fill(); g.fillStyle = '#d9cbe6'; g.beginPath(); g.moveTo(34, 0); g.lineTo(-14, 0); g.lineTo(-22, 15); g.fill(); g.fillStyle = '#a58fc0'; g.beginPath(); g.moveTo(34, 0); g.lineTo(-14, 0); g.lineTo(-12, 9); g.fill(); g.restore();
  };
  return {frame};
})();
{ let s = null; const box = fl.parentElement, put = (x, y) => { fl.style.left = Math.max(12, Math.min(88, x)) + '%'; fl.style.top = Math.max(14, Math.min(92, y)) + '%'; };
  fl.onpointerdown = e => { fl.setPointerCapture(e.pointerId); fl.classList.add('drag'); s = {x: e.clientX, y: e.clientY, l: parseFloat(fl.style.left || 50), t: parseFloat(fl.style.top || 66)}; };
  fl.onpointermove = e => { if (s) put(s.l + (e.clientX - s.x) / box.clientWidth * 100, s.t + (e.clientY - s.y) / box.clientHeight * 100); };
  fl.onpointerup = fl.onpointercancel = () => { s = null; fl.classList.remove('drag'); };
  fl.onkeydown = e => { const k = {ArrowLeft: [-3, 0], ArrowRight: [3, 0], ArrowUp: [0, -3], ArrowDown: [0, 3]}[e.key]; if (k){ e.preventDefault(); e.stopPropagation(); put(parseFloat(fl.style.left || 50) + k[0], parseFloat(fl.style.top || 66) + k[1]); } }; }

// ───── 風格：從按下去的地方化開 ─────
{ const [under, top] = $$('.win img'), sc = $('.s-sty'), C = {hummi: ['#4b2434', '#fff'], deck: ['#3a1d10', '#fff'], light: ['#f0cfd6', '#2a1826'], ink: ['#d9d5c9', '#191817'], mono: ['#1b1c1f', '#fff']};
  let cur = 'hummi', T = 0;
  const pick = s => { if (s === cur) return; cur = s; const b = $(`[data-s=${s}]`), r = b.getBoundingClientRect(), w = top.parentElement.getBoundingClientRect(); $$('[data-s]').forEach(x => x.classList.toggle('on', x === b));
    clearTimeout(T); under.src = top.src; top.classList.remove('go'); top.src = `/img/style-${s}.avif`; top.style.setProperty('--x', (r.left + r.width / 2 - w.left) / w.width * 100 + '%');
    top.decode().catch(() => {}).then(() => { if (cur !== s) return; void top.offsetWidth; top.classList.add('go'); sc.style.setProperty('--bg', C[s][0]); sc.style.setProperty('--fg', C[s][1]); }); };
  $('[data-s=hummi]').classList.add('on'); top.classList.add('go'); $$('[data-s]').forEach(b => b.onclick = () => pick(b.dataset.s));
  const pre = () => ['deck', 'light', 'ink', 'mono'].forEach(s => { new Image().src = `/img/style-${s}.avif`; }); window.requestIdleCallback ? requestIdleCallback(pre) : setTimeout(pre, 2000);
}

// ───── 舞台和聊天室 ─────
$$('.fx button').forEach(b => b.onclick = () => { $$('.fx button').forEach(x => x.classList.toggle('on', x === b)); st.dataset.fx = b.dataset.fx; drawLine(lineNow()); });
{ const ol = $('.chat ol'), inp = $('.chat input'), say = (who, text, color, bot) => { const li = document.createElement('li'), b = document.createElement('b'); b.textContent = who; b.style.setProperty('--c', color); li.append(b, text); if (bot) li.className = 'bot'; ol.append(li); while (ol.children.length > 9) ol.firstChild.remove(); };
  const TALK = [['阿凱', '這首好舒服', '#9fdcf0'], ['Mori', '副歌要來了', '#ffb48a'], ['小滿', '跟著哼了哈哈', '#c8e6a0'], ['Rin', '字幕也太好看', '#e6b0e0'], ['阿凱', '下一首！', '#9fdcf0'], ['豆漿', '剛下班，來聽歌', '#ffe08a']]; let i = 0;
  const next = () => say(...TALK[i++ % TALK.length]); next(); next(); setInterval(() => { if (scene === 'live' && !document.hidden) next(); }, 3600);
  $('#chat').onsubmit = e => { e.preventDefault(); const v = inp.value.trim(); if (!v) return; say('你', v, '#fff'); inp.value = ''; inp.placeholder = '打 !song 試試';
    if (/^[!！]song$/i.test(v)) setTimeout(() => say('Hummi', `現在播的是「${SONGS[song].title}」`, SONGS[song].accent, true), 450); }; }

// ───── 換頁 ─────
const slots = $$('.slot');
const io = new IntersectionObserver(es => { for (const e of es) if (e.isIntersecting){ scene = e.target.id; cap.classList.toggle('big', scene === 'capsule'); open(cap.matches(':hover')); $$('.go a').forEach(a => a.classList.toggle('at', a.hash === '#' + scene));
  if (scene === 'live') drawLine(lineNow()); } }, {rootMargin: '-50% 0px -49% 0px'});
slots.forEach(s => io.observe(s));
addEventListener('keydown', e => { if (e.target.closest('input,#float,summary') || e.ctrlKey || e.altKey || e.metaKey || innerWidth < 900) return;
  const i = slots.findIndex(s => s.id === scene), d = {ArrowDown: 1, PageDown: 1, ArrowUp: -1, PageUp: -1}[e.key]; if (d && slots[i + d]){ e.preventDefault(); slots[i + d].scrollIntoView(); } });

// ───── 3D 唱盤：直接用程式裡那一台 (web/deck) ─────
const GO = {'#btn-lyrmenu': 'lyrics', '#btn-stage': 'live', '#btn-queue': 'live', '#btn-devices': 'more', '#btn-settings': 'styles'};
window.deckHost = {pos, dur: () => DUR, playing: () => playing, key: () => SONGS[song].title, seek, toggle, fmt, title: () => SONGS[song].title, artist: () => 'Hummi', lines: () => SONGS[song].lines, synced: () => true, idx: lineNow,
  skip, vol: () => vol, setVol: v => { vol = Math.max(0, Math.min(1, v)); if (!Snd.on) sound(true); else Snd.vol(); }, click: s => document.getElementById(GO[s])?.scrollIntoView(), find(){}};
const store = (k, v) => { try { v === undefined ? 0 : localStorage.setItem(k, v); return localStorage.getItem(k); } catch { return null; } };
const setLight = v => { store('deckLight', v); $$('[data-l]').forEach(b => b.classList.toggle('on', b.dataset.l === v)); };
let washT = 0;
$$('[data-l]').forEach(b => b.onclick = () => { const v = b.dataset.l, w = $('.wash'), gen = () => window.hummiDeckStats?._s()?.photo?.gen; if (b.classList.contains('on')) return;
  setLight(v); w.dataset.m = v; w.classList.add('on'); clearInterval(washT); const g = gen(), t = performance.now(); washT = setInterval(() => { if (gen() !== g || performance.now() - t > 9000){ clearInterval(washT); w.classList.remove('on'); } }, 80); });
$('#top .scene').addEventListener('wheel', e => e.stopPropagation(), {capture: true, passive: true});   // 唱盤會把滾輪拿去調音量，這裡留給換頁
async function startDeck(){
  if (innerWidth < 900 || navigator.connection?.saveData || !document.createElement('canvas').getContext('webgl2')){ $$('.light,.try').forEach(e => e.hidden = true); return; }
  setLight('dusk'); store('deckHintN', '9'); store('deckLid', 'open');
  try { const m = await import('/deck/deck.js'); await m.start();
    for (let i = 0; i < 80 && !window.hummiDeckStats?._s()?.photo; i++) await new Promise(r => setTimeout(r, 100));
    await new Promise(r => setTimeout(r, 1500)); $('#cover-wrap').classList.add('ready'); setTimeout(() => $('.poster').style.visibility = 'hidden', 1200);
    const see = new IntersectionObserver(es => { const v = es.at(-1).isIntersecting; window.deckPerf = {game: false, hidden: !v}; dispatchEvent(new Event('deckperf')); }, {threshold: .02}); see.observe($('#top'));
  } catch (e){ console.warn('[site] 3D 唱盤載入失敗，改看照片', e); }
}

// ───── 最新版本 ─────
fetch(`https://api.github.com/repos/${REPO}/releases/latest`).then(r => r.ok ? r.json() : null).then(r => { const a = r?.assets?.find(x => x.name.endsWith('.exe')); if (!a) return;
  $$('[data-dl]').forEach(e => e.href = a.browser_download_url); $$('[data-size]').forEach(e => e.textContent = Math.round(a.size / 1e6) + ' MB'); $$('[data-ver]').forEach(e => e.textContent = 'Hummi ' + r.tag_name.replace(/^v/, '')); }).catch(() => {});

// 手機裝不了 Windows 程式：按鈕改成把網址傳到電腦
if (matchMedia('(hover:none)').matches && innerWidth < 900) $$('.btn[data-dl]').forEach(b => { b.textContent = '把網址傳到電腦'; b.removeAttribute('data-dl');
  b.onclick = async e => { e.preventDefault(); const url = location.origin + location.pathname; try { if (navigator.share) await navigator.share({title: document.title, url}); else { await navigator.clipboard.writeText(url); b.textContent = '網址複製好了'; } } catch {} }; });

loadSong(); requestAnimationFrame(loop); startDeck();
