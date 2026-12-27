/* 長歌詞斷得漂亮：放不下一行的句子，在換氣的地方 (空格、標點) 或詞和詞中間換行，
 * 每一行差不多長，不會最後只剩一個字。主視窗和直播看板共用。
 *
 * Breaks.pick(text, widths, max)  算出要在第幾個字前面換行 (純計算，測試也直接用)
 * Breaks.fit(els, {atom})         把畫面上這些句子重新斷好 (els = 直接包著字的元素；外面那層決定可以多寬)
 *   atom = 不能從中間切開的小元素 (例如看板上一個一個亮起來的字) */
const Breaks = (() => {
  const CJK = /[\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff\uff66-\uff9f]/, KANA = /[\u3040-\u30ff]/, HANGUL = /[\uac00-\ud7af]/;
  const PUNCT = /[，。、；：！？…～,.;:!?）」』】)\]〜]/, OPEN = /[（「『【(\[“‘]/;
  // 放在行首很怪的字：黏在前面那個詞後面的助詞、小字、長音
  const TAIL_ZH = /[的了嗎呢吧啊呀喔哦啦嘛著过過们們]/, TAIL_JA = /[はがをにへとでもやのねよわさぞかばてただなしっゃゅょぁぃぅぇぉッャュョァィゥェォーんン]/;
  const segs = {};
  function words(text, lang){
    // 每個字前面是不是「詞的開頭」
    const at = new Set();
    try {
      const sg = segs[lang] ||= new Intl.Segmenter(lang, {granularity: 'word'});
      for (const s of sg.segment(text)) at.add(s.index);
    } catch { for (let i = 0; i < text.length; i++) at.add(i); }
    return at;
  }
  // 在第 i 個字前面換行有多不好 (0 = 最好；Infinity = 不行)
  function costs(text){
    const cjk = CJK.test(text), kana = KANA.test(text), lang = HANGUL.test(text) ? 'ko' : kana ? 'ja' : cjk ? 'zh-Hant' : 'en';
    const at = words(text, lang), out = new Array(text.length + 1).fill(Infinity);
    for (let i = 1; i < text.length; i++){
      const a = text[i - 1], b = text[i];
      if (/[\udc00-\udfff\u0300-\u036f\u3099\u309a\ufe0f\u200d]/.test(b)) continue;    // 表情符號、組合字的後半
      if (/\s/.test(b)) continue;                                                      // 空格留在前一行尾巴
      if (PUNCT.test(b) || OPEN.test(a) || b === 'ー') continue;                        // 標點不放行首、開括號不放行尾
      if (/\s/.test(a)){
        const p = text.slice(0, i).trimEnd().slice(-1);
        out[i] = PUNCT.test(p) ? 0 : cjk && (CJK.test(p) || CJK.test(b)) ? 0 : .06;      // 中日韓歌詞的空格 = 換氣；英文每個字都有空格，不算
        continue;
      }
      if (PUNCT.test(a) || OPEN.test(b)){ if (cjk) out[i] = PUNCT.test(a) && !/['.]/.test(a) ? 0 : .04; continue; }
      if (!CJK.test(a) && !CJK.test(b)) continue;                                      // 英文單字中間
      if (!at.has(i)) continue;                                                        // 詞的中間
      out[i] = .09 + ((kana ? TAIL_JA : TAIL_ZH).test(b) && CJK.test(b) ? .3 : 0);
    }
    return out;
  }
  // widths[i] = 前 i 個字的寬度。回傳要換行的位置；不用換行、或斷不開 → []
  function pick(text, widths, max){
    const n = text.length, all = widths[n];
    if (!(all > max) || max <= 0) return [];
    const c = costs(text), cuts = [0]; for (let i = 1; i < n; i++) if (c[i] < Infinity) cuts.push(i); cuts.push(n);
    const wid = (a, b) => { let e = b; while (e > a && /\s/.test(text[e - 1])) e--; return widths[e] - widths[a]; };   // 行尾的空格不算寬度
    const m = cuts.length;
    const rows0 = Math.ceil(all / max - 1e-6);
    for (let rows = Math.max(2, rows0); rows <= rows0 + 1; rows++){    // 行數越少越好；真的放不下才多一行
      const goal = all / rows, INF = 1e9;
      let best = new Array(m).fill(INF); best[0] = 0;
      const from = [];
      for (let r = 1; r <= rows; r++){
        const nx = new Array(m).fill(INF), fr = new Array(m).fill(-1);
        for (let j = 1; j < m; j++) for (let i = j - 1; i >= 0; i--){
          const w = wid(cuts[i], cuts[j]); if (w > max) break;
          if (best[i] >= INF) continue;
          const d = (w - goal) / max, short = w < max * .2 ? .35 : 0;    // 一行只剩一兩個字：很醜
          const v = best[i] + d * d + short + (j < m - 1 ? c[cuts[j]] : 0);
          if (v < nx[j]){ nx[j] = v; fr[j] = i; }
        }
        best = nx; from.push(fr);
      }
      if (best[m - 1] < INF){
        const out = []; let j = m - 1;
        for (let r = rows - 1; r > 0; r--){ j = from[r][j]; out.unshift(cuts[j]); }
        return out;
      }
    }
    return [];
  }
  let ctx = null;
  function measure(text, font){
    ctx ||= document.createElement('canvas').getContext('2d');
    if (ctx.font !== font) ctx.font = font;
    const w = [0]; for (let i = 1; i <= text.length; i++) w.push(ctx.measureText(text.slice(0, i)).width);
    return w;
  }
  const inRt = n => n.parentElement && n.parentElement.closest('rt,rp');
  function nodes(el){
    const out = [], w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, {acceptNode: n => inRt(n) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT});
    while (w.nextNode()) out.push(w.currentNode);
    return out;
  }
  function clear(el){
    const br = el.querySelectorAll('br.pb'); if (!br.length) return;
    br.forEach(b => { const p = b.parentNode; b.remove(); p.normalize(); });
  }
  function put(el, cuts, atom){
    const hold = 'ruby' + (atom ? ',' + atom : '');
    for (const cut of [...cuts].reverse()){     // 從後面放，前面的位置才不會跑掉
      let p = 0;
      for (const n of nodes(el)){
        const len = n.length;
        if (cut >= p + len){ p += len; continue; }
        const br = document.createElement('br'); br.className = 'pb';
        let box = null; for (let x = n.parentElement; x && x !== el; x = x.parentElement) if (x.matches(hold)) box = x;
        if (box) box.before(br);            // 標了讀音的詞、一個一個亮的字：整個移到下一行，不從中間切
        else if (cut === p) n.before(br);
        else n.splitText(cut - p).before(br);
        break;
      }
    }
  }
  function fit(els, {atom = ''} = {}){
    els = [...els].filter(e => e && e.isConnected);
    els.forEach(clear);
    // 先一次量完，再一次改 (交錯的話每一句都要重新排版，整首歌會卡一下)
    const job = els.map(el => {
      let box = el.parentElement, cs = getComputedStyle(box);
      while (cs.display === 'inline' && box.parentElement){ box = box.parentElement; cs = getComputedStyle(box); }
      const old = el.style.whiteSpace;
      el.style.whiteSpace = 'nowrap';
      return {el, box, cs, old};
    });
    for (const j of job){
      j.w = j.el.offsetWidth; j.max = j.box.clientWidth - parseFloat(j.cs.paddingLeft) - parseFloat(j.cs.paddingRight);
    }
    for (const j of job) j.el.style.whiteSpace = j.old;
    for (const j of job){
      if (!(j.w > j.max + .5) || j.max < 40) continue;
      const text = nodes(j.el).map(n => n.data).join(''); if (text.length < 2 || text.length > 300) continue;
      const cs = getComputedStyle(j.el), m = measure(text, `${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`), k = j.w / (m[text.length] || 1);
      put(j.el, pick(text, m.map(x => x * k), j.max * (j.el.querySelector('ruby') ? .94 : .985)), atom);
    }
  }
  return {pick, costs, fit, clear};
})();
if (typeof module !== 'undefined') module.exports = Breaks;
