// node cloud/fix/test/weather.test.mjs  —— 不用網路、不用授權碼：用假的氣象署回應測解析
import { get, parseForecast, parseStations, nearest, parseAlerts, twWeather } from "../src/weather.js";

let fail = 0;
const check = (name, ok, info = "") => { console.log((ok ? "OK  " : "BAD ") + name + (info ? "  " + info : "")); if (!ok) fail++; };

check("get 不分大小寫", get({ Records: { Location: [1] } }, "records", "location")[0] === 1);

const fc = { location: [{ locationName: "苗栗縣", weatherElement: [
  { elementName: "Wx", time: [{ startTime: "2026-12-01 06:00:00", endTime: "2026-12-01 18:00:00", parameter: { parameterName: "多雲時晴", parameterValue: "3" } }] },
  { elementName: "PoP", time: [{ startTime: "2026-12-01 06:00:00", endTime: "2026-12-01 18:00:00", parameter: { parameterName: "20", parameterUnit: "百分比" } }] },
  { elementName: "MinT", time: [{ startTime: "x", endTime: "y", parameter: { parameterName: "15", parameterUnit: "C" } }] },
  { elementName: "MaxT", time: [{ startTime: "x", endTime: "y", parameter: { parameterName: "23", parameterUnit: "C" } }] },
  { elementName: "CI", time: [{ startTime: "x", endTime: "y", parameter: { parameterName: "舒適" } }] },
] }] };
const f = parseForecast(fc, "苗栗縣");
check("36 小時預報", f.length === 1 && f[0].wx === "多雲時晴" && f[0].pop === 20 && f[0].min === 15 && f[0].max === 23 && f[0].ci === "舒適", JSON.stringify(f[0]));

const st = { Station: [
  { StationName: "苗栗", StationId: "C0E750", ObsTime: { DateTime: "2026-12-01T10:00:00+08:00" },
    GeoInfo: { Coordinates: [{ CoordinateName: "TWD67", StationLatitude: 24.56, StationLongitude: 120.81 }, { CoordinateName: "WGS84", StationLatitude: 24.5643, StationLongitude: 120.8203 }], CountyName: "苗栗縣", TownName: "苗栗市" },
    WeatherElement: { Weather: "晴", AirTemperature: 18.4, RelativeHumidity: 70, Now: { Precipitation: 0 } } },
  { StationName: "壞的", GeoInfo: { Coordinates: [{ CoordinateName: "WGS84", StationLatitude: 24.56, StationLongitude: 120.82 }] }, WeatherElement: { AirTemperature: -99, Weather: "-99" } },
  { StationName: "臺北", GeoInfo: { Coordinates: [{ CoordinateName: "WGS84", StationLatitude: 25.04, StationLongitude: 121.51 }] }, WeatherElement: { AirTemperature: 17 } },
] };
const ss = parseStations(st);
check("測站：用 WGS84 座標", ss[0].lat === 24.5643 && ss[0].temp === 18.4 && ss[0].weather === "晴");
check("測站：-99 當成沒有資料", ss[1].temp === null && ss[1].weather === "");
const n = nearest(ss, 24.5602, 120.8214);
check("挑最近、有溫度的測站", n && n.station === "苗栗");
check("太遠的測站不算", nearest(ss, 22.0, 120.7) === null);

const al = { location: [{ locationName: "苗栗縣", hazardConditions: { hazards: [
  { info: { language: "zh", phenomena: "豪雨", significance: "特報" }, validTime: { startTime: "2026-12-01 08:00:00", endTime: "2026-12-01 20:00:00" } }] } },
  { locationName: "臺北市", hazardConditions: { hazards: [] } }] };
const a = parseAlerts(al, "苗栗縣");
check("特報", a.length === 1 && a[0].phenomena === "豪雨" && a[0].significance === "特報");
check("沒有特報", parseAlerts(al, "臺北市").length === 0);

// 大寫版的欄位也讀得懂
const fcCap = { Location: [{ LocationName: "苗栗縣", WeatherElement: [{ ElementName: "Wx", Time: [{ StartTime: "a", EndTime: "b", Parameter: { ParameterName: "晴" } }] }] }] };
check("大寫欄位也行", parseForecast(fcCap, "苗栗縣")[0].wx === "晴");

// 沒有授權碼：說清楚，不會去連
const r = await twWeather({}, { waitUntil() {} }, new URL("https://x/v1/tw-weather?county=苗栗縣"));
check("沒有授權碼時回覆錯誤", r.ok === false && /授權碼/.test(r.error));
const r2 = await twWeather({ CWA_KEY: "x" }, { waitUntil() {} }, new URL("https://x/v1/tw-weather?county=火星"));
check("不認得的縣市", r2.ok === false);

console.log(fail ? `${fail} 項失敗` : "全部通過");
process.exit(fail ? 1 : 0);
