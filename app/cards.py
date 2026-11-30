"""膠囊翻頁的資料：月曆 (農曆、節日)、今天聽了什麼、天氣、電腦狀態。

膠囊在自己的執行緒畫圖，這裡的東西都要能從別的執行緒讀；會連網、會花時間的 (天氣) 在背景執行緒做。"""
import calendar
import datetime as dt
import json
import re
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

UA = "Hummi (lyrics app)"

# ───────────────────────── 月曆 ─────────────────────────
_LUNAR_M = "正二三四五六七八九十冬臘"
_LUNAR_D = ["初一", "初二", "初三", "初四", "初五", "初六", "初七", "初八", "初九", "初十",
            "十一", "十二", "十三", "十四", "十五", "十六", "十七", "十八", "十九", "二十",
            "廿一", "廿二", "廿三", "廿四", "廿五", "廿六", "廿七", "廿八", "廿九", "三十"]
_cal = None
_cal_failed = False
_lunar_cache = {}


def _lunar_cal():
    """Windows 內建的 .NET 農曆 (ChineseLunisolarCalendar)。載入不了就回傳 None (月曆照樣有，只是沒農曆)。"""
    global _cal, _cal_failed
    if _cal is None and not _cal_failed:
        try:
            try:
                import clr  # noqa: F401  (主程式的 pywebview 已經載好 .NET)
            except Exception:
                import pythonnet
                pythonnet.load("netfx")
                import clr  # noqa: F401
            from System.Globalization import ChineseLunisolarCalendar
            _cal = ChineseLunisolarCalendar()
        except Exception as e:
            print("[cards] 農曆載入失敗:", repr(e), flush=True)
            _cal_failed = True
    return _cal


def lunar(d):
    """西元日期 → (農曆月 1-12, 日 1-30, 是不是閏月)；算不出來回傳 None。"""
    if d in _lunar_cache:
        return _lunar_cache[d]
    c = _lunar_cal()
    out = None
    if c is not None:
        try:
            from System import DateTime
            t = DateTime(d.year, d.month, d.day)
            y, m, day = c.GetYear(t), c.GetMonth(t), c.GetDayOfMonth(t)
            leap = c.GetLeapMonth(y)  # 這一年有閏月時：月份編號在閏月 (含) 之後都多 1
            is_leap = bool(leap) and m == leap
            if leap and m >= leap:
                m -= 1
            out = (m, day, is_leap)
        except Exception:
            out = None
    if len(_lunar_cache) > 2000:
        _lunar_cache.clear()
    _lunar_cache[d] = out
    return out


def lunar_text(d):
    lu = lunar(d)
    if not lu:
        return ""
    m, day, leap = lu
    return f"農曆{'閏' if leap else ''}{_LUNAR_M[m - 1]}月{_LUNAR_D[day - 1]}"


def _term(year, c):
    """節氣的日期 (21 世紀的簡易公式，誤差在一天內)：[Y×0.2422 + C] − [Y/4]。"""
    y = year % 100
    return int(y * 0.2422 + c) - y // 4


