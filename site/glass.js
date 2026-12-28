// 下雨的窗：玻璃起霧，歌詞像用手指寫上去的；滑鼠一擦，後面的房間就露出來。雨滴會折射真的房間畫面。
import { shader } from '/groove.js';
const FS = `#version 300 es
precision highp float;uniform vec2 R;uniform float T,F,W;uniform sampler2D S,K;uniform vec4 V;out vec4 O;
vec3 h3(float p){vec3 q=fract(vec3(p)*vec3(.1031,.11369,.13787));q+=dot(q,q.yzx+19.19);return fract(vec3((q.x+q.y)*q.z,(q.x+q.z)*q.y,(q.y+q.z)*q.x));}
float h1(float t){return fract(sin(t*12345.564)*7658.76);}
float saw(float b,float t){return smoothstep(0.,b,t)*smoothstep(1.,b,t);}
vec2 run(vec2 uv,float t){vec2 UV=uv;uv.y+=t*.55;vec2 a=vec2(7.,1.1),g=a*2.;vec2 id=floor(uv*g);uv.y+=h1(id.x);id=floor(uv*g);vec3 n=h3(id.x*35.2+id.y*2376.1);vec2 st=fract(uv*g)-vec2(.5,0.);
 float x=n.x-.5;float y=UV.y*18.;float w=sin(y+sin(y));x+=w*(.5-abs(x))*(n.z-.5);x*=.65;float ti=fract(t+n.z);y=(saw(.86,ti)-.5)*.9+.5;vec2 p=vec2(x,y);float d=length((st-p)*a.yx);float on=step(.58,n.y);float m=smoothstep(.36,.0,d)*on;
 float r=sqrt(smoothstep(1.,y,st.y));float cd=abs(st.x-x);float tr=smoothstep(.22*r,.13*r*r,cd);float tf=smoothstep(-.02,.02,st.y-y);tr*=tf*r*r*on;y=fract(UV.y*11.)+(st.y-.5);float dd=length(st-vec2(x,y));float dr=max(0.,(sin(UV.y*(1.-UV.y)*120.)-st.y))*tr*tf*smoothstep(.28,.0,dd)*n.z;return vec2(m+dr*.8,tr);}
float dots(vec2 uv,float t){uv*=34.;vec2 id=floor(uv);uv=fract(uv)-.5;vec3 n=h3(id.x*107.45+id.y*3543.654);vec2 p=(n.xy-.5)*.7;float d=length(uv-p);float fd=saw(.03,fract(t*.35+n.z));return smoothstep(.32*n.z+.06,.0,d)*fract(n.z*10.)*fd;}
vec2 rain(vec2 uv,float t){vec2 a=run(uv,t),b=run(uv*1.83+3.1,t*1.1);float s=dots(uv,t);float c=s*.9+a.x+b.x*.8*W;c=smoothstep(.28,1.,c);return vec2(c,max(a.y,b.y*W));}
vec3 room(vec2 uv,float l){vec2 q=(uv-.5)*V.z+.5+V.xy;vec3 c=textureLod(S,vec2(q.x,1.-q.y),l).rgb;return c*c;}
vec3 soft(vec2 uv,float l){vec3 c=vec3(0);float r=exp2(l)/1100.;for(int i=0;i<12;i++){float a=float(i)*2.4;c+=room(uv+vec2(cos(a),sin(a)*R.x/R.y)*r*sqrt(float(i)+.5)*.62,l);}return c/12.;}
void main(){vec2 uv=gl_FragCoord.xy/R,p=(gl_FragCoord.xy-.5*R)/R.y*1.05+vec2(7.3,2.);float t=T*.13+20.;vec2 c=rain(p,t);vec2 e=vec2(.0016,0);vec2 n=vec2(rain(p+e,t).x-c.x,rain(p+e.yx,t).x-c.x);
 float m=texture(K,vec2(uv.x,1.-uv.y)).r;vec2 px=2./vec2(textureSize(K,0));vec2 g=vec2(texture(K,vec2(uv.x+px.x,1.-uv.y)).r-m,texture(K,vec2(uv.x,1.-uv.y-px.y)).r-m);
 float clr=clamp(max(max(c.y*.6,m),c.x*1.2),0.,1.);float f=F*(1.-clr);
 vec2 off=-n*vec2(1.25,1.6)*(.4+.6*smoothstep(.0,.3,c.x))-g*.018;vec3 sharp=room(uv+off,mix(1.2,.0,clamp(c.x*2.,0.,1.)*0.+.0));vec3 bl=f>.01?soft(uv+off*.3,5.2):vec3(0);
 float fl=.86+.14*sin(uv.x*3.1+1.)*sin(uv.y*2.3+.4);float nz=fract(sin(dot(floor(gl_FragCoord.xy*.5),vec2(12.98,78.2)))*43758.5);
 vec3 fog=bl*1.5+vec3(.105,.130,.165)*fl*(.72+.5*uv.y)+(nz-.5)*.008;fog=mix(fog,fog/(.62+fog),.6);vec3 col=mix(sharp*mix(1.,.17,F*m),fog,f);
 col+=vec3(.55,.68,.85)*pow(max(dot(normalize(vec3(-n*26.,1.)),normalize(vec3(-.35,.75,.55))),0.),22.)*smoothstep(.05,.5,c.x)*.22;col+=vec3(.5,.6,.72)*max(dot(g,vec2(-.6,.8)),0.)*F*.16;
 O=vec4(sqrt(max(col,0.))+(nz-.5)*.012,1.);}`;
