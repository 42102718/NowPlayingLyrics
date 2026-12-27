"""不用網路的小測試：快捷鍵設定、錯誤記錄 / 診斷檔、試聽片段解碼。GitHub 每次推上去都會跑。
python tools/tests/unit_test.py"""
import asyncio, json, os, subprocess, sys, tempfile, threading, zipfile
HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "..", "..", "app")
sys.path.insert(0, APP)
OUT = sys.__stdout__
OUT.reconfigure(encoding="utf-8")
fails = []


def check(name, cond, info=""):
    OUT.write(("OK  " if cond else "BAD ") + name + (f"  ({info})" if info else "") + "\n")
    if not cond:
        fails.append(name)


# ── 快捷鍵：解析、排序、顯示 ──
import hotkeys as H
check("Ctrl+Alt+M", H.parse("Ctrl+Alt+M") == (H.MOD_CONTROL | H.MOD_ALT, 0x4D))
check("只有 Shift 不行 (會吃掉打字)", H.parse("Shift+M") is None)
check("不認得的鍵", H.parse("Ctrl+Alt+Foo") is None and H.parse("Hyper+M") is None)
check("修飾鍵排序", H.normalize("Shift+Alt+Ctrl+Up") == "Ctrl+Alt+Shift+Up")
check("顯示", H.label("Ctrl+Alt+Up") == "Ctrl + Alt + ↑" and H.label("M") == "Ctrl + Alt + M")
check("F 鍵、數字鍵", H.parse("Ctrl+F9")[1] == 0x78 and H.parse("Alt+Num5")[1] == 0x65)
check("每個動作都有預設", all(H.default(a) for a in H.ACTIONS))
check("預設不跟浮動歌詞撞", not ({H.default(a) for a in H.ACTIONS} & H.RESERVED))
hk = H.Hotkeys({}, custom={"toggle": "Ctrl+Alt+Shift+F11", "bogus": "Ctrl+Alt+X", "next": "Shift+N"})
check("自訂：不合法的忽略", hk.custom == {"toggle": "Ctrl+Alt+Shift+F11"})

# ── 浮動歌詞的字：每個字都要有字體畫得出來 (正黑體粗體沒有 ♪，以前「♪ 間奏」前面會是方框) ──
import overlay as O
for cf in [None, {"path": os.path.join(O.FONT_DIR, "YuGothB.ttc"), "index": 0}]:
    if cf and not os.path.exists(cf["path"]):
        continue
    O.CUSTOM_FONT = cf
    for text in ["♪  間奏", "♪  尾奏", "我不在意他們說的話", "夜に駆ける ♪", "사랑해 ♥", "Lemon ★"]:
        f = O.pick_font(text, 40)
        runs = f.runs if isinstance(f, O.MixedFont) else [(text, f)]
        missing = [c for t, ff in runs for c in t if c != " " and hasattr(ff, "path")
                   and (O._cmap({"path": ff.path, "index": getattr(ff, "index", 0) or 0}) or {ord(c)}).__contains__(ord(c)) is False]
        check(f"浮動歌詞畫得出「{text}」" + (" (自選字體)" if cf else ""), not missing, "缺 " + "".join(missing))
O.CUSTOM_FONT = None

# ── 膠囊翻頁：月曆、節日、聽歌統計 ──
import datetime as dt
import cards as C
check("月曆格子從星期日開始", C.month_grid(2026, 11)[0][0] == dt.date(2026, 11, 1))
check("清明節", C.holiday(dt.date(2026, 4, 5)) == ("清明節", True) and C.holiday(dt.date(2025, 4, 4)) == ("清明節", True))
check("母親節 (五月第二個星期日)", C.holiday(dt.date(2026, 5, 10)) == ("母親節", False))
check("12/25 放假優先", C.holiday(dt.date(2026, 12, 25)) == ("行憲紀念日", True))
if C.lunar(dt.date(2026, 2, 17)):  # CI 上可能沒有 .NET 農曆
    check("農曆：春節、除夕、端午、中秋", C.holiday(dt.date(2026, 2, 17))[0] == "春節" and C.holiday(dt.date(2026, 2, 16))[0] == "除夕"
          and C.holiday(dt.date(2026, 6, 19))[0] == "端午節" and C.holiday(dt.date(2026, 9, 25))[0] == "中秋節")
    check("農曆閏月", C.lunar(dt.date(2025, 8, 23)) == (7, 1, False) and C.lunar(dt.date(2025, 8, 1))[2] is True)
    check("農曆文字", C.lunar_text(dt.date(2026, 11, 30)) == "農曆十月廿二")
check("台灣縣市不用連網就找得到", all(C.tw_place(q) for q in ("苗栗縣", "苗栗", "台中", "新北市", "台東縣", "頭份市", "板橋區"))
      and C.tw_place("嘉義")["name"] == "嘉義市" and C.tw_place("嘉義縣")["name"] == "嘉義縣" and C.tw_place("Tokyo") is None)
