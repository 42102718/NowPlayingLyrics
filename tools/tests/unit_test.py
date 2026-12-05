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

OUT.write(f"\n{'全部通過' if not fails else '失敗: ' + ', '.join(fails)}\n")
sys.exit(1 if fails else 0)
