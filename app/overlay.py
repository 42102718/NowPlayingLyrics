"""
浮動歌詞視窗 — 透明、永遠置頂、滑鼠可穿透的 Win32 分層視窗 (layered window)。
用 Pillow 畫字 (陰影、卡拉OK掃光)，再用 UpdateLayeredWindow 送上螢幕，所以有真正的半透明邊緣。

全域快捷鍵：
  Ctrl+Alt+L  解鎖 / 鎖定位置 (解鎖時可拖曳)
  Ctrl+Alt+H  顯示 / 隱藏
  Ctrl+Alt+← / →  這首歌詞提早 / 延後 0.25 秒
"""
import ctypes
import math
import ctypes.wintypes as wt
import os
import time
import threading

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32")
kernel32 = ctypes.WinDLL("kernel32")

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE),
                ("hIcon", wt.HICON), ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH),
                ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR), ("hIconSm", wt.HICON)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
user32.CreateWindowExW.restype = wt.HWND
user32.GetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.UpdateLayeredWindow.argtypes = [wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT), ctypes.POINTER(wt.SIZE), wt.HDC,
                                       ctypes.POINTER(wt.POINT), wt.COLORREF, ctypes.POINTER(BLENDFUNCTION), wt.DWORD]
user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
user32.GetDC.restype = wt.HDC
user32.GetDC.argtypes = [wt.HWND]
user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
user32.PeekMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT, wt.UINT]
user32.RegisterHotKey.argtypes = [wt.HWND, ctypes.c_int, wt.UINT, wt.UINT]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.SystemParametersInfoW.argtypes = [wt.UINT, wt.UINT, wt.LPVOID, wt.UINT]
user32.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
user32.FindWindowW.restype = wt.HWND
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.IsIconic.argtypes = [wt.HWND]
gdi32.CreateCompatibleDC.restype = wt.HDC
gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
gdi32.CreateDIBSection.restype = wt.HBITMAP
gdi32.CreateDIBSection.argtypes = [wt.HDC, ctypes.POINTER(BITMAPINFOHEADER), wt.UINT,
                                   ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD]
gdi32.SelectObject.restype = wt.HGDIOBJ
gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wt.HDC]
kernel32.GetModuleHandleW.restype = wt.HMODULE

WS_POPUP = 0x80000000
WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOPMOST = 0x80000, 0x20, 0x8
WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80, 0x08000000
GWL_EXSTYLE = -20
WM_HOTKEY, WM_NCHITTEST, WM_EXITSIZEMOVE, WM_DESTROY = 0x312, 0x84, 0x232, 0x2
HTCAPTION = 2
MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x1, 0x2, 0x4000
VK_L, VK_H, VK_LEFT, VK_RIGHT = 0x4C, 0x48, 0x25, 0x27
HWND_TOPMOST = wt.HWND(-1)
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x1, 0x2, 0x10

FONT_DIR = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
FONT_FILES = {
    "zh": ["NotoSansTC-VF.ttf", "msjhbd.ttc", "msyhbd.ttc", "segoeuib.ttf"],  # Windows 11 內建 Noto；Windows 10 沒有就用正黑體
    "ja": ["NotoSansJP-VF.ttf", "YuGothB.ttc", "meiryob.ttc", "msjhbd.ttc"],
    "ko": ["malgunbd.ttf", "msjhbd.ttc"],
}
_font_cache = {}


def ease(x):  # easeOutCubic
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


CUSTOM_FONT = None  # fonts.get(...) \u7684\u7d50\u679c\uff1b\u7531 Overlay.layout() \u8a2d\u5b9a


def _set_weight(f, weight):
    """可變字體 (例如 Noto Sans TC VF) 預設很細，調成要的粗細；一般字體不用動。"""
    try:
        axes = f.get_variation_axes()
        f.set_variation_by_axes([weight if a.get("name") in (b"Weight", "Weight") else a["default"] for a in axes])
    except Exception:
        pass
    return f


def _load_custom(info, size, weight=700):
    key = ("custom", info["path"], info["index"], size, weight)
    if key not in _font_cache:
        _font_cache[key] = _set_weight(ImageFont.truetype(info["path"], size, index=info["index"]), weight)
    return _font_cache[key]


_cmap_cache = {}


def _cmap(info):
    """自選字體裡有哪些字 (字元表)；讀不到就回傳 None (當作全部都有)。"""
    key = (info["path"], info["index"])
    if key not in _cmap_cache:
        try:
            from fontTools.ttLib import TTFont
            f = TTFont(info["path"], fontNumber=info["index"], lazy=True)
            _cmap_cache[key] = frozenset(f.getBestCmap() or {})
            f.close()
        except Exception:
            _cmap_cache[key] = None
    return _cmap_cache[key]


class MixedFont:
    """一行字裡有些字自選字體沒有 (例如日文字體缺繁體字)：那些字改用預設字體，其他照用自選字體，基線對齊。"""

    def __init__(self, runs):
        self.runs = runs  # [(文字, 字體), ...]
        ms = [f.getmetrics() for _, f in runs]
        self.asc = max(a for a, _ in ms)
        self.desc = max(d for _, d in ms)

    def getlength(self, _text=None):
        return sum(f.getlength(t) for t, f in self.runs)

    def getmetrics(self):
        return self.asc, self.desc


def draw_text(draw, xy, text, font, **kw):
    """ImageDraw.text，但也能畫 MixedFont (分段畫、基線對齊)。"""
    if not isinstance(font, MixedFont):
        draw.text(xy, text, font=font, **kw)
        return
    x, y = xy
    for t, f in font.runs:
        draw.text((x, y + font.asc - f.getmetrics()[0]), t, font=f, **kw)
        x += f.getlength(t)


def _default_path(lang):
    for f in FONT_FILES[lang]:
        p = os.path.join(FONT_DIR, f)
        if os.path.exists(p):
            return p
    return None


def _default_font(lang, size, weight=700):
    key = (lang, size, weight)
    if key not in _font_cache:
        p = _default_path(lang)
        _font_cache[key] = _set_weight(ImageFont.truetype(p, size), weight) if p else ImageFont.load_default(size)
    return _font_cache[key]


SYMBOL_FILE = "seguisym.ttf"  # Segoe UI Symbol：♪ ★ ♥ 這類符號 (正黑體粗體沒有 ♪，會畫成方框)


