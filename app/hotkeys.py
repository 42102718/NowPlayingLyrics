"""全域快捷鍵：在遊戲、瀏覽器裡也能用 (Windows RegisterHotKey，不用監聽鍵盤，不會被防毒擋)。

每個快捷鍵註冊在自己的執行緒的訊息迴圈上。
- 使用者可以在快捷鍵表裡自己錄一組 (config["hotkey_map"]：動作 -> "Ctrl+Alt+M")。
- 預設那組被別的程式佔走時，自動改用 Ctrl+Alt+Shift+同一個鍵，快捷鍵表會寫出來。
- 連備用的都被佔走 (或使用者自己錄的那組被佔走) 才算失敗，記在 failed。"""
import ctypes
import ctypes.wintypes as wt
import threading

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
user32.RegisterHotKey.argtypes = [wt.HWND, ctypes.c_int, wt.UINT, wt.UINT]
user32.UnregisterHotKey.argtypes = [wt.HWND, ctypes.c_int]
user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
user32.PostThreadMessageW.argtypes = [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM]

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012
MODS = {"Ctrl": MOD_CONTROL, "Alt": MOD_ALT, "Shift": MOD_SHIFT, "Win": MOD_WIN}
VK = {"Space": 0x20, "PageUp": 0x21, "PageDown": 0x22, "End": 0x23, "Home": 0x24,
      "Left": 0x25, "Up": 0x26, "Right": 0x27, "Down": 0x28, "Insert": 0x2D, "Delete": 0x2E,
      ";": 0xBA, "=": 0xBB, ",": 0xBC, "-": 0xBD, ".": 0xBE, "/": 0xBF, "`": 0xC0,
      "[": 0xDB, "\\": 0xDC, "]": 0xDD, "'": 0xDE,
      **{chr(c): c for c in range(0x30, 0x3A)},  # 0-9
      **{chr(c): c for c in range(0x41, 0x5B)},  # A-Z
      **{f"F{i}": 0x6F + i for i in range(1, 25)},
      **{f"Num{i}": 0x60 + i for i in range(10)}}
NAMES = {"Space": "空白鍵", "Left": "←", "Right": "→", "Up": "↑", "Down": "↓"}

# (預設按鍵, 動作名稱, 說明)；預設修飾鍵一律 Ctrl+Alt，不容易跟遊戲撞到。
# Ctrl+Alt+L / H / ← / → 是浮動歌詞原本就有的 (overlay.py)，這裡不重複註冊。
KEYS = [
    ("P", "toggle", "播放 / 暫停"),
    (".", "next", "下一首"),
    (",", "prev", "上一首"),
    ("Up", "vol_up", "音樂音量 +"),
    ("Down", "vol_down", "音樂音量 −"),
    ("M", "duck", "一鍵壓低音樂 / 恢復"),
    ("W", "window", "主視窗 顯示 / 隱藏"),
    ("S", "stage", "打開舞台"),
    ("A", "align", "歌詞對齊：聽到一句剛開始唱時按"),
]
ACTIONS = {act for _, act, _ in KEYS}
RESERVED = {"Ctrl+Alt+H", "Ctrl+Alt+L", "Ctrl+Alt+Left", "Ctrl+Alt+Right", "Ctrl+Alt+Delete"}


def parse(combo):
    """"Ctrl+Alt+M" → (修飾鍵旗標, 虛擬鍵碼)；看不懂就 None。至少要有 Ctrl / Alt / Win 其中一個 (不然會吃掉打字)。"""
    if not isinstance(combo, str):
        return None
    parts = combo.split("+")
    if combo.endswith("++"):  # 「Ctrl+Alt++」不會出現，= 鍵叫 "="；保險起見
        return None
    *mods, key = parts
    m = 0
    for x in mods:
        if x not in MODS:
            return None
        m |= MODS[x]
    if key not in VK or not (m & (MOD_CONTROL | MOD_ALT | MOD_WIN)):
        return None
    return m, VK[key]


