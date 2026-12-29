// 滿版一張三角形的小引擎
export function shader(cv, fs, names, opt = {}){   // 滿版一張三角形的小引擎：溝槽和玻璃共用
  const gl = cv.getContext(opt.v2 ? 'webgl2' : 'webgl', {antialias: false, alpha: !!opt.alpha, premultipliedAlpha: true, powerPreference: 'high-performance'}); if (!gl) return null;
  const sh = (t, s) => { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(o)); return o; };
  const p = gl.createProgram(); gl.attachShader(p, sh(gl.VERTEX_SHADER, opt.v2 ? '#version 300 es\nin vec2 a;void main(){gl_Position=vec4(a,0.,1.);}' : 'attribute vec2 a;void main(){gl_Position=vec4(a,0.,1.);}')); gl.attachShader(p, sh(gl.FRAGMENT_SHADER, fs)); gl.bindAttribLocation(p, 0, 'a'); gl.linkProgram(p); gl.useProgram(p);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  const u = Object.fromEntries(names.map(n => [n, gl.getUniformLocation(p, n)])); let scale = 1, slow = 0, last = 0;
  return {gl, u, p, fit(now, res, min = .45){ const dt = now - last; last = now; if (dt < 200){ slow = slow * .95 + (dt > 24 ? .05 : 0); if (slow > .5 && scale > min){ scale *= .8; slow = 0; } } const d = Math.min(1, devicePixelRatio) * res * scale, W = Math.round(innerWidth * d), H = Math.round(innerHeight * d); if (cv.width !== W || cv.height !== H){ cv.width = W; cv.height = H; gl.viewport(0, 0, W, H); } return [W, H]; }, draw(){ gl.drawArrays(gl.TRIANGLES, 0, 3); }};
}