def _symbol_font(size):
    key = ("sym", size)
    if key not in _font_cache:
        p = os.path.join(FONT_DIR, SYMBOL_FILE)
        _font_cache[key] = ImageFont.truetype(p, size) if os.path.exists(p) else None
    return _font_cache[key]


def pick_font(text, size, weight=700):
    """這行字用哪個字體：自選字體 → 預設字體 (依語言) → 符號字體，逐字挑「有這個字」的那個，
    有字缺的時候分段畫 (不會變方框)。"""
    lang = "ko" if any("\uac00" <= c <= "\ud7af" for c in text) else \
           "ja" if any("\u3040" <= c <= "\u30ff" for c in text) else "zh"
    chain = []  # [(字體, 字元表 或 None = 當作全部都有)]
    cf = CUSTOM_FONT
    if cf:
        try:
            chain.append((_load_custom(cf, size, weight), _cmap(cf)))
        except Exception:
            pass
    dp = _default_path(lang)
    chain.append((_default_font(lang, size, weight), _cmap({"path": dp, "index": 0}) if dp else None))
    sym = _symbol_font(size)
    if sym is not None:
        chain.append((sym, _cmap({"path": os.path.join(FONT_DIR, SYMBOL_FILE), "index": 0})))

    def font_for(c):
        if c == " ":
            return chain[0][0]
        for f, have in chain:
            if have is None or ord(c) in have:
                return f
        return chain[1][0] if cf and len(chain) > 1 else chain[0][0]  # 都沒有：用預設字體
    runs = []
    for c in text:
        f = font_for(c)
        if runs and runs[-1][1] is f:
            runs[-1][0] += c
        else:
            runs.append([c, f])
    if not runs:
        return chain[0][0]
    if len(runs) == 1:
        return runs[0][1]
    return MixedFont([(t, f) for t, f in runs])


def scale_alpha(img, f):
    if f >= 0.999:
        return img
    out = img.copy()
    out.putalpha(img.getchannel("A").point([int(i * f) for i in range(256)]))
    return out


UNSUNG = (198, 201, 211)


def sung_color(accent):
    """唱過的字用專輯色，但一定要比還沒唱到的亮；封面是灰的就直接用白色。"""
    if not accent:
        return (255, 255, 255)
    r, g, b = (int(v) for v in accent[:3])
    hi, lo = max(r, g, b), min(r, g, b)
    if hi - lo < 38:
        return (255, 255, 255)
    k = 255 / hi  # 先把同一個顏色提到最亮，還是太暗 (深藍、紫) 再往白色拉
    r, g, b = r * k, g * k, b * k
    lum = 0.3 * r + 0.59 * g + 0.11 * b
    if lum < 168:
        q = (168 - lum) / (255 - lum)
        r, g, b = (c + (255 - c) * q for c in (r, g, b))
    return int(r), int(g), int(b)


def shade_color(accent):
    """影子和背景板用的顏色：很深的專輯色 (比死黑自然，字跟背景像同一個光)。"""
    if not accent:
        return (8, 8, 14)
    hi = max(1, *(int(v) for v in accent[:3]))
    return tuple(int(5 + int(v) / hi * 17) for v in accent[:3])


class TextLayer:
    """一行字預先畫好：陰影、暗色版、亮色版。每幀只做合成。"""

    def __init__(self, text, size, max_w, bright=(255, 255, 255), dim_alpha=1.0, karaoke=False, weight=700, tint=(8, 8, 14), plate=0.0):
        """tint：影子的顏色 (很深的專輯色，比純黑自然)；plate：背景板多深 (0~1)，板子越深，細邊和影子就越輕。"""
        font = pick_font(text, size, weight)
        w = font.getlength(text)
        if w > max_w and w > 0:  # 太長就縮小到放得下
            size = max(12, int(size * max_w / w))
            font = pick_font(text, size, weight)
            w = font.getlength(text)
        asc, desc = font.getmetrics()
        self.w, self.h = int(w) + 2, asc + desc
        self.m = m = max(6, int(size * 0.5))
        self.W, self.H = self.w + 2 * m, self.h + 2 * m
        self.size = size
        self.karaoke = karaoke

        # 影子三層，由近到遠越來越散：貼著字的細邊 (亮背景上看得出字形)、緊貼的柔影 (把字托起來)、往下偏的大影子 (離開背景)
        def ink(stroke, dy, blur, k):
            im = Image.new("L", (self.W, self.H), 0)
            draw_text(ImageDraw.Draw(im), (m, m + dy), text, font, fill=255, stroke_width=stroke, stroke_fill=255)
            return im.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * k))
        need = 1 - 0.6 * plate
        far = ink(max(1, size / 20), max(1, size / 14), max(2.5, size / 6), 0.52 * need)
        near = ink(max(1, size / 24), size / 40, max(1.2, size / 18), 0.72 * need)
        edge = ink(max(0.9, size / 38), 0, max(0.55, size / 70), 0.56 * need)
        sh = ImageChops.screen(ImageChops.screen(far, near), edge)
        self.shadow = Image.new("RGBA", (self.W, self.H), tuple(tint) + (0,))
        self.shadow.putalpha(sh)

        base = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        draw_text(ImageDraw.Draw(base), (m, m), text, font, fill=(255, 255, 255, 255))
        if karaoke:
            # 還沒唱到的字：不透明的淺灰 (半透明會把底下的黑邊透出來，變成髒灰色、難讀)
            self.dim = Image.new("RGBA", (self.W, self.H), UNSUNG + (0,))
            self.dim.putalpha(base.getchannel("A"))
            hi = Image.new("RGBA", (self.W, self.H), bright + (255,))
            hi.putalpha(base.getchannel("A"))
            self.bright = hi
            # 柔邊遮罩條：左邊 255 → 漸層 → 右邊 0
            edge = max(8, int(size * 1.4))
            self.edge = edge
            strip = Image.new("L", (self.W * 3 + edge, 1), 0)
            strip.paste(255, (0, 0, self.W * 2, 1))
            grad = Image.linear_gradient("L").rotate(-90).resize((edge, 1))  # 左 255 → 右 0
            strip.paste(grad, (self.W * 2, 0))
            self.strip = strip
        else:
            # 小字淡一點是把顏色調灰，不是變透明 (透明會把底下的影子透出來，變成髒灰色)
            v = 255 * dim_alpha
            self.dim = Image.new("RGBA", (self.W, self.H), (int(v), int(v), int(min(255, v * 1.02)), 0))
            self.dim.putalpha(base.getchannel("A"))

    def edge_px(self, progress):
        """掃光邊界在第幾個像素 (沒變就不用重畫)。"""
        return int(self.m + progress * (self.w + self.edge)) if self.karaoke and progress is not None else -1

    def compose(self, progress=None):
        """影子 + 暗字 + 唱過的亮字，疊成一張。"""
        im = self.shadow.copy()
        im.alpha_composite(self.dim)
        if self.karaoke and progress is not None:
            st = max(0, 2 * self.W - self.edge_px(progress))
            mask = self.strip.crop((st, 0, st + self.W, 1)).resize((self.W, self.H))
            hi = self.bright.copy()
            hi.putalpha(ImageChops.multiply(self.bright.getchannel("A"), mask))
            im.alpha_composite(hi)
        return im

    def draw(self, canvas, x, y, progress=None, fade=1.0, zoom=1.0):
        """x 是文字左緣 (不含邊距)，y 是文字頂端；zoom：整行縮放 (左上角的字不動)。"""
        if fade <= 0.01:
            return
        im = scale_alpha(self.compose(progress), fade)
        if zoom != 1.0:
            im = im.resize((max(1, round(self.W * zoom)), max(1, round(self.H * zoom))), Image.BILINEAR)
        px, py = int(round(x - self.m * zoom)), int(round(y - self.m * zoom))
        if not self._fits(canvas, px, py):
            return
        if px < 0 or py < 0 or px + im.width > canvas.width or py + im.height > canvas.height:
            im = im.crop((max(0, -px), max(0, -py), min(im.width, canvas.width - px), min(im.height, canvas.height - py)))
            px, py = max(0, px), max(0, py)
        canvas.alpha_composite(im, (px, py))

    def _fits(self, canvas, px, py):
        return px >= -self.W and py >= -self.H and px < canvas.width and py < canvas.height