def holidays(year):
    """{日期: (名稱, 是不是國定放假日)}：台灣的國定假日和常見節日 (不含補假、調整放假)。"""
    out = {}

    def add(d, name, off=False):
        if d in out and out[d][1] and not off:
            return  # 同一天已經有放假的節日 (例如 12/25 行憲紀念日 / 聖誕節)：放假的那個優先
        out[d] = (name, off)
    for m, d, name, off in [(1, 1, "元旦", True), (2, 14, "情人節", False), (2, 28, "和平紀念日", True),
                            (3, 8, "婦女節", False), (4, 4, "兒童節", True), (5, 1, "勞動節", True),
                            (8, 8, "父親節", False), (9, 28, "教師節", True), (10, 10, "國慶日", True),
                            (10, 25, "光復節", True), (10, 31, "萬聖節", False),
                            (12, 24, "平安夜", False), (12, 25, "行憲紀念日", True)]:
        add(dt.date(year, m, d), name, off)
    add(dt.date(year, 4, _term(year, 4.81)), "清明節", True)
    add(dt.date(year, 12, _term(year, 21.94)), "冬至")
    may1 = dt.date(year, 5, 1)  # 母親節：五月第二個星期日
    add(may1 + dt.timedelta(days=(6 - may1.weekday()) % 7 + 7), "母親節")
    if _lunar_cal() is not None:  # 農曆節日：掃一遍這一年 (有快取，很快)
        d = dt.date(year, 1, 1)
        while d.year == year:
            lu = lunar(d)
            if lu and not lu[2]:
                m, day = lu[0], lu[1]
                name = {(1, 1): ("春節", True), (1, 2): ("春節", True), (1, 3): ("春節", True), (1, 15): ("元宵節", False),
                        (5, 5): ("端午節", True), (7, 7): ("七夕", False), (7, 15): ("中元節", False),
                        (8, 15): ("中秋節", True), (9, 9): ("重陽節", False)}.get((m, day))
                if name:
                    add(d, *name)
                nxt = lunar(d + dt.timedelta(days=1))
                if m == 12 and nxt and nxt[0] == 1 and nxt[1] == 1:
                    add(d, "除夕", True)
            d += dt.timedelta(days=1)
    return out


_hol_cache = {}


def holiday(d):
    if d.year not in _hol_cache:
        _hol_cache[d.year] = holidays(d.year)
    return _hol_cache[d.year].get(d)


def next_holiday(d, within=120):
    """今天之後最近的國定放假日：(日期, 名稱)。"""
    for i in range(1, within):
        x = d + dt.timedelta(days=i)
        h = holiday(x)
        if h and h[1]:
            return x, h[0]
    return None


def month_grid(year, month):
    """月曆格子 (星期日開頭)：[[date 或 None]*7, ...]。"""
    cal = calendar.Calendar(firstweekday=6)
    return [[d if d.month == month else None for d in week] for week in cal.monthdatescalendar(year, month)]


# ───────────────────────── 今天聽了什麼 ─────────────────────────
PLAY_SEC = 30  # 聽超過 30 秒才算聽了一首


def _main_artist(a):
    for sep in (", ", "、", " & ", " feat. ", " ft. ", " x ", "；", ";", "/"):
        if sep in a:
            a = a.split(sep)[0]
    return a.strip()


class ListenStats:
    """每天聽了幾首、多久、哪些歌手 (只存在這台電腦)。伺服器每 0.2 秒呼叫 tick()。"""

    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()
        try:
            self.days = json.loads(self.path.read_text(encoding="utf-8")).get("days", {})
        except Exception:
            self.days = {}
        self.cur_id = None
        self.cur_sec = 0.0
        self.counted = False
        self.dirty = False
        self.saved_at = time.time()

    def tick(self, track, playing, secs):
        if not track or not playing or secs <= 0 or secs > 5:
            return
        day = dt.date.today().isoformat()
        title, artist = (track.get("title") or "").strip(), (track.get("artist") or "").strip()
        if not title:
            return
        with self.lock:
            if track.get("track_id") != self.cur_id:
                self.cur_id, self.cur_sec, self.counted = track.get("track_id"), 0.0, False
            self.cur_sec += secs
            dd = self.days.setdefault(day, {"sec": 0.0, "plays": 0, "songs": {}, "artists": {}})
            dd["sec"] += secs
            k = f"{title}\u0000{artist}"
            s = dd["songs"].setdefault(k, {"sec": 0.0, "plays": 0})
            s["sec"] += secs
            ma = _main_artist(artist)
            if ma:
                dd["artists"][ma] = dd["artists"].get(ma, 0.0) + secs
            if not self.counted and self.cur_sec >= PLAY_SEC:
                self.counted = True
                dd["plays"] += 1
                s["plays"] += 1
            self.dirty = True
        if time.time() - self.saved_at > 60:
            self.save()

    def save(self):
        with self.lock:
            if not self.dirty:
                return
            keep = sorted(self.days)[-400:]  # 留一年多
            self.days = {k: self.days[k] for k in keep}
            data = json.dumps({"days": self.days}, ensure_ascii=False)
            self.dirty = False
            self.saved_at = time.time()
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(data, encoding="utf-8")
            tmp.replace(self.path)
        except Exception as e:
            print("[stats]", repr(e), flush=True)

    def summary(self):
        """{"plays", "sec", "artists": [(名字, 秒)], "top_song": (歌名, 歌手, 次數), "week": [(date, 秒)] 最近 7 天}"""
        today = dt.date.today()
        with self.lock:
            dd = self.days.get(today.isoformat()) or {"sec": 0.0, "plays": 0, "songs": {}, "artists": {}}
            arts = sorted(dd["artists"].items(), key=lambda x: -x[1])[:3]
            top = None
            if dd["songs"]:
                k, s = max(dd["songs"].items(), key=lambda x: (x[1]["plays"], x[1]["sec"]))
                t, _, a = k.partition("\u0000")
                top = (t, a, s["plays"])
            week = [(today - dt.timedelta(days=i), (self.days.get((today - dt.timedelta(days=i)).isoformat()) or {}).get("sec", 0.0))
                    for i in range(6, -1, -1)]
            return {"plays": dd["plays"], "sec": dd["sec"], "artists": arts, "top_song": top, "week": week}


