"""
膠囊模式 — 螢幕頂端中間的黑色小膠囊。
平常縮成一條：封面 + 現在唱到的這句歌詞 + 跟著音樂跳的頻譜條；滑鼠移上去就展開成迷你播放器
(模糊封面背景、歌名、卡拉OK歌詞、進度條、上一首 / 播放 / 下一首、裝置電量、回到主視窗)。
會自己「長出來」通知你的事 (Live Activity)：
  換歌 → 彈出封面和歌名；藍牙耳機 / 手把連上 → 電量圓環；裝置快沒電 → 紅色提醒；筆電插上電源；調音量。
手勢：在膠囊上滾輪 = 只調播放器自己的音量；觸控板左右滑 = 上一首 / 下一首。
跟浮動歌詞一樣用分層視窗 (layered window) 畫，透明的地方滑鼠會直接穿過去；全螢幕遊戲時自動藏起來。
膠囊內容用 2 倍解析度畫再縮小，邊緣和圖示才會細緻。
"""
import ctypes
import ctypes.wintypes as wt
import io
import math
import os
import random
import threading
import time

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from overlay import (BITMAPINFOHEADER, BLENDFUNCTION, FONT_DIR, HWND_TOPMOST, SWP_NOACTIVATE, SWP_NOMOVE,
                     SWP_NOSIZE, WNDCLASSEXW, WNDPROC, WS_EX_LAYERED, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW,
                     WS_EX_TOPMOST, WS_POPUP, gdi32, kernel32, user32)

WM_LBUTTONUP, WM_RBUTTONUP, WM_MOUSEACTIVATE = 0x202, 0x205, 0x21
WM_MOUSEWHEEL, WM_MOUSEHWHEEL = 0x20A, 0x20E
MA_NOACTIVATE = 3
user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
_anim = [True, 0.0]


def animations_on():
    """Windows 設定 → 協助工具 → 視覺效果 →「動畫效果」關掉時就不做裝飾動畫 (每 5 秒查一次)。"""
    now = time.monotonic()
    if now - _anim[1] > 5:
        v = wt.BOOL(1)
        try:
            ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(v), 0)  # SPI_GETCLIENTAREAANIMATION
            _anim[0] = bool(v.value)
        except Exception:
            pass
        _anim[1] = now
    return _anim[0]
user32.GetForegroundWindow.restype = wt.HWND
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetKeyState.restype = ctypes.c_short

SS = 2                           # 膠囊內容的超取樣倍數
# 尺寸 (dp，乘上螢幕縮放)
WIN_W, WIN_H = 640, 236          # 視窗本身 (最大展開 + 邊緣)
MIN_W, MAX_W, PILL_H = 196, 560, 36
CV, CVM = 27, 4.5                # 收起來的封面大小、離膠囊邊緣多遠 (上、左、下都一樣，弧度才同心)
BIG, BIGM = 100, 16              # 展開後的封面大小、離邊緣多遠
EXP_W, EXP_H, DEV_ROW = 460, 186, 36
BLOOM_T = 0.45                   # 換頁時新頁從中間開出來要多久 (秒)
DOTS_H = 14                      # 翻頁小圓點那一列
EAR = 10                         # 頂端兩側往外彎的小弧
FLOAT_GAP = 6                    # 浮動膠囊離螢幕上緣多遠 (dp)
RELAY_S = 10.0                   # 換歌接力：最後幾秒開始露出下一首的封面
BAR_W, BAR_H = 220, 6            # 極簡細條收起來的大小 (dp)
# 跟著主題：(底色, 邊框)；字一律是白的，所以底色都要夠深
THEME_FILL = {
    "night": ((24, 16, 48), (150, 120, 255, 80)),
    "dawn": ((46, 52, 70), (215, 222, 240, 130)),
    "mono": ((0, 0, 0), (255, 255, 255, 70)),
    "neon": ((10, 8, 34), (34, 240, 255, 170)),
    "paper": ((60, 44, 30), (240, 226, 196, 140)),
    "oasis": ((18, 18, 18), (43, 212, 107, 150)),
    "crimson": ((40, 16, 22), (255, 55, 95, 130)),
    "cassette": ((42, 32, 22), (255, 159, 28, 150)),
    "vapor": ((36, 12, 52), (255, 113, 206, 160)),
    "ocean": ((6, 26, 44), (76, 201, 240, 140)),
    "sakura": ((70, 34, 50), (255, 200, 220, 150)),
    "matcha": ((34, 48, 28), (214, 232, 190, 140)),
}
FILL = (0, 0, 0, 255)

GREEN, AMBER, RED = (48, 209, 88), (255, 176, 32), (255, 69, 58)

# Windows 11 Fluent 圖示 (Win10 用 MDL2，字碼一樣)
GLYPH = {"play": "", "pause": "", "prev": "", "next": "", "window": "",
         "headphones": "", "controller": "", "mouse": "", "keyboard": "", "phone": "",
         "laptop": "", "speaker": "", "device": "", "pen": "", "bluetooth": "",
         "vol0": "", "vol1": "", "vol2": "", "vol3": "", "charging": "",
         "settings": "", "back": "", "chevron": "", "download": "", "star": "",
         "timer": "\uE916", "wifi": "\uE701", "wifi_off": "\uEB5E", "bell": "\uEA8F"}

# 膠囊裡的設定頁：(key, 標籤)
SETTINGS = [("cat", "哼哼貓 (關 = 音量條)"), ("clock", "時間和天氣"), ("peek", "換歌時彈出"), ("spectrum", "真實頻譜光暈"), ("battery", "裝置電量"), ("gestures", "滾輪 / 滑動手勢"),
            ("overlay", "浮動歌詞"), ("ai", "AI 歌詞"), ("folia", "送到 Folia 舞台"), ("autostart", "開機自動啟動")]

DEFAULT_OPTS = {"battery": True, "peek": True, "spectrum": True, "gestures": True, "cat": True, "clock": True, "vinyl": True}
TIMER_PRESETS = (1, 3, 5, 10, 15, 25, 30, 45, 60)  # 分鐘
URGENT = ("timer", "net_off", "net_on", "low", "alert")      # 遊戲中也要彈出來的提醒
ORANGE = (255, 159, 10)


def clamp(x, a, b):
    return a if x < a else b if x > b else x


def ease_out(k):
    k = clamp(k, 0, 1)
    return 1 - (1 - k) ** 3


def scale_alpha(img, k):
    """整張圖變淡 (回傳新的一張)。"""
    if k >= 0.999:
        return img
    out = img.copy()
    out.putalpha(img.getchannel("A").point(lambda v: int(v * clamp(k, 0, 1))))
    return out


def smooth_box(x0, y0, x1, y1, a, n):
    """圓角矩形的外框點。n = 2 是正圓角；大一點是「連續弧角」(直邊慢慢彎進去，不會在接點突然轉彎)。"""
    a = max(0.5, min(a, (x1 - x0) / 2, (y1 - y0) / 2))
    q = [(1 - math.cos(i / 20 * math.pi / 2) ** (2 / n), 1 - math.sin(i / 20 * math.pi / 2) ** (2 / n)) for i in range(21)]
    q = [(a * u, a * v) for u, v in q]  # 左上角：從左邊直線往上邊走
    return [(x0 + u, y0 + v) for u, v in q] + [(x1 - u, y0 + v) for u, v in reversed(q)] \
        + [(x1 - u, y1 - v) for u, v in q] + [(x0 + u, y1 - v) for u, v in reversed(q)]


def corner(w, h, r):
    """這個大小該用多大的弧、多方：收起來的膠囊兩端是正圓，展開後是連續弧角。"""
    k = clamp((h / 2 - r) / max(1, h / 3), 0, 1)
    return r * (1 + 0.3 * k), 2 + 0.7 * k


# ───── 字體：膠囊一律用系統介面字體，跟 Windows 本身的質感一致 ─────
_fc = {}


def _load(path, size, index=0, weight=None):
    f = ImageFont.truetype(path, size, index=index)
    if weight:
        try:
            axes = f.get_variation_axes()
            f.set_variation_by_axes([weight if a.get("name") in (b"Weight", "Weight") else a["default"] for a in axes])
        except Exception:
            pass
    return f


def ui_font(text, size, weight=600):
    """weight: 400 一般 / 600 半粗 / 700 粗。中文用 Noto Sans TC (Windows 11 內建，有真正的半粗體；沒有就用微軟正黑體 UI)，英文用 Segoe UI Variable。"""
    if any("가" <= c <= "힯" for c in text):
        kind = "ko"
    elif any(ord(c) >= 0x2E80 for c in text):
        kind = "cjk"
    else:
        kind = "latin"
    key = (kind, size, weight)
    if key in _fc:
        return _fc[key]
    bold = weight >= 600
    tries = {
        "latin": [("SegUIVar.ttf", 0, weight), ("segoeuib.ttf" if bold else "segoeui.ttf", 0, None)],
        "cjk": [("NotoSansTC-VF.ttf", 0, weight), ("msjhbd.ttc" if bold else "msjh.ttc", 1, None), ("msyhbd.ttc" if bold else "msyh.ttc", 1, None)],
        "ko": [("malgunbd.ttf" if bold else "malgun.ttf", 0, None)],
    }[kind] + [("msjh.ttc", 0, None)]
    f = None
    for name, idx, w in tries:
        p = os.path.join(FONT_DIR, name)
        if os.path.exists(p):
            try:
                f = _load(p, size, idx, w)
                break
            except Exception:
                continue
    _fc[key] = f or ImageFont.load_default(size)
    return _fc[key]


# ───── 迷你唱盤 (展開時取代封面)：Blender 俯視渲染的唱片 / 軸心+唱臂架 / 唱臂，三層 490×390 ─────
VINYL_C, VINYL_RL = (176.0, 216.0), 55.5      # 唱片中心、標籤半徑 (素材像素)
VINYL_PIVOT, VINYL_PARK = (424.08, 91.34), 26.0  # 唱臂轉軸、暫停時唱臂往外擺幾度 (擺到唱臂架上)
VINYL_RPM = 100 / 3
VINYL_R, BIG_OUT = 168.0, 6           # 唱片半徑 (素材像素)、播放時圓心露出封面多遠 (dp)
_vinyl = {}


def vinyl_layers():
    """(唱片, 軸心+唱臂架, 唱臂)；素材不在就回傳 None，改用一般封面。"""
    if "src" not in _vinyl:
        import sys
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        try:
            _vinyl["src"] = tuple(Image.open(os.path.join(base, "assets", f"vinyl_{n}.png")).convert("RGBA")
                                  for n in ("disc", "static", "arm"))
        except Exception as e:
            print("[notch] vinyl assets:", repr(e), flush=True)
            _vinyl["src"] = None
    return _vinyl["src"]


def icon_font(size):
    key = ("icons", size)
    if key not in _fc:
        for name in ("SegoeIcons.ttf", "segmdl2.ttf"):
            p = os.path.join(FONT_DIR, name)
            if os.path.exists(p):
                _fc[key] = ImageFont.truetype(p, size)
                break
        else:
            _fc[key] = None
    return _fc[key]


def scale_hits(hit, kx, ky):
    """可以點的範圍跟著畫面縮放 (後面多帶的資料，例如進度條的歌曲長度，原樣保留)。"""
    return {k: (r[0] * kx, r[1] * ky, r[2] * kx, r[3] * ky) + tuple(r[4:]) for k, r in hit.items()}


def paste_clipped(dst, src, x, y):
    """alpha_composite，但 src 超出 dst 邊界也沒關係 (自動裁掉)。"""
    if x >= 0 and y >= 0 and x + src.width <= dst.width and y + src.height <= dst.height:
        dst.alpha_composite(src, (x, y))  # 完全在裡面：不用先複製裁一份
        return
    sx, sy = max(0, -x), max(0, -y)
    x, y = max(0, x), max(0, y)
    w, h = min(src.width - sx, dst.width - x), min(src.height - sy, dst.height - y)
    if w > 0 and h > 0:
        dst.alpha_composite(src.crop((sx, sy, sx + w, sy + h)), (x, y))


_fits, _lens = {}, {}


def text_len(font, text):
    """字寬 (量過的記著，每格都要用)。"""
    k = (id(font), text)
    if k not in _lens:
        if len(_lens) > 300:
            _lens.clear()
        _lens[k] = font.getlength(text)
    return _lens[k]


def fit(text, size, max_w, weight=600, min_size=None):
    """同一句、同樣寬度只算一次 (歌詞每格都會問)。"""
    k = (text, size, int(max_w), weight, min_size)
    if k not in _fits:
        if len(_fits) > 200:
            _fits.clear()
        _fits[k] = _fit(text, size, max_w, weight, min_size)
    return _fits[k]


def _fit(text, size, max_w, weight=600, min_size=None):
    """回傳 (font, 文字)：放不下先縮字，再不行就截斷加「…」。"""
    font = ui_font(text, size, weight)
    w = font.getlength(text)
    if w > max_w and min_size and size > min_size:
        size = max(min_size, int(size * max_w / max(w, 1)))
        font = ui_font(text, size, weight)
        w = font.getlength(text)
    if w > max_w:
        while text and font.getlength(text + "…") > max_w:
            text = text[:-1]
        text = text.rstrip() + "…"
    return font, text


def rounded(img, radius):
    """把圖片切成圓角 (超取樣遮罩)。"""
    w, h = img.size
    k = 3
    m = Image.new("L", (w * k, h * k), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=radius * k, fill=255)
    img = img.copy()
    img.putalpha(ImageChops.multiply(img.getchannel("A"), m.resize((w, h), Image.LANCZOS)))
    return img


_cat_cache = {}


