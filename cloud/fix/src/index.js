// Hummi 雲端共用修正 (Cloudflare Worker + D1)
//
// 每個使用者的修正變成大家的：
//   pick  = 這首歌手動換成哪個版本的歌詞 (只存「哪個網站的第幾號」，不存歌詞內容)
//   align = 這個版本的歌詞時間要怎麼移 (a × 原本時間 + b)
// 很多人 (不同網路) 修得差不多才算數，一個人亂傳不會影響別人。
//
// 隱私：
//   ・歌名、歌手在 Hummi 那邊就先變成雜湊 (k)，這裡看不到歌名
//   ・不存 IP：只存「IP + 祕密鹽」的雜湊，用來數「有幾個不同的人」和擋濫用
//   ・安裝 ID 是 Hummi 隨機產生的，這裡也只存它的雜湊
//
// GET  /v1/fix?k=<24 hex>         → {"pick": {...} | null, "align": {...} | null}
// POST /v1/vote {k, kind, val, a, b, id}   (val 空字串 = 收回自己的修正)
// GET  /v1/tw-weather?county=&lat=&lon=   台灣的天氣 (中央氣象署，見 weather.js)
// POST /v1/hear {u}                 → {"segs": [[開始, 結束, 文字], ...]}
//   u = Apple 公開的 30 秒試聽片段 (Hummi 用 iTunes 搜尋找到的原曲)。這裡用 Whisper 聽一次、存起來，
//   Hummi 用來知道「這 30 秒在原曲歌詞的第幾秒」，再跟正在播的伴奏比和弦，自動對準伴奏的歌詞時間。
//   使用者的聲音不會傳上來 (伴奏是在 Hummi 裡比對的)。

import { twWeather } from "./weather.js";

const SOURCES = new Set(["lrclib", "netease", "kugou", "qq", "lyricsplus"]);
const MIN_W = 2;          // 至少 2 個不同的人 (管理員一個人就算 2)
const PICK_SHARE = 0.6;   // 換版本：這個版本要佔 6 成以上
const ALIGN_TOL = 0.6;    // 對齊：跟中間值差 0.6 秒內才算「修得差不多」
const DAY_LIMIT = 400;    // 每個網路每天最多上傳幾次
const CACHE_S = 300;      // 查詢結果在 Cloudflare 邊緣快取 5 分鐘

const json = (d, status = 200, extra = {}) =>
  new Response(JSON.stringify(d), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "access-control-allow-origin": "*", ...extra },
  });

async function sha(s) {
  const b = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s));
  return [...new Uint8Array(b)].slice(0, 8).map((x) => x.toString(16).padStart(2, "0")).join("");
}

const median = (xs) => {
  const s = [...xs].sort((p, q) => p - q);
  const m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};

// 同一個網路 (iph) 只算一次；管理員算 2
const weight = (rows) => {
  const seen = new Map();
  for (const r of rows) seen.set(r.iph, r.iph === "admin" ? 2 : 1);
  let w = 0;
  for (const v of seen.values()) w += v;
  return w;
};

export function consensus(rows) {
  const out = { pick: null, align: null };
  const picks = rows.filter((r) => r.kind === "pick" && r.val);
  if (picks.length) {
    const by = new Map();
    for (const r of picks) (by.get(r.val) || by.set(r.val, []).get(r.val)).push(r);
    const total = weight(picks);
    let best = null, bw = 0;
    for (const [val, rs] of by) {
      const w = weight(rs);
      if (w > bw) [best, bw] = [val, w];
    }
    if (bw >= MIN_W && bw >= PICK_SHARE * total) out.pick = { ref: JSON.parse(best), n: bw };
  }
  const al = rows.filter((r) => r.kind === "align" && r.val);
  if (al.length) {
    const by = new Map();
    for (const r of al) (by.get(r.val) || by.set(r.val, []).get(r.val)).push(r);
    let sig = null, sw = 0;
    for (const [val, rs] of by) {
      const w = weight(rs);
      if (w > sw) [sig, sw] = [val, w];
    }
    const rs = by.get(sig);
    const a = median(rs.map((r) => r.a)), b = median(rs.map((r) => r.b));
    const near = rs.filter((r) => Math.abs(r.b - b) <= ALIGN_TOL && Math.abs(r.a - a) <= 0.01);
    const w = weight(near);
    if (w >= MIN_W)
      out.align = {
        sig,
        a: Math.round(median(near.map((r) => r.a)) * 10000) / 10000,
        b: Math.round(median(near.map((r) => r.b)) * 1000) / 1000,
        n: w,
      };
  }
  return out;
}