# ───────────────────────── 天氣 (Open-Meteo，免費、不用註冊) ─────────────────────────
WMO = [((0,), "晴", "☀", "🌙"), ((1,), "大致晴朗", "🌤", "🌙"), ((2,), "多雲時晴", "⛅", "☁"), ((3,), "陰天", "☁", "☁"),
       ((45, 48), "有霧", "🌫", "🌫"), ((51, 53, 55, 56, 57), "毛毛雨", "🌦", "🌧"),
       ((61, 63, 65, 66, 67), "下雨", "🌧", "🌧"), ((71, 73, 75, 77), "下雪", "❄", "❄"),
       ((80, 81, 82), "陣雨", "🌦", "🌧"), ((85, 86), "陣雪", "🌨", "🌨"), ((95, 96, 99), "雷雨", "⛈", "⛈")]


def wx_icon(text, day=True):
    """氣象署的天氣文字 (多雲時陰短暫陣雨…) → 圖示。看不懂回傳 None。"""
    t = text or ""
    for keys, d_icon, n_icon in (("雷", "⛈", "⛈"), ("雪", "❄", "❄"), ("雨", "🌧", "🌧"), ("霧", "🌫", "🌫"),
                                 ("陰", "☁", "☁"), ("多雲", "⛅", "☁"), ("晴", "☀", "🌙")):
        if any(k in t for k in keys.split("|")):
            return d_icon if day else n_icon
    return None


def wmo(code, day=True):
    for codes, name, d_icon, n_icon in WMO:
        if code in codes:
            return name, d_icon if day else n_icon
    return "", "☁"


