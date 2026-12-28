// 示範用的飛行：海面和天空是光線追蹤拍好的六秒循環，光環、轉向和倒影在上面即時畫。
export function makeSea(cv, box, on){
  const vid = document.createElement('video'), g = cv.getContext('2d'), small = innerWidth < 900; Object.assign(vid, {muted: true, loop: true, playsInline: true, preload: 'auto', poster: '/film/sea.avif', src: small ? '/film/sea-s.mp4' : '/film/sea.mp4'}); vid.className = 'seav'; vid.setAttribute('muted', ''); vid.setAttribute('aria-hidden', 'true'); vid.disablePictureInPicture = true; cv.before(vid);
  const HZ = .4685, SP = 96 / 6; let mx = .5, my = .45, man = 0, x = 0, y = 2.6, roll = 0, z = 0, last = 0, got = 0, rs = [], stop = 0, vx = 0, vy = 0;
  const ring = i => ({x: Math.sin(i * 1.7) * 4.2, y: 2.9 + Math.sin(i * 2.6) * .95, z: 34 + i * 27, i, hit: 0}); let ni = 0; while (rs.length < 5) rs.push(ring(ni++));
  box.addEventListener('pointermove', e => { mx = e.clientX / innerWidth; my = e.clientY / innerHeight; man = performance.now(); });
  return (now, beat) => {
    const dt = Math.min(.05, (now - last) / 1000 || .016); last = now; if (vid.paused) vid.play().catch(() => {}); clearTimeout(stop); stop = setTimeout(() => vid.pause(), 1500);
    const VW = box.clientWidth || innerWidth, VH = box.clientHeight || innerHeight, d = Math.min(1.5, devicePixelRatio), W = Math.round(VW * d), H = Math.round(VH * d); if (cv.width !== W || cv.height !== H){ cv.width = W; cv.height = H; }
    const auto = now - man > 2500, n = rs.find(r => r.z > z + 1), ax = auto ? Math.max(-1, Math.min(1, (n.x - x) * .7)) : (mx - .5) * 2, ay = auto ? Math.max(-1, Math.min(1, (n.y - y) * .9)) : (.5 - my) * 2, e = Math.min(1, dt * 3.4);
    z += dt * SP; x = Math.max(-9, Math.min(9, x + ax * dt * 7)); y = Math.max(1.5, Math.min(6.2, y + ay * dt * 4)); roll += (ax * .085 - roll) * e; vx += (ax - vx) * e; vy += (ay - vy) * e;
    for (const r of rs) if (!r.done && r.z < z + .3){ r.done = 1; if (Math.hypot(r.x - x, r.y - y) < 1.75){ got++; on.ring(got); } }
    while (rs[0].z < z - 2){ rs.shift(); rs.push(ring(ni++)); }
    on.hud(Math.round(y * 12), got, auto ? null : [mx, my]);
    const s = Math.max(VW / 3, VH / 2) * 1.2, vw = s * 3, vh = s * 2, ox = -vx * vw * .034 + (VW < VH ? -vw * .10 : 0), oy = vy * vh * .022 + (y - 3.6) * vh * .006, cx = VW / 2 + ox, hy = VH / 2 + oy + (HZ - .5) * vh, f = vw * .75;
    vid.style.width = vw + 'px'; vid.style.height = vh + 'px'; vid.style.transform = `translate(${(VW - vw) / 2 + ox}px,${(VH - vh) / 2 + oy}px) rotate(${-roll}rad)`;
    g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, W, H); g.setTransform(d, 0, 0, d, 0, 0); g.translate(VW / 2 + ox, VH / 2 + oy); g.rotate(-roll); g.translate(-VW / 2 - ox, -VH / 2 - oy); g.globalCompositeOperation = 'lighter';
    for (let i = rs.length - 1; i >= 0; i--){ const r = rs[i], q = r.z - z; if (r.done || q < .9) continue; const k = f / q, X = cx + (r.x - x) * k, Y = hy - (r.y - y) * k, R = 1.5 * k, a = Math.min(1, Math.max(0, (150 - q) / 90)) * Math.min(1, (q - .9) / 2); if (a <= 0) continue; const w = Math.max(1.1, .055 * k);
      const base = hy + y * k, Yr = hy + (r.y + y) * k * .96; if (Yr - R < VH + 40){ g.save(); g.beginPath(); g.rect(-VW, Math.max(hy + 2, base - R * .1), VW * 3, VH * 2); g.clip(); const m = 13; for (let j = 0; j < m; j++){ const t = (j + .5) / m * 2 - 1, half = Math.sqrt(1 - t * t) * R, yy = Yr + t * R, wob = Math.sin(now * .003 + j * 2.1 + r.i) * R * .10, len = R * (.16 + .5 * Math.abs(t) ** 3); g.strokeStyle = `rgba(255,176,96,${a * .20 * (1 - .5 * Math.abs(t))})`; g.lineWidth = Math.max(1, R * .055); g.lineCap = 'round'; for (const sd of [-1, 1]){ g.beginPath(); g.moveTo(X + sd * half + wob - len / 2, yy); g.lineTo(X + sd * half + wob + len / 2, yy); g.stroke(); } } g.restore(); }
      for (const [lw, al, c] of [[9, .035, '255,150,70'], [5, .07, '255,160,80'], [2.6, .20, '255,190,120'], [1, .95, '255,240,214']]){ g.strokeStyle = `rgba(${c},${a * al * (.85 + beat * .3)})`; g.lineWidth = w * lw; g.beginPath(); g.arc(X, Y, R, 0, 7); g.stroke(); } }
  };
}