function checkVote(d) {
  if (!d || typeof d !== "object") return "格式錯誤";
  if (!/^[0-9a-f]{24}$/.test(d.k || "")) return "k 錯誤";
  if (!/^[0-9a-f-]{16,40}$/.test(d.id || "")) return "id 錯誤";
  if (d.kind === "pick") {
    if (d.val === "") return null;
    let ref;
    try { ref = JSON.parse(d.val); } catch { return "val 錯誤"; }
    if (typeof d.val !== "string" || d.val.length > 400 || !ref || !SOURCES.has(ref.source)) return "val 錯誤";
    return null;
  }
  if (d.kind === "align") {
    if (d.val === "") return null;
    if (typeof d.val !== "string" || d.val.length > 200) return "val 錯誤";
    if (!(typeof d.a === "number" && d.a >= 0.85 && d.a <= 1.15)) return "a 錯誤";
    if (!(typeof d.b === "number" && d.b >= -180 && d.b <= 180)) return "b 錯誤";
    return null;
  }
  return "kind 錯誤";
}

const HEAR_HOST = /^https:\/\/audio-ssl\.itunes\.apple\.com\/itunes-assets\/[\w\/.\-]+\.(m4a|aac|mp3)$/;
const HEAR_MAX = 3_000_000;  // 試聽片段大約 0.5 ~ 1.5 MB

function b64(buf) {
  let s = "";
  for (let i = 0; i < buf.length; i += 32768) s += String.fromCharCode(...buf.subarray(i, i + 32768));
  return btoa(s);
}

async function hear(env, u) {
  const row = await env.DB.prepare("SELECT segs FROM hear WHERE u = ?").bind(u).first();
  if (row) return JSON.parse(row.segs);
  const r = await fetch(u);
  if (!r.ok) throw new Error("下載試聽片段失敗 " + r.status);
  const buf = new Uint8Array(await r.arrayBuffer());
  if (buf.length > HEAR_MAX) throw new Error("試聽片段太大");
  const out = await env.AI.run("@cf/openai/whisper-large-v3-turbo", { audio: b64(buf) });
  const segs = (out.segments || [])
    .map((g) => {
      const w = (g.words || []).find((x) => (x.word || "").trim());
      return [Math.round((w ? w.start : g.start) * 100) / 100, Math.round(g.end * 100) / 100, (g.text || "").trim().slice(0, 200)];
    })
    .filter((g) => g[2]);
  if (segs.length) await env.DB.prepare("INSERT OR REPLACE INTO hear (u, segs, ts) VALUES (?, ?, ?)").bind(u, JSON.stringify(segs), Date.now()).run();
  return segs;
}

async function getFix(env, k) {
  const { results } = await env.DB.prepare("SELECT kind, val, a, b, iph FROM votes WHERE k = ?").bind(k).all();
  return consensus(results || []);
}