def _get(url, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


# Open-Meteo 的地名搜尋幾乎沒有台灣縣市的中文名字 (「苗栗縣」「新北市」都查不到)：常用的直接內建。
# (名稱, 緯度, 經度)；縣用縣政府所在地的位置
TW_PLACES = [
    ("臺北市", 25.0330, 121.5654), ("新北市", 25.0120, 121.4650), ("基隆市", 25.1276, 121.7392), ("桃園市", 24.9937, 121.3010),
    ("新竹市", 24.8138, 120.9675), ("新竹縣", 24.8387, 121.0177), ("苗栗縣", 24.5602, 120.8214), ("臺中市", 24.1477, 120.6736),
    ("彰化縣", 24.0809, 120.5385), ("南投縣", 23.9096, 120.6840), ("雲林縣", 23.7092, 120.4313), ("嘉義市", 23.4801, 120.4491),
    ("嘉義縣", 23.4588, 120.2930), ("臺南市", 22.9999, 120.2270), ("高雄市", 22.6273, 120.3014), ("屏東縣", 22.6727, 120.4880),
    ("宜蘭縣", 24.7570, 121.7530), ("花蓮縣", 23.9769, 121.6044), ("臺東縣", 22.7583, 121.1444), ("澎湖縣", 23.5711, 119.5793),
    ("金門縣", 24.4493, 118.3767), ("連江縣", 26.1602, 119.9499),
    # 常見的鄉鎮市區、景點
    ("板橋", 25.0118, 121.4627), ("三重", 25.0617, 121.4880), ("永和", 25.0080, 121.5160), ("中和", 24.9990, 121.4990),
    ("新店", 24.9670, 121.5420), ("新莊", 25.0360, 121.4500), ("淡水", 25.1690, 121.4410), ("汐止", 25.0630, 121.6400),
    ("中壢", 24.9653, 121.2250), ("竹北", 24.8387, 121.0177), ("頭份", 24.6878, 120.9030), ("竹南", 24.6860, 120.8780),
    ("豐原", 24.2520, 120.7180), ("員林", 23.9590, 120.5740), ("埔里", 23.9650, 120.9670), ("斗六", 23.7092, 120.4313),
    ("新營", 23.3100, 120.3160), ("鳳山", 22.6270, 120.3570), ("岡山", 22.7970, 120.2960), ("恆春", 22.0030, 120.7440),
    ("墾丁", 21.9450, 120.8010), ("羅東", 24.6770, 121.7666), ("礁溪", 24.8270, 121.7700), ("日月潭", 23.8670, 120.9160),
    ("阿里山", 23.5100, 120.8050), ("清境", 24.0550, 121.1620), ("九份", 25.1090, 121.8440), ("馬公", 23.5711, 119.5793),
]


TW_TOWN_COUNTY = {'板橋': '新北市', '三重': '新北市', '永和': '新北市', '中和': '新北市', '新店': '新北市', '新莊': '新北市', '淡水': '新北市', '汐止': '新北市', '中壢': '桃園市', '竹北': '新竹縣', '頭份': '苗栗縣', '竹南': '苗栗縣', '豐原': '臺中市', '員林': '彰化縣', '埔里': '南投縣', '斗六': '雲林縣', '新營': '臺南市', '鳳山': '高雄市', '岡山': '高雄市', '恆春': '屏東縣', '墾丁': '屏東縣', '羅東': '宜蘭縣', '礁溪': '宜蘭縣', '日月潭': '南投縣', '阿里山': '嘉義縣', '清境': '南投縣', '九份': '新北市', '馬公': '澎湖縣'}
TW_COUNTIES = [n for n, _, _ in TW_PLACES[:22]]


def tw_county(lat, lon):
    """台灣境內的座標屬於哪個縣市 (找最近的縣市政府，只用在地名不是內建表裡的時候)。"""
    if not (21 < lat < 27 and 118 < lon < 123):
        return None
    import math
    best = min(TW_PLACES[:22], key=lambda p: (p[1] - lat) ** 2 + ((p[2] - lon) * math.cos(math.radians(lat))) ** 2)
    return best[0]


def _tw_key(x):
    x = x.replace("台", "臺").strip()
    for suf in ("縣", "市", "鄉", "鎮", "區"):
        if len(x) > 2 and x.endswith(suf):
            x = x[:-1]
    return x


def tw_place(name):
    """台灣的縣市、鄉鎮：不用連網直接對照。「嘉義」「新竹」沒寫縣或市時當成市。"""
    q = name.replace("台", "臺").strip()
    for n, lat, lon in TW_PLACES:  # 完整名稱一樣 (嘉義縣 / 嘉義市 分得出來)
        if q == n:
            return {"name": n, "lat": lat, "lon": lon, "where": "臺灣", "county": TW_TOWN_COUNTY.get(n, n)}
    k = _tw_key(q)
    for n, lat, lon in TW_PLACES:
        if _tw_key(n) == k:
            return {"name": n, "lat": lat, "lon": lon, "where": "臺灣", "county": TW_TOWN_COUNTY.get(n, n)}
    return None


def geocode(name):
    """城市名稱 → {"name", "lat", "lon", "where"}。台灣的縣市、鄉鎮先查內建的表；
    其他的問 Open-Meteo (台 / 臺、有沒有「市」都試，選人口最多的)。"""
    name = (name or "").strip()[:40]
    if not name:
        return None
    tw = tw_place(name)
    if tw:
        return tw
    tries = list(dict.fromkeys([name, name.replace("台", "臺"), name.replace("臺", "台"),
                                name if name.endswith("市") or not any("一" <= c <= "鿿" for c in name) else name + "市"]))
    found = {}
    for q in tries:
        try:
            d = _get("https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode(
                {"name": q, "count": 10, "language": "zh", "format": "json"}))
        except Exception as e:
            print("[weather] geocode", repr(e), flush=True)
            continue
        for r in d.get("results") or []:
            found[r["id"]] = r
    if not found:
        return None
    r = max(found.values(), key=lambda r: (r.get("population") or 0, r.get("feature_code", "").startswith("PPLC")))
    a1 = r.get("admin1")
    if not a1 or a1 == r.get("name") or " or " in a1:
        a1 = None
    where = " · ".join(x for x in (a1, r.get("country")) if x)
    try:  # 地名常是簡體字：轉成繁體
        from opencc import OpenCC
        cc = OpenCC("s2tw")
        name_t, where = cc.convert(r["name"]), cc.convert(where)
    except Exception:
        name_t = r["name"]
    out = {"name": name_t, "lat": round(r["latitude"], 4), "lon": round(r["longitude"], 4), "where": where}
    if r.get("country_code") == "TW":
        out["county"] = tw_county(out["lat"], out["lon"])
    return out


