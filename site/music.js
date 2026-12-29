// 網頁放的歌：三首 CC BY 授權的曲子 (作者寫在頁尾)。整首抓下來再播，進度條拖到哪都能立刻接上。
// bpm、從第幾秒開始數拍、一句幾拍、播到幾秒、音量補正：都是量音檔得到的，換句和重拍才會對上。
export const TRACKS = [
  {src: '/music/the-funk.mp3', bpm: 103, t0: .01, beats: 8, dur: 211.4, gain: .95},
  {src: '/music/hustle.mp3', bpm: 126, t0: .26, beats: 8, dur: 197.5, gain: .9},
  {src: '/music/overdrive.mp3', bpm: 85, t0: 2.874, beats: 8, dur: 163.5, gain: .48},
];
const SILENT = 'data:audio/wav;base64,UklGRiYAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQIAAAAAAA==';

export class Player {
  constructor(ctx, onended){
    this.ctx = ctx; this.urls = new Map(); this.song = -1; this.ready = false; this.go = false; this.want = null; this.later = null;
    this.out = ctx.createGain(); this.out.gain.value = 0; this.fit = ctx.createGain();
    const a = this.a = new Audio(SILENT);
    a.play().catch(() => {});   // 在按下去的當下先出聲一次，瀏覽器之後才肯放
    ctx.createMediaElementSource(a).connect(this.fit).connect(this.out).connect(ctx.destination);
    a.onseeked = () => { if (this.want !== null){ const t = this.want; this.want = null; a.currentTime = t; } };
    a.onended = () => { if (this.ready) onended(); };
  }
  fetch(i){
    if (!this.urls.has(i)){
      const p = fetch(TRACKS[i].src).then(r => { if (!r.ok) throw Error(r.status); return r.blob(); }).then(b => URL.createObjectURL(b));
      p.catch(() => this.urls.delete(i)); this.urls.set(i, p);
    }
    return this.urls.get(i);
  }
  to(t){ if (this.a.seeking) this.want = t; else this.a.currentTime = t; }   // 拖得很快時只接最後那個位置
  play(on){
    this.go = on; clearTimeout(this.nap);
    this.fit.gain.setTargetAtTime(on ? TRACKS[this.song].gain : 0, this.ctx.currentTime, .025);
    if (on) this.a.play().catch(() => {}); else this.nap = setTimeout(() => this.a.pause(), 160);
  }
  async start(i, pos, on){   // pos 是函式：等檔案的時候畫面還在走
    if (i !== this.song){
      this.song = i; this.ready = false; this.go = false; this.want = null; this.later = on; clearTimeout(this.nap); this.a.pause();
      let u; try { u = await this.fetch(i); } catch (e){ console.warn('[site] 歌載不到', e); if (i === this.song) this.song = -1; return; }
      if (i !== this.song) return;
      await new Promise(r => { this.a.onloadedmetadata = r; this.a.src = u; });
      if (i !== this.song) return;
      this.ready = true; on = this.later;
    } else if (!this.ready){ this.later = on; return; }
    if (on || this.go) this.to(pos());
    if (on || on !== this.go) this.play(on);
  }
  time(){ const a = this.a; return this.ready && this.go && !a.paused && !a.seeking && this.want === null && a.readyState > 2 ? a.currentTime : null; }
}
