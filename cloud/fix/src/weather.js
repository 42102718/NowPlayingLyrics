// 中央氣象署 開放資料轉接 (台灣的天氣)
//
// 授權碼 (CWA_KEY) 只放在這台 Worker 的祕密設定裡，不會出現在 Hummi 程式中。
// 一個縣市的資料 10 分鐘內只向氣象署問一次 (Cloudflare 邊緣快取)，使用者再多也不會多問。
//
// GET /v1/tw-weather?county=苗栗縣&lat=24.56&lon=120.82
//   → {ok, county, obs: {station, town, temp, weather, humidity, rain, time} | null,
//      today: [{start, end, wx, pop, min, max, ci}] (今明 36 小時，3 段),
//      alerts: [{phenomena, significance, start, end}]}
//
// 氣象署 2024 年改過欄位的大小寫：讀的時候兩種都接受 (get())。

const BASE = "https://opendata.cwa.gov.tw/api/v1/rest/datastore/";
export const COUNTIES = ["臺北市", "新北市", "基隆市", "桃園市", "新竹市", "新竹縣", "苗栗縣", "臺中市", "彰化縣", "南投縣", "雲林縣",
  "嘉義市", "嘉義縣", "臺南市", "高雄市", "屏東縣", "宜蘭縣", "花蓮縣", "臺東縣", "澎湖縣", "金門縣", "連江縣"];
const TTL = 600; // 秒

// 不分大小寫拿欄位：get(o, "records", "location")
export function get(o, ...path) {
  for (const k of path) {
    if (o == null || typeof o !== "object") return undefined;
    if (k in o) { o = o[k]; continue; }
    const lk = String(k).toLowerCase();
    const hit = Object.keys(o).find((x) => x.toLowerCase() === lk);
    o = hit === undefined ? undefined : o[hit];
  }
  return o;
}
const arr = (x) => (Array.isArray(x) ? x : x == null ? [] : [x]);
const num = (x) => {
  const v = parseFloat(x);
  return Number.isFinite(v) && v > -90 ? v : null; // 氣象署用 -99 / -999 表示沒有資料
};

async function cwa(env, id, params) {
  const u = new URL(BASE + id);
  u.searchParams.set("Authorization", env.CWA_KEY);
  u.searchParams.set("format", "JSON");
  for (const [k, v] of Object.entries(params || {})) u.searchParams.set(k, v);
  const r = await fetch(u, { cf: { cacheTtl: TTL, cacheEverything: true } });
  if (!r.ok) throw new Error(`氣象署 ${id} 回應 ${r.status}`);
  const d = await r.json();
  if (String(get(d, "success")) === "false") throw new Error(`氣象署 ${id} 失敗`);
  return get(d, "records") || {};
}

// 縣市今明 36 小時預報 (F-C0032-001)
export function parseForecast(records, county) {
  const loc = arr(get(records, "location")).find((l) => get(l, "locationName") === county) || arr(get(records, "location"))[0];
  if (!loc) return [];
  const els = {};
  for (const e of arr(get(loc, "weatherElement"))) els[get(e, "elementName")] = arr(get(e, "time"));
  const base = els.Wx || els.MinT || [];
  return base.map((t, i) => {
    const p = (name) => {
      const x = (els[name] || [])[i];
      return x ? get(x, "parameter", "parameterName") : undefined;
    };
    return { start: get(t, "startTime"), end: get(t, "endTime"), wx: p("Wx") || "", pop: num(p("PoP")), min: num(p("MinT")), max: num(p("MaxT")), ci: p("CI") || "" };
  });
}

// 氣象站即時觀測 (O-A0003-001)：全部測站整理成小清單，再挑最近的
export function parseStations(records) {
  const out = [];
  for (const s of arr(get(records, "Station"))) {
    const coords = arr(get(s, "GeoInfo", "Coordinates"));
    const c = coords.find((x) => String(get(x, "CoordinateName") || "").toUpperCase() === "WGS84") || coords[0];
    const lat = num(get(c, "StationLatitude")), lon = num(get(c, "StationLongitude"));
    if (lat == null || lon == null) continue;
    const we = get(s, "WeatherElement") || {};
    out.push({
      station: get(s, "StationName") || "", county: get(s, "GeoInfo", "CountyName") || "", town: get(s, "GeoInfo", "TownName") || "",
      lat, lon, time: get(s, "ObsTime", "DateTime") || "",
      temp: num(get(we, "AirTemperature")), weather: (() => { const w = get(we, "Weather"); return w && !/^-?9+$/.test(String(w)) ? String(w) : ""; })(),
      humidity: num(get(we, "RelativeHumidity")), rain: num(get(we, "Now", "Precipitation")),
    });
  }
  return out;
}

export function nearest(stations, lat, lon) {
  let best = null, bd = Infinity;
  for (const s of stations) {
    if (s.temp == null) continue;
    const d = (s.lat - lat) ** 2 + ((s.lon - lon) * Math.cos((lat * Math.PI) / 180)) ** 2;
    if (d < bd) [best, bd] = [s, d];
  }
  return best && Math.sqrt(bd) * 111 < 40 ? best : null; // 40 公里內才算
}

// 天氣特報 (W-C0033-001)
export function parseAlerts(records, county) {
  const loc = arr(get(records, "location")).find((l) => get(l, "locationName") === county);
  if (!loc) return [];
  return arr(get(loc, "hazardConditions", "hazards")).map((h) => ({
    phenomena: get(h, "info", "phenomena") || "", significance: get(h, "info", "significance") || "",
    start: get(h, "validTime", "startTime") || "", end: get(h, "validTime", "endTime") || "",
  })).filter((a) => a.phenomena);
}

async function cached(ctx, key, fn) {
  const cache = caches.default;
  const ck = new Request("https://cache.hummi/tw/" + encodeURIComponent(key));
  const hit = await cache.match(ck);
  if (hit) return hit.json();
  const data = await fn();
  ctx.waitUntil(cache.put(ck, new Response(JSON.stringify(data), { headers: { "cache-control": `public, max-age=${TTL}` } })));
  return data;
}

export async function twWeather(env, ctx, url) {
  if (!env.CWA_KEY) return { ok: false, error: "沒有設定氣象署授權碼" };
  const county = (url.searchParams.get("county") || "").replace(/台/g, "臺");
  if (!COUNTIES.includes(county)) return { ok: false, error: "不認得這個縣市" };
  const lat = parseFloat(url.searchParams.get("lat")), lon = parseFloat(url.searchParams.get("lon"));
  const inTw = Number.isFinite(lat) && Number.isFinite(lon) && lat > 21 && lat < 27 && lon > 118 && lon < 123;
  const [today, alerts, stations] = await Promise.all([
    cached(ctx, "fc/" + county, async () => parseForecast(await cwa(env, "F-C0032-001", { locationName: county }), county)).catch(() => []),
    cached(ctx, "al/" + county, async () => parseAlerts(await cwa(env, "W-C0033-001", { locationName: county }), county)).catch(() => []),
    inTw ? cached(ctx, "obs", async () => parseStations(await cwa(env, "O-A0003-001", {}))).catch(() => []) : [],
  ]);
  const obs = inTw ? nearest(stations, lat, lon) : null;
  if (!today.length && !obs) return { ok: false, error: "氣象署暫時沒有回應" };
  return { ok: true, county, obs: obs && { station: obs.station, town: obs.town, temp: obs.temp, weather: obs.weather, humidity: obs.humidity, rain: obs.rain, time: obs.time }, today, alerts };
}