# 中央氣象署開放資料：從使用者自己的電腦直接問 (氣象署的防火牆擋雲端伺服器的連線)。
# 授權碼用政府資料開放平臺 (data.gov.tw) 公開給大家用的那組，使用者不用申請。
CWA_BASE = "https://opendata.cwa.gov.tw/api/v1/rest/datastore/"
CWA_PUBLIC_KEY = "rdec-key-123-45678-011121314"


def _num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v > -90 else None  # 氣象署用 -99 / -999 表示沒有資料


def _cwa(id_, **params):
    d = _get(CWA_BASE + id_ + "?" + urllib.parse.urlencode({"Authorization": CWA_PUBLIC_KEY, "format": "JSON", **params}), timeout=15)
    if str(d.get("success")) == "false":
        raise RuntimeError(f"{id_} 失敗")
    return d.get("records") or {}


def cwa_forecast(records, county):
    """今明 36 小時預報 (F-C0032-001) → [{start, end, wx, pop, min, max, ci}]"""
    locs = records.get("location") or []
    loc = next((l for l in locs if l.get("locationName") == county), locs[0] if locs else None)
    if not loc:
        return []
    els = {e.get("elementName"): e.get("time") or [] for e in loc.get("weatherElement") or []}
    out = []
    for i, t in enumerate(els.get("Wx") or els.get("MinT") or []):
        def p(name):
            x = (els.get(name) or [None] * (i + 1))[i] if i < len(els.get(name) or []) else None
            return ((x or {}).get("parameter") or {}).get("parameterName")
        out.append({"start": t.get("startTime"), "end": t.get("endTime"), "wx": p("Wx") or "", "pop": _num(p("PoP")),
                    "min": _num(p("MinT")), "max": _num(p("MaxT")), "ci": p("CI") or ""})
    return out


def cwa_stations(records):
    """氣象站即時觀測 (O-A0003-001) → 小清單 (用 WGS84 座標)"""
    out = []
    for st in records.get("Station") or []:
        geo = st.get("GeoInfo") or {}
        cs = geo.get("Coordinates") or []
        c = next((x for x in cs if str(x.get("CoordinateName", "")).upper() == "WGS84"), cs[0] if cs else None)
        lat, lon = _num((c or {}).get("StationLatitude")), _num((c or {}).get("StationLongitude"))
        if lat is None or lon is None:
            continue
        we = st.get("WeatherElement") or {}
        w = str(we.get("Weather") or "")
        out.append({"station": st.get("StationName") or "", "town": geo.get("TownName") or "", "lat": lat, "lon": lon,
                    "time": (st.get("ObsTime") or {}).get("DateTime") or "", "temp": _num(we.get("AirTemperature")),
                    "weather": "" if w.lstrip("-").strip("9") == "" else w,
                    "humidity": _num(we.get("RelativeHumidity")), "rain": _num((we.get("Now") or {}).get("Precipitation"))})
    return out


