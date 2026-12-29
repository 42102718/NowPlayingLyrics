// 下雨的窗：玻璃起霧，歌詞像用手指寫上去的；滑鼠一擦，後面的房間就露出來。水珠會折射真的房間畫面。
import { shader } from '/gl.js';
import { makeDrops, condensation } from '/drops.js';
const FS = `#version 300 es
precision highp float;uniform vec2 R;uniform float T,F,W;uniform sampler2D S,K,D,C,B,L;uniform vec4 V;out vec4 O;
vec3 room(vec2 uv,float l){vec2 q=(uv-.5)*V.z+.5+V.xy;vec3 c=textureLod(S,vec2(q.x,1.-q.y),l).rgb;return c*c;}
float hs(vec2 p){return fract(sin(dot(p,vec2(12.98,78.2)))*43758.5);}
void main(){vec2 uv=gl_FragCoord.xy/R,t=vec2(uv.x,1.-uv.y);vec2 px=2./vec2(textureSize(K,0));
 vec2 mm=texture(K,t).rg;float m=max(mm.r,mm.g);vec2 g=vec2(texture(K,t+vec2(px.x,0)).r-mm.r,texture(K,t-vec2(0,px.y)).r-mm.r);
 vec4 d=texture(D,t);float a=smoothstep(.40,.56,d.a)*(1.-smoothstep(.2,.6,m)*F);vec2 n=(d.rg*2.-1.)*vec2(1,-1);float sh=smoothstep(.34,.6,texture(D,t+vec2(-1.2,-3.4)/V.w*vec2(1,R.x/R.y)).a)*(1.-a)*(1.-m*F);
 float tr=smoothstep(.05,1.,texture(C,t).r);float f=F*(1.-max(m,tr*.62));
 vec4 b=texture(B,vec2(t.x,t.y*R.y/R.x)*V.w/1024.);float ba=smoothstep(.10,.45,b.b);vec2 bn=(b.rg*2.-1.)*vec2(1,-1)*ba;
 vec3 clear=room(uv-g*.010,1.2);vec3 bl=texture(L,uv).rgb;bl*=bl;float fl=.88+.12*sin(uv.x*3.1+1.)*sin(uv.y*2.3+.4);
 vec3 fog=bl*1.5+vec3(.100,.125,.160)*fl*(.72+.5*uv.y);fog=mix(fog,fog/(.62+fog),.6);
 vec3 bead=room(uv-bn*vec2(.10,.16),4.4);fog*=mix(.90,1.+dot(bn,normalize(vec2(-.45,-.9)))*.34,ba);fog=mix(fog,bead*1.2+vec3(.05,.062,.08),ba*.16);fog+=vec3(.75,.85,1.)*pow(max(dot(normalize(vec3(bn*1.1,.62)),normalize(vec3(-.42,.66,.62))),0.),30.)*ba*.075;
 vec3 col=mix(clear*mix(1.,.16,F*mm.r*(1.-mm.g)),fog,f);col*=1.-.42*sh;
 float ln=min(1.,length(n));vec3 inn=room(uv-n*vec2(.20,.30)*(.55+.45*ln),2.2)*1.25+vec3(.020,.026,.034);inn*=mix(1.12,.20,pow(ln,3.2));inn+=vec3(.16,.20,.26)*smoothstep(.35,.95,-n.y*ln)*(1.-pow(ln,9.))*.55;
 inn+=vec3(.95,.98,1.)*pow(max(dot(normalize(vec3(n,.72)),normalize(vec3(-.42,.60,.66))),0.),90.)*.85;col=mix(col,inn,a);
 col+=vec3(.5,.6,.72)*max(dot(g,vec2(-.6,.8)),0.)*F*.16*(1.-a);float nz=hs(floor(gl_FragCoord.xy*.5)+fract(T)*7.);O=vec4(sqrt(max(col,0.))+(nz-.5)*.014,1.);}`;
// 霧後面的房間：很模糊，所以先用小張的算好存起來，房間的畫面換了才重算 (以前每個像素、每一格都重算)
const FL = `#version 300 es
precision highp float;uniform vec2 R;uniform sampler2D S;uniform vec4 V;out vec4 O;
vec3 room(vec2 uv,float l){vec2 q=(uv-.5)*V.z+.5+V.xy;vec3 c=textureLod(S,vec2(q.x,1.-q.y),l).rgb;return c*c;}
void main(){vec2 uv=gl_FragCoord.xy/vec2(320,200);vec3 c=vec3(0);float r=exp2(5.2)/1100.;for(int i=0;i<12;i++){float a=float(i)*2.4;c+=room(uv+vec2(cos(a),sin(a)*R.x/R.y)*r*sqrt(float(i)+.5)*.62,5.2);}O=vec4(sqrt(c/12.),1.);}`;
export const FOREIGN = [   // 自己寫的句子
  {t: [['雨', 'あめ'], ['の'], ['夜', 'よる'], ['も '], ['歌', 'うた'], ['はここにいる']], r: 'ame no yoru mo uta wa koko ni iru', z: '下雨的夜晚，歌也在這裡'},
  {t: [['曇', 'くも'], ['った'], ['窓', 'まど'], ['に '], ['君', 'きみ'], ['の'], ['歌', 'うた'], ['を']], r: 'kumotta mado ni kimi no uta o', z: '在起霧的窗上，寫你的歌'},
  {t: [['창밖엔 비, 방 안엔 노래']], r: 'changbakken bi, bang anen norae', z: '窗外是雨，房裡是歌'},
  {t: [['読', 'よ'], ['めなくても '], ['歌', 'うた'], ['えるよ']], r: 'yomenakute mo utaeru yo', z: '看不懂，也唱得出來'}];
