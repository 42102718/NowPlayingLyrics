// 示範用的飛行遊戲：貼著傍晚的海面飛，穿過光環。整個畫面是一支片段著色器 (自己寫的)。
const FS = `precision highp float;uniform vec2 R;uniform float T,B;uniform vec4 P;uniform vec3 G[5];
const vec3 SUN=normalize(vec3(.32,.085,1.));
float h1(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float ns(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h1(i),h1(i+vec2(1,0)),f.x),mix(h1(i+vec2(0,1)),h1(i+1.),f.x),f.y);}
float sea(vec2 p,int n){float a=.62,h=0.,f=.17;mat2 m=mat2(.8,.6,-.6,.8);vec2 q=p;
 for(int i=0;i<7;i++){if(i>=n)break;vec2 w=q*f+vec2(T*(.55+float(i)*.13),T*.31);w+=ns(w*1.1+3.)*1.3;vec2 s=1.-abs(sin(w));float c=pow(1.-pow(s.x*s.y,.65),3.2);h+=(c-.5)*a;a*=.42;f*=1.92;q=m*q;}return h;}
vec3 sky(vec3 d){float y=max(d.y,0.);vec3 c=mix(vec3(1.,.49,.25),vec3(.60,.25,.31),smoothstep(0.,.16,y));c=mix(c,vec3(.13,.115,.25),smoothstep(.08,.62,y));
 float s=max(dot(d,SUN),0.);c+=vec3(1.,.55,.25)*(pow(s,9.)*.24+pow(s,160.)*.6)+vec3(1.,.86,.6)*smoothstep(.99955,.9998,s)*2.4;return c;}
vec3 clouds(vec3 d,vec3 c){if(d.y<.015)return c;vec2 u=d.xz/(d.y+.12)*1.15+vec2(T*.012,0.);float n=0.,a=.5;vec2 q=u*vec2(.7,1.6);for(int i=0;i<5;i++){n+=a*ns(q);q=q*2.03+7.1;a*=.5;}
 float k=smoothstep(.47,.78,n);float lit=smoothstep(.75,.45,n);vec3 cc=mix(vec3(.24,.15,.25),vec3(1.,.52,.33),lit*.85*pow(max(dot(d,SUN),0.),2.)+.12);return mix(c,cc,k*.8*smoothstep(.015,.12,d.y));}
void main(){vec2 u=(gl_FragCoord.xy*2.-R)/R.y;float rl=P.z;mat2 r=mat2(cos(rl),sin(rl),-sin(rl),cos(rl));u=r*u;
 vec3 o=vec3(P.x,P.y,P.w),d=normalize(vec3(u.x,u.y-.12,1.75));vec3 c=sky(d);
 float hz=0.;if(d.y<.02){float t0=(o.y-1.)/max(-d.y,1e-4),t1=(o.y+1.)/max(-d.y,1e-4);t0=max(t0,0.);t1=min(t1,900.);
  if(d.y<0.){float t=t0,ho=o.y+d.y*t0-sea(o.xz+d.xz*t0,4);for(int i=0;i<14;i++){float st=max(.02,ho*.55/max(-d.y+.25,.2));t+=st;if(t>t1){t=t1;break;}vec3 q=o+d*t;ho=q.y-sea(q.xz,4);if(ho<.01+t*.0006)break;}
   vec3 p=o+d*t;float e=.012+t*.0016;int n=t<60.?7:5;float h0=sea(p.xz,n);vec3 N=normalize(vec3(h0-sea(p.xz+vec2(e,0),n),e,h0-sea(p.xz+vec2(0,e),n)));N=normalize(mix(N,vec3(0,1,0),smoothstep(20.,500.,t)*.86));
   float fr=pow(1.-max(dot(N,-d),0.),5.)*.93+.05;vec3 rf=reflect(d,N);rf.y=abs(rf.y);vec3 w=vec3(.035,.045,.085)+vec3(.20,.09,.09)*max(h0+.35,0.)*.5;c=mix(w,sky(rf),fr);
   float sp=pow(max(dot(rf,SUN),0.),260.);c+=vec3(1.,.68,.4)*sp*2.6;hz=1.-exp(-t*t*.0000085);c=mix(c,sky(normalize(vec3(d.x,.006,d.z))),hz);}}
 else c=clouds(d,c);
 for(int i=0;i<5;i++){vec3 g=G[i];float z=g.z-o.z;if(z<.2)continue;vec2 q=o.xy+d.xy/d.z*z-g.xy;float l=length(q),px=z/R.y;float a=smoothstep(.055+px*2.5,.02,abs(l-1.5));float fade=smoothstep(170.,60.,z);
  c+=vec3(1.,.80,.55)*(a*1.5+.05/(.05+abs(l-1.5)*abs(l-1.5)*9.)*.45*(1.+B*.8))*fade;}
 c=c*(1.05-.22*dot(u,u)*.35);c=1.-exp(-c*1.35);c=pow(c,vec3(.94));c+=(h1(gl_FragCoord.xy+T)-.5)*.018;gl_FragColor=vec4(c,1.);}`;
