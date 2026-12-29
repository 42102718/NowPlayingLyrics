// 滿版一張三角形的小引擎
const VS2 = '#version 300 es\nin vec2 a;void main(){gl_Position=vec4(a,0.,1.);}', VS1 = 'attribute vec2 a;void main(){gl_Position=vec4(a,0.,1.);}', made = new WeakMap();
export const ctx = (cv, opt) => cv.getContext(opt.v2 ? 'webgl2' : 'webgl', {antialias: false, alpha: !!opt.alpha, premultipliedAlpha: true, powerPreference: 'high-performance'});
export function build(gl, fs, v2){   // 只交代要編，不問結果 (一問就要停下來等顯示卡)
  let m = made.get(gl); if (!m) made.set(gl, m = new Map()); if (m.has(fs)) return m.get(fs);
  const p = gl.createProgram(); for (const [t, s] of [[gl.VERTEX_SHADER, v2 ? VS2 : VS1], [gl.FRAGMENT_SHADER, fs]]){ const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); gl.attachShader(p, o); } gl.bindAttribLocation(p, 0, 'a'); gl.linkProgram(p); m.set(fs, p); return p; }
export const linked = (gl, p) => { if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(p) || 'link'); return p; };
export async function warm(cv, opt, list){   // 在背景編好再回來
  const gl = ctx(cv, opt), k = gl?.getExtension('KHR_parallel_shader_compile'); if (!k) return; const ps = list.map(fs => build(gl, fs, opt.v2)); gl.flush();
  for (let i = 0; i < 300 && !ps.every(p => gl.getProgramParameter(p, k.COMPLETION_STATUS_KHR)); i++) await new Promise(r => setTimeout(r, 20)); }
export function shader(cv, fs, names, opt = {}){   // 滿版一張三角形的小引擎：溝槽和玻璃共用
  const gl = ctx(cv, opt); if (!gl) return null;
  const p = linked(gl, build(gl, fs, opt.v2)); gl.useProgram(p);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  const u = Object.fromEntries(names.map(n => [n, gl.getUniformLocation(p, n)])); let scale = 1, slow = 0, last = 0;
  return {gl, u, p, fit(now, res, min = .45){ const dt = now - last; last = now; if (dt < 200){ slow = slow * .95 + (dt > 24 ? .05 : 0); if (slow > .5 && scale > min){ scale *= .8; slow = 0; } } const d = Math.min(1, devicePixelRatio) * res * scale, W = Math.round(innerWidth * d), H = Math.round(innerHeight * d); if (cv.width !== W || cv.height !== H){ cv.width = W; cv.height = H; gl.viewport(0, 0, W, H); } return [W, H]; }, draw(){ gl.drawArrays(gl.TRIANGLES, 0, 3); }};
}