def normalize(combo):
    """修飾鍵固定順序 Ctrl+Alt+Shift+Win+鍵，方便比對。"""
    if parse(combo) is None:
        return None
    *mods, key = combo.split("+")
    return "+".join([x for x in MODS if x in mods] + [key])


def default(act):
    for k, a, _ in KEYS:
        if a == act:
            return "Ctrl+Alt+" + k
    return None


def label(combo):
    """"Ctrl+Alt+Up" → "Ctrl + Alt + ↑" (給人看的)。舊版只傳單一個鍵 ("M") 也接受。"""
    if "+" not in combo:
        combo = "Ctrl+Alt+" + combo
    *mods, key = combo.split("+")
    return " + ".join(mods + [NAMES.get(key, key)])


def try_register(combo):
    """這一組現在能不能用 (註冊一下馬上放掉)。錄新的快捷鍵時先問。"""
    p = parse(combo)
    if p is None:
        return False
    if not user32.RegisterHotKey(None, 0x7FFF, p[0] | MOD_NOREPEAT, p[1]):
        return False
    user32.UnregisterHotKey(None, 0x7FFF)
    return True


class Hotkeys:
    def __init__(self, actions, custom=None):
        self.actions = actions  # 動作名稱 -> 函式
        self.custom = {a: normalize(c) for a, c in (custom or {}).items() if a in ACTIONS and normalize(c)}
        self.failed: list[str] = []  # 沒作用的那組 (給人看的字)
        self.bound: dict[str, str] = {}  # 動作 -> 真的在用的那組 ("Ctrl+Alt+Shift+M")
        self.fallback: dict[str, str] = {}  # 動作 -> 預設被佔走、自動改用的那組
        self.thread = None
        self.tid = 0

    def start(self):
        if self.thread is None:
            ready = threading.Event()
            self.thread = threading.Thread(target=self._loop, args=(ready,), daemon=True)
            self.thread.start()
            ready.wait(2)
        return self

    def stop(self):
        if self.thread is not None and self.tid:
            user32.PostThreadMessageW(self.tid, WM_QUIT, 0, 0)
            self.thread.join(2)
        self.thread, self.tid = None, 0

    def table(self):
        """給快捷鍵表：每個動作現在用哪一組、預設是哪一組、有沒有作用。"""
        out = []
        for key, act, desc in KEYS:
            want = self.custom.get(act) or "Ctrl+Alt+" + key
            now = self.bound.get(act)
            out.append({"act": act, "desc": desc, "combo": label(now or want), "raw": now or want,
                        "default": label("Ctrl+Alt+" + key), "custom": act in self.custom,
                        "ok": now is not None, "auto": act in self.fallback})
        return out

    def _loop(self, ready):
        self.tid = kernel32.GetCurrentThreadId()
        ids = {}
        self.failed, self.bound, self.fallback = [], {}, {}
        for i, (key, act, _) in enumerate(KEYS, 1):
            want = self.custom.get(act) or "Ctrl+Alt+" + key
            tries = [want]
            if act not in self.custom:  # 預設那組被佔走：試 Ctrl+Alt+Shift+同一個鍵
                tries.append("Ctrl+Alt+Shift+" + key)
            for combo in tries:
                m, vk = parse(combo)
                if user32.RegisterHotKey(None, i, m | MOD_NOREPEAT, vk):
                    ids[i] = act
                    self.bound[act] = combo
                    if combo != want:
                        self.fallback[act] = combo
                    break
            else:
                self.failed.append(label(want))
        if self.failed:
            print("[hotkeys] 被別的程式佔用:", ", ".join(self.failed), flush=True)
        if self.fallback:
            print("[hotkeys] 自動改用:", ", ".join(label(c) for c in self.fallback.values()), flush=True)
        ready.set()
        msg = wt.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam in ids:
                    fn = self.actions.get(ids[msg.wParam])
                    if fn:
                        try:
                            fn()
                        except Exception as e:
                            print("[hotkeys]", ids[msg.wParam], repr(e), flush=True)
        finally:
            for i in ids:
                user32.UnregisterHotKey(None, i)