export function makeSea(cv, box, on){
  const gl = cv.getContext('webgl', {antialias: false, powerPreference: 'high-performance'}); if (!gl) return null;
  const sh = (t, s) => { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(o)); return o; };
  const p = gl.createProgram(); gl.attachShader(p, sh(gl.VERTEX_SHADER, 'attribute vec2 a;void main(){gl_Position=vec4(a,0.,1.);}')); gl.attachShader(p, sh(gl.FRAGMENT_SHADER, FS)); gl.linkProgram(p); gl.useProgram(p);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW); gl.enableVertexAttribArray(0); gl.bindAttribLocation(p, 0, 'a'); gl.vertexAttribPointer(gl.getAttribLocation(p, 'a'), 2, gl.FLOAT, false, 0, 0);
  const U = n => gl.getUniformLocation(p, n), u = {R: U('R'), T: U('T'), B: U('B'), P: U('P'), G: U('G[0]')};
  let mx = .5, my = .45, man = 0, x = 0, y = 2.6, roll = 0, z = 0, t = 0, last = 0, got = 0, scale = 1, slow = 0, rs = [];
  const ring = i => ({x: Math.sin(i * 1.7) * 4.2, y: 2.9 + Math.sin(i * 2.6) * .95, z: 34 + i * 27, i}); let ni = 0; while (rs.length < 5) rs.push(ring(ni++));
  box.addEventListener('pointermove', e => { mx = e.clientX / innerWidth; my = e.clientY / innerHeight; man = performance.now(); });
  return (now, beat, live) => {
    const dt = Math.min(.05, (now - last) / 1000 || .016); last = now; const W = Math.round((box.clientWidth || innerWidth) * Math.min(1, devicePixelRatio) * .8 * scale), H = Math.round((box.clientHeight || innerHeight) * Math.min(1, devicePixelRatio) * .8 * scale);
    if (cv.width !== W || cv.height !== H){ cv.width = W; cv.height = H; gl.viewport(0, 0, W, H); }
    slow = slow * .95 + (dt > .024 ? .05 : 0); if (slow > .5 && scale > .45){ scale *= .8; slow = 0; }   // 跑不動就降解析度
    const auto = now - man > 2500, n = rs.find(r => r.z > z + 1), ax = auto ? Math.max(-1, Math.min(1, (n.x - x) * .7)) : (mx - .5) * 2, ay = auto ? Math.max(-1, Math.min(1, (n.y - y) * .9)) : (.5 - my) * 2;
    t += dt; z += dt * 15; x = Math.max(-9, Math.min(9, x + ax * dt * 7)); y = Math.max(1.5, Math.min(6.2, y + ay * dt * 4)); roll += (-ax * .34 - roll) * Math.min(1, dt * 4);
    for (const r of rs) if (!r.done && r.z < z + .3){ r.done = 1; if (Math.hypot(r.x - x, r.y - y) < 1.75){ got++; on.ring(got); } }
    while (rs[0].z < z - 2){ rs.shift(); rs.push(ring(ni++)); }
    on.hud(Math.round(y * 12), got, auto ? null : [mx, my]);
    gl.uniform2f(u.R, W, H); gl.uniform1f(u.T, t); gl.uniform1f(u.B, beat); gl.uniform4f(u.P, x, y, roll, z); gl.uniform3fv(u.G, rs.flatMap(r => [r.x, r.y, r.done ? -1e3 : r.z])); gl.drawArrays(gl.TRIANGLES, 0, 3);
  };
}