export function makeGlass(cv, box, on = {}){
  const E = shader(cv, FS, ['R', 'T', 'F', 'W', 'S', 'K', 'V', 'D', 'C', 'B', 'L'], {v2: true}); if (!E) return null; const {gl, u} = E;
  const P2 = gl.createProgram(); for (const [t, s] of [[gl.VERTEX_SHADER, '#version 300 es\nin vec2 a;void main(){gl_Position=vec4(a,0.,1.);}'], [gl.FRAGMENT_SHADER, FL]]){ const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); gl.attachShader(P2, o); } gl.bindAttribLocation(P2, 0, 'a'); gl.linkProgram(P2); if (!gl.getProgramParameter(P2, gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(P2)); const u2 = {R: gl.getUniformLocation(P2, 'R'), V: gl.getUniformLocation(P2, 'V'), S: gl.getUniformLocation(P2, 'S')};
  const tex = (unit, mip) => { const t = gl.createTexture(); gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, t); for (const [k, v] of [[gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_MIN_FILTER, mip ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR]]) gl.texParameteri(gl.TEXTURE_2D, k, v); return t; };
  const tS = tex(0, true), tK = tex(1, false); gl.uniform1i(u.S, 0); gl.uniform1i(u.K, 1); const tD = tex(2), tC = tex(3), tB = tex(4, true); for (const [n, i] of [['D', 2], ['C', 3], ['B', 4]]) gl.uniform1i(u[n], i); gl.activeTexture(gl.TEXTURE4); gl.bindTexture(gl.TEXTURE_2D, tB); for (const k of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, k, gl.REPEAT); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, condensation()); gl.generateMipmap(gl.TEXTURE_2D);
  const tL = tex(5); gl.uniform1i(u.L, 5); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 320, 200, 0, gl.RGBA, gl.UNSIGNED_BYTE, null); const fb = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, fb); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tL, 0); gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  const blur = (W, H, zoom, VW) => { gl.activeTexture(gl.TEXTURE5); gl.bindTexture(gl.TEXTURE_2D, null); gl.useProgram(P2); gl.uniform1i(u2.S, 0); gl.uniform2f(u2.R, W, H); gl.uniform4f(u2.V, 0, 0, zoom, VW); gl.bindFramebuffer(gl.FRAMEBUFFER, fb); gl.viewport(0, 0, 320, 200); E.draw(); gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, W, H); gl.useProgram(E.p); gl.bindTexture(gl.TEXTURE_2D, tL); }; let maskKey = '';
  const W2 = makeDrops(), up = (unit, t, c) => { gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, t); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, c); };
  const mk = document.createElement('canvas'), m = mk.getContext('2d'), font = (s, w = 400) => `${w} ${s}px "Zen Kurenaido","Nanum Pen Script","Chiron Hei HK",sans-serif`;
  let pts = [], lp = null, t = 0, last = 0, li = 0, lt = 0, wiped = 0, mode = 'kana', srcKey = null, drips = [];
  const add = (x, y) => { const n = performance.now(); if (lp && n - lp.n < 120){ const d = Math.hypot(x - lp.x, y - lp.y), k = Math.max(1, Math.min(8, Math.ceil(d / 60))); for (let i = 1; i <= k; i++) { const X = lp.x + (x - lp.x) * i / k, Y = lp.y + (y - lp.y) * i / k; pts.push({x: X, y: Y, n}); W2.wipe(X, Y, 30); } wiped += d; if (Math.random() < d / 1400) drips.push({x: x + (Math.random() - .5) * 30, y: y + 26, n, l: 60 + Math.random() * 160}); if (wiped > 320 && on.wiped){ on.wiped(); on.wiped = null; } } lp = {x, y, n}; if (pts.length > 700) pts.splice(0, pts.length - 700); };
  box.addEventListener('pointermove', e => add(e.clientX, e.clientY)); box.addEventListener('pointerdown', e => { lp = null; add(e.clientX, e.clientY); });
  function mask(now, VW, VH, write){
    { const k = pts.length || drips.length || (lt > 0 && lt < 3.4) || lt > 8.5 ? '' : [VW, VH, write.toFixed(3), li, mode, lt > 0].join(); if (k && k === maskKey) return; maskKey = k; }   // 字寫完、沒人在擦：跟上一格一樣，不用重畫
    const q = Math.min(1, 1600 / VW), W = Math.round(VW * q), H = Math.round(VH * q); if (mk.width !== W || mk.height !== H){ mk.width = W; mk.height = H; } m.setTransform(q, 0, 0, q, 0, 0); m.globalCompositeOperation = 'source-over'; m.globalAlpha = 1; m.fillStyle = '#000'; m.fillRect(0, 0, VW, VH); m.globalCompositeOperation = 'lighten'; m.lineCap = m.lineJoin = 'round';
    const L = FOREIGN[li], tall = VH > VW, main = Math.min(VW * (tall ? .078 : .062), VH * .13), out = 1 - Math.max(0, Math.min(1, (lt - 8.6) / 1)), a = write * out;   // 一句寫完停一下，霧慢慢蓋回去，換下一句
    m.textBaseline = 'alphabetic'; m.textAlign = 'left'; m.font = font(main); const segs = L.t.map(s => ({s: s[0], k: s[1], w: m.measureText(s[0]).width})), tw = segs.reduce((x, s) => x + s.w, 0); let x = (VW - tw) / 2; const y = VH * (tall ? .4 : .43), rev = (VW - tw) / 2 + (tw + main) * Math.min(1, lt / 2.6);
    const put = (s, x, y, size, al, lw) => { m.font = font(size); m.lineWidth = lw; m.globalAlpha = al; m.strokeStyle = m.fillStyle = '#f00'; m.strokeText(s, x, y); m.fillText(s, x, y); };
    m.save(); m.beginPath(); m.rect(0, 0, rev, VH); m.clip(); for (const s of segs){ put(s.s, x, y, main, a, main * .055); if (s.k && mode === 'kana'){ const z = main * .3; m.font = font(z); put(s.k, x + (s.w - m.measureText(s.k).width) / 2, y - main * 1.02, z, a, z * .08); } x += s.w; } m.restore();
    const sub = (s, yy, z, d) => { const k = Math.max(0, Math.min(1, (lt - d) / .9)); if (!k) return; m.font = font(z); const w = m.measureText(s).width; put(s, (VW - w) / 2, yy, z, a * k, z * .075); };
    if (mode === 'roma') sub(L.r, y + main * .72, main * .4, 1.6); sub(L.z, y + main * (mode === 'roma' ? 1.4 : .95), main * .46, 2.2);
    pts = pts.filter(p => now - p.n < 9000); for (const [w, al] of [[76, .3], [64, .62], [50, 1]]) for (let i = 1; i < pts.length; i++){ const p = pts[i], o = pts[i - 1]; if (p.n - o.n > 130 || Math.hypot(p.x - o.x, p.y - o.y) > 260) continue; const g = 1 - (now - p.n) / 9000, v = Math.round(255 * al * Math.min(1, g * 1.6)); m.globalAlpha = 1; m.strokeStyle = `rgb(0,${v},0)`; m.lineWidth = w * (.7 + .3 * g); m.beginPath(); m.moveTo(o.x, o.y); m.lineTo(p.x, p.y); m.stroke(); } m.strokeStyle = m.fillStyle = '#0f0';
    drips = drips.filter(d => now - d.n < 9000); for (const d of drips){ const k = (now - d.n) / 9000, l = d.l * (1 - (1 - Math.min(1, k * 1.6)) ** 2); m.globalAlpha = (1 - k) * .9; m.lineWidth = 3.4; m.beginPath(); m.moveTo(d.x, d.y); m.lineTo(d.x + Math.sin(l * .05) * 2, d.y + l); m.stroke(); m.beginPath(); m.arc(d.x + Math.sin(l * .05) * 2, d.y + l, 3.6, 0, 7); m.fill(); }
    gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, tK); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, mk);
  }
  return {mode(v){ mode = v; }, next(){ lt = Math.max(lt, 8.6); }, reset(){ srcKey = null; }, line: () => FOREIGN[li],
    draw(now, {fog, write, src, key, VW, VH, zoom = 1, play = true}){ const dt = Math.min(.05, (now - last) / 1000 || .016); last = now; t += dt; if (write > .5 && play) lt += dt; else if (write <= .02) lt = 0; if (lt > 9.7){ lt = 0; li = (li + 1) % FOREIGN.length; }
      const [W, H] = E.fit(now, Math.min(1, 1920 / VW), .5); if (key !== srcKey){ srcKey = key; gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, tS); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, src); gl.generateMipmap(gl.TEXTURE_2D); blur(W, H, zoom, VW); } W2.size(VW, VH); if (play) W2.step(dt); W2.draw(); up(2, tD, W2.D); up(3, tC, W2.C); mask(now, VW, VH, write);
      gl.uniform2f(u.R, W, H); gl.uniform1f(u.T, t); gl.uniform1f(u.F, fog); gl.uniform1f(u.W, 1); gl.uniform4f(u.V, 0, 0, zoom, VW); E.draw(); }};
}