def cwa_nearest(stations, lat, lon, max_km=40):
    import math
    best, bd = None, 1e9
    for st in stations:
        if st["temp"] is None or re.match(r"^國[一二三四五六]", st["station"]):
            continue  # 國道旁的測站 (國三S037K) 名字看不懂，也不代表市區
        dd = (st["lat"] - lat) ** 2 + ((st["lon"] - lon) * math.cos(math.radians(lat))) ** 2
        if dd < bd:
            best, bd = st, dd
    return best if best and math.sqrt(bd) * 111 < max_km else None


def cwa_alerts(records, county):
    """天氣特報 (W-C0033-001) → [{phenomena, significance, start, end}]"""
    loc = next((l for l in records.get("location") or [] if l.get("locationName") == county), None)
    out = []
    for h in ((loc or {}).get("hazardConditions") or {}).get("hazards") or []:
        info, vt = h.get("info") or {}, h.get("validTime") or {}
        if info.get("phenomena"):
            out.append({"phenomena": info["phenomena"], "significance": info.get("significance") or "",
                        "start": vt.get("startTime") or "", "end": vt.get("endTime") or ""})
    return out


def fetch_cwa(c):
    """台灣的城市：直接問中央氣象署 (預報、最近的氣象站、特報)。三份都拿不到才回傳 None。"""
    county = c.get("county") or tw_county(c.get("lat") or 0, c.get("lon") or 0)
    if not county:
        return None
    out, errs = {"ok": True, "county": county, "obs": None, "today": [], "alerts": []}, []
    for key, fn in (("today", lambda: cwa_forecast(_cwa("F-C0032-001", locationName=county), county)),
                    ("alerts", lambda: cwa_alerts(_cwa("W-C0033-001", locationName=county), county)),
                    ("obs", lambda: cwa_nearest(cwa_stations(_cwa("O-A0003-001")), c["lat"], c["lon"]))):
        try:
            out[key] = fn()
        except Exception as e:
            errs.append(f"{key}: {e!r}"[:120])
    if errs:
        print("[weather] 氣象署", "; ".join(errs), flush=True)
    return out if (out["today"] or out["obs"]) else None