export const FOREIGN = [   // 自己寫的句子
  {t: [['雨', 'あめ'], ['の'], ['夜', 'よる'], ['も '], ['歌', 'うた'], ['はここにいる']], r: 'ame no yoru mo uta wa koko ni iru', z: '下雨的夜晚，歌也在這裡'},
  {t: [['曇', 'くも'], ['った'], ['窓', 'まど'], ['に '], ['君', 'きみ'], ['の'], ['歌', 'うた'], ['を']], r: 'kumotta mado ni kimi no uta o', z: '在起霧的窗上，寫你的歌'},
  {t: [['창밖엔 비, 방 안엔 노래']], r: 'changbakken bi, bang anen norae', z: '窗外是雨，房裡是歌'},
  {t: [['読', 'よ'], ['めなくても '], ['歌', 'うた'], ['えるよ']], r: 'yomenakute mo utaeru yo', z: '看不懂，也唱得出來'}];
export function makeGlass(cv, box, on = {}){
  const E = shader(cv, FS, ['R', 'T', 'F', 'W', 'S', 'K', 'V'], {v2: true}); if (!E) return null; const {gl, u} = E;
  const tex = (unit, mip) => { const t = gl.createTexture(); gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, t); for (const [k, v] of [[gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_MIN_FILTER, mip ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR]]) gl.texParameteri(gl.TEXTURE_2D, k, v); return t; };
  const tS = tex(0, true), tK = tex(1, false); gl.uniform1i(u.S, 0); gl.uniform1i(u.K, 1);
  const mk = document.createElement('canvas'), m = mk.getContext('2d'), font = (s, w = 400) => `${w} ${s}px "Zen Kurenaido","Nanum Pen Script","Chiron Hei HK",sans-serif`;
  let pts = [], lp = null, t = 0, last = 0, li = 0, lt = 0, wiped = 0, mode = 'kana', srcKey = null, drips = [];
  const add = (x, y) => { const n = performance.now(); if (lp && n - lp.n < 120){ const d = Math.hypot(x - lp.x, y - lp.y), k = Math.max(1, Math.min(8, Math.ceil(d / 60))); for (let i = 1; i <= k; i++) pts.push({x: lp.x + (x - lp.x) * i / k, y: lp.y + (y - lp.y) * i / k, n}); wiped += d; if (Math.random() < d / 1400) drips.push({x: x + (Math.random() - .5) * 30, y: y + 26, n, l: 60 + Math.random() * 160}); if (wiped > 320 && on.wiped){ on.wiped(); on.wiped = null; } } lp = {x, y, n}; if (pts.length > 700) pts.splice(0, pts.length - 700); };
  box.addEventListener('pointermove', e => add(e.clientX, e.clientY)); box.addEventListener('pointerdown', e => { lp = null; add(e.clientX, e.clientY); });
  function mask(now, VW, VH, write){
    const q = Math.min(1, 1600 / VW), W = Math.round(VW * q), H = Math.round(VH * q); if (mk.width !== W || mk.height !== H){ mk.width = W; mk.height = H; } m.setTransform(q, 0, 0, q, 0, 0); m.globalCompositeOperation = 'source-over'; m.globalAlpha = 1; m.fillStyle = '#000'; m.fillRect(0, 0, VW, VH); m.globalCompositeOperation = 'lighten'; m.lineCap = m.lineJoin = 'round';
    const L = FOREIGN[li], tall = VH > VW, main = Math.min(VW * (tall ? .078 : .062), VH * .13), out = 1 - Math.max(0, Math.min(1, (lt - 8.6) / 1)), a = write * out;   // 一句寫完停一下，霧慢慢蓋回去，換下一句
    m.textBaseline = 'alphabetic'; m.textAlign = 'left'; m.font = font(main); const segs = L.t.map(s => ({s: s[0], k: s[1], w: m.measureText(s[0]).width})), tw = segs.reduce((x, s) => x + s.w, 0); let x = (VW - tw) / 2; const y = VH * (tall ? .4 : .43), rev = (VW - tw) / 2 + (tw + main) * Math.min(1, lt / 2.6);
    const put = (s, x, y, size, al, lw) => { m.font = font(size); m.lineWidth = lw; m.globalAlpha = al; m.strokeStyle = m.fillStyle = '#fff'; m.strokeText(s, x, y); m.fillText(s, x, y); };
    m.save(); m.beginPath(); m.rect(0, 0, rev, VH); m.clip(); for (const s of segs){ put(s.s, x, y, main, a, main * .055); if (s.k && mode === 'kana'){ const z = main * .3; m.font = font(z); put(s.k, x + (s.w - m.measureText(s.k).width) / 2, y - main * 1.02, z, a, z * .08); } x += s.w; } m.restore();
    const sub = (s, yy, z, d) => { const k = Math.max(0, Math.min(1, (lt - d) / .9)); if (!k) return; m.font = font(z); const w = m.measureText(s).width; put(s, (VW - w) / 2, yy, z, a * k, z * .075); };
    if (mode === 'roma') sub(L.r, y + main * .72, main * .4, 1.6); sub(L.z, y + main * (mode === 'roma' ? 1.4 : .95), main * .46, 2.2);
    pts = pts.filter(p => now - p.n < 9000); for (const [w, al] of [[76, .3], [64, .62], [50, 1]]) for (let i = 1; i < pts.length; i++){ const p = pts[i], o = pts[i - 1]; if (p.n - o.n > 130 || Math.hypot(p.x - o.x, p.y - o.y) > 260) continue; const g = 1 - (now - p.n) / 9000, v = Math.round(255 * al * Math.min(1, g * 1.6)); m.globalAlpha = 1; m.strokeStyle = `rgb(${v},${v},${v})`; m.lineWidth = w * (.7 + .3 * g); m.beginPath(); m.moveTo(o.x, o.y); m.lineTo(p.x, p.y); m.stroke(); } m.strokeStyle = m.fillStyle = '#fff';
    drips = drips.filter(d => now - d.n < 9000); for (const d of drips){ const k = (now - d.n) / 9000, l = d.l * (1 - (1 - Math.min(1, k * 1.6)) ** 2); m.globalAlpha = (1 - k) * .9; m.lineWidth = 3.4; m.beginPath(); m.moveTo(d.x, d.y); m.lineTo(d.x + Math.sin(l * .05) * 2, d.y + l); m.stroke(); m.beginPath(); m.arc(d.x + Math.sin(l * .05) * 2, d.y + l, 3.6, 0, 7); m.fill(); }
    gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, tK); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, mk);
  }
  return {mode(v){ mode = v; }, next(){ lt = Math.max(lt, 8.6); }, reset(){ srcKey = null; }, line: () => FOREIGN[li],
    draw(now, {fog, write, src, key, VW, VH, zoom = 1, play = true}){ const dt = Math.min(.05, (now - last) / 1000 || .016); last = now; t += dt; if (write > .5 && play) lt += dt; else if (write <= .02) lt = 0; if (lt > 9.7){ lt = 0; li = (li + 1) % FOREIGN.length; }
      const [W, H] = E.fit(now, 1, .5); if (key !== srcKey){ srcKey = key; gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, tS); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, src); gl.generateMipmap(gl.TEXTURE_2D); } mask(now, VW, VH, write);
      gl.uniform2f(u.R, W, H); gl.uniform1f(u.T, t); gl.uniform1f(u.F, fog); gl.uniform1f(u.W, 1); gl.uniform4f(u.V, 0, 0, zoom, 0); E.draw(); }};
}