check("台灣座標找得到縣市", C.tw_county(24.5643, 120.8203) == "苗栗縣" and C.tw_county(35.68, 139.69) is None)
check("氣象署天氣文字的圖示", C.wx_icon("多雲時陰短暫陣雨") == "🌧" and C.wx_icon("晴", day=False) == "🌙" and C.wx_icon("???") is None)
# 中央氣象署：照實際的回應格式 (2026-11 看過) 做的假資料
fc = {"location": [{"locationName": "苗栗縣", "weatherElement": [
    {"elementName": "Wx", "time": [{"startTime": "2026-12-01 00:00:00", "endTime": "2026-12-01 06:00:00", "parameter": {"parameterName": "晴時多雲", "parameterValue": "2"}}]},
    {"elementName": "PoP", "time": [{"startTime": "a", "endTime": "b", "parameter": {"parameterName": "10", "parameterUnit": "百分比"}}]},
    {"elementName": "MinT", "time": [{"startTime": "a", "endTime": "b", "parameter": {"parameterName": "16", "parameterUnit": "C"}}]},
    {"elementName": "MaxT", "time": [{"startTime": "a", "endTime": "b", "parameter": {"parameterName": "17", "parameterUnit": "C"}}]}]}]}
f0 = C.cwa_forecast(fc, "苗栗縣")[0]
check("氣象署預報", f0["wx"] == "晴時多雲" and f0["pop"] == 10 and f0["min"] == 16 and f0["max"] == 17)
stn = {"Station": [
    {"StationName": "國三S037K", "GeoInfo": {"Coordinates": [{"CoordinateName": "WGS84", "StationLatitude": "24.57", "StationLongitude": "120.82"}]}, "WeatherElement": {"AirTemperature": "16"}},
    {"StationName": "苗栗", "ObsTime": {"DateTime": "2026-11-30T23:20:00+08:00"}, "GeoInfo": {"Coordinates": [
        {"CoordinateName": "TWD67", "StationLatitude": "24.55", "StationLongitude": "120.81"},
        {"CoordinateName": "WGS84", "StationLatitude": "24.5643", "StationLongitude": "120.8203"}], "TownName": "苗栗市"},
     "WeatherElement": {"Weather": "晴", "AirTemperature": "17.1", "RelativeHumidity": "83", "Now": {"Precipitation": "0.0"}}},
    {"StationName": "壞的", "GeoInfo": {"Coordinates": [{"CoordinateName": "WGS84", "StationLatitude": "24.56", "StationLongitude": "120.82"}]}, "WeatherElement": {"AirTemperature": "-99", "Weather": "-99"}}]}
ss = C.cwa_stations(stn)
near = C.cwa_nearest(ss, 24.5602, 120.8214)
check("氣象站：用 WGS84、跳過國道和沒有資料的", near and near["station"] == "苗栗" and near["temp"] == 17.1 and ss[2]["weather"] == "")
al = {"location": [{"locationName": "新北市", "hazardConditions": {"hazards": [{"info": {"language": "zh", "phenomena": "陸上強風", "significance": "特報"},
       "validTime": {"startTime": "2026-11-30 17:00:00", "endTime": "2026-12-01 12:00:00"}}]}}, {"locationName": "臺南市", "hazardConditions": {"hazards": []}}]}
check("氣象署特報", C.cwa_alerts(al, "新北市")[0]["phenomena"] == "陸上強風" and C.cwa_alerts(al, "臺南市") == [])
st = C.ListenStats(os.path.join(tempfile.mkdtemp(), "s.json"))
for i in range(40):
    st.tick({"track_id": "a", "title": "A", "artist": "X, Y"}, True, 1.0)
for i in range(20):
    st.tick({"track_id": "b", "title": "B", "artist": "Z"}, True, 1.0)
st.tick({"track_id": "b", "title": "B", "artist": "Z"}, False, 1.0)
sm = st.summary()
check("聽歌統計：超過 30 秒才算一首", sm["plays"] == 1 and round(sm["sec"]) == 60)
check("聽歌統計：主要歌手", sm["artists"][0] == ("X", 40.0) and len(sm["week"]) == 7)
st.save()
check("聽歌統計：存檔再讀回來", C.ListenStats(st.path).summary()["plays"] == 1)

# ── 膠囊常駐的時間和天氣 ──
import notch as N


class _Wx:
    data = {"name": "苗栗縣", "code": 3, "day": True, "temp": 17.6}
    cwa = None
    def want(self): pass


_cfg = {"notch_opts": {}, "weather": {"name": "苗栗縣", "lat": 24.5, "lon": 120.8}, "overlay": {"auto_hide": False}}
_n = N.Notch({"track": None, "lyrics": None}, _cfg, {"weather": _Wx()})
_n.setup_scale(1.0)
_tr = {"track_id": "a", "playing": True}
check("時鐘：唱歌詞時是歌詞，暫停、間奏、沒在播時是時鐘",
      not _n.clock_mode(_tr, "一句") and _n.clock_mode(dict(_tr, playing=False), "一句")
      and _n.clock_mode(_tr, "") and _n.clock_mode(None, ""))
check("時鐘：天氣用的是現在溫度", _n.weather_now()[1:] == ("18°", "苗栗縣"))
_w_on = _n.collapsed_size(_tr, "一句歌詞")[0]
_cfg["notch_opts"]["clock"] = False
check("時鐘：關掉就跟原本一樣", not _n.clock_mode(dict(_tr, playing=False), "一句") and _n.collapsed_size(_tr, "一句歌詞")[0] < _w_on)

# ── 錯誤記錄、診斷檔 (放到暫存資料夾，不碰真的設定) ──
tmp = tempfile.mkdtemp(prefix="hummi-unit")
os.environ["USERPROFILE"] = tmp
os.makedirs(os.path.join(tmp, "Desktop"))
data = os.path.join(tmp, "data")
os.makedirs(data)
# 判斷「上次當掉」：先用別的資料夾試兩種不算當掉的情況 (另開一個程式跑，不影響這裡)
code_chk = ("import sys, os; sys.path.insert(0, r'{app}'); import diag; diag.setup(r'{d}', to_file=True); "
            "sys.__stdout__.write(str(diag.state['last_unclean'])); diag.clean_exit()")
