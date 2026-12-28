// 示範用的飛行：海、天空、漂在海上的燈環是一起用光線追蹤拍的六秒循環；滑鼠轉的是飛機的機頭。
const GATES = [1.5, 4.5];   // 影片裡穿過燈環的時間 (秒)
export function makeSea(box, on){
  const vid = document.createElement('video'), small = innerWidth < 900; Object.assign(vid, {muted: true, loop: true, playsInline: true, preload: 'auto', poster: '/film/sea.avif', src: small ? '/film/sea-s.mp4' : '/film/sea.mp4'}); vid.className = 'seav'; vid.setAttribute('muted', ''); vid.setAttribute('aria-hidden', 'true'); vid.disablePictureInPicture = true; box.prepend(vid);
  let mx = .5, my = .5, man = -1e9, last = 0, got = 0, stop = 0, vx = 0, vy = 0, roll = 0, lt = 0;
  box.addEventListener('pointermove', e => { mx = e.clientX / innerWidth; my = e.clientY / innerHeight; man = performance.now(); });
  return now => {
    const dt = Math.min(.05, (now - last) / 1000 || .016), t = vid.currentTime, auto = now - man > 2500, e = 1 - Math.exp(-dt * 3.2); last = now; if (vid.paused) vid.play().catch(() => {}); clearTimeout(stop); stop = setTimeout(() => vid.pause(), 1500);
    const ax = auto ? 0 : (mx - .5) * 2, ay = auto ? 0 : (.5 - my) * 2; vx += (ax - vx) * e; vy += (ay - vy) * e; roll += (vx * .06 - roll) * e;
    if (lt && t !== lt) for (const g of GATES) if (t > lt ? lt < g && t >= g && t - lt < 1 : g > lt || g <= t) on.ring(++got); lt = t;
    on.hud((3.35 + .16 * Math.sin(t / 6 * 6.283) + vy * .3).toFixed(1));
    const VW = box.clientWidth || innerWidth, VH = box.clientHeight || innerHeight, s = Math.max(VW / 3, VH / 2) * 1.2, w = s * 3, h = s * 2, sx = (w - VW) / 2, ox = -vx * Math.min(sx, w * .06), oy = vy * h * .03;
    vid.style.width = w + 'px'; vid.style.height = h + 'px'; vid.style.transform = `translate(${(VW - w) / 2 + ox}px,${(VH - h) / 2 + oy}px) rotate(${-roll}rad)`;
  };
}