export default {
  async fetch(req, env, ctx) {
    const url = new URL(req.url);
    if (req.method === "OPTIONS") return json({}, 204, { "access-control-allow-headers": "content-type" });
    if (url.pathname === "/v1/health") return json({ ok: true });

    if (url.pathname === "/v1/tw-weather" && req.method === "GET") {
      try {
        const d = await twWeather(env, ctx, url);
        return json(d, d.ok ? 200 : 503, d.ok ? { "cache-control": "public, max-age=300" } : {});
      } catch (e) {
        return json({ ok: false, error: String((e && e.message) || e) }, 502);
      }
    }

    if (url.pathname === "/v1/fix" && req.method === "GET") {
      const k = url.searchParams.get("k") || "";
      if (!/^[0-9a-f]{24}$/.test(k)) return json({ error: "k 錯誤" }, 400);
      const cache = caches.default;
      const ck = new Request(`https://cache.hummi/fix/${k}`);
      const hit = await cache.match(ck);
      if (hit) return hit;
      const res = json(await getFix(env, k), 200, { "cache-control": `public, max-age=${CACHE_S}` });
      ctx.waitUntil(cache.put(ck, res.clone()));
      return res;
    }

    if (url.pathname === "/v1/hear" && req.method === "POST") {
      if ((req.headers.get("content-length") | 0) > 1000) return json({ error: "太大" }, 413);
      let d;
      try { d = await req.json(); } catch { return json({ error: "格式錯誤" }, 400); }
      const u = (d && d.u) || "";
      if (typeof u !== "string" || u.length > 400 || !HEAR_HOST.test(u)) return json({ error: "u 錯誤" }, 400);
      const cache = caches.default;
      const ck = new Request("https://cache.hummi/hear2/" + (await sha(u)));
      const hit = await cache.match(ck);
      if (hit) return hit;
      const known = await env.DB.prepare("SELECT 1 FROM hear WHERE u = ?").bind(u).first();
      if (!known) {  // 第一次聽這個片段才要花 AI 的錢：算進每天的上傳次數
        const ip = req.headers.get("cf-connecting-ip") || "";
        const iph = await sha((env.SALT || "hummi") + "|ip|" + ip);
        const day = Math.floor(Date.now() / 86400000);
        const rl = await env.DB.prepare(
          "INSERT INTO rl (iph, day, n) VALUES (?, ?, 1) ON CONFLICT(iph, day) DO UPDATE SET n = n + 1 RETURNING n"
        ).bind(iph, day).first();
        if (rl && rl.n > DAY_LIMIT) return json({ error: "今天上傳太多次了" }, 429);
      }
      let segs;
      try { segs = await hear(env, u); } catch (e) { return json({ error: String(e && e.message || e) }, 502); }
      const res = json({ segs }, 200, segs.length ? { "cache-control": "public, max-age=86400" } : {});
      if (segs.length) ctx.waitUntil(cache.put(ck, res.clone()));
      return res;
    }

    if (url.pathname === "/v1/vote" && req.method === "POST") {
      if ((req.headers.get("content-length") | 0) > 2000) return json({ error: "太大" }, 413);
      let d;
      try { d = await req.json(); } catch { return json({ error: "格式錯誤" }, 400); }
      const bad = checkVote(d);
      if (bad) return json({ error: bad }, 400);
      const admin = env.ADMIN && req.headers.get("x-hummi-admin") === env.ADMIN;
      const ip = req.headers.get("cf-connecting-ip") || "";
      const iph = admin ? "admin" : await sha((env.SALT || "hummi") + "|ip|" + ip);
      const who = await sha((env.SALT || "hummi") + "|id|" + d.id);
      const day = Math.floor(Date.now() / 86400000);
      const rl = await env.DB.prepare(
        "INSERT INTO rl (iph, day, n) VALUES (?, ?, 1) ON CONFLICT(iph, day) DO UPDATE SET n = n + 1 RETURNING n"
      ).bind(iph, day).first();
      if (!admin && rl && rl.n > DAY_LIMIT) return json({ error: "今天上傳太多次了" }, 429);
      if (d.val === "") {
        await env.DB.prepare("DELETE FROM votes WHERE k = ? AND kind = ? AND who = ?").bind(d.k, d.kind, who).run();
      } else {
        await env.DB.prepare(
          "INSERT INTO votes (k, kind, who, val, a, b, iph, ts) VALUES (?, ?, ?, ?, ?, ?, ?, ?) " +
          "ON CONFLICT(k, kind, who) DO UPDATE SET val = excluded.val, a = excluded.a, b = excluded.b, iph = excluded.iph, ts = excluded.ts"
        ).bind(d.k, d.kind, who, d.val, d.kind === "align" ? d.a : null, d.kind === "align" ? d.b : null, iph, Date.now()).run();
      }
      if (Math.random() < 0.01) ctx.waitUntil(env.DB.prepare("DELETE FROM rl WHERE day < ?").bind(day - 2).run());
      ctx.waitUntil(caches.default.delete(new Request(`https://cache.hummi/fix/${d.k}`)));
      return json({ ok: true, fix: await getFix(env, d.k) });
    }
    return json({ error: "not found" }, 404);
  },
};