for label, logtxt, crash_age in [("其他執行緒的錯誤不算當掉", "12:00:00 [錯誤] 執行緒 x:\nTraceback\n", None),
                                 ("開機時 .NET 自己接住的錯誤不算當掉", "12:00:00 ok\n", 3600),
                                 ("停下來那一刻的底層錯誤算當掉", "12:00:00 ok\n", 0)]:
    dd = tempfile.mkdtemp(prefix="hummi-crash")
    open(os.path.join(dd, "running.flag"), "w").write("1")
    open(os.path.join(dd, "app.log"), "w", encoding="utf-8").write(logtxt)
    if crash_age is not None:
        cp = os.path.join(dd, "crash.log")
        open(cp, "w").write("Windows fatal exception: access violation\n")
        ct = os.path.getmtime(os.path.join(dd, "app.log")) - crash_age
        os.utime(cp, (ct, ct))
    r = subprocess.run([sys.executable, "-c", code_chk.format(app=APP, d=dd)], capture_output=True, text=True).stdout
    check(label, r.strip().endswith("True" if crash_age == 0 else "False"), r.strip()[-20:])
open(os.path.join(data, "running.flag"), "w").write("1")
open(os.path.join(data, "app.log"), "w", encoding="utf-8").write("12:00:00 [錯誤] 主程式:\nTraceback\n")
import diag
diag.setup(data, to_file=True)
check("上次當掉有偵測到", diag.state["last_unclean"] is True)
check("上一次的記錄留著", "[錯誤]" in open(os.path.join(data, "app.prev.log"), encoding="utf-8").read())
print("token=abcdefgh12345678 oauth:zzzzzzzzzzzz " + tmp)
t = threading.Thread(target=lambda: 1 / 0, name="boom")
t.start()
t.join()
loop = asyncio.new_event_loop()
loop.set_exception_handler(diag.asyncio_handler)


async def bad():
    raise ValueError("async boom")
task = loop.create_task(bad())
loop.run_until_complete(asyncio.sleep(0.05))
del task
import gc
gc.collect()
loop.run_until_complete(asyncio.sleep(0.05))
sys.stdout.flush()
log = open(os.path.join(data, "app.log"), encoding="utf-8").read()
first = log.splitlines()[0]
check("每行有時間", first[:2].isdigit() and first[2] == ":")
check("執行緒的錯誤有記下來", "ZeroDivisionError" in log and "執行緒 boom" in log)
check("背景工作的錯誤有記下來", "async boom" in log)
code = (f"import sys; sys.path.insert(0, r'{APP}'); import diag; diag.setup(r'{data}', to_file=True); "
        "sys.__stdout__.write(str(diag.state['second']))")
out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout
check("又開一個 Hummi：不動到記錄", out.strip().endswith("True") and os.path.exists(os.path.join(data, "running.flag")))
cfg = {"chat": {"channel": "me", "token": "oauth:secret123456"}, "translate": {"deepl_key": "abc-123", "email": "a@b.c", "lang": "zh-TW"},
       "cloud": {"enabled": True, "id": "xyz", "admin": "pw"}, "hotkey_map": {"duck": "Ctrl+Alt+Shift+M"}}
p = diag.export(cfg, "0.0.0")
z = zipfile.ZipFile(p)
c = json.loads(z.read("config.json"))
check("診斷檔放桌面", os.path.dirname(p) == os.path.join(tmp, "Desktop"))
check("金鑰、權杖、ID 都拿掉", all(v == "<已移除>" for v in [c["chat"]["token"], c["translate"]["deepl_key"],
                                                         c["translate"]["email"], c["cloud"]["id"], c["cloud"]["admin"]]))
check("其他設定留著", c["hotkey_map"]["duck"] == "Ctrl+Alt+Shift+M" and c["chat"]["channel"] == "me")
zl = z.read("app.log").decode()
check("記錄裡的權杖拿掉", "abcdefgh12345678" not in zl and "zzzzzzzzzzzz" not in zl)
check("記錄裡的使用者資料夾換掉", tmp not in zl)
z.close()
diag.clean_exit()
check("正常結束會清記號", not os.path.exists(os.path.join(data, "running.flag")))

# ── 試聽片段解碼 (Windows 內建解碼器)：做一個 WAV 試 (CI 上不一定有 AAC 解碼器) ──
try:
    import io, wave
    import numpy as np
    import mf_decode
    sr = 44100
    tone = (np.sin(2 * np.pi * 440 * np.arange(sr * 2) / sr) * 12000).astype("<i2")
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(np.repeat(tone, 2).tobytes())
    a = mf_decode.decode(b.getvalue(), 16000)
    spec = np.abs(np.fft.rfft(a[:16000]))
    peak = np.argmax(spec) * 16000 / 16000
    check("解碼：長度、取樣率、音高", abs(len(a) / 16000 - 2) < 0.1 and abs(peak - 440) < 3, f"{len(a)/16000:.2f}s {peak:.0f}Hz")
except Exception as e:
    check("解碼", False, repr(e))