class Weather:
    """背景每 30 分鐘抓一次 (只在設了城市、天氣頁打開時)。台灣的城市另外每 10 分鐘問一次中央氣象署
    (即時觀測、今明預報、天氣特報)，有新的特報就呼叫 on_alert (膠囊提醒)。"""

    def __init__(self, get_cfg, use_cwa=lambda: True, on_alert=None):
        self.get_cfg = get_cfg  # -> {"name", "lat", "lon", "county"?} 或空的
        self.use_cwa = use_cwa
        self.on_alert = on_alert
        self.cwa = None
        self.cwa_at = 0.0
        self.alerts_seen = set()
        self.data = None
        self.error = ""
        self.at = 0.0
        self.key = None
        self.busy = False
        self.wanted = 0.0

    def want(self):
        """膠囊翻到天氣頁時叫：資料太舊就在背景更新。"""
        self.wanted = time.time()
        c = self.get_cfg() or {}
        key = (c.get("lat"), c.get("lon"))
        if not c.get("lat") or self.busy:
            return
        if key != self.key or time.time() - self.at > 1800 or (self.error and time.time() - self.at > 120):
            self.busy = True
            threading.Thread(target=self._fetch, args=(c, key), daemon=True).start()

    def poll_alerts(self):
        """背景執行緒每 10 分鐘叫一次：台灣的城市才問氣象署 (特報要不看天氣頁也提醒)。"""
        c = self.get_cfg() or {}
        if not c.get("lat") or not self.use_cwa() or time.time() - self.cwa_at < 540:
            return
        if not (c.get("county") or tw_county(c["lat"], c["lon"])):
            return
        self._cwa(c)

    def _cwa(self, c):
        d = fetch_cwa(c)
        self.cwa_at = time.time()
        if d is None:
            return
        self.cwa = {**d, "name": c.get("name", "")}
        for a in d.get("alerts") or []:
            k = (d.get("county"), a.get("phenomena"), a.get("significance"), a.get("start"))
            if k not in self.alerts_seen:
                self.alerts_seen.add(k)
                if self.on_alert:
                    try:
                        self.on_alert(f"{d.get('county', '')}{a['phenomena']}{a.get('significance') or '特報'}")
                    except Exception as e:
                        print("[weather] alert", repr(e), flush=True)

    def _fetch(self, c, key):
        if self.use_cwa() and (c.get("county") or tw_county(c["lat"], c["lon"])) and time.time() - self.cwa_at > 300:
            self._cwa(c)
        try:
            d = _get("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
                "latitude": c["lat"], "longitude": c["lon"], "timezone": "auto", "forecast_days": 2,
                "current": "temperature_2m,apparent_temperature,weather_code,is_day",
                "hourly": "temperature_2m,precipitation_probability,weather_code,is_day",
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max"}), timeout=12)
            cur = d["current"]
            now = cur["time"][:13]  # 現在這個小時 (當地時間)
            hs = d["hourly"]
            i0 = next((i for i, t in enumerate(hs["time"]) if t[:13] >= now), 0)
            hours = [{"h": int(hs["time"][i][11:13]), "t": hs["temperature_2m"][i], "p": hs["precipitation_probability"][i],
                      "code": hs["weather_code"][i], "day": bool(hs["is_day"][i])}
                     for i in range(i0 + 1, min(len(hs["time"]), i0 + 7))]
            dy = d["daily"]
            self.data = {"temp": cur["temperature_2m"], "feel": cur["apparent_temperature"], "code": cur["weather_code"],
                         "day": bool(cur["is_day"]), "max": dy["temperature_2m_max"][0], "min": dy["temperature_2m_min"][0],
                         "rain": dy["precipitation_probability_max"][0], "hours": hours, "name": c.get("name", "")}
            self.error = ""
            self.key = key
        except Exception as e:
            print("[weather]", repr(e), flush=True)
            self.error = "連不上天氣服務"
        finally:
            self.at = time.time()
            self.busy = False


# ───────────────────────── 電腦狀態 ─────────────────────────
class System:
    """CPU、記憶體、網路：第一次翻到這頁才開始量 (每秒一次)，5 分鐘沒看就停。"""

    def __init__(self):
        self.cpu = []  # 最近 60 秒
        self.mem = None
        self.net = (0.0, 0.0)  # 下載、上傳 bytes/s
        self.boot = None
        self.seen = 0.0
        self.thread = None
        self.ok = True

    def want(self):
        self.seen = time.time()
        if self.thread is None or not self.thread.is_alive():
            self.thread = threading.Thread(target=self._loop, daemon=True)
            self.thread.start()

    def _loop(self):
        try:
            import psutil
        except Exception:
            self.ok = False
            return
        psutil.cpu_percent(None)
        self.boot = psutil.boot_time()
        last = psutil.net_io_counters()
        last_t = time.time()
        while time.time() - self.seen < 300:
            time.sleep(1.0)
            try:
                self.cpu = (self.cpu + [psutil.cpu_percent(None)])[-60:]
                vm = psutil.virtual_memory()
                self.mem = (vm.used, vm.total)
                n, t = psutil.net_io_counters(), time.time()
                el = max(0.2, t - last_t)
                self.net = ((n.bytes_recv - last.bytes_recv) / el, (n.bytes_sent - last.bytes_sent) / el)
                last, last_t = n, t
            except Exception as e:
                print("[system]", repr(e), flush=True)


def fmt_rate(b):
    if b >= 1024 * 1024:
        return f"{b / 1024 / 1024:.1f} MB/s"
    return f"{b / 1024:.0f} KB/s"


def fmt_dur(sec):
    m = int(sec // 60)
    if m < 60:
        return f"{m} 分鐘"
    return f"{m // 60} 小時 {m % 60} 分"
