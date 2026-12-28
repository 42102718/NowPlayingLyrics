// 唱片的溝槽：鑽進去看，兩邊的牆就是聲音的形狀。五道光 (五個歌詞庫) 在唱針前面收成一道。
const FS = `precision highp float;uniform vec2 R,M;uniform float T,K,B;const float P=5.2,D=2.9;
float h1(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float ns(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h1(i),h1(i+vec2(1,0)),f.x),mix(h1(i+vec2(0,1)),h1(i+1.),f.x),f.y);}
float wig(float z,float id){float e=.35+.65*sin(z*.045+id*2.1)*sin(z*.045+id*2.1);return e*(sin(z*.42+id*1.7)*.34+sin(z*.93+id*4.)*.17+sin(z*2.1+id*.6)*.06)+sin(z*.031+id*.2)*.9;}
float hgt(vec2 p){float id=floor(p.x/P+.5);float x=p.x-id*P-wig(p.y,id)*.8;float w=1.+.14*sin(p.y*.77+id*3.);float d=abs(x);float v=D-d*1.42*w;v=.5*(v+sqrt(v*v+.05));float b=sqrt(d*d+.03);return -v+.0*b;}
float cone(vec3 p){float r=length(p.xz);float t=dot(vec2(r,p.y),vec2(.86,-.5));return max(t-.06,p.y-2.5);}
float cap(vec3 p,vec3 a,vec3 b,float r){vec3 q=p-a,c=b-a;return length(q-c*clamp(dot(q,c)/dot(c,c),0.,1.))-r;}
vec3 N0;float sz;
vec2 stylus(vec3 p){vec3 q=p-vec3(wig(sz,0.)*.8,-D+.32,sz);float a=cone(q);float s=length(q-vec3(0,.1,0))-.13;a=min(a,s);float b=cap(q,vec3(0,2.7,-.1),vec3(.7,7.,22.),.62);return a<b?vec2(a,1.):vec2(b,2.);}
vec3 sky(vec3 d,float r){float y=d.y;vec3 c=mix(vec3(.55,.20,.075),vec3(.075,.026,.018),smoothstep(-.05,.55,y));c+=vec3(1.,.55,.25)*exp(-pow(length(d.xy-vec2(.16,.13))*(4.2-r*2.),2.))*1.9;c+=vec3(1.,.72,.5)*smoothstep(.12+r*.1,.0,abs(d.x+.55+d.y*.35))*smoothstep(.1,.5,y)*.75;return c;}
float path(float i,float z){float kk=smoothstep(.3,1.,K);float k=smoothstep(sz-mix(5.,66.,kk)-4.,sz-mix(2.,40.,kk),z);return mix(i*1.55+sin(z*.11+i*2.)*.5*sign(i+.01),wig(z,0.)*.8,k);}
void main(){vec2 u=(gl_FragCoord.xy*2.-R)/R.y;float cz=T*4.5;sz=cz+21.;float y0=mix(1.5,-.75,smoothstep(0.,.8,K));vec3 o=vec3(wig(cz,0.)*.8*smoothstep(1.4,-.6,y0)+M.x*.35,y0+M.y*.25,cz);
 vec3 ta=vec3(mix(wig(cz+13.,0.)*.8,0.,.35)+M.x*1.4,mix(-1.6,-.7,smoothstep(0.,.8,K))+M.y*.7,cz+13.);vec3 f=normalize(ta-o),r=normalize(cross(vec3(.06*sin(T*.3)+M.x*.05,1,0),f)),v=cross(f,r);vec3 d=normalize(f*1.55+r*u.x+v*u.y);
 float t=.05,m=0.,g=0.;bool hit=false;for(int i=0;i<96;i++){vec3 p=o+d*t;float h=(p.y-hgt(p.xz))*.52;vec2 s=stylus(p);g+=exp(-max(s.x,0.)*2.4)*.012*step(s.y,1.5);float q=min(h,s.x*.9);if(q<.0016+t*.0007){hit=true;m=s.x*.9<h?s.y:0.;break;}t+=q;if(t>130.||(p.y>.6&&d.y>0.&&t>60.))break;}
 vec3 c=sky(d,.0);vec3 lp=vec3(wig(sz,0.)*.8,-D+.75,sz-.55);vec3 gold=vec3(1.,.62,.27);
 if(hit){vec3 p=o+d*t,n;if(m<.5){float e=.012+t*.0022;float h=hgt(p.xz);n=normalize(vec3(h-hgt(p.xz+vec2(e,0)),e,h-hgt(p.xz+vec2(0,e))));
   float id=floor(p.x/P+.5);float dp=p.y;float fade=exp(-t*.05);float st=ns(vec2(dp*46.,p.z*.5+id*9.))-.5;float st2=ns(vec2(dp*15.,p.z*.16))-.5;n=normalize(n+vec3(.0,1.,.0)*(st*.34*fade+st2*.26)+vec3(0,0,1)*(ns(p.zx*vec2(3.1,2.))-.5)*.12*fade);
   float fr=.045+.95*pow(1.-max(dot(n,-d),0.),4.);vec3 rf=reflect(d,n);c=vec3(.011,.0075,.0075)+sky(rf,.6)*fr*1.05;
   float ao=smoothstep(-D-.1,-.2,p.y);c*=.22+.78*ao;vec3 L=lp-p;float dd=dot(L,L);L/=sqrt(dd);float df=max(dot(n,L),0.);float sp=pow(max(dot(n,normalize(L-d)),0.),38.);c+=gold*(df*.10+sp*1.7)*(1.+B*.7)*9./(dd+3.);
   float w=.034+t*.0011;for(int i=0;i<5;i++){float k=float(i)-2.;float x=p.x-path(k,p.z);float sl=length(vec2(1.,n.x/max(n.y,.2)));float a=abs(x)*min(sl,2.4);float pu=.55+.9*pow(.5+.5*sin(p.z*.55-T*7.+k*1.9),6.);vec3 lc=mix(gold,mix(vec3(1.,.42,.30),vec3(1.,.90,.70),float(i)*.25),.65);float vis=smoothstep(sz+.4,sz-.8,p.z);
     c+=lc*(smoothstep(w,w*.2,a)*2.2+.020/(a*a*2.+.022))*pu*vis*(.55+B*.35);}
  }else{vec2 e=vec2(.004,0);n=normalize(vec3(stylus(p+e.xyy).x-stylus(p-e.xyy).x,stylus(p+e.yxy).x-stylus(p-e.yxy).x,stylus(p+e.yyx).x-stylus(p-e.yyx).x));float fr=pow(1.-max(dot(n,-d),0.),4.);vec3 rf=reflect(d,n);
   if(m<1.5){float in1=ns(p.xy*3.+n.xy*4.);c=vec3(.55,.30,.13)*(.35+.65*in1)+sky(rf,.1)*(.30+.7*fr)+sky(refract(d,n,.45),.4)*.5;c+=gold*exp(-(p.y+D-.3)*1.8)*2.2*(1.+B*.6);}else c=vec3(.42,.045,.05)*(.10+.5*max(dot(n,normalize(vec3(.4,.8,-.6))),0.))+sky(rf,.4)*(.05+fr);}
  c=mix(c,sky(normalize(vec3(d.x,max(d.y,.015),d.z)),.5)*.62,1.-exp(-pow(t*.0165,2.2)));}
 c+=gold*g*(1.+B);vec2 q=u;float du=0.;for(int i=0;i<3;i++){float fi=float(i);vec2 s=u*(2.2+fi*1.6)+vec2(T*.05*(1.+fi),-T*.09-fi*7.);vec2 id=floor(s);vec2 fq=fract(s)-.5-(vec2(h1(id),h1(id+7.))-.5)*.7;du+=smoothstep(.05+.03*fi,.0,length(fq))*step(.72,h1(id+3.))*(.10-.02*fi);}c+=vec3(1.,.72,.45)*du;
 c=1.-exp(-c*1.5);c*=1.-.24*dot(u*vec2(.55,.8),u*vec2(.55,.8));c+=(h1(gl_FragCoord.xy+fract(T))-.5)*.014;gl_FragColor=vec4(pow(max(c,0.),vec3(.92)),1.);}`;