# ── 第一次播的歌：有歌詞、沒時間 → 先估計、邊聽邊修正 (字是隨便編的) ──
import live_align as LA
_n = lambda x: "".join(c for c in x.lower() if c.isalnum())
_pl = [{"t": None, "text": "".join(chr(0x4E00 + i * 40 + j) for j in range(8))} for i in range(20)]
_T = [30 + i * 6 for i in range(20)]
_W = [(_T[i] + j * .4, c) for i, l in enumerate(_pl) for j, c in enumerate(l["text"])]
_e = LA.estimate(_pl, 160, _n)
check("對時：估計的時間遞增、在歌裡", len(_e) == 20 and all(b > a for a, b in zip(_e, _e[1:])) and 0 < _e[0] and _e[-1] < 160)
_k = LA.Tracker(_pl, 160, _n)
_good = _pre = 0
for _p in range(3, 150, 2):
    _t = _k.hear([w for w in _W if _p - 13 <= w[0] < _p], _p - 13, _p, _p)
    _pre += _p < 28 and LA.index(_t, _p) >= 0
    _d = LA.index(_t, _p) - LA.index(_T, _p)  # 前兩句還在抓速度，不算。唱到一半：一定要是這句。剛開口可以慢一下，唱完的空檔可以先秀下一句
    _good += _p > 40 and _d in {1: (0, -1), 3: (0,), 5: (0, 1)}[(_p - 30) % 6]
check("對時：前奏不會先跑歌詞", _pre == 0, str(_pre))
check("對時：唱到哪跟到哪", _good == 55, f"{_good}/55")
_before = list(_k.words)
check("對時：這次沒聽到，之前聽到的還在", LA.merge(_before, [], 100, 114) == _before)
_k2 = LA.Tracker(_pl, 160, _n)
_k2.hear([w for w in _W if w[0] < 44], 0, 44, 44)
_far = [w for w in _W if _T[15] <= w[0] < _T[16]]
_a = LA.index(_k2.hear([(w[0] - 76, w[1]) for w in _far], 44, 50, 50), 50)
check("對時：認錯一次不會跳很遠", _a <= 5, str(_a))
_k3 = LA.Tracker(_pl, 160, _n)
for _p in (104, 106, 108):
    _t = _k3.hear([w for w in _W if 90 <= w[0] < _p], 90, _p, _p)
check("對時：從中間開始聽也對得到", abs(LA.index(_t, 108) - LA.index(_T, 108)) <= 1)
check("對時：什麼都沒唱、只有一句都不會壞", len(LA.align([{"text": "啊"}], [], 50, 40, _n)) == 1 and LA.match("", "abc") == [])

# 估計的時間：浮動歌詞、膠囊整句亮，不逐字變色；換回真的時間就照舊
import notch as NO
_ly = {"track_id": "x", "synced": True, "est": True, "lines": [{"t": 1.0, "text": "AAAA"}, {"t": 5.0, "text": "BBBB"}]}
_tk = {"track_id": "x", "title": "t", "artist": "a"}
class _Ov:
    state = {"lyrics": _ly}; config = {"offset": 0, "overlay": {"show_translation": False, "show_next": False}}
_r = O.Overlay.content_for(_Ov(), _tk, 2.0)
check("浮動歌詞：估計時不逐字變色", _r[1] == "AAAA" and _r[0][0] == "est" and _r[4] is None, repr(_r[0]))
_r = NO.Notch.lyric(_Ov(), _tk, 1.1)
check("膠囊：估計時整句亮", _r[1] == "AAAA" and _r[3] == 1, repr(_r))
_ly.pop("est")
check("真的時間：照舊逐字", O.Overlay.content_for(_Ov(), _tk, 2.0)[4] is not None and NO.Notch.lyric(_Ov(), _tk, 1.1)[3] < 1)

# ── 被蓋住就停下動畫：整個蓋滿才算，露出一條縫也不算 ──
_w = (100, 100, 500, 400)
check("被蓋住：一個大視窗蓋滿", O._exposed(_w, [(0, 0, 900, 900)]) == [])
check("被蓋住：左右兩個拼起來蓋滿", O._exposed(_w, [(0, 0, 300, 900), (300, 0, 900, 900)]) == [])
check("沒蓋住：中間留 1 像素的縫", O._exposed(_w, [(0, 0, 300, 900), (301, 0, 900, 900)]) == [(300, 100, 301, 400)])
check("沒蓋住：上面沒有視窗", O._exposed(_w, []) == [_w])
check("沒蓋住：只蓋到旁邊", O._exposed(_w, [(500, 100, 900, 400)]) == [_w])

# ── 換歌接力 ──
import nextup as NU
_c = lambda *w: {"album": {"images": [{"url": u, "width": x} for u, x in w]}}  # noqa: E731
check("下一首封面：挑 640 那張", NU.SpotifyQueue._cover(_c(("https://i.scdn.co/a", 64), ("https://i.scdn.co/b", 640))) == "https://i.scdn.co/b")
check("下一首封面：不是 Spotify 的主機不抓", NU.SpotifyQueue._cover(_c(("https://evil.example/a", 640), ("http://i.scdn.co/b", 640))) == "")
check("下一首封面：沒有圖", NU.SpotifyQueue._cover({}) == "")


class _Rl:
    relay = NO.Notch.relay
    pos_now = 195.0
    runtime = {"next": {"for": "a", "track_id": "b"}, "art": {"b": b"x"}.get}


