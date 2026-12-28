"""
Hummi 哼哼 (舊名 Now Playing Lyrics) — 讀取 Windows 媒體工作階段 (Spotify / YouTube Music / 瀏覽器)，
自動抓同步歌詞 (LRCLIB → 網易雲 備援)，透過 WebSocket 即時推送給網頁 UI。

執行：python server.py   然後打開 http://localhost:8765
"""
import asyncio
import contextvars
import os
import sys

FROZEN = getattr(sys, "frozen", False)  # 打包成 .exe 時為 True
# 專案資料夾 (app/ 的上一層)：web/ 網頁、assets/ 圖示
PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 程式資源：打包後在 _MEIPASS (裡面一樣是 web/、assets/)，原始碼執行時在專案資料夾
RES_DIR = getattr(sys, "_MEIPASS", PROJECT_DIR)
# 使用者資料 (設定、紀錄、瀏覽器快取)：打包後放 %APPDATA%\NowPlayingLyrics，原始碼執行時放 devdata/
DATA_DIR = (os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "NowPlayingLyrics")
            if FROZEN else os.path.join(PROJECT_DIR, "devdata"))
os.makedirs(DATA_DIR, exist_ok=True)

if sys.stdout:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
# 錯誤記錄：沒有主控台 (pythonw / .exe) 時輸出寫到 app.log (每行有時間、上一次的留成 app.prev.log)；
# 沒接住的錯誤、底層當掉都會記下來 (見 diag.py)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import diag  # noqa: E402
diag.setup(DATA_DIR, to_file=not sys.stdout or FROZEN)
import hashlib
import io
import json
import re
import ctypes
import threading
import time
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

import aiohttp
from aiohttp import web
from opencc import OpenCC
from winrt.windows.media.control import (
    GlobalSystemMediaTransportControlsSessionManager as SessionManager,
)
from winrt.windows.storage.streams import DataReader

ROOT = Path(RES_DIR)
WEB = ROOT / "web"        # index.html、stage.html、prompter.html、folia_web/
ASSETS = ROOT / "assets"  # 圖示
DATA = Path(DATA_DIR)
PORT = int(os.environ.get("PORT", 8765))
POLL_INTERVAL = 0.2  # 秒
VERSION = "1.8.8"
APP_NAME = "Hummi 哼哼"
UA = f"Hummi/{VERSION} (https://github.com/42102718/NowPlayingLyrics)"

PLAYING = 4  # GlobalSystemMediaTransportControlsSessionPlaybackStatus.PLAYING

# ───────────────────────── 設定檔 ─────────────────────────
CONFIG_PATH = DATA / "config.json"
# 介面質感 (設計風格)
LOOKS = ('glass', 'flat', 'fluent', 'material', 'neu', 'clay', 'bento', 'swiss', 'editorial', 'brutal', 'skeuo', 'y2k', 'crt', 'aurora', 'ink', 'liquid')

def clean_accent(v):
    v = v if isinstance(v, dict) else {}
    color = str(v.get("color") or "")
    return {"custom": bool(v.get("custom")), "color": color.lower() if re.fullmatch(r"#[0-9a-fA-F]{6}", color) else "#ff8a5c"}


DEFAULT_CONFIG = {
    "offset": 0.0,
    "notch": True,   # 螢幕頂端的小膠囊 (跟主視窗分開，一直都在)
    "ui_zoom": 100,    # 介面大小 % (字、按鈕一起放大，給看不清楚的人)
    "theme": "night",  # 主視窗風格：night 夜光 / dawn 晨霧 / mono 極簡 / neon 霓虹 / paper 紙本 / oasis 綠洲 / crimson 緋紅 /
    #                    cassette 卡帶 / vapor 蒸氣波 / ocean 深海 / sakura 櫻花 / matcha 抹茶
    "ui_look": "glass",   # 介面質感 (設計風格)：見 LOOKS
    "cover_accent": True,  # 重點色跟著封面最鮮豔的顏色
    "accent": {"custom": False, "color": "#ff8a5c"},  # 沒有跟著封面時：custom = 用自己選的顏色，不然用配色原本的
    "time_tint": True,     # 時間感知配色：晚上加一層很淡的暖色、稍微調暗
    "ui_sound": False,     # 操作時很輕的「咔」聲 (預設關：直播時 OBS 會錄到桌面聲音)
    "layout": "classic",  # 主視窗版面：classic 經典 / mirror 鏡像 / center 置中 / immersive 沉浸 / vinyl 唱片 / deck 3D 唱盤 / bento 便當格 / editorial 雜誌 / stack 卡片堆疊 / sidebar 側邊欄 / sheet 底部抽屜
    "lyr_style": "flow",  # 主視窗歌詞呈現：flow 流動 / clear 清晰 / center 置中 / spot 聚光 / karaoke 卡拉OK / type 打字機 / pop 彈跳
    "auto_pause": {"lock": True, "unplug": True, "resume": True},  # 鎖定 / 拔耳機時暫停，回來接著播
    "taskbar_progress": True,  # 工作列圖示上顯示播放進度
    "hotkeys": True,     # 全域快捷鍵 Ctrl+Alt+… (遊戲裡也能切歌、調音量)
    "hotkey_map": {},    # 使用者自己錄的全域快捷鍵：動作 -> "Ctrl+Alt+Shift+M"
    "music_only": True,  # 只偵測音樂 App：不讀瀏覽器、抖音、影片播放器 (開台時不會露出其他分頁的標題)
    "browser_music": False,  # 只偵測音樂 App 時，也讀瀏覽器裡的音樂平台 (YouTube Music、Spotify 網頁版…；一般影片照樣不讀)
    "notch_opts": {
        "battery": True,    # 藍牙裝置 / 筆電電量
        "peek": True,       # 換歌時彈出封面和歌名
        "spectrum": True,   # 真實頻譜 + 邊緣光暈 (只錄播放器的聲音)
        "gestures": True,   # 滾輪調播放器音量、觸控板左右滑切歌
        "cat": True,        # 膠囊裡的哼哼貓 (關掉就是原本的音量條)
        "clock": True,      # 膠囊常駐時間和天氣；沒在唱歌詞時變成大時鐘
        "vinyl": True,      # 展開時唱片從封面後面滑出來轉 (暫停時縮回去)
    },
    # 膠囊展開後可以翻的頁 (notch_cards.py)
    "notch_cards": {"calendar": True, "today": True, "weather": True, "system": False, "stream": True},
    "weather": {},  # 天氣頁的城市：{"name", "where", "lat", "lon", "county"} (只送城市座標給 Open-Meteo；台灣的直接問中央氣象署)
    "weather_alerts": True,  # 台灣：中央氣象署的天氣特報在膠囊提醒
    "folia": {"enabled": False},  # 把歌和歌詞送到 Folia 舞台 (唱歌台用)
    "font": "",  # 字體家族 (英文名)；空白 = 預設 (Inter + 微軟正黑體)
    "ai": {
        "enabled": True,          # 找不到同步歌詞時用 AI 聽寫 / 對時
        "pause_fullscreen": True,  # 全螢幕遊戲時暫停 (避免把遊戲聲音當歌詞)
    },
    "background": {
        "mode": "album",      # album / color / gradient / image / mica / float (浮空玻璃：視窗本身透明)
        "color1": "#2a1f5c",
        "color2": "#a0346e",
        "image": "",          # DATA/backgrounds 裡的檔名
        "blur": 90,           # px
        "dim": 35,            # 0~90 %
        "blobs": True,        # 流動光暈
    },
    "overlay": {
        "enabled": True,
        "preset": "bottom-left",   # bottom-left / bottom-center / bottom-right / top-center / custom
        "x": 0, "y": 0,            # custom 時的位置 (實體像素)
        "align": "left",           # custom 時的對齊
        "font_size": 46,
        "width": 1200,
        "bg_opacity": 0,           # 0~100
        "show_translation": False,  # 歌詞翻譯 (主視窗、舞台、浮動歌詞、Folia 一起)；預設關
        "show_next": True,
        "show_reading": False,     # 日文歌：主句下面多一行讀音 (跟著「日文讀音」的設定：羅馬拼音 / 其他都用平假名)
        "color": "album",          # white / album
        "auto_hide": True,         # 主視窗或舞台開著時自動隱藏 (避免同時好幾份歌詞)
        "monitor": "primary",      # primary / active (跟著正在用的螢幕) / mouse / 螢幕裝置名稱
        "fullscreen": "dim",       # 全螢幕遊戲時：normal 照常 / dim 變淡 / hide 隱藏
    },
    "notch_monitor": "primary",    # 膠囊在哪個螢幕 (同上)
    "game": {"enabled": True, "notch": "alerts"},  # 遊戲模式：全螢幕時；膠囊 alerts 只彈重要提醒 / hide 藏起來
    "net_alert": True,             # 網路斷線 / 恢復時膠囊提醒
    "jp_reading": "off",           # 日文讀音：off / furigana (漢字標平假名) / hiragana (整句平假名) / romaji
    "ko_reading": "off",           # 韓文讀音：off / romaji (每句下面一行羅馬拼音)
    # 翻譯：lang 翻成什麼語言、machine 沒有人工翻譯時用機器翻譯、provider mymemory (免費) / deepl (自己的金鑰)、
    # email 給 MyMemory 的 (額度變 10 倍，可不填)
    "translate": {"lang": "zh-TW", "machine": True, "provider": "mymemory", "deepl_key": "", "email": ""},
    "notch_style": {"shape": "island", "color": "black", "hover": "smart"},  # 形狀 island/float/bar、顏色 black/album/theme、展開 smart/fast/click
    "wallpaper": {"enabled": False, "monitor": "primary"},
    "share": {"folder": "", "name": ""},
    # 雲端共用修正：大家換的歌詞版本、對好的時間互相分享 (只送歌名雜湊和時間，不送個人資料)。
    # id 是隨機的安裝 ID；admin 是開發者自己的管理密碼 (一個人修就算數)，一般使用者是空的
    "cloud": {"enabled": True, "id": "", "admin": ""},
    "chat": {"channel": "", "token": "", "bot": "", "commands": "!song !歌名 !這什麼歌 !歌"},
    # 直播點歌單：open 開放點歌、auto_next 唱完自動下一首、per_user 每人同時最多幾首 (0 = 不限)、
    # platform 換歌時在哪裡打開搜尋 (auto 跟著現在的播放器 / spotify / ytmusic / youtube / none)、suffix 搜尋時加在後面的字 (例如「伴奏」)
    "queue": {"open": False, "auto_next": False, "per_user": 2, "cmds": "!點歌 !sr", "platform": "auto", "suffix": ""},
    # 今天開什麼台：off 不在直播 / sing 唱歌台 (點唱) / chat 聊天台、draw 畫畫台 (點播) / game 遊戲台。
    # 每種台記住自己的點歌設定 (開不開放、唱完自動準備下一首、搜尋時加上的字)
    "stream": {"mode": "off", "modes": {
        "sing": {"open": True, "auto_next": False, "suffix": "伴奏"},
        "chat": {"open": False, "auto_next": False, "suffix": ""},
        "draw": {"open": False, "auto_next": True, "suffix": ""},
        "game": {"open": False, "auto_next": False, "suffix": ""}},
        "layouts": {}},  # 每種台記住的畫面 (直播看板、浮動歌詞、膠囊開不開)
    # 開台時這些畫面躲開螢幕擷取 (OBS 的顯示器擷取錄不到，自己看得到)
    "capture_hide": {"overlay": True, "notch": True, "prompter": True},
    "tour_done": True,  # 新手導覽看過了沒 (第一次安裝才是 False；舊使用者不跳)
    # 手機遙控：同一個 Wi-Fi 的手機掃 QR 打開遙控頁 (預設關；code = 6 位數配對碼，換一組就把連過的手機都踢掉)
    "remote": {"enabled": False, "code": "", "port": 8766},
    "close_hint": False,  # 第一次按 × 關主視窗時提醒過了沒  # 直播聊天室點歌指令 (Twitch)  # 和朋友共享歌詞的雲端資料夾、顯示的名字  # 桌布模式：舞台放在桌面圖示後面
}


STREAM_MODES = ("off", "sing", "chat", "draw", "game")
REQUEST_KIND = {"sing": "sing", "chat": "play", "draw": "play"}  # 點唱 / 點播


def queue_cfg():
    """點歌單現在用的設定：共用的 (指令、每人上限、搜尋平台) + 這種台自己的 (開不開放、自動下一首、搜尋加上的字)。"""
    mode = config["stream"]["mode"]
    m = config["stream"]["modes"].get(mode, {})
    kind = REQUEST_KIND.get(mode)
    return {**config["queue"], **m, "open": bool(m.get("open")) and kind is not None, "mode": mode, "kind": kind}


def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        saved = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        cfg["offset"] = float(saved.get("offset", 0))
        cfg["notch"] = bool(saved.get("notch", True))
        try:
            cfg["ui_zoom"] = max(70, min(200, int(saved.get("ui_zoom", 100))))
        except (TypeError, ValueError):
            cfg["ui_zoom"] = 100
        cfg["theme"] = saved.get("theme") if saved.get("theme") in ('night', 'dawn', 'mono', 'neon', 'paper', 'oasis', 'crimson', 'cassette', 'vapor', 'ocean', 'sakura', 'matcha') else "night"
        cfg["music_only"] = bool(saved.get("music_only", True))
        cfg["browser_music"] = bool(saved.get("browser_music", False))
        cfg["hotkeys"] = bool(saved.get("hotkeys", True))
        hm = saved.get("hotkey_map")
        cfg["hotkey_map"] = {str(k): str(v) for k, v in hm.items() if isinstance(v, str)} if isinstance(hm, dict) else {}
        cfg["taskbar_progress"] = bool(saved.get("taskbar_progress", True))
        cfg["notch_monitor"] = str(saved.get("notch_monitor", "primary") or "primary")
        gm = saved.get("game") or {}
        cfg["game"] = {"enabled": bool(gm.get("enabled", True)),
                       "notch": gm.get("notch") if gm.get("notch") in ("show", "alerts", "hide") else "alerts"}
        cfg["net_alert"] = bool(saved.get("net_alert", True))
        cfg["cover_accent"] = bool(saved.get("cover_accent", True))
        cfg["accent"] = clean_accent(saved.get("accent"))
        cfg["time_tint"] = bool(saved.get("time_tint", True))
        cfg["ui_sound"] = bool(saved.get("ui_sound", False))
        cfg["ui_look"] = saved.get("ui_look") if saved.get("ui_look") in LOOKS else "glass"
        cfg["layout"] = saved.get("layout") if saved.get("layout") in ('classic', 'mirror', 'center', 'immersive', 'vinyl', 'deck', 'bento', 'editorial', 'stack', 'sidebar', 'sheet') else "classic"
        cfg["lyr_style"] = saved.get("lyr_style") if saved.get("lyr_style") in ('flow', 'clear', 'center', 'spot', 'karaoke', 'type', 'pop', 'space') else "flow"
        if isinstance(saved.get("stage_live"), dict):
            cfg["stage_live"] = saved["stage_live"]
        cfg["jp_reading"] = saved.get("jp_reading") if saved.get("jp_reading") in ("off", "furigana", "hiragana", "romaji") else "off"
        cfg["ko_reading"] = "romaji" if saved.get("ko_reading") == "romaji" else "off"
        tl = saved.get("translate") or {}
        cfg["translate"].update({k: v for k, v in tl.items() if k in cfg["translate"]})
        if cfg["translate"]["lang"] not in ("zh-TW", "en", "ja", "ko", "es", "fr", "de", "th", "vi", "id"):
            cfg["translate"]["lang"] = "zh-TW"
        ns = saved.get("notch_style") if isinstance(saved.get("notch_style"), dict) else {}
        cfg["notch_style"] = {"shape": ns.get("shape") if ns.get("shape") in ("island", "float", "bar") else "island",
                              "color": ns.get("color") if ns.get("color") in ("black", "album", "theme") else "black",
                              "hover": ns.get("hover") if ns.get("hover") in ("smart", "fast", "click") else "smart"}
        if isinstance(saved.get("timer"), dict):
            cfg["timer"] = {"custom": int(saved["timer"].get("custom", 20))}
        st = saved.get("stream") or {}
        if st.get("mode") in STREAM_MODES:
            cfg["stream"]["mode"] = st["mode"]
        for k, v in (st.get("modes") or {}).items():
            if k in cfg["stream"]["modes"] and isinstance(v, dict):
                cfg["stream"]["modes"][k].update({kk: vv for kk, vv in v.items() if kk in ("open", "auto_next", "suffix")})
        cfg["stream"]["layouts"] = {k: {kk: bool(vv) for kk, vv in v.items() if kk in ("prompter", "overlay", "notch")}
                                    for k, v in (st.get("layouts") or {}).items() if k in STREAM_MODES and isinstance(v, dict)}
        ch_ = saved.get("capture_hide") or {}
        cfg["capture_hide"] = {k: bool(ch_.get(k, True)) for k in ("overlay", "notch", "prompter")}
        cfg["close_hint"] = bool(saved.get("close_hint", False))
        q = saved.get("queue") or {}
        cfg["queue"] = {**DEFAULT_CONFIG["queue"], **{k: v for k, v in q.items() if k in DEFAULT_CONFIG["queue"]}}
        ch = saved.get("chat") or {}
        cfg["chat"].update({k: str(ch.get(k) or "") for k in ("channel", "token", "bot") if k in ch})
        if ch.get("commands"):
            cfg["chat"]["commands"] = str(ch["commands"])[:200]
        cl = saved.get("cloud") or {}
        cfg["cloud"] = {"enabled": bool(cl.get("enabled", True)), "id": str(cl.get("id") or "")[:40],
                        "admin": str(cl.get("admin") or "")[:100]}
        sh = saved.get("share") or {}
        cfg["share"] = {"folder": str(sh.get("folder") or ""), "name": str(sh.get("name") or "")[:20]}
        rm = saved.get("remote") or {}
        code = str(rm.get("code") or "")
        try:
            rport = max(1024, min(65535, int(rm.get("port") or 8766)))
        except (TypeError, ValueError):
            rport = 8766
        cfg["remote"] = {"enabled": bool(rm.get("enabled", False)), "code": code if re.fullmatch(r"\d{6}", code) else "",
                         "port": rport}
        wp =saved.get("wallpaper") or {}
        cfg["wallpaper"] = {"enabled": bool(wp.get("enabled", False)), "monitor": str(wp.get("monitor") or "primary")}
        ap = saved.get("auto_pause") or {}
        cfg["auto_pause"] = {k: bool(ap.get(k, True)) for k in ("lock", "unplug", "resume")}
        if isinstance(saved.get("window"), dict):
            cfg["window"] = saved["window"]
        cfg["notch_opts"].update({k: bool(v) for k, v in saved.get("notch_opts", {}).items() if k in cfg["notch_opts"]})
        cfg["notch_cards"].update({k: bool(v) for k, v in (saved.get("notch_cards") or {}).items() if k in cfg["notch_cards"]})
        wx = saved.get("weather") or {}
        if isinstance(wx, dict) and isinstance(wx.get("lat"), (int, float)) and isinstance(wx.get("lon"), (int, float)):
            cfg["weather"] = {"name": str(wx.get("name") or "")[:40], "where": str(wx.get("where") or "")[:60],
                              "lat": float(wx["lat"]), "lon": float(wx["lon"])}
            if wx.get("county"):
                cfg["weather"]["county"] = str(wx["county"])[:10]
        cfg["weather_alerts"] = bool(saved.get("weather_alerts", True))
        cfg["font"] = str(saved.get("font", "") or "")
        cfg["background"].update({k: v for k, v in saved.get("background", {}).items() if k in cfg["background"]})
        cfg["ai"].update({k: v for k, v in saved.get("ai", {}).items() if k in cfg["ai"]})
        cfg["overlay"].update({k: v for k, v in saved.get("overlay", {}).items() if k in cfg["overlay"]})
        if not saved.get("tr_off_v181"):  # 1.8.1 起翻譯預設關：舊設定裡的「開」是以前的預設值，一律先關掉，要的人再打開
            cfg["overlay"]["show_translation"] = False
        cfg["tr_off_v181"] = True
        dv = saved.get("devices") or {}
        cfg["devices"] = {"low": int(dv.get("low", 15)), "tray": bool(dv.get("tray", True)),
                          "hidden": [str(x) for x in dv.get("hidden", [])][:50]}
        # 舊版 (1.4 以前) 沒有 seen_version：算是「更新上來的」，要給他看新功能
        cfg["seen_version"] = str(saved.get("seen_version", "1.4"))
        cfg["tour_done"] = bool(saved.get("tour_done", True))
        cfg["auto_update"] = bool(saved.get("auto_update", True))
        cfg["folia"]["enabled"] = bool((saved.get("folia") or {}).get("enabled", False))
        cfg["update_notified"] = str(saved.get("update_notified", ""))
    except Exception:
        cfg["seen_version"] = VERSION  # 第一次安裝：不用跳「新功能」，改成新手導覽
        cfg["tour_done"] = False
    return cfg


def save_config():
    try:
        CONFIG_PATH.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print("[config]", e)


config = load_config()
# 給浮動視窗的執行期旗標 (不存檔)
runtime = {"unlocked": False, "cfg_version": 0}
runtime["on_volume"] = lambda lv: volume_changed(lv)  # 膠囊滾輪、浮動歌詞滾輪調了音量


def config_changed():
    runtime["cfg_version"] += 1
    save_config()


def show_tr():
    return bool(config["overlay"].get("show_translation"))


def lyr_view(lyr):
    """給主視窗、舞台的歌詞：翻譯關掉時不送翻譯 (原本的資料還留著，打開馬上就有)；
    日文讀音打開時加上 ruby (漢字標音) 或 rd (整句平假名 / 羅馬拼音)。"""
    if not lyr:
        return lyr
    lines = lyr.get("lines") or []
    tr_off = not show_tr() and any(l.get("tr") for l in lines)
    mode = config.get("jp_reading", "off")
    ko = config.get("ko_reading", "off") == "romaji"
    if not tr_off and mode == "off" and not ko:
        return lyr
    if tr_off:
        lines = [{k: v for k, v in l.items() if k != "tr"} for l in lines]
    if mode != "off":
        try:
            import jp_reading
            lines = jp_reading.apply(lines, mode)
        except Exception as e:
            print("[jp]", repr(e), flush=True)
    if ko:  # 韓文歌：每句下面一行羅馬拼音
        try:
            import ko_reading
            lines = ko_reading.apply(lines)
        except Exception as e:
            print("[ko]", repr(e), flush=True)
    return {**lyr, "lines": lines}


# ───────────────────────── 繁體轉換 ─────────────────────────
_cc = OpenCC("s2tw")
KANA = re.compile(r"[぀-ヿ]")


_cc_s = None


def to_simp(s: str) -> str:
    """網易雲、酷狗、QQ 音樂只認簡體：「愛你是我的秘密」搜不到，「爱你是我的秘密」才找得到。日文不轉。"""
    global _cc_s
    if not s or KANA.search(s):
        return s
    if _cc_s is None:
        _cc_s = OpenCC("t2s")
    try:
        return _cc_s.convert(s)
    except Exception:
        return s


def to_trad(s: str) -> str:
    # 含假名的是日文，不要轉 (避免把日文漢字改掉)
    if not s or KANA.search(s):
        return s
    return _cc.convert(s)


def respace_words(text, w):
    """有些來源的逐字時間把字和字之間的空白拿掉了 (Beautiful、world)，舞台上就黏成「Beautifulworld」。
    照整句原文，把兩個字之間的空白補回前一個字後面；對不上原文就整句不動。"""
    if not text or not w:
        return
    pos, adds, last = 0, [], None
    for i, s in enumerate(w):
        piece = (s[2] or "").strip()
        if not piece:
            if s[2] and last is not None:
                last = i  # 本來就有一格「空白」：不用再補
            continue
        j = text.find(piece, pos)
        if j < 0:
            return
        gap = text[pos:j]
        if gap.strip():
            return  # 中間有原文沒有的字：對不上
        if gap and last is not None and not w[last][2][-1:].isspace() and not s[2][:1].isspace():
            adds.append((last, gap))
        pos, last = j + len(piece), i
    for i, gap in adds:
        w[i][2] += gap


def traditionalize(result):
    for l in result.get("lines", []):
        if l.get("w"):
            respace_words(l.get("text") or "", l["w"])
        l["text"] = to_trad(l["text"])
        if l.get("tr"):
            l["tr"] = to_trad(l["tr"])
        if l.get("w"):  # 逐字：整句一起轉 (詞的轉換比較準)，再照原本每個字的長度切回去
            joined = "".join(s[2] for s in l["w"])
            conv = to_trad(joined)
            if len(conv) == len(joined):
                i = 0
                for s in l["w"]:
                    n = len(s[2])
                    s[2] = conv[i:i + n]
                    i += n
    return result


# ───────────────────────── 來源辨識 ─────────────────────────
_win_titles = {"t": 0.0, "v": []}
_ytm_seen: dict = {}  # 確認過是 YouTube Music 網頁版的歌 (歌名, 歌手) → 時間：分頁切到後面也還認得


def _browser_window_titles():
    """所有瀏覽器視窗的標題 (每個視窗是它目前顯示的分頁)，1 秒內重複叫用快取。"""
    now = time.time()
    if now - _win_titles["t"] < 1.0:
        return _win_titles["v"]
    out = []
    try:
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32

        def cb(h, _):
            n = u.GetWindowTextLengthW(h)
            if n and u.IsWindowVisible(h):
                c = ctypes.create_unicode_buffer(64)
                u.GetClassNameW(h, c, 64)
                if c.value.startswith("Chrome_WidgetWin") or c.value == "MozillaWindowClass":
                    b = ctypes.create_unicode_buffer(n + 1)
                    u.GetWindowTextW(h, b, n + 1)
                    out.append(b.value)
            return True
        u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)(cb), 0)
    except Exception:
        pass
    _win_titles.update(t=now, v=out)
    return out


def is_ytm_tab(title, artist):
    """瀏覽器在播的是不是 YouTube Music 網頁版：分頁標題是「歌名 - YouTube Music」。
    YouTube Music 上「影片」類的歌 (翻唱、自己上傳的) 沒有專輯，只看專輯會漏掉。
    確認過一次就記住 (分頁切到後面、視窗標題變成別的分頁也還認得)。"""
    title = (title or "").strip()
    if not title:
        return False
    k = (title, artist or "")
    if k in _ytm_seen:
        return True
    for w in _browser_window_titles():
        if w.startswith(title) and "YouTube Music" in w[len(title):len(title) + 20]:
            if len(_ytm_seen) > 200:
                _ytm_seen.clear()
            _ytm_seen[k] = time.time()
            return True
    return False


def classify_source(app_id: str, title: str, artist: str) -> str:
    a = app_id.lower()
    if "spotify" in a:
        return "Spotify"
    if "youtube music" in a or "ytmusic" in a or "cinhimbnkk" in a:  # cinhimbnkk…：YouTube Music 的 Chrome App
        return "YouTube Music"
    if any(b in a for b in ("chrome", "msedge", "firefox", "brave", "opera", "vivaldi")):
        return "瀏覽器"
    return app_id.split("!")[0].split("\\")[-1].replace(".exe", "") or "未知"


# 瀏覽器裡播的不一定是音樂：Shorts / TikTok / 一般影片不該去找歌詞或讓 AI 聽寫
SHORT_TAG = re.compile(r"#(?:shorts?|tiktok|reels?|抖音)(?![a-z])", re.I)
MUSIC_HINT = re.compile(
    r"\s[-–—]\s|\b(?:m/?v|official|audio|lyrics?|cover|remix|live|acoustic|instrumental|karaoke|ost|"
    r"sped\s*up|slowed|nightcore)\b|歌詞|歌词|翻唱|音樂|音乐|歌曲|主題曲|主题曲|插曲|片尾曲|片頭曲|伴奏|純音樂|"
    r"가사|커버|歌ってみた|カバー", re.I)
# 動畫 / 影集 / 影音平台：標題常是「某動畫 [1] - 巴哈姆特動畫瘋」，裡面的「 - 」會被誤認成「歌手 - 歌名」，AI 就去聽寫台詞
VIDEO_SITE = re.compile(
    r"動畫瘋|动画疯|巴哈姆特|ani\.gamer|bilibili|哔哩哔哩|嗶哩嗶哩|netflix|disney\+|crunchyroll|愛奇藝|爱奇艺|iqiyi|"
    r"騰訊視頻|腾讯视频|优酷|優酷|kktv|line tv|friday影音|myvideo|catchplay|hami video|prime video|wetv|\bviu\b|"
    r"第\s*\d+\s*[集話话季]|\[\s*\d{1,3}\s*\]|\bEP\.?\s*\d{1,3}\b|\bepisode\s*\d+|\bS\d{1,2}E\d{1,3}\b", re.I)
SONG_WORD = re.compile(r"主題曲|主题曲|片頭曲|片头曲|片尾曲|插曲|\b(?:OP|ED|AMV|MV|lyrics?|full song|song)\b|歌詞|歌词|歌曲|翻唱", re.I)
# 伴奏 / 卡拉 OK 版：沒有人聲，AI 聽不出歌詞；用原曲的歌詞 (伴奏通常跟原曲同一個編曲，時間對得上，正好跟著唱)
INST_TAG = re.compile(
    r"[\(\[【（「]?\s*(?:(?:ktv|KTV)\s*)?(?:純伴奏|纯伴奏|伴奏版?|伴唱版?|導唱|导唱|卡拉\s*ok|(?:高音質)?カラオケ(?:音源)?|オフボーカル|"
    # 日本的伴奏影片：ニコカラ、歌なし、ガイドメロディ付き、原曲キー、-2キー…
    r"ニコカラ|歌なし|ボーカルなし|インスト(?:ゥルメンタル)?|on\s*vocal|ガイド(?:メロ(?:ディ)?)?(?:付き|つき|なし|無し|あり|有り)|"
    r"原曲キー(?:\s*[±+\-−]?\s*\d+)?|[±+\-−]\s*\d+\s*キー|キー\s*[±+\-−]\s*\d+|"
    r"karaoke(?:\s*ver(?:sion|\.)?)?|instrumental(?:\s*ver(?:sion|\.)?)?|\binst\.?(?=\W|$)|off\s*vocal|"
    r"消音版?|去人聲版?|去人声版?|無人聲版?|无人声版?|"
    # 器樂翻奏 (鋼琴版、吉他版、八音盒…)：一樣沒有人聲，用原曲歌詞
    r"(?:鋼琴|钢琴|吉他|木吉他|八音盒|音樂盒|音乐盒|古箏|古筝|二胡|小提琴|大提琴|口琴|長笛|长笛|琵琶|笛子|電音|电音|純音樂|纯音乐|輕音樂|轻音乐)(?:演奏|獨奏|独奏)?版|"
    r"(?:piano|guitar|acoustic guitar|music\s*box|violin|cello|lullaby)\s*(?:ver(?:sion|\.)?|cover|arrangement|instrumental)|"
    r"(?<=[\(\[【（])\s*(?:piano|guitar|music\s*box|violin)\s*(?=[\)\]】）]))\s*[\)\]】）」]?", re.I)


# 歌手 / 專輯看得出是器樂翻奏 (例如「林子安AnViolin」、「Piano Collection」)：標題沒寫也當伴奏
INST_ARTIST = re.compile(r"piano|violin|cello|guitar|music\s*box|kalimba|lullaby|ocarina|鋼琴|钢琴|小提琴|大提琴|吉他|八音盒|音樂盒|音乐盒|"
                         r"古箏|古筝|二胡|琵琶|演奏", re.I)
# 專輯要寫得很明確 (Billy Joel 的專輯就叫〈Piano Man〉，不能因為有 Piano 就當伴奏)
INST_ALBUM = re.compile(r"(?:piano|violin|cello|guitar|music\s*box|kalimba|lullaby)\s*(?:collection|covers?|versions?|ver\.?|arrangements?|"
                        r"instrumentals?|renditions?|tribute|lullab(?:y|ies))|\binstrumentals?\b|karaoke|伴奏|演奏|純音樂|纯音乐|"
                        r"(?:鋼琴|钢琴|小提琴|吉他|八音盒|音樂盒|音乐盒|古箏|古筝)(?:曲|版|演奏|翻奏|cover)|\bcover(?:s|\s*album)?\b", re.I)


# 翻唱、改編、變速版：歌詞跟原曲一樣，找不到就用原唱的版本 (速度不同就按比例調時間)
COVER_TAG = re.compile(
    r"[\(（\[【]?\s*(?:女[声聲]版|男[声聲]版|女版|男版|翻唱版?|cover版?|dj\s*版|dj\s*remix|remix\s*版|抖音版|"
    r"\d\.\d+\s*x|[0-9.]+\s*倍速?|加速版?|降速版?|慢速版?|慢放版?|降[调調]版?|升[调調]版?|"
    r"氛[围圍]版|治[愈癒]版|[伤傷]感版|[热熱]搜版|片段|女生版|男生版|童[声聲]版|合唱版|对唱版|對唱版)\s*[\)）\]】]?", re.I)


def cover_base(title):
    """翻唱 / 改編版的原曲歌名；不是就 None。"""
    t, who = orig_singer(title)
    if who or COVER_TAG.search(t):
        base = clean_title(COVER_TAG.sub(" ", t))
        base = PAREN.sub(" ", base).strip(" -–—|") or base
        return re.sub(r"\s+", " ", base).strip() or None
    return None


# 標題直接寫了原唱：「稻香 (鋼琴版) [原唱: 周杰倫]」「Lemon (Originally by 米津玄師)」「小幸運 翻自 田馥甄」
ORIG_SINGER = re.compile(
    r"[\(\[【（「［]\s*(?:原唱(?:者)?|原曲(?:歌手|アーティスト)?|オリジナル(?:歌手|アーティスト)|翻自|cover\s*of|cover\s*[:：]|originally\s*(?:performed\s*)?by|orig\.?\s*by)\s*[:：]?\s*([^\)\]】）」］]+?)\s*[\)\]】）」］]"
    r"|(?:^|\s)(?:原唱(?:者)?|翻自|originally\s*by)\s*[:：]?\s*(\S[^\(\[【（]*?)\s*$", re.I)


def orig_singer(title):
    """(去掉原唱說明的歌名, 原唱) ；沒寫就是 (原本的歌名, None)。"""
    m = ORIG_SINGER.search(title or "")
    if not m:
        return title, None
    who = (m.group(1) or m.group(2) or "").strip(" -–—|")
    return re.sub(r"\s+", " ", (title[:m.start()] + " " + title[m.end():])).strip(" -–—|"), who or None


def inst_title(track):
    """是伴奏 / 器樂版就回傳原曲歌名 (去掉伴奏字樣)，不是就回傳 None。"""
    t = strip_inst(orig_singer(track.get("title") or "")[0])
    if t:
        return t
    artist, album = track.get("artist") or "", track.get("album") or ""
    if INST_ARTIST.search(artist) or (INST_ALBUM.search(album) and not re.search(r"翻唱|vocal|sung|歌ってみた", album, re.I)):
        return clean_title(orig_singer(track.get("title") or "")[0]) or None
    return None


def scale_lines(lines, k):
    """翻奏的速度跟原曲不同：整首的時間按長度比例拉長 / 縮短。"""
    out = []
    for l in lines:
        n = dict(l)
        if n.get("t") is not None:
            n["t"] = round(n["t"] * k, 2)
        if n.get("w"):
            n["w"] = [[w[0] * k, w[1] * k, w[2]] for w in n["w"]]
        out.append(n)
    return out


# 伴奏影片標題裡的說明 (只有確定是伴奏時才拿掉，一般歌詞影片也會寫「歌詞付き」)
KARA_NOTE = re.compile(r"歌詞付き(?:フル)?|歌詞あり|字幕付き|フル(?:ver\.?|バージョン)?|高音質|音源|ガイド(?:メロ(?:ディ)?)?|"
                       r"(?:練習|れんしゅう)用|full\s*ver(?:sion|\.)?|with\s*lyrics|lyrics", re.I)