def cat_sprite(size, mood):
    """膠囊裡的哼哼貓 (果凍質感，戴耳機)。mood：happy 瞇眼笑 / sleep 睡覺 / open 睜眼。"""
    size = max(8, int(size))
    key = (size, mood)
    if key in _cat_cache:
        return _cat_cache[key]
    N = size * 4  # 先畫大再縮小，邊緣才平滑
    P = lambda x, y: (x * N, y * N)
    img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # 耳機頭帶 (在頭後面)
    d.arc((*P(0.10, 0.16), *P(0.90, 0.98)), start=198, end=342, fill=(92, 60, 190, 255), width=int(N * 0.075))
    # 頭 + 耳朵 的形狀
    shape = Image.new("L", (N, N), 0)
    sd = ImageDraw.Draw(shape)
    sd.ellipse((*P(0.11, 0.28), *P(0.89, 0.92)), fill=255)
    for sx in (0, 1):
        f = (lambda x: x) if sx == 0 else (lambda x: 1 - x)
        sd.polygon([P(f(0.15), 0.50), P(f(0.21), 0.13), P(f(0.44), 0.33)], fill=255)
    shape = shape.filter(ImageFilter.GaussianBlur(N * 0.012)).point(lambda v: 255 if v > 120 else 0)
    # 果凍：紫 → 粉的漸層，中間亮一點
    grad = Image.linear_gradient("L").rotate(-35, expand=False).resize((N, N))
    c0, c1 = (176, 128, 255), (255, 128, 214)
    body = Image.merge("RGB", [grad.point(lambda v, a=a, b=b: int(a + (b - a) * v / 255)) for a, b in zip(c0, c1)]).convert("RGBA")
    glow = Image.new("L", (N, N), 0)
    ImageDraw.Draw(glow).ellipse((*P(0.28, 0.40), *P(0.72, 0.84)), fill=90)
    body.alpha_composite(Image.merge("RGBA", [Image.new("L", (N, N), 255)] * 3 + [glow.filter(ImageFilter.GaussianBlur(N * 0.08))]))
    body.putalpha(shape.point(lambda v: v * 245 // 255))
    img.alpha_composite(body)
    # 耳朵內側 (另外一層再疊上去：直接畫半透明會把底下的貓挖空)
    ears = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    ed = ImageDraw.Draw(ears)
    for sx in (0, 1):
        f = (lambda x: x) if sx == 0 else (lambda x: 1 - x)
        ed.polygon([P(f(0.20), 0.44), P(f(0.225), 0.22), P(f(0.37), 0.35)], fill=(255, 182, 222, 200))
    img.alpha_composite(ears.filter(ImageFilter.GaussianBlur(N * 0.006)))
    # 邊緣亮一圈 (果凍的反光)
    edge = ImageChops.subtract(shape, shape.filter(ImageFilter.MinFilter(max(3, (N // 40) | 1))))
    img.alpha_composite(Image.merge("RGBA", [Image.new("L", (N, N), 255)] * 3 + [edge.point(lambda v: v * 140 // 255)]))
    # 左上的高光
    hl = Image.new("L", (N, N), 0)
    ImageDraw.Draw(hl).ellipse((*P(0.22, 0.34), *P(0.46, 0.46)), fill=200)
    img.alpha_composite(Image.merge("RGBA", [Image.new("L", (N, N), 255)] * 3 + [hl.filter(ImageFilter.GaussianBlur(N * 0.025))]))
    # 耳罩
    for sx in (0, 1):
        x0 = 0.02 if sx == 0 else 0.80
        d.rounded_rectangle((*P(x0, 0.50), *P(x0 + 0.18, 0.80)), radius=N * 0.07, fill=(120, 84, 230, 255))
        d.rounded_rectangle((*P(x0 + 0.04, 0.55), *P(x0 + 0.14, 0.75)), radius=N * 0.04, fill=(255, 140, 205, 255))
    # 眼睛
    ink = (70, 30, 120, 255)
    lw = max(2, int(N * 0.045))
    for cx in (0.355, 0.645):
        if mood == "happy":    # ∩ 瞇眼笑
            d.arc((*P(cx - 0.075, 0.55), *P(cx + 0.075, 0.69)), start=200, end=340, fill=ink, width=lw)
        elif mood == "sleep":  # ∪ 閉眼睡覺
            d.arc((*P(cx - 0.07, 0.53), *P(cx + 0.07, 0.63)), start=20, end=160, fill=ink, width=lw)
        else:                  # 睜眼
            d.ellipse((*P(cx - 0.055, 0.55), *P(cx + 0.055, 0.68)), fill=ink)
            d.ellipse((*P(cx - 0.03, 0.565), *P(cx + 0.0, 0.605)), fill=(255, 255, 255, 255))
    # 嘴巴 ω + 腮紅
    mw = max(2, int(N * 0.032))
    d.arc((*P(0.445, 0.66), *P(0.505, 0.73)), start=10, end=170, fill=ink, width=mw)
    d.arc((*P(0.495, 0.66), *P(0.555, 0.73)), start=10, end=170, fill=ink, width=mw)
    blush = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    bd = ImageDraw.Draw(blush)
    for cx in (0.25, 0.75):
        bd.ellipse((*P(cx - 0.065, 0.675), *P(cx + 0.065, 0.745)), fill=(255, 110, 170, 150))
    img.alpha_composite(blush.filter(ImageFilter.GaussianBlur(N * 0.012)))
    out = img.resize((size, size), Image.LANCZOS)
    if len(_cat_cache) > 40:
        _cat_cache.clear()
    _cat_cache[key] = out
    return out


def level_color(level, charging=False):
    if charging or level > 30:
        return GREEN
    return AMBER if level > 15 else RED


class Notch:
    def __init__(self, state, config, runtime):
        self.fly = False  # 展開 / 收起途中，封面由 fly_cover 畫
        self.state, self.config, self.runtime = state, config, runtime
        self.hwnd = None
        self.visible_win = False
        self.click = None
        self.rclick = False
        self.wheel = self.hwheel = 0
        self.hwheel_at = self.swipe_cool = 0.0
        # 動畫 (彈簧)：大小 + 速度
        self.cw = self.ch = None
        self.vw = self.vh = 0.0
        self.exk = 0.0                 # 0 = 收起, 1 = 展開 (內容淡入淡出)
        self.expanded = False
        self.ghost = False       # 滑鼠經過膠囊兩側：變透明、點擊穿過去 (點得到下面的分頁 ×)
        self.ghost_a = 255.0     # 目前整個膠囊的透明度 (0~255)
        self.ghost_ct = False    # 視窗現在是不是點擊穿透
        self.hover_since = self.leave_since = None
        self.last_frame = time.perf_counter()
        self.last_topmost = self.last_fs_check = 0.0
        self.picker, self.mon_rect = None, None
        self.disp_sig, self.disp_at = None, 0.0
        self.healer = None
        self.fullscreen = False
        # 時鐘
        self.anchor_pos, self.anchor_at, self.playing, self.track_id = 0.0, time.perf_counter(), False, None
        # 歌詞切換淡入淡出
        self.line_key, self.line_text, self.prev_text, self.switch_at = None, "", "", 0.0
        self.covers, self.bgs = {}, {}
        self.sung = 1.0                # 這句唱到幾成 (收起來的歌詞用)
        # 換歌接力：現在露出多少、露的是哪首；剛換歌時從哪裡滑回來
        self.pos_now, self.relay_k, self.relay_next, self.relay_cur = 0.0, 0.0, None, None
        self.relay_from, self.relay_at, self.relay_old, self.relay_shown = 0.0, 0.0, None, None
        # 迷你唱盤：唱片角度 (度)、轉速 (度/秒)、唱臂 0 = 在唱片上 / 1 = 收在架上、上次更新時間、縮放好的素材
        self.vy_ang, self.vy_vel, self.vy_arm, self.vy_t, self.vy_cache = 0.0, 0.0, 1.0, 0.0, {}
        self.bars = [0.2] * 4
        self.bar_tgt = [0.2] * 4
        self.bar_next = 0.0
        self.glow = 0.0
        self.static_sig = None
        self._wx_at, self._wx_now = 0.0, None  # 膠囊常駐的天氣 (一秒查一次)
        self.clk_mode = False          # 沒在唱歌詞時：時間和天氣變成主角
        self.hit = {}
        self.pill_left = self.exp_offset = 0
        # Live Activity
        self.activity = None           # {"kind", "until", "start", ...}
        self.act_prev = None           # 換掉的那個 (淡出)
        self.last_track_seen = None
        self.devices = []              # 目前連線中的裝置 (從 DeviceService 拿)
        self.dev_version = -1
        self.pending_low = []          # 全螢幕時先不提醒，遊戲關掉再說
        self.volume = None             # (app, level, 時間)
        self.page = "main"             # 展開時的頁面：main / settings / devices / timer
        self.cat_blink_at = -10.0      # 哼哼貓眨眼 (換歌時)
        self.timer_end, self.timer_total = None, 0  # 計時器 (perf_counter 時間, 秒數)
        self.timer_custom = int((config.get("timer") or {}).get("custom", 20))  # 自訂的分鐘數 (會記住)
        # 第二顆泡泡 (像 iPhone 同時有兩件事)：0 = 縮在膠囊裡，1 = 分開
        self.bub_k, self.bub_v, self.bub_kind, self.bub_rect = 0.0, 0.0, None, None
        self.pill_w = 0
        self.pill_top = 0
        self.hov_pts = []              # 滑鼠最近 0.2 秒的位置 (判斷是停住還是路過)
        self.fill_f, self.fillc, self.border = [0.0, 0.0, 0.0], (0, 0, 0), None
        self.thin_k = 0.0              # 極簡細條：1 = 完全是細條
        self.act_shown_at = 0.0
        self.opt_cache = {}            # 設定頁顯示用 (開機啟動要讀登錄檔，不要每幀讀)
        self.opt_cache_at = 0.0
        # 展開後可以翻的頁 (notch_cards.py)：main 播放 / calendar / today / weather / system / stream
        self.card = "main"
        self.cal_month = None          # 月曆翻到哪個月 (None = 這個月)
        self.cal_sel = None            # 月曆點了哪一天 (None = 今天)
        self.flip_acc = 0              # 翻頁的左右滑累積 (觸控板一次給很多小格)
        self.flip_cool = 0.0
        self.press = None              # 按下滑鼠的位置 (螢幕 x, y, 時間)：拖曳翻頁
        self.dragging = False          # 已經拖超過門檻 (放開時不算點擊)
        self.drag_x = 0.0              # 拖了多遠 (畫布像素)
        self.slide = 0.0               # 頁面目前往左右偏多少 (畫布像素；拖曳中 = drag_x，放開後彈回 0)
        self.slide_card = None         # 偏移時旁邊露出來的那一頁
        self.dot_w = {}                # 翻頁小圓點 (尺蠖)：h 前端、t 後端，都是第幾頁 (可以是小數)
        self.eat_click = False         # 剛拖完：放開的那一下不要當成點擊
        self.hover_local = None        # 滑鼠在展開畫布上的位置 (畫布像素)，給兩側箭頭用

    def opt(self, k):
        return (self.config.get("notch_opts") or {}).get(k, DEFAULT_OPTS[k])

    def shape(self):
        """island 動態島 (貼在上緣) / float 浮動膠囊 / bar 極簡細條"""
        v = (self.config.get("notch_style") or {}).get("shape")
        return v if v in ("island", "float", "bar") else "island"

    def target_fill(self, t):
        """膠囊的底色和邊框：black 黑色 / album 專輯色 / theme 跟著主題。"""
        c = (self.config.get("notch_style") or {}).get("color")
        if c == "album":
            a = (t or {}).get("accent")
            if a:
                r, g, b = a
                k = 74 / max(r, g, b, 1)  # 保留色相，壓暗到白字看得清楚
                fill = tuple(int(v * k) for v in (r, g, b))
                return fill, self.accent(t) + (70,)
            return (0, 0, 0), None
        if c == "theme":
            return THEME_FILL.get(self.config.get("theme"), THEME_FILL["night"])
        return (0, 0, 0), None

    def step_fill(self, t, dt):
        """換歌 / 換主題時底色慢慢變過去；回傳是不是還在變。"""
        tgt, self.border = self.target_fill(t)
        cur = self.fill_f
        k = clamp(dt / 0.45, 0, 1)
        self.fill_f = [c + (g - c) * k if abs(g - c) > 0.6 else g for c, g in zip(cur, tgt)]
        self.fillc = tuple(int(round(c)) for c in self.fill_f)
        return self.fill_f != list(tgt)

    # ───── 視窗 ─────
    def setup_scale(self, dpi_scale):
        self.u = dpi_scale             # 螢幕像素 / dp
        self.s = dpi_scale * SS        # 膠囊內容畫布像素 / dp
        self.W, self.H = int(WIN_W * self.u), int(WIN_H * self.u)

    def create(self):
        self.setup_scale(user32.GetDpiForSystem() / 96 if hasattr(user32, "GetDpiForSystem") else 1.0)
        hinst = kernel32.GetModuleHandleW(None)
        if not hasattr(self, "_wndproc"):  # 視窗類別只註冊一次 (重建視窗時沿用)
            self._wndproc = WNDPROC(self.wndproc)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc
        wc.hInstance = hinst
        wc.lpszClassName = "HummiNotch"
        wc.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(32649))  # IDC_HAND
        user32.RegisterClassExW(ctypes.byref(wc))
        ex = WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        self.hwnd = user32.CreateWindowExW(ex, wc.lpszClassName, "Hummi", WS_POPUP, 0, 0, 10, 10,
                                           None, None, hinst, None)
        self.screen_dc = user32.GetDC(None)
        self.mem_dc = gdi32.CreateCompatibleDC(self.screen_dc)
        self.bits = ctypes.c_void_p()
        self.dib, self.dib_size = None, (0, 0)
        sw = user32.GetSystemMetrics(0)  # 主螢幕寬
        self.x, self.y = (sw - self.W) // 2, 0
        self.make_ears()

    def recreate(self):
        """顯示設定變了 (例如遊戲把螢幕切到 HDR)：重建膠囊視窗，不然透明的地方會變黑。"""
        old = self.hwnd
        if self.dib:
            gdi32.DeleteObject(self.dib)
        gdi32.DeleteDC(self.mem_dc)
        user32.ReleaseDC(None, self.screen_dc)
        self.create()
        user32.DestroyWindow(old)
        self.visible_win = False
        self.mon_rect = None
        self.last_fs_check = 0.0
        self.static_sig = None
        self.picker = None
        print("[notch] 膠囊視窗已重建", flush=True)

    def heal_check(self, now):
        """收起來的膠囊上緣兩側一定是純黑；畫面上變灰 = 被顯示卡畫壞了，重建視窗。"""
        if self.healer is None:
            import screens
            self.healer = screens.Healer()
        if self.expanded or self.exk > 0.01 or self.activity or not self.visible_win or not self.dib_size[0]:
            return
        if not self.healer.due(now):
            return
        try:
            import screens
            w, h = self.dib_size
            x0 = self.x + (self.W - w) // 2
            e, pr = self.pill_left, self.pill_left + self.pill_w
            shape = self.shape()
            if shape == "bar":
                return
            if shape == "float":
                y = self.pill_top + self.px(4)
                pts = [(e + self.px(18), y), (e + self.px(26), y), (pr - self.px(18), y), (pr - self.px(26), y)]
            else:
                pts = [(e + self.px(4), 2), (e + self.px(10), 3), (pr - self.px(5), 2), (pr - self.px(11), 3)]
            px = screens.grab_points((x0, self.y, x0 + w, self.y + h), pts)
            broken = all(min(c) >= max(60, max(self.fillc) + 50) for c in px)
            if self.healer.report(broken, now):
                print("[notch] 膠囊被畫成灰色了，重建視窗", flush=True)
                self.recreate()
        except Exception as e:
            print("[notch] heal", repr(e), flush=True)

    def check_display(self, now):
        if now - self.disp_at < 2:
            return
        self.disp_at = now
        import screens
        sig = screens.display_signature()
        if self.disp_sig is not None and sig != self.disp_sig:
            self.recreate()
        self.disp_sig = sig

    def wndproc(self, hwnd, msg, wp, lp):
        if msg == WM_MOUSEACTIVATE:
            return MA_NOACTIVATE  # 點膠囊不會搶走遊戲 / 其他視窗的焦點
        if msg == 0x201:  # WM_LBUTTONDOWN：可能要拖曳翻頁
            pt = wt.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            self.press = (pt.x, pt.y, time.perf_counter())
            return 0
        if msg == WM_LBUTTONUP:
            self.click = (ctypes.c_short(lp & 0xFFFF).value, ctypes.c_short((lp >> 16) & 0xFFFF).value)
            return 0
        if msg == WM_RBUTTONUP:
            self.rclick = True
            return 0
        if msg == WM_MOUSEWHEEL:
            self.wheel += ctypes.c_short((wp >> 16) & 0xFFFF).value
            return 0
        if msg == WM_MOUSEHWHEEL:
            self.hwheel += ctypes.c_short((wp >> 16) & 0xFFFF).value
            self.hwheel_at = time.perf_counter()
            return 0
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    def present(self, img):
        """img 只有膠囊那麼大；視窗跟著縮放、置中，每幀要處理的像素少很多。"""
        w, h = img.size
        if (w, h) != self.dib_size:
            if self.dib:
                gdi32.DeleteObject(self.dib)
            bmi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
            self.dib = gdi32.CreateDIBSection(self.mem_dc, ctypes.byref(bmi), 0, ctypes.byref(self.bits), None, 0)
            gdi32.SelectObject(self.mem_dc, self.dib)
            self.dib_size = (w, h)
        data = img.convert("RGBa").tobytes("raw", "BGRa")  # 預乘 alpha + BGR 順序 (視窗要的格式)，一步做完
        ctypes.memmove(self.bits, data, len(data))
        x = self.x + (self.W - w) // 2
        user32.UpdateLayeredWindow(self.hwnd, self.screen_dc, ctypes.byref(wt.POINT(x, self.y)),
                                   ctypes.byref(wt.SIZE(w, h)), self.mem_dc,
                                   ctypes.byref(wt.POINT(0, 0)), 0, ctypes.byref(BLENDFUNCTION(0, 0, int(self.ghost_a), 1)), 2)

    def show(self, on):
        if on != self.visible_win:
            user32.ShowWindow(self.hwnd, 4 if on else 0)
            self.visible_win = on

    # ───── 小工具 ─────
    def d(self, v):
        """dp → 膠囊畫布像素 (2 倍)。"""
        return int(round(v * self.s))

    def px(self, v):
        """dp → 螢幕像素。"""
        return int(round(v * self.u))

    def make_ears(self, fill=(0, 0, 0), border=None):
        """膠囊頂端兩側往外彎的小弧，看起來像從螢幕邊緣長出來的。"""
        e = self.px(EAR)
        k = 4
        big = Image.new("L", (e * k, e * k), 255)
        ImageDraw.Draw(big).ellipse((0, 0, 2 * e * k, 2 * e * k), fill=0)  # 圓心在右下角 (e, e)
        ear = Image.new("RGBA", (e, e), tuple(fill) + (255,))
        if border:  # 邊框沿著弧線接到膠囊兩側
            bw = max(k, int(round(1.4 * self.u * k)))
            ring = Image.new("RGBA", (e * k, e * k), (0, 0, 0, 0))
            ImageDraw.Draw(ring).ellipse((-bw, -bw, 2 * e * k + bw, 2 * e * k + bw), outline=border, width=bw)
            ear.alpha_composite(ring.resize((e, e), Image.LANCZOS))
        ear.putalpha(big.resize((e, e), Image.LANCZOS))
        self.ear_key = (e, tuple(fill), border)
        self.ear_r = ear
        self.ear_l = ear.transpose(Image.FLIP_LEFT_RIGHT)
        self.e = e

    _mask_cache = {}

    def pill_mask(self, w, h, r, round_top=False):
        """w, h, r：畫布像素 (2 倍)。上緣是平的，下面兩角圓 (浮動膠囊四個角都圓)。"""
        key = (w, h, r, round_top)
        m = self._mask_cache.get(key)
        if m is None:
            m = Image.new("L", (w * 2, h * 2), 0)  # 再放大一倍畫，邊緣才沒有鋸齒
            a, n = corner(w, h, r)
            ImageDraw.Draw(m).polygon(smooth_box(0, 0 if round_top else -a * 4, w * 2 - 1, h * 2 - 1, a * 2, n), fill=255)
            m = m.reduce(2)
            if len(self._mask_cache) > 60:
                self._mask_cache.clear()
            self._mask_cache[key] = m
        return m

    def art_image(self, t):
        tid = t["track_id"] if t else None
        try:
            data = self.runtime["art"](tid) if tid and self.runtime.get("art") else None
        except Exception:
            data = None
        if not data:
            return None
        try:
            im = Image.open(io.BytesIO(data)).convert("RGB")
            w, h = im.size
            m = min(w, h)
            return im.crop(((w - m) // 2, (h - m) // 2, (w + m) // 2, (h + m) // 2))
        except Exception:
            return None

    def cover(self, t, size, radius):
        key = (t and t["track_id"], t and t.get("art_v", 0), t and t.get("has_art"), size, radius)
        if key in self.covers:
            return self.covers[key]
        im = self.art_image(t)
        if im is None:  # 沒有封面 (或還沒載入)：紫色方塊 + 音符；不快取，封面到了才換上
            pk = (None, size, radius)
            if pk not in self.covers:
                img = Image.new("RGBA", (size, size), (92, 70, 190, 255))
                f = ui_font("♪", int(size * 0.55), 600)
                ImageDraw.Draw(img).text((size / 2, size / 2), "♪", font=f, fill=(255, 255, 255, 230), anchor="mm")
                self.covers[pk] = rounded(img, radius)
            return self.covers[pk]
        img = im.resize((size, size), Image.LANCZOS).convert("RGBA")
        lit = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        ImageDraw.Draw(lit).rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, outline=(255, 255, 255, 34), width=max(1, self.d(0.8)))
        img.alpha_composite(lit)
        img = rounded(img, radius)
        if len(self.covers) > 16:
            self.covers.clear()
        self.covers[key] = img
        return img

    def relay(self, t):
        """換歌接力：快播完時 0→1 (最後 10 秒)，下一首的封面從後面慢慢露出來。不知道下一首 → 0。"""
        n = self.runtime.get("next")
        if not t or not n or n.get("for") != t.get("track_id") or not t.get("playing") or not animations_on():
            return 0.0, None
        left = (t.get("duration") or 0) - self.pos_now
        if not 0 <= left < RELAY_S or not (self.runtime.get("art") and self.runtime["art"](n["track_id"])):
            return 0.0, None
        x = 1 - left / RELAY_S
        return x * x * (3 - 2 * x), {"track_id": n["track_id"], "has_art": True}

    def small_cover(self, layer, t, cs, x, y, now):
        """收起來時的小封面；快換歌時下一首在右後方露出來，換歌後補到前面。"""
        r = cs // 2  # 跟膠囊兩端的半圓同心
        tid = t["track_id"]
        if self.relay_cur != tid:   # 換歌了：剛才露出來的那首真的接上，就從露出來的位置滑回正中間
            self.relay_from = self.relay_k if self.relay_next == tid and self.relay_k > 0.05 else 0.0
            self.relay_old, self.relay_at, self.relay_cur = self.relay_shown, now, tid
        self.relay_shown = t
        k, nx = self.relay(t)
        self.relay_k, self.relay_next = k, nx and nx["track_id"]
        e = ease_out((now - self.relay_at) / 0.55) if self.relay_from else 1.0
        if e < 1 and self.relay_old:    # 接棒：新的從露出來的位置滑回正中間、長到原本大小；舊的在上面往左淡掉 (前後不對調，不會跳一下)
            q = 1 - e
            s = max(4, int(round(cs * (1 - 0.14 * q))))
            layer.alpha_composite(self.resized(t, cs, s, r), (int(round(x + ((cs - s) * 0.5 + self.relay_dx(cs) * self.relay_from) * q + (cs - s) * 0.5 * e)), y + (cs - s) // 2))
            layer.alpha_composite(scale_alpha(self.cover(self.relay_old, cs, r), q ** 1.4), (int(round(x - self.d(6) * e)), y))
            return
        if k > 0:
            s = max(4, int(round(cs * (0.80 + 0.06 * k))))
            layer.alpha_composite(scale_alpha(self.resized(nx, cs, s, r), min(1, k * 2.5)),
                                  (int(round(x + (cs - s) * 0.5 + self.relay_dx(cs) * k)), y + (cs - s) // 2))
        layer.alpha_composite(self.cover(t, cs, r), (x, y))

    def fly_cover(self, pill, t):
        """展開 / 收起的途中：同一張封面從小圓一路長成大封面 (反過來也是)，不是兩張淡入淡出。"""
        d, k = self.d, self.exk
        k = k * k * (3 - 2 * k)
        big = self.cover(t, d(BIG), 0)
        fx, fy = pill.width / d(EXP_W), pill.height / d(self.exp_height())
        x = d(CVM) + (d(BIGM) * fx - d(CVM)) * k
        y = d(CVM) + (d(BIGM) * fy - d(CVM)) * k
        sw, sh = (max(8, int(round(d(CV) + (d(BIG) * f - d(CV)) * k))) for f in (fx, fy))
        r = d(CV) / 2 + (d(30 - BIGM) - d(CV) / 2) * k
        paste_clipped(pill, rounded(big.resize((sw, sh), Image.BILINEAR), r), int(round(x)), int(round(y)))

    def resized(self, t, cs, s, r):
        """動畫中每一格大小都不同：從算好的那張縮，不要每種大小都解碼、存一份。"""
        im = self.cover(t, cs, r)
        return im if s == cs else im.resize((s, s), Image.BILINEAR)

    def relay_dx(self, cs):
        return cs * 0.36

    def vinyl_on(self, t):
        return bool(t) and self.opt("vinyl") and vinyl_layers() is not None

    def vinyl_step(self, now, playing):
        """唱片照 33⅓ 轉慢慢轉起來 / 慢慢停；唱臂播放時放到唱片上、暫停時擺回架上。"""
        vel_t, arm_t = (-VINYL_RPM * 6 if playing else 0.0), (0.0 if playing else 1.0)  # 順時針 = 角度變小
        dt = now - self.vy_t
        self.vy_t = now
        if dt > 0.25 or dt < 0 or not animations_on():  # 很久沒畫 (收起來) 或關了動畫：直接到定位
            self.vy_vel, self.vy_arm = vel_t, arm_t
            if animations_on():
                self.vy_ang = (self.vy_ang + vel_t * max(dt, 0)) % 360
            return
        self.vy_vel += (vel_t - self.vy_vel) * (1 - math.exp(-dt / 0.35))
        if abs(self.vy_vel - vel_t) < 0.5:
            self.vy_vel = vel_t
        self.vy_ang = (self.vy_ang + self.vy_vel * dt) % 360
        step = dt / 0.7
        self.vy_arm = min(arm_t, self.vy_arm + step) if arm_t > self.vy_arm else max(arm_t, self.vy_arm - step)

    def vinyl_moving(self, playing):
        return self.vy_vel != (-VINYL_RPM * 6 if playing else 0.0) or self.vy_arm != (0.0 if playing else 1.0)

    def draw_vinyl(self, layer, t, x, y, now):
        """唱片從封面後面滑出半張、慢慢轉；暫停時縮回去一點。x, y = 封面左上角。只畫露出來的那一半。"""
        disc = vinyl_layers()[0]
        self.vinyl_step(now, bool(t.get("playing")))
        cs, D = self.d(BIG), self.d(92)
        sc = D / (2 * VINYL_R)
        c = self.vy_cache
        if c.get("size") != D:
            c.clear()
            c["size"] = D
            box = [int(round(v)) for v in (VINYL_C[0] - VINYL_R, VINYL_C[1] - VINYL_R, VINYL_C[0] + VINYL_R, VINYL_C[1] + VINYL_R)]
            im = disc.crop(box).resize((D, D), Image.LANCZOS)
            m = Image.new("L", (D * 2, D * 2), 0)
            ImageDraw.Draw(m).ellipse((1, 1, D * 2 - 2, D * 2 - 2), fill=255)
            im.putalpha(ImageChops.multiply(im.getchannel("A"), m.resize((D, D), Image.LANCZOS)))
            c["deck"] = im
            sh = Image.new("L", (D, D), 0)  # 封面落在唱片上的影子
            ImageDraw.Draw(sh).rectangle((0, 0, D // 2 + self.d(3), D), fill=225)
            c["shade"] = sh.filter(ImageFilter.GaussianBlur(self.d(6)))
        L = int(round(VINYL_RL * sc * 2)) + 2
        lab = self.cover(t, L, L // 2)
        ang = round(self.vy_ang * 2) / 2
        k = self.vy_arm
        out = int(round(self.d(BIG_OUT) * (1 - 0.45 * k * k * (3 - 2 * k))))  # 圓心離封面右緣多遠
        key = (id(lab), ang, out, self.fly)
        if c.get("key") != key:
            im = Image.new("RGBA", (D, D), (0, 0, 0, 0))
            im.alpha_composite(lab.rotate(ang, resample=Image.BICUBIC), ((D - L) // 2, (D - L) // 2))
            im.alpha_composite(c["deck"])
            dark = Image.new("RGBA", (D, D), (0, 0, 0, 255))
            cut = D // 2 - out          # 封面右緣在唱片上的位置
            dark.putalpha(ImageChops.multiply(ImageChops.offset(c["shade"], cut - D // 2, 0) if cut >= D // 2 else c["shade"].transform((D, D), Image.AFFINE, (1, 0, D // 2 - cut, 0, 1, 0)), im.getchannel("A")))
            im.alpha_composite(dark)
            x0 = 0 if self.fly else max(0, cut - self.d(14))  # 封面還在飛的時候整張都看得到
            c["key"], c["im"], c["cut"], c["lab"] = key, im.crop((x0, 0, D, D)), x0, lab
        layer.alpha_composite(c["im"], (x + cs + out - D // 2 + c["cut"], y + (cs - D) // 2))

    def backdrop(self, t, w, h):
        """展開時的背景：像封面在發光，照亮旁邊的黑玻璃，越遠越暗。"""
        key = (t and t["track_id"], t and t.get("art_v", 0), w, h, self.shape(), self.fillc if self.shape() != "float" else 0, tuple(t.get("accent") or ()) if t else 0)
        if key in self.bgs:
            return self.bgs[key]
        im = self.art_image(t)
        if im is None:
            return None
        px = list(im.resize((12, 12), Image.BOX).getdata())
        sat = [max(c) - min(c) for c in px]
        tot = sum(v + 4 for v in sat)
        base = [sum(c[i] * (v + 4) for c, v in zip(px, sat)) / tot for i in range(3)]      # 整體的顏色 (鮮豔的地方算多一點)
        ac = t.get("accent") or base  # 專輯主色 (音量條、小圓點也是這個顏色，整塊才是同一套)
        vivid = [ac[i] * 0.75 + base[i] * 0.25 for i in range(3)]

        def at(c, luma):  # 不管封面多亮多暗，底都一樣深 (白字才清楚)
            y = max(1, 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2])
            return [min(luma * 2.6, v * luma / y) for v in c]
        gw, gh = 64, max(8, round(64 * h / w))
        g = Image.new("RGB", (gw, gh))
        cx, cy = (BIGM + BIG / 2) / EXP_W * gw, (BIGM + BIG / 2) / EXP_W * gw
        px = []
        for y in range(gh):
            for x in range(gw):
                q = min(1.0, math.hypot(x + .5 - cx, (y + .5 - cy) * 1.25) / gw * 1.02)
                k = 0.5 - 0.5 * math.cos(math.pi * q)
                px.append(tuple(int(round(v)) for v in at([m + (n - m) * k for m, n in zip(vivid, base)], 17 + 57 * (1 - k) ** 1.7)))
        g.putdata(px)
        bg = g.resize((w, h), Image.BICUBIC)
        noise = Image.effect_noise((w, h), 2.4)  # 一點點顆粒：深色漸層才不會看到一圈一圈的色帶
        bg = ImageChops.add(bg, Image.merge("RGB", (noise,) * 3), 1, -128).convert("RGBA")
        if self.shape() != "float":  # 貼著螢幕上緣：最上面跟兩側的小弧、收起來的底色接得起來
            black = Image.new("RGBA", (w, h), self.fillc + (255,))
            black.putalpha(Image.linear_gradient("L").resize((w, h)).point(lambda v: int(max(0, 255 - v * 3.2))))
            bg.alpha_composite(black)
        bg = self.shell(w, h, self.d(30), self.shape() == "float", (0, 0, 0), base=bg)
        if len(self.bgs) > 6:
            self.bgs.clear()
        self.bgs[key] = bg
        return bg

    # ───── 時鐘 / 內容 ─────
    def position(self):
        t = self.state.get("track")
        if not t:
            return None, 0.0
        server_pos = t["position"] + ((time.time() - t["ts"]) if t["playing"] else 0)
        local = self.anchor_pos + ((time.perf_counter() - self.anchor_at) if self.playing else 0)
        if t["track_id"] != self.track_id or t["playing"] != self.playing or abs(local - server_pos) > 0.35:
            self.anchor_pos, self.anchor_at = server_pos, time.perf_counter()
            self.playing, self.track_id = t["playing"], t["track_id"]
            local = server_pos
        return t, local

    def lyric(self, t, pos):
        """回傳 (key, 這一句, 說明文字, 這句唱到幾成)。沒有同步歌詞時這一句是空的。"""
        lyr = self.state.get("lyrics")
        if not t:
            return None, "", "沒有在播放", 0
        if not lyr or lyr.get("track_id") != t["track_id"] or lyr.get("loading"):
            return None, "", "正在找歌詞…", 0
        if lyr.get("kind") == "short":
            return None, "", "短影片", 0
        lines = lyr.get("lines") or []
        if not lyr.get("synced") or not lines:
            return None, "", "沒有同步歌詞" if not lines else "這首歌詞沒有時間軸", 0
        tt = pos + self.config.get("offset", 0)
        idx, lo, hi = -1, 0, len(lines) - 1
        while lo <= hi:
            mid = (lo + hi) // 2
            if lines[mid]["t"] is not None and lines[mid]["t"] <= tt:
                idx, lo = mid, mid + 1
            else:
                hi = mid - 1
        if idx < 0:
            return ("intro", t["track_id"]), "", "♪  前奏", 0  # 寫出來，不要中間只有一個音符
        text = (lines[idx]["text"] or "").strip()
        if not text:
            more = any((l.get("text") or "").strip() for l in lines[idx + 1:])
            return ("gap", t["track_id"], idx), "", "♪  間奏" if more else "♪  尾奏", 0
        start = lines[idx]["t"]
        end = lines[idx + 1]["t"] if idx + 1 < len(lines) and lines[idx + 1]["t"] else start + 5
        dur = max(0.3, min(end - start, len(text) * 0.35 + 2.5))
        if lyr.get("est"):  # 時間還在修正：整句直接亮，不逐字變色
            return ("line", t["track_id"], idx), text, "", 1
        return ("line", t["track_id"], idx), text, "", clamp((tt - start) / dur, 0, 1)

    # ───── Live Activity ─────
    def push(self, kind, seconds, **data):
        now = self.last_frame  # 跟畫面用同一個時鐘
        if self.activity and self.activity["kind"] == kind == "volume":
            self.activity.update(data, until=now + seconds)  # 一直滾就一直延長，不重新彈
            return
        if kind == "volume":
            self.vol_disp = data.get("level")  # 新跳出來的音量條從現在的音量開始，不要從上次的位置滑過來
        self.act_prev = self.activity
        self.activity = {"kind": kind, "start": now, "until": now + seconds, **data}

    # ───── 畫面元件 ─────
    def step_bars(self, now, playing):
        viz = self.runtime.get("viz")
        if playing and viz is not None and viz.fresh():
            self.bar_tgt = [0.16 + 0.84 * v for v in viz.levels]
            self.glow += (viz.energy - self.glow) * 0.25
            att, rel = 0.6, 0.22   # 真的頻譜：上升快、下降慢
        else:
            if playing and now >= self.bar_next:
                self.bar_tgt = [random.uniform(0.3, 1.0) for _ in range(4)]
                self.bar_next = now + 0.13
            elif not playing:
                self.bar_tgt = [0.18] * 4
            self.glow *= 0.9
            att, rel = 0.32, 0.32
        self.bars = [b + (t - b) * (att if t > b else rel) for b, t in zip(self.bars, self.bar_tgt)]

    def eq(self, dr, x, y, h, color):
        """四根跳動的小條。x, y = 左上角 (畫布像素)，回傳寬度。"""
        bw, gap = self.d(3), self.d(2.2)
        for i, v in enumerate(self.bars):
            bh = max(bw, int(h * v))
            bx = x + i * (bw + gap)
            dr.rounded_rectangle((bx, y + (h - bh) / 2, bx + bw, y + (h + bh) / 2), radius=bw / 2, fill=color)
        return 4 * bw + 3 * gap

    def glyph(self, dr, kind, cx, cy, size, fill=(255, 255, 255, 240)):
        f = icon_font(self.d(size))
        if f:
            dr.text((cx, cy), GLYPH[kind], font=f, fill=fill, anchor="mm")

    def ring(self, dr, cx, cy, r, level, color, width, kind=None, gsize=None, charging=False, now=0.0):
        """電量圓環 (中間放裝置圖示)。充電中：綠環慢慢呼吸 + 內側光暈；快沒電：紅色閃動。"""
        K = 4  # 先畫在 4 倍大的圖上再縮小，圓弧才會平滑 (直接畫會一格一格的)
        width = max(2, width * 0.8)
        pad = int(width * 4) + 2
        size = int(2 * r + 2 * pad)
        big = Image.new("RGBA", (size * K, size * K), (0, 0, 0, 0))
        bd = ImageDraw.Draw(big)
        c, R, w = size * K / 2, r * K, max(2, int(width * K))
        box = (c - R, c - R, c + R, c + R)
        bd.ellipse(box, outline=(255, 255, 255, 34), width=w)  # 底圈淡淡的
        end = -90 + 360 * clamp(level / 100, 0.03, 1)
        a = 255
        if charging:
            b = 0.5 + 0.5 * math.sin(now * 2 * math.pi / 2.4)
            a = int(255 * (0.6 + 0.4 * b))
            for i, ga in enumerate((70, 32, 14)):
                o = w * (i + 1) * 0.95
                bd.arc((box[0] + o, box[1] + o, box[2] - o, box[3] - o), -90, end, fill=color + (int(ga * b),), width=max(2, w // 2))
        elif level <= 15:
            a = int(255 * (0.45 + 0.55 * (0.5 + 0.5 * math.cos(now * 2 * math.pi / 1.1))))
        if level > 0:
            bd.arc(box, start=-90, end=end, fill=color + (a,), width=w)
            rc = R - w / 2  # 兩端圓頭
            for ang in (-90, end):
                x, y = c + rc * math.cos(math.radians(ang)), c + rc * math.sin(math.radians(ang))
                bd.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=color + (a,))
        small = big.resize((size, size), Image.LANCZOS)
        paste_clipped(dr._image, small, int(round(cx - size / 2)), int(round(cy - size / 2)))
        if kind:
            self.glyph(dr, kind if kind in GLYPH else "device", cx, cy, gsize or (r / self.s) * 0.95)

    def sync_devices(self):
        """從 DeviceService 拿裝置清單和事件 (連上 / 快沒電 / 充電 / 充飽)。"""
        svc = self.runtime.get("devices")
        if svc is None:
            self.devices = []
            return
        if svc.version != self.dev_version:
            self.dev_version = svc.version
            self.devices = svc.connected() if self.opt("battery") else []
        evs = self.pending_low + svc.take_events()
        self.pending_low = []
        if not self.opt("battery"):
            return
        for kind, dv in evs:
            self.push(kind, {"device": 3.4, "low": 4.5, "charge": 3.0, "full": 3.0}.get(kind, 3.0), dev=dv)

    def accent(self, t):
        a = (t or {}).get("accent")
        if not a:
            return (255, 255, 255)
        r, g, b = a  # 太暗的顏色在黑底上看不清楚：往白色拉
        lum = 0.3 * r + 0.59 * g + 0.11 * b
        if lum < 150:
            k = (150 - lum) / 150
            r, g, b = (int(c + (255 - c) * k) for c in (r, g, b))
        return (r, g, b)

    # ───── 常駐的時間和天氣 ─────
    def weather_now(self):
        """(圖示, 溫度, 城市)；還沒設定城市或還沒抓到時是 None。"""
        if time.time() - self._wx_at > 1:
            self._wx_at = time.time()
            try:
                import notch_cards
                self._wx_now = notch_cards.now_weather(self)
            except Exception:
                self._wx_now = None
        return self._wx_now

    def clock_mode(self, t, text):
        """沒有歌詞在跑 (沒在播、暫停、前奏間奏、找不到歌詞、主視窗擋著)：時間和天氣當主角。"""
        return bool(self.opt("clock") and (not t or not text or not t["playing"]))

    def wx_len(self, size, city=False):
        """天氣那一段的寬度 (畫布像素)：圖示 + 溫度 (+ 城市)。"""
        wx = self.weather_now()
        if not wx:
            return 0
        d = self.d
        n = d(size + 1) + d(3) + ui_font(wx[1], d(size), 600).getlength(wx[1])
        if city and wx[2]:
            n += d(7) + ui_font(wx[2], d(size - 2), 500).getlength(wx[2])
        return n

    def draw_wx(self, dr, x, cy, size, alpha, city=False):
        """從 x 往右畫天氣。"""
        wx = self.weather_now()
        if not wx:
            return
        import notch_cards
        d = self.d
        icon, temp, name = wx
        isz = d(size + 1)
        notch_cards.draw_emoji(dr, (x + isz / 2, cy), icon, isz)
        x += isz + d(3)
        f = ui_font(temp, d(size), 600)
        dr.text((x, cy), temp, font=f, fill=(255, 255, 255, alpha), anchor="lm")
        if city and name:
            x += f.getlength(temp) + d(7)
            dr.text((x, cy), name, font=ui_font(name, d(size - 2), 500), fill=(255, 255, 255, int(alpha * 0.6)), anchor="lm")

    def big_clock_len(self, city):
        """大時鐘 (時間 + 天氣) 的寬度 (畫布像素)。"""
        d = self.d
        hm = time.strftime("%H:%M")
        n = ui_font(hm, d(15), 700).getlength(hm)
        wl = self.wx_len(14, city)
        return n + (d(12) + wl if wl else 0)

    def draw_big_clock(self, dr, cx, cy, alpha, city):
        d = self.d
        hm = time.strftime("%H:%M")
        f = ui_font(hm, d(15), 700)
        x = cx - self.big_clock_len(city) / 2
        dr.text((x, cy), hm, font=f, fill=(255, 255, 255, int(245 * alpha)), anchor="lm")
        self.draw_wx(dr, x + f.getlength(hm) + d(12), cy, 14, int(200 * alpha), city)

    # 收起來的大小 (螢幕像素)
    def collapsed_size(self, t, text):
        act = self.activity
        if act:
            k = act["kind"]
            if k == "song":
                at = act["track"]
                f1, s1 = fit(at.get("title") or "", self.d(15), self.d(300), 600)
                f2, s2 = fit(at.get("artist") or "", self.d(12), self.d(300), 400)
                tw = max(f1.getlength(s1), f2.getlength(s2)) / SS
                return int(self.px(clamp(16 + 46 + 14 + tw + 18 + 19 + 18, 300, 460))), self.px(66)
            if k in ("device", "low", "charge", "full"):
                dv = act["dev"]
                f, s = fit(self.act_label(k, dv), self.d(13), self.d(260), 600)
                return int(self.px(clamp(14 + 26 + 12 + f.getlength(s) / SS + 14 + 44 + 16, 250, 440))), self.px(PILL_H + 6)
            if k == "volume":
                return self.px(320), self.px(PILL_H + 6)
            if k in ("update", "updated"):
                return self.px(340), self.px(PILL_H + 6)
            if k == "timer":
                return self.px(320), self.px(PILL_H + 6)
            if k in ("net_off", "net_on"):
                return int(self.px(14 + 26 + 12 + ui_font("網路", self.d(13), 600).getlength("網路斷線了") / (self.d(100) / 100) + 20)), self.px(PILL_H + 6)
            if k in ("note", "alert"):
                f, txt = fit(act.get("text") or "", self.d(13), self.d(460), 600)
                return int(self.px(clamp(14 + 26 + 12 + f.getlength(txt) / (self.d(100) / 100) + 20, 150, 540))), self.px(PILL_H + 6)
        side = 24 if self.opt("cat") else 19  # 右邊的貓 / 音量條
        if self.clock_mode(t, text):
            if not t:  # 沒在播：(睡覺的貓 +) 大時鐘 + 天氣 + 城市
                pad = 2 * 20 + (34 if self.opt("cat") else 0)
                return int(clamp(self.px(pad) + self.big_clock_len(True) / SS, self.px(150), self.px(MAX_W))), self.px(PILL_H)
            base = CVM + CV + 16 + 14 + side + 15  # 封面 … 大時鐘 … 貓 / 音量條
            return int(clamp(self.px(base) + self.big_clock_len(False) / SS, self.px(MIN_W), self.px(MAX_W))), self.px(PILL_H)
        if not t:
            return self.px(150), self.px(PILL_H)
        if not text:
            return self.px(MIN_W), self.px(PILL_H)
        base = CVM + CV + 11 + 12 + side + 15  # dp：左邊距 + 封面 (或倒數) + 間距 … 間距 + 貓 / 音量條 + 右邊距
        if self.opt("clock"):  # 歌詞左邊小小的時間、右邊小小的天氣
            hm = time.strftime("%H:%M")
            extra = ui_font(hm, self.d(12), 600).getlength(hm) + self.d(19)
            wl = self.wx_len(12)
            base += (extra + (wl + self.d(19) if wl else 0)) / (self.d(100) / 100)  # d(1) 會被取整，拿來除會多算一截空白
        font, body = fit(text, self.d(14), self.d(MAX_W - base), 600, min_size=self.d(12))
        return int(clamp(self.px(base) + font.getlength(body) / SS, self.px(MIN_W), self.px(MAX_W))), self.px(PILL_H)

    def draw_activity(self, layer, act, t, now):
        d = self.d
        w, h = layer.size
        dr = ImageDraw.Draw(layer)
        k = act["kind"]
        if k == "song":
            at = act["track"]
            cs = d(46)
            layer.alpha_composite(self.cover(at, cs, d(11)), (d(16), (h - cs) // 2))
            tx = d(16) + cs + d(14)
            eqw = d(19)
            maxw = w - tx - d(18) - eqw - d(14)
            f1, s1 = fit(at.get("title") or "", d(15), maxw, 600)
            f2, s2 = fit(at.get("artist") or "", d(12), maxw, 400)
            dr.text((tx, h / 2 - d(2)), s1, font=f1, fill=(255, 255, 255, 250), anchor="ls")
            dr.text((tx, h / 2 + d(15)), s2, font=f2, fill=(255, 255, 255, 140), anchor="ls")
            if self.opt("cat"):
                self.draw_cat(layer, w - d(16) - d(28), h / 2, d(28), True, now)
            else:
                self.eq(dr, w - d(18) - eqw, (h - d(16)) // 2, d(16), self.accent(at) + (255,))
        elif k in ("device", "low", "charge", "full"):
            dv = act["dev"]
            col = RED if k == "low" else level_color(dv["level"], dv.get("charging"))
            r = d(13)
            cx, cy = d(14) + r, h / 2
            lv = 12 if k == "low" and dv["level"] > 15 else dv["level"]
            self.ring(dr, cx, cy, r, lv, col, d(2.6), dv["kind"], 11, charging=dv.get("charging"), now=now)
            tx = cx + r + d(12)
            pct = f"{dv['level']}%"
            pf = ui_font(pct, d(14), 600)
            pw = pf.getlength(pct)
            f, name = fit(self.act_label(k, dv), d(13), w - tx - pw - d(30), 600)
            dr.text((tx, h / 2), name, font=f, fill=(255, 255, 255, 240), anchor="lm")
            dr.text((w - d(16), h / 2), pct, font=pf, fill=col + (255,), anchor="rm")
        elif k in ("update", "updated"):
            col = (120, 170, 255) if k == "update" else (255, 214, 102)
            r = d(13)
            cx = d(14) + r
            dr.ellipse((cx - r, h / 2 - r, cx + r, h / 2 + r), fill=col + (60,))
            self.glyph(dr, "download" if k == "update" else "star", cx, h / 2, 12, fill=col + (255,))
            txt = f"有新版本 v{act['version']}" if k == "update" else f"已更新到 v{act['version']}"
            dr.text((cx + r + d(12), h / 2), txt, font=ui_font(txt, d(13), 600), fill=(255, 255, 255, 240), anchor="lm")
            btn = "更新" if k == "update" else "看新功能"
            bf = ui_font(btn, d(12), 600)
            bw = bf.getlength(btn) + d(20)
            dr.rounded_rectangle((w - d(12) - bw, h / 2 - d(12), w - d(12), h / 2 + d(12)), radius=d(12), fill=col + (255,))
            dr.text((w - d(12) - bw / 2, h / 2), btn, font=bf, fill=(20, 20, 30, 255), anchor="mm")
        elif k == "timer":
            r = d(13)
            cx = d(14) + r
            dr.ellipse((cx - r, h / 2 - r, cx + r, h / 2 + r), fill=ORANGE + (70,))
            self.glyph(dr, "bell", cx, h / 2, 12, fill=ORANGE + (255,))
            mins = max(1, round(act.get("total", 60) / 60))
            dr.text((cx + r + d(12), h / 2 - d(1)), "時間到！", font=ui_font("時間到", d(14), 700), fill=(255, 255, 255, 250), anchor="ls")
            sub = f"{mins} 分鐘計時"
            dr.text((cx + r + d(12), h / 2 + d(13)), sub, font=ui_font(sub, d(11), 400), fill=(255, 255, 255, 140), anchor="ls")
            btn = "知道了"
            bf = ui_font(btn, d(12), 600)
            bw = bf.getlength(btn) + d(20)
            dr.rounded_rectangle((w - d(12) - bw, h / 2 - d(12), w - d(12), h / 2 + d(12)), radius=d(12), fill=ORANGE + (255,))
            dr.text((w - d(12) - bw / 2, h / 2), btn, font=bf, fill=(20, 20, 30, 255), anchor="mm")
        elif k in ("note", "alert"):  # 一般提醒：ⓘ + 一行字；天氣特報：紅色的 !
            col = (150, 180, 255) if k == "note" else (255, 105, 97)
            r = d(13)
            cx = d(14) + r
            dr.ellipse((cx - r, h / 2 - r, cx + r, h / 2 + r), fill=col + (60,))
            mark = "i" if k == "note" else "!"
            dr.text((cx, h / 2), mark, font=ui_font(mark, d(15), 700), fill=col + (255,), anchor="mm")
            f, txt = fit(act.get("text") or "", d(13), w - (cx + r + d(12)) - d(16), 600)
            dr.text((cx + r + d(12), h / 2), txt, font=f, fill=(255, 255, 255, 240), anchor="lm")
        elif k in ("net_off", "net_on"):
            col = RED if k == "net_off" else GREEN
            r = d(13)
            cx = d(14) + r
            dr.ellipse((cx - r, h / 2 - r, cx + r, h / 2 + r), fill=col + (60,))
            self.glyph(dr, "wifi_off" if k == "net_off" else "wifi", cx, h / 2, 12, fill=col + (255,))
            txt = "網路斷線了" if k == "net_off" else "網路恢復了"
            dr.text((cx + r + d(12), h / 2), txt, font=ui_font(txt, d(13), 600), fill=(255, 255, 255, 240), anchor="lm")
        elif k == "volume":
            tgt = act["level"]
            # 音量條滑過去 (不是瞬間跳)：每一幀追上目標的一大半，滾很快也看得出在跟
            lv = getattr(self, "vol_disp", tgt)
            lv += (tgt - lv) * 0.45
            if abs(tgt - lv) < 0.004:
                lv = tgt
            self.vol_disp = lv
            g = "vol0" if tgt <= 0.001 else "vol1" if tgt < 0.34 else "vol2" if tgt < 0.67 else "vol3"
            self.glyph(dr, g, d(30), h / 2, 15)
            bx0, bx1 = d(54), w - d(64)
            bh = d(6)
            dr.rounded_rectangle((bx0, h / 2 - bh / 2, bx1, h / 2 + bh / 2), radius=bh / 2, fill=(255, 255, 255, 46))
            fx = bx0 + (bx1 - bx0) * clamp(lv, 0, 1)
            if fx > bx0 + 1:
                dr.rounded_rectangle((bx0, h / 2 - bh / 2, max(bx0 + bh, fx), h / 2 + bh / 2), radius=bh / 2,
                                     fill=(255, 255, 255, 240))
            txt = f"{round(tgt * 100)}%"
            dr.text((w - d(18), h / 2), txt, font=ui_font(txt, d(13), 600), fill=(255, 255, 255, 220), anchor="rm")
            app = act.get("app") or ""
            if app:
                dr.text((bx0, h / 2 - d(10)), app, font=ui_font(app, d(9), 600), fill=(255, 255, 255, 110), anchor="ls")

    @staticmethod
    def act_label(k, dv):
        return {"low": f"{dv['name']} 快沒電了", "charge": f"{dv['name']} 充電中",
                "full": f"{dv['name']} 已充飽"}.get(k, dv["name"])

    def draw_collapsed(self, pill, t, text, now, alpha):
        if alpha <= 0.01:
            return
        d = self.d
        w, h = pill.size
        layer = Image.new("RGBA", pill.size, (0, 0, 0, 0))
        dr = ImageDraw.Draw(layer)
        act = self.activity
        if act:
            ak = ease_out((now - act["start"]) / 0.38)
            al = Image.new("RGBA", pill.size, (0, 0, 0, 0))
            self.draw_activity(al, act, t, now)
            dy = int(d(10) * (1 - ak))  # 從下面滑上來
            if dy:
                moved = Image.new("RGBA", pill.size, (0, 0, 0, 0))
                moved.alpha_composite(al, (0, dy))
                al = moved
            self.blend(layer, al, ak)
        elif self.clock_mode(t, "" if self.line_key == ("covered",) else text):
            k = ease_out((now - self.switch_at) / 0.32)  # 換成時鐘時淡入
            if not t:
                if self.opt("cat"):  # 貓在左邊睡覺，時鐘在右邊
                    self.draw_cat(layer, d(20), h / 2, d(22), False, now)
                    self.draw_big_clock(dr, d(20 + 34) + (w - d(20 + 34) - d(20)) / 2, h / 2, k, True)
                else:
                    self.draw_big_clock(dr, w / 2, h / 2, k, True)
            else:
                cs = d(CV)
                if not self.fly:
                    self.small_cover(layer, t, cs, d(CVM), (h - cs) // 2, now)
                if self.opt("cat"):
                    eqw = d(24)
                    self.draw_cat(layer, w - d(15) - eqw, h / 2, eqw, t["playing"], now)
                else:
                    eqw = d(19)
                    self.eq(dr, w - d(15) - eqw, (h - d(14)) // 2, d(14), self.accent(t) + (255,))
                x0, x1 = d(CVM) + cs + d(16), w - d(15) - eqw - d(14)
                self.draw_big_clock(dr, (x0 + x1) / 2, h / 2, k, False)
        elif not t:
            f = ui_font("Hummi", d(13), 600)
            if self.opt("cat"):  # 沒在播：貓在旁邊睡覺
                dr.text((w / 2 + d(12), h / 2), "Hummi", font=f, fill=(255, 255, 255, 110), anchor="mm")
                self.draw_cat(layer, w / 2 - d(48), h / 2, d(22), False, now)
            else:
                dr.text((w / 2, h / 2), "Hummi", font=f, fill=(255, 255, 255, 110), anchor="mm")
        else:
            cs = d(CV)
            if not self.fly:
                self.small_cover(layer, t, cs, d(CVM), (h - cs) // 2, now)
            ac = self.accent(t) + (255,)
            if self.opt("cat"):
                eqw = d(24)
                self.draw_cat(layer, w - d(15) - eqw, h / 2, eqw, t["playing"], now)
            else:
                eqw = d(19)
                self.eq(dr, w - d(15) - eqw, (h - d(14)) // 2, d(14), ac)
            x0, x1 = d(CVM) + cs + d(11), w - d(15) - eqw - d(12)
            if self.opt("clock"):  # 左邊小小的時間、右邊小小的天氣，比歌詞淡
                hm = time.strftime("%H:%M")
                hf = ui_font(hm, d(12), 600)
                self.soft_text(layer, hm, hf, x0, h / 2, 135, "l")
                x0 += hf.getlength(hm) + d(9)
                hair = lambda x: dr.rectangle((x, h / 2 - d(6), x + max(1, d(0.8)), h / 2 + d(6)), fill=(255, 255, 255, 46))
                hair(x0)  # 細細一條隔開，時間才不會看起來像歌詞的一部分
                x0 += d(10)
                wl = self.wx_len(12)
                if wl:
                    x1 -= wl
                    self.draw_wx(dr, x1, h / 2, 12, 135)
                    x1 -= d(9)
                    hair(x1)
                    x1 -= d(10)
            k = ease_out((now - self.switch_at) / 0.32)
            for txt_i, (txt, a, dy) in enumerate(((self.prev_text, 1 - k, -d(9) * k), (text, k, d(9) * (1 - k)))):
                if not txt or a <= 0.01:
                    continue
                font, txt = fit(txt, d(14), x1 - x0, 600, min_size=d(12))
                tw = text_len(font, txt)
                cx = x0 + max(0, (x1 - x0 - tw) / 2)
                p = self.sung if txt_i else 1.0
                self.sweep_text(layer, txt, font, cx, h / 2 + dy, tw, p, a)
        self.blend(pill, layer, alpha)

    def draw_cat(self, layer, x, cy, size, playing, now):
        """哼哼貓：播放時跟著頻譜點頭、換歌時睜眼眨一下；暫停時睡覺，頭上飄 z。"""
        d = self.d
        if not playing:
            mood = "sleep"
        elif now - self.cat_blink_at < 0.32 or (now % 5.3) < 0.13:  # 換歌 / 偶爾眨一下眼
            mood = "open"
        else:
            mood = "happy"
        if playing:
            energy = sum(self.bars) / len(self.bars)
            dy = -d(2.6) * clamp((energy - 0.25) / 0.75, 0, 1) + d(0.5) * math.sin(now * 2 * math.pi * 1.6)
        else:
            dy = d(0.5) * math.sin(now * 2 * math.pi / 3.2)  # 睡覺的呼吸
        spr = cat_sprite(size, mood)
        layer.alpha_composite(spr, (int(x), int(cy - size / 2 + dy)))
        if not playing:  # z z
            dr = ImageDraw.Draw(layer)
            for i in range(2):
                ph = ((now / 2.4) + i * 0.5) % 1.0
                zx = x + size * (0.78 + 0.25 * ph)
                zy = cy - size * (0.45 + 0.55 * ph)
                zs = int(d(7 + 3 * ph))
                a = int(200 * math.sin(ph * math.pi))
                dr.text((zx, zy), "z", font=ui_font("z", zs, 700), fill=(220, 200, 255, a), anchor="mm")

    def timer_left(self, now):
        return max(0.0, self.timer_end - time.perf_counter()) if self.timer_end else 0.0

    def draw_timer_chip(self, dr, x, cy, now):
        """收起來時左邊的倒數 (碼錶圖示 + 剩下的時間)，回傳寬度。"""
        d = self.d
        left = self.timer_left(now)
        txt = f"{int(left // 60)}:{int(left % 60):02d}"
        f = ui_font(txt, d(12), 600)
        w = d(18) + f.getlength(txt) + d(10)
        dr.rounded_rectangle((x, cy - d(11), x + w, cy + d(11)), radius=d(11), fill=ORANGE + (50,))
        self.glyph(dr, "timer", x + d(11), cy, 10, fill=ORANGE + (255,))
        dr.text((x + d(20), cy), txt, font=f, fill=ORANGE + (255,), anchor="lm")
        return w

    def draw_timer(self, layer, dr, w, h, hit, now):
        """計時器頁：選時間；計時中顯示大大的倒數。"""
        d = self.d
        pad = d(20)
        self.glyph(dr, "back", pad + d(6), d(26), 12, fill=(255, 255, 255, 200))
        dr.text((pad + d(24), d(26)), "計時器", font=ui_font("計時器", d(15), 600), fill=(255, 255, 255, 245), anchor="lm")
        hit["back"] = (0, 0, pad + d(80), d(48))
        if self.timer_end:
            left = self.timer_left(now)
            cx, cy, r = w / 2, d(100), d(40)
            frac = left / max(1, self.timer_total)
            dr.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(255, 255, 255, 40), width=d(4))
            if frac > 0:
                dr.arc((cx - r, cy - r, cx + r, cy + r), start=-90, end=-90 + 360 * frac, fill=ORANGE + (255,), width=d(4))
            txt = f"{int(left // 60)}:{int(left % 60):02d}"
            dr.text((cx, cy), txt, font=ui_font(txt, d(22), 700), fill=(255, 255, 255, 250), anchor="mm")
            for i, (name, label) in enumerate((("t_plus", "+1 分鐘"), ("t_cancel", "取消"))):
                bw, bh = d(96), d(28)
                bx = cx - bw - d(6) if i == 0 else cx + d(6)
                by = h - d(44)
                dr.rounded_rectangle((bx, by, bx + bw, by + bh), radius=d(14),
                                     fill=(255, 255, 255, 30) if i == 0 else RED + (200,))
                dr.text((bx + bw / 2, by + bh / 2), label, font=ui_font(label, d(12), 600), fill=(255, 255, 255, 245), anchor="mm")
                hit[name] = (bx, by, bx + bw, by + bh)
            return
        gap = d(8)
        cols = 3
        cw = (w - 2 * pad - gap * (cols - 1)) / cols
        ch, y0 = d(30), d(52)
        for i, m in enumerate(TIMER_PRESETS):
            x = pad + (i % cols) * (cw + gap)
            y = y0 + (i // cols) * (ch + d(6))
            dr.rounded_rectangle((x, y, x + cw, y + ch), radius=d(10), fill=(255, 255, 255, 18))
            label = f"{m} 分鐘"
            dr.text((x + cw / 2, y + ch / 2), label, font=ui_font(label, d(13), 600), fill=(255, 255, 255, 230), anchor="mm")
            hit[f"t:{m}"] = (x, y, x + cw, y + ch)
        # 自訂：[−] 20 分鐘 [+] [開始]；滑鼠在這頁滾滾輪也可以調
        y = y0 + 3 * (ch + d(6)) + d(4)
        dr.text((pad + d(4), y + ch / 2), "自訂", font=ui_font("自訂", d(12), 600), fill=(255, 255, 255, 150), anchor="lm")
        bx = pad + d(44)
        bs = ch
        for name, glyph_txt, x in (("t_minus", "−", bx), ("t_more", "+", bx + bs + d(96))):
            dr.rounded_rectangle((x, y, x + bs, y + ch), radius=ch / 2, fill=(255, 255, 255, 26))
            dr.text((x + bs / 2, y + ch / 2 - d(1)), glyph_txt, font=ui_font("+", d(16), 600), fill=(255, 255, 255, 230), anchor="mm")
            hit[name] = (x, y, x + bs, y + ch)
        val = f"{self.timer_custom} 分鐘"
        dr.text((bx + bs + d(48), y + ch / 2), val, font=ui_font(val, d(14), 700), fill=ORANGE + (255,), anchor="mm")
        go = "開始"
        gx1 = w - pad
        gx0 = gx1 - d(76)
        dr.rounded_rectangle((gx0, y, gx1, y + ch), radius=ch / 2, fill=ORANGE + (255,))
        dr.text(((gx0 + gx1) / 2, y + ch / 2), go, font=ui_font(go, d(13), 700), fill=(20, 20, 30, 255), anchor="mm")
        hit["t_go"] = (gx0, y, gx1, y + ch)

    def start_timer(self, minutes):
        self.timer_total = int(minutes * 60)
        self.timer_end = time.perf_counter() + self.timer_total

    def collect_events(self, now):
        """不管膠囊有沒有顯示都要跑：計時到了、網路斷線 / 恢復。"""
        if self.timer_end and time.perf_counter() >= self.timer_end:
            total, self.timer_end = self.timer_total, None
            self.last_frame = now
            self.push("timer", 10.0, total=total)
            self.static_sig = None
            try:
                import winsound
                winsound.PlaySound("SystemNotification", winsound.SND_ALIAS | winsound.SND_ASYNC)
            except Exception:
                pass
        ev = self.runtime.pop("net_event", None)
        if ev:
            self.last_frame = now
            self.push("net_off" if ev == "off" else "net_on", 6.0 if ev == "off" else 3.0)

    def sweep_text(self, layer, text, font, x, cy, tw, prog, alpha, hi=248, lo=150, edge=None):
        """一行字：唱到的地方亮、還沒唱到的淡一點 (邊界是柔的)。x = 左緣。"""
        half = int(font.size) + 2
        w, h = int(tw) + 4, half * 2
        c = self.__dict__.setdefault("_swept", {})  # 描好的字存起來：每格只換亮暗，不用重新描字
        m = c.get((text, id(font), w))
        if m is None:
            m = Image.new("L", (w, h), 0)
            ImageDraw.Draw(m).text((2, half), text, font=font, fill=255, anchor="lm")
            if len(c) > 24:
                c.clear()
            c[(text, id(font), w)] = m
        hi, lo = hi * alpha, lo * alpha
        if prog >= 1:
            m = m.point([int(v * hi / 255) for v in range(256)])
        else:
            edge = edge or self.d(18)
            bx = prog * (tw + edge) - edge
            row = Image.new("L", (w, 1))
            row.putdata([int(lo + (hi - lo) * clamp(1 - (i - 2 - bx) / edge, 0, 1)) for i in range(w)])
            m = ImageChops.multiply(m, row.resize((w, h), Image.NEAREST))
        im = Image.new("RGBA", (w, h), (255, 255, 255, 0))
        im.putalpha(m)
        paste_clipped(layer, im, int(round(x)) - 2, int(round(cy)) - half)

    def soft_text(self, layer, text, font, x, cy, alpha, anchor="l"):
        """半透明的字，用疊的 (直接畫會把不透明的底挖成半透明)。anchor：l 靠左 / m 置中。"""
        key = (text, id(font), alpha)
        c = self.__dict__.setdefault("_soft", {})
        im = c.get(key)
        if im is None:
            half = int(font.size) + 2
            m = Image.new("L", (int(font.getlength(text)) + 6, half * 2), 0)
            ImageDraw.Draw(m).text((3, half), text, font=font, fill=alpha, anchor="lm")
            im = Image.new("RGBA", m.size, (255, 255, 255, 0))
            im.putalpha(m)
            if len(c) > 40:
                c.clear()
            c[key] = im
        paste_clipped(layer, im, int(round(x - (im.width / 2 if anchor == "m" else 3))), int(round(cy)) - im.height // 2)

    def next_line(self, pos):
        """下一句歌詞 (展開後小小一行，先看到才接得上)。"""
        lyr = self.state.get("lyrics") or {}
        tt = pos + self.config.get("offset", 0)
        for l in lyr.get("lines") or []:
            if l.get("t") is not None and l["t"] > tt and (l.get("text") or "").strip():
                return l["text"].strip()
        return ""

    def karaoke(self, layer, text, x, cy, max_w, prog):
        """展開後的大字歌詞 (靠左)，回傳用了幾行。太長就在空格或中間附近分兩行，掃光照順序走完兩行。"""
        d = self.d
        font = ui_font(text, d(18), 700)
        if text_len(font, text) <= max_w:
            self.sweep_text(layer, text, font, x, cy, text_len(font, text), prog, 1.0, hi=255, lo=122, edge=d(26))
            return 1
        rows = self.two_rows(text, max_w)
        font, rows, wd = rows
        done, tot = 0.0, sum(wd)
        for n, (line, tw) in enumerate(zip(rows, wd)):
            self.sweep_text(layer, line, font, x, cy + d(n * 24 - 3), tw, clamp((prog * tot - done) / max(1, tw), 0, 1), 1.0, hi=255, lo=122, edge=d(26))
            done += tw
        return len(rows)

    def two_rows(self, text, max_w):
        """分成兩行：優先在空格、標點後面斷，兩行差不多長；還是放不下就縮一點字，最後才截斷。"""
        key = (text, max_w)
        c = self.__dict__.setdefault("_rows", {})
        if key not in c:
            if len(c) > 30:
                c.clear()
            for size in (16, 15, 14, 13):
                f = ui_font(text, self.d(size), 700)
                cand = []
                for i in range(1, len(text)):
                    a, b = text[:i].rstrip(), text[i:].lstrip()
                    nice = text[i - 1].isspace() or text[i - 1] in "，。、！？,;；!?…"
                    if not a or not b or not nice and (ord(text[i - 1]) < 0x2e80 or ord(text[i]) < 0x2e80) or b[0] in "，。、！？）」』,.!?)":
                        continue
                    wa, wb = f.getlength(a), f.getlength(b)
                    if max(wa, wb) <= max_w:
                        cand.append((abs(wa - wb) - (max_w * 0.35 if nice else 0), [a, b], [wa, wb]))
                if cand:
                    _, rows, wd = min(cand, key=lambda q: q[0])
                    break
            else:
                f = ui_font(text, self.d(13), 700)
                i = next((i for i in range(len(text), 0, -1) if f.getlength(text[:i]) <= max_w), 1)
                f2, b = fit(text[i:].lstrip(), self.d(13), max_w, 700)
                rows = [text[:i], b]
                wd = [f.getlength(q) for q in rows]
            c[key] = (f, rows, wd)
        return c[key]

    def hover_button(self, hit=None):
        """滑鼠現在停在播放頁的哪顆按鈕上。"""
        if not (self.expanded and self.hover_local and self.page == "main" and self.card == "main"):
            return None
        x, y = self.hover_local
        for k in ("toggle", "prev", "next", "settings", "timer", "main_btn"):
            q = (hit or self.hit).get(k)
            if q and q[0] <= x <= q[2] and q[1] <= y <= q[3]:
                return k
        return None

    def draw_hover(self, layer, hit):
        """滑到按鈕上：後面浮出一塊淡淡的圓，知道按得到。"""
        k = self.hover_button(hit)
        q = hit.get(k) if k else None
        if not q:
            return
        R = self.d(18 if k == "toggle" else 14)
        im = Image.new("L", (R * 4, R * 4), 0)
        ImageDraw.Draw(im).ellipse((1, 1, R * 4 - 2, R * 4 - 2), fill=34)
        im = im.resize((R * 2, R * 2), Image.LANCZOS)
        layer.paste((255, 255, 255, 255), (int((q[0] + q[2]) / 2) - R, int((q[1] + q[3]) / 2) - R), im) if layer.getpixel((2, layer.height // 2))[3] == 255 \
            else layer.alpha_composite(Image.merge("RGBA", (Image.new("L", im.size, 255),) * 3 + (im,)), (int((q[0] + q[2]) / 2) - R, int((q[1] + q[3]) / 2) - R))

    def cards(self):
        import notch_cards
        return notch_cards.enabled(self.config)

    def top_h(self):
        """展開後上半部 (內容 + 翻頁小圓點) 的高度，下面才是裝置電量列。"""
        return EXP_H + (DOTS_H if self.page == "main" and len(self.cards()) > 1 else 0)

    def exp_height(self):
        if self.page == "timer" and not self.timer_end:
            return EXP_H + 44  # 多一列「自訂」
        if self.page == "settings":
            return EXP_H + 36  # 開關有五列
        return self.top_h() + (DEV_ROW if self.devices and self.opt("battery") else 0)

    def flip(self, step):
        """換到前 / 後一頁 (到底就停住，不繞回去)。"""
        cs = self.cards()
        i = cs.index(self.card) if self.card in cs else 0
        j = max(0, min(len(cs) - 1, i + step))
        if j != i:
            self.set_card(cs[j])

    def set_card(self, card):
        """換頁 (點小圓點、箭頭、滾輪)：舊的那頁留著，新的從中間開花一樣長出來。"""
        if card != self.card and self.expanded and animations_on() and not self.slide:
            self.bloom = (self.card, time.perf_counter())
        self.card = card
        self.static_sig = None

    def draw_dots(self, dr, w, hit, y, ac):
        d = self.d
        cs = self.cards()
        if len(cs) < 2:
            return
        import notch_cards
        names = dict(notch_cards.CARDS)
        small, pitch, worm = d(5), d(15), d(14)
        i = cs.index(self.card) if self.card in cs else 0
        last = len(cs) - 1
        h = min(self.dot_w.setdefault("h", i), last)  # 第一次畫時記住目前這頁，之後換頁才有起點
        t = min(self.dot_w.setdefault("t", i), last)
        lab = names.get(self.card, "") if self.card != "main" else ""
        lfont = ui_font(lab, d(10), 600) if lab else None
        total = pitch * last + worm
        x0 = (w - total) / 2 + worm / 2  # 第一顆的中心；小圓點永遠置中，頁名接在右邊 (換頁時圓點才不會左右跳)
        for n, k in enumerate(cs):
            cx = x0 + pitch * n
            dr.ellipse((cx - small / 2, y - small / 2, cx + small / 2, y + small / 2), fill=(255, 255, 255, 80))
            hit["card:" + k] = (cx - pitch / 2, y - d(9), cx + pitch / 2, y + d(9))
        # 選中的那條 (尺蠖)：從後端 t 伸到前端 h
        a, b = x0 + pitch * min(h, t) - worm / 2, x0 + pitch * max(h, t) + worm / 2
        dr.rounded_rectangle((a, y - small / 2, b, y + small / 2), radius=small / 2, fill=tuple(ac[:3]) + (240,))
        if lab:
            dr.text((x0 + pitch * last + worm / 2 + d(6), y), lab, font=lfont, fill=(255, 255, 255, 120), anchor="lm")

    def neighbor(self, step):
        cs = self.cards()
        i = cs.index(self.card) if self.card in cs else 0
        j = i + step
        return cs[j] if 0 <= j < len(cs) else None

    def draw_side_arrows(self, layer, w, hit, ac):
        """滑鼠移到膠囊左右邊緣時，邊緣浮出一條淡淡的主題色光帶和細線箭頭 (點一下翻頁)。
        光是半透明的，底下的字還看得到；滑到光帶上光會亮一點、箭頭往外推一下。"""
        d = self.d
        H, cy, sw = d(EXP_H), d(EXP_H / 2 - 4), d(48)
        hx = self.hover_local[0] if self.hover_local else None
        ac = tuple(ac[:3])
        for name, step in (("flip_prev", -1), ("flip_next", 1)):
            if self.neighbor(step) is None:
                continue
            hit[name] = (0 if step < 0 else w - d(30), d(24), d(30) if step < 0 else w, d(EXP_H - 24))
            if hx is None or not (hx < d(52) if step < 0 else hx > w - d(52)):
                continue
            on = hx < d(30) if step < 0 else hx > w - d(30)
            # 光帶：從邊緣往內慢慢淡掉
            top = int((66 if on else 50))
            row = Image.new("L", (sw, 1))
            row.putdata([int(top * (1 - (i + .5) / sw) ** 1.6) for i in range(sw)])
            if step > 0:
                row = row.transpose(Image.FLIP_LEFT_RIGHT)
            strip = Image.new("RGBA", (sw, H), ac + (255,))
            strip.putalpha(row.resize((sw, H)))
            layer.alpha_composite(strip, (0 if step < 0 else w - sw, 0))
            # 細線箭頭 (外面一圈主題色的光暈)
            cx = (d(18) if step < 0 else w - d(18)) + step * (d(2) if on else 0)
            pts = [(cx - step * d(3.5), cy - d(7)), (cx + step * d(3.5), cy), (cx - step * d(3.5), cy + d(7))]
            sw_ = max(2, d(2.2))
            glow = Image.new("RGBA", layer.size, (0, 0, 0, 0))
            ImageDraw.Draw(glow).line(pts, fill=ac + (230,), width=sw_ * 2, joint="curve")
            layer.alpha_composite(glow.filter(ImageFilter.GaussianBlur(d(3))))
            gd = ImageDraw.Draw(layer)
            col = (255, 255, 255, 255 if on else 218)
            gd.line(pts, fill=col, width=sw_, joint="curve")
            for x, y in (pts[0], pts[2]):  # 圓頭
                gd.ellipse((x - sw_ / 2, y - sw_ / 2, x + sw_ / 2, y + sw_ / 2), fill=col)

    def options(self):
        """設定頁的開關狀態 (0.5 秒更新一次)。"""
        if time.perf_counter() - self.opt_cache_at > 0.5 and self.runtime.get("get_option"):
            try:
                self.opt_cache = {k: self.runtime["get_option"](k) for k, _ in SETTINGS}
            except Exception:
                pass
            self.opt_cache_at = time.perf_counter()
        return self.opt_cache

    def draw_settings(self, layer, dr, w, h, hit):
        d = self.d
        pad = d(20)
        self.glyph(dr, "back", pad + d(6), d(26), 12, fill=(255, 255, 255, 200))
        dr.text((pad + d(24), d(26)), "設定", font=ui_font("設定", d(15), 600), fill=(255, 255, 255, 245), anchor="lm")
        hit["back"] = (0, 0, pad + d(70), d(48))
        more = "更多設定"
        mf = ui_font(more, d(12), 500)
        mw = mf.getlength(more)
        dr.text((w - pad - d(14), d(26)), more, font=mf, fill=(255, 255, 255, 150), anchor="rm")
        self.glyph(dr, "chevron", w - pad - d(5), d(26), 9, fill=(255, 255, 255, 150))
        hit["more"] = (w - pad - d(14) - mw - d(6), 0, w, d(48))
        opts = self.options()
        items = [(k, lb) for k, lb in SETTINGS if k != "autostart" or self.runtime.get("can_autostart")]
        gap = d(8)
        cw = (w - 2 * pad - gap) / 2
        ch, y0 = d(28), d(50)
        for i, (k, label) in enumerate(items):
            col, row = i % 2, i // 2
            x = pad + col * (cw + gap)
            y = y0 + row * (ch + d(5))
            dr.rounded_rectangle((x, y, x + cw, y + ch), radius=d(9), fill=(255, 255, 255, 16))
            f, lb = fit(label, d(12), cw - d(54), 500)
            dr.text((x + d(10), y + ch / 2), lb, font=f, fill=(255, 255, 255, 225), anchor="lm")
            on = bool(opts.get(k))
            sw, sh = d(30), d(17)
            sx, sy = x + cw - d(10) - sw, y + (ch - sh) / 2
            dr.rounded_rectangle((sx, sy, sx + sw, sy + sh), radius=sh / 2,
                                 fill=(GREEN + (255,)) if on else (255, 255, 255, 50))
            kx = sx + sw - sh / 2 if on else sx + sh / 2
            kr = sh / 2 - d(2)
            dr.ellipse((kx - kr, sy + sh / 2 - kr, kx + kr, sy + sh / 2 + kr), fill=(255, 255, 255, 255))
            hit["opt:" + k] = (x, y, x + cw, y + ch)

    def draw_devices(self, layer, dr, w, h, hit, now):
        """裝置頁：每個連線中的裝置一張卡片，大圓環 + 名稱 + 電量 + 剩餘時間。"""
        d = self.d
        pad = d(20)
        self.glyph(dr, "back", pad + d(6), d(26), 12, fill=(255, 255, 255, 200))
        dr.text((pad + d(24), d(26)), "裝置", font=ui_font("裝置", d(15), 600), fill=(255, 255, 255, 245), anchor="lm")
        hit["back"] = (0, 0, pad + d(70), d(48))
        more = "全部裝置"
        mf = ui_font(more, d(12), 500)
        mw = mf.getlength(more)
        dr.text((w - pad - d(14), d(26)), more, font=mf, fill=(255, 255, 255, 150), anchor="rm")
        self.glyph(dr, "chevron", w - pad - d(5), d(26), 9, fill=(255, 255, 255, 150))
        hit["devices_main"] = (w - pad - d(14) - mw - d(6), 0, w, d(48))
        devs = list(self.devices)[:6]
        if not devs:
            dr.text((w / 2, h / 2), "沒有連線中的裝置", font=ui_font("沒", d(13), 400), fill=(255, 255, 255, 120), anchor="mm")
            return
        cols = 2 if len(devs) == 4 else min(3, len(devs))
        rows = (len(devs) + cols - 1) // cols
        gap = d(10)
        cw = (w - 2 * pad - gap * (cols - 1)) / cols
        top = d(50)
        ch = min(d(124), (h - top - d(14) - gap * (rows - 1)) / rows)
        for i, dv in enumerate(devs):
            x = pad + (i % cols) * (cw + gap)
            y = top + (i // cols) * (ch + gap)
            dr.rounded_rectangle((x, y, x + cw, y + ch), radius=d(14), fill=(255, 255, 255, 14))
            col = level_color(dv["level"], dv.get("charging"))
            big = ch > d(80)
            r = d(21) if big else d(13)
            cx = x + (cw / 2 if big else d(12) + r)
            cy = y + (d(12) + r if big else ch / 2)
            self.ring(dr, cx, cy, r, dv["level"], col, d(3.2 if big else 2.4), dv["kind"], 15 if big else 10,
                      charging=dv.get("charging"), now=now)
            pct = f"{dv['level']}%"
            sub = "充電中" if dv.get("charging") else (
                (f"約 {dv['hours']:.0f} 小時" if dv["hours"] >= 2 else f"約 {round(dv['hours'] * 60)} 分鐘")
                if dv.get("hours") else "")
            if big:
                f, nm = fit(dv["name"], d(12), cw - d(16), 600)
                dr.text((x + cw / 2, cy + r + d(16)), nm, font=f, fill=(255, 255, 255, 230), anchor="mm")
                line = pct + (f" · {sub}" if sub else "")
                dr.text((x + cw / 2, cy + r + d(33)), line, font=ui_font(line, d(11), 500), fill=col + (230,), anchor="mm")
            else:
                tx = cx + r + d(10)
                f, nm = fit(dv["name"], d(11), x + cw - tx - d(8), 600)
                dr.text((tx, cy - d(7)), nm, font=f, fill=(255, 255, 255, 230), anchor="lm")
                line = pct + (f" · {sub}" if sub else "")
                f2, line = fit(line, d(10), x + cw - tx - d(8), 500)
                dr.text((tx, cy + d(9)), line, font=f2, fill=col + (230,), anchor="lm")

    def _draw_main(self, layer, dr, w, hit, t, pos, text, note, prog, now, part="all"):
        """播放頁的內容 (封面、歌名、這句歌詞、進度、按鈕)。
        part：static = 只畫不會動的 (可以存起來)、live = 只畫會動的 (直接畫在不透明的底上)、all = 都畫。"""
        st, live = part != "live", part != "static"
        d = self.d
        pad = d(20)
        if t:
            ac = self.accent(t)
            cs, m = d(BIG), d(BIGM)
            tx = m + cs + d(16)
            if self.vinyl_on(t):
                tx = m + cs + d(BIG_OUT + 46 + 14)
                if live:
                    self.draw_vinyl(layer, t, m, m, now)
            if live and not self.fly:  # 封面可能晚一點才到，不存進底圖
                layer.alpha_composite(self.cover(t, cs, d(30 - BIGM)), (m, m))
            hit["main"] = (m, m, m + cs, m + cs)
            eqw = 4 * d(3) + 3 * d(2.2)
            if live:
                self.eq(dr, w - pad - d(19), d(21), d(16), ac + (255,))
            font, title = fit(t.get("title") or "—", d(17), w - tx - pad - eqw - d(12), 700)
            if st:
                dr.text((tx, d(35)), title, font=font, fill=(255, 255, 255, 255), anchor="ls")
            font, artist = fit(t.get("artist") or "", d(13), w - tx - pad - eqw - d(12), 500)
            if st:
                dr.text((tx, d(54)), artist, font=font, fill=(255, 255, 255, 165), anchor="ls")
            # 這一句歌詞 (卡拉OK)：放得下就一行 + 下一句，太長就分兩行，不縮成小字
            if not live:
                pass
            elif text:
                rows = self.karaoke(layer, text, tx, d(82), w - tx - pad, prog)
                nx = self.next_line(pos) if rows == 1 else ""
                if nx:
                    f, nx = fit(nx, d(13), w - tx - pad, 500)
                    self.soft_text(layer, nx, f, tx, d(105), 120, "l")
            else:
                f = ui_font(note, d(14), 500)
                self.soft_text(layer, note, f, tx, d(84), 125, "l")
            # 進度條
            dur = t.get("duration") or 0
            py = d(135)
            tf = ui_font("0:00", d(11), 500)
            bx0, bx1 = pad + d(38), w - pad - d(38)
            if live:
                self.soft_text(layer, fmt(pos), tf, pad, py, 145, "l")
            if st:
                dr.text((w - pad, py), fmt(dur), font=tf, fill=(255, 255, 255, 145), anchor="rm")
            bh = d(5) // 2 * 2
            if st:
                dr.rounded_rectangle((bx0, py - bh // 2, bx1, py + bh // 2), radius=bh // 2, fill=(255, 255, 255, 52))
            if dur > 0:
                fx = bx0 + (bx1 - bx0) * clamp(pos / dur, 0, 1)
                if live:
                    dr.rounded_rectangle((bx0, py - bh // 2, int(max(bx0 + bh, fx)), py + bh // 2), radius=bh // 2,
                                         fill=(244, 244, 246, 255))
                hit["seek"] = (bx0, py - d(10), bx1, py + d(10), dur)
            # 按鈕
            by = d(163)
            cx = w // 2
            if st:
                self.glyph(dr, "prev", cx - d(58), by, 17)
                self.glyph(dr, "pause" if t["playing"] else "play", cx, by, 24)
                self.glyph(dr, "next", cx + d(58), by, 17)
            hit["prev"] = (cx - d(78), by - d(16), cx - d(38), by + d(16))
            hit["toggle"] = (cx - d(22), by - d(18), cx + d(22), by + d(18))
            hit["next"] = (cx + d(38), by - d(16), cx + d(78), by + d(16))
        elif st:
            f = ui_font("沒有在播放", d(15), 600)
            dr.text((w / 2, d(76)), "沒有在播放", font=f, fill=(255, 255, 255, 200), anchor="mm")
            f2 = ui_font("在", d(12), 400)
            dr.text((w / 2, d(102)), "在 Spotify 或 YouTube Music 播一首歌", font=f2, fill=(255, 255, 255, 110), anchor="mm")
        # 右下：回到主視窗；左下：設定
        mx, my = w - pad - d(7), d(163)
        if st:
            self.glyph(dr, "window", mx, my, 15, fill=(255, 255, 255, 170))
        hit["main_btn"] = (mx - d(18), my - d(16), mx + d(18), my + d(16))
        gx = pad + d(7)
        if st:
            self.glyph(dr, "settings", gx, my, 15, fill=(255, 255, 255, 170))
        hit["settings"] = (gx - d(18), my - d(16), gx + d(18), my + d(16))
        tx = gx + d(34)  # 計時器 (計時中是橘色)
        if st:
            self.glyph(dr, "timer", tx, my, 15, fill=(ORANGE + (235,)) if self.timer_end else (255, 255, 255, 170))
        hit["timer"] = (tx - d(16), my - d(16), tx + d(16), my + d(16))

    def draw_expanded(self, pill, t, pos, text, note, prog, now, alpha):
        if alpha <= 0.01:
            return
        d = self.d
        w, h = d(EXP_W), d(self.exp_height())
        off = (pill.width - w) // 2
        self.exp_offset = off
        bg = self.backdrop(t, w, h) if t else None  # 專輯色的底：最後才跟內容一起貼 (彈簧晃動時要拉滿膠囊)
        sl = int(round(self.slide))
        if self.settled_main(pill, bg, alpha, t, sl, w, h):
            self.draw_settled(pill, bg, w, h, off, t, pos, text, note, prog, now)
            return
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        dr = ImageDraw.Draw(layer)
        pad = d(20)
        hit = {}
        if self.page in ("settings", "devices", "timer"):
            if self.page == "settings":
                self.draw_settings(layer, dr, w, h, hit)
            elif self.page == "timer":
                self.draw_timer(layer, dr, w, h, hit, now)
            else:
                self.draw_devices(layer, dr, w, h, hit, now)
            self.hit = hit
            self.place_expanded(pill, layer, bg, alpha)
            return
        import notch_cards
        if self.card not in self.cards():
            self.card = "main"
        ch_ = d(EXP_H)

        def content(card):
            cl = Image.new("RGBA", (w, ch_), (0, 0, 0, 0))
            cdr, chit = ImageDraw.Draw(cl), {}
            if card != "main":
                notch_cards.draw(self, card, cl, cdr, w, ch_, chit, now, t)
            else:
                self._draw_main(cl, cdr, w, chit, t, pos, text, note, prog, now)
            return cl, chit
        bl = getattr(self, "bloom", None)
        if bl and (sl or bl[0] not in self.cards() or bl[0] == self.card):
            bl = self.bloom = None
        if not bl and not sl and self.card == "main":
            cur = None  # 最常見的情況 (播放頁、沒在換頁)：直接畫在 layer 上，少開一張圖、少疊一次
            self._draw_main(layer, dr, w, hit, t, pos, text, note, prog, now)
        else:
            cur, chit = content(self.card)
        if cur is None:
            self.draw_side_arrows(layer, w, hit, self.accent(t) if t else (185, 166, 255))
        elif bl:
            k = clamp((time.perf_counter() - bl[1]) / BLOOM_T, 0, 1)
            old, _ = content(bl[0])
            layer.alpha_composite(old)
            self.bloom_reveal(layer, cur, k, self.accent(t) if t else (185, 166, 255), bg)
            hit.update(chit)
        elif sl and self.slide_card in self.cards():
            other, _ = content(self.slide_card)  # 拖曳 / 滑回定位中：旁邊那頁一起畫
            paste_clipped(layer, cur, sl, 0)
            paste_clipped(layer, other, sl - w if sl > 0 else sl + w, 0)
        elif sl:
            paste_clipped(layer, cur, sl, 0)
        else:
            layer.alpha_composite(cur)
            hit.update(chit)
            self.draw_side_arrows(layer, w, hit, self.accent(t) if t else (185, 166, 255))
        dr = ImageDraw.Draw(layer)
        top = self.top_h()
        self.draw_dots(dr, w, hit, d(EXP_H + DOTS_H / 2 - 3), self.accent(t) if t else (185, 166, 255))
        self.draw_battery_row(layer, dr, w, h, hit, now)
        self.hit = hit
        self.place_expanded(pill, layer, bg, alpha)

    def draw_battery_row(self, layer, dr, w, h, hit, now, y0=0):
        """最下面那列：每個裝置的電量圓環。y0：layer 是從第幾列開始的 (只畫這一條時用)。"""
        if not (self.devices and self.opt("battery")):
            return
        d = self.d
        top, pad = self.top_h(), d(20)
        devs = list(self.devices)[:4]
        ry, ly = d(top + DEV_ROW / 2 - 4) - y0, d(top - 6) - y0
        dr.line((pad, ly, w - pad, ly), fill=(255, 255, 255, 24), width=max(1, d(0.6)))
        chips = []
        for dv in devs:
            pct = f"{dv['level']}%"
            pf = ui_font(pct, d(12), 600)
            chips.append((dv, pct, pf, d(22) + d(6) + pf.getlength(pct)))
        gap = d(22)
        total = sum(c[3] for c in chips) + gap * (len(chips) - 1)
        x = (w - total) / 2
        for dv, pct, pf, cw in chips:
            col = level_color(dv["level"], dv.get("charging"))
            self.ring(dr, x + d(11), ry, d(11), dv["level"], col, d(2), dv["kind"], 9,
                      charging=dv.get("charging"), now=now)
            dr.text((x + d(28), ry), pct, font=pf, fill=(255, 255, 255, 210), anchor="lm")
            x += cw + gap
        hit["devices"] = (0, d(top - 6), w, h)

    def settled_main(self, pill, bg, alpha, t, sl, w, h):
        """展開著、停在播放頁、什麼都沒在滑：最常見的情況，可以只畫會動的東西。"""
        hx = self.hover_local[0] if self.hover_local else None
        return bool(t) and bg is not None and alpha >= 0.999 and not sl and self.page == "main" and self.card == "main" \
            and not getattr(self, "bloom", None) and abs(pill.width - w) <= 2 and abs(pill.height - h) <= 2 \
            and (hx is None or self.d(52) <= hx <= w - self.d(52))

    def draw_settled(self, pill, bg, w, h, off, t, pos, text, note, prog, now):
        """不會動的部分 (底、歌名、按鈕…) 存成一張，每格只疊上唱片、歌詞、進度這些會動的。"""
        key = (id(bg), t["track_id"], t.get("title"), t.get("artist"), t.get("duration"), t["playing"], bool(self.timer_end), w, h, self.vinyl_on(t))
        if getattr(self, "_still_key", None) != key:
            top = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            hit = {}
            self._draw_main(top, ImageDraw.Draw(top), w, hit, t, pos, text, note, prog, now, part="static")
            self.draw_side_arrows(top, w, hit, self.accent(t))
            im = bg.copy()
            im.alpha_composite(top)
            self._still_key, self._still, self._still_hit, self._still_bg = key, im, hit, bg
        im, hit = self._still.copy(), dict(self._still_hit)
        dr = ImageDraw.Draw(im)
        self._draw_main(im, dr, w, {}, t, pos, text, note, prog, now, part="live")
        self.draw_hover(im, hit)
        ac = self.accent(t)
        y0 = self.d(EXP_H - 8)
        low = Image.new("RGBA", (w, h - y0), (0, 0, 0, 0))  # 小圓點和電量列有半透明的線，先畫在自己那一條上再疊
        ld = ImageDraw.Draw(low)
        self.draw_dots(ld, w, hit, self.d(EXP_H + DOTS_H / 2 - 3) - y0, ac)
        self.draw_battery_row(low, ld, w, h, hit, now, y0)
        im.alpha_composite(low, (0, y0))
        for k, r in list(hit.items()):
            if k.startswith("card:"):
                hit[k] = (r[0], r[1] + y0, r[2], r[3] + y0) + tuple(r[4:])
        self.hit = hit
        o = (pill.width - w) // 2
        pill.paste(im, (o, 0))

    def place_expanded(self, pill, layer, bg, alpha):
        """展開的內容貼到膠囊上。展開 / 收起時膠囊用彈簧晃，比內容大或小：
        專輯色的底拉滿整個膠囊、內容等比例縮放放在正中間，三樣東西一起晃 (不然黑色的殼會自己抖、內容被切掉)。"""
        pw, ph = pill.size
        w, h = layer.size
        same = abs(pw - w) <= 2 and abs(ph - h) <= 2
        if same and alpha >= 0.999:  # 平常展開著：底是不透明的，直接蓋上去再疊內容 (少複製、少混合一整張)
            off = (pw - w) // 2
            if bg is not None:
                pill.paste(bg.crop((max(0, -off), 0, max(0, -off) + min(w, pw - max(0, off)), min(h, ph))), (max(0, off), 0))
            paste_clipped(pill, layer, off, 0)
            return
        if bg is not None:
            full = bg.copy()
            full.alpha_composite(layer)
            layer = full
        if same:
            self.blend(pill, layer, alpha, ((pw - w) // 2, 0))
            return
        # 晃動中每一格都要縮放：整張一次拉成膠囊的大小 (像果凍一樣跟著壓扁拉長)。
        # 畫布本來就是放大畫的、之後還會縮小到螢幕上，用最快的 NEAREST 看不出差別，一格只多 2-3 ms
        self.blend(pill, layer.resize((pw, ph), Image.NEAREST), alpha)
        # 按鈕的位置跟著縮放 (晃動中按下去也按得到畫面上那顆)
        self.hit = scale_hits(self.hit, pw / w, ph / h)
        self.exp_offset = 0

    def bloom_reveal(self, layer, cur, k, ac, bg=None):
        """新的那頁從中間的圓長大蓋過舊的；圓的邊緣有一圈主題色的光，舊的那頁稍微變暗。"""
        w, h = cur.size
        e = 1 - (1 - k) ** 3  # ease-out：一開始開得快，快蓋滿時放慢
        R = e * (w * w + h * h) ** 0.5 / 2 + 1
        cx, cy = w / 2, h / 2
        if k < 1:
            dim = Image.new("RGBA", (w, h), (0, 0, 0, int(70 * min(1, k * 3) * (1 - k))))
            layer.alpha_composite(dim, (0, 0))
        m = Image.new("L", (w, h), 0)
        ImageDraw.Draw(m).ellipse((cx - R, cy - R, cx + R, cy + R), fill=255)
        m = ImageChops.multiply(m, cur.getchannel("A"))
        piece = cur.copy()
        piece.putalpha(m)
        # 新頁底下先鋪膠囊底色 (有封面模糊背景就鋪那個)，舊頁才不會從新頁的透明處透出來
        base = bg.crop((0, 0, w, h)) if bg is not None else Image.new("RGBA", (w, h), tuple(self.fillc[:3]) + (255,))
        fill = Image.new("RGBA", (w, h), tuple(self.fillc[:3]) + (255,))
        fill.alpha_composite(base)
        bm = Image.new("L", (w, h), 0)
        ImageDraw.Draw(bm).ellipse((cx - R, cy - R, cx + R, cy + R), fill=255)
        fill.putalpha(bm)
        layer.alpha_composite(fill)
        layer.alpha_composite(piece)
        if k < 1:
            ring = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            a = int(230 * (1 - k) ** .7)
            ImageDraw.Draw(ring).ellipse((cx - R, cy - R, cx + R, cy + R), outline=tuple(ac[:3]) + (a,), width=max(3, self.d(2.5)))
            ring = ring.filter(ImageFilter.GaussianBlur(self.d(1.5)))
            layer.alpha_composite(ring)

    def rim(self, pill, mask, color, strength):
        """膠囊邊緣跟著音樂亮起來：從邊緣往內柔柔淡掉，下緣比較亮 (畫在膠囊裡面，不會擋到滑鼠)。pill 是縮小後的。"""
        k = clamp(strength, 0, 1)
        if k < 0.03:
            return
        w, h = pill.size
        key = (w, h, id(mask))
        if getattr(self, "_rim_key", None) != key:
            b = self.px(5)
            m = Image.new("L", (w + 2 * b, h + 2 * b), 0)  # 外面留一圈，貼著邊的地方才算得到「外面」
            m.paste(mask.resize((w, h), Image.BILINEAR), (b, b))
            soft = ImageChops.invert(m.filter(ImageFilter.GaussianBlur(1.1 * self.u))).crop((b, b, b + w, b + h))
            fall = Image.linear_gradient("L").resize((w, h)).point(lambda v: 70 + v * 150 // 255)
            self._rim_key, self._rim_mask, self._rim_src = key, ImageChops.multiply(ImageChops.multiply(soft, fall), m.crop((b, b, b + w, b + h))), mask
        light = Image.new("RGB", (w, h), color)
        pill.paste(light, (0, 0), self._rim_mask.point([int(min(255, v * 1.5) * k) for v in range(256)]))

    @staticmethod
    def blend(dst, layer, alpha, at=(0, 0)):
        if alpha < 0.999:
            layer.putalpha(layer.getchannel("A").point(lambda v: int(v * alpha)))
        paste_clipped(dst, layer, at[0], at[1])

    def bubble_kind(self):
        """第二顆泡泡要顯示什麼：計時中 > 有裝置在充電。展開時收回膠囊裡。"""
        if self.timer_end:
            return "timer"
        if self.opt("battery") and any(dv.get("charging") for dv in self.devices):
            return "charge"
        return None

    def step_bubble(self, dt):
        kind = self.bubble_kind()
        want = kind is not None and not self.expanded and self.exk < 0.05 and self.thin_k < 0.05 \
            and not (self.activity and self.activity["kind"] in ("timer", "song", "volume"))
        if kind:
            self.bub_kind = kind
        self.bub_k, self.bub_v = self.spring(self.bub_k, self.bub_v, 1.0 if want else 0.0, dt)
        if not want and self.bub_k < 0.01 and abs(self.bub_v) < 0.05:
            self.bub_k, self.bub_v = 0.0, 0.0
            if not kind:
                self.bub_kind = None
        return abs(self.bub_v) > 0.02 or 0.01 < self.bub_k < 0.99

    def draw_bubble(self, img, cx, cy, size, alpha, now):
        """泡泡裡的東西：計時 = 橘色圈 + 剩下的時間；充電 = 綠色電量圈 + 裝置圖示。"""
        if alpha <= 0.02 or size < 4:
            return
        k = SS
        layer = Image.new("RGBA", (int(size * k), int(size * k)), (0, 0, 0, 0))
        dr = ImageDraw.Draw(layer)
        c = size * k / 2
        r = c - self.d(4)
        if self.bub_kind == "timer" and self.timer_end:
            left = self.timer_left(now)
            frac = left / max(1, self.timer_total)
            dr.ellipse((c - r, c - r, c + r, c + r), outline=ORANGE + (60,), width=self.d(2.6))
            if frac > 0:
                dr.arc((c - r, c - r, c + r, c + r), start=-90, end=-90 + 360 * frac, fill=ORANGE + (255,), width=self.d(2.6))
            txt = f"{int(left // 60)}:{int(left % 60):02d}" if left < 600 else f"{int(left // 60)}m"
            f, txt = fit(txt, self.d(9), r * 1.6, 700)
            dr.text((c, c), txt, font=f, fill=ORANGE + (255,), anchor="mm")
        elif self.bub_kind == "charge":
            dv = next((dv for dv in self.devices if dv.get("charging")), None)
            if dv:
                self.ring(dr, c, c, r, dv["level"], GREEN, self.d(2.6), dv["kind"], 10, charging=True, now=now)
        layer = layer.resize((int(size), int(size)), Image.LANCZOS)
        if alpha < 0.999:
            layer.putalpha(layer.getchannel("A").point(lambda v: int(v * alpha)))
        img.alpha_composite(layer, (int(cx - size / 2), int(cy - size / 2)))

    def render(self, t, pos, now):
        """回傳只包含膠囊 (加兩側小弧) 的圖；寬度一定是偶數+兩側，置中才不會左右晃。"""
        w, h = max(4, int(round(self.cw))), max(4, int(round(self.ch)))
        w += (self.W - w) % 2
        # 展開後彈簧在晃：照停下來的大小畫 (快取都用得到)，最後整顆拉成現在的大小，內容和殼一起晃
        fw, fh = w, h
        if self.expanded and self.exk >= 0.999:
            ew, eh = self.px(EXP_W), self.px(self.exp_height())
            ew += (self.W - ew) % 2
            if (w, h) != (ew, eh) and abs(w - ew) < ew * 0.3 and abs(h - eh) < eh * 0.3:
                w, h = ew, eh
        shape = self.shape()
        fill, border = self.fillc, self.border
        if shape == "island":
            if getattr(self, "ear_key", None) != (self.px(EAR), fill, border):
                self.make_ears(fill, border)
            e = self.e
        else:
            e = 0  # 浮動膠囊、細條沒有兩側的小弧
        top = self.px(FLOAT_GAP) if shape == "float" else 0
        sp = self.px(12) if shape == "float" else 0  # 陰影的空間
        # 有第二顆泡泡時，左右各多留一顆泡泡的空間 (膠囊才會維持在正中間)
        bs, gap = self.px(PILL_H), self.px(8)
        ext = (bs + gap) if self.bub_kind else 0
        img = Image.new("RGBA", (fw + 2 * e + 2 * ext + 2 * sp, top + fh + sp), (0, 0, 0, 0))
        W2, H2 = w * SS, h * SS
        r = int(min(H2 / 2, self.d(18) + (self.d(30) - self.d(18)) * self.exk))
        pill = self.shell(W2, H2, r, shape == "float", fill, 1 - self.thin_k)
        key, text, note, prog = self.lyric(t, pos)
        self.sung = prog
        self.hit = {}
        self.exp_offset = 0
        thin = self.thin_k
        self.fly = bool(t) and 0 < self.exk < 1 and not self.activity and thin < 0.01 and self.page == "main" and self.card == "main" and not self.slide
        self.draw_collapsed(pill, t, text, now, clamp(1 - self.exk * 2.4, 0, 1) * (1 - thin))
        self.draw_expanded(pill, t, pos, text, note, prog, now, clamp((self.exk - 0.4) / 0.6, 0, 1))
        if self.fly:
            self.fly_cover(pill, t)
        if thin > 0.01:
            self.draw_bar(pill, t, pos, thin)
        if border and thin < 0.99:
            box = (0, 0 if shape == "float" else -r, W2 - 1, H2 - 1)
            bd = ImageDraw.Draw(pill)
            if self.config.get("theme") == "neon" and (self.config.get("notch_style") or {}).get("color") == "theme":
                bd.rounded_rectangle(box, radius=r, outline=border[:3] + (int(38 * (1 - thin)),), width=self.d(3))  # 霓虹的光暈
            line = Image.new("RGBA", (W2, H2), border[:3] + (0,))
            line.putalpha(self.edge_mask(W2, H2, r, shape == "float", max(2, self.d(1.4))).point(lambda v: v * int(border[3] * (1 - thin)) // 255))
            pill.alpha_composite(line)
        if 0.02 < self.exk < 0.98:
            self.liquid_sweep(pill, self.exk if self.expanded else 1 - self.exk)
        mask = self.pill_mask(W2, H2, r, round_top=shape == "float")
        pill.putalpha(mask)
        # 畫布剛好是 2 倍：直接 2×2 平均縮小 (比 LANCZOS 快 3-4 倍，是每一格最花時間的一步)
        pill = pill.reduce(SS) if pill.size == (w * SS, h * SS) else pill.resize((w, h), Image.LANCZOS)
        if t and t["playing"] and self.opt("spectrum") and thin < 0.5:
            a = pill.getchannel("A")
            self.rim(pill, mask, self.accent(t), self.glow * 0.9)
            pill.putalpha(a)
        if (fw, fh) != (w, h):  # 彈簧晃動中：整顆拉成現在的大小，按鈕位置也跟著
            pill = pill.resize((fw, fh), Image.BILINEAR)
            self.hit = scale_hits(self.hit, fw / w, fh / h)
            mask = mask.resize((fw * SS, fh * SS), Image.NEAREST)
            w, h = fw, fh
        x0 = ext + e + sp
        if sp:  # 浮動膠囊下面淡淡的影子
            skey = (img.size, w, h, r, x0)
            if getattr(self, "_shadow_key", None) != skey:
                sh = Image.new("L", img.size, 0)
                sh.paste(mask.resize((w, h), Image.BILINEAR), (x0, top + self.px(3)))
                sh = sh.filter(ImageFilter.GaussianBlur(self.px(5))).point(lambda v: v * 45 // 100)
                shadow = Image.new("RGBA", img.size, (0, 0, 0, 255))
                shadow.putalpha(sh)
                self._shadow_key, self._shadow = skey, shadow
            img = self._shadow.copy()  # img 到這裡還是空的：直接從影子開始
        self.bub_rect = None
        if self.bub_kind and self.bub_k > 0.005:
            # 泡泡從膠囊右邊「啵」地分出來：還很近的時候用模糊 + 門檻讓兩個形狀黏在一起，像液體
            kk = self.bub_k
            size = bs * clamp(0.35 + 0.65 * kk, 0, 1.08)
            cx = x0 + w - bs / 2 + (bs / 2 + gap + bs / 2) * kk
            cy = top + min(h, self.px(PILL_H)) / 2
            G = 3  # 泡泡在 3 倍解析度畫，縮小後邊緣才圓滑
            goo = Image.new("L", (img.width * G, img.height * G), 0)
            gd = ImageDraw.Draw(goo)
            gd.rounded_rectangle(((x0 + w - bs * 1.2) * G, top * G, (x0 + w - 1) * G, (top + self.px(PILL_H) - 1) * G), radius=bs / 2 * G, fill=255)
            gd.ellipse(((cx - size / 2) * G, (cy - size / 2) * G, (cx + size / 2) * G, (cy + size / 2) * G), fill=255)
            if kk < 0.98:
                goo = goo.filter(ImageFilter.GaussianBlur(self.px(3.2) * G)).point(lambda v: 0 if v < 96 else 255 if v > 150 else (v - 96) * 255 // 54)
            goo = goo.resize(img.size, Image.LANCZOS)
            black = Image.new("RGBA", img.size, fill + (255,))
            black.putalpha(goo)
            img.alpha_composite(black)
            if kk > 0.9:  # 分開之後，泡泡外圈一道細細的玻璃高光
                hl = Image.new("RGBA", (int(size * G) + 4, int(size * G) + 4), (0, 0, 0, 0))
                ImageDraw.Draw(hl).ellipse((1, 1, hl.width - 2, hl.height - 2), outline=(255, 255, 255, int(34 * clamp((kk - 0.9) * 10, 0, 1))),
                                           width=max(2, int(self.px(1) * G * 0.8)))
                hl = hl.resize((max(1, hl.width // G), max(1, hl.height // G)), Image.LANCZOS)
                paste_clipped(img, hl, int(round(cx - hl.width / 2)), int(round(cy - hl.height / 2)))
            self.draw_bubble(img, cx, cy, size, clamp((kk - 0.35) / 0.5, 0, 1), now)
            if kk > 0.6:
                self.bub_rect = (cx - size / 2, cy - size / 2, cx + size / 2, cy + size / 2)
        img.alpha_composite(pill, (x0, top))
        if e:
            img.alpha_composite(self.ear_l, (ext, 0))
            img.alpha_composite(self.ear_r, (x0 + w, 0))
        self.pill_left = x0  # 膠囊在視窗裡的 x, y (點擊座標換算用)
        self.pill_top = top
        self.pill_w = w
        return img

    _shell_cache, _edge_cache = {}, {}

    def edge_mask(self, w, h, r, round_top, width):
        """沿著外形往內 width 像素的一圈細線。"""
        key = (w, h, r, round_top, width)
        m = self._edge_cache.get(key)
        if m is None:
            a, n = corner(w, h, r)
            inner = Image.new("L", (w, h), 0)
            ImageDraw.Draw(inner).polygon(smooth_box(width, width if round_top else -a * 2, w - 1 - width, h - 1 - width, a - width, n), fill=255)
            m = ImageChops.subtract(self.pill_mask(w, h, r, round_top), inner)
            if len(self._edge_cache) > 40:
                self._edge_cache.clear()
            self._edge_cache[key] = m
        return m

    def shell(self, w, h, r, round_top, fill, k=1.0, base=None):
        """膠囊的殼：底色 (或專輯色的底) + 黑玻璃的光 (上方微亮、邊緣一圈細高光，上緣亮下緣淡)。內容畫在它上面。"""
        key = (w, h, r, round_top, fill)
        im = self._shell_cache.get(key) if k >= 0.99 and base is None else None
        if im is None:
            im = base.copy() if base is not None else Image.new("RGBA", (w, h), fill + (255,))
            down = Image.linear_gradient("L").resize((1, 256))
            g = down.point([int(max(0, 1 - v / 130) ** 1.6 * (13 if base is None else 16)) for v in range(256)]).resize((1, h)).resize((w, h), Image.NEAREST)
            line = down.point([int(66 - v * 44 / 255) for v in range(256)]).resize((1, h)).resize((w, h), Image.NEAREST)
            g = Image.composite(line, g, self.edge_mask(w, h, r, round_top, max(2, self.d(1))))
            if k < 0.99:
                g = g.point([int(v * k) for v in range(256)])
            im.paste((255, 255, 255, 255), (0, 0, w, h), g)
            if base is not None:
                return im  # 專輯色的底由 backdrop 自己存
            if k >= 0.99:
                if len(self._shell_cache) > 24:
                    self._shell_cache.clear()
                self._shell_cache[key] = im
        return im.copy()

    _tick_path = None

    def click_sound(self):
        """很輕的「咔」(只在設定打開時)。第一次用到時產生一個很短的 wav。"""
        if not self.config.get("ui_sound"):
            return
        try:
            import os, struct, tempfile, wave, winsound
            if Notch._tick_path is None or not os.path.exists(Notch._tick_path):
                rate, n = 44100, int(44100 * 0.07)
                frames = bytearray()
                for i in range(n):
                    t = i / rate
                    f = 1300 - 4000 * t  # 往下滑的音高
                    env = min(1.0, t / 0.004) * math.exp(-t / 0.018)
                    frames += struct.pack("<h", int(32767 * 0.16 * env * math.sin(2 * math.pi * f * t)))
                path = os.path.join(tempfile.gettempdir(), "hummi_tick.wav")
                with wave.open(path, "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(rate)
                    w.writeframes(bytes(frames))
                Notch._tick_path = path
            winsound.PlaySound(Notch._tick_path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except Exception as e:
            print("[notch] sound", repr(e), flush=True)

    def liquid_sweep(self, pill, k):
        """展開 / 收起的動畫中：一道斜斜的光帶從左掃到右，像光線穿過玻璃。k = 0~1 動畫進度。"""
        W2, H2 = pill.size
        band = max(8, int(W2 * 0.22))
        x = int(-band + (W2 + band * 2) * k)
        strength = math.sin(math.pi * k)  # 中間最亮，頭尾淡出
        row = Image.linear_gradient("L").rotate(90, expand=True).resize((band, 1))  # 0→255
        prof = row.point(lambda v: int(255 * math.sin(math.pi * v / 255) ** 2 * 0.16 * strength))  # 中間亮兩邊淡
        alpha = Image.new("L", (W2 + band * 2, H2), 0)
        alpha.paste(prof.resize((band, H2)), (x + band, 0))
        alpha = alpha.transform(alpha.size, Image.AFFINE, (1, 0.35, -H2 * 0.175, 0, 1, 0), Image.BILINEAR).crop((band, 0, band + W2, H2))  # 斜一點
        layer = Image.new("RGBA", (W2, H2), (255, 255, 255, 0))
        layer.putalpha(alpha)
        pill.alpha_composite(layer)

    def draw_bar(self, pill, t, pos, alpha):
        """極簡細條：一條播放進度，顏色是專輯的顏色。"""
        w, h = pill.size
        layer = Image.new("RGBA", pill.size, (0, 0, 0, 0))
        dr = ImageDraw.Draw(layer)
        if t and t.get("duration"):
            frac = clamp(pos / max(1, t["duration"]), 0, 1)
            a = 255 if t["playing"] else 140
            dr.rectangle((0, 0, int(w * frac), h), fill=self.accent(t) + (a,))
        self.blend(pill, layer, alpha)

    # ───── 互動 ─────
    def handle_click(self, x, y):
        b = self.bub_rect
        if b and b[0] <= x <= b[2] and b[1] <= y <= b[3]:
            self.expanded = True
            self.activity = None
            self.hover_since = time.perf_counter()
            self.leave_since = None  # 不然「滑鼠離開多久」還在算之前的，展開馬上又收起來
            self.page = "timer" if self.bub_kind == "timer" else "devices"
            if self.page == "devices" and self.runtime.get("devices") is not None:
                self.runtime["devices"].refresh()
            self.static_sig = None
            return
        if self.activity and self.activity["kind"] == "alert" and self.exk < 0.3:
            self.activity = None  # 點天氣特報：展開到天氣頁看詳細
            self.expanded = True
            self.hover_since = time.perf_counter()
            self.leave_since = None
            if "weather" in self.cards():
                self.card = "weather"
                self._was_expanded = True  # 不要被「剛展開就回到播放頁」蓋掉
            self.static_sig = None
            return
        if self.activity and self.activity["kind"] in ("timer", "net_off", "net_on") and self.exk < 0.3:
            self.activity = None  # 點「知道了」
            self.static_sig = None
            return
        if self.activity and self.activity["kind"] in ("update", "updated") and self.exk < 0.3:
            self.activity = None  # 點「有新版本 / 已更新」：打開主視窗的更新畫面
            if self.runtime.get("open_update"):
                self.runtime["open_update"]()
            return
        if not self.expanded or self.exk < 0.7:
            self.expanded = True
            self.activity = None
            self.hover_since = time.perf_counter()
            return
        px = (x - self.pill_left) * SS - self.exp_offset
        py = (y - self.pill_top) * SS
        cmd = self.runtime.get("media_cmd")
        for name, box in self.hit.items():
            if box[0] <= px <= box[2] and box[1] <= py <= box[3]:
                if name == "seek" and cmd:
                    frac = clamp((px - box[0]) / max(1, box[2] - box[0]), 0, 1)
                    cmd("seek", frac * box[4])
                    self.anchor_pos, self.anchor_at = frac * box[4], time.perf_counter()
                elif name in ("prev", "next", "toggle") and cmd:
                    cmd(name)
                elif name in ("main", "main_btn") and self.runtime.get("open_main"):
                    self.runtime["open_main"]()
                elif name == "settings":
                    self.page = "settings"
                    self.opt_cache_at = 0.0
                elif name == "timer":
                    self.page = "timer"
                elif name.startswith("t:"):
                    self.start_timer(int(name[2:]))
                    self.page = "main"
                elif name == "t_plus" and self.timer_end:
                    self.timer_end += 60
                    self.timer_total += 60
                elif name == "t_cancel":
                    self.timer_end = None
                elif name in ("t_minus", "t_more"):
                    self.set_custom(self.timer_custom + (-1 if name == "t_minus" else 1))
                elif name == "t_go":
                    self.start_timer(self.timer_custom)
                    self.page = "main"
                elif name == "back":
                    self.page = "main"
                elif name == "more" and self.runtime.get("open_settings"):
                    self.runtime["open_settings"]()
                elif name == "devices":
                    self.page = "devices"
                    if self.runtime.get("devices") is not None:
                        self.runtime["devices"].refresh()
                elif name == "devices_main" and self.runtime.get("open_devices"):
                    self.runtime["open_devices"]()
                elif name.startswith("card:"):
                    self.set_card(name[5:])
                elif name in ("flip_prev", "flip_next"):
                    self.flip(-1 if name == "flip_prev" else 1)
                elif name.startswith(("cal_", "day:")):
                    import notch_cards
                    notch_cards.calendar_click(self, name)
                elif name == "weather_setup" and self.runtime.get("open_settings"):
                    self.runtime["open_settings"]("notch")
                elif name.startswith("opt:") and self.runtime.get("set_option"):
                    k = name[4:]
                    new = not self.options().get(k)
                    self.opt_cache[k] = new  # 先畫出來，不用等
                    self.runtime["set_option"](k, new)
                    self.opt_cache_at = time.perf_counter()
                self.static_sig = None  # 重畫
                return

    def set_custom(self, minutes):
        self.timer_custom = int(clamp(minutes, 1, 180))
        self.config.setdefault("timer", {})["custom"] = self.timer_custom
        self.static_sig = None
        save = self.runtime.get("save_config")
        if save:
            save()

    def handle_wheel(self, t, now):
        """滾輪：只調播放器自己的音量 (計時器頁是調自訂分鐘)。
        觸控板兩指左右滑：收起來時切歌；展開時 (有好幾頁) 翻頁，跟按住拖曳一樣。"""
        if self.expanded and self.page == "main" and self.hwheel and len(self.cards()) > 1:
            self.flip_acc += self.hwheel  # 往右滑 = 下一頁
            self.hwheel = 0
            if abs(self.flip_acc) >= 100 and now > self.flip_cool:
                self.flip(1 if self.flip_acc > 0 else -1)
                self.flip_acc = 0
                self.flip_cool = now + 0.28
            elif now > self.flip_cool + 0.6:
                self.flip_acc = max(-99, min(99, self.flip_acc))
            return
        if self.wheel and self.expanded and self.page == "timer" and not self.timer_end:
            steps, self.wheel = self.wheel / 120, 0
            self.set_custom(self.timer_custom + (1 if steps > 0 else -1) * max(1, round(abs(steps))))
            return
        if self.wheel:
            steps, self.wheel = self.wheel / 120, 0
            if t and self.opt("gestures"):
                try:
                    fn = self.runtime.get("music_volume")  # 背景引擎套用，畫面馬上更新 (滾很快也跟得上)
                    if fn and fn(steps * 0.04) is not None:
                        self.expanded = False
                except Exception as e:
                    print("[notch-volume]", repr(e), flush=True)
        if self.hwheel and now - self.hwheel_at > 0.25:
            self.hwheel = 0  # 滑完了，重來
        if abs(self.hwheel) >= 240 and now > self.swipe_cool and self.opt("gestures"):
            cmd = self.runtime.get("media_cmd")
            if cmd and t:
                cmd("next" if self.hwheel > 0 else "prev")
            self.hwheel = 0
            self.swipe_cool = now + 0.9

    def step_drag(self, now, dt):
        """按住拖曳翻頁：頁面跟著滑鼠走，放開時拖超過四分之一 (或甩得夠快) 就翻過去，不然彈回來。"""
        W = self.d(EXP_W)
        if self.press is not None:
            held = bool(user32.GetAsyncKeyState(0x01) & 0x8000)
            px, _ = self.cursor()
            dx = (px - self.press[0]) * SS
            can = self.expanded and self.page == "main" and len(self.cards()) > 1 and self.exk > 0.7
            if held and can:
                if not self.dragging and abs(dx) > self.d(9):
                    self.dragging = True
                    self.drag_hist = []
                if self.dragging:
                    self.drag_hist = [p for p in self.drag_hist if now - p[0] < 0.12] + [(now, dx)]
                    self.leave_since = None  # 拖到膠囊外面也不要收起來
                    nb = self.neighbor(-1 if dx > 0 else 1)
                    self.drag_x = dx if nb else dx * 0.25  # 沒有下一頁：只能拉一點點 (橡皮筋)
                    self.slide, self.slide_card = self.drag_x, nb
                    self.static_sig = None
            elif not held:
                if self.dragging:
                    hist = getattr(self, "drag_hist", []) or [(now, dx)]
                    t0, x0 = hist[0]
                    t1, x1 = hist[-1]
                    speed = (x1 - x0) / max(0.03, t1 - t0)  # 最後 0.1 秒的速度 (畫布像素 / 秒)
                    step = -1 if self.drag_x > 0 else 1
                    nb = self.neighbor(step)
                    if nb and (abs(self.drag_x) > W * 0.25 or (abs(speed) > W * 1.2 and abs(self.drag_x) > self.d(24))):
                        # 翻過去：新的那頁從現在的位置接著滑到定位
                        self.card = nb
                        self.slide = self.drag_x + (W if step > 0 else -W)
                        self.slide_card = self.neighbor(-step)
                    self.eat_click = True
                self.press, self.dragging, self.drag_x = None, False, 0.0
            if not can and not held:
                self.press = None
        if self.press is None and self.slide:
            self.slide += (0 - self.slide) * min(1.0, dt * 16)  # 放開後滑回定位
            if abs(self.slide) < 1:
                self.slide, self.slide_card = 0.0, None
            self.static_sig = None
        bl = getattr(self, "bloom", None)
        if bl and time.perf_counter() - bl[1] > BLOOM_T:
            self.bloom = bl = None
            self.static_sig = None
        if bl:
            self.static_sig = None
        return self.step_dots(dt) or bool(self.slide) or self.dragging or bool(bl)

    def step_dots(self, dt):
        """翻頁小圓點像尺蠖：前端先伸到新的那格，前端快到了後端才收過去 (約 0.35 秒)。跳越遠伸越長。"""
        cs = self.cards()
        want = float(cs.index(self.card)) if self.card in cs else 0.0
        h, t = self.dot_w.get("h", want), self.dot_w.get("t", want)
        if not animations_on() or len(cs) < 2:
            h = t = want
        else:
            h += (want - h) * min(1.0, dt * 16)
            if abs(want - h) < 0.25 * abs(want - t) or abs(want - h) < 0.05:
                t += (want - t) * min(1.0, dt * 18)
        if abs(want - h) < 0.01:
            h = want
        if abs(want - t) < 0.01:
            t = want
        self.dot_w = {"h": h, "t": t}
        moving = h != want or t != want
        if moving:
            self.static_sig = None
        return moving

    def _arrow_sig(self):
        if not self.expanded or not self.hover_local:
            return 0
        hx, W = self.hover_local[0], self.d(EXP_W)
        side = -1 if hx < self.d(52) else (1 if hx > W - self.d(52) else 0)
        on = hx < self.d(30) or hx > W - self.d(30)  # 滑到光帶上：光變亮、箭頭往外推
        return side * (2 if on else 1), self.hover_button()

    def _card_sig(self, now):
        if not self.expanded or self.card == "main":
            return 0
        import notch_cards
        return notch_cards.sig(self, self.card, now)

    @staticmethod
    def cursor():
        pt = wt.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        return pt.x, pt.y

    def update_hover(self, now):
        if self.cw is None:
            return
        px, py = self.cursor()
        w, h = self.cw, self.ch
        if self.expanded:
            w, h = max(w, self.px(EXP_W)), max(h, self.px(self.exp_height()))
        m = self.px(10) if self.expanded else 0
        mv = m
        shape = self.shape()
        if shape == "bar" and not self.expanded:
            m, mv = self.px(10), self.px(14)
        top = self.px(FLOAT_GAP) if shape == "float" else 0
        left = self.x + (self.W - w) / 2
        inside = (left - m <= px <= left + w + m) and (self.y <= py <= self.y + top + h + mv)
        # 膠囊變寬 (顯示歌詞) 時，只有左邊的封面圓圈是膠囊的「把手」(停在上面才展開)；
        # 其他地方讓開：變透明、點擊穿過去，點得到下面的瀏覽器分頁 ×、視窗按鈕
        wide = w > self.px(165)
        core = left - m <= px <= left + top + h + self.px(6)
        mode = (self.config.get("notch_style") or {}).get("hover", "smart")
        # 讓開的範圍包含膠囊外圍的陰影 (視窗比畫出來的膠囊大一圈，陰影那圈也會擋到點擊)
        near = False
        if self.hwnd:
            wr = wt.RECT()
            if user32.GetWindowRect(self.hwnd, ctypes.byref(wr)):
                near = wr.left <= px < wr.right and wr.top <= py < wr.bottom
        self.set_ghost(near and wide and not core and not self.expanded and mode != "click", now)
        if self.expanded:
            hx = (px - left) * SS - self.exp_offset
            self.hover_local = (hx, (py - self.y - top) * SS) if inside else None
        if inside:
            self.leave_since = None
            if self.hover_since is None:
                self.hover_since, self.hov_pts = now, []
            self.hov_pts = [q for q in self.hov_pts if now - q[0] <= 0.2] + [(now, px, py)]
            if not self.expanded and not (self.activity and self.activity["kind"] in ("volume", "update", "updated")) \
                    and (core or not wide) and self.hover_intent(now, px, py):
                self.expanded = True
                self.activity = None
        else:
            self.hover_since = None
            if self.leave_since is None:
                self.leave_since = now
            elif self.dragging:
                self.leave_since = None
            elif self.expanded and now - self.leave_since > (0.8 if self.page != "main" or self.card != "main" else 0.35):
                self.expanded = False
                self.page = "main"
                self.cal_month = self.cal_sel = None

    def set_ghost(self, on, now):
        """兩側讓開：淡成半透明、滑鼠點擊直接穿過膠囊。"""
        self.ghost = on
        tgt = 70.0 if on else 255.0
        if abs(self.ghost_a - tgt) > 0.5:
            self.ghost_a += (tgt - self.ghost_a) * 0.35
            if abs(self.ghost_a - tgt) < 3:
                self.ghost_a = tgt
            self.static_sig = None  # 透明度在變：要重畫
        if on != self.ghost_ct and self.hwnd:
            ex = user32.GetWindowLongW(self.hwnd, -20)
            user32.SetWindowLongW(self.hwnd, -20, (ex | 0x20) if on else (ex & ~0x20))  # WS_EX_TRANSPARENT
            self.ghost_ct = on

    def hover_intent(self, now, px, py):
        """滑鼠是真的要看膠囊，還是只是路過 (要去點瀏覽器分頁、拖視窗)？
        smart：停在膠囊上 (0.2 秒內幾乎沒動) 才展開，按著滑鼠鍵 (拖分頁、選字) 時不展開
        fast：移上去就展開；click：只有點一下才展開"""
        mode = (self.config.get("notch_style") or {}).get("hover", "smart")
        dwell = now - self.hover_since
        if mode == "click":
            return False
        if mode == "fast":
            return dwell > 0.12
        if user32.GetAsyncKeyState(0x01) & 0x8000 or user32.GetAsyncKeyState(0x02) & 0x8000:
            self.hover_since, self.hov_pts = now, [(now, px, py)]  # 放開後要重新停一下
            return False
        if dwell < 0.22:
            return False
        moved = max(math.hypot(px - x, py - y) for _, x, y in self.hov_pts)
        return moved < self.px(14)

    def check_fullscreen(self, now):
        """膠囊那個螢幕上有全螢幕遊戲 / 影片：膠囊先藏起來。順便跟著設定換螢幕。"""
        if now - self.last_fs_check < 0.5:
            return
        self.last_fs_check = now
        import screens
        if self.picker is None:
            self.picker = screens.Picker([self.hwnd])
        mon = self.picker.pick(self.config.get("notch_monitor", "primary"))
        if mon["rect"] != self.mon_rect:
            self.mon_rect = mon["rect"]
            l, t, r, b = mon["rect"]
            self.x, self.y = l + (r - l - self.W) // 2, t
            w = self.dib_size[0] or self.W  # 畫面沒變時不會重畫：直接把視窗搬過去
            user32.SetWindowPos(self.hwnd, None, self.x + (self.W - w) // 2, self.y, 0, 0, 0x1 | 0x4 | 0x10)
            self.static_sig = None
        self.fullscreen = screens.fullscreen_app(self.mon_rect, own=[self.hwnd])

    # ───── 主迴圈 ─────
    def run(self):
        self.create()
        ctypes.windll.ole32.CoInitializeEx(None, 0)  # 調音量要用 COM
        msg = wt.MSG()
        while True:
            t0 = time.perf_counter()
            while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            delay = 0.25
            try:
                self.check_display(t0)
                self.check_fullscreen(t0)
                self.collect_events(t0)
                game = self.config.get("game") or {}
                fs = self.fullscreen and game.get("enabled", True) and game.get("notch", "alerts") != "show"  # 選「照常顯示」= 遊戲中也一直在
                urgent = bool(self.activity and self.activity["kind"] in URGENT)
                if fs and urgent and game.get("notch", "alerts") == "alerts":
                    import screens
                    show_alert = not screens.exclusive_fullscreen()  # 獨佔全螢幕疊不上去
                else:
                    show_alert = False
                want = bool(self.config.get("notch")) and (not fs or show_alert)
                if not want:
                    self.expanded, self.exk, self.cw = False, 0.0, None
                    self.click = None
                    if not (fs and urgent):  # 重要提醒先留著，等可以顯示再說
                        self.activity = None
                    self.wheel = self.hwheel = 0
                    svc = self.runtime.get("devices")
                    if svc is not None:  # 快沒電的等遊戲關掉再說，其他的就算了
                        self.pending_low += [e for e in svc.take_events() if e[0] == "low"]
                    self.show(False)
                else:
                    delay = self.frame(t0)
                    self.show(True)
                    if t0 - self.last_topmost > 1.5:
                        user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
                        self.last_topmost = t0
            except Exception as e:
                print("[notch]", repr(e), flush=True)
            time.sleep(max(0.002, delay - (time.perf_counter() - t0)))

    @staticmethod
    def spring(x, v, target, dt, w0=None, zeta=None):
        """有一點點回彈的彈簧 (像手機的動態島)。給 w0 / zeta 就用那組 (例如展開時的 Wobbly)。"""
        k, c = (380.0, 30.0) if w0 is None else (w0 * w0, 2 * zeta * w0)
        steps = max(1, int(dt / (1 / 240)))
        h = dt / steps
        for _ in range(steps):
            v += (k * (target - x) - c * v) * h
            x += v * h
        return x, v

    def frame(self, now):
        """畫一幀，回傳下一幀要等多久。"""
        dt = clamp(now - self.last_frame, 0.0, 0.05)
        self.last_frame = now
        t, pos = self.position()
        if t and t.get("duration"):
            pos = clamp(pos, 0, t["duration"])
        self.pos_now = pos
        self.update_hover(now)
        dragging = self.step_drag(now, dt)
        if self.click:
            x, y = self.click
            self.click = None
            if self.eat_click:
                self.eat_click = False
            else:
                self.handle_click(x, y)
        if self.rclick:
            self.rclick = False
            if self.runtime.get("open_main"):
                self.runtime["open_main"]()
        self.handle_wheel(t, now)
        # 換歌 → 彈出封面和歌名
        tid = t["track_id"] if t else None
        if tid and tid != self.last_track_seen:
            short = (t.get("source") == "瀏覽器" and 0 < (t.get("duration") or 0) < 60) or "#short" in (t.get("title") or "").lower()
            self.cat_blink_at = now
            if self.last_track_seen is not None and self.opt("peek") and not self.expanded and not short:
                self.push("song", 3.0, track=dict(t))
            self.last_track_seen = tid
        lyr = self.state.get("lyrics") or {}
        if self.activity and self.activity["kind"] == "song" and lyr.get("kind") == "short" \
                and lyr.get("track_id") == self.activity["track"]["track_id"]:
            self.activity = None  # 後來才知道是短影片：收回去
        if self.activity and self.activity["kind"] == "song" and t and self.activity["track"]["track_id"] == tid:
            self.activity["track"] = dict(t)  # 封面晚一點才到：跟著更新
        self.sync_devices()
        ev = self.runtime.pop("notch_event", None)  # 有新版本 / 剛更新完
        if ev:
            self.push(ev[0], 7.0, version=ev[1])
        note = self.runtime.pop("notch_note", None)  # 一般提醒 (例如第一次按 × 關主視窗)
        if note:
            self.push("note", 6.0, text=note)
        alert = self.runtime.pop("notch_alert", None)  # 中央氣象署的天氣特報
        if alert:
            self.push("alert", 10.0, text=alert)
        if self.activity and now > self.activity["until"]:
            self.act_prev, self.activity = self.activity, None
            self.switch_at = now  # 歌詞淡入回來
        key, text, note, prog = self.lyric(t, pos)
        import overlay
        cap = overlay.capture_hidden(self.config, "notch")
        if cap != getattr(self, "cap_hidden", None) and overlay.set_capture_hidden(self.hwnd, cap):
            self.cap_hidden = cap  # 開台時膠囊不被 OBS 的螢幕擷取錄進去 (膠囊藏著時等它出來再套)
        if not self.expanded and self.config.get("overlay", {}).get("auto_hide", True):
            if overlay.lyrics_window_open(self.mon_rect):  # 主視窗或舞台看得到 (同一個螢幕、沒被蓋住)：膠囊只留封面和音量條
                key, text = ("covered",), ""
        if key != self.line_key:
            self.prev_text, self.line_text, self.line_key, self.switch_at = self.line_text, text, key, now
        clk = self.clock_mode(t, text)
        if clk != self.clk_mode:  # 歌詞 ↔ 時鐘：淡入切換
            self.clk_mode, self.switch_at = clk, now
            self.prev_text = ""
        shape = self.shape()
        if self.expanded:
            tw, th = self.px(EXP_W), self.px(self.exp_height())
        elif shape == "bar" and not self.activity:
            tw, th = self.px(BAR_W), self.px(BAR_H)
        else:
            tw, th = self.collapsed_size(t, text)
        if self.cw is None:
            self.cw, self.ch = float(tw), float(th)
        # 展開 / 收起的那一下用 Wobbly 彈簧 (ζ≈0.3，衝過頭約 37%、晃一秒左右)；收起稍微硬一點
        if self.expanded != getattr(self, "_wob_dir", self.expanded):
            self.wob_until = now + 1.6
        self._wob_dir = self.expanded
        wob = (13.0, 0.3) if self.expanded else (16.0, 0.45)
        if not animations_on() or now > getattr(self, "wob_until", 0):
            wob = (None, None)
        self.cw, self.vw = self.spring(self.cw, self.vw, tw, dt, *wob)
        self.ch, self.vh = self.spring(self.ch, self.vh, th, dt, *wob)
        self.ch = max(self.ch, self.px(BAR_H if shape == "bar" else PILL_H) * 0.9)
        if shape == "bar":
            self.thin_k = clamp((self.px(PILL_H) - self.ch) / max(1, self.px(PILL_H) - self.px(BAR_H)), 0, 1)
        else:
            self.thin_k = 0.0
        recolor = self.step_fill(t, dt)
        if self.expanded and not getattr(self, "_was_expanded", False):
            self.click_sound()
            cs = self.cards()
            self.card = "main" if t or len(cs) < 2 else ("calendar" if "calendar" in cs else cs[1])
        self._was_expanded = self.expanded
        self.exk = clamp(self.exk + (dt / 0.24) * (1 if self.expanded else -1), 0, 1)
        bubbling = self.step_bubble(dt)
        playing = bool(t and t["playing"])
        self.step_bars(now, playing)
        act = self.activity
        moving = abs(tw - self.cw) > 0.4 or abs(th - self.ch) > 0.4 or abs(self.vw) > 2 or abs(self.vh) > 2 \
            or 0 < self.exk < 1 or now - self.switch_at < 0.35 \
            or max(abs(b - g) for b, g in zip(self.bars, self.bar_tgt)) > 0.01 \
            or (act is not None and (now - act["start"] < 0.4 or act["kind"] in ("low", "charge", "full") or (act.get("dev") or {}).get("charging"))) \
            or (self.expanded and any(dv.get("charging") or dv["level"] <= 15 for dv in self.devices))
        moving = moving or recolor or dragging
        if self.expanded and self.page == "main" and self.card == "main" and self.vinyl_on(t) and self.vinyl_moving(playing):
            moving = True  # 唱片還在慢下來 / 唱臂還在擺
        sig = (round(self.cw), round(self.ch), self.exk, key, tid, playing, int(pos) if self.expanded else 0,
               shape, self.fillc, self.border, self.config.get("theme"),
               id(act), len(self.devices), self.page, tuple(sorted(self.opt_cache.items())),
               int(self.timer_left(now)) if self.timer_end else -1, round(self.bub_k, 3), self.bub_kind,
               self.card, self._card_sig(now), self._arrow_sig(),
               (time.strftime("%H:%M"), self.weather_now()) if self.opt("clock") else None)
        sleepy_cat = self.opt("cat") and not playing and not self.expanded and not act  # 睡覺的 z 要動
        moving = moving or bubbling or (self.bub_kind == "charge" and self.bub_k > 0.5)  # 充電圈會呼吸
        if moving or playing or sleepy_cat or sig != self.static_sig:
            self.static_sig = sig
            self.present(self.render(t, pos, now))
        self.heal_check(now)
        if moving and (abs(self.vw) > 2 or abs(self.vh) > 2 or 0 < self.exk < 1 or bubbling):
            return 1 / 60
        if moving or (playing and (self.expanded or act)):
            return 1 / 30
        if playing:
            viz = self.runtime.get("viz")
            return 1 / 24 if viz is not None and viz.fresh() else 1 / 15  # 真的頻譜跳得比較細，多畫幾張
        if sleepy_cat:
            return 1 / 12  # z 慢慢飄就好
        return 1 / 20  # 沒在動也要常常看滑鼠，移上去才會馬上展開


def fmt(sec):
    sec = max(0, int(sec or 0))
    return f"{sec // 60}:{sec % 60:02d}"


def run(state, config, runtime):
    n = Notch(state, config, runtime)
    runtime["notch_obj"] = n  # 全域快捷鍵調音量時用
    n.run()