_an, NO.animations_on = NO.animations_on, lambda: True
_ra = {"track_id": "a", "duration": 200, "playing": True}
check("接力：最後 10 秒慢慢露出來", 0 < _Rl().relay(_ra)[0] < 1)
check("接力：還早就不露", _Rl().relay({**_ra, "duration": 300})[0] == 0)
check("接力：暫停時不露", _Rl().relay({**_ra, "playing": False})[0] == 0)
check("接力：已經換成別首就不露", _Rl().relay({**_ra, "track_id": "c"})[0] == 0)
NO.animations_on = _an

# ── 遊戲時 / 看不到時 3D 唱盤要省顯示卡：用真的視窗代碼試 (以前代碼型別不對，每次都出錯、從來沒省到) ──
# 只取 server.py 的這兩個函式來跑，不啟動整個程式；視窗放在畫面外，不會跳出來
import ast
import ctypes
import ctypes.wintypes as wt
import screens as SC
_src = open(os.path.join(APP, "server.py"), encoding="utf-8").read()
_fn = [n for n in ast.parse(_src).body if isinstance(n, ast.FunctionDef) and n.name in ("main_hwnd", "perf_state")]
_u = ctypes.WinDLL("user32")
_u.CreateWindowExW.restype = wt.HWND
_u.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD] + [ctypes.c_int] * 4 + [wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
_u.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
_u.DestroyWindow.argtypes = [wt.HWND]
_hw = _u.CreateWindowExW(0x08000080, "STATIC", "HummiPerfTest", 0x80000000, -9000, -9000, 10, 10, None, None, None, None)
class _Ch:
    hwnd = wt.HWND(_hw)
_ns = {"ctypes": ctypes, "runtime": {"chrome": _Ch()}, "window": object(), "APP_NAME": "HummiPerfTest"}
exec(compile(ast.Module(_fn, []), "server.py", "exec"), _ns)
_keep = SC.fullscreen_app, SC._fg
try:
    check("主視窗代碼是整數", _ns["main_hwnd"]() == _hw and type(_ns["main_hwnd"]()) is int)
    _ns["perf_state"]()  # 真的偵測一次 (結果看當下有沒有遊戲)：不能出錯
    SC.fullscreen_app = lambda mon_rect=None, own=(): False
    check("省顯示卡：視窗藏起來", _ns["perf_state"]()["hidden"])
    _u.ShowWindow(_hw, 4)
    check("省顯示卡：看得到、沒遊戲就照常", [_ns["perf_state"]()[k] for k in ("game", "hidden")] == [False, False])
    check("省電：視窗整個在螢幕外 = 看不到", _ns["perf_state"]()["covered"])
    SC.fullscreen_app = lambda mon_rect=None, own=(): True
    SC._fg = lambda: (_hw, "")
    check("省顯示卡：有遊戲、視窗還看得到 → 只降畫質", [_ns["perf_state"]()[k] for k in ("game", "hidden")] == [True, False])
    _hg = _u.CreateWindowExW(0x08000080, "STATIC", "HummiPerfGame", 0x80000000, -9000, -9000, 10, 10, None, None, None, None)
    SC._fg = lambda: (_hg, "")
    check("省顯示卡：遊戲蓋在同一個螢幕上 → 停止繪製", _ns["perf_state"]()["hidden"])
    _u.DestroyWindow(_hg)
finally:
    SC.fullscreen_app, SC._fg = _keep
    _u.DestroyWindow(_hw)

# ── 自動暫停：鎖定、解鎖、睡眠、拔耳機 (送假的通知給自己的隱藏視窗；播放動作是假的) ──
import time
import audio_ctl as AC
import autopause as AP
check("自動暫停：程式位址完整 (沒被截成 32 位元)", AP.kernel32.GetModuleHandleW(None) > 0xFFFFFFFF or sys.maxsize < 2 ** 32)
_st = {"p": True, "log": []}
def _pa(): _st["p"] = False; _st["log"].append("pause")
def _pl2(): _st["p"] = True; _st["log"].append("play")
_out = AC.default_output_id, AC.device_active
AC.default_output_id, AC.device_active = (lambda: _st.get("dev", "a")), (lambda d: d != "a")
try:
    _ap = AP.AutoPause({}, lambda: _st["p"], _pa, _pl2).start()
    _own = []
    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def _cb(h, _l):
        b, p = ctypes.create_unicode_buffer(64), wt.DWORD()
        _u.GetClassNameW(wt.HWND(h), b, 64)
        _u.GetWindowThreadProcessId(wt.HWND(h), ctypes.byref(p))
        if b.value == "HummiAutoPause" and p.value == os.getpid():
            _own.append(h)
        return True
    _until = time.time() + 5
    while not _own and time.time() < _until:
        time.sleep(0.1)
        _u.EnumWindows(_cb, 0)
    check("自動暫停：偵測視窗有建立", bool(_own))
    if _own:
        _u.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
        time.sleep(0.3)
        _u.SendMessageW(_own[0], AP.WM_WTSSESSION_CHANGE, AP.WTS_SESSION_LOCK, 0)
        check("自動暫停：鎖定就停", _st["log"] == ["pause"], str(_st["log"]))
        _u.SendMessageW(_own[0], AP.WM_WTSSESSION_CHANGE, AP.WTS_SESSION_UNLOCK, 0)
        time.sleep(1.2)
        check("自動暫停：解鎖接著播", _st["log"] == ["pause", "play"], str(_st["log"]))
        _st["dev"] = "b"
        time.sleep(1.6)
        check("自動暫停：拔耳機就停", _st["log"][2:] == ["pause"], str(_st["log"]))
finally:
    _st["p"] = False
    AC.default_output_id, AC.device_active = _out

# ── 下一首先準備好：歌詞存檔 ──
import sqlite3
import urllib.parse
import nextup as NU
_td = tempfile.mkdtemp()
_db = os.path.join(_td, "s.db")
_so = NU.LyricStore(_db, "1")
_res = {"source": "x", "synced": True, "lines": [{"t": 1.0, "text": "AAAA"}]}
check("歌詞存檔：存得進去、重開還在", _so.put("a", 200, _res) and NU.LyricStore(_db, "1").get("a", 201) == _res)
check("歌詞存檔：長度不同 (別的版本) 不拿來用", _so.get("a", 230) is None and _so.get("a", 0) is None)
check("歌詞存檔：沒同步的、AI 的、手動的不存", not any(_so.put("b", 200, {**_res, **x}) for x in ({"synced": False}, {"ai": "live"}, {"override": True}, {"lines": []})))
_g = _so.get("a", 200); _g["lines"][0]["text"] = "改掉"
check("歌詞存檔：拿出來改不會動到存檔", _so.get("a", 200) == _res)
check("歌詞存檔：更新 Hummi 後重新找，找不到才用舊的", NU.LyricStore(_db, "2").get("a", 200) is None and NU.LyricStore(_db, "2").get("a", 200, stale=True) == _res)
_keep_n, NU.KEEP_SONGS = NU.KEEP_SONGS, 5
for _i in range(9): _so.put(f"k{_i}", 100, _res); time.sleep(0.002)
check("歌詞存檔：太多首就丟最舊的", _so.get("k3", 100) is None and _so.get("k8", 100) is not None and _so.db.execute("SELECT COUNT(*) FROM songs").fetchone()[0] == 5)
NU.KEEP_SONGS = _keep_n
_so.drop("k8")
check("歌詞存檔：重新找就忘掉", _so.get("k8", 100) is None)
_so.db.close()
_bad = os.path.join(_td, "bad.db"); open(_bad, "wb").write(b"not a database" * 500)
_sb = NU.LyricStore(_bad, "1")
check("歌詞存檔：檔案壞掉會重新開始", _sb.put("a", 200, _res) and _sb.get("a", 200) == _res)
_sb.db.close()

# ── 下一首先準備好：連接 Spotify (本機假的伺服器，不連外) ──
async def _spotify_test():
    import aiohttp
    from aiohttp import web as W
    F = {"q": 200, "rot": 0, "seen": [], "grant": True, "ch": None, "auth": []}
    track = lambda n, a, **k: {"type": "track", "name": n, "artists": [{"name": x} for x in a], "album": {"name": "AL"}, "duration_ms": 200000, **k}  # noqa: E731
    async def tok(r):
        d = await r.post(); F["seen"].append(dict(d))
        if d["grant_type"] == "authorization_code":
            import base64, hashlib
            if base64.urlsafe_b64encode(hashlib.sha256(d["code_verifier"].encode()).digest()).rstrip(b"=").decode() != F["ch"]:
                return W.json_response({"error": "invalid_grant"}, status=400)
            return W.json_response({"access_token": "ACC0", "refresh_token": "REFRESH-SECRET-0", "expires_in": 3600})
        if not F["grant"]:
            return W.json_response({"error": "invalid_grant"}, status=400)
        F["rot"] += 1
        return W.json_response({"access_token": f"ACC{F['rot']}", "refresh_token": f"REFRESH-SECRET-{F['rot']}", "expires_in": 3600})
    async def que(r):
        F["auth"].append(r.headers["Authorization"])
        if F["q"] == 401:
            F["q"] = 200
            return W.json_response({}, status=401)
        if F["q"] != 200:
            return W.json_response({}, status=F["q"], headers={"Retry-After": "120"})
        return W.json_response({"currently_playing": track("Now", ["One", "Two"]), "queue": [
            {"type": "episode", "name": "Pod", "duration_ms": 9}, track("Now", ["One"]), track("Next", ["Three", "Four"]), track("Next", ["Three"]), track("After", ["Five"]), track("Far", ["Six"])]})
    app = W.Application(); app.router.add_post("/t", tok); app.router.add_get("/q", que)
    run = W.AppRunner(app); await run.setup(); site = W.TCPSite(run, "127.0.0.1", 0); await site.start()
    base = "http://127.0.0.1:%d" % site._server.sockets[0].getsockname()[1]
    NU.TOKEN, NU.QUEUE = base + "/t", base + "/q"
    http = aiohttp.ClientSession()
    async def ses(): return http
    f = os.path.join(_td, "sp.bin"); mk = lambda: NU.SpotifyQueue(f, 8765, ses)  # noqa: E731
    try:
        sp = mk()
        check("Spotify：一開始沒連接，也不會去問", sp.view()["status"] == "off" and await sp.upcoming("Now", "One") == [] and not F["auth"])
        check("Spotify：Client ID 格式不對會說", sp.begin("abc") is None and sp.msg)
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(sp.begin("a" * 32)).query)); F["ch"] = q["code_challenge"]
        check("Spotify：只要讀取播放狀態的權限", q["scope"] == "user-read-playback-state" and q["redirect_uri"] == "http://127.0.0.1:8765/spotify/callback")
        check("Spotify：別人亂傳的結果不收", not (await sp.finish({"state": "x", "code": "c"}))[0] and not (await sp.finish({"code": "c"}))[0] and sp.status == "wait")
        ok = await sp.finish({"state": q["state"], "code": "c"})
        check("Spotify：按同意就連好", ok[0] and sp.status == "on", str(ok))
        check("Spotify：同一個結果不能用第二次", not (await sp.finish({"state": q["state"], "code": "c"}))[0] and sp.status == "on")
        check("Spotify：登入資料有加密", b"REFRESH" not in open(f, "rb").read())
        up = await sp.upcoming("now", "ONE")
        check("Spotify：後面兩首 (跳過節目、重複的)", [(x["title"], x["artist"], x["duration"]) for x in up] == [("Next", "Three", 200.0), ("After", "Five", 200.0)], str(up))
        check("Spotify：手機在播別首就不算", await sp.upcoming("Other", "One") == [])
        sp = mk()
        check("Spotify：重開 Hummi 還連著", sp.status == "on" and len(await sp.upcoming("Now", "One")) == 2)
        check("Spotify：換新的憑證有存起來", mk().refresh == "REFRESH-SECRET-1")
        F["q"] = 401
        check("Spotify：憑證失效會自己換一次", len(await sp.upcoming("Now", "One")) == 2 and F["auth"][-1] == "Bearer ACC2")
        F["q"] = 429; n = len(F["auth"])
        await sp.upcoming("Now", "One"); await sp.upcoming("Now", "One")
        check("Spotify：說太多次就先不問", len(F["auth"]) == n + 1 and 100 < sp.pause_until - time.time() <= 121)
        F["q"] = 403; sp.pause_until = 0; await sp.upcoming("Now", "One")
        check("Spotify：帳號不能用會說原因", "Premium" in sp.msg)
        F["q"], F["grant"], sp.pause_until, sp.access = 200, False, 0, ""
        check("Spotify：連接過期會請你重新連接", await sp.upcoming("Now", "One") == [] and sp.view()["status"] == "expired" and not os.path.exists(f))
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(sp.begin("a" * 32)).query))
        check("Spotify：按了不同意", not (await sp.finish({"state": q["state"], "error": "access_denied"}))[0] and sp.status == "error")
    finally:
        await http.close(); await run.cleanup()