class Overlay:
    def __init__(self, state, config, runtime, save_config):
        self.picker, self.mon_rect = None, None
        self.alpha, self.fs_at, self.fs_now, self.fs_excl = 255, 0.0, False, False
        self.disp_sig, self.disp_at = None, 0.0
        self.healer, self.last_img = None, None
        self.fade = 0.0
        self.state, self.config, self.runtime, self.save_config = state, config, runtime, save_config
        self.hwnd = None
        self.W = self.H = 0
        self.x = self.y = 0
        self.cfg_version = -1
        self.unlocked = False
        self.visible_win = False
        self.hidden_by_hotkey = False
        self.dib = None
        self.bits = ctypes.c_void_p()
        self.mem_dc = None
        # 時鐘
        self.anchor_pos, self.anchor_at, self.playing, self.track_id = 0.0, time.perf_counter(), False, None
        # 目前/上一個畫面區塊 (淡入淡出)
        self.block_key = None
        self.block = None
        self.plates = {}  # 畫好的背景板
        self.steady, self.base_img, self.edge_seen, self.pushed_alpha = False, None, None, -1
        self.prev_block = None
        self.switch_at = 0.0
        self.last_topmost = 0.0
        self.moved = False

    # ───── 視窗 ─────
    def create(self):
        # DPI 感知已在 server.main() 一開始設定好 (要在任何視窗建立前)
        self.scale = user32.GetDpiForSystem() / 96 if hasattr(user32, "GetDpiForSystem") else 1.0
        hinst = kernel32.GetModuleHandleW(None)
        if not hasattr(self, "_wndproc"):  # 視窗類別只註冊一次 (重建視窗時沿用，舊的回呼不能被回收)
            self._wndproc = WNDPROC(self.wndproc)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc
        wc.hInstance = hinst
        wc.lpszClassName = "NowPlayingLyricsOverlay"
        wc.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(32646))  # IDC_SIZEALL
        user32.RegisterClassExW(ctypes.byref(wc))
        ex = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        self.hwnd = user32.CreateWindowExW(ex, wc.lpszClassName, "Now Playing Lyrics", WS_POPUP,
                                           0, 0, 10, 10, None, None, hinst, None)
        for i, (mod, vk) in enumerate([(MOD_CONTROL | MOD_ALT, VK_L), (MOD_CONTROL | MOD_ALT, VK_H),
                                       (MOD_CONTROL | MOD_ALT, VK_LEFT), (MOD_CONTROL | MOD_ALT, VK_RIGHT)]):
            user32.RegisterHotKey(self.hwnd, i + 1, mod | MOD_NOREPEAT, vk)
        self.screen_dc = user32.GetDC(None)
        self.mem_dc = gdi32.CreateCompatibleDC(self.screen_dc)

    def recreate(self):
        """顯示設定變了 (例如遊戲把螢幕切到 HDR)：整個視窗重建，不然透明的地方會變成黑框。"""
        old = self.hwnd
        for i in range(1, 5):
            user32.UnregisterHotKey(old, i)
        if self.dib:
            gdi32.DeleteObject(self.dib)
        gdi32.DeleteDC(self.mem_dc)
        user32.ReleaseDC(None, self.screen_dc)
        self.dib, self.W, self.H = None, 0, 0
        self.create()
        user32.DestroyWindow(old)
        self.visible_win = False
        self.set_clickthrough(not self.unlocked)
        self.mon_rect = None
        self.layout()
        self.prev_block = None
        print("[overlay] 浮動歌詞視窗已重建", flush=True)

    def heal_check(self, now):
        if self.healer is None:
            import screens
            self.healer = screens.Healer()
        if self.last_img is None or not self.visible_win or not self.healer.due(now):
            return
        try:
            import screens
            a = self.last_img.getchannel("A")
            w, h = a.size
            pts = [(int(w * fx), int(h * fy)) for fx in (0.03, 0.2, 0.4, 0.6, 0.8, 0.97) for fy in (0.06, 0.5, 0.94)]
            pts = [p for p in pts if a.getpixel(p) == 0][:12]  # 只看我們畫成全透明的點
            if len(pts) < 4:
                return
            px = screens.grab_points((self.x, self.y, self.x + self.W, self.y + self.H), pts)
            broken = all(max(c) <= 2 for c in px)
            if self.healer.report(broken, now):
                print("[overlay] 透明的地方變成黑框了，重建視窗", flush=True)
                self.recreate()
        except Exception as e:
            print("[overlay] heal", repr(e), flush=True)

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
        if msg == WM_NCHITTEST and self.unlocked:
            return HTCAPTION
        if msg == 0x020A and self.unlocked:  # WM_MOUSEWHEEL：解鎖 (可以拖曳) 時，滾輪調音樂音量
            delta = ctypes.c_short((int(wp) >> 16) & 0xFFFF).value / 120
            fn = self.runtime.get("music_volume")
            if fn and delta:
                def go():
                    try:
                        lv = fn(0.04 * delta)
                        if lv is not None:
                            self.vol_note = (f"音量 {round(lv * 100)}%", time.perf_counter())
                    except Exception as e:
                        print("[overlay-volume]", repr(e), flush=True)
                threading.Thread(target=go, daemon=True).start()
            return 0
        if msg == WM_EXITSIZEMOVE:
            self.moved = True
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    def set_clickthrough(self, on):
        ex = user32.GetWindowLongPtrW(self.hwnd, GWL_EXSTYLE)
        ex = (ex | WS_EX_TRANSPARENT) if on else (ex & ~WS_EX_TRANSPARENT)
        user32.SetWindowLongPtrW(self.hwnd, GWL_EXSTYLE, ex)

    def ensure_dib(self, W, H):
        if (W, H) == (self.W, self.H) and self.dib:
            return
        if self.dib:
            gdi32.DeleteObject(self.dib)
        bmi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), W, -H, 1, 32, 0, 0, 0, 0, 0, 0)
        self.dib = gdi32.CreateDIBSection(self.mem_dc, ctypes.byref(bmi), 0, ctypes.byref(self.bits), None, 0)
        gdi32.SelectObject(self.mem_dc, self.dib)
        self.W, self.H = W, H

    def present(self, img, top=0):
        """整張更新；top > 0 或 img 比較矮時只更新那幾列 (掃光時只有主句那一條在變)。"""
        r, g, b, a = img.split()
        data = Image.merge("RGBA", (ImageChops.multiply(b, a), ImageChops.multiply(g, a),
                                    ImageChops.multiply(r, a), a)).tobytes()  # 預乘 alpha 的 BGRA
        ctypes.memmove(self.bits.value + top * self.W * 4, data, len(data))
        self.push()

    def push(self):
        a = int(self.alpha * getattr(self, "fade", 1.0))
        self.pushed_alpha = a
        blend = BLENDFUNCTION(0, 0, a, 1)
        user32.UpdateLayeredWindow(self.hwnd, self.screen_dc, ctypes.byref(wt.POINT(self.x, self.y)),
                                   ctypes.byref(wt.SIZE(self.W, self.H)), self.mem_dc,
                                   ctypes.byref(wt.POINT(0, 0)), 0, ctypes.byref(blend), 2)

    def paint(self, t, pos):
        """畫一格。換句的動畫中整張重畫；平常只重畫主句那一條，沒有東西變就什麼都不做。"""
        if not self.unlocked and t is not None and self.steady and self.last_img is not None:
            key, _, _, _, timing = self.content_for(t, pos)
            if key == self.block_key and key[0] != "gap":
                main = next((p for p in self.block["placed"] if p[0] == "main"), None)
                prog = self.progress(timing)
                e = main[1].edge_px(prog) if main and main[1].karaoke else -1
                if e == self.edge_seen:
                    if self.pushed_alpha != int(self.alpha * self.fade):
                        self.push()
                    return
                self.edge_seen = e
                _, l, x, y = main
                y0, y1 = max(0, y - l.m), min(self.H, y - l.m + l.H)
                strip = self.base_img.crop((0, y0, self.W, y1))
                l.draw(strip, x, y - y0, prog)
                self.last_img.paste(strip, (0, y0))
                self.present(strip, y0)
                return
        self.last_img = self.render(t, pos)
        self.present(self.last_img)
        self.edge_seen = None
        # 動畫結束後先把「主句以外」的部分畫好放著
        self.steady = bool(t is not None and not self.unlocked and self.block and self.block_key[0] != "gap"
                           and time.perf_counter() - self.switch_at > SWITCH)
        if self.steady:
            self.base_img = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
            self.draw_block(self.base_img, self.block, None, 1, 0, skip=("main",))

    def show(self, on):
        if on != self.visible_win:
            user32.ShowWindow(self.hwnd, 4 if on else 0)  # SW_SHOWNOACTIVATE / SW_HIDE
            self.visible_win = on

    # ───── 版面 ─────
    def layout(self):
        global CUSTOM_FONT
        ov = self.config["overlay"]
        try:
            import fonts
            CUSTOM_FONT = fonts.get(self.config.get("font"))
        except Exception:
            CUSTOM_FONT = None
        s = self.scale
        self.fs = int(ov["font_size"] * s)
        self.pad = int(18 * s)
        W = int(ov["width"] * s)
        H = self.pad * 2 + int(self.fs * 1.45)
        if ov["show_translation"]:
            H += int(self.fs * 0.62 * 1.45)
        if ov["show_next"]:
            H += int(self.fs * 0.6 * 1.5)
        self.ensure_dib(W, H)

        mon = self.monitor()
        self.mon_rect = mon["rect"]
        wa = wt.RECT(*mon["work"])  # 選的那個螢幕的工作區域 (扣掉工作列)
        margin = int(20 * s)
        p = ov["preset"]
        self.valign = "top" if p == "top-center" else "bottom"
        if p == "custom":
            self.x, self.y, self.align = int(ov["x"]), int(ov["y"]), ov.get("align", "left")
        else:
            self.align = {"bottom-left": "left", "bottom-right": "right"}.get(p, "center")
            self.x = {"left": wa.left + margin, "right": wa.right - W - margin}.get(
                self.align, (wa.left + wa.right - W) // 2)
            self.y = wa.top + margin if p == "top-center" else wa.bottom - H - margin
        self.block_key, self.steady = None, False  # 重畫

    # ───── 時鐘 ─────
    def position(self):
        t = self.state.get("track")
        if not t:
            return None, None
        server_pos = t["position"] + ((time.time() - t["ts"]) if t["playing"] else 0)
        local = self.anchor_pos + ((time.perf_counter() - self.anchor_at) if self.playing else 0)
        if t["track_id"] != self.track_id or t["playing"] != self.playing or abs(local - server_pos) > 0.35:
            self.anchor_pos, self.anchor_at = server_pos, time.perf_counter()
            self.playing, self.track_id = t["playing"], t["track_id"]
            local = server_pos
        return t, local

    # ───── 內容 ─────
    def content_for(self, t, pos):
        """回傳 (key, 主句, 翻譯, 下一句, 主句起訖時間)。"""
        lyr = self.state.get("lyrics")
        if not lyr or lyr.get("track_id") != t["track_id"] or not lyr.get("synced") or not lyr.get("lines"):
            sub = "正在找歌詞…" if (lyr and lyr.get("loading")) or not lyr else "（沒有同步歌詞）"
            return ("meta", t["track_id"], sub), t["title"], t["artist"] or "", sub, None
        lines = lyr["lines"]
        tt = pos + self.config.get("offset", 0)
        idx = -1
        lo, hi = 0, len(lines) - 1
        while lo <= hi:
            mid = (lo + hi) // 2
            if lines[mid]["t"] <= tt:
                idx, lo = mid, mid + 1
            else:
                hi = mid - 1
        nxt = next((l["text"] for l in lines[idx + 1:] if l["text"]), "")
        if idx < 0:
            return ("intro", t["track_id"]), t["title"], t["artist"] or "", nxt, None
        cur = lines[idx]
        if not cur["text"]:  # 間奏 / 尾奏：寫出來，不要只有點點
            return ("gap", t["track_id"], idx), "♪  間奏" if nxt else "♪  尾奏", "", nxt, None
        end = lines[idx + 1]["t"] if idx + 1 < len(lines) else cur["t"] + 5
        dur = min(end - cur["t"], len(cur["text"]) * 0.35 + 2.5)
        if lyr.get("est"):  # 時間還在修正：整句直接亮，不逐字變色
            return ("est", t["track_id"], idx), cur["text"], cur.get("tr") or "", nxt, None
        return ("line", t["track_id"], idx), cur["text"], cur.get("tr") or "", nxt, (cur["t"], dur, tt)

    def reading(self, text):
        """這一句的讀音：韓文歌 (有開韓文讀音) 是羅馬拼音；日文歌跟著「日文讀音」設定，羅馬拼音以外都用平假名。"""
        try:
            if self.config.get("ko_reading") == "romaji":  # 韓文歌：羅馬拼音
                import ko_reading
                if ko_reading.HANGUL.search(text):
                    r = ko_reading.romanize(text)
                    return r if r != text else ""
            import jp_reading
            lyr = self.state.get("lyrics") or {}
            tid = lyr.get("track_id")
            if getattr(self, "_jp_tid", None) != tid:
                self._jp_tid, self._jp_is = tid, jp_reading.is_japanese(lyr.get("lines") or [])
            if not self._jp_is:
                return ""
            if self.config.get("jp_reading") == "romaji":
                return jp_reading.romaji(text)
            h = jp_reading.hiragana(text)
            return h if h != text else ""
        except Exception as e:
            print("[overlay-jp]", repr(e), flush=True)
            return ""

    def build_block(self, main, tr, nxt, karaoke, accent):
        ov = self.config["overlay"]
        maxw = self.W - self.pad * 2
        color = sung_color(accent) if ov["color"] == "album" else (255, 255, 255)
        tint = shade_color(accent)
        look = {"tint": tint, "plate": ov["bg_opacity"] / 100}
        items = [("main", TextLayer(main, self.fs, maxw, bright=color, karaoke=karaoke, **look) if main else None)]
        if ov.get("show_reading") and karaoke and main:  # 日文讀音 (一行小字)
            rd = self.reading(main)
            items.append(("rd", TextLayer(rd, int(self.fs * 0.5), maxw, dim_alpha=0.86, weight=600, **look) if rd else None))
        if ov["show_translation"]:
            items.append(("tr", TextLayer(tr, int(self.fs * 0.54), maxw, dim_alpha=0.9, weight=600, **look) if tr else None))
        if ov["show_next"]:
            items.append(("next", TextLayer(nxt, int(self.fs * 0.54), maxw, dim_alpha=0.74, weight=600, **look) if nxt else None))
        heights = {"main": int(self.fs * 1.45), "rd": int(self.fs * 0.5 * 1.45), "tr": int(self.fs * 0.62 * 1.45), "next": int(self.fs * 0.6 * 1.5)}
        # 底部對齊時只把有內容的行往下貼
        rows = [(k, l) for k, l in items if l is not None]
        total = sum(heights[k] for k, _ in rows)
        y = self.pad if self.valign == "top" else self.H - self.pad - total
        placed, maxw_used = [], 0
        for k, l in rows:
            if self.align == "left":
                x = self.pad
            elif self.align == "right":
                x = self.W - self.pad - l.w
            else:
                x = (self.W - l.w) // 2
            placed.append((k, l, x, y + (heights[k] - l.h) // 2))
            maxw_used = max(maxw_used, l.w)
            y += heights[k]
        bg = None
        if ov["bg_opacity"] > 0 and rows:
            bx0 = min(x for _, _, x, _ in placed) - self.pad
            bx1 = max(x + l.w for _, l, x, _ in placed) + self.pad
            by0 = placed[0][3] - self.pad * 0.35
            by1 = placed[-1][3] + placed[-1][1].h + self.pad * 0.35
            bg = (max(0, bx0), max(0, by0), min(self.W - 1, bx1), min(self.H - 1, by1))
        return {"placed": placed, "bg": bg, "main": main, "next": nxt, "tint": tint}

    @staticmethod
    def progress(timing):
        if not timing:
            return 0.0
        start, dur, tt = timing
        return min(1.0, max(0.0, (tt - start) / max(dur, 0.3)))

    def plate(self, w, h, tint, op, rim=70):
        """背景板：很深的專輯色玻璃，跟膠囊同一種圓角和細亮邊 (上緣亮、下緣淡)。畫好的記著，換句動畫時才不會每格重畫。"""
        key = (w, h, tint, op, rim)
        if key in self.plates:
            return self.plates[key]
        r = min(h / 2, 18 * self.scale)
        S = 2
        m = Image.new("L", (w * S, h * S), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, w * S - 1, h * S - 1), radius=r * S, fill=255)
        e = max(1, round(self.scale)) * S
        inner = Image.new("L", (w * S, h * S), 0)
        ImageDraw.Draw(inner).rounded_rectangle((e, e, w * S - 1 - e, h * S - 1 - e), radius=max(1, r * S - e), fill=255)
        edge = ImageChops.subtract(m, inner).resize((w, h), Image.LANCZOS)
        m = m.resize((w, h), Image.LANCZOS)
        im = Image.new("RGBA", (w, h), tuple(tint) + (0,))
        im.putalpha(m.point(lambda v: int(v * op)))
        light = Image.linear_gradient("L").resize((w, h)).point(lambda v: int(rim * (1 - v * 0.74 / 255)))
        line = Image.new("RGBA", (w, h), (255, 255, 255, 0))
        line.putalpha(ImageChops.multiply(edge, light))
        im.alpha_composite(line)
        if len(self.plates) > 4:
            self.plates.clear()
        self.plates[key] = im
        return im

    def draw_block(self, canvas, block, timing, fade, dy, skip=()):
        ov = self.config["overlay"]
        if block["bg"] and "bg" not in skip:
            x0, y0, x1, y1 = block["bg"]
            plate = self.plate(int(x1 - x0), int(y1 - y0), block.get("tint") or (10, 10, 16), ov["bg_opacity"] / 100)
            canvas.alpha_composite(scale_alpha(plate, fade), (int(x0), max(0, int(y0 + dy))))
        for k, l, x, y in reversed(block["placed"]):  # 主句最後畫，疊在最上面 (paint 只更新主句那一條時結果才一樣)
            if k not in skip:
                l.draw(canvas, x, y + dy, self.progress(timing) if k == "main" and l.karaoke else None, fade)

    def draw_handover(self, canvas, timing, x):
        """換句：下一句往上移、長大，直接變成主句 (眼睛跟得到)；上一句原地淡掉，新的下一句再淡進來。x = 0~1 的時間。"""
        old, new = self.prev_block, self.block
        k = ease(x)
        out = max(0.0, 1 - x * 2.6)
        # 背景板：兩句共用，從舊的大小變成新的
        if old["bg"] or new["bg"]:
            a, b = old["bg"] or new["bg"], new["bg"] or old["bg"]
            box = tuple(p + (q - p) * k for p, q in zip(a, b))
            self.draw_block(canvas, {"bg": box, "placed": [], "tint": new.get("tint")}, None, 1, 0)
        self.draw_block(canvas, old, (0, 1, 1), out, 0, skip=("bg", "next", "tr", "rd"))
        self.draw_block(canvas, old, None, max(0.0, 1 - x * 5), 0, skip=("bg", "next", "main"))  # 小字先讓開，不要跟升上來的那句疊在一起
        self.draw_block(canvas, new, None, ease((x - 0.35) / 0.65), 0, skip=("bg", "main"))
        a = next(p for p in old["placed"] if p[0] == "next")
        b = next(p for p in new["placed"] if p[0] == "main")
        z0 = a[1].w / max(1, b[1].w)
        ax, ay = a[2], a[3]
        b[1].draw(canvas, ax + (b[2] - ax) * k, ay + (b[3] - ay) * k,
                  self.progress(timing) if b[1].karaoke else None, 0.7 + 0.3 * k, z0 + (1 - z0) * k)

    def render(self, t, pos):
        img = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        if self.unlocked:
            d = ImageDraw.Draw(img)
            img.alpha_composite(self.plate(self.W, self.H, shade_color((t or {}).get("accent")), 0.55, rim=210))
            hint = "拖曳移動位置　·　滾輪：音樂音量　·　Ctrl+Alt+L 鎖定"
            vn = getattr(self, "vol_note", None)
            if vn and time.perf_counter() - vn[1] < 1.6:
                hint = vn[0] + "　·　" + hint
            draw_text(d, (self.pad, int(4 * self.scale)), hint, pick_font(hint, int(11 * self.scale), 600),
                   fill=(255, 255, 255, 200))  # 擠在上緣那條空白裡，不會壓到歌詞
        if t is None:
            if self.unlocked:
                txt = TextLayer("浮動歌詞預覽", self.fs, self.W, karaoke=False)
                txt.draw(img, self.pad, self.H - self.pad - txt.h)
            return img

        key, main, tr, nxt, timing = self.content_for(t, pos)
        now = time.perf_counter()
        if key != self.block_key:
            self.prev_block = self.block
            self.block = self.build_block(main, tr, nxt, karaoke=key[0] == "line", accent=t.get("accent"))
            self.block_key = key
            self.switch_at = now
            self.steady = False
        x = (now - self.switch_at) / SWITCH
        pb = self.prev_block
        if x < 1 and pb and pb["next"] and pb["next"] == self.block["main"] and any(p[0] == "next" for p in pb["placed"]):
            self.draw_handover(img, timing, x)
            return img
        k = ease(x)
        lift = int(self.fs * 0.3)
        if pb and k < 1:
            self.draw_block(img, pb, (0, 1, 1), 1 - k, int(-lift * k))
        fade = k
        if key[0] == "gap":  # 間奏：呼吸
            fade *= 0.55 + 0.45 * (0.5 + 0.5 * math.sin(now * 3.5))
        self.draw_block(img, self.block, timing, fade, int(lift * (1 - k)))
        return img

    # ───── 主迴圈 ─────
    def handle_hotkey(self, hid):
        ov = self.config["overlay"]
        if hid == 1:
            self.runtime["unlocked"] = not self.runtime["unlocked"]
            self.runtime["cfg_version"] += 1
        elif hid == 2:
            self.hidden_by_hotkey = not self.hidden_by_hotkey
        elif hid in (3, 4):
            d = -0.25 if hid == 3 else 0.25
            nudge = self.runtime.get("nudge")
            if nudge:  # 跟主視窗的 ← → 一樣：只微調這首 (所有歌一起調在設定 → 歌詞)
                nudge(d)
            else:
                self.config["offset"] = round(self.config.get("offset", 0) + d, 2)
                self.save_config()

    def sync_config(self):
        if self.runtime["cfg_version"] == self.cfg_version:
            return
        self.cfg_version = self.runtime["cfg_version"]
        self.unlocked = self.runtime["unlocked"]
        self.set_clickthrough(not self.unlocked)
        self.layout()
        self.prev_block = None

    def monitor(self):
        if self.picker is None:
            import screens
            self.picker = screens.Picker([self.hwnd])
        return self.picker.pick(self.config["overlay"].get("monitor", "primary"))

    def game_mode(self, now):
        """全螢幕遊戲 / 影片在浮動歌詞那個螢幕上：照常 / 變淡 / 先藏起來。"""
        if not (self.config.get("game") or {}).get("enabled", True):
            self.alpha, self.fs_now, self.fs_excl = 255, False, False
            return False
        if now - self.fs_at > 0.5:
            self.fs_at = now
            import screens
            self.fs_now = screens.fullscreen_app(self.mon_rect, own=[self.hwnd])
            self.fs_excl = self.fs_now and screens.exclusive_fullscreen()
        mode = self.config["overlay"].get("fullscreen", "dim")
        self.alpha = 120 if (self.fs_now and mode == "dim") else 255
        # 獨佔全螢幕一定要藏起來：疊不上去，硬疊只會變成一個黑框
        return self.fs_now and (mode == "hide" or self.fs_excl)

    def covered(self, now):
        """主視窗或舞台「看得到」時 (跟浮動歌詞在同一個螢幕、沒被遊戲或別的視窗蓋住)，它們已經在顯示歌詞了：
        浮動歌詞先藏起來，避免畫面上同時好幾份歌詞。主視窗被蓋住、或在另一個螢幕時照常顯示。"""
        return self.config["overlay"].get("auto_hide", True) and lyrics_window_open(self.mon_rect)

    def apply_capture(self):
        """開台時 (今天開什麼台 ≠ 不在直播) 浮動歌詞不被 OBS 的螢幕擷取錄進去：自己看得到，觀眾看不到。"""
        on = capture_hidden(self.config, "overlay")
        if on != getattr(self, "cap_hidden", None) and set_capture_hidden(self.hwnd, on):
            self.cap_hidden = on  # 視窗藏著時還沒套用，顯示出來後下一幀再套

    def commit_drag(self):
        """拖曳結束：存成自訂位置。"""
        self.moved = False
        r = wt.RECT()
        user32.GetWindowRect(self.hwnd, ctypes.byref(r))
        self.config["overlay"].update(preset="custom", x=r.left, y=r.top, align=self.align)
        self.save_config()
        self.runtime["cfg_version"] += 1

    def run(self):
        self.create()
        msg = wt.MSG()
        while True:
            t0 = time.perf_counter()
            while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                if msg.message == WM_HOTKEY:
                    self.handle_hotkey(msg.wParam)
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            try:
                self.check_display(t0)
                self.sync_config()
                if self.moved:
                    self.commit_drag()
                    self.sync_config()
                if self.config["overlay"].get("preset") != "custom" and self.monitor()["rect"] != self.mon_rect:
                    self.layout()  # 換螢幕了 (跟著前景 / 滑鼠，或螢幕插拔)
                t, pos = self.position()
                want = self.config["overlay"]["enabled"] and not self.hidden_by_hotkey and (t is not None or self.unlocked) \
                    and not (self.covered(t0) and not self.unlocked) and not (self.game_mode(t0) and not self.unlocked)
                self.apply_capture()
                # 出現 / 消失都淡入淡出 0.3 秒 (剛切回遊戲時不要突然閃出一行字)；獨佔全螢幕直接藏 (疊不上去)
                dt = min(0.1, t0 - getattr(self, "fade_at", t0))
                self.fade_at = t0
                if want:
                    self.fade = 1.0 if self.unlocked else min(1.0, (self.fade if self.visible_win else 0.0) + dt / FADE)
                    self.paint(t, pos)
                    self.heal_check(t0)
                    if t0 - self.last_topmost > 1.5:  # 有些遊戲會搶最上層，定期搶回來
                        user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
                        self.last_topmost = t0
                elif self.visible_win and self.last_img is not None and self.fade > 0 and not self.fs_excl:
                    self.fade = max(0.0, self.fade - dt / FADE)
                    self.present(self.last_img)
                if not want and (self.fade <= 0 or self.fs_excl or self.last_img is None):
                    self.fade = 0.0
                fading = 0.0 < self.fade < 1.0
                self.show(want or (self.fade > 0 and self.visible_win))
                busy = (want and t is not None and (t["playing"] or time.perf_counter() - self.switch_at < SWITCH * 2)) or fading
            except Exception as e:
                print("[overlay]", repr(e))
                busy = fading = False
            time.sleep(max(0.002, (0.2 if not busy else 1 / 60 if fading or time.perf_counter() - self.switch_at < SWITCH else 1 / 30) - (time.perf_counter() - t0)))


FADE = 0.3  # 淡入 / 淡出秒數
SWITCH = 0.42  # 換句動畫秒數
dwmapi = ctypes.WinDLL("dwmapi")
GW_HWNDNEXT = 2
WS_EX_TRANSPARENT, WS_EX_LAYERED, WS_EX_TOOLWINDOW = 0x20, 0x80000, 0x80
_lw_cache: dict = {}


def _rect(h):
    r = wt.RECT()
    user32.GetWindowRect(h, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _cloaked(h):
    """Windows 虛擬桌面 / UWP 藏起來的視窗 (看起來是「顯示中」其實看不到)。"""
    v = ctypes.c_int(0)
    try:
        dwmapi.DwmGetWindowAttribute(wt.HWND(h), 14, ctypes.byref(v), 4)  # DWMWA_CLOAKED
    except Exception:
        return False
    return v.value != 0


def _covered_frac(h, rect):
    """這個視窗被它上面的視窗蓋住多少 (0～1)：在視窗上取 8×6 個點，看幾個點被上面的視窗擋住。
    透明、點得穿的視窗 (Discord / NVIDIA 的遊戲覆蓋層、我們自己的浮動歌詞和膠囊) 不算。"""
    l, t, r, b = rect
    if r <= l or b <= t:
        return 1.0
    # 從最上層往下走到這個視窗為止 (從它往上找的話，中間隱藏的視窗太多，常常還沒走到上面就停了)
    above, pid, x = [], os.getpid(), user32.GetTopWindow(None)
    n = 0
    while x and x != h and n < 5000:
        n += 1
        if user32.IsWindowVisible(x) and not user32.IsIconic(x) and not _cloaked(x):
            ex = user32.GetWindowLongW(x, -20)
            owner = wt.DWORD()
            user32.GetWindowThreadProcessId(x, ctypes.byref(owner))
            if owner.value != pid and not ex & WS_EX_TRANSPARENT and not (ex & WS_EX_LAYERED and ex & WS_EX_TOOLWINDOW):
                xr = _rect(x)
                if xr[2] > xr[0] and xr[3] > xr[1]:
                    above.append(xr)
        x = user32.GetWindow(x, GW_HWNDNEXT)
    if not above:
        return 0.0
    pts = [(l + (r - l) * (i + .5) / 8, t + (b - t) * (j + .5) / 6) for i in range(8) for j in range(6)]
    hit = sum(1 for px, py in pts if any(a[0] <= px < a[2] and a[1] <= py < a[3] for a in above))
    return hit / len(pts)


def _exposed(rect, above):
    """rect 扣掉上面那些視窗之後還露出什麼 (一塊一塊扣，不用取樣點：取樣點會漏掉細縫)。空的 = 全部蓋住。"""
    left = [rect]
    for al, at, ar, ab in above:
        nxt = []
        for cl, ct, cr, cb in left:
            il, it, ir, ib = max(cl, al), max(ct, at), min(cr, ar), min(cb, ab)
            if il >= ir or it >= ib:
                nxt.append((cl, ct, cr, cb))
                continue
            nxt += [p for p in ((cl, ct, cr, it), (cl, ib, cr, cb), (cl, it, il, ib), (ir, it, cr, ib)) if p[0] < p[2] and p[1] < p[3]]
        left = nxt
        if not left or len(left) > 200:
            break
    return left


def _frame(h):
    """視窗真正看得到的範圍 (GetWindowRect 會多出左右下各約 8 像素看不見的邊)。"""
    r = wt.RECT()
    try:
        if dwmapi.DwmGetWindowAttribute(wt.HWND(h), 9, ctypes.byref(r), ctypes.sizeof(r)) == 0 and r.right > r.left:  # DWMWA_EXTENDED_FRAME_BOUNDS
            return r.left, r.top, r.right, r.bottom
    except Exception:
        pass
    return _rect(h)


def _solid(x):
    """這個視窗擋得住後面嗎：半透明、點得穿、挖了形狀的都不算。"""
    ex = user32.GetWindowLongW(x, -20)
    if ex & (WS_EX_TRANSPARENT | WS_EX_LAYERED):
        return False
    # 自己合成畫面的視窗 (WS_EX_NOREDIRECTIONBITMAP) 可能是透明的：Chrome、Discord 這種一般視窗 (拉得動邊框、不是永遠在最上面) 才算
    if ex & 0x00200000 and (ex & 0x8 or not user32.GetWindowLongW(x, -16) & 0x00040000):  # WS_EX_TOPMOST、WS_THICKFRAME
        return False
    box = wt.RECT()
    return ctypes.windll.user32.GetWindowRgnBox(wt.HWND(x), ctypes.byref(box)) == 0


def fully_covered(h):
    """整個視窗都被別的 (不透明的) 視窗擋住了嗎？寧可說沒有：半透明視窗一律不算，邊緣露出一條也不算。"""
    h = int(h)
    if user32.GetForegroundWindow() == h:
        return False
    l, t, r, b = _frame(h)
    if r <= l or b <= t:
        return False
    # 只看得到的部分才算：超出所有螢幕的地方本來就看不到
    vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
    l, t, r, b = max(l, vx), max(t, vy), min(r, vx + user32.GetSystemMetrics(78)), min(b, vy + user32.GetSystemMetrics(79))
    if r <= l or b <= t:
        return True
    pid, x, n, above = os.getpid(), user32.GetTopWindow(None), 0, []
    while x and x != h and n < 5000:
        n += 1
        if user32.IsWindowVisible(x) and not user32.IsIconic(x) and _solid(x) and not _cloaked(x):
            owner = wt.DWORD()
            user32.GetWindowThreadProcessId(x, ctypes.byref(owner))
            if owner.value != pid:
                above.append(_frame(x))
        x = user32.GetWindow(x, GW_HWNDNEXT)
    if x != h:
        return False
    return not _exposed((l, t, r, b), above)


def lyrics_window_open(mon=None):
    """主視窗 (沒縮小) 或舞台「看得到」嗎？(0.5 秒內重用結果；浮動歌詞和膠囊共用)
    mon = 浮動歌詞 / 膠囊所在螢幕的範圍：主視窗在別的螢幕就不算 (例如主視窗在副螢幕、遊戲在主螢幕)。
    被別的視窗蓋住一大半 (遊戲、瀏覽器) 也不算：那時候看不到主視窗的歌詞，浮動歌詞要照常顯示。"""
    now = time.perf_counter()
    key = tuple(mon) if mon else None
    hit = _lw_cache.get(key)
    if hit and now - hit[0] < 0.5:
        return hit[1]
    cov = False
    pid = os.getpid()
    for title in ("Hummi 哼哼", "Hummi 舞台"):
        h = user32.FindWindowW(None, title)
        if not h:
            continue
        owner = wt.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(owner))
        if owner.value != pid or not user32.IsWindowVisible(h) or user32.IsIconic(h) or _cloaked(h):
            continue
        rect = _rect(h)
        if mon:  # 只算在這個螢幕上的部分；大部分不在這個螢幕就不算
            l, t, r, b = max(rect[0], mon[0]), max(rect[1], mon[1]), min(rect[2], mon[2]), min(rect[3], mon[3])
            full = max(1, (rect[2] - rect[0]) * (rect[3] - rect[1]))
            if r <= l or b <= t or (r - l) * (b - t) < 0.5 * full:
                continue
            rect = (l, t, r, b)
        if user32.GetForegroundWindow() == h or _covered_frac(h, rect) < 0.6:
            cov = True
            break
    _lw_cache[key] = (now, cov)
    return cov


def capture_hidden(config, kind):
    """開台時這個畫面要不要躲開螢幕擷取 (OBS「顯示器擷取」錄不到，自己照樣看得到)。kind = overlay / notch / prompter"""
    if (config.get("stream") or {}).get("mode", "off") == "off":
        return False
    return bool((config.get("capture_hide") or {}).get(kind, True))


def set_capture_hidden(hwnd, on):
    """WDA_EXCLUDEFROMCAPTURE (Windows 10 2004 以後)：螢幕擷取、錄影、直播都看不到這個視窗。舊版 Windows 就不做。
    只改「正在顯示」的視窗：對藏起來的視窗改這個，Windows 會在畫面上留下一個白色空殼 (殘影) 收不掉。
    回傳 True = 已經是想要的樣子；False = 視窗現在藏著，等它顯示出來再叫一次。"""
    h = wt.HWND(hwnd)
    if not user32.IsWindowVisible(h):
        return False
    want = 0x11 if on else 0
    try:
        cur = wt.DWORD(0)
        if user32.GetWindowDisplayAffinity(h, ctypes.byref(cur)) and cur.value == want:
            return True
        if not user32.SetWindowDisplayAffinity(h, want):
            print("[capture] 不能設定", ctypes.get_last_error(), flush=True)
    except Exception as e:
        print("[capture]", repr(e), flush=True)
    return True


def run(state, config, runtime, save_config):
    Overlay(state, config, runtime, save_config).run()
