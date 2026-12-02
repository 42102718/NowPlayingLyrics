/* 按一下對齊：主視窗、直播看板、舞台共用。
 * 打開後列出前後幾句歌詞 → 聽到哪一句「開始唱」就點那一句 (或按它的數字鍵)，整首歌詞跟著對好，下次播這首也記得。
 * 伺服器算好後會把新的歌詞時間送給所有畫面 (浮動歌詞、膠囊也一起)。
 *
 * Align.init({send, pos, offset, toast})
 *   send(msg)    送給伺服器
 *   pos()        這個畫面上現在的播放位置 (秒，不含歌詞偏移)
 *   offset()     全部歌曲共用的歌詞偏移
 *   toast        要不要顯示「已對齊」的提示 (OBS 裡的舞台不要)
 * Align.lyrics(m) 收到歌詞；Align.msg(m) 收到 {type:'aligned'}；Align.track(id) 換歌
 * Align.open() / Align.toggle() / Align.tap(index)
 * Align.nudge(d)  這首整個提早 (d < 0) / 延後 0.25 秒 (方向鍵 ← →；所有畫面一樣) */
(function () {
  const css = `
.hal-panel{position:fixed;left:50%;bottom:24px;transform:translate(-50%,12px);width:min(480px,calc(100vw - 32px));max-height:calc(100vh - 48px);
  display:flex;flex-direction:column;background:rgba(22,22,30,.96);color:#f3f3f7;border:1px solid rgba(255,255,255,.12);border-radius:16px;
  box-shadow:0 18px 50px rgba(0,0,0,.45);font:500 14px/1.4 "Segoe UI","Microsoft JhengHei UI","Microsoft JhengHei",system-ui,sans-serif;
  z-index:2147483000;opacity:0;pointer-events:none;transition:opacity .18s,transform .18s;-webkit-backdrop-filter:blur(18px);backdrop-filter:blur(18px)}
.hal-panel.open{opacity:1;pointer-events:auto;transform:translate(-50%,0)}
.hal-hd{display:flex;align-items:center;gap:8px;padding:14px 16px 4px}
.hal-hd b{font-size:15px;font-weight:700;flex:1}
.hal-x{width:28px;height:28px;border:0;border-radius:8px;background:transparent;color:inherit;font-size:16px;cursor:pointer;opacity:.7}
.hal-x:hover{background:rgba(255,255,255,.1);opacity:1}
.hal-hint{padding:0 16px 10px;color:rgba(243,243,247,.66);font-size:12.5px}
.hal-list{overflow-y:auto;padding:0 10px;display:flex;flex-direction:column;gap:4px}
.hal-row{display:flex;align-items:center;gap:10px;width:100%;text-align:left;border:1px solid transparent;border-radius:10px;padding:9px 10px;
  background:rgba(255,255,255,.04);color:inherit;font:inherit;cursor:pointer;transition:background .12s,border-color .12s}
.hal-row:hover,.hal-row:focus-visible{background:rgba(255,255,255,.1);border-color:rgba(255,255,255,.18);outline:none}
.hal-row:active{background:rgba(139,116,255,.35)}
.hal-row .k{flex:none;width:22px;height:22px;border-radius:6px;background:rgba(255,255,255,.1);display:grid;place-items:center;font-size:12px;font-weight:700;font-variant-numeric:tabular-nums}
.hal-row .x{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.hal-row.past .x{opacity:.55}
.hal-row .tag{flex:none;font-size:11px;padding:2px 7px;border-radius:99px;background:rgba(139,116,255,.28);color:#d9d0ff}
.hal-ft{display:flex;align-items:center;gap:6px;flex-wrap:wrap;padding:10px 16px 14px;border-top:1px solid rgba(255,255,255,.08);margin-top:10px}
.hal-st{flex:1 1 160px;font-size:12.5px;color:rgba(243,243,247,.75);font-variant-numeric:tabular-nums}
.hal-b{height:30px;padding:0 10px;border-radius:8px;border:1px solid rgba(255,255,255,.14);background:rgba(255,255,255,.06);color:inherit;font-weight:600;font-size:12.5px;font-family:inherit;cursor:pointer;white-space:nowrap}
.hal-b:hover{background:rgba(255,255,255,.14)}
.hal-b:disabled{opacity:.4;cursor:default}
.hal-empty{padding:14px 6px;color:rgba(243,243,247,.6);text-align:center}
.hal-toast{position:fixed;left:50%;bottom:28px;transform:translate(-50%,14px) scale(.96);max-width:calc(100vw - 32px);display:flex;align-items:center;gap:10px;
  padding:9px 10px 9px 14px;border-radius:12px;background:rgba(22,22,30,.95);color:#f3f3f7;border:1px solid rgba(255,255,255,.12);
  box-shadow:0 10px 30px rgba(0,0,0,.4);font:500 13px/1.35 "Segoe UI","Microsoft JhengHei UI","Microsoft JhengHei",system-ui,sans-serif;
  z-index:2147483001;opacity:0;pointer-events:none;transition:opacity .2s,transform .34s cubic-bezier(.3,1.5,.5,1)}
.hal-toast.show{opacity:1;transform:translate(-50%,0);pointer-events:auto}
.hal-toast .m{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.hal-toast.err{border-color:rgba(255,120,120,.4)}
.hal-ck{flex:none;width:20px;height:20px;margin-left:-2px;color:#7ee2a8;display:none}
.hal-toast.ok .hal-ck{display:block}
.hal-ck circle,.hal-ck path{fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
.hal-ck circle{stroke-dasharray:57;stroke-dashoffset:57;opacity:.35}
.hal-ck path{stroke-dasharray:14;stroke-dashoffset:14}
.hal-toast.ok.show .hal-ck circle{animation:hal-draw .32s cubic-bezier(.6,0,.4,1) forwards}
.hal-toast.ok.show .hal-ck path{animation:hal-draw .24s cubic-bezier(.5,0,.3,1) .16s forwards}
@keyframes hal-draw{to{stroke-dashoffset:0}}
.hal-ckw{position:relative;flex:none;display:none;width:20px;height:20px;margin-left:-2px}
.hal-toast.ok .hal-ckw{display:block}
.hal-ckw .hal-ck{margin:0}
.hal-sp{position:absolute;left:50%;top:50%;width:4px;height:4px;margin:-2px;border-radius:50%;background:#7ee2a8;opacity:0;pointer-events:none}
.hal-toast.ok.show .hal-sp{animation:hal-sp .5s cubic-bezier(.2,.7,.3,1) .34s}
@keyframes hal-sp{0%{opacity:1;transform:rotate(var(--a)) translateY(-8px) scale(1)}100%{opacity:0;transform:rotate(var(--a)) translateY(-17px) scale(.4)}}
.hal-toast.ok.show .hal-ck{animation:hal-ckpop .4s cubic-bezier(.3,1.6,.5,1) .3s}
@keyframes hal-ckpop{50%{transform:scale(1.18)}}
@media (prefers-reduced-motion:reduce){.hal-panel,.hal-toast{transition:none}.hal-ck circle,.hal-ck path{animation:none!important;stroke-dashoffset:0}.hal-sp,.hal-toast.ok.show .hal-ck{animation:none!important}}`;
  const st = document.createElement('style');
  st.textContent = css;
  document.head.appendChild(st);

  let opt = {send: () => {}, pos: () => 0, offset: () => 0, toast: true};
  let lyr = null, trackId = null, rows = [], built = null, timer = 0, toastTimer = 0;
  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
  const sung = () => (lyr && lyr.synced ? lyr.lines || [] : []).map((l, i) => ({l, i})).filter(o => o.l.t != null && (o.l.text || '').trim());
  const clock = () => opt.pos() + (+opt.offset() || 0);

  const panel = document.createElement('div');
  panel.className = 'hal-panel';
  panel.setAttribute('role', 'dialog');
  panel.setAttribute('aria-label', '對齊歌詞');
  panel.innerHTML = `<div class="hal-hd"><b>⏱ 對齊歌詞</b><button class="hal-x" title="關閉 (Esc)" aria-label="關閉">✕</button></div>
<div class="hal-hint">聽到哪一句<b>開始唱</b>，就點那一句 (或按它的數字鍵)。整首會跟著對好，下次播這首也會記得。</div>
<div class="hal-list"></div>
<div class="hal-ft"><span class="hal-st"></span>
<button class="hal-b" data-d="-0.25" title="這首的歌詞整個提早 0.25 秒 (←)">← 提早</button>
<button class="hal-b" data-d="0.25" title="這首的歌詞整個延後 0.25 秒 (→)">延後 →</button>
<button class="hal-b hal-reset" title="這首回到原本的時間 (清掉對齊和微調)">↺ 還原這首</button></div>`;
  const toast = document.createElement('div');
  toast.className = 'hal-toast';
  toast.setAttribute('role', 'status');
  toast.innerHTML = '<span class="hal-ckw" aria-hidden="true"><svg class="hal-ck" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M8 12.3l2.8 2.8L16.2 9.6"/></svg>' + [0, 60, 120, 180, 240, 300].map(a => `<i class="hal-sp" style="--a:${a}deg"></i>`).join('') + '</span><span class="m"></span><button class="hal-b hal-undo" title="這首回到原本的時間">↺ 還原這首</button>';
  const mount = () => { if (!panel.isConnected){ document.body.appendChild(panel); document.body.appendChild(toast); } };
  if (document.body) mount(); else addEventListener('DOMContentLoaded', mount);

  const $ = s => panel.querySelector(s);
  $('.hal-x').onclick = () => close();
  panel.querySelectorAll('[data-d]').forEach(b => b.onclick = () => opt.send({type: 'align', op: 'nudge', d: +b.dataset.d}));
  $('.hal-reset').onclick = () => opt.send({type: 'align', op: 'reset'});
  toast.querySelector('.hal-undo').onclick = () => { opt.send({type: 'align', op: 'reset'}); hideToast(); };
  panel.addEventListener('keydown', e => {
    e.stopPropagation();
    if (e.key === 'Escape') close();
    if ((e.key === 'ArrowLeft' || e.key === 'ArrowRight') && !e.ctrlKey && !e.altKey && !e.shiftKey){ e.preventDefault(); nudge(e.key === 'ArrowLeft' ? -.25 : .25); }
    const n = +e.key;
    if (n >= 1 && n <= rows.length && !e.ctrlKey && !e.altKey){ e.preventDefault(); tap(rows[n - 1].i); }
  });
  panel.addEventListener('wheel', e => e.stopPropagation(), {passive: true});
  ['click', 'pointerdown', 'mousedown', 'dblclick'].forEach(ev => { panel.addEventListener(ev, e => e.stopPropagation()); toast.addEventListener(ev, e => e.stopPropagation()); });

  const sec = v => String(+Math.abs(v).toFixed(2));  // 0.25 → "0.25"、0.5 → "0.5" (微調是 0.25 一格，不要四捨五入成 0.3)
  function describe(a){
    if (!a || (a.a === 1 && Math.abs(a.b || 0) < 0.05)) return '這首：原本的時間 (還沒對齊)';
    if (a.auto === 'cloud') return `這首：用其他使用者對好的時間 (歌詞${a.b >= 0 ? '延後' : '提早'} ${Math.abs(a.b).toFixed(1)} 秒)`;
    if (a.auto === 'audio') return `這首：聽伴奏自動對好的時間 (歌詞${a.b >= 0 ? '延後' : '提早'} ${Math.abs(a.b).toFixed(1)} 秒${a.a !== 1 ? `、${a.a > 1 ? '放慢' : '加快'} ${(Math.abs(a.a - 1) * 100).toFixed(1)}%` : ''})`;
    if (a.auto) return `這首：伴奏前面有片頭，自動延後 ${Math.abs(a.b).toFixed(1)} 秒`;
    const parts = [];
    if (Math.abs(a.b) >= 0.05) parts.push(`歌詞${a.b > 0 ? '延後' : '提早'} ${sec(a.b)} 秒`);
    if (a.a !== 1) parts.push(`${a.a > 1 ? '放慢' : '加快'} ${(Math.abs(a.a - 1) * 100).toFixed(1)}%`);
    return '這首：' + parts.join('、');
  }

  // 列出現在前後的句子：畫面時間往前 15 秒、往後 25 秒 (歌詞差很多秒也找得到聽到的那句)；打開後不跟著捲，按鈕不會在要點的時候跑掉
  function build(){
    const all = sung(), T = clock(), box = $('.hal-list');
    rows = [];
    if (!all.length){
      box.innerHTML = `<div class="hal-empty">${lyr && lyr.lines?.length ? '這首的歌詞沒有時間，不能對齊' : '還沒有歌詞'}</div>`;
      built = null;
      status();
      return;
    }
    let cur = -1;
    all.forEach((o, k) => { if (o.l.t <= T) cur = k; });
    let from = all.findIndex(o => o.l.t >= T - 15);
    if (from < 0) from = Math.max(0, all.length - 9);
    from = Math.max(0, Math.min(from, cur - 2 < 0 ? 0 : cur - 2));
    rows = all.slice(from, from + 9);
    box.innerHTML = rows.map((o, k) => `<button class="hal-row${all.indexOf(o) < cur ? ' past' : ''}" data-i="${o.i}">
<span class="k">${k + 1}</span><span class="x">${esc(o.l.text)}</span>${all.indexOf(o) === cur ? '<span class="tag">畫面上這句</span>' : ''}</button>`).join('');
    box.querySelectorAll('.hal-row').forEach(b => b.onclick = () => tap(+b.dataset.i));
    built = {last: rows.length ? rows[rows.length - 1].l.t : 0};
    status();
  }
  function status(){
    $('.hal-st').textContent = describe(lyr && lyr.align);
    const ok = !!(lyr && lyr.synced && lyr.align);
    panel.querySelectorAll('.hal-b').forEach(b => b.disabled = !ok);
  }
  function open(){
    mount();
    build();
    panel.classList.add('open');
    clearInterval(timer);
    timer = setInterval(() => { if (built && clock() > built.last + 3) build(); }, 500);  // 列出的句子都唱完了才換下一批
    setTimeout(() => panel.querySelector('.hal-row')?.focus({preventScroll: true}), 30);
  }
  function close(){ panel.classList.remove('open'); clearInterval(timer); }
  const isOpen = () => panel.classList.contains('open');
  function tap(i){
    opt.send({type: 'align', op: 'tap', pos: opt.pos(), i});
    close();
  }
  function nudge(d){
    if (!(lyr && lyr.synced && (lyr.lines || []).length)){ showToast(lyr && lyr.lines?.length ? '這首的歌詞沒有時間，不能微調' : '還沒有歌詞', true); return; }
    opt.send({type: 'align', op: 'nudge', d});
  }
  function hideToast(){ toast.classList.remove('show'); }
  function showToast(text, err){
    if (!opt.toast) return;
    mount();
    const ok = !err && text.startsWith('✓ ');  // 成功：打勾一筆畫出來，取代文字前面的 ✓
    toast.querySelector('.m').textContent = ok ? text.slice(2) : text;
    toast.classList.toggle('err', !!err);
    toast.classList.toggle('ok', ok);
    if (ok && toast.classList.contains('show')){ toast.classList.remove('show'); void toast.offsetWidth; }  // 連續成功也重畫一次
    toast.querySelector('.hal-undo').hidden = !!err;
    toast.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(hideToast, 4500);
  }

  window.Align = {
    init(o){ opt = {...opt, ...o}; },
    lyrics(m){
      if (m.loading) return;
      lyr = m;
      if (isOpen()) build();
    },
    track(id){ if (id !== trackId){ trackId = id; lyr = null; close(); hideToast(); } },
    msg(m){
      if (m.type !== 'aligned') return;
      if (m.error){ showToast(m.error, true); return; }
      if (isOpen()) status();
      if (m.kind === 'tap'){
        const l = lyr && lyr.lines && lyr.lines[m.i];
        const who = l ? `對到「${(l.text || '').trim().slice(0, 14)}${(l.text || '').trim().length > 14 ? '…' : ''}」　` : '';
        showToast(`✓ ${who}${describe(m).replace('這首：', '')}，只套用這首`);
      } else if (m.kind === 'auto'){
        if (m.auto === 'audio') showToast(`🎧 聽伴奏自動對準了歌詞 (${describe(m).replace('這首：', '').replace('聽伴奏自動對好的時間 ', '')})`);
        else if (Math.abs(m.b || 0) >= 0.05) showToast(`✓ 伴奏前面有 ${Math.abs(m.b).toFixed(1)} 秒片頭，歌詞已自動往後移`);
      } else if (m.kind === 'nudge'){
        showToast(`✓ 這首${describe(m).replace('這首：', '：')}　(Shift + ← → 是所有歌一起)`);
      } else {
        showToast('已回到原本的時間');
        toast.querySelector('.hal-undo').hidden = true;
      }
    },
    // 其他地方的成功提示 (例如換歌詞版本)：同一個樣子、沒有「還原」按鈕
    note(text){ showToast('✓ ' + text); toast.querySelector('.hal-undo').hidden = true; },
    open, close, toggle(){ isOpen() ? close() : open(); }, isOpen, tap, nudge,
    describe,
  };
})();