asyncio.run(_spotify_test())

# ───── 浮動歌詞 / 膠囊：省著畫的結果要跟整張重畫一模一樣 ─────
def _draw_test():
    import io as _io, time as _t
    from PIL import Image, ImageChops
    same = lambda a, b: a.size == b.size and max(hi for _, hi in ImageChops.difference(a, b).getextrema()) == 0
    buf = _io.BytesIO(); Image.new("RGB", (64, 64), (200, 90, 60)).save(buf, "PNG")
    tr = {"track_id": "d1", "title": "示範", "artist": "歌手", "duration": 200, "position": 61, "ts": _t.time(), "playing": True,
          "accent": (200, 90, 60), "has_art": True, "art_v": 1}
    st = {"track": tr, "lyrics": {"track_id": "d1", "synced": True, "lines": [
        {"t": 60, "text": "這是示範的一句", "tr": "sample"}, {"t": 65, "text": "下一句示範"}, {"t": 70, "text": "再下一句"}]}}
    cfg = {"offset": 0, "theme": "night", "notch_opts": {"clock": False, "cat": False}, "notch_cards": {}, "notch_style": {"shape": "float", "color": "black"},
           "overlay": {"font_size": 30, "width": 800, "show_translation": True, "show_next": True, "color": "album", "bg_opacity": 0}}
    o = O.Overlay(st, cfg, {"cfg_version": 1, "unlocked": False}, lambda: None)
    o.scale, o.fs, o.pad, o.W, o.H, o.valign, o.align = 1.0, 30, 18, 800, 140, "bottom", "left"
    sent = []
    o.present, o.push, o.fade, o.pushed_alpha = (lambda im, top=0: sent.append(im.height)), (lambda: None), 1.0, 255
    o.render(tr, 60.1); o.switch_at -= 5
    o.paint(tr, 60.2); full = sent[-1]
    o.paint(tr, 62.0)
    check("浮動歌詞：平常只更新主句那一條", sent[-1] < full and same(o.last_img, o.render(tr, 62.0)))
    n = len(sent); o.paint(tr, 62.0)
    check("浮動歌詞：沒東西變就不重畫", len(sent) == n)
    o.paint(tr, 65.01); o.switch_at -= O.SWITCH * 0.5
    mid = o.render(tr, 65.2); o.switch_at -= 5
    check("浮動歌詞：換句時下一句升上來變主句", mid.getbbox() is not None and not same(mid, o.render(tr, 65.2)) and o.block["main"] == "下一句示範")
    lum = lambda c: 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2]
    check("浮動歌詞：深色專輯色也夠亮、灰封面用白色", all(lum(O.sung_color(c)) > 150 for c in ((20, 10, 90), (90, 0, 120), (255, 60, 40))) and O.sung_color((90, 92, 95)) == (255, 255, 255))
    # 舞台動畫
    import ovfx as F
    from types import SimpleNamespace
    long = "Every single word of a very long English line must still fit inside the window"
    st["lyrics"]["lines"] = [{"t": 60, "text": "這是示範的一句", "tr": "sample"}, {"t": 70, "text": long}, {"t": 75, "text": "e\u0301👍🏽 ok"}, {"t": 80, "text": "مرحبا بكم"}, {"t": 85, "text": ""}]
    real, clk = O.time, [500.0]
    O.time = SimpleNamespace(perf_counter=lambda: clk[0], time=real.time, sleep=real.sleep)
    try:
        for kind in F.NAMES:
            cfg["overlay"]["fx"] = kind
            o = O.Overlay(st, cfg, {"cfg_version": 1, "unlocked": False}, lambda: None)
            o.scale, o.fs, o.pad, o.W, o.valign, o.align = 1.0, 30, 18, 800, "bottom", "left"
            o.head = int(30 * (O.ovshow.HEAD if kind == "show" else F.HEAD)); o.H = 140 + o.head
            scr, cnt = Image.new("RGBA", (o.W, o.H)), [0]
            def pres(im, top=0):
                scr.paste(im, (0, top)); cnt[0] += 1
            o.present, o.push, o.alpha, o.fade, o.pushed_alpha = pres, (lambda: None), 255, 1.0, 255
            base, ok, fit = clk[0], True, True
            for i in range(int(27 * 20)):
                p = 60 + i / 20
                clk[0] = base + i / 20
                o.paint(tr, p)
                f = o.block["fx"]
                ok = ok and (f is not None) == (o.block_key[0] == "line" and o.block["main"] != "مرحبا بكم")
                fit = fit and (f is None or f.at[0] + f.w <= o.W)
                if abs(p - 68.0) < 0.01:
                    quiet = cnt[0]
                if abs(p - 69.0) < 0.01:
                    quiet = cnt[0] - quiet
                    one = o.block["fx"]
            check(f"浮動歌詞動畫 {kind}：整首走完，長句放得下、阿拉伯文用原本的畫法", ok and fit)
            check(f"浮動歌詞動畫 {kind}：整句唱完就不再重畫", quiet == 0, quiet)
            if kind == "bounce":
                a = Image.new("RGBA", (o.W, o.H)); one.draw(a, *one.at, 60.0, 2.0)
                check("浮動歌詞動畫：還沒唱到的整句已經看得到", a.getbbox()[2] >= one.at[0] + one.w - 8)
        n = F.FxLine("show", "ab cd", 30, 700, O.pick_font, (255, 200, 100), False)
        n.set_times(0, 4, [[1.0, 0.4, "ab "], [3.0, 0.4, "cd"]])
        check("浮動歌詞動畫：有逐字時間就照逐字時間", [round(u.t, 2) for u in n.units] == [1.0, 1.2, 3.0, 3.2], [u.t for u in n.units])
        import ovshow as V
        odd = ["…", "!?", "👍🏽👍", "字", "「夜の街」を", "W" * 60, "很" * 50, "la la la la", "  前後  空白  ", "사랑해 너를 사랑해", "再見 goodbye 再見", "再一次把手舉高"]
        good, shots = True, []
        for i, s in enumerate(odd):
            v = V.ShowLine(s, 30, 700, O.pick_font, (255, 200, 100), False, i, "x")
            v.set_times(0, 3)
            ts, im = [g.t for g in v.glyphs], Image.new("RGBA", (760, 160))
            v.draw(im, 20, 60, 1.0, 0.5); v.draw(im, 20, 60, 3.0, 9.0, leave=0.1)
            good = good and "".join(g.ch for g in v.glyphs) == "".join(s.split()) and ts == sorted(ts) and v.w <= 701
        check("浮動歌詞演出：怪句子也畫得出來，字不會少、照順序唱、放得下", good)
        for i in range(12):
            shots.append(V.ShowLine("城市的燈慢慢亮起來", 30, 700, O.pick_font, (255, 200, 100), False, i, "x").shot)
        check("浮動歌詞演出：連續兩句不會是同一種版面，五種都會用到", all(a != b for a, b in zip(shots, shots[1:])) and len(set(shots)) == 5, shots)
        check("浮動歌詞演出：疊詞不拆開", [w for w, _ in V.words_of("好遠好遠")] == ["好遠", "好遠"])
        check("浮動歌詞動畫：附加符號和表情不拆開", F.split("e\u0301👍🏽") == ["e\u0301", "👍🏽"])
    finally:
        O.time = real
        cfg["overlay"].pop("fx", None)
    st["lyrics"]["lines"] = [{"t": 60, "text": "這是示範的一句", "tr": "sample"}, {"t": 65, "text": "下一句示範"}, {"t": 70, "text": "再下一句"}]
    for shape in ("float", "island"):
        cfg["notch_style"]["shape"] = shape
        n = N.Notch(st, cfg, {"art": lambda i: buf.getvalue()})
        n.setup_scale(1.25)
        n.devices = [{"name": "m", "level": 80, "kind": "mouse", "charging": False}]
        n.expanded, n.exk, n.cw, n.ch = True, 1.0, float(n.px(N.EXP_W)), float(n.px(n.exp_height()))
        now = _t.perf_counter(); n.vy_t = now
        a = n.render(tr, 61.5, now); ha = dict(n.hit)
        fast = getattr(n, "_still_key", None) is not None
        n.settled_main = lambda *x: False; n.vy_t = now
        b = n.render(tr, 61.5, now)
        check(f"膠囊展開 ({shape})：存起來的底圖跟整張重畫一樣、按鈕位置也一樣", fast and same(a, b) and ha == n.hit, (fast, set(ha) ^ set(n.hit)))
_draw_test()

OUT.write(f"\n{'全部通過' if not fails else '失敗: ' + ', '.join(fails)}\n")
OUT.flush()  # 背景執行緒還在時，結束程式不一定會把剩下的字寫出來
sys.exit(1 if fails else 0)