export function shader(cv, fs, names, opt = {}){   // 滿版一張三角形的小引擎：溝槽和玻璃共用
  const gl = cv.getContext(opt.v2 ? 'webgl2' : 'webgl', {antialias: false, alpha: !!opt.alpha, premultipliedAlpha: true, powerPreference: 'high-performance'}); if (!gl) return null;
  const sh = (t, s) => { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(o)); return o; };
  const p = gl.createProgram(); gl.attachShader(p, sh(gl.VERTEX_SHADER, opt.v2 ? '#version 300 es\nin vec2 a;void main(){gl_Position=vec4(a,0.,1.);}' : 'attribute vec2 a;void main(){gl_Position=vec4(a,0.,1.);}')); gl.attachShader(p, sh(gl.FRAGMENT_SHADER, fs)); gl.bindAttribLocation(p, 0, 'a'); gl.linkProgram(p); gl.useProgram(p);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  const u = Object.fromEntries(names.map(n => [n, gl.getUniformLocation(p, n)])); let scale = 1, slow = 0, last = 0;
  return {gl, u, fit(now, res, min = .45){ const dt = now - last; last = now; if (dt < 200){ slow = slow * .95 + (dt > 24 ? .05 : 0); if (slow > .5 && scale > min){ scale *= .8; slow = 0; } } const d = Math.min(1, devicePixelRatio) * res * scale, W = Math.round(innerWidth * d), H = Math.round(innerHeight * d); if (cv.width !== W || cv.height !== H){ cv.width = W; cv.height = H; gl.viewport(0, 0, W, H); } return [W, H]; }, draw(){ gl.drawArrays(gl.TRIANGLES, 0, 3); }};
}
export function makeGroove(cv){
  const S = shader(cv, FS, ['R', 'M', 'T', 'K', 'B']); if (!S) return null; let mx = 0, my = 0, tx = 0, ty = 0, t = 0, last = 0; addEventListener('pointermove', e => { tx = e.clientX / innerWidth * 2 - 1; ty = 1 - e.clientY / innerHeight * 2; });
  return (now, k, beat, play) => { const dt = Math.min(.05, (now - last) / 1000 || .016); last = now; t += dt * (play ? 1 : .15); mx += (tx - mx) * dt * 3; my += (ty - my) * dt * 3; const [W, H] = S.fit(now, .8); S.gl.uniform2f(S.u.R, W, H); S.gl.uniform2f(S.u.M, mx, my); S.gl.uniform1f(S.u.T, t + 6); S.gl.uniform1f(S.u.K, k); S.gl.uniform1f(S.u.B, beat); S.draw(); };
}