def strip_inst(title):
    """「晴天 (伴奏)」「晴天 KTV伴奏版」「【カラオケ】マリーゴールド / あいみょん【ガイドなし】」→ 原本的歌名；不是伴奏版就回傳 None。"""
    if not INST_TAG.search(title or ""):
        return None
    # 【】裡全是伴奏說明的整段拿掉 (日本的伴奏影片把說明都放在【】裡)
    title = re.sub(r"【[^】]*】", lambda m: " " if INST_TAG.search(m.group(0)) or KARA_NOTE.search(m.group(0)) else m.group(0), title)
    t = INST_TAG.sub(" ", title)
    t = re.sub(r"[\(\[（「]\s*(?:" + KARA_NOTE.pattern + r")(?:[・/、\s]*(?:" + KARA_NOTE.pattern + r"))*\s*[\)\]）」]", " ", t, flags=re.I)
    t = re.sub(r"(?<!\S)(?:歌詞付き(?:フル)?|字幕付き)(?!\S)", " ", t)
    t = re.sub(r"\b(?:ktv|KTV)\b|純音樂|纯音乐", " ", t)
    # KTV 影片的說明：「KTV字幕+繁體Mandarin+拼音Pinyin」、「| #台中美食」這種分隔號後面的頻道宣傳、#標籤
    t = re.sub(r"(?:\s[|｜]\s|\s*[|｜]\s*#).*$", " ", t)
    t = re.sub(r"#\S+", " ", t)
    t = re.sub(r"(?i)ktv|字幕|繁體|繁体|簡體|简体|(?<![a-z])(?:mandarin|pinyin|cantonese)(?![a-z])|拼音|動態歌詞|动态歌词", " ", t)
    t = re.sub(r"(?:\s*\+\s*)+", " ", t)
    t = re.sub(r"[\(\[【（「]\s*[\)\]】）」]", " ", t)  # 拿掉後剩下的空括號
    return re.sub(r"\s+", " ", t).strip(" -–—|｜/*") or None


MUSIC_CHANNEL = re.compile(r"\s-\sTopic$|VEVO$|\bmusic\b|\brecords?\b|音樂|音乐|唱片", re.I)


SHORT_APPS = ("douyin", "tiktok", "kuaishou", "instagram", "xiaohongshu")


def is_music_app(app_id, src):
    """「只偵測音樂 App」開著時，只有這些會被讀：Spotify、YouTube Music 桌面版、已知的音樂播放器。"""
    a = (app_id or "").lower()
    return src in ("Spotify", "YouTube Music") or any(m in a for m in MUSIC_APPS)

MUSIC_APPS = ("applemusic", "apple music", "itunes", "zunemusic", "tidal", "deezer", "amazon music", "amazonmusic",
              "cloudmusic", "netease", "qqmusic", "kugou", "kuwo", "foobar", "musicbee", "aimp", "winamp",
              "kkbox", "soundcloud", "pandora", "audirvana", "dopamine", "plexamp", "cider")


def is_music_platform(src, title, artist, album):
    """瀏覽器分頁裡是不是音樂平台在播歌：YouTube Music、Spotify 網頁版、Apple Music 網頁版都會給「專輯」；
    YouTube 的「- Topic」、VEVO 這類音樂頻道也算。一般影片沒有專輯 → 不讀 (開台時不會露出其他分頁的標題)。"""
    if src != "瀏覽器":
        return False
    if (album or "").strip():
        return True
    return bool(MUSIC_CHANNEL.search(artist or "")) and not SHORT_TAG.search(title or "")


def media_kind(track) -> str:
    """music = 當成歌處理；video = 一般影片 (只在歌名、歌手都對得上時顯示歌詞，不讓 AI 聽)；short = 短影片 (完全不處理)。"""
    src, app = track.get("source"), (track.get("app") or "").lower()
    if src in ("Spotify", "YouTube Music"):
        return "music"
    if any(x in app for x in SHORT_APPS):
        return "short"
    if any(x in app for x in MUSIC_APPS):
        return "music"
    if src != "瀏覽器":
        return "video"  # 不認識的 App (影音平台、Discord…)：當一般影片
    title, artist = track.get("title") or "", track.get("artist") or ""
    dur = float(track.get("duration") or 0)
    if SHORT_TAG.search(title) or SHORT_TAG.search(artist) or 0 < dur < 60:
        return "short"
    if (track.get("album") or "").strip() and not VIDEO_SITE.search(title):
        return "music"  # 有專輯 = 音樂平台 (YouTube Music、Spotify 網頁版…)
    if (VIDEO_SITE.search(title) or VIDEO_SITE.search(artist)) and not SONG_WORD.search(title):
        return "video"  # 動畫、影集：不讓 AI 聽 (會聽寫到台詞)
    if MUSIC_HINT.search(title) or MUSIC_CHANNEL.search(artist):
        return "music"
    return "video"


def source_priority(src: str) -> int:
    return {"Spotify": 3, "YouTube Music": 3, "瀏覽器": 2}.get(src, 1)


# ───────────────────────── 標題清理 ─────────────────────────
NOISE = re.compile(
    r"[\(\[【（「]?\s*(official\s*(music\s*)?(video|audio|mv|lyric[s]?\s*video)|"
    r"lyric[s]?\s*video|lyrics?|mv|m/v|audio|hd|4k|動態歌詞|歌詞版|官方版?|完整版|"
    r"官方\s*mv|高音質|中字|lyric)\s*[\)\]】）」]?",
    re.I,
)


def clean_artist(artist: str) -> str:
    artist = re.sub(r"\s*-\s*Topic$", "", artist or "", flags=re.I)
    artist = re.sub(r"VEVO$", "", artist, flags=re.I)
    return artist.strip()


# YouTube 影片標題的雜訊：【動態歌詞】[가사/해석]、#hashtag、表情符號、引號裡的歌詞摘句
TAG_BLOCK = re.compile(r"[【\[][^】\]]*(?:[】\]]|$)")
QUOTE_BLOCK = re.compile(r"[「『“\"《]([^」』”\"》]*)(?:[」』”\"》]|$)")
# 「死痞痞我们打个结#抖音歌曲」：# 常常直接黏在歌名後面 (前面是英文字母或數字的不算，例如 C#)
HASHTAG = re.compile(r"(?<![A-Za-z0-9&])#[^\s#｜|【】\[\]]+")
# 「动态Lyric」「動態歌詞」「拼音歌詞」這種影片說明
LYRIC_VIDEO = re.compile(r"(?:动态|動態|滚动|滾動|拼音|中文|中日|中韓|中英)\s*(?:歌词|歌詞|lyrics?)\s*(?:版|video|字幕)?|(?:歌词|歌詞)\s*版", re.I)
# 上傳者是官方頻道 / 唱片公司，不是歌手 (「網易雲音樂官方頻道」「XX Records」)：不能拿來當歌手搜
CHANNEL_NAME = re.compile(r"官方頻道|官方频道|音樂頻道|音乐频道|官方帳號|官方账号|official\s*channel|music\s*channel|netease\s*cloud|"
                          r"網易雲音樂|网易云音乐|kkbox|records?\b|entertainment|唱片|娛樂|娱乐|歌詞頻道|歌词频道|lyrics?\s*(?:channel|hub|vault)|"
                          r"動態歌詞|动态歌词|好歌推薦|好歌推荐|music\s*(?:hub|lab|world|box)", re.I)
EMOJI = re.compile(r"[\U0001F000-\U0001FFFF☀-➿⬀-⯿️‍♪♫♬]")
FEAT = re.compile(r"\s*(?:[\*/]+\s*(?:with|feat\.?|ft\.?)\b.*|[\(（]\s*(?:feat\.?|ft\.?|with)\b[^\)）]*[\)）]"
                  r"|\s(?:feat\.?|ft\.?)\s.*)$", re.I)
PAREN = re.compile(r"\s*[\(（][^\)）]*[\)）]")


def _quote_repl(m):
    # 短的引號內容通常就是歌名 (周杰倫「晴天」)，長的或有空白、標點的是歌詞摘句
    inner = m.group(1).strip()
    if inner and len(inner) <= 12 and not re.search(r"[\s,，。！？!?、]", inner):
        return f" {inner} "
    return " "


# ───── 版本字樣：粵語版 / 國語版 / 合唱版 / Live / 伴奏…，同一首歌不同版本的歌詞不一樣 ─────
WANT_TITLE = contextvars.ContextVar("WANT_TITLE", default="")
_VERSION_RE = [
    ("cant", r"粵語|粤语|廣東話|广东话|cantonese"),
    ("mand", r"國語|国语|普通話|普通话|華語版|华语版|mandarin"),
    ("hok", r"閩南語|闽南语|台語|台语|hokkien|taigi"),
    ("jp", r"日語版|日语版|日文版|japanese\s*ver"),
    ("en", r"英文版|英語版|英语版|english\s*ver"),
    ("ko", r"韓語版|韩语版|韓文版|韩文版|korean\s*ver"),
    ("duet", r"合唱版|對唱版|对唱版|\bduet\b"),
    ("live", r"\blive\b|現場|现场|演唱會|演唱会"),
    ("inst", r"伴奏|instrumental|off\s*vocal|karaoke|カラオケ|純音樂|纯音乐"),
    ("remix", r"remix|\bdj\b|混音"),
    ("acoustic", r"acoustic|不插電|不插电"),
    ("speed", r"sped\s*up|加速版|slowed|降速|\b0\.\d+x\b"),
    ("gender", r"女版|男版"),
]
_VERSION_C = [(k, re.compile(p, re.I)) for k, p in _VERSION_RE]
LANG_TAGS = {"cant", "mand", "hok", "jp", "en", "ko"}


def version_tags(title):
    t = title or ""
    return {k for k, r in _VERSION_C if r.search(t)}


def version_penalty(want, got):
    """候選的版本跟要找的不一樣就往後排 (不直接排除：網站的歌名常常沒寫版本)。"""
    p = 0.0
    for k in got - want:
        p += 4.0 if k in LANG_TAGS else 2.0   # 多了「粵語版」= 幾乎一定是別的版本
    for k in want - got:
        p += 2.0 if k in LANG_TAGS else 1.0   # 要找粵語版，候選沒寫：可能是國語版
    return p


def clean_title(title: str) -> str:
    t = TAG_BLOCK.sub(" ", title or "")
    t = QUOTE_BLOCK.sub(_quote_repl, t)
    t = HASHTAG.sub(" ", t)
    t = EMOJI.sub(" ", t)
    t = NOISE.sub(" ", t)
    t = LYRIC_VIDEO.sub(" ", t)
    t = re.sub(r"\s+", " ", t).strip(" -–—|｜/*")
    if not t and title:  # 整個歌名都被當成雜訊清掉了 (例如 #thatPOWER)：只拿掉 # 號
        t = re.sub(r"\s+", " ", (title or "").replace("#", " ")).strip()
    return t


# ───── 羅馬拼音歌名 (Hana ni Bourei = 花に亡霊、Kaikai Kitan = 廻廻奇譚) ─────
_KANA_KANJI = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
_HANGUL_CH = re.compile(r"[\uac00-\ud7a3]")
_ASIAN = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7a3]")


def _rom_norm(s):
    """羅馬拼音比對用：小寫、只留英數、長音合併 (bourei = borei、kyou = kyo)。"""
    s = (s or "").lower()
    s = s.translate(str.maketrans("āīūēōâîûêô", "aiueoaiueo"))
    s = re.sub(r"[^a-z0-9]", "", s)
    for a, b in (("ou", "o"), ("oo", "o"), ("uu", "u"), ("aa", "a"), ("ii", "i"), ("ee", "e"), ("wo", "o")):
        s = s.replace(a, b)
    return s


_rom_cache = {}


def _romanize_title(t):
    """日文 / 韓文歌名 → 羅馬拼音 (比對用，可能有兩種唸法)。不是日韓文就回傳空的。"""
    t = PAREN.sub("", t or "").strip() or (t or "")
    if t in _rom_cache:
        return _rom_cache[t]
    r = ""
    try:
        if _HANGUL_CH.search(t):
            import ko_reading
            r = ko_reading.romanize(t)
        elif _KANA_KANJI.search(t):
            import jp_reading
            r = jp_reading.romaji(t)
    except Exception as e:
        print("[romanize-title]", repr(e), flush=True)
    # 助詞は / へ / を 單獨一個字時唸 wa / e / o
    alt = " ".join({"ha": "wa", "he": "e", "wo": "o"}.get(w, w) for w in r.split())
    _rom_cache[t] = r = {x for x in (_rom_norm(r), _rom_norm(alt)) if x}
    return r


def _rom_title_eq(query, cand):
    """播放器的羅馬拼音 / 英文歌名，跟候選的日韓文歌名唸起來一樣嗎？"""
    if _ASIAN.search(query or "") or not _ASIAN.search(cand or ""):
        return False
    q = _rom_norm(PAREN.sub("", query or "") or query)
    if len(q) < 3:
        return False
    for c in _romanize_title(cand):
        if q == c or (len(q) >= 6 and (q in c or c in q) and min(len(q), len(c)) >= 0.75 * max(len(q), len(c))):
            return True
    return False


# 歌詞是不是「日文 / 韓文的羅馬拼音」(不是原文)：大部分的字都是子音 + 母音的拼法
_ROM_WORD = re.compile(r"^(?:(?:[kgsztdnhbpmyrwfj]|ch|sh|ts|ky|gy|ny|hy|my|ry|by|py)?(?:[aiueo]|eo|eu|ae|oe|ui|wa|wo)n?|n|ng)+$")


def _is_romaji_title(t):
    """歌名整串都是日文羅馬拼音 (Hana ni Bourei、Kaikai Kitan)：唸法對不上的日文歌就一定不是這首。"""
    words = re.findall(r"[a-z]+", (PAREN.sub("", t or "") or t or "").lower())
    return len(words) >= 2 and all(_ROM_WORD.match(w) for w in words)


def _looks_romanized(lines):
    words = re.findall(r"[a-z]+", " ".join((l.get("text") or "") for l in lines).lower())
    if len(words) < 20:
        return False
    return sum(1 for w in words if _ROM_WORD.match(w)) / len(words) >= 0.72


def _split_artists(a: str):
    """「Pritam, Arijit Singh & Amitabh」→ 每一位歌手。"""
    a = FEAT.sub("", a or "")
    return [x.strip() for x in re.split(r"\s*(?:/|、|&|,|，|\bx\b|×|\band\b)\s*", a) if x.strip()]


_LATIN_NAME = re.compile(r"^[\sA-Za-z0-9.,'’&!?()\-À-ɏ]+$")


def _name_tokens(s):
    """名字拆成英數字片段 (忽略大小寫、重音：René = Rene、Beyoncé = Beyonce)。"""
    import unicodedata
    s = "".join(ch for ch in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(ch))
    return frozenset(re.findall(r"[a-z0-9]+", s.lower()))


def _primary_artist(a: str) -> str:
    a = FEAT.sub("", a or "")
    return re.split(r"\s*(?:/|、|&|,|，|\bx\b|×)\s*", a, maxsplit=1)[0].strip() or a.strip()


# 歌名常被包在括號 / 引號裡：周杰倫 Jay Chou【晴天 Sunny Day】Official MV、YOASOBI「アイドル」、NewJeans 'Ditto' Official MV
_BRACKETS = [r"「([^」]{1,40})」", r"『([^』]{1,40})』", r"《([^》]{1,40})》", r"“([^”]{1,40})”", r"【([^】]{1,40})】",  # 引號比【】更像歌名
             r"‘([^’]{1,40})’", r"(?:^|\s)'([^']{1,40})'(?=\s|$)", r'(?:^|\s)"([^"]{1,40})"(?=\s|$)']
_JUNK_INNER = re.compile(r"^\s*(?:中字|中文字幕|中日字幕|中韓字幕|中英字幕|繁中字幕|官方|官方版|mv|m/v|official.*|hd|4k|lyrics?.*|歌詞.*|动态歌词|動態歌詞|"
                         r"完整版|高音質|高音质|live|cover|翻唱|karaoke|ktv|中日歌詞|韓中字|가사|해석|純享版|纯享版|首播|新歌|單曲|单曲|"
                         r"(?:动态|動態|滚动|滾動|拼音)\s*(?:歌词|歌詞|lyrics?)?|抖音.*|热门.*|熱門.*|必听.*|必聽.*)\s*$", re.I)


def bracket_variants(raw, artist):
    """括號 / 引號裡短短的字 = 歌名，括號外面剩下的 (去掉 Official MV 之類) = 歌手。"""
    out = []
    for pat in _BRACKETS:
        for m in re.finditer(pat, raw or ""):
            inner = m.group(1).strip()
            if not inner or _JUNK_INNER.match(inner) or re.search(r"[,，。！？!?]", inner):
                continue
            outside = PAREN.sub(" ", clean_title(raw[:m.start()] + " " + raw[m.end():])).strip(" -–—|｜/*")
            names = [inner]
            cjk = re.sub(r"\s+[A-Za-z][A-Za-z\s'’.&!?-]*$", "", inner).strip()  # 「晴天 Sunny Day」→ 晴天
            if cjk and cjk != inner:
                names.append(cjk)
            # 【嗚米X咩栗】「愛你是我的秘密」：另一組括號裡的字是歌手
            others = [x.strip() for x in re.findall(r"【([^】]{1,30})】", raw) if x.strip() != inner and not _JUNK_INNER.match(x)]
            for nm in names:
                if outside:
                    out.append((nm, _primary_artist(outside)))
                for o in others[:1]:
                    out.append((nm, o))
                    parts = re.split(r"\s*(?:[xX×&/、,，]|\bfeat\.?)\s*", o)
                    if len(parts) > 1:
                        out.append((nm, parts[0]))
                out.append((nm, artist))
    return out


def title_variants(title: str, artist: str, music: bool = False):
    """產生幾組 (歌名, 歌手) 嘗試搜尋。
    music = 音樂 App / 音樂平台 (Spotify、YouTube Music)：歌名、歌手欄位是準的，整個歌名 + 原本的歌手最先試
    (歌名裡的「-」不是「歌手 - 歌名」，例如「Capper.罗言;TOYOKI.M.A.C-雪&暴雨 (TOKBINL MASHUP)」是一首 mashup 的歌名)。"""
    t, a = clean_title(title), clean_artist(artist)
    if CHANNEL_NAME.search(a):
        a = ""  # 上傳者是官方頻道 / 唱片公司：歌手要從標題裡拆
    head = bracket_variants(title, a)
    # 「分明在 IG 聽過? : Unstable - Tom Frane」→ 冒號前面是影片標語
    m = re.search(r"\s[:：]\s|:\s", t)
    if m and " - " in t[m.end():]:
        t = t[m.end():].strip()
    out = [(t, a)]
    if " - " in t:  # 「Flowers - Single Version」「Take On Me - 2015 Remaster」：前半段才是歌名
        out.append((t.split(" - ", 1)[0].strip(), a))
    pairs = []
    for sep in ("｜", "|"):  # 「歌手｜歌名」或「歌名｜頻道」
        if sep in t:
            left, right = [x.strip() for x in t.split(sep, 1)]
            pairs.append((left, right))
            out.append((left, a))
    body = pairs[0][0] if pairs else t
    if " - " in body:  # YouTube 常見「歌手 - 歌名」
        pairs.append(tuple(x.strip() for x in body.split(" - ", 1)))
    elif re.search(r"\S-\S", body) and not pairs:  # 「416RevoltK1D-只愛你在星期五」
        pairs.append(tuple(x.strip() for x in body.split("-", 1)))
    for left, right in pairs:
        right, left = FEAT.sub("", right), FEAT.sub("", left)
        bare = PAREN.sub("", right).strip()  # 括號裡常是「可轉伴奏」之類的說明，先用沒括號的搜
        out += [(bare, left), (right, left), (bare, _primary_artist(left)), (left, right)]
    if pairs:  # 拆得出「歌手 - 歌名」時，整串標題 + 頻道名稱放最後 (容易配到別人上傳的翻唱)
        out.append(out.pop(0))
    # 去括號內容：「day after day (日復一日)」→ 兩種都試
    for tt, aa in list(out):
        mm = re.match(r"^(.*?)\s*[\(（](.+?)[\)）]\s*$", tt)
        if mm:
            out += [(mm.group(1).strip(), aa), (mm.group(2).strip(), aa)]
    out = head + out  # 括號裡的歌名最可能是對的，先試
    mm = re.match(r"^([^A-Za-z\s]*[㐀-鿿][^A-Za-z]*?)\s*([A-Za-z][A-Za-z\s'’.&!?-]+)$", t)
    if mm and not head:
        out += [(mm.group(1).strip(), a), (mm.group(2).strip(), a)]
    mm = re.match(r"^([A-Za-z][A-Za-z\s'’.&!?-]+?)\s+([^A-Za-z\s][^A-Za-z]*[㐀-鿿가-힣぀-ヿ][^A-Za-z]*)$", t)
    if mm and not head:  # 「Sunny Day 晴天」：原文歌名在後面
        out += [(mm.group(2).strip(), a), (mm.group(1).strip(), a)]
    # 歌手中英並列「周杰倫 Jay Chou」：搜尋時多一串英文名反而找不到 → 中文、英文各試一次
    split = []
    for tt, aa in out:
        split.append((tt, aa))
        m = re.match(r"^\s*([^A-Za-z]*[^\sA-Za-z])\s+([A-Za-z][A-Za-z\s.'&-]+)\s*$", aa or "") \
            or re.match(r"^\s*([A-Za-z][A-Za-z\s.'&-]+?)\s+([^\sA-Za-z][^A-Za-z]*)\s*$", aa or "")
        if m:  # 每一組都拆，拆出來的排在原本那組後面
            split += [(tt, m.group(1).strip()), (tt, m.group(2).strip())]
    out = split
    # 好幾位歌手「Pritam, Arijit Singh, Amitabh Bhattacharya」：整串搜不到，每一位各試一次
    for tt, aa in list(out):
        parts = [p for p in _split_artists(aa) if p]
        if len(parts) > 1:
            out += [(tt, p) for p in parts[:3]]
    if music and a:
        out = [(t, a)] + [x for x in out if x != (t, a)]
    seen, res = set(), []
    for x in out:
        x = (x[0].strip(" -–—/*"), x[1].strip(" -–—/*"))
        if x[0] and x not in seen:
            seen.add(x)
            res.append(x)
    return res[:12]


def title_matches(query: str, cand: str) -> int:
    """候選歌名跟要找的歌名像不像：2 = 一樣，1 = 互相包含且長度差不多，0 = 不是同一首。"""
    q, c = _norm(query), _norm(cand)
    if not q or not c:
        return 0
    if q == c or _norm(PAREN.sub("", cand)) == q or _norm(PAREN.sub("", query)) == c:
        return 2
    c2 = _norm(PAREN.sub("", cand)) or c
    short, long_ = sorted((q, c2), key=len)
    if short in long_ and len(short) >= 0.5 * len(long_):
        return 1
    return 0


def artist_matches(query: str, cand: str) -> bool:
    q, c = _norm(query), _norm(cand)
    if not q or not c:
        return False
    if q == c or (min(len(q), len(c)) >= 2 and (q in c or c in q)):
        return True
    def parts(s):
        return {_norm(x) for x in re.split(r"\s*(?:/|、|&|,|，|\bx\b|×|\band\b|和)\s*", s or "", flags=re.I)} - {""}
    return bool(parts(query) & parts(cand))


# ───────────────────────── LRC 解析 ─────────────────────────
TS = re.compile(r"\[(\d+):(\d+(?:[.:]\d+)?)\]")


def parse_lrc(text: str):
    lines = []
    for raw in (text or "").splitlines():
        stamps = TS.findall(raw)
        body = TS.sub("", raw).strip()
        for mm, ss in stamps:
            lines.append({"t": int(mm) * 60 + float(ss.replace(":", ".")), "text": body})
    lines.sort(key=lambda l: l["t"])
    # 移除網易雲的「作詞/作曲」中繼資料行 (保留在第一句之前的，看起來比較乾淨就留)
    return lines


def merge_translation(lines, tlines):
    if not tlines:
        return lines
    tmap = {round(l["t"], 1): l["text"] for l in tlines if l["text"]}
    for l in lines:
        tr = tmap.get(round(l["t"], 1))
        if tr and tr != l["text"]:
            l["tr"] = tr
    return lines


# ───────────────────────── 歌詞來源 ─────────────────────────
CREDIT = re.compile(r"^(原唱|作词|作詞|作曲|编曲|編曲|制作人|製作人|监制|監製|混音|母带|母帶|和声|和聲|合声|合聲|伴唱|录音|錄音|吉他|贝斯|貝斯|鼓|"
                    r"出品|发行|發行|统筹|統籌|企划|企劃|策划|策劃|营销|營銷|宣传|宣傳|监修|監修|弦乐|弦樂|配唱|"
                    r"词|詞|曲|OP|SP|Lyricist|Lyrics|Composer|Arranger|Producer|Mixing|Mastering|Recording)"
                    r"[^:：]{0,24}[:：]", re.I)  # 允許「監製Executive Producer：」這種中英混合
SOURCES = {"lrclib": "LRCLIB", "netease": "網易雲音樂", "kugou": "酷狗音樂", "qq": "QQ音樂",
           "lyricsplus": "Apple Music (LyricsPlus)", "custom": "自訂"}
LYRICSPLUS_HOSTS = ["https://lyricsplus.prjktla.my.id", "https://lyricsplus.binimum.org"]
QQ_HEADERS = {"Referer": "https://y.qq.com/"}
NETEASE_HEADERS = {"Referer": "https://music.163.com/"}


def _fold(s: str) -> str:
    """比對用：去掉重音、全形轉半形 (Beyoncé = Beyonce、Lạc Trôi = Lac Troi、Ｌｅｍｏｎ = Lemon)。
    日文的濁音、韓文字也會被拆開再合回去，兩邊一起處理所以不影響比對。"""
    import unicodedata
    s = unicodedata.normalize("NFKD", s or "").replace("đ", "d").replace("Đ", "D")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.translate(_SMALL_KANA)  # うっせぇわ = うっせえわ
    return unicodedata.normalize("NFC", s)


_SMALL_KANA = str.maketrans("ぁぃぅぇぉゃゅょゎァィゥェォャュョヮ", "あいうえおやゆよわアイウエオヤユヨワ")


def _norm(s: str) -> str:
    return re.sub(r"[\s\W_]+", "", _fold(to_trad(s or "")).lower())


# 「短標籤 : 名字」的形狀 (編程 : xxx、Guitar : xxx…)，關鍵字清單永遠列不完，所以用形狀判斷
CREDIT_SHAPE = re.compile(r"^[^:：\s][^:：]{0,15}\s*[:：]\s*\S")


def has_real_lyrics(lines) -> bool:
    """扣掉製作資訊後至少要有 3 句，才算真的有歌詞。"""
    real = [l for l in clean_lines(lines) if l["text"].strip()]
    return len(real) >= 3


def _lyrics_end(lines):
    """最後一句歌詞開始的時間 (秒)；沒有時間就是 None。"""
    ts = [l["t"] for l in clean_lines(lines) if l.get("t") is not None and (l.get("text") or "").strip()]
    return max(ts) if ts else None


def _incomplete(lines, duration):
    """歌詞是不是只有前半首：最後一句離歌曲結束還很久 (超過 1 分鐘，而且不到全曲 7 成)。
    尾奏很長的歌最多是多找一次，找不到更完整的就照舊。"""
    end = _lyrics_end(lines)
    return end is not None and duration > 120 and duration - end > 60 and end < duration * 0.7


# ───── 不同來源互相對照 (同一首歌，各來源的歌詞可能漏句、時間偏掉) ─────
def _sung(lines):
    """真正要唱的句子 (扣掉製作資訊、空行)，照時間排好。"""
    return sorted([l for l in clean_lines(lines) if l.get("t") is not None and (l.get("text") or "").strip()],
                  key=lambda l: l["t"])


def _bigrams(lines):
    t = re.sub(r"[\W_]+", "", to_trad(" ".join(l["text"] for l in lines)).lower())
    return {t[i:i + 2] for i in range(len(t) - 1)}


def _same_song(a, b):
    """兩份歌詞是不是同一首 (字詞有大半一樣)。"""
    A, B = _bigrams(a), _bigrams(b)
    return bool(A and B) and len(A & B) / min(len(A), len(B)) >= 0.6


def _align(a, b):
    """兩份歌詞照順序對上「同一句」，回傳每一對的時間差 (b - a)。重複的副歌照出現順序一對一。"""
    nb = [_norm(l["text"]) for l in b]
    diffs, j = [], 0
    for l in a:
        k = _norm(l["text"])
        for m in range(j, min(len(b), j + 8)):  # 只往後找幾句：漏句的地方跳過去
            if nb[m] == k:
                diffs.append(b[m]["t"] - l["t"])
                j = m + 1
                break
    return diffs


def _chars(lines):
    """每一句的字 (拿掉標點、空白，簡轉繁、小寫)。各網站一句切得長短不同，但整首的字是一樣的。"""
    return [re.sub(r"[\W_]+", "", to_trad(l["text"]).lower()) for l in lines]


def _text_len(lines):
    return sum(len(c) for c in _chars(lines))


def _time_at(lines, fracs):
    """唱到整首字數的某個比例 (0～1) 時是幾秒：一句裡的字照時間平均分到下一句開始 (最多 8 秒)。
    這樣不管網站把兩句合成一句還是拆成兩句，同一個字算出來的時間都差不多。"""
    cs = _chars(lines)
    total = sum(len(c) for c in cs)
    if not total:
        return []
    out, acc, i = [], 0, 0
    for f in fracs:
        k = f * total
        while i < len(cs) - 1 and acc + len(cs[i]) <= k:
            acc += len(cs[i])
            i += 1
        start = lines[i]["t"]
        nxt = lines[i + 1]["t"] if i + 1 < len(lines) else start + 4
        span = min(8.0, max(0.5, nxt - start))
        out.append(start + span * ((k - acc) / max(1, len(cs[i]))))
    return out


_FRACS = [i / 20 for i in range(1, 20)]


