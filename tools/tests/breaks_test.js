// 長歌詞斷句的測試：node tools/tests/breaks_test.js (句子都是自己編的)
const B = require('../../web/breaks.js');
const w = t => { const o = [0]; for (const c of t) o.push(o[o.length - 1] + (/[\u2e80-\u9fff\uac00-\ud7af\uff00-\uffef]/.test(c) ? 1 : c === ' ' ? .3 : .55)); return o; };
const rows = (t, max) => { const c = B.pick(t, w(t), max); return [0, ...c].map((a, i, l) => t.slice(a, l[i + 1] ?? t.length).trim()); };
let bad = 0;
const ok = (name, c, got) => { if (!c) bad++; console.log((c ? 'OK   ' : 'FAIL ') + name + (c ? '' : '  → ' + JSON.stringify(got))); };
const eq = (name, t, max, want) => { const g = rows(t, max); ok(name, JSON.stringify(g) === JSON.stringify(want), g); };
eq('放得下就不換行', '今天天氣很好', 10, ['今天天氣很好']);
eq('在空格 (換氣) 換行', '沿著河邊慢慢走 看見一隻貓', 11, ['沿著河邊慢慢走', '看見一隻貓']);
eq('空格不在正中間也優先', '早安啊朋友們 我們一起去買早餐', 12, ['早安啊朋友們', '我們一起去買早餐']);
eq('在標點後面換行', '你好嗎，我正在整理書桌', 9, ['你好嗎，', '我正在整理書桌']);
eq('英文不切單字', 'the little train is going over the hill today', 14, ['the little train is going', 'over the hill today']);
eq('日文空格', '机の上の本を 並べなおした', 9, ['机の上の本を', '並べなおした']);
for (const [t, m] of [['我們把所有的書都搬到二樓的房間裡面了', 12], ['昨日買ったばかりの傘をまた駅に忘れてきた', 19], ['창문을 열고 화분에 물을 주었어요 그리고 청소를 했어요', 14],
  ['把 laptop 放進 backpack 然後出門去搭公車上班', 13], ['A very long word supercalifragilistic sits here', 14], ['一二三四五六七八九十'.repeat(4), 13]]){
  const g = rows(t, m), W = g.map(r => w(r).pop());
  ok('每行放得下、最後不落單：' + t.slice(0, 8), W.every(x => x <= m + .01) && W.at(-1) > m * .2 && g.join('').replace(/\s/g, '') === t.replace(/\s/g, ''), g);
  console.log('       ' + g.join(' / '));
}
{ const g = rows('我們把所有的書都搬到二樓的房間裡面了', 12); ok('行首不是助詞', g.slice(1).every(r => !/^[的了嗎呢吧]/.test(r)), g); }
ok('整串切不開 → 不換 (交給瀏覽器)', B.pick('aaaaaaaaaaaaaaaaaaaa', w('aaaaaaaaaaaaaaaaaaaa'), 5).length === 0);
{ const t = '好的👨‍👩‍👧我們出發吧今天要去很遠的地方玩', g = rows(t, 12); ok('表情符號不切開', g.some(r => r.includes('👨‍👩‍👧')), g); }
{ const t = '把所有的書都搬到二樓 '.repeat(6), t0 = performance.now(); for (let i = 0; i < 80; i++) rows(t, 20); const ms = performance.now() - t0; ok('80 句很快 (' + ms.toFixed(0) + ' ms)', ms < 200); }
console.log(bad ? `\n${bad} 項失敗` : '\n全部通過'); process.exit(bad ? 1 : 0);