def _agree(a, b):
    """兩份 (已經是同一首的) 歌詞是不是「一樣的版本」。回傳 (字一樣多, 時間一致)。
    字數差不到 6%：內容一樣 (只是一句切法不同)；少很多就是漏句。
    時間：整首切成 19 個點，比「唱到第幾個字」的時間，中位數差 1.2 秒以內就算一致。"""
    la, lb = _text_len(a), _text_len(b)
    text_ok = abs(la - lb) <= max(6, 0.06 * max(la, lb))
    if not text_ok:  # 有一份漏句：只比兩份都有的開頭那段的時間 (第一句)
        d = [abs(a[0]["t"] - b[0]["t"])]
    else:
        d = sorted(abs(x - y) for x, y in zip(_time_at(a, _FRACS), _time_at(b, _FRACS)))
    return text_ok, (d[len(d) // 2] <= 1.2) if d else None


def _holes(lines, duration):
    """歌詞中間「沒有字」的時間加起來 (每段超過 12 秒才算)；用來比較哪一份漏句比較多。"""
    ts = [l["t"] for l in lines]
    if not ts:
        return duration or 0
    return sum(max(0, b - a - 12) for a, b in zip(ts, ts[1:]))


_ODD_CHARS = re.compile("[﻿⺀-⿟]")


def _fix_chars(t):
    import unicodedata
    return re.sub("[⺀-⿟]", lambda m: unicodedata.normalize("NFKC", m.group(0)), t.replace("﻿", "")).strip()


def clean_lines(lines, title="", artist="", *more):
    """去掉「作詞：xxx」這類製作資訊，以及開頭的「歌名 - 歌手」標題行。
    more：其他可能的 (歌名, 歌手)，例如手動選的那首歌。"""
    pairs = [(_norm(t), _norm(a)) for t, a in [(title, artist), *zip(more[::2], more[1::2])]]
    lines = [{**l, "text": _fix_chars(l.get("text") or "")} if _ODD_CHARS.search(l.get("text") or "") else l
             for l in lines]  # 看不見的 BOM、長得一樣的康熙部首字 (⼀⼼⾬)
    out = []
    started = False
    for i, l in enumerate(lines):
        txt = l["text"]
        if CREDIT.match(txt) or "未經" in txt or "未经" in txt:
            continue
        if not started and CREDIT_SHAPE.match(txt):  # 開頭的「xx : 名字」都是製作資訊
            continue
        if txt.strip():
            started = True
        if i < 4 and txt:
            n = _norm(txt)
            if any(t and t in n and (not a or a in n) for t, a in pairs):
                continue
            if " - " in txt and l.get("t") is not None and l["t"] < 3:  # 「歌名 - 歌手」標題行
                continue
        out.append(l)
    return mark_gaps(out)


# 間奏行：只有符號 (♪ … ～ —)，或寫著 Instrumental / 間奏 / Solo 的 → 變成空白行，各畫面統一顯示「♪ 間奏」
_GAP_SYMBOLS = re.compile(r"^[\s♪♫♬♩🎵🎶~～…\.\-—–_*·•・。、,，!！?？()（）\[\]【】「」<>《》/|]*$")
_GAP_WORDS = re.compile(r"^\s*[\(\[（【]?\s*(?:instrumental|music|interlude|solo|outro|intro|break|間奏|间奏|前奏|尾奏|"
                        r"純音樂|纯音乐|伴奏|音樂|音乐|演奏)\s*[\)\]）】]?\s*$", re.I)
_CJK = re.compile(r"[぀-ヿ㐀-鿿豈-﫿가-힯]")


def _sing_len(text):
    """這句大概要唱幾秒：中日韓文一個字算一個，英文一個單字算一個。"""
    return len(_CJK.findall(text)) * 0.42 + len(re.findall(r"[A-Za-z0-9'’]+", text)) * 0.42 + 2


def mark_gaps(lines):
    """符號行變空白行；兩句之間空很久 (唱完後還有 8 秒以上) 就補一個空白行，畫面顯示「♪ 間奏」而不是一直停在上一句。"""
    out = []
    for i, l in enumerate(lines):
        txt = l.get("text") or ""
        if txt and (_GAP_SYMBOLS.match(txt) or _GAP_WORDS.match(txt)):
            l = {**l, "text": ""}
        out.append(l)
        nxt = next((x for x in lines[i + 1:] if x.get("t") is not None), None)
        if l.get("t") is None or not nxt or not (l.get("text") or "").strip():
            continue
        end = l["t"] + _sing_len(l["text"])
        if nxt["t"] - end >= 8:
            out.append({"t": round(end + 0.8, 2), "text": ""})
    return out


def _alias_tokens(s):
    """歌名裡比較有辨識度的片段：連續數字 (2 位以上)、英文單字 (3 個字母以上)。
    韓文 / 日文歌在 Spotify 常常用英文歌名 (例如「I 234U!」= 「1234랑해!」)，靠這些片段對得上。"""
    s = (s or "").lower()
    return set(re.findall(r"\d{2,}", s)) | set(re.findall(r"[a-z]{3,}", s))


def _sound_skeleton_en(t):
    """英文歌名 → 日文外來語聽起來的子音骨架 (Eclair Boy → krb，跟 エクレアボーイ ekureaboi → krb 一樣)。"""
    out = []
    for w in re.findall(r"[a-z]+", (t or "").lower()):
        for a, b in (("tion", "son"), ("ture", "ta"), ("chr", "kr"), ("ck", "k"), ("ph", "f"), ("th", "s"), ("sh", "s"), ("ch", "t"),
                     ("qu", "k"), ("q", "k"), ("x", "ks")):  # Station → ステーション、Picture → ピクチャー、Christmas → クリスマス
            w = w.replace(a, b)
        w = re.sub(r"c(?=[eiy])", "s", w).replace("c", "k")
        w = re.sub(r"g(?=[eiy])", "z", w)
        w = re.sub(r"(?<=[aeiouy])r(?=[^aeiouy]|$)", "", w)  # 「-er」「ar-」的 r 外來語不唸 (Eclair → エクレア、Sparkle → スパークル)
        out.append(w.translate(str.maketrans("lvjf", "rbzh")))
    return _skeleton("".join(out))


def _sound_skeleton_ja(rom):
    """羅馬拼音 → 子音骨架。"""
    r = (rom or "").lower()
    for a, b in (("tsu", "t"), ("sh", "s"), ("ch", "t"), ("j", "z"), ("f", "h"), ("v", "b")):
        r = r.replace(a, b)
    return _skeleton(r)


def _skeleton(s):
    s = re.sub(r"[^a-z]|[aeiouyw]", "", s)
    return re.sub(r"(.)\1+", r"\1", s)


def _sounds_like(query, cand):
    """播放器的英文歌名，跟候選的片假名歌名唸起來一樣嗎？(Eclair Boy = エクレアボーイ、Fortune Cookie = フォーチュンクッキー)"""
    if _ASIAN.search(query or "") or not _ASIAN.search(cand or ""):
        return False
    q = _sound_skeleton_en(PAREN.sub("", query or "") or query)
    return len(q) >= 3 and any(_sound_skeleton_ja(r) == q for r in _romanize_title(cand))


def _alias_evidence(title, cand_title, lines):
    """歌名靠「同歌手、同長度」配到另一個歌名時，要有證據真的是同一首：
    兩個歌名有一半以上的字一樣，或播放器上的歌名 (的一段) 就出現在歌詞裡 (影片常用歌詞的一句當標題)。
    都沒有就是別首歌剛好一樣長 (〈找到了吗 属于你的那颗星〉配到同歌手的〈你知道我最害怕一个人天黑〉)。"""
    q = set(_ASIAN.findall(to_trad(clean_title(title))))
    c = set(_ASIAN.findall(to_trad(cand_title or "")))
    if q and len(q & c) * 2 >= len(q):
        return True
    # 英文 / 羅馬拼音歌名：有一個像樣的字一樣 (musubi ≠ LIVE IT UP!)、或唸起來就是同一首 (Hana ni Bourei = 花に亡霊)
    qw = {_norm(x) for x in re.findall(r"[A-Za-z0-9']+", clean_title(title)) if len(x) >= 3}
    cw = {_norm(x) for x in re.findall(r"[A-Za-z0-9']+", PAREN.sub("", cand_title or "") or cand_title or "") if len(x) >= 3}
    qw -= {"the", "and", "you", "feat", "ver", "version", "remix", "live", "official", "music", "video"}
    if qw & cw:
        return True
    if _rom_title_eq(title, cand_title) or _sounds_like(clean_title(title), cand_title):
        return True
    text = _norm(" ".join(l.get("text") or "" for l in lines))
    for seg in re.split(r"[\s\W_]+", clean_title(title)):
        s = _norm(seg)
        if len(s) >= 3 and s in text:
            return True
    return False


def _pick_alias(title, duration, hits, album=None):
    """同歌手、長度差不多的歌不只一首時，試著分出是哪一首：
    0. 只有一首在播放器顯示的那張專輯裡 (CROSS THE LINE. → 선 넘네.)
    0.5 只有一首唸起來一樣 (羅馬拼音 Hana ni Bourei = 花に亡霊、外來語 Eclair Boy = エクレアボーイ)
    1. 好幾個來源都是同一個歌名，其他只零星出現 (原曲 vs 中文版、英文版、翻唱)：取多數
    2. 只有一首跟播放器的歌名有共同的數字 / 英文片段 (互相包含也算)
    3. 或是長度明顯最接近 (差不到 1 秒，其他都差 1.5 秒以上)"""
    if album:
        al = _fnorm(PAREN.sub("", album) or album)
        same = [k for k, cs in hits.items() if al and any(_fnorm(PAREN.sub("", c.get("album") or "") or "") == al for c in cs)]
        if len(same) == 1:
            return same[0]
    rom = [k for k, cs in hits.items() if _rom_title_eq(title, cs[0].get("title"))]
    if len(rom) == 1:  # Hana ni Bourei = 花に亡霊
        return rom[0]
    snd = [k for k, cs in hits.items() if _sounds_like(title, cs[0].get("title"))]
    if len(snd) == 1:  # Eclair Boy = エクレアボーイ (外來語)
        return snd[0]
    counts = sorted(((len(cs), k) for k, cs in hits.items()), reverse=True)
    if len(counts) > 1 and counts[0][0] >= 3 and counts[0][0] >= 2 * counts[1][0]:
        return counts[0][1]
    q = _alias_tokens(title)

    def shares(t):
        tt = _alias_tokens(t)
        return any(a == b or (len(a) >= 2 and (a in b or b in a)) for a in q for b in tt)
    if q:
        sharing = [k for k, cs in hits.items() if shares(cs[0].get("title"))]
        if len(sharing) == 1:
            return sharing[0]
    diffs = sorted((min(abs((c.get("duration") or 0) - duration) for c in cs), k) for k, cs in hits.items())
    if diffs and diffs[0][0] <= 1.0 and all(d >= 1.5 for d, _ in diffs[1:]):
        return diffs[0][1]
    return None


_NATIVE_TITLE = re.compile(r"[぀-ヿ一-鿿가-힯]")  # 歌名有假名、漢字、韓文


class Lyrics:
    def __init__(self, override_path):
        self.cache: dict[str, dict] = {}
        self.lp_cache: dict = {}
        self.lp_down: dict = {}
        self.http: aiohttp.ClientSession | None = None
        self.store = None   # nextup.LyricStore：找過的歌詞存在這台電腦 (程式啟動時才接上，測試不用)
        self.override_path = override_path
        try:
            self.overrides = json.loads(Path(override_path).read_text(encoding="utf-8"))
        except Exception:
            self.overrides = {}

    @staticmethod
    def key(title, artist):
        return f"{title}\u0000{artist}"

    async def session(self):
        if self.http is None:
            self.http = aiohttp.ClientSession(
                headers={"User-Agent": UA}, timeout=aiohttp.ClientTimeout(total=8)
            )
        return self.http

    # ───── 手動指定 (記住每首歌的選擇) ─────
    def set_override(self, title, artist, result):
        k = self.key(title, artist)
        self.overrides[k] = result
        self.cache[k] = result
        self._save_overrides()

    def clear_override(self, title, artist):
        k = self.key(title, artist)
        self.overrides.pop(k, None)
        self.forget(k)
        self._save_overrides()

    def forget(self, k):
        """使用者要重新找：記住的、存檔的都不要。"""
        self.cache.pop(k, None)
        if self.store is not None:
            self.store.drop(k)

    def _save_overrides(self):
        try:
            Path(self.override_path).write_text(json.dumps(self.overrides, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            print("[overrides]", e)

    # ───── 自動尋找 ─────
    async def _other_length(self, title, artist, duration):
        """歌名、歌手都一模一樣，只是版本長度不同 (例如 Spotify 2:52、網易雲 3:27)：
        拿它的歌詞文字，不用它的時間 (版本不同時間一定對不上)，交給 AI 聽這個版本對時。"""
        for t, a in title_variants(title, artist)[:3]:
            if not a:
                continue
            try:
                cands = self.rank(await self.search(t, a), t, a, None)
            except Exception as e:
                print("[other-length]", repr(e), flush=True)
                return None
            cands = [c for c in cands if title_matches(t, c.get("title")) == 2 and artist_matches(a, c.get("artist"))]
            for c in cands[:3]:
                r = await self.fetch(c)
                if not (r and r["lines"]):
                    continue
                cd = c.get("duration") or 0
                if r["synced"] and cd and abs(cd - duration) <= 10:
                    return r  # 其實長度差不多 (前面沒找到只是剛好被別的條件擋掉)
                print(f"[other-length] {t} / {a}: 版本長度不同 ({cd:.0f}s vs {duration:.0f}s)，用歌詞文字讓 AI 對時", flush=True)
                return {**r, "synced": False, "other_length": True,
                        "lines": [{"t": None, "text": l["text"]} for l in r["lines"] if (l.get("text") or "").strip()]}
        return None

    async def _artist_length(self, title, artist, duration, album=None):
        """最後的備案：影片標題用的是歌裡的一句話或別名 (不是正式歌名)，照歌名配不到。
        改用「歌手一模一樣 + 長度差不到 2 秒」，而且這位歌手只有剛好一首符合，才採用。"""
        names = []
        for t, a in title_variants(title, artist):
            if a and not CHANNEL_NAME.search(a) and a not in names:
                names.append(a)
        # 原文名字排前面：英文名字常常只搜得到英文版 / 翻唱 (Dry Flower 用 Yuuri 搜到的是英文版，用 優里 才是原曲)
        names = [n for n in await self.native_artists(artist) if n not in names] + names[:2]
        q_asian = set(_ASIAN.findall(clean_title(title)))
        rom_q = _is_romaji_title(clean_title(title))
        for a in names[:4]:
            try:
                cands = await self.search("", a, limit=30)  # 只靠歌手找：多拿一些 (這位歌手的歌可能很多)
            except Exception as e:
                print("[artist-length]", repr(e), flush=True)
                return None
            hits = {}
            want_lang = version_tags(title) & LANG_TAGS
            for c in cands:
                if q_asian and not (q_asian & set(_ASIAN.findall(c.get("title") or ""))):
                    continue  # 「晴天」不可能是「等你下課」
                if (version_tags(c.get("title")) & LANG_TAGS) != want_lang:
                    continue  # 粵語版不能配到國語版 (長度常常一樣)
                if rom_q and _ASIAN.search(c.get("title") or "") and not _rom_title_eq(title, c.get("title")):
                    continue  # 「Hana ni Bourei」不可能是「盗作」(網路不穩、原文那首沒搜到時也不能亂猜)
                if artist_matches(a, c.get("artist")) and c.get("duration") and abs(c["duration"] - duration) <= 2:
                    hits.setdefault(_fnorm(PAREN.sub("", c.get("title") or "") or c.get("title") or ""), []).append(c)
            if len(hits) > 1:
                pick = _pick_alias(title, duration, hits, album)
                if pick is None:
                    continue  # 不只一首長度一樣、又分不出來：不猜
                hits = {pick: hits[pick]}
            if len(hits) != 1:
                continue  # 沒有符合的
            for c in next(iter(hits.values()))[:3]:
                r = await self.fetch(c)
                if r and r["synced"] and r["lines"]:
                    if not _alias_evidence(title, c.get("title"), r["lines"]):
                        print(f"[artist-length] {title} ≠ {c.get('title')}：歌名對不上、歌詞裡也沒有，不猜", flush=True)
                        return None
                    print(f"[artist-length] {title} → {c.get('title')} / {c.get('artist')} (同歌手、同長度)", flush=True)
                    return {**r, "guessed": True, "guessed_title": c.get("title")}
        return None

    async def human_translation(self, title, artist, duration, lines):
        """現在的歌詞 (例如 LRCLIB 的) 沒有翻譯：去網易雲 / QQ 找同一首歌的網友翻譯，
        照「原句一樣」對過來 (不同來源的時間會差一點，用原句比較準)。回傳 ({原句: 翻譯}, 來源名稱)。"""
        want = {_norm(l.get("text")) for l in lines if (l.get("text") or "").strip()}
        want.discard("")
        if len(want) < 3:
            return None, None
        tried = set()
        variants = title_variants(title, artist, music=True)[:2]
        for n in (await self.native_artists(artist))[:1]:
            variants.append((clean_title(title), n))
        for t, a in variants:
            try:
                cands = self.rank(await self.search(t, a, duration=duration), t, a, duration)
            except Exception as e:
                print("[human-tr]", repr(e), flush=True)
                return None, None
            for c in [c for c in cands if c["source"] in ("netease", "qq")][:3]:
                if (c["source"], c["id"]) in tried:
                    continue
                tried.add((c["source"], c["id"]))
                r = await self.fetch(c)
                if not r:
                    continue
                m = {_norm(l["text"]): to_trad(l["tr"]) for l in r["lines"] if l.get("tr") and l.get("text")}
                if len(m) >= 3 and len(want & set(m)) / len(want) >= 0.4:
                    return m, SOURCES[c["source"]]
        return None, None

    async def native_artists(self, artist):
        """播放器給的是英文 / 羅馬拼音的歌手名 (Li Ronghao、Kay Tse、Yuuri)，歌詞網站卻用原文 (李荣浩、謝安琪、優里)：
        用網易雲的歌手搜尋找原文名字 (它有別名 / 英文名)。回傳最多兩個原文名字。"""
        names = []
        for a in _split_artists(artist)[:3]:
            if not a or not _LATIN_NAME.match(a) or CHANNEL_NAME.search(a):
                continue
            key = ("native", a.lower())
            if key not in self.lp_cache:
                found = []
                try:
                    http = await self.session()
                    async with http.get("https://music.163.com/api/search/get", headers=NETEASE_HEADERS,
                                        params={"s": a, "type": 100, "limit": 6},
                                        timeout=aiohttp.ClientTimeout(total=3)) as r:
                        d = json.loads(await r.text())
                    arts = (d.get("result") or {}).get("artists") or []
                    want = _name_tokens(a)
                    for ar in arts:
                        n = ar.get("name") or ""
                        if _LATIN_NAME.match(n):
                            continue  # 本來就是英文名字的歌手，用原本的名字搜就好
                        aliases = [n] + list(ar.get("alias") or []) + [ar.get("trans") or ""]
                        if any(_name_tokens(x) == want for x in aliases if x):  # 別名跟播放器的名字一樣 (順序不拘)
                            found.append(n)
                    # 第一個結果是原文名字、又沒有別名：多半就是本人 (Yuuri → 優里；別名剛好也叫 Yuuri 的是別人)
                    if arts and not _LATIN_NAME.match(arts[0].get("name") or "")                             and not (arts[0].get("alias") or arts[0].get("trans")) and arts[0]["name"] not in found:
                        found.insert(0, arts[0]["name"])
                except Exception as e:
                    print("[native-artist]", a, repr(e), flush=True)
                self.lp_cache[key] = found[:2]
            for n in self.lp_cache[key]:
                if n not in names:
                    names.append(n)
        return names[:2]

    async def _native_version(self, title, artist, duration):
        """同一首歌、不是羅馬拼音寫的同步歌詞 (各來源的候選一個一個看)。"""
        t = clean_title(title)
        try:
            cands = self.rank(await self.search(t, clean_artist(artist), limit=10, duration=duration), t, clean_artist(artist), duration)
        except Exception:
            return None
        for c in cands[:8]:
            r = await self.fetch(c)
            if r and r["synced"] and r["lines"] and not _looks_romanized(r["lines"]):
                return r
        return None

    async def _with_native(self, title, artist, duration):
        """用原文歌手名再找一次 (歌名不變)。"""
        for n in await self.native_artists(artist):
            for t in dict.fromkeys([clean_title(title), PAREN.sub("", clean_title(title)).strip()]):
                if not t:
                    continue
                cands = self.rank(await self.search(t, n, duration=duration), t, n, duration, need_artist=True)
                for c in cands[:4]:
                    r = await self.fetch(c)
                    if r and r["synced"] and r["lines"]:
                        print(f"[native-artist] {title} / {artist} → 用「{n}」找到", flush=True)
                        return r
        return None

    async def _romaji_title(self, title, artist, duration):
        """播放器給的歌名是羅馬拼音 (Kaikai Kitan、Hana ni Bourei)：用原文歌手名把他的歌都拿來，
        找唸起來跟播放器歌名一樣的那首 (原文的日文 / 韓文歌詞，不是羅馬拼音版)。"""
        t = clean_title(title)
        if _ASIAN.search(t) or not artist:
            return None
        bare = PAREN.sub("", t.split(" - ", 1)[0]).strip() or t
        # 原文名字 (ヨルシカ) 先試；本來就用英文名字的歌手 (Eve、Vaundy、LiSA) 用原本的名字
        names = [n for n in await self.native_artists(artist) if _ASIAN.search(n)] + _split_artists(artist)[:2]
        for n in names[:4]:
            try:
                cands = await self.search("", n, limit=30)
            except Exception as e:
                print("[romaji-title]", repr(e), flush=True)
                return None
            hits = [c for c in cands if _rom_title_eq(bare, c.get("title")) and artist_matches(n, c.get("artist"))
                    and (not duration or not c.get("duration") or abs(c["duration"] - duration) <= 10)]
            hits.sort(key=lambda c: abs((c.get("duration") or 0) - duration) if duration else 0)
            for c in hits[:4]:
                r = await self.fetch(c)
                if r and r["synced"] and r["lines"]:
                    print(f"[romaji-title] {title} → {c.get('title')} / {c.get('artist')}", flush=True)
                    return r
        return None

    async def _native_from_romanized(self, rom_lines, title, artist, duration):
        """找到的歌詞是羅馬拼音寫的：在這位歌手的日 / 韓文歌裡，找「歌詞轉成羅馬拼音後」跟它一樣的那首，
        改用原文歌詞 (漢字讀法不只一種，比歌名可靠)。長度最接近的先試 (TV 版、完整版都可能)。"""
        def grams(text):
            t = _rom_norm(text)
            return {t[i:i + 3] for i in range(len(t) - 2)}
        ref = grams(" ".join((l.get("text") or "") for l in rom_lines[:12]))
        if len(ref) < 30:
            return None
        names = [n for n in await self.native_artists(artist) if _ASIAN.search(n)] + _split_artists(artist)[:2]
        tried = 0
        for n in names[:3]:
            try:
                cands = await self.search("", n, limit=30)
            except Exception:
                return None
            cands = [c for c in cands if _ASIAN.search(c.get("title") or "") and artist_matches(n, c.get("artist"))]
            cands.sort(key=lambda c: abs((c.get("duration") or 0) - duration) if duration else 0)
            for c in cands[:8]:
                if tried >= 10:
                    return None
                tried += 1
                r = await self.fetch(c)
                if not (r and r["synced"] and r["lines"]):
                    continue
                texts = [l.get("text") or "" for l in r["lines"] if (l.get("text") or "").strip()][:12]
                try:
                    import jp_reading, ko_reading
                    rom = " ".join(ko_reading.romanize(x) if _HANGUL_CH.search(x) else jp_reading.romaji(x) for x in texts)
                except Exception:
                    return None
                g = grams(rom)
                if g and len(ref & g) / min(len(ref), len(g)) >= 0.5:
                    print(f"[native-lyrics] {title} → {c.get('title')} / {c.get('artist')} (歌詞唸起來一樣)", flush=True)
                    return r
        return None

    async def find(self, title, artist, album, duration, need_artist=False, early=None):
        """early：找到同步歌詞、要開始各來源對照之前先叫一次 (先顯示，對照完有更好的再換)。"""
        tok = WANT_TITLE.set(title)  # 這次要找的完整歌名 (含「粵語版」這類版本字樣)：排序候選時用
        try:
            return await self._find(title, artist, album, duration, need_artist, early)
        finally:
            WANT_TITLE.reset(tok)

    async def _find(self, title, artist, album, duration, need_artist=False, early=None):
        k = self.key(title, artist)
        if k in self.overrides:
            return {**self.overrides[k], "override": True}
        if k in self.cache:
            r = self.cache[k]
            return r if r.get("synced") else await self._heard(k, title, artist, duration) or r
        if self.store is not None:
            r = self.store.get(k, duration)
            if r:
                self.cache[k] = r
                return r
        result = await self._lrclib_exact(clean_title(title), clean_artist(artist), album, duration)
        weak = False  # 找到的是別的歌手的同名歌 (只靠長度接近才收)：可能是翻唱，原文的找得到就換掉
        if not (result and result["synced"]):
            for t, a in title_variants(title, artist, music=not need_artist):
                cands = self.rank(await self.search(t, a, duration=duration), t, a, duration,
                                  need_artist=need_artist or (bool(a) and a != clean_artist(artist)))
                for c in cands[:4]:
                    r = await self.fetch(c)
                    if r and (r["synced"] or not result):
                        result = r
                        weak = bool(artist) and not artist_matches(artist, c.get("artist"))
                        if r["synced"]:
                            break
                if result and result["synced"]:
                    break
        # 播放器的歌名是羅馬拼音：找原文歌名的版本 (沒找到、找到的是羅馬拼音寫的歌詞、或是別人的翻唱時)
        if artist and _LATIN_NAME.match(clean_title(title) or "x") and \
                (not (result and result["synced"]) or weak or _looks_romanized(result["lines"])):
            r = await self._romaji_title(title, artist, duration)
            if r is None and result and result["synced"] and _looks_romanized(result["lines"]):
                r = await self._native_from_romanized(result["lines"], title, artist, duration)
            if r:
                result, weak = r, False
        # 歌名是原文 (日文 / 中文 / 韓文)，找到的歌詞卻是羅馬拼音寫的 (LRCLIB 常有)：換成原文的版本
        if result and result.get("synced") and _NATIVE_TITLE.search(clean_title(title) or "") and _looks_romanized(result["lines"]):
            r = await self._native_version(title, artist, duration)
            if r:
                print(f"[native-lyrics] {title}: 找到的是羅馬拼音，改用原文的版本", flush=True)
                result = r
        if (not (result and result["synced"]) or weak) and artist:  # 英文歌手名對不上原文：用原文名字再找
            r = await self._with_native(title, artist, duration)
            if r:
                result = r
        if not result and duration and artist:
            result = await self._other_length(title, artist, duration)
        if not (result and result["synced"]) and duration:
            r = await self._artist_length(title, artist, duration, album)
            if r:
                result = r
        if result and result.get("synced") and duration and _lyrics_end(result["lines"]) is not None \
                and _incomplete(result["lines"], duration):
            r = await self._more_complete(title, artist, duration, result)
            if r:
                result = r
        if early is not None and result and result.get("synced") and result.get("lines"):
            try:  # 先讓使用者看到歌詞 (對照、版本檢查平均還要 1.5 秒左右)
                await early(traditionalize({**result, "lines": clean_lines(result["lines"], title, artist)}))
            except Exception as e:
                print("[early]", repr(e), flush=True)
        if result and result.get("synced") and duration:  # 不知道歌多長就不比 (會拿到別的錄音版本來比)
            try:  # 各來源互相對照：漏句、時間偏掉的版本換成大多數來源一致的版本 (最多花 6 秒)
                r = await asyncio.wait_for(self._cross_check(title, artist, duration, result), 6)
                if r:
                    result = r
            except asyncio.TimeoutError:
                print("[cross] 對照逾時，用原本的", flush=True)
            except Exception as e:
                print("[cross]", repr(e), flush=True)
        if result and result.get("synced"):
            try:  # 粵語版 / 國語版：網站上沒寫版本的那份可能是另一個語言的
                r = await asyncio.wait_for(self._version_guard(title, artist, duration, result), 6)
                if r:
                    result = r
            except asyncio.TimeoutError:
                print("[version] 檢查逾時，用原本的", flush=True)
            except Exception as e:
                print("[version]", repr(e), flush=True)
        result = result or {"source": None, "synced": False, "lines": []}
        if result["lines"]:
            result["lines"] = clean_lines(result["lines"], title, artist)
        result = traditionalize(result)
        if self.store is not None and duration:
            if result["synced"]:
                self.store.put(k, duration, result)
            else:  # 沒網路、網站掛了：用以前存的
                result = self.store.get(k, duration, stale=True) or result
        if duration:  # 不知道長度時找到的沒經過對照：不記住，下次知道長度再好好找一次
            self.cache[k] = result
        if not result["synced"]:
            return await self._heard(k, title, artist, duration) or result
        return result

    async def _heard(self, k, title, artist, duration):
        """網站上沒有同步歌詞的歌：之前 AI 聽過、或朋友的 AI 聽過，就用那份。"""
        saved = AI.get(k) if AI is not None else None
        if saved:  # 之前 AI 聽寫 / 對時過的結果
            return traditionalize({**saved, "lines": [dict(l) for l in saved["lines"]]})
        if SHARE is not None:
            shared = await asyncio.to_thread(SHARE.get, title, artist, duration)
            if shared and shared["synced"] and shared["lines"]:  # 朋友的 AI 聽過了：直接用，不用再聽一次
                return traditionalize({**shared, "lines": [dict(l) for l in shared["lines"]]})
        return None

    def rank(self, cands, title, artist, duration, strict=True, need_artist=False):
        # 有任何來源找得到「同歌名 + 同歌手」：這首歌確實在，別的歌手的同名歌就一定是別首 (例如 OSKI 和 NCT U 都有〈OK!〉)
        artist_found = bool(artist) and any(
            title_matches(title, c.get("title")) and artist_matches(artist, c.get("artist")) for c in cands)
        want = version_tags(WANT_TITLE.get() or title)

        def score(c):
            s = 0.0
            diff = None
            if duration and c.get("duration"):
                diff = abs(c["duration"] - duration)
                if diff > 10:
                    return None  # 長度差太多，八成不是同一首
                s += diff / 4
            elif duration:
                s += 1.0  # 不知道長度 (酷狗、QQ 常這樣)：不能確定是不是同一個版本，排在長度對得上的後面
            s += version_penalty(want, version_tags(c.get("title")))
            tm = title_matches(title, c.get("title"))
            if tm == 0 and strict:
                return None  # 歌名對不上：寧可找不到 (交給 AI)，也不要顯示別首歌的歌詞
            am = artist_matches(artist, c.get("artist"))
            if strict and artist and not am and (tm == 1 or need_artist):
                return None  # 歌手是從影片標題拆出來的 (很可靠)，歌手不對就是別人的同名歌  # 歌名只是部分相同、歌手也不對
            if strict and artist and not am:
                if artist_found:
                    return None  # 正確的歌手有這首 (可能只是那個版本沒歌詞)：不能拿別人的同名歌來頂
                if diff is None or diff > 3:
                    return None  # 歌手名字對不上 (可能是譯名不同)：長度要幾乎一樣才敢用
            s += 0 if tm == 2 else 1.5 if tm == 1 else 4
            s += 0 if am else 2 if artist else 0
            s += 0 if c.get("synced") is not False else 3
            return s
        scored = [(score(c), c) for c in cands]
        return [c for sc, c in sorted([x for x in scored if x[0] is not None], key=lambda x: x[0])]

    # ───── 搜尋 (五個來源同時) ─────
    async def search(self, title, artist, limit=8, duration=None):
        # 同一首歌找歌詞時，對照、檢查版本會用一樣的條件再搜一次：2 分鐘內直接用上次的結果
        sk = (title, artist, limit, duration)
        sc = self.__dict__.setdefault("_scache", {})
        hit = sc.get(sk)
        if hit and time.time() - hit[0] < 120:
            return list(hit[1])
        out = await self._search(title, artist, limit, duration)
        if out:
            if len(sc) > 300:
                sc.clear()
            sc[sk] = (time.time(), out)
        return list(out)

    async def _search(self, title, artist, limit=8, duration=None):
        st, sa = to_simp(title), to_simp(artist)  # 中國的三個來源用簡體搜
        tasks = [asyncio.ensure_future(c) for c in (
            self._s_lrclib(title, artist, limit), self._s_netease(st, sa, limit), self._s_kugou(st, sa, limit),
            self._s_qq(st, sa, limit), self._s_lyricsplus(title, artist, duration))]
        # 最多等 4 秒：哪個來源卡住就不等它 (之前一個來源沒回應，整首歌要等十幾秒才出歌詞)
        done, pending = await asyncio.wait(tasks, timeout=4)
        for t in pending:
            t.cancel()
        out = []
        for t in tasks:
            if t not in done:
                continue
            r = t.exception() if not t.cancelled() else None
            if r is not None:
                print("[search]", repr(r))
            elif isinstance(t.result(), list):
                out.extend(t.result())
        return out

    async def _s_lrclib(self, title, artist, limit):
        http = await self.session()
        async with http.get("https://lrclib.net/api/search", params={"q": f"{title} {artist}".strip()}) as r:
            if r.status != 200:
                return []
            items = await r.json()
        return [{"source": "lrclib", "id": i["id"], "title": i.get("trackName") or "", "artist": i.get("artistName") or "",
                 "album": i.get("albumName") or "", "duration": i.get("duration") or 0,
                 "synced": bool(i.get("syncedLyrics"))}
                for i in items if not i.get("instrumental") and (i.get("syncedLyrics") or i.get("plainLyrics"))][:limit]

    async def _s_netease(self, title, artist, limit):
        http = await self.session()
        async with http.get("https://music.163.com/api/search/get", headers=NETEASE_HEADERS,
                            params={"s": f"{title} {artist}".strip(), "type": 1, "limit": limit}) as r:
            d = json.loads(await r.text())
        return [{"source": "netease", "id": s["id"], "title": s.get("name") or "",
                 "artist": " / ".join(x.get("name") or "" for x in s.get("artists", [])),
                 "album": (s.get("album") or {}).get("name") or "", "duration": (s.get("duration") or 0) / 1000,
                 "synced": None} for s in ((d.get("result") or {}).get("songs") or [])]

    async def _s_kugou(self, title, artist, limit):
        http = await self.session()
        kw = f"{artist} - {title}" if artist else title
        async with http.get("https://lyrics.kugou.com/search",
                            params={"ver": 1, "man": "yes", "client": "pc", "keyword": kw, "duration": "", "hash": ""}) as r:
            d = json.loads(await r.text())
        return [{"source": "kugou", "id": str(c["id"]), "key": c.get("accesskey") or "", "title": c.get("song") or "",
                 "artist": c.get("singer") or "", "album": "", "duration": (c.get("duration") or 0) / 1000,
                 "synced": True} for c in (d.get("candidates") or [])][:limit]

    async def _s_qq(self, title, artist, limit):
        http = await self.session()
        body = {"comm": {"ct": 19, "cv": 1859, "uin": "0"},
                "req": {"method": "DoSearchForQQMusicDesktop", "module": "music.search.SearchCgiService",
                        "param": {"num_per_page": limit, "page_num": 1, "query": f"{title} {artist}".strip(),
                                  "search_type": 0}}}
        async with http.post("https://u.y.qq.com/cgi-bin/musicu.fcg", data=json.dumps(body)) as r:
            d = json.loads(await r.text())
        songs = (((d.get("req") or {}).get("data") or {}).get("body") or {}).get("song", {}).get("list") or []
        return [{"source": "qq", "id": s_["mid"], "title": s_.get("name") or "",
                 "artist": " / ".join(x.get("name") or "" for x in s_.get("singer", [])),
                 "album": (s_.get("album") or {}).get("name") or "", "duration": s_.get("interval") or 0,
                 "synced": None} for s_ in songs if s_.get("mid")]

    async def _lyricsplus_get(self, title, artist, duration=None):
        """LyricsPlus (Apple Music / QQ / Deezer 的聚合伺服器)。直接回傳歌詞，常常很忙，所以逾時設短一點。"""
        k = (title, artist)
        if k in self.lp_cache:
            return self.lp_cache[k]
        http = await self.session()
        params = {"title": title, "artist": artist}
        if duration:
            params["duration"] = str(round(duration))
        now = time.monotonic()
        hosts = [h for h in LYRICSPLUS_HOSTS if self.lp_down.get(h, 0) <= now]  # 剛逾時過的先跳過 10 分鐘

        async def one(host):
            try:
                async with http.get(f"{host}/v2/lyrics/get", params=params,
                                    timeout=aiohttp.ClientTimeout(total=2.5)) as r:  # 這個服務常常沒回應：最多等 2.5 秒
                    if r.status == 404:
                        return "none"  # 伺服器有回應，只是沒有這首
                    if r.status == 200:
                        return json.loads(await r.text())
            except Exception as e:
                self.lp_down[host] = time.monotonic() + 600
                print("[lyricsplus]", host, type(e).__name__)
            return None
        d = None
        if hosts:  # 兩台同時問，先回來的就用
            for fut in asyncio.as_completed([one(h) for h in hosts]):
                r = await fut
                if r == "none":
                    break
                if r:
                    d = r
                    break
        self.lp_cache[k] = d
        return d

    async def _s_lyricsplus(self, title, artist, duration=None):
        if not artist:
            return []  # 這個服務一定要歌手
        d = await self._lyricsplus_get(title, artist, duration)
        if not d or not d.get("lyrics"):
            return []
        meta = ((d.get("processingTime") or {}).get("selectedSongMetadata")) or {}
        return [{"source": "lyricsplus", "id": f"{title}\u0000{artist}", "q_title": title, "q_artist": artist,
                 "title": meta.get("title") or title, "artist": meta.get("artist") or artist,
                 "album": meta.get("album") or "", "duration": meta.get("duration") or 0,
                 "synced": d.get("type") in ("Line", "Word")}]

    # ───── 下載某一個候選 ─────
    async def fetch(self, c):
        try:
            src = c.get("source")
            http = await self.session()
            if src == "lyricsplus":
                d = await self._lyricsplus_get(str(c.get("q_title") or c.get("title") or ""),
                                               str(c.get("q_artist") or c.get("artist") or ""))
                lines = []
                for l in (d or {}).get("lyrics") or []:
                    if not isinstance(l.get("time"), (int, float)):
                        continue
                    line = {"t": l["time"] / 1000, "text": (l.get("text") or "").strip()}
                    syl = [s for s in l.get("syllabus") or [] if isinstance(s.get("time"), (int, float))]
                    if d.get("type") == "Word" and syl:  # 逐字時間 (給 Folia 舞台做逐字動畫)
                        line["w"] = [[s["time"] / 1000, (s.get("duration") or 0) / 1000, s.get("text") or ""] for s in syl]
                    lines.append(line)
                lines.sort(key=lambda l: l["t"])
                if not has_real_lyrics(lines):
                    return None
                synced = d.get("type") in ("Line", "Word")
                if not synced:
                    lines = [{"t": None, "text": l["text"]} for l in lines]
                return {"source": SOURCES["lyricsplus"], "synced": synced, "lines": lines}
            if src == "lrclib":
                async with http.get(f"https://lrclib.net/api/get/{int(c['id'])}") as r:
                    if r.status != 200:
                        return None
                    return self._from_lrclib(await r.json())
            if src == "netease":
                async with http.get("https://music.163.com/api/song/lyric", headers=NETEASE_HEADERS,
                                    params={"id": int(c["id"]), "lv": -1, "tv": -1}) as r:
                    ld = json.loads(await r.text())
                lines = parse_lrc((ld.get("lrc") or {}).get("lyric") or "")
                if not has_real_lyrics(lines):
                    return None  # 只有作詞作曲資訊，等於沒有歌詞
                tlines = parse_lrc((ld.get("tlyric") or {}).get("lyric") or "")
                return {"source": SOURCES["netease"], "synced": True, "lines": merge_translation(lines, tlines)}
            if src == "qq":
                import html
                async with http.get("https://c.y.qq.com/lyric/fcgi-bin/fcg_query_lyric_new.fcg", headers=QQ_HEADERS,
                                    params={"songmid": str(c["id"]), "format": "json", "nobase64": 1, "g_tk": 5381}) as r:
                    ld = json.loads(await r.text())
                lines = parse_lrc(html.unescape(ld.get("lyric") or ""))
                if not has_real_lyrics(lines):
                    return None  # 只有作詞作曲資訊，等於沒有歌詞
                tlines = parse_lrc(html.unescape(ld.get("trans") or ""))
                return {"source": SOURCES["qq"], "synced": True, "lines": merge_translation(lines, tlines)}
            if src == "kugou":
                async with http.get("https://lyrics.kugou.com/download", params={
                        "ver": 1, "client": "pc", "id": str(c["id"]), "accesskey": str(c.get("key", "")),
                        "fmt": "lrc", "charset": "utf8"}) as r:
                    d = json.loads(await r.text())
                import base64
                text = base64.b64decode(d.get("content") or "").decode("utf-8", "replace")
                lines = parse_lrc(text)
                return {"source": SOURCES["kugou"], "synced": True, "lines": lines} if has_real_lyrics(lines) else None
        except Exception as e:
            print("[fetch]", c.get("source"), e)
        return None

    async def _version_guard(self, title, artist, duration, result):
        """同一首歌有不同語言的版本 (〈甲乙丙丁〉的國語版、粵語版長度一樣)：網站上有些歌名沒寫版本，內容卻是另一個語言。
        用「歌名明確寫了版本」的那份當標準：
          要找粵語版 → 找到的跟寫了「粵語版」的不一樣，就改用寫了的那份
          要找原版 (沒寫版本) → 找到的其實是寫了「粵語版」的內容，就換成別份不是那個版本的
        這位歌手沒有寫了語言版本的同名歌 (幾乎所有歌) 就什麼都不做。"""
        want = version_tags(title) & LANG_TAGS
        a0 = clean_artist(artist)
        cands, seen = [], set()
        for t, a in title_variants(title, artist, music=True)[:3]:
            for c in await self.search(t, a, limit=10, duration=duration):
                if (c["source"], c["id"]) in seen or not artist_matches(a0, c.get("artist")):
                    continue
                seen.add((c["source"], c["id"]))
                cands.append(c)
        base = clean_title(re.sub(r"[\(\[（【][^)\]）】]*[)\]）】]|\s+-\s+.*$", " ", title)) or title
        bases = [base] + [t for t, _ in title_variants(base, artist)]  # 「甲乙丙丁Strangers」也要對得上「甲乙丙丁 (粵語版)」
        tagged = [c for c in cands if c["source"] != "lyricsplus"  # Apple Music 那邊的「歌名」是我們搜的字，不是它真正的版本
                  and version_tags(c.get("title")) & LANG_TAGS and any(title_matches(b, c.get("title")) for b in bases)
                  and c.get("synced") is not False and (not duration or not c.get("duration") or abs(c["duration"] - duration) <= 10)]
        if not tagged:
            return None
        refs = []  # (語言, 歌詞, 句子)
        for c, r in zip(tagged[:4], await asyncio.gather(*(self.fetch(c) for c in tagged[:4]), return_exceptions=True)):
            if isinstance(r, dict) and r.get("synced") and len(_sung(r["lines"])) >= 4:
                refs.append((version_tags(c.get("title")) & LANG_TAGS, r, _sung(r["lines"])))
        mine = _sung(result["lines"])
        if want:
            good = [x for x in refs if x[0] == want]
            if not good or any(_same_song(mine, ls) for _, _, ls in good):
                return None
            print(f"[version] 找到的不是{'/'.join(want)}版，改用歌名寫了版本的那份", flush=True)
            return good[0][1]
        other = [ls for _, _, ls in refs]
        if not any(_same_song(mine, ls) for ls in other):
            return None
        # 找到的其實是別的語言版本：照排名找一份不是那些版本的
        plain, seen2 = [], set()
        for b in bases:  # 每個歌名寫法都排一次 (「甲乙丙丁Strangers」排不到「甲乙丙丁」)
            for c in self.rank(cands, b, a0, duration):
                if (c["source"], c["id"]) not in seen2:
                    seen2.add((c["source"], c["id"]))
                    plain.append(c)
        plain = [c for c in plain if not (version_tags(c.get("title")) & LANG_TAGS)]
        for c, r in zip(plain[:6], await asyncio.gather(*(self.fetch(c) for c in plain[:6]), return_exceptions=True)):
            if isinstance(r, dict) and r.get("synced") and len(_sung(r["lines"])) >= 4 \
                    and not any(_same_song(_sung(r["lines"]), ls) for ls in other):
                print(f"[version] 找到的其實是別的語言版本，改用 {SOURCES.get(c['source'], c['source'])}", flush=True)
                return r
        return None

    async def _cross_check(self, title, artist, duration, result):
        """找到的歌詞拿去跟其他來源的同一首歌對照。
        有兩個以上不同來源彼此一致、卻跟找到的不一致 (漏了幾句、中間空一大段、時間整個偏掉)，就換成大家一致的版本。
        有別的來源跟找到的一致、或其他來源意見不一，就照舊 (寧可不換，也不要換錯)。"""
        mine = _sung(result["lines"])
        if len(mine) < 4:
            return None
        cands, seen = [], set()
        for t, a in title_variants(title, artist, music=True)[:2]:
            for c in self.rank(await self.search(t, a, limit=12, duration=duration), t, a, duration):  # 8 筆常常排不進第二家網站
                if (c["source"], c["id"]) not in seen and c.get("synced") is not False:
                    seen.add((c["source"], c["id"]))
                    cands.append(c)
        got = await asyncio.gather(*(self.fetch(c) for c in cands[:10]), return_exceptions=True)
        others, sigs = [], set()
        for c, r in zip(cands, got):
            if not isinstance(r, dict) or not r.get("synced"):
                continue
            ls = _sung(r["lines"])
            if len(ls) < 4 or not _same_song(mine, ls):
                continue
            sig = (c["source"], len(ls), round(ls[0]["t"]), round(ls[-1]["t"]))
            if sig in sigs:  # 同一個來源的複製品 (LRCLIB 常常同一份歌詞上傳好幾次)：只算一票
                continue
            sigs.add(sig)
            others.append((c, r, ls))
        if len(others) < 2:
            return None
        # 酷狗和 QQ 音樂是同一家公司 (騰訊音樂)，歌詞檔常常是同一份：算同一票
        fam = lambda src: "tencent" if src in ("kugou", "qq") else src
        my_src = fam(next((k for k, v in SOURCES.items() if v == result.get("source")), None))

        def same_version(a, b):
            n_ok, t_ok = _agree(a, b)
            return n_ok and t_ok is not False

        # 找到的這份：有別家網站跟它一致就不換
        if any(fam(c["source"]) != my_src and same_version(mine, ls) for c, r, ls in others):
            return None
        # 其他版本裡「最多家網站一致」的 (至少兩家)
        best, best_votes = None, 1
        for c, r, ls in others:
            votes = {fam(c2["source"]) for c2, r2, ls2 in others if c2 is c or same_version(ls, ls2)}
            if len(votes) > best_votes:
                best, best_votes = (c, r, ls), len(votes)
        lm = _text_len(mine)
        if not best:
            # 每一句都多塞了一份翻譯 (「原文 英文翻譯」擠在同一行)：字數是別家的 1.6 倍以上、時間對得上，
            # 別家又至少兩份字數差不多 (同一家網站的也算)，就換成乾淨的那份
            lens = sorted(_text_len(ls) for c, r, ls in others)
            med = lens[len(lens) // 2]
            clean = [(c, r, ls) for c, r, ls in others
                     if abs(_text_len(ls) - med) <= 0.15 * med and _agree(mine, ls)[1] is not False]
            if med and lm > 1.6 * med and len(clean) >= 2 and not _incomplete(clean[0][1]["lines"], duration or 0):
                c, r, ls = clean[0]
                print(f"[cross] {result.get('source')} 的歌詞每句多了別的內容 (字數 {lm} / {med})：改用 "
                      f"{SOURCES.get(c['source'], c['source'])} ({len(ls)} 句)", flush=True)
                return r
            return None
        c, r, ls = best
        if _incomplete(r["lines"], duration or 0) and not _incomplete(result["lines"], duration or 0):
            return None  # 大家一致的那份只有半首、找到的這份唱完整 (中間只是間奏很長)：不換
        text_ok, t_ok = _agree(mine, ls)
        lb = _text_len(ls)
        why = None
        if _incomplete(result["lines"], duration or 0) and not _incomplete(r["lines"], duration or 0):
            why = "只有半首"
        elif lm < 0.9 * lb:
            why = f"少了幾句 (字數 {lm} / {lb})"
        elif _holes(mine, duration) - _holes(ls, duration) >= 8:
            why = "中間空了一段"
        elif text_ok and t_ok is False:
            why = "時間偏掉"
        elif lm > 1.12 * lb:
            why = f"多了別的內容 (字數 {lm} / {lb})"
        if not why:
            return None
        print(f"[cross] {result.get('source')} 的歌詞{why} ({len(mine)} 句)，{best_votes} 個來源一致：改用 "
              f"{SOURCES.get(c['source'], c['source'])} ({len(ls)} 句)", flush=True)
        return r

    async def _more_complete(self, title, artist, duration, result):
        """找到的歌詞在歌還沒唱完很久以前就結束了 (例如完整版的歌掛著動畫 TV 版 90 秒的歌詞)：
        找同一首歌、唱得比較完整的版本。找不到就維持原本的。"""
        have = _lyrics_end(result["lines"]) or 0
        cands = []
        for t, a in title_variants(title, artist, music=True)[:2]:
            try:
                cands += self.rank(await self.search(t, a, limit=12, duration=duration), t, a, duration)
            except Exception as e:
                print("[complete]", repr(e), flush=True)
        seen, todo = set(), []
        for c in cands:
            if (c["source"], c["id"]) not in seen and c.get("synced") is not False:
                seen.add((c["source"], c["id"]))
                todo.append(c)
        got = await asyncio.gather(*(self.fetch(c) for c in todo[:10]), return_exceptions=True)
        # 照排名 (歌名、歌手、長度最像的在前面) 取第一個唱完整的；都不夠完整就取唱最久的。至少要多唱半分鐘才換
        best, best_end = None, have + 30
        for r in got:
            if isinstance(r, dict) and r.get("synced") and has_real_lyrics(r["lines"]):
                end = _lyrics_end(r["lines"])
                if end is None or not (have + 30 <= end <= duration + 3):
                    continue
                if not _incomplete(r["lines"], duration):
                    best, best_end = r, end
                    break
                if end >= best_end:
                    best, best_end = r, end
        if not best and artist:
            best, best_end = await self._complete_by_artist(artist, duration, result, have)
        if best:
            print(f"[complete] 歌詞只到 {have:.0f}s，換成唱到 {best_end:.0f}s 的版本", flush=True)
        return best

    async def _complete_by_artist(self, artist, duration, result, have):
        """歌名是英文翻譯 (Rice Field = 稻香)：照這個歌名只找得到半首。
        改用歌手 (原文名字優先) 找長度一樣的歌，歌詞內容是同一首、又唱得比較完整的就用。"""
        mine = _sung(result["lines"])
        if len(mine) < 4:
            return None, 0
        natives = await self.native_artists(artist)
        names = natives[:1] + [clean_artist(artist)]
        same_artist = lambda x: any(artist_matches(n, x) for n in [clean_artist(artist)] + natives[:2])  # Jay Chou = 周杰倫
        for a in dict.fromkeys(n for n in names if n):
            try:
                cands = await self.search("", a, limit=30)
            except Exception as e:
                print("[complete]", repr(e), flush=True)
                return None, 0
            # 長度差 15 秒內 (英文名那筆常是別的長度)；是不是同一首由下面的歌詞內容比對把關
            cands = [c for c in cands if c.get("duration") and abs(c["duration"] - duration) <= 15
                     and c.get("synced") is not False and same_artist(c.get("artist"))][:8]
            got = await asyncio.gather(*(self.fetch(c) for c in cands), return_exceptions=True)
            for r in got:
                if not (isinstance(r, dict) and r.get("synced") and has_real_lyrics(r["lines"])):
                    continue
                end = _lyrics_end(r["lines"])
                ls = _sung(r["lines"])
                if end is not None and have + 30 <= end <= duration + 3 and len(ls) >= 4 and _same_song(mine, ls):
                    return r, end
        return None, 0

    async def _lrclib_exact(self, title, artist, album, duration):
        http = await self.session()
        try:
            params = {"track_name": title, "artist_name": artist}
            if album:
                params["album_name"] = album
            if duration:
                params["duration"] = str(round(duration))
            async with http.get("https://lrclib.net/api/get", params=params) as r:
                if r.status == 200:
                    return self._from_lrclib(await r.json())
        except Exception as e:
            print("[lrclib]", e)
        return None

    @staticmethod
    def _from_lrclib(d):
        if d.get("syncedLyrics") and has_real_lyrics(parse_lrc(d["syncedLyrics"])):
            return {"source": SOURCES["lrclib"], "synced": True, "lines": parse_lrc(d["syncedLyrics"])}
        if d.get("plainLyrics"):
            return {"source": SOURCES["lrclib"], "synced": False,
                    "lines": [{"t": None, "text": l} for l in d["plainLyrics"].splitlines()]}
        return None

    @staticmethod
    def from_text(text):
        """使用者貼上的歌詞：有時間標籤就當 LRC，沒有就當純文字。"""
        lines = parse_lrc(text)
        if lines:
            return {"source": SOURCES["custom"], "synced": True, "lines": lines}
        plain = [l.strip() for l in (text or "").splitlines()]
        return {"source": SOURCES["custom"], "synced": False, "lines": [{"t": None, "text": l} for l in plain]}


class Media:
    def __init__(self):
        self.mgr = None
        self.pinned: str | None = None  # 使用者手動選的 app id
        self.art: dict[str, bytes] = {}
        self.accent: dict[str, tuple] = {}
        self.art_v: dict[str, int] = {}        # 封面換過幾次 (網頁靠這個知道要重新載入)
        self.art_seen: dict[str, float] = {}   # 這首歌第一次讀封面的時間
        self.art_at: dict[str, float] = {}     # 上次讀封面的時間
        self.hash_tracks: dict[str, set] = {}  # 封面內容 → 用過它的歌 (很多首歌都同一張 = 是 App 圖示)
        self.bad_hashes: set = set()           # 確定不是封面的圖 (Chrome 圖示之類)
        self.online_tried: set = set()
        self.current = None  # 目前選中的 WinRT session

    async def init(self):
        self.mgr = await SessionManager.request_async()

    async def snapshot(self):
        sessions = []
        others = []
        for s in self.mgr.get_sessions():
            try:
                p = await s.try_get_media_properties_async()
                pb = s.get_playback_info()
                tl = s.get_timeline_properties()
            except Exception:
                continue
            app = s.source_app_user_model_id
            src = classify_source(app, p.title, p.artist)
            # YouTube Music 網頁版 (沒有專輯的「影片」類歌曲也認得)：只在「+瀏覽器音樂平台」或「全部」時讀
            if src == "瀏覽器" and (config.get("browser_music") or not config.get("music_only", True))                     and is_ytm_tab(p.title, p.artist):
                src = "YouTube Music"
            if pb.playback_status == PLAYING:
                others.append((app, p.title, media_kind({"source": src, "app": app, "title": p.title, "artist": p.artist,
                                                "duration": (tl.end_time - tl.start_time).total_seconds()})))
            if config.get("music_only", True) and not is_music_app(app, src) \
                    and not (config.get("browser_music") and is_music_platform(src, p.title, p.artist, p.album_title)):
                continue  # 瀏覽器、抖音、影片播放器：不讀 (隱私，開台時不會露出其他東西)
            playing = pb.playback_status == PLAYING
            pos = tl.position.total_seconds()
            dur = (tl.end_time - tl.start_time).total_seconds()
            # 用 last_updated_time 推算目前真正位置 (Spotify 不會每秒更新)
            if playing:
                lu = tl.last_updated_time
                if lu.year > 1601:
                    pos += (datetime.now(timezone.utc) - lu).total_seconds() * (pb.playback_rate or 1.0)
            if dur > 0:
                pos = max(0.0, min(pos, dur))
            track_id = f"{app}|{p.title}|{p.artist}"
            sessions.append({
                "app": app, "source": src, "playing": playing,
                "title": p.title, "artist": p.artist, "album": p.album_title,
                "position": pos, "duration": dur, "track_id": track_id,
                "_thumb": p.thumbnail, "_session": s, "_raw": tl.position.total_seconds(),
            })
        state["playing_apps"] = others  # [(app id, 標題, music/video/short)]
        return sessions

    def pick(self, sessions):
        if not sessions:
            return None
        if self.pinned:
            for s in sessions:
                if s["app"] == self.pinned:
                    return s
        cur = self.mgr.get_current_session()
        cur_app = cur.source_app_user_model_id if cur else None
        return max(sessions, key=lambda s: (s["playing"], source_priority(s["source"]), s["app"] == cur_app))

    def set_art(self, track_id, data):
        if self.art.get(track_id) == data:
            return
        self.art[track_id] = data
        self.accent[track_id] = accent_color(data)
        self.art_v[track_id] = self.art_v.get(track_id, 0) + 1
        if len(self.art) > 30:
            old = next(iter(self.art))
            for d in (self.art, self.accent, self.art_v):
                d.pop(old, None)

    async def load_art(self, cur):
        """讀播放器給的封面。
        瀏覽器 / 網頁 App (YouTube Music 的 Chrome App 等) 換歌的一瞬間常常先給 Chrome 的圖示，真正的封面晚一點才到：
        前 20 秒每 2 秒重讀一次，換了就更新；同一張圖出現在好幾首歌 = 是 App 圖示，不當封面；
        真的沒有封面就上網找 (iTunes)。"""
        track_id, thumb = cur["track_id"], cur["_thumb"]
        web = cur.get("source") in ("YouTube Music", "瀏覽器") or "chrome" in cur.get("app", "").lower() \
            or "msedge" in cur.get("app", "").lower() or "_crx_" in cur.get("app", "").lower()
        now = time.time()
        first = self.art_seen.setdefault(track_id, now)
        have = track_id in self.art
        if have and not (web and now - first < 20 and now - self.art_at.get(track_id, 0) >= 2):
            return
        self.art_at[track_id] = now
        data = None
        if thumb is not None:
            try:
                stream = await thumb.open_read_async()
                size = stream.size
                reader = DataReader(stream.get_input_stream_at(0))
                await reader.load_async(size)
                buf = bytearray(size)
                reader.read_bytes(buf)
                data = bytes(buf)
            except Exception as e:
                print("[art]", e)
        if data:
            h = hashlib.md5(data).hexdigest()
            users = self.hash_tracks.setdefault(h, set())
            users.add(track_id)
            if len(users) >= 3 and h not in self.bad_hashes:
                self.bad_hashes.add(h)  # 三首不同的歌都是這張：App 圖示
                print("[art] 這張圖是 App 圖示，不當封面", flush=True)
                for tid, d in list(self.art.items()):
                    if hashlib.md5(d).hexdigest() == h:
                        for dd in (self.art, self.accent):
                            dd.pop(tid, None)
                        self.art_v[tid] = self.art_v.get(tid, 0) + 1
            if h not in self.bad_hashes:
                self.set_art(track_id, data)
                return
        # 沒有封面 / 只有 App 圖示：網頁播放器過幾秒還沒給真的封面，就上網找。
        # 音樂 App 也一樣 (Hummi 重開時 Spotify 已經在播，常常不會再給一次封面)，多等一下
        if track_id not in self.art and track_id not in self.online_tried and now - first >= (4 if web else 8):
            self.online_tried.add(track_id)
            asyncio.create_task(self.online_art(track_id, cur.get("title") or "", cur.get("artist") or ""))

    async def online_art(self, track_id, title, artist):
        """上網找封面 (公開的搜尋，不用帳號)：先網易雲 (中文歌多)，再 iTunes (台灣 → 日本 → 美國)。
        YouTube Music 的歌名常常是「歌手-歌名（英文名）」：拆開來多搜一次；
        找到的歌名要在裡面、歌手也要對得上，歌手對得越多分數越高 (原唱的英文版不會贏過真正的這一首)。"""
        q_all = _fnorm(f"{title} {artist}")
        base = re.sub(r"[（(\[【].*?[）)\]】]", " ", title).strip()
        parts = re.split(r"\s*[-–—]\s*", base, maxsplit=1)
        queries = [f"{clean_title(title)} {clean_artist(artist)}".strip()]
        if len(parts) == 2 and parts[0] and parts[1]:
            queries.insert(0, f"{parts[0].replace('/', ' ')} {parts[1]}")  # 「加木/Demxntia-無意」→「加木 Demxntia 無意」

        def score(name, singers):
            n = _fnorm(name)
            if not n or (len(n) < 2 and n != _fnorm(clean_title(title))):
                return 0
            if n not in q_all and not title_matches(clean_title(title), name):
                return 0
            hits = sum(1 for a in singers if _fnorm(a) and (_fnorm(a) in q_all or artist_matches(artist, a)))
            if not hits:
                return 0
            exact = 1.5 if n in (_fnorm(clean_title(title)), _fnorm(parts[1]) if len(parts) == 2 else None) else 0
            low, ql = name.lower(), title.lower()
            alt = any(w in low and w not in ql for w in _COVER_WORDS)  # Live / 伴奏 / 翻唱版 排後面
            return hits * 2 + exact - (1.5 if alt else 0) + min(len(n), 12) / 48

        http = await lyrics.session()
        best = (0, None, None)
        for q in queries:
            try:
                async with http.get("https://music.163.com/api/cloudsearch/pc", headers=NETEASE_HEADERS,
                                    params={"s": q, "type": 1, "limit": 8}) as r:
                    d = json.loads(await r.text())
                for it in ((d.get("result") or {}).get("songs") or []):
                    pic = (it.get("al") or {}).get("picUrl")
                    sc = score(it.get("name") or "", [a.get("name") or "" for a in it.get("ar") or []]) if pic else 0
                    if sc > best[0]:
                        best = (sc, pic.replace("http://", "https://") + "?param=600y600", (it.get("name"), "網易雲"))
            except Exception as e:
                print("[art] netease", repr(e))
        if not best[1]:
            for country in ("tw", "jp", "us"):
                try:
                    async with http.get("https://itunes.apple.com/search",
                                        params={"term": queries[-1], "entity": "song", "limit": 8, "country": country}) as r:
                        d = json.loads(await r.text())
                    for it in d.get("results") or []:
                        sc = score(it.get("trackName") or "", [it.get("artistName") or ""]) if it.get("artworkUrl100") else 0
                        if sc > best[0]:
                            best = (sc, it["artworkUrl100"].replace("100x100bb", "600x600bb"), (it.get("trackName"), "iTunes"))
                except Exception as e:
                    print("[art] itunes", repr(e))
                if best[1]:
                    break
        if not best[1]:
            return
        try:
            async with http.get(best[1]) as r:
                if r.status == 200 and track_id not in self.art:
                    self.set_art(track_id, await r.read())
                    print(f"[art] 從{best[2][1]}找到封面: {best[2][0]}", flush=True)
        except Exception as e:
            print("[art] download", repr(e))


# ───────────────────────── 伺服器 ─────────────────────────
media = Media()
lyrics = Lyrics(str(DATA / "lyrics_overrides.json"))
import song_align  # noqa: E402
ALIGN = song_align.SongAlign(DATA / "song_align.json")  # 每首歌各自的歌詞對齊 (按一下對齊)


def now_pos():
    """伺服器這邊估的播放位置 (全域快捷鍵用；網頁會送自己畫面上的位置)。"""
    t = state["track"]
    if not t:
        return None
    return t["position"] + ((time.time() - t["ts"]) if t["playing"] else 0)


INTRO: dict = {}  # track_id -> 伴奏從頭播時，播放器真的開始出聲的位置 (秒)
INTRO_LEVEL = 0.006  # 音量表超過這個才算有聲音 (片頭的標題畫面通常是完全無聲)


async def watch_intro(track):
    """伴奏 / 卡拉 OK 影片從頭播的時候，聽播放器什麼時候真的開始出聲 = 片頭有多長。
    原曲的歌詞是照原曲 (音樂幾乎一開始就有聲音) 對的，伴奏影片前面常多了幾秒標題畫面，歌詞就整段早了那幾秒。
    只看播放器自己的音量表 (不錄音、很省資源；遊戲、Discord 的聲音不算)。"""
    tid, app = track["track_id"], track.get("app") or ""
    try:
        import audio_ctl
    except Exception:
        return
    t0, hits, first, last_pos = time.monotonic(), 0, None, None
    while time.monotonic() - t0 < 60:
        t = state["track"]
        if not t or t["track_id"] != tid:
            return
        pos = now_pos()
        if pos is None or pos > 25:
            return  # 不是從頭播 (或已經播很久了)：不量
        if last_pos is not None and t["playing"] and abs(pos - last_pos) > 1.5:
            return  # 拖了進度條
        last_pos = pos
        if t["playing"]:
            try:
                pk = audio_ctl.peak(app)
            except Exception:
                return
            if pk > INTRO_LEVEL:
                hits += 1
                first = pos if hits == 1 else first
                if hits >= 3:  # 連續 0.15 秒有聲音才算 (避免一個雜音)
                    INTRO[tid] = first
                    print(f"[intro] {track['title']}: {first:.2f}s 開始有聲音", flush=True)
                    await apply_intro(tid)
                    return
            else:
                hits, first = 0, None
        await asyncio.sleep(0.05)


async def apply_intro(tid):
    """伴奏的片頭長度知道了、歌詞也找到了：整首往後移 (使用者自己對齊過的不動)。"""
    onset, t, lyr = INTRO.get(tid), state["track"], state["lyrics"]
    if onset is None or not t or t["track_id"] != tid or not lyr or lyr.get("track_id") != tid             or not lyr.get("inst") or not lyr.get("synced") or lyr.get("ai") or lyr.get("scaled"):
        return
    shift = onset - 0.3 if onset >= 1.2 else 0.0  # 原曲通常 0.3 秒內就有聲音；差不到 1 秒當成沒有片頭
    if shift <= 0 and not (lyr.get("align") or {}).get("auto"):
        return
    if ALIGN.auto(lyr, t, shift):
        print(f"[intro] 歌詞往後移 {shift:.2f}s", flush=True)
        await broadcast({"type": "lyrics", **lyr_view(lyr)})
        a = lyr.get("align") or {}
        await broadcast({"type": "aligned", "track_id": tid, "kind": "auto", "a": a.get("a", 1), "b": a.get("b", 0),
                         "n": 0, "auto": True, "by": "auto"})


def _auto_song(track, lyr=None):
    """伴奏影片的原曲歌名、原唱 (給 iTunes 找試聽片段)。找歌詞時已經試出「歌名 / 原唱」哪邊是哪邊就照用。"""
    if lyr and lyr.get("inst_pair"):
        return tuple(lyr["inst_pair"])
    base = inst_title(track) or track["title"]
    pairs = inst_pairs(base)
    if pairs:
        return pairs[0]
    return base, orig_singer(track["title"])[1] or track.get("artist") or ""


async def auto_align_task(track):
    """伴奏自動對時 (auto_align.py)：找原曲的試聽片段 → 錄正在播的伴奏 → 比和弦 → 算出歌詞要移多少、速度差多少。
    算好就套用並分享到雲端 (別人算出一樣的就成立，之後大家一播就準)。使用者什麼都不用按。"""
    global ANCHORS
    tid = track["track_id"]
    lyr = state["lyrics"]
    if CLOUD is None or not CLOUD.enabled() or not lyr or lyr.get("track_id") != tid:
        return
    if (lyr.get("align") or {}).get("auto") in ("cloud", "audio") or (lyr.get("align") or {}).get("n"):
        return  # 已經有大家對好的、自己對過、或之前算過了
    rec = ALIGN.data.get(ALIGN.key(track))
    if rec and rec.get("sig") == (lyr.get("align") or {}).get("sig") and rec.get("auto") not in (True, "audio"):
        return
    try:
        import auto_align as AA
        import procloop
    except Exception as e:
        print("[autoalign] 不能用", repr(e)[:100], flush=True)
        return
    if ANCHORS is None:
        ANCHORS = AA.Anchors(lyrics.session, CLOUD.url, _fnorm, UA)
    al = lyr["align"]
    k = float(lyr.get("scaled") or 1.0)
    orig = [(((l["t"] - al["b"]) / al["a"]) / k, l["text"]) for l in _sung(lyr["lines"])]
    title, singer = _auto_song(track, lyr)
    try:
        anc = await ANCHORS.get(title, singer, track.get("duration") or 0, orig)
    except Exception as e:
        print("[autoalign]", repr(e)[:120], flush=True)
        return
    if not anc:
        return
    app = track.get("app") or ""
    exe = procloop.exe_for_app(app)
    pid = procloop.root_pid(exe) if exe else None
    if not pid:
        try:
            import audio_ctl
            pid = audio_ctl.session_pid(app)
        except Exception:
            pid = None
    if not pid:
        return

    def alive():
        t = state["track"]
        return bool(t and t["track_id"] == tid)
    lis = AA.Listener(pid, lambda: now_pos() if alive() else None, lambda: alive() and bool(state["track"]["playing"]))
    import threading
    threading.Thread(target=lis.run, daemon=True).start()
    last, t0, done = None, time.monotonic(), False
    await broadcast({"type": "autoalign", "track_id": tid, "state": "listening"})  # 畫面上顯示「正在聽伴奏比對時間」
    try:
        while alive() and time.monotonic() - t0 < (track.get("duration") or 300) + 120:
            await asyncio.sleep(8)
            cur = state["lyrics"]
            if not cur or cur.get("track_id") != tid or (cur.get("align") or {}).get("auto") == "cloud" or (cur.get("align") or {}).get("n"):
                return  # 換歌詞了、大家對好的來了、使用者自己按了
            x, p0 = lis.audio()
            if x is None or len(x) < AA.SR * 34:
                continue
            peaks = await asyncio.to_thread(lambda: AA.match(anc["A"], AA.chroma(x)))
            peaks = [(sc, z, p0 + c, r, sh) for sc, z, c, r, sh in peaks]
            ca = cur["align"]
            prior = ca["b"] if ca.get("auto") is True else 0.0
            best = AA.combine(peaks, anc["ds"], prior, k)
            if not best:
                continue
            a, b = best[0], best[1]
            print(f"[autoalign] 候選 a={a} b={b} 分數 {best[3]:.2f} z={best[4]:.1f} 移調 {best[5]}", flush=True)
            if last and abs(last[0] - a) < 0.006 and abs(last[1] - b) < 0.35:  # 連續兩次算出一樣的才用
                if ALIGN.audio(cur, state["track"], a, b):
                    print(f"[autoalign] {track['title']}: 歌詞時間 ×{a} {b:+.2f}s (聽伴奏算的)", flush=True)
                    await broadcast({"type": "lyrics", **lyr_view(cur)})
                    n = cur["align"]
                    await broadcast({"type": "aligned", "track_id": tid, "kind": "auto", "a": n.get("a", 1), "b": n.get("b", 0),
                                     "n": 0, "auto": "audio", "by": "audio"})
                    done = True
                    if CLOUD_UP is not None:
                        CLOUD_UP.set(state["track"], n, 0.0)
                return
            last = (a, b)
    finally:
        lis.stop = True
        if not done:  # 沒對成功 (換歌、使用者自己對了、聽不出來)：拿掉「正在聽」
            await broadcast({"type": "autoalign", "track_id": tid, "state": "idle"})


async def align_cmd(kind, pos=None, index=None, delta=0.0, by="app"):
    """按一下對齊 / 微調 / 重設：改目前的歌詞時間、記住，所有畫面 (主視窗、看板、舞台、浮動歌詞、膠囊) 一起換。"""
    t, lyr = state["track"], state["lyrics"]
    if not t or not lyr or lyr.get("track_id") != t["track_id"]:
        return
    if kind == "tap":
        if pos is None:
            pos = now_pos()
        if pos is None:
            return
        g = float(config.get("offset", 0) or 0)
        r = ALIGN.tap(lyr, t, pos + g, index, g)
        if not r:
            await broadcast({"type": "aligned", "track_id": t["track_id"], "error": "這首沒有同步歌詞，不能對齊", "by": by})
            return
        if r[1] is None:
            await broadcast({"type": "aligned", "track_id": t["track_id"], "by": by,
                             "error": f"點的那句跟現在差了 {song_align.MAX_JUMP} 秒以上，應該是點錯了，沒有改"})
            return
        index = r[0]
    elif kind == "nudge":
        if ALIGN.nudge(lyr, t, delta) is None:
            return
    else:
        ALIGN.reset(lyr, t)
    a = lyr.get("align") or {}
    print(f"[align] {kind} → a={a.get('a')} b={a.get('b')} 點={a.get('n')}", flush=True)
    if CLOUD_UP is not None:
        CLOUD_UP.set(t, a, float(config.get("offset", 0) or 0))
    await broadcast({"type": "lyrics", **lyr_view(lyr)})
    await broadcast({"type": "aligned", "track_id": t["track_id"], "kind": kind, "i": index if kind == "tap" else None,
                     "a": a.get("a", 1), "b": a.get("b", 0), "n": a.get("n", 0), "by": by})

# ───────────────── 用一句歌詞找歌 ─────────────────
_cc_s = None
_COVER_WORDS = ("live", "remix", "cover", "翻唱", "伴奏", "instrumental", "ver.", "version", "dj", "現場", "现场",
                "karaoke", "8d", "slowed", "sped up", "加速", "降調", "女版", "男版", "鋼琴", "钢琴")


def _fnorm(s):
    """比對用：簡體、小寫、去掉標點空白。"""
    global _cc_s
    if _cc_s is None:
        _cc_s = OpenCC("tw2s")
    s = _fold(_cc_s.convert(str(s or ""))).lower()
    return re.sub(r"[\s\W_]+", "", s)


def _best_line(text_lines, qn):
    """歌詞裡最像這句的那一行 (給結果顯示「是這句嗎」)。"""
    best, score = "", 0.0
    qs = set(qn)
    for ln in text_lines:
        n = _fnorm(ln)
        if not n:
            continue
        if qn and qn in n:
            return ln.strip()
        sc = len(qs & set(n)) / max(len(qs), 1)
        if sc > score:
            best, score = ln.strip(), sc
    return best if score >= 0.5 else ""


async def find_by_lyric(q):
    qn = _fnorm(q)
    if len(qn) < 2:
        return []
    out, seen = [], {}

    def add(title, artist, line, source, album=""):
        key = (_fnorm(re.sub(r"\s*[\(（\[【].*$", "", title)), _fnorm(artist.split("/")[0].split(",")[0]))
        if not title:
            return
        low = title.lower()
        item = {"title": title, "artist": artist, "album": album, "line": line, "source": source,
                "cover": any(w in low for w in _COVER_WORDS) or bool(re.search(r"[(（\[【][^)）\]】]*版", title))}
        if key in seen:  # 同一首：原版取代 Live / Remix 版
            old = seen[key]
            if old["cover"] and not item["cover"]:
                old.update({k: v for k, v in item.items() if k != "source" or old["source"] != "聽過的歌"})
            return None
        seen[key] = item
        out.append(item)
        return item

    # 1. 聽過的歌 (這次開著時抓過的、手動指定過的)
    pools = list(lyrics.overrides.items()) + list(lyrics.cache.items())
    for k, res in pools:
        texts = [l.get("text", "") for l in (res or {}).get("lines", [])]
        if any(qn in _fnorm(t) for t in texts):
            title, _, artist = k.partition("\u0000")
            add(title, artist, _best_line(texts, qn), "聽過的歌")

    # 2. 網路 (網易雲、QQ 音樂的歌詞搜尋)
    qs = _cc_s.convert(q)
    http = await lyrics.session()

    async def netease():
        async with http.get("https://music.163.com/api/search/get", headers=NETEASE_HEADERS,
                            params={"s": qs, "type": 1006, "limit": 12}) as r:
            d = json.loads(await r.text())
        res = []
        for s_ in ((d.get("result") or {}).get("songs") or []):
            txt = ((s_.get("lyrics") or {}).get("txt") if isinstance(s_.get("lyrics"), dict) else "") or ""
            res.append((s_.get("name") or "", " / ".join(a.get("name") or "" for a in s_.get("artists", [])),
                        _best_line(txt.split("\n"), qn), (s_.get("album") or {}).get("name") or "", txt))
        return res

    async def qq():
        body = {"comm": {"ct": 19, "cv": 1859, "uin": "0"},
                "req": {"method": "DoSearchForQQMusicDesktop", "module": "music.search.SearchCgiService",
                        "param": {"num_per_page": 10, "page_num": 1, "query": qs, "search_type": 7}}}
        async with http.post("https://u.y.qq.com/cgi-bin/musicu.fcg", data=json.dumps(body)) as r:
            d = json.loads(await r.text())
        songs = (((d.get("req") or {}).get("data") or {}).get("body") or {}).get("song", {}).get("list") or []
        out_ = []
        for s_ in songs:
            txt = (s_.get("lyric") or "").replace("\\n", "\n")
            out_.append((s_.get("name") or "", " / ".join(a.get("name") or "" for a in s_.get("singer", [])),
                         _best_line(txt.split("\n"), qn), (s_.get("album") or {}).get("name") or "", txt))
        return out_

    remote = []
    for name, r in zip(("網易雲", "QQ 音樂"), await asyncio.gather(netease(), qq(), return_exceptions=True)):
        if isinstance(r, Exception):
            print("[find]", name, repr(r))
            continue
        remote += [(name, *x) for x in r]
    # 翻唱的歌詞常會寫「原唱 / 作詞 / 作曲：某某」：被寫最多次的就是原唱
    credits = " ".join(_fnorm(ln) for *_, txt in remote for ln in txt.split("\n")[:12]
                       if re.search(r"原唱|作词|作曲|词|曲|lyric|compos", ln, re.I))
    for name, title, artist, line, album, txt in remote:
        if line or qn in _fnorm(title):  # 歌詞 (或歌名) 裡真的有這句才算
            it = add(title, artist, line, name, album)
            if it is not None:
                a0 = _fnorm(re.split(r"[/,、&]", artist)[0])
                it["credit"] = credits.count(a0) if len(a0) >= 2 else 0
    # 結果都是翻唱 (原唱不在這兩個平台，例如周杰倫)：從翻唱標的「原唱 / 演唱 / 曲」推測原唱是誰
    names = {}
    for *_, txt in remote:
        for m_ in re.finditer(r"(?:原唱|演唱|作曲|曲)\s*[:：]\s*([^\s/／,，、&()（）]{2,16})", txt[:400]):
            names[m_.group(1)] = names.get(m_.group(1), 0) + 1
    if names and out:
        who, n = max(names.items(), key=lambda kv: kv[1])
        artists = {_fnorm(re.split(r"[/,、&]", x["artist"])[0]) for x in out}
        if n >= 3 and _fnorm(who) not in artists:
            base = re.sub(r"\s*[(（\[【].*$", "", out[0]["title"]).strip()
            titles = [re.sub(r"\s*[(（\[【].*$", "", x["title"]).strip() for x in out]
            base = max(set(titles), key=titles.count) or base
            out.insert(0, {"title": base, "artist": who, "album": "", "line": out[0]["line"], "source": "推測的原唱",
                           "cover": False, "credit": n})
    # 聽過的歌 → 推測的原唱 → 不是翻唱 / Live / Remix → 原唱 (被標成作者最多次) → 來源原本的順序
    out.sort(key=lambda x: (x["source"] != "聽過的歌", x["source"] != "推測的原唱", x["cover"], -x.get("credit", 0)))
    for x in out:
        x["title"], x["artist"], x["line"] = to_trad(x["title"]), to_trad(x["artist"]), to_trad(x["line"])
    return out[:12]


def open_in_player(title, artist, where):
    """在 Spotify / YouTube Music 打開搜尋結果。"""
    import urllib.parse
    q = f"{title} {artist}".strip()
    if where == "youtube":
        webbrowser.open("https://music.youtube.com/search?q=" + urllib.parse.quote(q))
    else:
        try:
            os.startfile("spotify:search:" + urllib.parse.quote(q))
        except OSError:  # 沒裝 Spotify：開網頁版
            webbrowser.open("https://open.spotify.com/search/" + urllib.parse.quote(q))
AI = None    # ai_lyrics.AIEngine，在 poll_loop 開始時建立
SHARE = None  # share.Share：和朋友共享歌詞
CLOUD = None  # cloud_fix.CloudFix：雲端共用修正
CLOUD_UP = None  # cloud_fix.AlignUploader：對齊結果晚一點再送 (連按好幾下只送最後的)
ANCHORS = None  # auto_align.Anchors：原曲試聽片段 (伴奏自動對時用)


async def cloud_pick(fix, track, res):
    """大家選的歌詞版本 (很多人手動換成同一個)：抓那一份來用。自己手動選過的不換。"""
    ref = ((fix or {}).get("pick") or {}).get("ref")
    if not ref or res.get("override") or (res.get("ai") == "live"):
        return res
    r = await lyrics.fetch(ref)
    if not (r and r.get("lines")) or (res.get("synced") and not r.get("synced")):
        return res
    r = traditionalize({**r, "lines": clean_lines(r["lines"], track["title"], track["artist"])})
    if res.get("synced") and r.get("synced") and song_align.signature(res, res["lines"]) == song_align.signature(r, r["lines"]):
        return res  # 本來找到的就是這份
    print(f"[cloud] 用其他使用者選的版本 ({ref.get('source')}，{fix['pick'].get('n')} 人)", flush=True)
    return {**r, "cloud": True, **({"inst": True} if res.get("inst") else {})}


def cloud_align(fix, track, lyr):
    """大家對好的時間：這個版本、自己沒對齊過才套用。回傳有沒有改。"""
    al = (fix or {}).get("align")
    if not al or not lyr or not (lyr.get("align") or {}).get("sig") == al.get("sig"):
        return False
    if ALIGN.cloud(lyr, track, float(al["a"]), float(al["b"])):
        print(f"[cloud] 用其他使用者對好的時間 b={al['b']} ({al.get('n')} 人)", flush=True)
        return True
    return False
LOOP = None
clients: set[web.WebSocketResponse] = set()
stage_clients: set[web.WebSocketResponse] = set()  # 舞台頁面 (要即時音量)
singing_clients: set[web.WebSocketResponse] = set()  # 舞台 / OBS 歌詞畫面 (開著才算「今天唱了幾首」)
state = {"track": None, "lyrics": None, "sessions": []}
remote_clients: dict = {}  # 手機遙控的連線 → {"name": "iPhone", "at": 連上的時間}


async def broadcast(msg):
    data = json.dumps(msg, ensure_ascii=False)
    for ws in list(clients):
        try:
            await ws.send_str(data)
        except Exception:
            clients.discard(ws)
    if remote_clients:  # 手機只收它用得到的 (精簡過的狀態、歌詞、音量、點歌單)
        r = remote_msg(msg)
        if r is not None:
            rdata = json.dumps(r, ensure_ascii=False)
            for ws in list(remote_clients):
                try:
                    await ws.send_str(rdata)
                except Exception:
                    remote_clients.pop(ws, None)


async def fetch_lyrics(track):
    ready = lyrics.cache.get(Lyrics.key(track["title"], track["artist"])) or {}
    if not track.get("duration") and not ready.get("synced"):   # 已經準備好的歌不用等長度，馬上顯示
        # 播放器常常先給歌名、晚一點才給長度 (Spotify 換歌時也會)：長度要用來判斷短影片、挑對版本、跟各網站對照歌詞
        for _ in range(15):
            await asyncio.sleep(0.2)
            cur = state["track"]
            if not cur or cur["track_id"] != track["track_id"]:
                return
            if cur.get("duration"):
                track = cur
                break
    kind = media_kind(track)
    if kind == "short":
        print("[skip] short video:", track["title"], flush=True)
        if state["track"] and state["track"]["track_id"] == track["track_id"]:
            state["lyrics"] = {"track_id": track["track_id"], "source": None, "synced": False, "lines": [],
                               "kind": "short"}
            await broadcast({"type": "lyrics", **lyr_view(state["lyrics"])})
        return
    cq = asyncio.ensure_future(CLOUD.get(track["title"], track["artist"])) if CLOUD is not None else None
    shown = {}

    async def early(res):
        """各來源還在對照時先顯示找到的歌詞。這首還沒有歌詞才給 (重新找的時候不先換掉原本的)。"""
        cur = state["lyrics"]
        if not (state["track"] and state["track"]["track_id"] == track["track_id"]) or \
                (cur and cur.get("track_id") == track["track_id"] and cur.get("lines")):
            return
        state["lyrics"] = ALIGN.apply({"track_id": track["track_id"], **res}, track)
        shown["view"] = json.dumps(lyr_view(state["lyrics"]), ensure_ascii=False, sort_keys=True)
        await broadcast({"type": "lyrics", **lyr_view(state["lyrics"])})
    res, inst = await resolve_lyrics(track, kind, early)
    fix = None
    if cq is not None:
        if not cq.done() and res.get("synced") and not inst and not shown:  # 歌詞早就準備好了：先顯示，不用等雲端回答
            await early(res)
        try:
            fix = await cq
            if fix:
                res = await cloud_pick(fix, track, res)
        except Exception as e:
            print("[cloud]", repr(e)[:120], flush=True)
    if kind == "video" and not res.get("synced") and not res.get("override"):
        res = {**res, "kind": "video"}
    if state["track"] and state["track"]["track_id"] == track["track_id"]:
        state["lyrics"] = ALIGN.apply({"track_id": track["track_id"], **res}, track)
        cloud_align(fix, track, state["lyrics"])
        view = lyr_view(state["lyrics"])
        if shown.get("view") != json.dumps(view, ensure_ascii=False, sort_keys=True):  # 跟先顯示的一樣就不用再送 (畫面不會閃)
            if shown:
                print(f"[early] 對照後換成更好的版本 ({res.get('source')})", flush=True)
            await broadcast({"type": "lyrics", **view})
        await apply_intro(track["track_id"])  # 伴奏：片頭已經量好了就馬上套用
        if res.get("inst") and res.get("synced") and not res.get("ai"):
            asyncio.ensure_future(auto_align_task(track))
        asyncio.ensure_future(add_translation())
        if AI is not None:
            if res.get("ai") and res.get("heard", 1.0) < 0.95:  # 上次沒聽完整：這次繼續聽，補齊後更新
                AI.set_job(track, Lyrics.key(track["title"], track["artist"]),
                           [{"t": None, "text": l["text"]} for l in res["lines"]] if res.get("ai") == "aligned" else None,
                           improve=True)
            elif res.get("synced") or res.get("override") or res.get("ai") or kind != "music" or inst:  # 伴奏沒有人聲，AI 聽不出來
                AI.set_job(None)
            else:  # 沒有同步歌詞 → AI 接手 (有純文字歌詞就只對時)
                AI.set_job(track, Lyrics.key(track["title"], track["artist"]),
                           [{"t": None, "text": l["text"], **({"tr": l["tr"]} if l.get("tr") else {})}
                            for l in res["lines"] if l["text"].strip()] or None)


TRANSLATOR = None  # translate.Translator：機器翻譯 + 存檔
STATS = None  # cards.ListenStats：今天聽了什麼 (膠囊的卡片)


def _translator():
    global TRANSLATOR
    if TRANSLATOR is None:
        import translate
        TRANSLATOR = translate.Translator(DATA / "translations.json", lambda: config["translate"])
    return TRANSLATOR


def schedule_translation():
    """歌詞好了 / 翻譯設定改了：在背景補翻譯。哪個執行緒呼叫都可以。"""
    if LOOP is not None:
        LOOP.call_soon_threadsafe(lambda: asyncio.ensure_future(add_translation()))


_tr_running = {"id": None}


async def add_translation():
    """幫現在這份歌詞補上翻譯：
    1. 翻成中文時：歌詞本身有網友翻譯就用；沒有就去網易雲 / QQ 找同一首歌的網友翻譯
    2. 還是沒有 (或要翻成別的語言)：機器翻譯 (翻過的歌會存起來，不再送出去)
    歌本身就是那個語言 (中文歌翻中文) 就不翻。"""
    lyr = state.get("lyrics")
    t = state.get("track")
    if not lyr or not t or lyr.get("track_id") != t.get("track_id") or not show_tr():
        return
    run = object()
    _tr_running["id"] = run
    if lyr.pop("tr_ready", None) == tr_kind():  # 上一首還在播的時候就翻好了
        lyr["lines"] = [dict(l) for l in lyr["lines"]]
        return
    got = await fill_translation(lyr, t)
    if got is None or _tr_running["id"] is not run:
        return  # 這段時間又開始了新的翻譯 (換歌 / 改設定)：以新的為準
    lyr["tr_src"], lyr["tr_note"] = got
    if state.get("lyrics") is lyr:
        await broadcast({"type": "lyrics", **lyr_view(lyr)})


def tr_kind():
    tc = config["translate"]
    return [tc.get("lang") or "zh-TW", bool(tc.get("machine", True)), tc.get("provider")]


async def fill_translation(lyr, t):
    """把翻譯填進 lyr 的每一句 (直接改)。回傳 (翻譯來源, 提醒)；句子太少不用翻 → None。"""
    lines = lyr.get("lines") or []
    text_lines = [l for l in lines if (l.get("text") or "").strip()]
    if len(text_lines) < 2:
        return None
    import translate as T
    tc = config["translate"]
    target = tc.get("lang") or "zh-TW"
    key = Lyrics.key(t["title"], t["artist"])
    for l in lines:  # 歌詞本身帶的網友翻譯先備份 (換語言再換回來還在)
        if l.get("tr") and "tr_h" not in l:
            l["tr_h"] = l["tr"]
        l.pop("tr", None)
    src, note = None, ""

    def coverage():
        return sum(1 for l in text_lines if l.get("tr")) / len(text_lines)
    sl = T.song_lang(text_lines)
    if not T.same_language(sl, target):
        if target == "zh-TW":
            if sum(1 for l in text_lines if l.get("tr_h")) / len(text_lines) >= 0.4:
                for l in text_lines:
                    if l.get("tr_h"):
                        l["tr"] = l["tr_h"]
                so = lyr.get("source") or ""
                src = f"{so}網友翻譯" if so in (SOURCES["netease"], SOURCES["qq"]) else "歌詞附的翻譯"
            else:
                try:
                    m, who = await lyrics.human_translation(t["title"], t["artist"], t.get("duration") or 0, text_lines)
                except Exception as e:
                    print("[human-tr]", repr(e), flush=True)
                    m, who = None, None
                if m:
                    for l in text_lines:
                        tr = m.get(_norm(l["text"]))
                        if tr and _norm(tr) != _norm(l["text"]):
                            l["tr"] = tr
                    src = f"{who}網友翻譯"
        if coverage() < 0.9 and tc.get("machine", True):  # 網友翻譯缺了幾句：缺的用機器翻譯補齊
            TR = _translator()
            hit = TR.cached(key, target)
            try:
                todo = [l["text"].strip() for l in text_lines if not l.get("tr")]
                mp, prov = (dict(hit["map"]), hit.get("by")) if hit else ({}, None)
                missing = [x for x in todo if x not in mp]
                if missing:  # 存檔裡沒有的句子才送出去
                    got, prov2 = await TR.translate(await lyrics.session(), missing, target)
                    mp.update(got)
                    for x in missing:
                        mp.setdefault(x, "")  # 翻不出來 (例如 oh oh oh)：記成空的，下次不再送
                    prov = prov or prov2
                    TR.remember(key, target, mp, prov)
                import html as _html
                n_machine = 0
                for l in text_lines:
                    if not l.get("tr") and mp.get(l["text"].strip()):
                        l["tr"] = _html.unescape(mp[l["text"].strip()])
                        n_machine += 1
                if n_machine:
                    name = "機器翻譯 (DeepL)" if prov == "deepl" else "機器翻譯"
                    src = f"{src}＋{name}" if src else name
            except T.QuotaError as e:
                note = str(e)
            except Exception as e:
                print("[translate]", repr(e), flush=True)
                note = "機器翻譯暫時連不上"
    return src, note


# ───────────────── 下一首先準備好 ─────────────────
SPOT = None  # nextup.SpotifyQueue：使用者連接了 Spotify 才知道下一首是什麼


async def prepare_song(it):
    """趁上一首還在播，把這首的歌詞、大家的修正、翻譯都找好放在記憶體裡。回傳有沒有同步歌詞。"""
    track = {**it, "track_id": None, "source": "Spotify"}
    jobs = [resolve_lyrics(track, "music")]
    if CLOUD is not None:
        jobs.append(CLOUD.get(it["title"], it["artist"]))
    res = (await asyncio.gather(*jobs, return_exceptions=True))[0]
    if isinstance(res, BaseException):
        raise res
    k = Lyrics.key(it["title"], it["artist"])
    hit = lyrics.cache.get(k)
    if hit and hit.get("synced") and show_tr() and hit.get("tr_ready") != tr_kind():
        ready = {**hit, "lines": [dict(l) for l in hit["lines"]]}
        kind = tr_kind()
        got = await fill_translation(ready, it)
        if got is not None and not got[1] and lyrics.cache.get(k) is hit:
            lyrics.cache[k] = {**ready, "tr_src": got[0], "tr_note": "", "tr_ready": kind}
    return bool(res[0].get("synced"))


async def prepare_art(it, app):
    """下一首的封面也先抓好：換歌時主視窗、膠囊馬上有圖。回傳它在封面快取裡的代號。"""
    tid = f"{app}|{it['title']}|{it['artist']}"   # 跟 Media.snapshot 的 track_id 一樣的寫法
    if tid not in media.art and it.get("art"):
        try:
            http = await lyrics.session()
            async with http.get(it["art"], allow_redirects=False) as r:
                data = await r.content.read(3_000_000) if r.status == 200 else b""
            if data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or data[8:12] == b"WEBP":
                media.set_art(tid, data)
        except Exception as e:
            print("[next] 封面", type(e).__name__, flush=True)
    return tid


def next_view():
    """接下來那首 (換歌接力用)；不知道、或已經換歌了 → None。"""
    n, t = runtime.get("next"), state["track"]
    if not n or not t or n["for"] != t["track_id"] or n["track_id"] not in media.art:
        return None
    return {"track_id": n["track_id"], "title": n["title"], "artist": n["artist"], "has_art": True,
            "art_v": media.art_v.get(n["track_id"], 0), "accent": media.accent.get(n["track_id"])}


async def prefetch_loop():
    """每首歌問 Spotify 兩次接下來播什麼：這首的歌詞找好之後一次；快播完時再一次 (中間可能改了待播清單)。"""
    tid, at, asked, done = None, 0.0, 0, {}
    while True:
        await asyncio.sleep(1)
        try:
            t = state["track"]
            if SPOT is None or SPOT.status != "on" or not t or t.get("source") != "Spotify" or not t.get("playing"):
                continue
            nowt = time.monotonic()
            if t["track_id"] != tid:
                tid, at, asked = t["track_id"], nowt, 0
            left = (t.get("duration") or 0) - now_pos()
            settled = nowt - at > 12 or (nowt - at > 3 and (state["lyrics"] or {}).get("track_id") == tid)
            if not ((asked == 0 and settled) or (asked == 1 and 0 < left < 30)):
                continue
            asked += 1
            items = await SPOT.upcoming(t["title"], t["artist"])
            nxt = None
            if items and items[0].get("first"):
                nid = await prepare_art(items[0], t.get("app") or "")
                nxt = {"for": tid, "track_id": nid, "title": items[0]["title"], "artist": items[0]["artist"]}
            runtime["next"] = nxt
            for it in items:
                k = Lyrics.key(it["title"], it["artist"])
                if nowt - done.get(k, -1e9) < 1800 and (k in lyrics.cache or k in lyrics.overrides):
                    continue
                if len(done) > 200:
                    done.clear()
                done[k] = nowt
                ok = await prepare_song(it)
                print(f"[next] 先準備好：{it['title']} - {it['artist']}" + ("" if ok else " (沒有同步歌詞)"), flush=True)
        except Exception as e:
            print("[next]", repr(e)[:160], flush=True)


def inst_pairs(t):
    """伴奏影片的標題常把原唱寫在歌名旁邊：「マリーゴールド / あいみょん」「新時代 - Ado」→ [(歌名, 原唱), (反過來)]。"""
    parts = re.split(r"\s+[/／]\s+|\s+[-–—]\s+|\s*／\s*", t or "", maxsplit=1)
    if len(parts) != 2 or not all(p.strip() for p in parts):
        return []
    a, b = parts[0].strip(), parts[1].strip()
    return [(a, b), (b, a)]


async def resolve_lyrics(track, kind="music", early=None):
    """找這首歌的歌詞 (不廣播)：回傳 (結果, 是不是伴奏版的原曲歌名)。測試也直接呼叫這個。
    early：一般的歌找到同步歌詞時先叫一次 (見 Lyrics.find)；伴奏、翻唱這些要再加工的不先給。"""
    inst = inst_title(track)
    ov = lyrics.overrides.get(lyrics.key(track["title"], track["artist"]))
    if inst and ov:  # 伴奏版手動選過的歌詞 (存的是播放器上的歌名)
        return {**ov, "override": True, "inst": True}, inst
    res = None
    for tt, aa in inst_pairs(inst) if inst else []:
        # 伴奏影片的「歌手」是上傳的頻道，標題裡寫的才是原唱：用標題裡的歌名 + 原唱找
        r = await lyrics.find(tt, aa, track["album"], track["duration"])
        if r.get("synced"):
            print(f"[inst] {track['title']} → {tt} / {aa}", flush=True)
            res, inst = {**r, "inst_pair": [tt, aa]}, tt
            break
    if res is None:
        # 一般影片：歌手 (頻道) 也要對得上才算，避免標題剛好跟某首歌同名
        res = await lyrics.find(inst or track["title"], track["artist"], track["album"], track["duration"],
                                need_artist=(kind == "video"), early=None if inst else early)
    cover = None if inst else cover_base(track["title"])
    if cover and not res.get("synced") and not res.get("override"):
        # 翻唱 / 女聲版 / 0.8x…：歌手常是翻唱的人，長度也可能不同 → 用原唱的版本，按比例調時間
        singer = orig_singer(track["title"])[1]
        dur = track.get("duration") or 0
        alt = await inst_scaled(cover, singer or track["artist"], dur) if dur else None
        if alt is None:
            alt = await lyrics.find(cover, singer or "", track["album"], dur if not singer else 0)
        if alt and alt.get("synced"):
            res = {**alt, "cover": True}
    if inst and not res.get("synced") and not res.get("override") and track["artist"]:
        # 伴奏 / 鋼琴版的「歌手」常是演奏者 (例如 Jesse T 彈的〈紅色高跟鞋〉)，不是原唱：不帶歌手再用歌名找一次
        # (長度仍要差不多，避免拿到別首同名歌)
        # 先挑「原唱」(搜尋結果裡被提到最多次的歌手)，翻奏長度跟原曲不同就按比例調整時間。
        # 不能只看長度：同名的別首歌長度剛好差不多就會配錯 (Way Back Home 配到同名的中文歌)
        singer = orig_singer(track["title"])[1]  # 標題寫了原唱就用原唱找
        alt = None
        for tt, aa in ([] if singer else inst_pairs(inst))[:1]:  # 「歌名 / 原唱」
            alt = await inst_scaled(tt, aa, track.get("duration") or 0)
            if alt:
                inst = tt
        if alt is None:
            alt = await inst_scaled(inst, singer or track["artist"], track.get("duration") or 0)
        if alt is None and not track.get("duration"):
            alt = await lyrics.find(inst, "", track["album"], 0)
        if alt and alt.get("synced"):
            res = alt
    if inst:
        res = {**res, "inst": True}  # 伴奏版：顯示的是原曲的歌詞
    return res, inst


async def inst_scaled(title, artist, dur):
    """不限長度找原曲的同步歌詞，按長度比例縮放時間 (只在比例合理時：0.7～1.45 倍)。"""
    if not dur:
        return None
    for a in ([artist, ""] if artist else [""]):
        try:
            cands = lyrics.rank(await lyrics.search(title, a, duration=None), title, a, None)
        except Exception as e:
            print("[inst]", repr(e), flush=True)
            return None
        # 不帶歌手時，優先選「原唱」：搜尋結果裡版本最多的那位歌手 (翻唱、Live、伴奏版排後面)
        tn = _fnorm(title)

        def core(name):  # 「米津玄師 (よねづ けんし)」「米津玄師  MV「Lemon」」→ 米津玄師
            return _fnorm(re.split(r"\s{2,}|\s*[\(（\[【「/]|\s+(?:mv|feat\.?|ft\.?)\b", name or "", flags=re.I)[0])
        texts = [_fnorm((c.get("artist") or "") + " " + (c.get("title") or "")) for c in cands]

        def fame(c):  # 這位歌手在所有結果裡被提到幾次 (翻唱的標題也常寫「翻自 米津玄師」)
            k = core(c.get("artist"))
            if len(k) < 2 or k in tn or tn in k:
                return 0  # 歌手名字跟歌名一樣 (例如樂團 LemON)：不算
            return sum(k in x for x in texts)
        alt_v = lambda c: any(w in (c.get("title") or "").lower() for w in _COVER_WORDS)  # noqa: E731
        import math
        near = lambda c: abs(math.log(dur / c["duration"])) if c.get("duration") else 9  # noqa: E731  同一位歌手的幾個版本：挑長度最接近的
        cands = sorted(cands, key=lambda c: (alt_v(c), -fame(c), near(c)))
        for c in cands[:6]:
            od = c.get("duration") or 0
            if not od or not 0.7 <= dur / od <= 1.45:
                continue
            r = await lyrics.fetch(c)
            if not (r and r["synced"] and r["lines"]):
                continue
            # 長度只差一點 (伴奏前面多了片頭、後面多了結尾)：速度其實一樣，不要拉長 (拉長會讓前面差好幾秒)；
            # 片頭多長由播放時聽聲音來抓 (watch_intro)。差很多才是真的改了速度，按比例調。
            k = 1.0 if abs(dur - od) <= max(15.0, od * 0.08) else dur / od
            lines = clean_lines(scale_lines(r["lines"], k) if k != 1.0 else r["lines"], title, artist)
            print(f"[inst] {title}: 用 {c.get('artist')} 的原曲歌詞，時間 ×{k:.2f} ({od:.0f}s → {dur:.0f}s)", flush=True)
            return traditionalize({**r, "lines": lines, **({"scaled": round(k, 3)} if k != 1.0 else {})})
    return None


def on_ai_update(track_id, key, result, live):
    """AI 執行緒呼叫：轉回 asyncio 執行緒廣播。"""
    if LOOP is not None:
        LOOP.call_soon_threadsafe(lambda: asyncio.ensure_future(_ai_push(track_id, key, result, live)))


def apply_est(cur, result):
    """把估計的時間填進目前這份歌詞。句數對不起來 (已經換成別份歌詞) 就不動。"""
    lines = [l for l in cur.get("lines") or [] if (l.get("text") or "").strip()]
    if not lines or len(lines) != len(result["lines"]):
        return False
    for l, new in zip(lines, result["lines"]):
        l["t"] = new["t"]
    cur["lines"] = lines
    cur.update(ai="live", est=True, synced=True)
    return True


async def _ai_push(track_id, key, result, live):
    if not live:
        lyrics.cache.pop(key, None)
        if SHARE is not None and result.get("synced") and result.get("lines"):
            title, _, artist = key.partition("\u0000")
            t0 = state["track"] or {}
            dur = t0.get("duration") if (t0.get("title"), t0.get("artist")) == (title, artist) else 0
            asyncio.ensure_future(asyncio.to_thread(SHARE.put, title, artist, dur, result,
                                                    "aligned" if result.get("ai") == "aligned" else "transcribed"))
    t = state["track"]
    if not t or t["track_id"] != track_id:
        return
    cur = state["lyrics"] or {}
    if cur.get("override") or (cur.get("synced") and not cur.get("ai")):
        return  # 已經有真的歌詞或手動指定，不蓋掉
    if live and not result["lines"] and cur.get("lines"):
        return
    if result.get("est"):  # 歌詞還是原本那份 (來源、翻譯都留著，正在補的翻譯也不會斷)，只填上時間
        if apply_est(cur, result):
            await broadcast({"type": "lyrics", **lyr_view(cur)})
        return
    state["lyrics"] = {"track_id": track_id, **traditionalize({**result, "lines": [dict(l) for l in result["lines"]]})}
    if not live:
        asyncio.ensure_future(add_translation())
    await broadcast({"type": "lyrics", **lyr_view(state["lyrics"])})


class PlaybackClock:
    """比 Windows 媒體資訊更穩的播放時鐘。

    Spotify 有時候回報錯的東西：
      ・明明還在播，卻說「暫停」→ 歌詞停住
      ・說「播放中」，位置卻一直是同一個數字 (一直「更新」同一個值) → 歌詞停住
    所以同時看播放器有沒有真的發出聲音 (音量表)：有聲音就當作在播，時間自己往前推；
    播放器一回報新的位置 (正常每幾秒一次、或是拖了進度條) 就馬上對齊。"""

    def __init__(self):
        self.key = None
        self.anchor = self.at = self.raw = 0.0
        self.rep_playing = self.playing = False
        self.loud = self.quiet = 0
        self.meter_at = 0.0

    def audio(self, app, now):
        """播放器有沒有在出聲 (連續兩次有聲音才算，避免誤判)。"""
        a = (app or "").lower()
        if any(b in a for b in ("chrome", "msedge", "edge", "firefox", "308046b0af4a39cb", "brave", "opera", "vivaldi")):
            return False  # 瀏覽器的聲音是整個瀏覽器一起算 (別的分頁在播影片也算)，不能用來判斷音樂有沒有在播
        if now - self.meter_at >= 0.4:
            self.meter_at = now
            try:
                import audio_ctl
                pk = audio_ctl.peak(app)
            except Exception:
                pk = None
            if pk is None:
                self.loud = self.quiet = 0
            elif pk > 0.003:
                self.loud, self.quiet = self.loud + 1, 0
            else:
                self.loud, self.quiet = 0, self.quiet + 1
        return self.loud >= 2

    def update(self, cur):
        now = time.monotonic()
        tid, raw, rep_pos, rep_playing = cur["track_id"], cur["_raw"], cur["position"], cur["playing"]
        sounding = self.audio(cur["app"], now)
        if tid != self.key:  # 換歌：直接相信回報
            self.key, self.anchor, self.at, self.raw = tid, rep_pos, now, raw
            self.rep_playing = self.playing = rep_playing
            return rep_pos, rep_playing
        est = self.anchor + ((now - self.at) if self.playing else 0.0)
        playing = rep_playing or sounding
        moved = abs(raw - self.raw) > 0.05
        # 只有「暫停 / 播放」狀態變了、位置數字沒變：如果本來就聽得到聲音 (我們已經當它在播)，那個位置是舊的，不要跳回去
        flipped = rep_playing != self.rep_playing and not (sounding and self.playing)
        new_info = moved or flipped
        self.raw, self.rep_playing = raw, rep_playing
        if new_info:
            if rep_playing or not sounding:
                self.anchor, self.at = rep_pos, now        # 正常更新、拖進度條、真的暫停
            elif abs(raw - est) > 2.5:
                self.anchor, self.at = raw, now            # 說暫停但還有聲音，而且位置跳了：拖過進度條
            else:
                self.anchor, self.at = est, now            # 說暫停但還有聲音：照自己的時間繼續走
        elif playing != self.playing:
            self.anchor, self.at = est, now
        self.playing = playing
        pos = self.anchor + ((now - self.at) if playing else 0.0)
        if cur["duration"] > 0:
            pos = max(0.0, min(pos, cur["duration"]))
        return pos, playing


clock = PlaybackClock()


def init_nextup():
    global SPOT
    import nextup
    try:
        lyrics.store = nextup.LyricStore(DATA / "lyrics_store.db", VERSION)
    except Exception as e:
        print("[store] disabled:", repr(e), flush=True)
    try:
        SPOT = nextup.SpotifyQueue(DATA / "spotify.bin", PORT, lyrics.session)
        runtime["prefetch"] = asyncio.create_task(prefetch_loop())
    except Exception as e:
        print("[spotify] disabled:", repr(e), flush=True)


async def poll_loop():
    global AI, LOOP
    await media.init()
    LOOP = asyncio.get_running_loop()
    LOOP.set_exception_handler(diag.asyncio_handler)
    init_queue()
    init_nextup()
    volume_engine()
    await remote_apply()  # 手機遙控 (設定裡開著才會開)
    start_chat()
    try:
        import ai_lyrics
        AI = ai_lyrics.AIEngine(state, config, on_ai_update, _norm, DATA / "ai_lyrics.json")
    except Exception as e:
        print("[ai] disabled:", repr(e))
    last_id = None
    while True:
        try:
            sessions = await media.snapshot()
            cur = media.pick(sessions)
            state["sessions"] = [
                {k: s[k] for k in ("app", "source", "title", "artist", "playing")} for s in sessions
            ]
            media.current = cur["_session"] if cur else None
            if cur:
                cur["position"], cur["playing"] = clock.update(cur)
                await media.load_art(cur)
                track = {k: v for k, v in cur.items() if not k.startswith("_")}
                track["has_art"] = cur["track_id"] in media.art
                track["art_v"] = media.art_v.get(cur["track_id"], 0)
                track["accent"] = media.accent.get(cur["track_id"])
                track["ts"] = time.time()
                state["track"] = track
                # 最近播過的歌 (沒在播歌時，主視窗顯示成卡片)
                rec = runtime.setdefault("recent", [])
                key = (track.get("title"), track.get("artist"))
                rec[:] = [r for r in rec if (r["title"], r["artist"]) != key]
                rec.insert(0, {"title": track.get("title"), "artist": track.get("artist"), "source": track.get("source"),
                               "track_id": track.get("track_id"), "has_art": bool(track.get("has_art"))})
                del rec[8:]
                if cur["track_id"] != last_id:
                    last_id = cur["track_id"]
                    if CLOUD_UP is not None:
                        asyncio.ensure_future(CLOUD_UP.flush(last_id))  # 上一首對齊的結果馬上送出
                    print("[track]", cur["source"], cur["title"], "-", cur["artist"], "playing" if cur["playing"] else "paused", flush=True)
                    state["lyrics"] = None
                    if AI is not None:
                        AI.set_job(None)  # 上一首交給 AI 精修
                    await broadcast({"type": "lyrics", "track_id": last_id, "loading": True, "lines": []})
                    asyncio.create_task(fetch_lyrics(track))
                    if inst_title(track):  # 伴奏：量片頭有多長
                        asyncio.create_task(watch_intro(track))
            else:
                state["track"] = None
                last_id = None
            if STATS is not None:
                nowt = time.time()
                STATS.tick(state["track"], bool(state["track"] and state["track"].get("playing")), nowt - runtime.get("stats_at", nowt))
                runtime["stats_at"] = nowt
            if QUEUE is not None:
                try:
                    QUEUE.on_track(state["track"], singing=bool(singing_clients))
                except Exception as e:
                    print("[queue]", repr(e), flush=True)
            if VOL_ENGINE is not None and VOL_ENGINE.level is not None:
                VOL["level"] = VOL_ENGINE.level
            await broadcast({"type": "state", "track": state["track"], "sessions": state["sessions"],
                             "volume": volume_info(), "queue": QUEUE.snapshot() if QUEUE else None,
                             "recent": runtime.get("recent", []),
                             "pinned": media.pinned, "config": public_config(), "unlocked": runtime["unlocked"],
                             "chat": CHAT.status if CHAT else "off",
                             "autostart": get_autostart(), "can_autostart": FROZEN, "version": VERSION,
                             "mica": MICA_OK, "last_unclean": diag.state["last_unclean"],
                             "hotkeys_failed": hotkeys_failed(), "hotkeys_table": hotkeys_table(), "monitors": monitor_list(),
                             "folia": runtime["folia"].status if runtime.get("folia") else None,
                             "spotify": SPOT.view() if SPOT is not None else None,
                             "next": next_view(),
                             "ai": AI.status if AI is not None else None})
        except Exception as e:
            print("[poll]", e)
        await asyncio.sleep(POLL_INTERVAL)


async def ws_handler(request):
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(request)
    clients.add(ws)
    if state["lyrics"]:
        await ws.send_str(json.dumps({"type": "lyrics", **lyr_view(state["lyrics"])}, ensure_ascii=False))
    await ws.send_str(json.dumps(devices_msg(), ensure_ascii=False))
    await ws.send_str(json.dumps(PERF, ensure_ascii=False))
    if config.get("stage_live"):  # OBS 的舞台畫面一連上就換成舞台目前的效果
        await ws.send_str(json.dumps({"type": "stage_opt", "opt": config["stage_live"]}, ensure_ascii=False))
    if UPDATE.get("available") or UPDATE.get("whatsnew"):
        await ws.send_str(json.dumps(update_msg(), ensure_ascii=False))
    async for msg in ws:
        try:
            await handle_msg(json.loads(msg.data), ws)
        except Exception:
            pass
    clients.discard(ws)
    stage_clients.discard(ws)
    singing_clients.discard(ws)
    return ws


async def handle_msg(d, ws):
    """一則 /ws 訊息 (主視窗、設定、舞台、OBS；手機遙控挑其中幾種轉過來)。"""
    if d.get("type") == "stage_opt" and isinstance(d.get("opt"), dict):
        # 舞台換了效果 / 背景 / 字體…：記下來並告訴 OBS 的舞台畫面，OBS 即時跟著換，不用重新複製網址
        o = {k: v for k, v in d["opt"].items() if isinstance(k, str) and isinstance(v, (str, int, float, bool))}
        if o != config.get("stage_live"):
            config["stage_live"] = o
            save_config()
            await broadcast({"type": "stage_opt", "opt": o})
        return
    if d.get("type") == "hello":
        print("[page]", d, flush=True)
        if d.get("app"):  # 打開主視窗時：超過 10 分鐘沒檢查就再看一次有沒有新版
            asyncio.create_task(check_update(min_gap=600))
        if d.get("stage") or d.get("viz"):  # 舞台頁面、主視窗 (歌詞跟著節拍呼吸)：要即時音量
            stage_clients.add(ws)
        if d.get("stage"):
            singing_clients.add(ws)
    elif d.get("type") == "pin":
        media.pinned = d.get("app") or None
    elif d.get("type") == "offset":
        config["offset"] = round(float(d["value"]), 2)
        config_changed()
    elif d.get("type") == "align":  # 按一下對齊 (pos = 那個畫面上的播放位置；i = 點的是哪一句)
        op = d.get("op") or "tap"
        await align_cmd(op if op in ("tap", "nudge", "reset") else "tap",
                        pos=float(d["pos"]) if d.get("pos") is not None else None,
                        index=int(d["i"]) if d.get("i") is not None else None,
                        delta=max(-5.0, min(5.0, float(d.get("d") or 0))), by=str(d.get("by") or "app")[:12])
    elif d.get("type") == "overlay":
        patch = {k: v for k, v in (d.get("patch") or {}).items() if k in config["overlay"]}
        config["overlay"].update(patch)
        config_changed()
        if "show_translation" in patch and state["lyrics"]:
            await broadcast({"type": "lyrics", **lyr_view(state["lyrics"])})
            if patch["show_translation"]:
                asyncio.ensure_future(add_translation())
    elif d.get("type") == "background":
        patch = {k: v for k, v in (d.get("patch") or {}).items() if k in config["background"] and k != "image"}
        config["background"].update(patch)
        config_changed()
        if "mode" in patch:
            await asyncio.get_running_loop().run_in_executor(None, apply_window_style)
            if settings_window is not None:
                await asyncio.get_running_loop().run_in_executor(None, apply_window_style, settings_window)
    elif d.get("type") == "font":
        config["font"] = str(d.get("value") or "")
        config_changed()
    elif d.get("type") == "autostart":
        set_autostart(bool(d.get("value")))
    elif d.get("type") == "unlock":
        runtime["unlocked"] = bool(d.get("value"))
        runtime["cfg_version"] += 1
    elif d.get("type") == "seek" and media.current is not None:
        await media.current.try_change_playback_position_async(int(float(d["t"]) * 10_000_000))
    elif d.get("type") in ("next", "prev") and media.current is not None:  # 主視窗的上一首 / 下一首
        if d["type"] == "next":
            await media.current.try_skip_next_async()
        else:
            await media.current.try_skip_previous_async()
    elif d.get("type") == "toggle" and media.current is not None:
        await media.current.try_toggle_play_pause_async()
    elif d.get("type") == "notch":
        to_notch() if d.get("value") else set_notch(False)
    elif d.get("type") == "devices":  # 裝置頁的操作
        svc = runtime.get("devices")
        act = d.get("action")
        if svc is not None:
            if act == "refresh":
                svc.refresh()
            elif act == "hide":
                svc.set_hidden(str(d.get("id")), bool(d.get("value")))
            elif act == "low":
                svc.set_low(int(d.get("value") or 15))
            elif act == "tray":
                config.setdefault("devices", {})["tray"] = bool(d.get("value"))
                save_config()
                if runtime.get("tray_devices"):
                    runtime["tray_devices"].sync()
                await broadcast(devices_msg())
            elif act == "enabled":
                set_option("battery", bool(d.get("value")))
                svc.refresh()
                await broadcast(devices_msg())
    elif d.get("type") == "notch_card" and d.get("key") in config["notch_cards"]:
        config["notch_cards"][d["key"]] = bool(d.get("value"))
        save_config()
    elif d.get("type") == "weather_alerts":
        config["weather_alerts"] = bool(d.get("value"))
        save_config()
    elif d.get("type") == "weather_city":  # 天氣頁的城市 (空白 = 清掉)
        name = str(d.get("name") or "").strip()
        if not name:
            config["weather"] = {}
            save_config()
            await ws.send_json({"type": "weather_city", "ok": True, "name": ""})
        else:
            import cards
            g = await asyncio.to_thread(cards.geocode, name)
            if g:
                config["weather"] = g
                save_config()
                if runtime.get("weather"):
                    runtime["weather"].want()
            await ws.send_json({"type": "weather_city", "ok": bool(g), "name": g["name"] if g else "",
                                "where": g["where"] if g else "",
                                "error": "" if g else f"找不到「{name}」，試試城市的中文或英文全名"})
    elif d.get("type") == "tour_done":  # 新手導覽看完 / 略過
        config["tour_done"] = bool(d.get("value", True))
        save_config()
    elif d.get("type") == "update":  # 更新：檢查 / 安裝 / 看過新功能了
        act = d.get("action")
        if act == "check":
            asyncio.create_task(check_update(force=True))
        elif act == "install":
            asyncio.create_task(install_update())
        elif act == "seen":
            config["seen_version"] = VERSION
            save_config()
            UPDATE["whatsnew"] = None
        elif act == "auto":
            config["auto_update"] = bool(d.get("value"))
            save_config()
    elif d.get("type") == "auto_pause" and d.get("key") in ("lock", "unplug", "resume"):
        config["auto_pause"][d["key"]] = bool(d.get("value"))
        save_config()
    elif d.get("type") == "theme" and d.get("value") in ('night', 'dawn', 'mono', 'neon', 'paper', 'oasis', 'crimson', 'cassette', 'vapor', 'ocean', 'sakura', 'matcha'):
        config["theme"] = d["value"]
        save_config()
        for w in (window, settings_window):
            if w is not None:
                threading.Thread(target=apply_window_style, args=(w,), daemon=True).start()
    elif d.get("type") == "ui_zoom":
        config["ui_zoom"] = max(70, min(200, int(d.get("value") or 100)))
        save_config()
        for w in (window, settings_window):
            if w is not None:
                apply_zoom(w)
    elif d.get("type") == "chat":
        for k in ("channel", "bot", "commands"):
            if k in d:
                config["chat"][k] = str(d.get(k) or "").strip()[:200]
        if d.get("token") is not None and d.get("token") != "":
            config["chat"]["token"] = str(d["token"]).strip()[:200]
        if d.get("clear_token"):
            config["chat"]["token"] = ""
        save_config()
        start_chat()
    elif d.get("type") == "share":
        if "name" in d:
            config["share"]["name"] = str(d.get("name") or "")[:20]
        if "folder" in d:
            config["share"]["folder"] = str(d.get("folder") or "")
        save_config()
        if d.get("folder"):
            n = await asyncio.to_thread(share_everything)
            total = await asyncio.to_thread(SHARE.count) if SHARE else 0
            await ws.send_str(json.dumps({"type": "share_status", "added": n, "total": total}, ensure_ascii=False))
    elif d.get("type") == "wallpaper":
        if "monitor" in d:
            config["wallpaper"]["monitor"] = str(d.get("monitor") or "primary")
        if "enabled" in d:
            config["wallpaper"]["enabled"] = bool(d.get("enabled"))
        save_config()
        threading.Thread(target=sync_wallpaper, daemon=True).start()
    elif d.get("type") == "notch_opt" and d.get("key") in config["notch_opts"]:
        set_option(d["key"], bool(d.get("value")))
    elif d.get("type") == "game":
        if "enabled" in d:
            config["game"]["enabled"] = bool(d["enabled"])
        if d.get("notch") in ("show", "alerts", "hide"):
            config["game"]["notch"] = d["notch"]
        save_config()
    elif d.get("type") == "lyr_style" and d.get("value") in ('flow', 'clear', 'center', 'spot', 'karaoke', 'type', 'pop', 'space'):
        config["lyr_style"] = d["value"]
        config_changed()
    elif d.get("type") == "accent":
        config["accent"] = clean_accent(d)
        config_changed()
    elif d.get("type") in ("cover_accent", "ui_sound", "time_tint"):
        config[d["type"]] = bool(d.get("value"))
        config_changed()
    elif d.get("type") == "ui_look" and d.get("value") in LOOKS:
        config["ui_look"] = d["value"]
        config_changed()
    elif d.get("type") == "layout" and d.get("value") in ('classic', 'mirror', 'center', 'immersive', 'vinyl', 'deck', 'bento', 'editorial', 'stack', 'sidebar', 'sheet'):
        config["layout"] = d["value"]
        config_changed()
    elif d.get("type") == "cloud":
        config.setdefault("cloud", {})["enabled"] = bool(d.get("value"))
        save_config()
    elif d.get("type") == "net_alert":
        config["net_alert"] = bool(d.get("value"))
        save_config()
    elif d.get("type") == "jp_reading" and d.get("value") in ("off", "furigana", "hiragana", "romaji"):
        config["jp_reading"] = d["value"]
        save_config()
        if state["lyrics"]:
            await broadcast({"type": "lyrics", **lyr_view(state["lyrics"])})
    elif d.get("type") == "translate":
        tc = config["translate"]
        for k, v in (d.get("patch") or {}).items():
            if k == "lang" and v in ("zh-TW", "en", "ja", "ko", "es", "fr", "de", "th", "vi", "id"):
                tc[k] = v
            elif k == "machine":
                tc[k] = bool(v)
            elif k == "provider" and v in ("mymemory", "deepl"):
                tc[k] = v
            elif k in ("deepl_key", "email"):
                tc[k] = str(v or "").strip()[:200]
        save_config()
        if TRANSLATOR is not None:
            TRANSLATOR.quota_until = 0  # 換了服務 / 金鑰：重新試
        asyncio.ensure_future(add_translation())
    elif d.get("type") == "ko_reading" and d.get("value") in ("off", "romaji"):
        config["ko_reading"] = d["value"]
        save_config()
        if state["lyrics"]:
            await broadcast({"type": "lyrics", **lyr_view(state["lyrics"])})
    elif d.get("type") == "notch_style":
        ns = config.setdefault("notch_style", {"shape": "island", "color": "black"})
        if d.get("shape") in ("island", "float", "bar"):
            ns["shape"] = d["shape"]
        if d.get("color") in ("black", "album", "theme"):
            ns["color"] = d["color"]
        if d.get("hover") in ("smart", "fast", "click"):
            ns["hover"] = d["hover"]
        save_config()
    elif d.get("type") == "notch_set":  # 設定裡的膠囊開關 (不會把主視窗收起來)
        set_notch(bool(d.get("value")))
    elif d.get("type") == "notch_monitor":
        config["notch_monitor"] = str(d.get("value") or "primary")
        save_config()
    elif d.get("type") == "taskbar_progress":
        config["taskbar_progress"] = bool(d.get("value"))
        save_config()
    elif d.get("type") == "hotkeys":
        config["hotkeys"] = bool(d.get("value"))
        save_config()
        start_hotkeys()
    elif d.get("type") == "hotkey_set":  # 快捷鍵表裡錄新的一組 (combo 是 null = 還原預設)
        res = await asyncio.to_thread(set_hotkey, str(d.get("act") or ""), d.get("combo"))
        await ws.send_json({"type": "hotkey_result", "act": d.get("act"), **res,
                            "hotkeys_table": hotkeys_table(), "hotkeys_failed": hotkeys_failed()})
    elif d.get("type") == "volume":  # 主視窗 ↑ / ↓、音量滑桿、直播看板、舞台
        lv = d.get("level")
        await asyncio.to_thread(music_volume, float(d.get("delta") or 0),
                                None if lv is None else min(1.0, max(0.0, float(lv))))
    elif d.get("type") == "queue" and QUEUE is not None:
        iid = d.get("id")
        await asyncio.to_thread(QUEUE.act, str(d.get("action") or ""), int(iid) if iid is not None else None, d.get("value"))
    elif d.get("type") == "stream_mode" and d.get("value") in STREAM_MODES:
        await asyncio.to_thread(set_stream_mode, d["value"])
    elif d.get("type") == "capture_hide" and d.get("key") in ("overlay", "notch", "prompter"):
        config["capture_hide"][d["key"]] = bool(d.get("value"))
        config_changed()
        apply_prompter_capture()
    elif d.get("type") == "queue_cfg":
        qc = config["queue"]
        mc = config["stream"]["modes"].get(config["stream"]["mode"])  # 這種台自己的設定
        for k, v in (d.get("patch") or {}).items():
            if k in ("open", "auto_next"):
                if mc is not None:
                    mc[k] = bool(v)
            elif k == "suffix":
                if mc is not None:
                    mc[k] = " ".join(str(v or "").split())[:30]
            elif k == "per_user":
                qc[k] = max(0, min(20, int(v or 0)))
            elif k == "platform" and v in ("auto", "spotify", "ytmusic", "youtube", "none"):
                qc[k] = v
            elif k == "cmds":
                qc[k] = " ".join(str(v or "").split())[:100]
        save_config()
        queue_changed()
    elif d.get("type") == "duck":
        await asyncio.to_thread(music_duck)
    elif d.get("type") == "browser_music":
        config["browser_music"] = bool(d.get("value"))
        save_config()
    elif d.get("type") == "music_only":
        config["music_only"] = bool(d.get("value"))
        save_config()
    elif d.get("type") == "folia":
        set_option("folia", bool(d.get("value")))
    elif d.get("type") == "open_prompter":
        await asyncio.get_running_loop().run_in_executor(None, open_prompter)
    elif d.get("type") == "open_stage":
        await asyncio.get_running_loop().run_in_executor(None, open_stage)
    elif d.get("type") == "settings_window":
        await asyncio.get_running_loop().run_in_executor(None, open_settings)
    elif d.get("type") == "search_song":
        # 「最近播放」卡片：在原本的平台搜尋這首歌 (網址由這裡組，頁面只給歌名、歌手)
        from urllib.parse import quote
        q = quote(f'{str(d.get("title") or "")[:120]} {str(d.get("artist") or "")[:80]}'.strip())
        if q:
            if d.get("source") == "Spotify":
                try:
                    os.startfile(f"spotify:search:{q}")
                except Exception:
                    webbrowser.open(f"https://open.spotify.com/search/{q}")
            else:
                webbrowser.open(f"https://music.youtube.com/search?q={q}")
    elif d.get("type") == "open_url":
        u = str(d.get("url") or "")
        if u.startswith("https://github.com/") or u == "https://developer.spotify.com/dashboard":  # 只開 GitHub (下載頁、HaloBattery)、連接 Spotify 要去的那一頁
            webbrowser.open(u)
    elif d.get("type") == "spotify" and SPOT is not None:
        if d.get("action") == "connect":
            u = SPOT.begin(str(d.get("client_id") or ""))
            if u:
                webbrowser.open(u)
        elif d.get("action") == "disconnect":
            SPOT.disconnect()
    elif d.get("type") == "refetch" and state["track"]:
        t = state["track"]
        lyrics.forget(Lyrics.key(t["title"], t["artist"]))
        if AI is not None:  # 重新搜尋也丟掉舊的 AI 結果，讓它重聽
            AI.forget(Lyrics.key(t["title"], t["artist"]))
            AI.set_job(None)
        asyncio.create_task(fetch_lyrics(t))
    elif d.get("type") == "ai":
        patch = {k: bool(v) for k, v in (d.get("patch") or {}).items() if k in config["ai"]}
        config["ai"].update(patch)
        config_changed()
        if AI is not None and not config["ai"]["enabled"]:
            AI.set_job(None)
    elif d.get("type") == "remote":  # 設定 › 手機遙控：開 / 關、換一組配對碼
        act = d.get("action")
        if act == "enabled":
            config["remote"]["enabled"] = bool(d.get("value"))
            if config["remote"]["enabled"] and not config["remote"]["code"]:
                config["remote"]["code"] = new_remote_code()
            save_config()
            await remote_apply()
        elif act == "reset":
            config["remote"]["code"] = new_remote_code()
            save_config()
            await remote_kick()
        await remote_notify()


# ───────────────────────── 手機遙控 (同一個 Wi-Fi) ─────────────────────────
# 手機連的是另一個連接埠 (0.0.0.0:8766)，只有 /m (遙控頁)、/m/ws、/m/art 三個網址，而且都要配對碼；
# 主視窗用的 127.0.0.1:8765 完全不對外。手機能做的事在 REMOTE_ALLOWED 裡一條一條列出來。
REMOTE = {"runner": None, "port": 0, "err": "", "fails": []}
REMOTE_QUEUE_ACTS = ("accept", "reject", "remove", "up", "down", "next", "sing")


def new_remote_code():
    import secrets
    return f"{secrets.randbelow(1_000_000):06d}"


def lan_ip():
    """這台電腦在家裡網路的 IP (UDP 只是借來問路由，不會真的送出封包)。"""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return ""
    finally:
        s.close()


def remote_url():
    ip = lan_ip()
    return f"http://{ip}:{REMOTE['port'] or config['remote']['port']}/m" if ip else ""


def remote_info():
    rc = config["remote"]
    url = remote_url()
    svg = ""
    if rc["enabled"] and REMOTE["runner"] is not None and url:
        try:
            import segno  # QR 裡帶配對碼 (# 後面不會送到網路上)，掃了就直接配對好
            svg = segno.make(f"{url}#c={rc['code']}", error="m").svg_inline(scale=5, border=2, omitsize=True, dark="#16131f", light="#ffffff")
        except Exception as e:
            print("[remote] qr", repr(e), flush=True)
    now = time.time()
    return {"type": "remote", "enabled": rc["enabled"], "running": REMOTE["runner"] is not None, "err": REMOTE["err"],
            "url": url, "code": rc["code"] if rc["enabled"] else "", "qr": svg,
            "phones": [{"name": v["name"], "secs": int(now - v["at"])} for v in remote_clients.values()]}


async def remote_notify():
    """手機連上 / 斷線、開關變了：設定頁跟著更新 (只送本機的畫面，不送手機)。"""
    data = json.dumps(remote_info(), ensure_ascii=False)
    for ws in list(clients):
        try:
            await ws.send_str(data)
        except Exception:
            clients.discard(ws)


async def remote_kick():
    for ws in list(remote_clients):
        try:
            await ws.close(code=4001, message=b"code changed")
        except Exception:
            pass
    remote_clients.clear()


def remote_auth(request):
    """配對碼對不對；一分鐘內錯太多次就先全部擋掉 (6 位數，猜不完)。"""
    import hmac
    now = time.monotonic()
    REMOTE["fails"] = [t for t in REMOTE["fails"] if now - t < 60]
    if len(REMOTE["fails"]) >= 10:
        return False
    code = config["remote"]["code"]
    ok = bool(code) and hmac.compare_digest(str(request.query.get("c", "")).encode(), code.encode())
    if not ok:
        REMOTE["fails"].append(now)
    return ok


def remote_view_state():
    t = state.get("track")
    q = QUEUE.snapshot() if QUEUE else None
    return {"type": "state",
            "track": {k: t.get(k) for k in ("track_id", "title", "artist", "album", "duration", "position", "playing",
                                            "has_art", "art_v", "accent", "source")} if t else None,
            "volume": volume_info(), "queue": q,
            "cfg": {"look": config.get("ui_look"), "overlay": bool(config["overlay"].get("enabled")), "tr": show_tr(),
                    "notch": bool(config.get("notch")), "cover_accent": bool(config.get("cover_accent")),
                    "offset": float(config.get("offset", 0) or 0)}}


def remote_msg(msg):
    k = msg.get("type")
    if k == "state":
        return remote_view_state()
    if k in ("lyrics", "volume", "queue"):
        return msg
    return None


def _phone_name(ua):
    ua = ua or ""
    for key, name in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android 手機")):
        if key in ua:
            return name
    return "瀏覽器"


async def remote_ws(request):
    if not config["remote"]["enabled"] or not remote_auth(request):
        raise web.HTTPForbidden(text="配對碼不對")
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(request)
    remote_clients[ws] = {"name": _phone_name(request.headers.get("User-Agent")), "at": time.time()}
    print("[remote] 手機連上", remote_clients[ws]["name"], flush=True)
    await remote_notify()
    try:
        await ws.send_str(json.dumps(remote_view_state(), ensure_ascii=False))
        if state["lyrics"]:
            await ws.send_str(json.dumps({"type": "lyrics", **lyr_view(state["lyrics"])}, ensure_ascii=False))
        async for msg in ws:
            try:
                d = json.loads(msg.data)
                k = d.get("type")
                if k in ("toggle", "next", "prev"):
                    await handle_msg({"type": k}, ws)
                elif k == "seek":
                    await handle_msg({"type": "seek", "t": max(0.0, float(d["t"]))}, ws)
                elif k == "volume" and d.get("level") is not None:
                    await handle_msg({"type": "volume", "level": float(d["level"])}, ws)
                elif k == "offset":
                    await handle_msg({"type": "offset", "value": max(-30.0, min(30.0, float(d["value"])))}, ws)
                elif k == "overlay":
                    p = {x: bool(v) for x, v in (d.get("patch") or {}).items() if x in ("enabled", "show_translation")}
                    if p:
                        await handle_msg({"type": "overlay", "patch": p}, ws)
                elif k == "queue" and d.get("action") in REMOTE_QUEUE_ACTS:
                    await handle_msg({"type": "queue", "action": d["action"], "id": d.get("id")}, ws)
                elif k == "queue_cfg" and "open" in (d.get("patch") or {}):
                    await handle_msg({"type": "queue_cfg", "patch": {"open": bool(d["patch"]["open"])}}, ws)
                elif k == "ui_look" and d.get("value") in LOOKS:
                    await handle_msg({"type": "ui_look", "value": d["value"]}, ws)
                elif k in ("notch_set", "cover_accent"):
                    await handle_msg({"type": k, "value": bool(d.get("value"))}, ws)
                elif k == "open_stage":
                    await handle_msg({"type": "open_stage"}, ws)
                elif k == "home":
                    await asyncio.get_running_loop().run_in_executor(None, open_home)
            except Exception:
                pass
    finally:
        remote_clients.pop(ws, None)
        await remote_notify()
    return ws


def open_home():
    """手機按「回主畫面」：主視窗從舞台換回來。"""
    if window is None:
        return
    try:
        window.load_url(f"http://127.0.0.1:{PORT}/?app=1&v={VERSION}")
        show_window()
    except Exception as e:
        print("[home]", repr(e), flush=True)


async def remote_page(request):
    return web.FileResponse(WEB / "remote.html", headers={"Cache-Control": "no-store"})


REMOTE_ICONS: dict = {}


async def remote_icon(request):
    """加到手機主畫面用的圖示：把 Hummi 圖示的圓角方塊裁出來填滿整格 (手機自己會切圓角 / 圓形，
    不然會變成框中框)；四個角的透明處補方塊邊緣的顏色 (iPhone 不吃透明底)。"""
    name = request.match_info["name"]
    size = {"180": 180, "192": 192, "512": 512, "mask": 512}.get(name)
    if not size:
        raise web.HTTPNotFound()
    if name not in REMOTE_ICONS:
        from PIL import Image
        ic = Image.open(ASSETS / "icon.png").convert("RGBA")
        ic = ic.crop(ic.getchannel("A").point(lambda a: 255 if a > 200 else 0).getbbox() or (0, 0, *ic.size))
        w, h = ic.size
        edge = ic.getpixel((max(2, w // 40), h // 2))[:3] + (255,)  # 方塊左邊緣中間的顏色
        bg = Image.new("RGBA", ic.size, edge)
        bg.alpha_composite(ic)
        bg = bg.resize((size, size), Image.LANCZOS)
        buf = io.BytesIO()
        bg.convert("RGB").save(buf, "PNG")
        REMOTE_ICONS[name] = buf.getvalue()
    return web.Response(body=REMOTE_ICONS[name], content_type="image/png",
                        headers={"Cache-Control": "max-age=86400"})


async def remote_manifest(request):
    # 不寫 start_url：加到主畫面時就記住當下網址 (後面的 #c=配對碼 一起記住，iPhone 主畫面版才不用重新配對)
    icons = [{"src": f"/m/icon-{n}.png", "sizes": f"{n}x{n}", "type": "image/png"} for n in ("192", "512")]
    icons.append({"src": "/m/icon-mask.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"})
    return web.json_response({
        "name": "Hummi 遙控", "short_name": "Hummi", "display": "standalone", "orientation": "portrait",
        "background_color": "#0b0d14", "theme_color": "#0b0d14", "icons": icons,
    }, content_type="application/manifest+json")


async def remote_art(request):
    if not remote_auth(request):
        raise web.HTTPForbidden()
    return await art_handler(request)


async def remote_apply():
    """照設定開 / 關對家裡網路的伺服器。第一次開時 Windows 防火牆會問要不要允許 (選私人網路)。"""
    want = bool(config["remote"]["enabled"])
    if want and REMOTE["runner"] is None:
        port = int(os.environ.get("REMOTE_PORT") or config["remote"]["port"])
        app = web.Application()
        app.router.add_get("/m", remote_page)
        app.router.add_get("/m/ws", remote_ws)
        app.router.add_get("/m/art", remote_art)
        app.router.add_get("/m/manifest.json", remote_manifest)  # 這兩個只是圖示和名稱，不用配對碼
        app.router.add_get("/m/icon-{name}.png", remote_icon)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        try:
            await web.TCPSite(runner, os.environ.get("REMOTE_HOST") or "0.0.0.0", port).start()  # REMOTE_HOST：測試時只開本機
        except OSError as e:
            await runner.cleanup()
            REMOTE["err"] = f"連接埠 {port} 被別的程式占用了"
            print("[remote]", repr(e), flush=True)
            return
        REMOTE.update(runner=runner, port=port, err="")
        print(f"[remote] 手機遙控 → {remote_url()}", flush=True)
    elif not want and REMOTE["runner"] is not None:
        await remote_kick()
        runner, REMOTE["runner"] = REMOTE["runner"], None
        await runner.cleanup()
        REMOTE["err"] = ""
        print("[remote] 關閉", flush=True)


async def art_handler(request):
    tid = request.query.get("id", "")
    data = media.art.get(tid)
    if not data:
        raise web.HTTPNotFound()
    ctype = "image/png" if data[:4] == b"\x89PNG" else "image/jpeg"
    return web.Response(body=data, content_type=ctype, headers={"Cache-Control": "max-age=3600"})


async def index(request):
    return web.FileResponse(WEB / "index.html", headers={"Cache-Control": "no-store"})


# ───────────────────────── 更新 (GitHub Releases) ─────────────────────────
RELEASES_API = "https://api.github.com/repos/42102718/NowPlayingLyrics/releases/latest"
RELEASES_PAGE = "https://github.com/42102718/NowPlayingLyrics/releases/latest"
UPDATE = {"available": None, "state": "idle", "progress": None, "error": "", "whatsnew": None, "checked": 0.0}


def _ver(s):
    out = []
    for p in re.findall(r"\d+", str(s or ""))[:3]:
        out.append(int(p))
    return tuple(out + [0] * (3 - len(out)))


def update_msg():
    return {"type": "update", "current": VERSION, "available": UPDATE["available"], "state": UPDATE["state"],
            "progress": UPDATE["progress"], "error": UPDATE["error"], "whatsnew": UPDATE["whatsnew"],
            "page": RELEASES_PAGE, "can_install": FROZEN, "auto": config.get("auto_update", True)}


def init_whatsnew():
    """剛更新完：準備好「這版有什麼新功能」，主視窗和膠囊都會顯示一次。"""
    import whatsnew
    if _ver(config.get("seen_version")) < _ver(VERSION):
        n = whatsnew.notes_for(VERSION, config.get("seen_version"))  # 跳過好幾版的人：中間每一版都給他看
        if n:
            UPDATE["whatsnew"] = {"version": VERSION, **n}
            runtime["notch_event"] = ("updated", VERSION)
        else:
            config["seen_version"] = VERSION
            save_config()


async def check_update(force=False, min_gap=3600):
    if not force and (not config.get("auto_update", True) or time.time() - UPDATE["checked"] < min_gap):
        return
    UPDATE["checked"] = time.time()
    try:
        async with aiohttp.ClientSession(headers={"User-Agent": UA, "Accept": "application/vnd.github+json"}) as s:
            async with s.get(RELEASES_API, timeout=aiohttp.ClientTimeout(total=15)) as r:
                if r.status != 200:
                    raise RuntimeError(f"GitHub 回應 {r.status}")
                data = await r.json()
        tag = data.get("tag_name") or ""
        asset = next((a for a in data.get("assets") or []
                      if a.get("name", "").lower().endswith(".exe") and "setup" in a.get("name", "").lower()), None)
        if _ver(tag) > _ver(os.environ.get("HUMMI_PRETEND_VERSION") or VERSION):  # 環境變數：測試用
            UPDATE["available"] = {"version": tag.lstrip("vV"), "notes": (data.get("body") or "")[:6000],
                                   "url": asset.get("browser_download_url") if asset else None,
                                   "size": asset.get("size") if asset else None, "page": data.get("html_url") or RELEASES_PAGE}
            if config.get("update_notified") != UPDATE["available"]["version"]:
                config["update_notified"] = UPDATE["available"]["version"]
                save_config()
                runtime["notch_event"] = ("update", UPDATE["available"]["version"])
        else:
            UPDATE["available"] = None
        UPDATE["error"] = ""
        print("[update] latest", tag, "current", VERSION, flush=True)
    except Exception as e:
        UPDATE["error"] = "沒辦法檢查更新：" + str(e)[:120] if force else ""
        print("[update] check failed", repr(e), flush=True)
    await broadcast(update_msg())


async def update_loop():
    await asyncio.sleep(20)
    while True:
        await check_update()
        await asyncio.sleep(3600)  # 每小時看一次 (以前 6 小時，朋友發了新版要等太久)


async def install_update():
    """下載新版安裝程式 → 在背景安裝 → 裝完自動重新開啟。"""
    av = UPDATE.get("available")
    if not av or not av.get("url") or UPDATE["state"] in ("downloading", "installing"):
        return
    if not FROZEN:
        UPDATE["error"] = "開發版不能自動更新"
        await broadcast(update_msg())
        return
    import tempfile
    path = Path(tempfile.gettempdir()) / f"Hummi-Setup-{av['version']}.exe"
    UPDATE.update(state="downloading", progress=0.0, error="")
    await broadcast(update_msg())
    try:
        async with aiohttp.ClientSession(headers={"User-Agent": UA}) as s:
            async with s.get(av["url"], timeout=aiohttp.ClientTimeout(total=900)) as r:
                if r.status != 200:
                    raise RuntimeError(f"下載失敗 ({r.status})")
                total = int(r.headers.get("Content-Length") or av.get("size") or 0)
                got, last = 0, 0.0
                with open(path, "wb") as f:
                    async for chunk in r.content.iter_chunked(1 << 16):
                        f.write(chunk)
                        got += len(chunk)
                        if total and time.time() - last > 0.3:
                            UPDATE["progress"] = got / total
                            last = time.time()
                            await broadcast(update_msg())
        if total and got < total * 0.98:
            raise RuntimeError("下載不完整")
        UPDATE.update(state="installing", progress=1.0)
        await broadcast(update_msg())
        import subprocess
        # /SILENT：顯示安裝進度；/RELAUNCH=1：裝完自動打開 (安裝程式會先關掉這個程式)
        subprocess.Popen([str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/RELAUNCH=1"],
                         creationflags=0x00000008 | 0x00000200, close_fds=True)  # DETACHED_PROCESS | NEW_PROCESS_GROUP
        await asyncio.sleep(1.5)
        quit_app()
    except Exception as e:
        UPDATE.update(state="idle", progress=None, error="更新失敗：" + str(e)[:150])
        print("[update] install failed", repr(e), flush=True)
        await broadcast(update_msg())


def open_update():
    show_window()
    if LOOP is not None:
        asyncio.run_coroutine_threadsafe(broadcast({**update_msg(), "open": True}), LOOP)


runtime.update(open_update=open_update, update=UPDATE)


async def viz_pump():
    """舞台頁面開著時，每 1/25 秒把頻譜和響度推過去 (背景、節拍脈動用)。"""
    while True:
        await asyncio.sleep(0.04)
        viz = runtime.get("viz")
        if not stage_clients or viz is None or not viz.fresh():
            continue
        data = json.dumps({"type": "viz", "levels": [round(v, 3) for v in viz.levels], "energy": round(viz.energy, 3)})
        for ws in list(stage_clients):
            try:
                await ws.send_str(data)
            except Exception:
                stage_clients.discard(ws)


async def on_startup(app):
    app["poller"] = asyncio.create_task(poll_loop())
    app["updater"] = asyncio.create_task(update_loop())
    app["viz_pump"] = asyncio.create_task(viz_pump())
    if "playercap" in app:
        app["pc_loop"] = asyncio.create_task(app["playercap"].loop())


def accent_color(data: bytes):
    """從封面挑一個夠亮、夠飽和的顏色給浮動歌詞用。"""
    try:
        from PIL import Image
        import colorsys
        im = Image.open(io.BytesIO(data)).convert("RGB").resize((24, 24))
        best, score = (255, 255, 255), -1
        for r, g, b in (im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata()):
            h, l, s_ = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
            sc = s_ * (1 - abs(l - 0.55))
            if sc > score:
                best, score = (h, l, s_), sc
        if score < 0.15:
            return None
        h, l, s_ = best
        r, g, b = colorsys.hls_to_rgb(h, max(0.72, l), min(1.0, s_ + 0.15))  # 提亮，遊戲畫面上才看得清楚
        return (int(r * 255), int(g * 255), int(b * 255))
    except Exception:
        return None


# ───────────────────────── 開機自動啟動 (HKCU\...\Run) ─────────────────────────
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "NowPlayingLyrics"
STARTUP_LNK = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup",
                           "Now Playing Lyrics.lnk")  # 舊版 (1.2 以前) 的捷徑名稱


def get_autostart() -> bool:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_NAME)
            return True
    except OSError:
        return False


def set_autostart(on: bool):
    if not FROZEN:  # 只有打包後的 .exe 才設定
        return
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, f'"{sys.executable}" --background')
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except OSError:
                pass


def migrate_startup_shortcut():
    """舊版是放「啟動」資料夾捷徑，改成登錄檔 Run，設定頁才能開關。"""
    if FROZEN and os.path.exists(STARTUP_LNK):
        try:
            os.remove(STARTUP_LNK)
            set_autostart(True)
        except Exception as e:
            print("[autostart]", e)
    # 1.5 改名 (exe 檔名變了)：開機啟動還指著舊的 exe 的話，改指到現在這個
    if FROZEN and get_autostart():
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
                cur = winreg.QueryValueEx(k, RUN_NAME)[0]
            if sys.executable.lower() not in cur.lower():
                set_autostart(True)
        except OSError as e:
            print("[autostart]", e)


def start_tray():
    try:
        import pystray
        from PIL import Image, ImageDraw
    except Exception as e:
        print("[tray]", e)
        return
    try:
        p = ASSETS / "icon_small.png"  # 小尺寸專用的簡化版 (精緻版縮到 64 px 會糊)
        img = Image.open(p if p.exists() else ASSETS / "icon.png").convert("RGBA").resize((64, 64), Image.LANCZOS)
    except Exception:
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        ImageDraw.Draw(img).ellipse((2, 2, 62, 62), fill=(124, 92, 255))
    ov = config["overlay"]

    def toggle(key):
        def f(icon, item):
            ov[key] = not ov[key]
            config_changed()
            if key == "show_translation" and LOOP is not None and state["lyrics"]:  # 主視窗、舞台馬上換
                LOOP.call_soon_threadsafe(lambda: asyncio.ensure_future(broadcast({"type": "lyrics", **lyr_view(state["lyrics"])})))
                if ov[key]:
                    schedule_translation()
        return f

    def notch_toggle(key):
        def f(icon, item):
            config["notch_opts"][key] = not config["notch_opts"][key]
            save_config()
        return f

    def unlock(icon, item):
        runtime["unlocked"] = not runtime["unlocked"]
        runtime["cfg_version"] += 1

    def preset(name):
        def f(icon, item):
            ov["preset"] = name
            config_changed()
        return f

    def stream(mode):
        def f(icon, item):
            set_stream_mode(mode)
        return f

    P = pystray.MenuItem
    S = pystray.Menu.SEPARATOR
    # 三段：開啟哪個畫面 / 哪些東西顯示在螢幕上 / 今天開什麼台
    menu = pystray.Menu(
        P("開啟主視窗", lambda i, it: show_window(), default=True),
        P("打開舞台", lambda i, it: open_stage()),
        P("直播看板", lambda i, it: open_prompter()),
        P("裝置電量", lambda i, it: open_devices()),
        S,
        P("顯示膠囊 (螢幕頂端)", lambda i, it: set_notch(not config["notch"]), checked=lambda it: config["notch"]),
        P("顯示浮動歌詞", toggle("enabled"), checked=lambda it: ov["enabled"]),
        P("浮動歌詞選項", pystray.Menu(
            P("解鎖位置 (可拖曳)", unlock, checked=lambda it: runtime["unlocked"]),
            P("位置", pystray.Menu(*[
                P(label, preset(k), checked=(lambda k: lambda it: ov["preset"] == k)(k), radio=True)
                for k, label in [("bottom-left", "左下"), ("bottom-center", "下方中間"), ("bottom-right", "右下"),
                                 ("top-center", "上方中間"), ("custom", "自訂 (拖曳後)")]
            ])),
            P("顯示翻譯", toggle("show_translation"), checked=lambda it: ov["show_translation"]),
            P("顯示下一句", toggle("show_next"), checked=lambda it: ov["show_next"]),
            P("主視窗看得到時自動藏起來", toggle("auto_hide"), checked=lambda it: ov.get("auto_hide", True)),
        )),
        P("膠囊選項", pystray.Menu(*[
            P(label, notch_toggle(k), checked=(lambda k: lambda it: config["notch_opts"][k])(k))
            for k, label in [("cat", "顯示哼哼貓 (關掉 = 音量條)"), ("clock", "時間和天氣"), ("peek", "換歌時彈出歌名"), ("spectrum", "真實頻譜和光暈"),
                             ("battery", "裝置電量"), ("gestures", "滾輪調音量、左右滑切歌"), ("vinyl", "展開時封面後面有唱片在轉")]
        ])),
        S,
        P("今天開什麼台", pystray.Menu(*[
            P(label, stream(k), checked=(lambda k: lambda it: config["stream"]["mode"] == k)(k), radio=True)
            for k, label in [("sing", "🎤 唱歌台"), ("chat", "💬 聊天台"), ("draw", "🎨 畫畫台"), ("game", "🎮 遊戲台"), ("off", "不在直播")]
        ])),
        S,
        P("結束 Hummi", lambda i, it: quit_app(i)),
    )
    icon = pystray.Icon("hummi", img, APP_NAME, menu)
    threading.Thread(target=icon.run, daemon=True).start()


# ───────────────────────── 主視窗 (獨立 App 視窗) ─────────────────────────
window = None
quitting = False


def show_window():
    if window is not None:
        window.show()
        window.restore()


def set_notch(on):
    """膠囊開關 (系統匣 / 膠囊設定)。膠囊跟主視窗是分開的：主視窗開著、關著膠囊都在。"""
    config["notch"] = bool(on)
    save_config()


def close_hint():
    """第一次按 × 關主視窗：Hummi 其實還在 (系統匣)，用膠囊提醒一次，免得以為關掉了或找不到。"""
    if config.get("close_hint"):
        return
    config["close_hint"] = True
    save_config()
    runtime["notch_note"] = "Hummi 還在右下角的系統匣，浮動歌詞和膠囊會繼續" if config.get("notch") else None
    if not config.get("notch"):
        print("[close] 膠囊關著，沒辦法提醒", flush=True)


def to_notch():
    """主視窗標題列的膠囊按鈕：把主視窗收起來，只留膠囊。"""
    set_notch(True)
    if window is not None:
        window.hide()


try:
    MICA_OK = sys.getwindowsversion().build >= 22621  # Windows 11 22H2 以後才有系統背景材質
except Exception:
    MICA_OK = False


def install_chrome(form):
    """主視窗的原生外框 (UI 執行緒)：四邊可拉、貼齊、工作列縮圖按鈕和進度。"""
    try:
        import winchrome
        ch = winchrome.Chrome(form, on_thumb=media_cmd)
        ch.install()
        runtime["chrome"] = ch

        def tb_state():
            t = state.get("track")
            if not t:
                return None, 0, 0
            return bool(t.get("playing")), float(t.get("position") or 0), float(t.get("duration") or 0)
        ch.thumbs = winchrome.Thumbs(ch.hwnd, tb_state, lambda: config.get("taskbar_progress", True)).start()
    except Exception as e:
        print("[chrome]", repr(e), flush=True)


def main_hwnd():
    """主視窗代碼，一律是整數 (winchrome 存的是 wt.HWND 物件，不能再包一次 c_void_p，也不能拿來比大小)。"""
    import ctypes
    ch = runtime.get("chrome")
    if ch is not None and ch.hwnd:
        return int(getattr(ch.hwnd, "value", ch.hwnd))
    u = ctypes.windll.user32
    u.FindWindowW.restype = ctypes.c_void_p
    return u.FindWindowW(None, APP_NAME)


PERF = {"type": "perf", "game": False, "hidden": False, "covered": False}


def perf_state():
    """3D 唱盤要不要省顯示卡：game = 有全螢幕遊戲在跑 (降解析度、降幀數)；hidden = 主視窗看不到 (最小化、藏起來、
    或遊戲跟 Hummi 在同一個螢幕上把它蓋住了) → 一格都不畫。"""
    import screens
    u = ctypes.windll.user32
    h = main_hwnd() if window is not None else None   # 沒有主視窗 (只開伺服器、在瀏覽器裡測試)：不要找到別的 Hummi
    # 找不到主視窗 (還沒建好、在瀏覽器裡測試) → 當作看得到，寧可多畫也不要整個停掉
    hidden = bool(h) and (not u.IsWindowVisible(ctypes.c_void_p(h)) or bool(u.IsIconic(ctypes.c_void_p(h))))
    game = bool(screens.fullscreen_app(own=[h] if h else ()))
    if game and not hidden:
        fg, _ = screens._fg()
        if fg and int(fg) != int(h) and u.MonitorFromWindow(ctypes.c_void_p(fg), 2) == u.MonitorFromWindow(ctypes.c_void_p(h), 2):
            hidden = True
    covered = False   # 被別的視窗整個擋住：動畫停在原地 (一露出來就接著動)，不像 hidden 會把記憶體還掉
    if h and not hidden:
        import overlay
        covered = overlay.fully_covered(h)
    return {"type": "perf", "game": game, "hidden": hidden, "covered": covered}


def perf_loop():
    """每秒看一次，有變才通知網頁 (3D 唱盤照著調)。"""
    while not quitting:
        time.sleep(0.25 if PERF["covered"] or PERF["hidden"] else 1)   # 停著的時候看勤一點：一露出來馬上動
        try:
            st = perf_state()
            if st != PERF and LOOP is not None:
                PERF.update(st)
                asyncio.run_coroutine_threadsafe(broadcast(dict(PERF)), LOOP)
        except Exception as e:
            print("[perf]", repr(e))
            time.sleep(5)


def placement_loop():
    """記住主視窗的位置和大小 (有變才存)。"""
    import winchrome
    last = config.get("window")
    while not quitting:
        time.sleep(3)
        try:
            h = main_hwnd()
            import ctypes
            if not h or not ctypes.windll.user32.IsWindowVisible(h) or ctypes.windll.user32.IsIconic(h):
                continue
            if window is not None and getattr(window.native, "is_fullscreen", False):
                continue
            g = winchrome.get_placement(h)
            if g and g != last:
                config["window"] = last = g
                save_config()
        except Exception as e:
            print("[placement]", repr(e))


def apply_window_style(win=None):
    """主視窗 / 設定小視窗：Windows 11 圓角 + 深色邊框；背景選 Mica 時套用系統材質 (透出桌布色調)。"""
    win = win or window
    if win is None:
        return
    try:
        import ctypes
        from System import Action
        from System.Drawing import Color, ColorTranslator
        form = win.native
    except Exception as e:
        print("[style]", repr(e))
        return
    mica = MICA_OK and config["background"].get("mode") == "mica"
    # 浮空玻璃：只有主視窗。把視窗框延伸蓋滿整個視窗、不要系統材質、網頁背景透明 → 沒畫東西的地方直接看到桌面
    flt = win is window and config["background"].get("mode") == "float"
    clear = mica or flt

    class MARGINS(ctypes.Structure):
        _fields_ = [("l", ctypes.c_int), ("r", ctypes.c_int), ("t", ctypes.c_int), ("b", ctypes.c_int)]

    def go():
        try:
            hwnd = ctypes.c_void_p(form.Handle.ToInt64())
            dwm = ctypes.windll.dwmapi

            def attr(a, v):
                val = ctypes.c_int(v - (1 << 32) if v >= 1 << 31 else v)
                return dwm.DwmSetWindowAttribute(hwnd, a, ctypes.byref(val), 4)
            attr(20, 0 if config.get("theme") in ('dawn', 'paper', 'sakura', 'matcha') else 1)   # 深色 / 淺色風格的視窗邊框
            attr(33, 1 if flt else 2)   # 圓角 (浮空時視窗外框看不到，不要圓角)
            attr(34, 0xFFFFFFFE if flt else 0xFFFFFFFF)   # 浮空時不畫視窗邊框線
            # Mica 要整個視窗都是「玻璃」才透得出來。不能用 -1 (整片)：那樣 Windows 會在右上角畫出它自己的
            # 最小化 / 放大 / 關閉按鈕，跟網頁的按鈕疊成虛影。改成只從下緣往上延伸一大段，一樣蓋滿整個視窗，但不會畫按鈕
            m = MARGINS(0, 0, 0, 30000) if clear else MARGINS(0, 0, 0, 0)
            dwm.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(m))
            attr(38, 2 if mica else 1)  # 系統背景：Mica / 無
            form.BackColor = Color.Black if clear else ColorTranslator.FromHtml("#0b0b12")
            form.webview.DefaultBackgroundColor = Color.Transparent if clear else ColorTranslator.FromHtml("#0b0b12")
            if win is window and runtime.get("chrome") is None:
                install_chrome(form)
        except Exception as e:
            print("[style]", repr(e), flush=True)
    try:
        form.Invoke(Action(go))
    except Exception as e:
        print("[style]", repr(e))


def media_cmd(cmd, arg=None):
    """膠囊的按鈕 (在別的執行緒) 呼叫：丟回 asyncio 執行緒控制播放器。"""
    async def go():
        s = media.current
        if s is None:
            return
        if cmd == "toggle":
            await s.try_toggle_play_pause_async()
        elif cmd == "next":
            await s.try_skip_next_async()
        elif cmd == "prev":
            await s.try_skip_previous_async()
        elif cmd == "pause":
            await s.try_pause_async()
        elif cmd == "play":
            await s.try_play_async()
        elif cmd == "seek":
            await s.try_change_playback_position_async(int(float(arg) * 10_000_000))
    if LOOP is not None:
        asyncio.run_coroutine_threadsafe(go(), LOOP)


def set_option(key, value):
    """膠囊裡的設定頁呼叫 (別的執行緒)。"""
    value = bool(value)
    if key in config["notch_opts"]:
        config["notch_opts"][key] = value
    elif key == "overlay":
        config["overlay"]["enabled"] = value
    elif key == "ai":
        config["ai"]["enabled"] = value
        if AI is not None and not value:
            AI.set_job(None)
    elif key == "autostart":
        set_autostart(value)
        return
    elif key == "notch":
        set_notch(value)
        return
    elif key == "folia":
        config["folia"]["enabled"] = value
        save_config()
        return
    config_changed()


def get_option(key):
    if key in config["notch_opts"]:
        return config["notch_opts"][key]
    if key == "overlay":
        return config["overlay"]["enabled"]
    if key == "ai":
        return config["ai"]["enabled"]
    if key == "autostart":
        return get_autostart()
    if key == "folia":
        return config["folia"]["enabled"]
    return False


stage_window = None


class StageApi:
    """舞台視窗：全螢幕 (F / F11 / 設定裡的按鈕)。"""

    def fullscreen(self):
        if stage_window is not None:
            stage_window.toggle_fullscreen()

    def exit_fullscreen(self):
        if stage_window is not None and getattr(stage_window.native, "is_fullscreen", False):
            stage_window.toggle_fullscreen()

    def back(self):
        """回主視窗：舞台收起來，主視窗叫出來。"""
        if stage_window is not None:
            stage_window.hide()
        show_window()


def open_stage():
    """Hummi 舞台：在主視窗裡換到舞台頁面 (同一個視窗，OBS 的「視窗擷取」不用重新選)。
    OBS 也可以用舞台裡「複製 OBS 網址」的瀏覽器來源。"""
    if window is None:  # 瀏覽器除錯模式
        webbrowser.open(f"http://127.0.0.1:{PORT}/stage")
        return
    try:
        window.load_url(f"http://127.0.0.1:{PORT}/stage?app=1&v={VERSION}")
        show_window()
    except Exception as e:
        print("[stage]", repr(e), flush=True)


prompter_window = None


class PrompterApi:
    """直播看板視窗的 📌 置頂開關。"""

    def set_on_top(self, on):
        # 不用 window.on_top：從這條執行緒改 WinForms 的 TopMost 會卡住整個程式 (主視窗的置頂也是這樣修的)
        import ctypes, ctypes.wintypes as wt
        u = ctypes.windll.user32
        u.FindWindowW.restype = wt.HWND
        u.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
        hwnd = u.FindWindowW(None, "Hummi 直播看板")
        if hwnd:  # HWND_TOPMOST / HWND_NOTOPMOST；NOSIZE|NOMOVE|NOACTIVATE|ASYNCWINDOWPOS
            u.SetWindowPos(hwnd, wt.HWND(-1 if on else -2), 0, 0, 0, 0, 0x1 | 0x2 | 0x10 | 0x4000)
        return bool(on)

    def fullscreen(self):  # F：跟主視窗、舞台一樣是全螢幕
        if prompter_window is not None:
            prompter_window.toggle_fullscreen()

    def exit_fullscreen(self):
        if prompter_window is not None and getattr(prompter_window.native, "is_fullscreen", False):
            prompter_window.toggle_fullscreen()


# 每種台第一次開的時候畫面怎麼排 (之後會記住使用者自己開 / 關成什麼樣)：唱歌台、聊天台打開直播看板
STREAM_LAYOUT_DEFAULT = {"sing": {"prompter": True}, "chat": {"prompter": True}}


def prompter_visible():
    if prompter_window is None:
        return False
    u = ctypes.windll.user32
    u.FindWindowW.restype = ctypes.c_void_p
    h = u.FindWindowW(None, "Hummi 直播看板")
    return bool(h and u.IsWindowVisible(ctypes.c_void_p(h)) and not u.IsIconic(ctypes.c_void_p(h)))


def surfaces_now():
    return {"prompter": prompter_visible(), "overlay": bool(config["overlay"]["enabled"]), "notch": bool(config["notch"])}


def set_stream_mode(mode):
    """今天開什麼台：換點歌設定，也把畫面排好 (直播看板、浮動歌詞、膠囊)。
    離開一種台時記住它當時的樣子，下次選回來就照那樣；第一次用照 STREAM_LAYOUT_DEFAULT。"""
    old = config["stream"]["mode"]
    if mode not in STREAM_MODES or mode == old:
        return
    lay = config["stream"].setdefault("layouts", {})
    now = surfaces_now()
    lay[old] = now
    want = {**now, **STREAM_LAYOUT_DEFAULT.get(mode, {}), **lay.get(mode, {})}
    config["stream"]["mode"] = mode
    if mode == "off":
        config["stream"].pop("since", None)
    elif old == "off" or not config["stream"].get("since"):
        config["stream"]["since"] = time.time()  # 膠囊的直播頁：開台多久
    config["overlay"]["enabled"] = want["overlay"]
    config["notch"] = want["notch"]
    config_changed()
    queue_changed()
    try:
        if want["prompter"]:
            if not now["prompter"]:
                open_prompter()
        else:
            hide_prompter()
    except Exception as e:
        print("[stream-layout]", repr(e), flush=True)
    apply_prompter_capture()
    print(f"[stream] {old} → {mode}：看板 {want['prompter']}、浮動歌詞 {want['overlay']}、膠囊 {want['notch']}", flush=True)


def apply_prompter_capture():
    """開台時直播看板不被 OBS 的螢幕擷取錄進去 (給自己看的)。視窗剛開、還沒顯示時背景多等幾次；
    看板是關著的就不動 (對藏起來的視窗改擷取設定會留下白色殘影)。"""
    def run():
        import overlay
        u = ctypes.windll.user32
        u.FindWindowW.restype = ctypes.c_void_p
        for _ in range(20):
            if not prompter_want:
                return
            h = u.FindWindowW(None, "Hummi 直播看板")
            if h and overlay.set_capture_hidden(h, overlay.capture_hidden(config, "prompter")):
                return
            time.sleep(0.5)
    threading.Thread(target=run, daemon=True).start()


prompter_want = False  # 看板「應該」開著嗎 (換台、手動開關都更新；剛建立的視窗顯示出來時照這個決定要不要留著)


def hide_prompter():
    global prompter_want
    prompter_want = False
    if prompter_window is not None:
        prompter_window.hide()


def open_prompter():
    """直播看板 (以前叫提詞小抄)：給實況主自己看的小視窗 (固定在最上層，不會出現在直播畫面，除非 OBS 去擷取它)。"""
    global prompter_window, prompter_want
    prompter_want = True
    if window is None:
        webbrowser.open(f"http://127.0.0.1:{PORT}/prompter")
        return
    try:
        import webview
        url = f"http://127.0.0.1:{PORT}/prompter?v={VERSION}"
        if prompter_window is None:
            prompter_window = webview.create_window("Hummi 直播看板", url,
                                                    width=760, height=380, min_size=(320, 140),
                                                    background_color="#0b0b12", js_api=PrompterApi())

            def on_closing():
                if quitting:
                    return True
                hide_prompter()
                return False

            def on_shown():  # 建立需要一點時間：這中間已經換回不要看板的台 (例如連續換台) 就馬上收起來
                if not prompter_want:
                    prompter_window.hide()
                else:
                    apply_prompter_capture()
            prompter_window.events.closing += on_closing
            prompter_window.events.shown += on_shown
        else:
            prompter_window.show()
            prompter_window.restore()
            # 藏起來再叫出來時，WebView2 有時停在白畫面沒重畫：重新載入一次 (看板的狀態都在伺服器，重載不會掉東西)
            prompter_window.load_url(url)
        apply_prompter_capture()
    except Exception as e:
        print("[prompter]", repr(e), flush=True)


wallpaper_window = None
_wp_lock = threading.Lock()


def sync_wallpaper():
    """桌布模式開 / 關 (設定改了、程式啟動時)。"""
    global wallpaper_window
    if window is None:
        return
    with _wp_lock:
        on = config["wallpaper"]["enabled"]
        if on and wallpaper_window is None:
            import webview
            wallpaper_window = webview.create_window(
                "Hummi 桌布", f"http://127.0.0.1:{PORT}/stage?obs=1&wallpaper=1&v={VERSION}",
                width=800, height=600, frameless=True, focus=False, background_color="#05050a")
            wallpaper_window.events.shown += lambda: threading.Thread(target=wallpaper_loop, args=(wallpaper_window,),
                                                                      daemon=True).start()
        elif not on and wallpaper_window is not None:
            w, wallpaper_window = wallpaper_window, None
            try:
                w.destroy()
            except Exception as e:
                print("[wallpaper]", repr(e))
            refresh_desktop()


def refresh_desktop():
    """拿掉桌布模式後，請 Windows 重畫原本的桌布 (不然會留著最後一格畫面)。"""
    import ctypes
    buf = ctypes.create_unicode_buffer(520)
    ctypes.windll.user32.SystemParametersInfoW(0x73, 520, buf, 0)  # SPI_GETDESKWALLPAPER
    ctypes.windll.user32.SystemParametersInfoW(0x14, 0, buf, 0)    # SPI_SETDESKWALLPAPER (同一張，不存檔)


def wallpaper_loop(w):
    """放到桌面圖示後面；之後每秒看一下：換螢幕、檔案總管重開了就重新放；桌面被蓋滿就暫停。"""
    import ctypes
    import screens
    import wallpaper
    from System import Action
    form = w.native
    hwnd = ctypes.c_void_p(form.Handle.ToInt64()).value
    picker = screens.Picker([hwnd])
    placed, progman, paused = None, None, False
    while wallpaper_window is w and not quitting:
        try:
            mon = picker.pick(config["wallpaper"]["monitor"])
            pm = ctypes.windll.user32.FindWindowW("Progman", None)
            if mon["rect"] != placed or pm != progman:
                form.Invoke(Action(lambda: wallpaper.attach(hwnd, mon["rect"])))
                placed, progman, paused = mon["rect"], pm, False
            cov = wallpaper.desktop_covered(mon["rect"], own=(hwnd,))
            if cov != paused:  # 桌面看不到：停止繪製 (WebView2 不可見就不跑動畫)
                paused = cov
                form.BeginInvoke(Action(lambda v=not cov: setattr(form.webview, "Visible", v)))
        except Exception as e:
            print("[wallpaper]", repr(e), flush=True)
        time.sleep(1)


settings_window = None


def set_zoom_now(form):
    """(UI 執行緒) 套用介面大小。"""
    try:
        z = config.get("ui_zoom", 100) / 100
        if abs(form.webview.ZoomFactor - z) > 0.005:
            form.webview.ZoomFactor = z
    except Exception as e:
        print("[zoom]", repr(e), flush=True)


def apply_zoom(win):
    try:
        from System import Action
        form = win.native
        form.BeginInvoke(Action(lambda: set_zoom_now(form)))
    except Exception as e:
        print("[zoom]", repr(e))


def enable_drag_regions(win):
    """讓網頁裡 CSS `app-region: drag` 的地方變成真的標題列 (WebView2 原生)：拖得動、可以拖到螢幕邊緣貼齊。"""
    try:
        from System import Action
        form = win.native

        def go():
            try:
                st = form.webview.CoreWebView2.Settings
                if not st.IsNonClientRegionSupportEnabled:
                    st.IsNonClientRegionSupportEnabled = True
                    form.webview.CoreWebView2.Reload()  # 這個設定要下一次載入頁面才生效 (只會發生一次)
            except Exception as e:
                print("[drag]", repr(e), flush=True)
            set_zoom_now(form)
            if not getattr(form, "_hummi_zoom_hook", False):
                # Ctrl + 滾輪 / Ctrl + + − 改的大小也記下來
                def changed(sender, e):
                    z = int(round(sender.ZoomFactor * 100))
                    if abs(z - config.get("ui_zoom", 100)) >= 1 and 70 <= z <= 200:
                        config["ui_zoom"] = z
                        save_config()
                        for w in (window, settings_window):  # 主視窗和設定小視窗一起
                            if w is not None and w.native is not form:
                                apply_zoom(w)
                form.webview.ZoomFactorChanged += changed
                form._hummi_zoom_hook = True
        form.BeginInvoke(Action(go))
    except Exception as e:
        print("[drag]", repr(e))


def native_drag(title):
    """拖曳無邊框視窗：交給 Windows 原生的移動 (SC_DRAGMOVE)，順便支援拖到螢幕邊緣貼齊。
    pywebview 內建的拖曳是 JS 一直回報滑鼠位置再 SetWindowPos，在 WebView2 上常常拖不動。
    用 PostMessage 非同步送，不會跨執行緒卡住 UI。"""
    import ctypes, ctypes.wintypes as wt
    u = ctypes.windll.user32
    u.FindWindowW.restype = wt.HWND
    u.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    hwnd = u.FindWindowW(None, title)
    if hwnd:
        u.ReleaseCapture()
        u.PostMessageW(hwnd, 0x0112, 0xF012, 0)  # WM_SYSCOMMAND, SC_MOVE | HTCAPTION


class SettingsApi:
    """設定小視窗的標題列按鈕。"""

    def close(self):
        if settings_window is not None:
            settings_window.hide()

    def drag(self):
        native_drag("Hummi 設定")

    def expand(self):
        """打開完整的主視窗 (設定面板也打開)，小視窗收起來。"""
        self.close()
        open_settings_main()


def open_settings_main():
    show_window()
    if LOOP is not None:
        asyncio.run_coroutine_threadsafe(broadcast({"type": "open_settings"}), LOOP)


def open_settings(tab=None):
    """膠囊的「更多設定」：只跳出設定面板的小視窗 (在膠囊正下方)。tab：直接開到哪一頁 (例如 notch)。"""
    global settings_window
    if window is None:  # 瀏覽器除錯模式：沒有獨立視窗
        return open_settings_main()
    try:
        import ctypes
        import webview
        s = ctypes.windll.user32.GetDpiForSystem() / 96
        sw = ctypes.windll.user32.GetSystemMetrics(0)
        w, h = 700, 720  # 寬一點：左邊分類、右邊設定
        x, y = int(sw / s / 2 - w / 2), 64
        if settings_window is None:
            settings_window = webview.create_window(
                "Hummi 設定", f"http://127.0.0.1:{PORT}/?app=1&settings=1&v={VERSION}" + (f"&tab={tab}" if tab else ""),
                width=w, height=h, x=x, y=y,
                frameless=True, easy_drag=False, on_top=True, background_color="#0b0b12", js_api=SettingsApi())

            def on_closing():
                if quitting:
                    return True
                settings_window.hide()
                return False
            settings_window.events.closing += on_closing
            settings_window.events.shown += lambda: apply_window_style(settings_window)
            settings_window.events.loaded += lambda: enable_drag_regions(settings_window)
        else:
            settings_window.show()
            settings_window.restore()
            if tab and LOOP is not None:
                asyncio.run_coroutine_threadsafe(broadcast({"type": "settings_tab", "tab": tab}), LOOP)
    except Exception as e:
        print("[settings]", repr(e), flush=True)
        open_settings_main()


def stream_info():
    """膠囊的直播頁 (別的執行緒呼叫)。"""
    st = config.get("stream") or {}
    mode = st.get("mode", "off")
    if mode == "off":
        return None
    import notch_cards
    q = QUEUE.snapshot() if QUEUE is not None else {}
    items = q.get("items") or []
    pend = [i for i in items if i.get("status") in ("pending", "queued")]
    since = st.get("since")
    if since and time.time() - since > 16 * 3600:
        since = None  # 忘了切回「不在直播」：不顯示一個很大的數字
    return {"mode": mode, "label": notch_cards.STREAM_LABEL.get(mode, "直播中"), "since": since,
            "sing": mode == "sing", "done": q.get("count", 0), "pending": len(pend), "open": bool(q.get("open")),
            "next": {"query": pend[0].get("query", ""), "user": pend[0].get("user", "")} if pend else None,
            "chat": CHAT.status if CHAT is not None and CHAT.status != "off" else ""}


def init_cards():
    global STATS
    try:
        import cards
        STATS = cards.ListenStats(DATA / "listen_stats.json")
        wx = cards.Weather(lambda: config.get("weather"),
                           use_cwa=lambda: config.get("weather_alerts", True),
                           on_alert=lambda text: runtime.__setitem__("notch_alert", text))
        runtime.update(stats=STATS, weather=wx, system=cards.System(), stream_info=stream_info)

        def alert_loop():  # 天氣特報：不看天氣頁也要知道 (台灣的城市才會問)
            while True:
                try:
                    wx.poll_alerts()
                except Exception as e:
                    print("[weather] poll", repr(e), flush=True)
                time.sleep(60)
        threading.Thread(target=alert_loop, daemon=True).start()
    except Exception as e:
        print("[cards] disabled:", repr(e), flush=True)


init_cards()


runtime.update(media_cmd=media_cmd, art=lambda tid: media.art.get(tid), open_main=show_window,
               set_option=set_option, get_option=get_option, open_settings=open_settings,
               can_autostart=FROZEN, save_config=save_config)


def devices_msg():
    svc = runtime.get("devices")
    lst = svc.snapshot() if svc is not None else []
    return {"type": "devices", "list": lst, "low": config.get("devices", {}).get("low", 15),
            "tray": config.get("devices", {}).get("tray", True), "enabled": config["notch_opts"]["battery"]}


def push_devices():
    """裝置清單變了 (裝置服務的執行緒呼叫)：推給主視窗。"""
    if LOOP is not None:
        asyncio.run_coroutine_threadsafe(broadcast(devices_msg()), LOOP)


def open_devices():
    show_window()
    if LOOP is not None:
        asyncio.run_coroutine_threadsafe(broadcast({"type": "open_devices"}), LOOP)


runtime["open_devices"] = open_devices


def start_devices(tray=True):
    try:
        import devices
        svc = devices.DeviceService(config, save_config, DATA).start()
        svc.listeners.append(push_devices)
        runtime["devices"] = svc
        if tray:
            import tray_devices
            runtime["tray_devices"] = tray_devices.TrayDevices(svc, config, open_devices).start()
    except Exception as e:
        print("[devices] disabled:", repr(e))


def start_notch():
    import notch
    try:
        import viz
        runtime["viz"] = viz.Visualizer(state, config, extra=lambda: bool(stage_clients)).start()
    except Exception as e:
        print("[viz] disabled:", repr(e))
    start_devices()
    try:
        import folia_bridge
        runtime["folia"] = folia_bridge.FoliaBridge(state, config, lambda tid: media.art.get(tid)).start()
    except Exception as e:
        print("[folia] disabled:", repr(e))
    threading.Thread(target=notch.run, args=(state, config, runtime), daemon=True).start()


# 音樂音量：level 是最後讀到 / 設定的音量；ducked 是「一鍵壓低」之前的音量 (None = 沒有壓低)
VOL = {"level": None, "ducked": None, "at": 0.0}
VOL_ENGINE = None  # audio_ctl.VolumeEngine：背景套用音量、跟上別的地方改的音量


def volume_engine():
    global VOL_ENGINE
    if VOL_ENGINE is None:
        try:
            import audio_ctl
            VOL_ENGINE = audio_ctl.VolumeEngine(lambda: (state.get("track") or {}).get("app"), _volume_external)
        except Exception as e:
            print("[volume] engine:", repr(e), flush=True)
    return VOL_ENGINE


def _volume_external(lv, external=True):
    """音量在別的地方被改了 (Spotify 自己的拉條、音量混音程式)：膠囊、各畫面都跟上。"""
    VOL["level"] = lv
    if not external:
        return
    t = state.get("track") or {}
    n = runtime.get("notch_obj")
    if n is not None:
        n.volume = (t.get("app", ""), lv, n.last_frame)
        n.push("volume", 1.4, level=lv, app=t.get("source") or "")
    volume_changed(lv, manual=True)


def volume_info():
    return {"level": VOL["level"], "ducked": VOL["ducked"] is not None}


def volume_changed(lv, manual=True):
    """音量變了 (任何地方調的)：記下來、通知所有畫面跳出「🔊 45%」。手動調整就取消「壓低」狀態。"""
    VOL["level"] = lv
    VOL["at"] = time.monotonic()
    if manual:
        VOL["ducked"] = None
    if LOOP is not None:
        msg = {"type": "volume", **volume_info()}
        LOOP.call_soon_threadsafe(lambda: asyncio.ensure_future(broadcast(msg)))


def _current_volume():
    eng = volume_engine()
    if eng is not None and eng.level is not None:
        return eng.level
    t = state.get("track")
    if not t:
        return None
    import audio_ctl
    return audio_ctl.get_volume(t.get("app", ""))


def _set_music_volume(lv, manual=True):
    """馬上更新畫面 (膠囊、各頁面)，真正套用交給背景引擎 (不會卡住、連續調只套用最後一次)。"""
    t = state.get("track")
    eng = volume_engine()
    if not t or eng is None:
        return None
    lv = eng.set(lv)
    n = runtime.get("notch_obj")
    if n is not None:
        n.volume = (t.get("app", ""), lv, n.last_frame)
        n.push("volume", 1.4, level=lv, app=t.get("source") or "")
    volume_changed(lv, manual)
    return lv


def music_volume(delta=0.0, level=None):
    """只調播放器自己的音量 (快捷鍵 / 主視窗 / 直播看板 / 舞台 / 膠囊滾輪)，膠囊會跳出音量條。level 是直接設成多少 (0~1)。"""
    if not state.get("track"):
        return None
    if level is None:
        cur = _current_volume()
        if cur is None:
            return None
        level = cur + delta
    return _set_music_volume(level)


runtime["music_volume"] = lambda delta: music_volume(delta)  # 浮動歌詞、膠囊滾輪用


def music_duck():
    """一鍵壓低音樂 (直播講話時)：降到 20% (本來就比 20% 小就再減半)；再按一次恢復原本的音量。"""
    if not state.get("track"):
        return None
    cur = _current_volume()
    if cur is None:
        return None
    if VOL["ducked"] is None:
        before = cur
        lv = _set_music_volume(0.2 if cur > 0.2 else cur * 0.5, manual=False)
        if lv is not None:
            VOL["ducked"] = before
    else:
        before, VOL["ducked"] = VOL["ducked"], None
        lv = _set_music_volume(before, manual=False)
    if lv is not None:
        volume_changed(lv, manual=False)
    return lv


def toggle_main_window():
    if window is None:
        return
    import ctypes
    u = ctypes.windll.user32
    u.FindWindowW.restype = ctypes.c_void_p
    h = u.FindWindowW(None, APP_NAME)
    if h and u.IsWindowVisible(ctypes.c_void_p(h)) and not u.IsIconic(ctypes.c_void_p(h)):
        window.hide()
    else:
        show_window()


def start_hotkeys():
    """全域快捷鍵 (Ctrl+Alt+…)：設定裡關掉就全部釋放，讓給別的程式。"""
    hk = runtime.get("hotkeys")
    if hk is not None:
        hk.stop()
        runtime["hotkeys"] = None
    if not config.get("hotkeys", True):
        return
    # 浮動歌詞的 Ctrl + Alt + ← / →：微調這首 (跟各畫面的 ← → 一樣)
    runtime["nudge"] = lambda d: LOOP and asyncio.run_coroutine_threadsafe(align_cmd("nudge", delta=d, by="hotkey"), LOOP)
    try:
        import hotkeys
        runtime["hotkeys"] = hotkeys.Hotkeys(custom=config.get("hotkey_map"), actions={
            "toggle": lambda: media_cmd("toggle"),
            "next": lambda: media_cmd("next"),
            "prev": lambda: media_cmd("prev"),
            "vol_up": lambda: music_volume(0.05),
            "vol_down": lambda: music_volume(-0.05),
            "duck": music_duck,
            "window": toggle_main_window,
            "stage": open_stage,
            "align": lambda: LOOP and asyncio.run_coroutine_threadsafe(align_cmd("tap", by="hotkey"), LOOP),
        }).start()
    except Exception as e:
        print("[hotkeys] disabled:", repr(e))


_mon_cache = [0.0, []]


def monitor_list():
    """螢幕清單 (設定裡的「顯示在」)；每 5 秒才重新列一次。"""
    if time.time() - _mon_cache[0] > 5:
        try:
            import screens
            _mon_cache[1] = [{"name": m["name"], "label": screens.label(m, i)} for i, m in enumerate(screens.monitors())]
        except Exception:
            _mon_cache[1] = []
        _mon_cache[0] = time.time()
    return _mon_cache[1]


CHAT = None
QUEUE = None


def queue_changed():
    """點歌單變了：馬上告訴所有畫面 (主視窗、OBS 點歌單)。哪個執行緒呼叫都可以。"""
    if LOOP is None or QUEUE is None:
        return
    msg = {"type": "queue", **QUEUE.snapshot()}
    LOOP.call_soon_threadsafe(lambda: asyncio.ensure_future(broadcast(msg)))


def queue_open_search(query):
    """換到下一首點歌時，在選好的平台打開搜尋 (網址在這裡組)。"""
    from urllib.parse import quote
    qc = queue_cfg()
    plat = qc.get("platform") or "auto"
    if plat == "none":
        return
    q = quote(f'{query} {qc.get("suffix") or ""}'.strip())
    if plat == "auto":
        t = state.get("track") or {}
        plat = "spotify" if t.get("source") == "Spotify" else "ytmusic"
    if plat == "spotify":
        try:
            os.startfile(f"spotify:search:{q}")
        except Exception:
            webbrowser.open(f"https://open.spotify.com/search/{q}")
    elif plat == "youtube":
        webbrowser.open(f"https://www.youtube.com/results?search_query={q}")
    else:
        webbrowser.open(f"https://music.youtube.com/search?q={q}")


def init_queue():
    global QUEUE
    try:
        import songqueue
        QUEUE = songqueue.SongQueue(DATA / "songqueue.json", queue_cfg, queue_changed, queue_open_search,
                                    lambda text: CHAT.say(text) if CHAT else None)
    except Exception as e:
        print("[queue] disabled:", repr(e))


def public_config():
    """送給網頁的設定：權杖不送出去 (OBS 的網頁也連得到 /ws)。"""
    c = dict(config)
    c["chat"] = {**config["chat"], "token": "", "has_token": bool(config["chat"].get("token"))}
    tl = config["translate"]  # 金鑰、email 不送給網頁 (OBS 的網頁也連得到 /ws)
    c["translate"] = {**tl, "deepl_key": "", "email": "", "has_key": bool(tl.get("deepl_key")), "has_email": bool(tl.get("email"))}
    c["cloud"] = {"enabled": config.get("cloud", {}).get("enabled", True)}  # 安裝 ID、管理密碼不送給網頁
    wx = config.get("weather") or {}
    c["weather"] = {"name": wx.get("name", ""), "where": wx.get("where", "")}  # 座標不送給網頁
    c["remote"] = {"enabled": bool(config["remote"].get("enabled"))}  # 配對碼只在設定頁問 /remote/info 時給
    return c


def start_chat():
    global CHAT
    try:
        import chat

        def now_playing():
            t = state.get("track")
            return (t["title"], t["artist"]) if t else None

        def on_ask(user, title, artist):  # 舞台 / OBS 跳出「現在播放」卡片
            asyncio.ensure_future(broadcast({"type": "chat_song", "user": user, "title": title, "artist": artist}))
        if CHAT is None:
            CHAT = chat.TwitchChat(lambda: config["chat"], now_playing, on_ask,
                                   on_request=lambda u, q, me: QUEUE.request(u, q, me) if QUEUE else None,
                                   request_cmds=lambda: config["queue"].get("cmds") or "",
                                   on_position=lambda u: QUEUE.position(u) if QUEUE else None)
        CHAT.restart(LOOP)
    except Exception as e:
        print("[chat] disabled:", repr(e))


def init_share():
    global SHARE, CLOUD, CLOUD_UP
    try:
        import cloud_fix
        CLOUD = cloud_fix.CloudFix(config, _norm, UA, save_config)
        CLOUD_UP = cloud_fix.AlignUploader(CLOUD)
    except Exception as e:
        print("[cloud] disabled:", repr(e))
    try:
        import share
        SHARE = share.Share(config, _norm, clean_title, clean_artist)
    except Exception as e:
        print("[share] disabled:", repr(e))


def share_everything():
    """剛設定好共享資料夾：把之前 AI 聽過的、手動指定的歌詞都放一份進去。回傳放了幾首。"""
    if SHARE is None or SHARE.folder() is None:
        return 0
    n = 0
    for k, res in list((AI.store if AI is not None else {}).items()):
        title, _, artist = k.partition("\u0000")
        if res.get("synced") and SHARE.put(title, artist, 0, res, "aligned" if res.get("ai") == "aligned" else "transcribed"):
            n += 1
    for k, res in list(lyrics.overrides.items()):
        title, _, artist = k.partition("\u0000")
        if res.get("synced") and SHARE.put(title, artist, 0, res, "manual"):
            n += 1
    return n


def net_loop():
    """網路斷線 / 恢復 → 膠囊提醒。用 Windows 自己的網路狀態 (不會另外連到外面)。
    斷超過 6 秒才算 (避免換 Wi-Fi、閃斷一下就跳)；恢復時只有之前提醒過斷線才說。"""
    try:
        import comtypes
        import comtypes.client
        comtypes.CoInitialize()
        nlm = comtypes.client.CreateObject("{DCB00C01-570F-4A9B-8D69-199FDBA5723B}", dynamic=True)
    except Exception as e:
        print("[net] disabled:", repr(e))
        return
    down_since, alerted = None, False
    while not quitting:
        try:
            ok = bool(nlm.IsConnectedToInternet)
        except Exception:
            ok = True
        now = time.time()
        if not ok:
            down_since = down_since or now
            if not alerted and now - down_since >= 6 and config.get("net_alert", True):
                runtime["net_event"] = "off"
                alerted = True
                print("[net] 網路斷線", flush=True)
        else:
            if alerted and config.get("net_alert", True):
                runtime["net_event"] = "on"
                print(f"[net] 網路恢復 (斷了 {now - down_since:.0f} 秒)", flush=True)
            down_since, alerted = None, False
        time.sleep(3)


def start_autopause():
    try:
        import autopause
        runtime["autopause"] = autopause.AutoPause(
            config, lambda: bool((state.get("track") or {}).get("playing")),
            lambda: media_cmd("pause"), lambda: media_cmd("play")).start()
    except Exception as e:
        print("[autopause] disabled:", repr(e))


def hotkeys_failed():
    hk = runtime.get("hotkeys")
    return list(hk.failed) if hk is not None else []


def hotkeys_table():
    hk = runtime.get("hotkeys")
    return hk.table() if hk is not None else None


def set_hotkey(act, combo):
    """改一個全域快捷鍵。回傳 {"ok": bool, "msg": 給人看的}。"""
    import hotkeys
    if act not in hotkeys.ACTIONS:
        return {"ok": False, "msg": "不認得這個動作"}
    hm = config.setdefault("hotkey_map", {})
    if combo is None:
        hm.pop(act, None)
        save_config()
        start_hotkeys()
        return {"ok": True, "msg": "已還原成預設"}
    c = hotkeys.normalize(str(combo))
    if c is None:
        return {"ok": False, "msg": "要包含 Ctrl、Alt 或 Win 其中一個，才不會吃掉平常打字"}
    if c in hotkeys.RESERVED:
        return {"ok": False, "msg": f"{hotkeys.label(c)} 是浮動歌詞在用的"}
    hk = runtime.get("hotkeys")
    for a, now in (hk.bound.items() if hk else []):
        if now == c and a != act:
            desc = next(d for _, x, d in hotkeys.KEYS if x == a)
            return {"ok": False, "msg": f"{hotkeys.label(c)} 已經是「{desc}」在用"}
    mine = hk.bound.get(act) if hk else None
    if c != mine and not hotkeys.try_register(c):
        return {"ok": False, "msg": f"{hotkeys.label(c)} 被別的程式佔用了，換一組試試"}
    if c == hotkeys.default(act):
        hm.pop(act, None)
    else:
        hm[act] = c
    save_config()
    start_hotkeys()
    return {"ok": True, "msg": f"改成 {hotkeys.label(c)}"}


def quit_app(icon=None):
    global quitting
    quitting = True
    diag.clean_exit()
    if STATS is not None:
        STATS.save()
    try:
        if wallpaper_window is not None:
            refresh_desktop()
    except Exception:
        pass
    try:
        if icon:
            icon.stop()
        if window is not None:
            window.destroy()
    finally:
        os._exit(0)


class WindowApi:
    """給網頁標題列按鈕呼叫 (window.pywebview.api.xxx)。"""

    def __init__(self):
        self._on_top = False
        self._normal_size = (1180, 800)

    def minimize(self):
        window.minimize()

    def hide(self):
        window.hide()  # 縮到系統匣，浮動歌詞照常運作
        close_hint()

    def toggle_maximize(self):
        # 看視窗真正的狀態 (標題列連點兩下是 Windows 自己放大的，不會經過這裡)
        import ctypes
        u = ctypes.windll.user32
        u.FindWindowW.restype = ctypes.c_void_p
        hwnd = u.FindWindowW(None, APP_NAME)
        if hwnd and u.IsZoomed(ctypes.c_void_p(hwnd)):
            window.restore()
        else:
            window.maximize()

    def drag(self):
        native_drag(APP_NAME)

    def pick_folder(self):
        """選擇共享資料夾 (Windows 的資料夾對話框)。"""
        import webview
        r = window.create_file_dialog(webview.FileDialog.FOLDER)
        return r[0] if r else ""

    def fullscreen(self):
        """F：主視窗全螢幕 / 還原 (網頁的全螢幕在 App 視窗裡沒有作用)。
        不用 pywebview 的 toggle_fullscreen：它還原時一律變成「一般大小」、外框樣式也會被蓋掉，
        原本是放大的視窗回不去。這裡自己記住視窗位置 (含放大狀態)，還原時原封不動放回去。"""
        if getattr(window.native, "is_fullscreen", False):
            self.exit_fullscreen()
        else:
            self._enter_fullscreen()

    def _hwnd(self):
        import ctypes, ctypes.wintypes as wt
        u = ctypes.windll.user32
        u.FindWindowW.restype = wt.HWND
        return u.FindWindowW(None, APP_NAME)

    def _enter_fullscreen(self):
        import ctypes, ctypes.wintypes as wt
        u = ctypes.windll.user32
        hwnd = self._hwnd()
        if not hwnd:
            return

        class WINDOWPLACEMENT(ctypes.Structure):
            _fields_ = [("length", wt.UINT), ("flags", wt.UINT), ("showCmd", wt.UINT), ("ptMinPosition", wt.POINT),
                        ("ptMaxPosition", wt.POINT), ("rcNormalPosition", wt.RECT)]

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]
        wp = WINDOWPLACEMENT()
        wp.length = ctypes.sizeof(WINDOWPLACEMENT)
        u.GetWindowPlacement(hwnd, ctypes.byref(wp))
        style = u.GetWindowLongW(hwnd, -16)
        self._fs_saved = (wp, style)
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        u.GetMonitorInfoW(u.MonitorFromWindow(hwnd, 2), ctypes.byref(mi))
        r = mi.rcMonitor
        if style & 0x01000000:  # 放大中：先還原成一般視窗 (不然 Windows 會留著放大的外框)
            u.ShowWindow(hwnd, 1)
        # 拿掉標題列 / 外框 (CAPTION | THICKFRAME)，蓋滿整個螢幕
        u.SetWindowLongW(hwnd, -16, style & ~(0x00C00000 | 0x00040000) & ~0x01000000)
        u.SetWindowPos(hwnd, None, r.left, r.top, r.right - r.left, r.bottom - r.top, 0x0020 | 0x0004 | 0x0040)  # FRAMECHANGED|NOZORDER|SHOWWINDOW
        window.native.is_fullscreen = True

    def exit_fullscreen(self):
        if not getattr(window.native, "is_fullscreen", False):
            return False
        import ctypes
        u = ctypes.windll.user32
        hwnd = self._hwnd()
        saved = getattr(self, "_fs_saved", None)
        window.native.is_fullscreen = False
        if hwnd and saved:
            wp, style = saved
            u.SetWindowLongW(hwnd, -16, style & ~0x01000000)
            u.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x0020 | 0x0001 | 0x0002 | 0x0004)  # FRAMECHANGED，位置交給下面
            u.SetWindowPlacement(hwnd, ctypes.byref(wp))  # 原本的位置、大小、是不是放大，一起放回去
        self._restyle()
        return True

    def _restyle(self):
        """離開全螢幕後 WinForms 會把外框樣式蓋掉，要加回來 (四邊可拉、貼齊)。"""
        ch = runtime.get("chrome")
        if ch is not None and not getattr(window.native, "is_fullscreen", False):
            from System import Action
            window.native.BeginInvoke(Action(ch.restyle))

    def toggle_on_top(self):
        self._on_top = on = not self._on_top
        # 不能用 window.on_top = ...：pywebview 會在這條 (js_api) 執行緒直接改 WinForms 的 TopMost，
        # 跨執行緒改視窗 → 整個程式卡死 (Windows 回報「沒有回應」)。直接用 Win32 非同步設定，不會等 UI 執行緒。
        import ctypes, ctypes.wintypes as wt
        u = ctypes.windll.user32
        u.FindWindowW.restype = wt.HWND
        u.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
        hwnd = u.FindWindowW(None, APP_NAME)
        if hwnd:
            # HWND_TOPMOST(-1) / HWND_NOTOPMOST(-2)；SWP_NOSIZE|NOMOVE|NOACTIVATE|ASYNCWINDOWPOS
            u.SetWindowPos(hwnd, wt.HWND(-1 if on else -2), 0, 0, 0, 0, 0x1 | 0x2 | 0x10 | 0x4000)
        return on

    def notch(self):
        """膠囊按鈕：主視窗收起來，只留螢幕頂端的小膠囊。"""
        to_notch()


def make_app():
    app = web.Application(client_max_size=40 * 1024 * 1024)  # 背景圖片可能比較大
    app.router.add_get("/", index)
    app.router.add_get("/ws", ws_handler)
    app.router.add_get("/art", art_handler)

    async def spotify_back(request):  # 在瀏覽器按同意之後，Spotify 轉回來這裡
        ok, msg = await SPOT.finish(request.query) if SPOT is not None else (False, "Hummi 還沒準備好，請再試一次。")
        page = (f'<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><title>Hummi 哼哼</title><meta name="viewport" content="width=device-width">'
                '<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0b0b12;color:#f3f0ff;font:500 17px/1.7 "Segoe UI","Microsoft JhengHei",sans-serif}'
                'main{text-align:center;padding:40px 48px;border-radius:24px;background:rgba(255,255,255,.05);border:1px solid rgba(255,255,255,.1);max-width:420px}'
                'img{width:64px;height:64px;border-radius:16px}h1{font-size:22px;margin:16px 0 6px}p{margin:0;color:#b9b2d0}</style>'
                f'<main><img src="/icon.png" alt=""><h1>{"Spotify 連好了" if ok else "還沒連上 Spotify"}</h1><p>{msg}</p></main></html>')
        return web.Response(text=page, content_type="text/html", headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
    app.router.add_get("/spotify/callback", spotify_back)

    import playercap  # 內嵌 Folia 歌詞效果的資料來源 (PlayerCap 格式) + /folia/ 靜態檔
    hub = playercap.PlayerCapHub(state, config, VERSION)
    hub.port = PORT
    hub.routes(app, WEB)  # /folia/ = web/folia_web
    app["playercap"] = hub

    async def stage_page(request):
        return web.FileResponse(WEB / "stage.html", headers={"Cache-Control": "no-store"})
    app.router.add_get("/stage", stage_page)

    async def prompter_page(request):
        return web.FileResponse(WEB / "prompter.html", headers={"Cache-Control": "no-store"})
    app.router.add_get("/prompter", prompter_page)

    async def align_js(request):  # 按一下對齊 (主視窗、看板、舞台共用)
        return web.FileResponse(WEB / "align.js", headers={"Cache-Control": "no-store", "Content-Type": "text/javascript; charset=utf-8"})
    app.router.add_get("/align.js", align_js)

    async def breaks_js(request):  # 長歌詞在換氣的地方換行 (主視窗、看板共用)
        return web.FileResponse(WEB / "breaks.js", headers={"Cache-Control": "no-store", "Content-Type": "text/javascript; charset=utf-8"})
    app.router.add_get("/breaks.js", breaks_js)

    # 3D 唱盤版面：three.js (web/vendor/three) 和唱盤模型、環境光 (web/deck)
    types = {".js": "text/javascript; charset=utf-8", ".glb": "model/gltf-binary", ".hdr": "application/octet-stream",
             ".webp": "image/webp", ".avif": "image/avif", ".json": "application/json"}   # 照片模式：Blender 拍好的唱盤照片和鏡頭資料

    def static_dir(folder):
        async def handler(request):
            p = folder / request.match_info["name"]
            if p.parent != folder or p.suffix not in types or not p.is_file():
                raise web.HTTPNotFound()
            return web.FileResponse(p, headers={"Content-Type": types[p.suffix], "Cache-Control": "no-cache"})
        return handler
    app.router.add_get("/vendor/three/{name}", static_dir(WEB / "vendor" / "three"))
    app.router.add_get("/deck/{name}", static_dir(WEB / "deck"))

    async def queue_page(request):  # OBS 用的點歌單 (透明背景)
        return web.FileResponse(WEB / "queue.html", headers={"Cache-Control": "no-store"})
    app.router.add_get("/queue", queue_page)

    async def remote_info_page(request):  # 設定 › 手機遙控 (QR、配對碼、連著的手機)
        return web.json_response(remote_info())
    app.router.add_get("/remote/info", remote_info_page)

    async def icon_png(request):
        return web.FileResponse(ASSETS / "icon.png", headers={"Cache-Control": "no-cache"})  # 換圖示後馬上看得到 (之前快取一天)
    app.router.add_get("/icon.png", icon_png)

    async def show(request):
        show_window()
        return web.Response(text="ok")
    app.router.add_get("/show", show)

    async def font_list(request):
        import fonts
        items = await asyncio.get_running_loop().run_in_executor(None, fonts.listing)
        return web.json_response(items)
    app.router.add_get("/fonts", font_list)

    # ───── 歌詞：手動搜尋 / 指定 / 匯入 ─────
    async def lyr_search(request):
        t = state["track"] or {}
        title = request.query.get("title", "").strip()
        artist = request.query.get("artist", "").strip()
        if not title:
            return web.json_response([])
        cands = await lyrics.search(title, artist, limit=10)
        ranked = lyrics.rank(cands, title, artist, None, strict=False)
        dur = t.get("duration") or 0
        ranked.sort(key=lambda c: (abs((c.get("duration") or 0) - dur) > 10 if dur and c.get("duration") else False))
        return web.json_response(ranked[:30])

    async def apply_override(result, extra=()):
        t = state["track"]
        if not t:
            return web.json_response({"ok": False, "error": "沒有正在播放的歌曲"}, status=400)
        if result["lines"]:
            result["lines"] = clean_lines(result["lines"], t["title"], t["artist"], *extra)
        result = traditionalize(result)
        lyrics.set_override(t["title"], t["artist"], result)
        if SHARE is not None and result.get("synced"):
            asyncio.ensure_future(asyncio.to_thread(SHARE.put, t["title"], t["artist"], t.get("duration") or 0,
                                                    result, "manual"))
        if AI is not None:
            AI.set_job(None)
        state["lyrics"] = ALIGN.apply({"track_id": t["track_id"], **result, "override": True}, t)
        schedule_translation()
        await broadcast({"type": "lyrics", **lyr_view(state["lyrics"])})
        return web.json_response({"ok": True, "source": result["source"], "synced": result["synced"]})

    async def lyr_use(request):
        c = await request.json()
        if c.get("source") not in ("lrclib", "netease", "kugou", "qq", "lyricsplus"):
            return web.json_response({"ok": False, "error": "未知來源"}, status=400)
        res = await lyrics.fetch(c)
        if not res or not res["lines"]:
            return web.json_response({"ok": False, "error": "這個版本沒有歌詞內容，換一個試試"}, status=404)
        out = await apply_override(res, (str(c.get("title") or ""), str(c.get("artist") or "")))
        t = state["track"]
        ref = CLOUD.ref(c) if CLOUD is not None else None
        if t and ref and res.get("synced"):  # 分享給其他使用者：這首換成這個版本
            asyncio.ensure_future(CLOUD.vote(t["title"], t["artist"], "pick", ref))
        return out

    async def lyr_import(request):
        d = await request.json()
        text = str(d.get("text") or "")[:200_000]
        if not text.strip():
            return web.json_response({"ok": False, "error": "內容是空的"}, status=400)
        return await apply_override(Lyrics.from_text(text))

    async def lyr_reset(request):
        t = state["track"]
        if t:
            lyrics.clear_override(t["title"], t["artist"])
            if CLOUD is not None:  # 收回自己分享的版本
                asyncio.ensure_future(CLOUD.vote(t["title"], t["artist"], "pick", ""))
            state["lyrics"] = None
            await broadcast({"type": "lyrics", "track_id": t["track_id"], "loading": True, "lines": []})
            asyncio.create_task(fetch_lyrics(t))
        return web.json_response({"ok": True})

    async def lyr_versions(request):
        """歌詞選單的「其他版本」：同一首歌在各網站上內容不一樣的同步歌詞 (完整版、TV 版、別的語言…)，
        內容一樣的只列一次，跟現在這份一樣的標「目前」。"""
        t = state["track"]
        if not t:
            return web.json_response({"versions": []})
        cur = state.get("lyrics") or {}
        title, artist = (cur.get("inst_pair") or [None, None]) if cur.get("inst_pair") else (t["title"], t["artist"])
        title, artist = clean_title(title), clean_artist(artist)
        dur = t.get("duration") or 0
        try:
            cands = await lyrics.search(title, artist, limit=12, duration=dur or None)
            if not cands and artist:
                cands = await lyrics.search(title, "", limit=12, duration=dur or None)
        except Exception as e:
            print("[versions]", repr(e), flush=True)
            return web.json_response({"versions": [], "error": "搜尋失敗，請檢查網路"})
        ranked = [c for c in lyrics.rank(cands, title, artist, dur or None, strict=False)
                  if c.get("synced") is not False and (not dur or not c.get("duration") or abs(c["duration"] - dur) <= 40)][:10]

        def texts(lines):
            return [_norm(l.get("text") or "") for l in lines if _norm(l.get("text") or "")]

        def same(a, b):
            if not a or not b:
                return False
            sa, sb = set(a), set(b)
            return len(sa & sb) / max(1, len(sa | sb)) >= 0.85 and abs(len(a) - len(b)) <= max(2, len(a) // 10)

        async def get(c):
            try:
                r = await asyncio.wait_for(lyrics.fetch(c), 6)
            except Exception:
                return None
            if not (r and r.get("synced") and r.get("lines")):
                return None
            return traditionalize({**r, "lines": clean_lines(r["lines"], title, artist)})
        got = await asyncio.gather(*(get(c) for c in ranked))
        now = texts(cur.get("lines") or [])
        out, seen = [], []
        for c, r in zip(ranked, got):
            if not r:
                continue
            tx = texts(r["lines"])
            if len(tx) < 3 or any(same(tx, x) for x in seen):
                continue
            seen.append(tx)
            last = max((l.get("t") or 0) for l in r["lines"])
            out.append({"cand": c, "source": SOURCES.get(c.get("source"), c.get("source")), "title": c.get("title"),
                        "artist": c.get("artist"), "duration": c.get("duration"), "lines": len(tx),
                        "end": round(last), "current": same(tx, now)})
        out.sort(key=lambda v: (not v["current"], abs((v["duration"] or dur) - dur) if dur else 0))
        return web.json_response({"versions": out[:6], "duration": dur})

    async def diag_export(request):
        """設定 → 一般 → 匯出診斷檔：做一個 zip 放到桌面，並在檔案總管裡選起來。"""
        try:
            path = await asyncio.to_thread(diag.export, config, VERSION, {
                "hotkeys": hotkeys_table(), "hotkeys_failed": hotkeys_failed(), "monitors": monitor_list(),
                "track_source": (state.get("track") or {}).get("source"),
                "ai": AI.status if AI is not None else None})
        except Exception as e:
            print("[diag]", repr(e), flush=True)
            return web.json_response({"ok": False, "error": f"做不出診斷檔：{e}"}, status=500)
        if "--headless" not in sys.argv:
            import subprocess
            subprocess.Popen(["explorer", "/select,", path])
        diag.state["last_unclean"] = False  # 匯出了就不用再提醒
        return web.json_response({"ok": True, "path": path, "name": os.path.basename(path)})

    async def lyr_find(request):
        return web.json_response(await find_by_lyric(request.query.get("q", "").strip()[:120]))

    async def lyr_open(request):
        d = await request.json()
        open_in_player(str(d.get("title") or ""), str(d.get("artist") or ""), str(d.get("where") or "spotify"))
        return web.json_response({"ok": True})

    async def lyr_publish(request):
        """把目前這首歌的同步歌詞上傳到 LRCLIB (公開資料庫)。"""
        t, cur = state["track"], state["lyrics"] or {}
        if not t or not cur.get("synced") or not cur.get("lines") or cur.get("track_id") != t["track_id"]:
            return web.json_response({"ok": False, "error": "這首歌現在沒有同步歌詞"})
        if cur.get("ai") == "live":  # 還在邊聽邊寫 / 邊對時：不是最後的結果，不要傳到公開資料庫
            return web.json_response({"ok": False, "error": "AI 還在聽這首歌，整首播完再上傳"})
        import share
        try:
            ok, msg = await share.publish_lrclib(await lyrics.session(), UA, clean_title(t["title"]),
                                                 clean_artist(t["artist"]), t.get("album") or "",
                                                 t.get("duration") or 0, song_align.true_lines(cur))
        except Exception as e:
            ok, msg = False, f"上傳失敗：{e!r}"[:160]
        return web.json_response({"ok": ok, "error": "" if ok else msg, "msg": msg})

    async def share_status(request):
        total = await asyncio.to_thread(SHARE.count) if SHARE else 0
        return web.json_response({"folder": config["share"]["folder"], "ok": bool(SHARE and SHARE.folder()), "total": total})

    app.router.add_post("/lyrics/publish", lyr_publish)
    app.router.add_get("/share/status", share_status)
    app.router.add_get("/lyrics/find", lyr_find)
    app.router.add_get("/lyrics/versions", lyr_versions)
    app.router.add_post("/diag/export", diag_export)
    app.router.add_post("/lyrics/open", lyr_open)
    app.router.add_get("/lyrics/search", lyr_search)
    app.router.add_post("/lyrics/use", lyr_use)
    app.router.add_post("/lyrics/import", lyr_import)
    app.router.add_post("/lyrics/reset", lyr_reset)

    # ───── 自訂背景圖片 ─────
    bg_dir = DATA / "backgrounds"

    async def bg_upload(request):
        ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif", "image/webp": ".webp"}.get(
            request.content_type)
        if not ext:
            return web.json_response({"ok": False, "error": "只支援 JPG、PNG、GIF、WebP"}, status=400)
        data = await request.read()
        bg_dir.mkdir(parents=True, exist_ok=True)
        old = config["background"].get("image")
        name = f"bg_{int(time.time())}{ext}"
        (bg_dir / name).write_bytes(data)
        if old and old != name:  # 只保留目前用的那張
            try:
                (bg_dir / Path(old).name).unlink()
            except OSError:
                pass
        config["background"].update(image=name, mode="image")
        config_changed()
        return web.json_response({"ok": True, "image": name})

    async def bg_file(request):
        f = bg_dir / Path(request.match_info["name"]).name  # 只取檔名，避免路徑跳脫
        if not f.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(f, headers={"Cache-Control": "max-age=31536000"})

    app.router.add_post("/background", bg_upload)
    app.router.add_get("/bg/{name}", bg_file)
    app.on_startup.append(on_startup)
    return app


def serve_in_thread(ready: threading.Event):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    runner = web.AppRunner(make_app())
    loop.run_until_complete(runner.setup())
    loop.run_until_complete(web.TCPSite(runner, "127.0.0.1", PORT).start())
    ready.set()
    loop.run_forever()


def consume_startup_show_state():
    """Windows 會把啟動者指定的「最小化/隱藏」套用在程式第一次 ShowWindow 上。
    先用一個用完即丟的視窗把它吃掉，主視窗才會正常顯示。"""
    import ctypes
    u = ctypes.windll.user32
    u.CreateWindowExW.restype = ctypes.c_void_p
    u.CreateWindowExW.argtypes = [ctypes.c_uint, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint] + \
        [ctypes.c_int] * 4 + [ctypes.c_void_p] * 4
    u.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
    u.DestroyWindow.argtypes = [ctypes.c_void_p]
    h = u.CreateWindowExW(0, "STATIC", "", 0, 0, 0, 0, 0, None, None, None, None)
    if h:
        u.ShowWindow(h, 0)
        u.DestroyWindow(h)


def _selftest_decode():
    """Windows 內建解碼器：WAV 一定能解；有網路的話再解一段 Apple 試聽 (m4a)。"""
    import wave
    import numpy as np
    import mf_decode
    sr = 44100
    tone = (np.sin(2 * np.pi * 440 * np.arange(sr) / sr) * 12000).astype("<i2")
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(tone.tobytes())
    a = mf_decode.decode(b.getvalue(), 16000)
    good = abs(len(a) - 16000) < 400
    try:
        import urllib.request
        d = json.load(urllib.request.urlopen("https://itunes.apple.com/search?term=YOASOBI&media=music&limit=1", timeout=10))
        m4a = urllib.request.urlopen(d["results"][0]["previewUrl"], timeout=15).read()
        n = len(mf_decode.decode(m4a, 16000)) / 16000
        print(f"[selftest] m4a preview decoded: {n:.1f}s", flush=True)
        good &= n > 20
    except OSError as e:
        print("[selftest] m4a skipped (no network)", repr(e), flush=True)
    return good


def _selftest_whisper():
    import ai_lyrics
    ai_lyrics._stub_av()
    from faster_whisper import WhisperModel  # noqa: F401
    import ctranslate2
    return bool(ctranslate2.__version__)


def already_running():
    """已經開著的話，叫它把視窗拿出來就好。"""
    import urllib.request
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{PORT}/show", timeout=1)
        return True
    except Exception:
        return False


def set_dpi_awareness():
    """在任何視窗建立前設定一次，主視窗和浮動歌詞才會用同一套縮放。"""
    import ctypes
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # Per-monitor v2
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass


def main():
    global window
    init_share()
    set_dpi_awareness()
    try:
        # 程式忙的時候 (電腦在跑遊戲、開別的程式)，膠囊 / 浮動歌詞的執行緒可能幾秒沒回應，
        # Windows 就會蓋一個「沒有回應」的殘影視窗在上面：透明視窗的殘影是一整塊黑框，而且常常不會消失。
        # 這兩個視窗不需要那個殘影，整個關掉。
        import ctypes
        ctypes.windll.user32.DisableProcessWindowsGhosting()
    except Exception:
        pass
    if "--selftest" in sys.argv:  # 打包後的快速檢查 (不開視窗、不下載模型)：重要元件都載得進來，結果寫在 app.log
        ok = True
        for name, fn in [("decode", _selftest_decode), ("whisper-import", _selftest_whisper),
                         ("hotkeys", lambda: __import__("hotkeys").parse("Ctrl+Alt+M") is not None),
                         ("winrt-media", lambda: bool(SessionManager)),
                         ("lunar", lambda: __import__("cards").lunar_text(datetime(2026, 2, 17).date()) == "農曆正月初一"),
                         ("psutil", lambda: __import__("psutil").cpu_percent(0.1) >= 0)]:
            try:
                r = fn()
                print(f"[selftest] {name}: {'OK' if r else 'FAIL'}", flush=True)
                ok &= bool(r)
            except Exception as e:
                print(f"[selftest] {name}: FAIL {e!r}", flush=True)
                ok = False
        print("[selftest] ALL OK" if ok else "[selftest] SOME FAILED", flush=True)
        diag.clean_exit()
        return
    if "--ai-selftest" in sys.argv:  # 檢查 AI 元件：下載 (需要時)、載入模型、跑一次辨識，結果寫在 app.log
        import ai_lyrics
        import numpy as np
        eng = ai_lyrics.AIEngine.__new__(ai_lyrics.AIEngine)
        eng.status, eng.device = {}, None
        eng._set_status = lambda st, detail="", progress=None: print("[selftest]", st, detail,
                                                                     f"{progress:.0%}" if progress else "", flush=True)
        t0 = time.time()
        eng.model = eng._load_model()
        job = ai_lyrics.Job({"track_id": "t", "title": "test", "artist": "", "duration": 60}, "t", None)
        eng._transcribe(np.zeros(16000 * 3, np.float32), job)
        print(f"[selftest] OK device={eng.device} in {time.time() - t0:.1f}s", flush=True)
        return
    import overlay
    import notch
    import fonts
    fonts.start(str(DATA / "fonts_cache.json"))

    def _fonts_ready():  # 字體清單掃完後，讓浮動歌詞重新套用自選字體
        fonts._ready.wait(60)
        runtime["cfg_version"] += 1
    threading.Thread(target=_fonts_ready, daemon=True).start()
    migrate_startup_shortcut()
    try:
        init_whatsnew()
    except Exception as e:
        print("[whatsnew]", repr(e))
    if "--web" in sys.argv:  # 只開伺服器 (除錯用，用瀏覽器看)
        if "--headless" not in sys.argv:  # --headless：測試用，不開浮動歌詞和系統匣 (不跟已安裝的版本重複)
            threading.Thread(target=overlay.run, args=(state, config, runtime, save_config), daemon=True).start()
            start_notch()
            start_tray()
        if "--hotkeys" in sys.argv:  # 測試快捷鍵表用
            start_hotkeys()
        print(f"🎵 Hummi → http://localhost:{PORT}", flush=True)
        web.run_app(make_app(), host="127.0.0.1", port=PORT, print=None)
        return

    if already_running():
        return
    consume_startup_show_state()
    import webview
    ready = threading.Event()
    threading.Thread(target=serve_in_thread, args=(ready,), daemon=True).start()
    ready.wait(10)
    threading.Thread(target=overlay.run, args=(state, config, runtime, save_config), daemon=True).start()
    start_notch()
    start_tray()
    start_hotkeys()
    start_autopause()
    threading.Thread(target=net_loop, daemon=True).start()

    window = webview.create_window(
        APP_NAME, f"http://127.0.0.1:{PORT}/?app=1&v={VERSION}",
        width=1180, height=800, min_size=(380, 420),
        frameless=True, easy_drag=False, background_color="#0b0b12", js_api=WindowApi(),
    )

    def on_closing():
        if quitting:
            return True
        window.hide()  # 關閉 = 縮到系統匣
        close_hint()
        return False
    window.events.closing += on_closing

    background = "--background" in sys.argv  # 開機自動啟動：只留系統匣 + 浮動歌詞

    def on_shown():
        # 保險：不管怎麼被啟動，都以正常大小建立 (縮小狀態下 WebView2 會空白)
        window.restore()
        window.resize(1180, 800)
        apply_window_style()
        g = config.get("window")
        if g:  # 上次的位置和大小 (含放大)
            import winchrome
            winchrome.set_placement(main_hwnd(), g, show=not background)
        threading.Thread(target=placement_loop, daemon=True).start()
        threading.Thread(target=perf_loop, daemon=True).start()
        if config["wallpaper"]["enabled"]:
            threading.Thread(target=sync_wallpaper, daemon=True).start()
        if background:
            window.hide()  # 先以正常大小建立好再藏起來，之後從系統匣叫出來才不會空白
    window.events.shown += on_shown
    window.events.loaded += lambda: enable_drag_regions(window)
    webview.start(private_mode=False, storage_path=str(DATA / ".webview"))
    quit_app()


if __name__ == "__main__":
    main()
