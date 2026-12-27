"""
浮動歌詞的「演出」：每一句都有自己的編排 (主角詞、排版、框線、換句的剪接方式)。

動作曲線、主角詞的挑法、框線的畫法改寫自 Folia (github.com/chthollyphile/folia-major，AGPL-3.0) 的「商籟」效果，
重新設計成一行高、整句先看得到、字的位置固定，方便跟著唱。Hummi 同樣以 AGPL-3.0 釋出。

所有畫面都由歌曲時間直接算出來，所以拖動進度、暫停都不會亂。
"""
import ctypes
import math
import random
import unicodedata

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from ovfx import clamp, put, split

HEAD = 1.5      # 主句上方留給排版和框線的空間 (字高的倍數)
LEAD = 0.2      # 上一句唱完的話，提早這麼多秒換句 (先看到下一句才來得及唱)
LEAVE = 0.22    # 換句的剪接秒數
INK = (250, 250, 252)
DARK = (8, 8, 14)
SHOTS = ("ribbon", "split", "steps", "frame", "wide")


# ───── 曲線 ─────
def expo(x):
    return 1.0 if x >= 1 else 0.0 if x <= 0 else 1 - 2 ** (-10 * x)


def inout(x):
    x = clamp(x)
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def elastic(x):
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    return 2 ** (-10 * x) * math.sin((x - 0.075) * math.tau / 0.3) + 1


# ───── 斷詞 ─────
_icu = None


def _icu_words(text):
    """Windows 內建的斷詞 (icu.dll，Windows 10 1903 以後)：中文、日文會照詞典切。回傳 [(詞, 是不是字詞)]。"""
    global _icu
    if _icu is None:
        try:
            d = ctypes.CDLL("icu.dll")
            d.ubrk_open.restype = ctypes.c_void_p
            d.ubrk_open.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_int32, ctypes.POINTER(ctypes.c_int)]
            for f in (d.ubrk_first, d.ubrk_next, d.ubrk_getRuleStatus):
                f.argtypes, f.restype = [ctypes.c_void_p], ctypes.c_int32
            d.ubrk_close.argtypes, d.ubrk_close.restype = [ctypes.c_void_p], None
            _icu = d
        except Exception:
            _icu = False
    if not _icu:
        return None
    raw = text.encode("utf-16-le")
    buf = ctypes.create_string_buffer(raw + b"\0\0")
    err = ctypes.c_int(0)
    it = _icu.ubrk_open(1, b"zh_TW", ctypes.cast(buf, ctypes.c_void_p), len(raw) // 2, ctypes.byref(err))
    if err.value > 0 or not it:
        return None
    out, a = [], _icu.ubrk_first(it)
    try:
        while True:
            b = _icu.ubrk_next(it)
            if b < 0:
                break
            out.append((raw[a * 2:b * 2].decode("utf-16-le", "replace"), _icu.ubrk_getRuleStatus(it) >= 100))
            a = b
    finally:
        _icu.ubrk_close(it)
    return out


PARTICLES = set("をのがはにでともへや")
# 沒什麼畫面的詞，不當主角 (除非整句都是)
PLAIN = set("""起來 出來 下來 過來 回來 上去 下去 出去 過去 一個 一次 一樣 一直 一起 這是 這個 那個 這樣 那樣 這些 那些 什麼 怎麼 怎樣 為什麼
就是 不是 只是 還是 可是 但是 因為 所以 如果 雖然 已經 可以 不會 不能 沒有 還有 我們 你們 他們 她們 自己 吹得 變得 覺得 時候 有些 有點 也許 或許
起来 出来 下来 过来 回来 过去 一个 一样 这是 这个 那个 这样 那样 这些 什么 怎么 为什么 还是 但是 因为 虽然 已经 没有 还有 我们 你们 他们 自己 变得 觉得 时候
the and but with from that this they them your yours mine have has had will would could should been were what when where which there here just into like then than because every
する いる ある なる こと もの から まで だけ です ます ない この その あの これ それ""".split())


def words_of(text):
    """切成詞；標點黏在前一個詞後面，空白丟掉 (記成「這個詞前面有空白」)。回傳 [(詞, 前面有空白)]。"""
    parts = _icu_words(text)
    if not parts:
        parts, run = [], ""
        for c in split(text) + [" "]:
            cjk = ord(c[0]) >= 0x2e80
            if c.isspace() or cjk or (run and ord(run[0]) >= 0x2e80):
                if run and not (cjk and ord(run[0]) >= 0x2e80 and len(run) < 2):
                    parts.append((run, True))
                    run = ""
            if c.isspace():
                parts.append((c, False))
            else:
                run += c
    out, gap = [], False
    for s, word in parts:
        if s.isspace():
            gap = True
            continue
        if out and not gap and (not word or all(unicodedata.category(c)[0] in "PM" for c in s)):
            out[-1] = (out[-1][0] + s, out[-1][1])
        elif out and not gap and not out[-1][0][-1:].isalnum() and unicodedata.category(out[-1][0][-1]) in ("Ps", "Pi"):
            out[-1] = (out[-1][0] + s, out[-1][1])
        elif out and not gap and s not in PARTICLES and all("\u3041" <= c <= "\u309f" for c in s) and out[-1][0] not in PARTICLES:
            out[-1] = (out[-1][0] + s, out[-1][1])  # 日文的送假名、語尾跟前面的漢字是同一個詞
        else:
            out.append((s, gap))
        gap = False
    i = 0
    while i + 3 < len(out):  # 「好遠好遠」這種疊詞：兩個字一組，不要拆開
        a, b, c, d = out[i:i + 4]
        if (a[0], b[0]) == (c[0], d[0]) and len(a[0]) == len(b[0]) == 1 and ord(a[0]) >= 0x2e80 and not (b[1] or d[1]):
            out[i:i + 4] = [(a[0] + b[0], a[1]), (c[0] + d[0], c[1])]
        i += 1
    return out


def soft(canvas, mask, color, x, y, k, sc, rot, p):
    """影子和光暈本來就是糊的：字快停的時候對齊整數像素直接貼，看不出差別，省下很多運算。"""
    if p > 0.9 and abs(sc - 1) < 0.02:
        x, y, sc, rot = round(x), round(y), 1.0, 0.0
    put(canvas, mask, color, x, y, k, sc, rot)


class Glyph:
    __slots__ = ("x", "y", "t", "end", "size", "role", "side", "ink", "shadow", "glow", "line", "enter", "ch", "word")


class ShowLine:
    """一句「演出」。座標都相對於這一句的左上角；基線跟原本的一行同一條，大的字往上長。"""

    def __init__(self, text, size, max_w, pick_font, color, white, index=0, seed=""):
        self.text, self.pick = text, pick_font
        self.accent = (205, 214, 255) if white or min(color) > 250 else color
        self.rnd = rnd = random.Random(f"{seed}|{index}|{text}")
        asc, desc = pick_font(text or " ", size).getmetrics()
        self.fs, self.asc, self.h = size, asc, asc + desc
        self.words = [w for w in words_of(text)]
        self.roles()
        self.shot = self.pick_shot(index, seed)
        self.cut = ("blur", "glitch", "lift")[(index + rnd.randint(0, 1)) % 3]
        k = 1.0
        for _ in range(5):
            boxes, w = self.arrange(k)
            if w <= max_w:
                break
            if self.shot in ("ribbon", "wide", "steps", "frame") and w > max_w * 1.12 and len(self.words) >= 4 and k == 1.0:
                self.shot = "split"  # 太長：改成兩排的版面，比整句縮小好讀
                continue
            k *= max(0.4, max_w / w * 0.995)
        self.w, self.boxes = int(math.ceil(w)), boxes
        self.build()
        self.start, self.dur, self.layer, self.key, self.snap = 0.0, 4.0, None, None, None
        self.move, self.settle = 1.68, 1.18
        self.deco = self.plan_deco()

    # ───── 編排 ─────
    def roles(self):
        """每句一個主角；詞夠多時再挑一個配角，離主角至少兩個詞。"""
        n = len(self.words)
        vis = [sum(c.isalnum() for c in w) for w, _ in self.words]
        score = [min(v if ord(w[0]) >= 0x2e80 else v * 0.5, 8) * 14 + self.rnd.random() * 9 for v, (w, _) in zip(vis, self.words)]
        score = [s * (0.35 if "".join(c for c in w if c.isalnum()).lower() in PLAIN else 1) for s, (w, _) in zip(score, self.words)]
        self.hero = max(range(n), key=lambda i: score[i]) if n else 0
        semi = [i for i in range(n) if abs(i - self.hero) >= 2 and vis[i] >= 2 and score[i] >= score[self.hero] * 0.35] if n >= 4 else []
        self.semi = max(semi, key=lambda i: score[i]) if semi else -1

    def pick_shot(self, index, seed):
        """輪流用不同版面，不會連兩句一樣。"""
        def order(b):
            o = list(SHOTS)
            random.Random(f"{seed}|{b}").shuffle(o)
            return o
        b, i = divmod(index, len(SHOTS))
        o = order(b)
        if b and o[0] == order(b - 1)[-1]:
            o[0], o[1] = o[1], o[0]
        s = o[i]
        if len(self.words) < 3 and s in ("split", "steps"):
            s = "frame" if index % 2 else "wide"
        return s

    def width(self, s, size, track=0.0):
        return self.pick(s, size).getlength(s) + track * size * max(0, len(split(s)) - 1)

    def arrange(self, k):
        """排出每個詞的位置：[詞編號, 文字, 角色, 字級, 左緣 x, 基線 y (0 = 原本的基線，負的往上), 字距]。"""
        fs, shot, out, x = self.fs * k, self.shot, [], 0.0
        role = lambda i: "hero" if i == self.hero else "semi" if i == self.semi else "sub"
        sizes = {"ribbon": (1.5, 1.14, 0.84), "split": (1.72, 0.74, 0.7), "steps": (1.34, 1.0, 0.92),
                 "frame": (1.28, 0.96, 0.86), "wide": (1.16, 0.94, 0.94)}[shot]
        size = lambda i: max(10, int(fs * sizes[("hero", "semi", "sub").index(role(i))]))
        cjk = lambda i: ord(self.words[i][0][-1]) >= 0x2e80
        gap = lambda i, s: s * (0.3 if self.words[i][1] else 0.1 if cjk(i) else 0.2)
        if shot == "split":
            def block(ids, x):
                """主角左右兩邊的詞：多的話疊成兩排 (先上排再下排)。"""
                if not ids:
                    return x
                rows = [ids]
                if len(ids) > 1 and sum(len(self.words[i][0]) for i in ids) > 3:
                    tot = [sum(self.width(self.words[i][0], size(i)) for i in ids[:j]) for j in range(len(ids) + 1)]
                    j = min(range(1, len(ids)), key=lambda j: abs(tot[j] - tot[-1] / 2))
                    rows = [ids[:j], ids[j:]]
                wide = 0.0
                for r, row in enumerate(rows):
                    cx, y = x, 0.0 if r == len(rows) - 1 else -fs * 0.86
                    for n, i in enumerate(row):
                        s = size(i)
                        cx += gap(i, s) if n else 0
                        out.append([i, self.words[i][0], role(i), s, cx, y, 0.0])
                        cx += self.width(self.words[i][0], s)
                    wide = max(wide, cx - x)
                return x + wide
            x = block(list(range(self.hero)), 0.0)
            s = size(self.hero)
            x += fs * 0.22 if self.hero else 0
            out.append([self.hero, self.words[self.hero][0], "hero", s, x, 0.0, 0.0])
            x += self.width(self.words[self.hero][0], s) + fs * 0.22
            x = block(list(range(self.hero + 1, len(self.words))), x)
            return out, x if self.hero + 1 < len(self.words) else x - fs * 0.22
        track = 0.16 if shot == "wide" else 0.0
        step = [0.0, -0.3, -0.12, -0.42, -0.06, -0.34, -0.18]
        for i, (word, _) in enumerate(self.words):
            s = size(i)
            if i:
                x += gap(i, s) + (fs * 0.14 if shot == "frame" and self.hero in (i, i - 1) else 0) + track * s
            y = fs * step[i % len(step)] if shot == "steps" else 0.0
            if shot == "ribbon" and role(i) == "sub" and i % 2:
                y = -fs * 0.1
            out.append([i, word, role(i), s, x, y, track])
            x += self.width(word, s, track)
        return out, x

    def build(self):
        self.glyphs, cache = [], {}
        for i, word, role, size, x, y, track in sorted(self.boxes, key=lambda b: b[0]):
            f, run = self.pick(word, size), ""
            full = f.getlength(word)
            for n, ch in enumerate(split(word)):
                a = self.pick(run, size).getlength(run) if run else 0.0
                run += ch
                b = min(full, self.pick(run, size).getlength(run))
                if ch.isspace():
                    continue
                g = Glyph()
                g.ch, g.word, g.role, g.size = ch, i, role, size
                g.side = -1 if n % 2 == 0 else 1
                cx = x + (a + b) / 2 + track * size * n
                g.x = math.floor(cx)
                frac = round((cx - g.x) * 4) / 4
                g.y = round(self.asc + y)
                k = (ch, size, frac, role)
                if k not in cache:
                    cache[k] = self.sprite(ch, size, frac, role)
                g.ink, g.shadow, g.glow, g.line = cache[k]
                g.t = g.end = 0.0
                g.enter = (0.0, 0.3) if role == "hero" else (-0.22 if i < self.hero else 0.22, 0.0)
                self.glyphs.append(g)
        self.units = self.glyphs  # 跟 FxLine 同一個介面

    def sprite(self, ch, size, frac, role):
        """字、影子、光暈 (只有主角、配角有)、空心字 (殘影用)。主角比較粗，跟旁邊的字拉開。"""
        from overlay import draw_text
        f = self.pick(ch, size)
        asc, desc = f.getmetrics()
        m = max(8, int(size * 0.55))
        w = f.getlength(ch)
        half, up = int(math.ceil(w / 2)) + m + 1, max(asc, desc) + m
        at = (half - w / 2 + frac, up - asc)

        def mask(stroke=0.0, dy=0):
            im = Image.new("L", (half * 2, up * 2), 0)
            draw_text(ImageDraw.Draw(im), (at[0], at[1] + dy), ch, f, fill=255, **({"stroke_width": stroke, "stroke_fill": 255} if stroke else {}))
            return im
        ink = mask()
        full = ink.histogram()
        dense = sum(full[128:]) / max(1.0, w * size)          # 筆畫多的字不再加粗，不然會糊成一團
        heavy = size * {"hero": 0.022, "semi": 0.01}.get(role, 0.0) * clamp((0.46 - dense) / 0.16)
        if heavy > 0.05:
            ink = mask(heavy)
        soft = mask(heavy + size / 18, max(1, size // 20)).filter(ImageFilter.GaussianBlur(max(2.0, size / 7))).point(lambda v: v * 150 // 255)
        edge = mask(heavy + max(1.2, size / 24)).filter(ImageFilter.GaussianBlur(0.6)).point(lambda v: v * 190 // 255)
        glow = line = None
        if role != "sub":
            glow = mask(heavy + size / 24).filter(ImageFilter.GaussianBlur(max(3.0, size * 0.17)))
            line = ImageChops.subtract(mask(heavy + max(0.8, size * 0.012)), mask(max(0.0, heavy - 0.2)).filter(ImageFilter.MinFilter(3)))
        return ink, ImageChops.screen(soft, edge), glow, line

    def set_times(self, start, dur, words=None):
        """有逐字時間就用；沒有就照詞的長度分，詞裡面的字唱得比較緊、詞和詞之間留一點空 (比較像人在唱)。"""
        gs, self.start, self.dur = self.glyphs, start, max(0.6, dur)
        done = False
        if words:
            marks, n = [], 0
            for w in words:
                s = "".join(str(w[2]).split())
                if s:
                    marks.append((n, len(s), float(w[0]), max(0.05, float(w[1] or 0.25))))
                    n += len(s)
            if n == sum(len(g.ch) for g in gs):
                i = at = 0
                for g in gs:
                    while i + 1 < len(marks) and at >= marks[i + 1][0]:
                        i += 1
                    o, k, t, d = marks[i]
                    g.t, g.end = t + d * (at - o) / k, t + d * (at - o + len(g.ch)) / k
                    at += len(g.ch)
                done = True
        if not done:
            cnt = [0.0] * len(self.words)
            for g in gs:
                cnt[g.word] += 1.0 if ord(g.ch[0]) >= 0x2e80 else 0.42
            total = sum(c + 0.35 for c in cnt) or 1
            t, sung = start, dur * 0.86  # 跟平穩模式的掃光差不多時間唱完
            first = {}
            for i, c in enumerate(cnt):
                first[i] = (t, sung * c / total)
                t += sung * (c + 0.35) / total
            seen = [0.0] * len(self.words)
            for g in gs:
                a, d = first[g.word]
                u = 1.0 if ord(g.ch[0]) >= 0x2e80 else 0.42
                g.t = a + d * seen[g.word] / max(0.1, cnt[g.word])
                seen[g.word] += u
                g.end = a + d * seen[g.word] / max(0.1, cnt[g.word])
        self.move = min(clamp(self.dur * 0.42, 0.65, 1.8), self.dur * 0.72)
        self.settle = max(0.7, self.move * 0.7)  # 一個字從開始唱到完全不動

    # ───── 狀態 ─────
    def done(self, tt):
        """唱完、動作也差不多收完了 (可以提早換下一句)。"""
        return not self.glyphs or tt >= max(g.end for g in self.glyphs) + 0.12

    def busy(self, tt):
        """有字正在動：要順，用 60 張。只剩框線在飄：30 張就夠。"""
        return any(-0.03 <= tt - g.t < max(self.settle, g.end - g.t + 0.5 if g.end - g.t > 0.55 else 0) + 0.05 for g in self.glyphs)

    def moving(self, tt, enter, playing=True):
        if enter < 0.75:
            return True
        if not playing or not self.glyphs:
            return False
        kind = self.deco[0]
        if kind in ("ghost", "orbit", "arches", "bent"):   # 這幾種圖形會跟著整句慢慢飄
            return tt < self.start + max(self.dur, 0.1) * 1.4 + 0.05 or self.busy(tt)
        t0 = self.start if kind == "rule" else self.hero_box()[4]
        return self.busy(tt) or kind != "none" and -0.03 <= tt - t0 < self.move * 1.3

    # ───── 框線和圖形 ─────
    def plan_deco(self):
        """每句最多一種，跟著主角詞。有的句子什麼都不放，才有呼吸。"""
        r = self.rnd.random()
        if self.shot == "frame":
            return ("trace", self.rnd.randint(0, 3))
        if self.shot == "wide":
            return ("rule", 0)
        if self.shot == "split":
            return ("ghost", 0) if r < 0.6 else ("none", 0)
        return ("orbit", 0) if r < 0.3 else ("arches", 0) if r < 0.5 else ("bent", 0) if r < 0.68 else ("none", 0)

    def hero_box(self):
        gs = [g for g in self.glyphs if g.role == "hero"]
        b = next(b for b in self.boxes if b[2] == "hero")
        s = b[3]
        w = self.width(b[1], s, b[6])
        return b[4], self.asc + b[5] - s * 0.86, b[4] + w, self.asc + b[5] + s * 0.14, (gs[0].t if gs else 0.0), s

    def draw_deco(self, canvas, ox, oy, tt, alpha, all_on):
        kind, var = self.deco
        if kind == "none" or alpha <= 0.02 or not self.glyphs:
            return
        x0, y0, x1, y1, t0, s = self.hero_box()
        age = 9.0 if all_on else tt - t0
        if kind == "rule":
            age = 9.0 if all_on else tt - self.start + 0.1
        if age <= 0:
            return
        p = expo(age / (self.move * 1.25))
        fs = self.fs
        drift = (clamp((tt - self.start) / max(self.dur, 0.1), 0, 1.4) - 0.5) * fs * 0.3  # 圖形整句都在慢慢飄，跟字拉開前後
        q = 3
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        hw, hh = (x1 - x0) / 2, (y1 - y0) / 2
        lw = max(q, round(clamp(fs * 0.035, 1.2, 2.4) * q))
        if kind == "ghost":  # 主角詞放大的空心字，墊在後面
            for g in self.glyphs:
                if g.role != "hero" or not g.line:
                    continue
                a = clamp((9.0 if all_on else tt - g.t) / 0.5)
                put(canvas, g.line, self.accent, ox + cx + (g.x - cx) * 1.75 + drift * 1.4 - fs * 0.12, oy + g.y - s * 0.16,
                    alpha * a * 0.3, 1.62 + 0.05 * p, -0.05)
            return
        pad = clamp(s * 0.2, 6, 20)
        W = int((hw * 2 + pad * 8 + fs * 3))
        H = int((hh * 2 + pad * 6 + fs * 1.0))
        cache = (kind, round(p, 3))
        if getattr(self, "_dk", None) != cache:
            im = Image.new("L", (W * q, H * q), 0)
            d = ImageDraw.Draw(im)
            mx, my = W * q / 2, H * q / 2
            if kind == "trace":
                self.trace(d, mx, my, (hw + pad) * q, (hh + pad * 0.55) * q, p, var, lw, pad * q)
            elif kind == "rule":  # 一條細線從句首畫到句尾，尾巴一個小點
                pass
            elif kind == "orbit":
                r = (hh + pad) * 1.02 * q
                sweep = 360 * p
                d.arc((mx - r, my - r, mx + r, my + r), -90, -90 + sweep, fill=210, width=lw)
                for sx in (-1, 1):
                    r2, c2 = r * 0.7, mx + sx * hw * 0.75 * q
                    d.arc((c2 - r2, my - r2, c2 + r2, my + r2), 90 * sx, 90 * sx + sweep, fill=120, width=max(q, lw // 2))
                ln = (hw + pad * 2.4) * q * p
                d.line((mx - ln, my, mx + ln, my), fill=110, width=max(q, lw // 2))
            elif kind == "arches":
                r = (hh + pad * 0.6) * 0.9 * q
                base = my + (hh + pad * 0.5) * q
                for n, sx in enumerate((-1, 1)):
                    c2 = mx + sx * hw * 0.62 * q
                    for rr, a in ((r, 190 if n else 130), (r * 0.7, 110)):
                        d.arc((c2 - rr, base - rr * 2, c2 + rr, base), 180, 180 + 180 * p, fill=a, width=max(q, lw // 2))
                ln = (hw + pad * 2) * q * p
                d.line((mx - ln, base, mx + ln, base), fill=190, width=lw)
            elif kind == "bent":
                for n in range(5):
                    k = expo(age / self.move - n * 0.06)
                    if k <= 0:
                        continue
                    bx = mx + (n - 2) * hw * 0.55 * q
                    a, b, c = (bx - pad * 1.6 * q, my - (hh + pad) * q), (bx, my - pad * 0.3 * q), (bx - pad * 0.2 * q, my + (hh + pad * 0.6) * q)
                    d.line((a, (a[0] + (b[0] - a[0]) * min(1, k * 2), a[1] + (b[1] - a[1]) * min(1, k * 2))), fill=120, width=max(q, lw // 2))
                    if k > 0.5:
                        j = k * 2 - 1
                        d.line((b, (b[0] + (c[0] - b[0]) * j, b[1] + (c[1] - b[1]) * j)), fill=120, width=max(q, lw // 2))
            self._dm = im.resize((W, H), Image.BOX)
            self._ds = self._dm.filter(ImageFilter.GaussianBlur(1.4)).point(lambda v: min(255, int(v * 1.5)))
            self._dk = cache
        if kind == "rule":
            y = oy + self.asc + fs * 0.24
            a, b = ox - fs * 0.02, ox + self.w
            e = a + (b - a) * p
            r = max(2, round(fs * 0.055))
            box = (int(a) - 6, int(y) - r - 5, int(b) + 8 + r, int(y) + r + 6)
            im = Image.new("L", ((box[2] - box[0]) * q, (box[3] - box[1]) * q), 0)
            d = ImageDraw.Draw(im)
            Y = (y - box[1]) * q
            d.line(((a - box[0]) * q, Y, (e - box[0]) * q, Y), fill=120, width=max(q, lw // 2))
            k = r * q * elastic(clamp(age / 0.7))
            d.polygon(((e - box[0]) * q, Y - k, (e - box[0]) * q + k, Y, (e - box[0]) * q, Y + k, (e - box[0]) * q - k, Y), fill=235)
            m = im.resize((box[2] - box[0], box[3] - box[1]), Image.BOX)
            c = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
            put(canvas, m, DARK, c[0], c[1] + 1, alpha * 0.55)
            put(canvas, m, INK, *c, alpha * 0.8)
            return
        dx = 0 if kind == "trace" else drift
        put(canvas, self._ds, DARK, ox + cx + dx, oy + cy + 0.5, alpha * 0.6)
        put(canvas, self._dm, INK if kind == "trace" else tuple(int(c * 0.6 + 102) for c in self.accent), ox + cx + dx, oy + cy,
            alpha * (0.95 if kind == "trace" else 0.72))

    @staticmethod
    def trace(d, mx, my, hw, hh, p, var, lw, pad):
        """框住主角詞：四個邊順時針一段一段描出來 (故意不接起來)，角落的小記號再彈出來。"""
        cs = [(-hw, -hh, -1, -1), (hw, -hh, 1, -1), (hw, hh, 1, 1), (-hw, hh, -1, 1)]
        gap = min(hw, hh) * (0.42 if var == 1 else 0.3)
        for i in range(4):
            k = clamp((p - i * 0.2) / 0.4)
            if k <= 0:
                continue
            a, b = cs[i], cs[(i + 1) % 4]
            ux = (b[0] > a[0]) - (b[0] < a[0])
            uy = (b[1] > a[1]) - (b[1] < a[1])
            sx, sy, ex, ey = a[0] + ux * gap, a[1] + uy * gap, b[0] - ux * gap, b[1] - uy * gap
            L = math.hypot(ex - sx, ey - sy)
            if var == 3:
                dash = pad * 0.55
                o = 0.0
                while o + dash <= L * k:
                    d.line((mx + sx + ux * o, my + sy + uy * o, mx + sx + ux * (o + dash), my + sy + uy * (o + dash)), fill=205, width=lw)
                    o += dash * 1.7
            else:
                d.line((mx + sx, my + sy, mx + sx + (ex - sx) * k, my + sy + (ey - sy) * k), fill=205, width=lw)
        for i, (x, y, sx, sy) in enumerate(cs):
            k = elastic(clamp((p - 0.35 - i * 0.14) / 0.3))
            if k <= 0.02:
                continue
            x, y = mx + x, my + y
            if var in (0, 2):
                arm = pad * (0.8 if var == 0 else 0.95) * k
                d.line((x + sx * arm, y, x, y), fill=230, width=lw)
                d.line((x, y, x, y + sy * arm), fill=230, width=lw)
            elif var == 1:
                r = pad * 0.42
                for ax, ay in ((-r, 0), (r, 0), (0, -r), (0, r)):
                    e = r * 0.6 * k
                    d.ellipse((x + ax - e, y + ay - e, x + ax + e, y + ay + e), fill=215)
            else:
                e = pad * 0.55 * k
                d.polygon((x + sx * e, y + sy * e, x + sx * e * 0.1 + sy * e * 0.5, y + sy * e * 0.1 - sx * e * 0.5,
                           x + sx * e * 0.1 - sy * e * 0.5, y + sy * e * 0.1 + sx * e * 0.5), fill=215)

    # ───── 畫 ─────
    def draw(self, canvas, x, y, tt, enter, leave=None, all_on=False):
        if leave is not None:
            self.draw_cut(canvas, x, y, tt, leave, all_on)
            return
        k_in = expo(enter / 0.5)
        self.draw_deco(canvas, x, y, tt, k_in, all_on)
        still, live = [], []
        for g in self.glyphs:
            age = 9.0 if all_on else tt - g.t
            hold = g.end - g.t > 0.55 and 0 < age < g.end - g.t + 0.5   # 拉長音：字跟著慢慢撐開
            (live if enter < 0.62 and age < self.settle or -0.001 < age < self.settle or hold else still).append((g, age))
        key = tuple((id(g), age > 0) for g, age in still)
        if self.key != (key, x, y, canvas.size):     # 不動的字疊成一張，不用每格重畫
            self.layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
            self.paint(self.layer, x, y, still, enter, 1.0)
            self.key = (key, x, y, canvas.size)
        if still:
            canvas.alpha_composite(self.layer)
        if live:
            self.paint(canvas, x, y, live, enter, 1.0)

    def paint(self, canvas, x, y, items, enter, alpha):
        fs, poses = self.fs, []
        for g, age in items:
            wait = expo((enter - 0.05 - 0.035 * g.word) / 0.42)     # 整句先淡淡出現 (一個詞接一個詞)
            p = expo(age / self.move) if age > 0 else 0.0
            off = 1 - p
            px = x + g.x + g.enter[0] * fs * off
            py = y + g.y + (g.enter[1] * fs + g.side * g.size * 0.2) * off
            sc = 0.84 + 0.16 * p
            d = g.end - g.t
            if d > 0.55 and age > 0:                 # 拉長音
                sw = math.sin(math.pi * clamp(age / (d + 0.5)) ** 0.8)
                sc *= 1 + 0.07 * sw * clamp(d / 1.5)
            poses.append((g, age, wait, p, px, py, sc, g.side * (0.055 if g.role != "sub" else 0.035) * off))
        for g, age, wait, p, px, py, sc, rot in poses:
            pre = wait * (1 - clamp(p * 2.4))
            put(canvas, g.shadow, DARK, x + g.x, y + g.y + (1 - wait) * fs * 0.16, alpha * pre * 0.72)
            if age > 0:
                soft(canvas, g.shadow, DARK, px, py, alpha * (0.16 + 0.84 * p), sc, rot, p)
        for g, age, wait, p, px, py, sc, rot in poses:
            if age > 0 and g.glow:
                hit = max(0.0, 1 - age / 0.7) ** 2
                soft(canvas, g.glow, self.accent, px, py, alpha * p * ((0.16 if g.role == "hero" else 0.0) + 0.5 * hit), sc, rot, p)
            if g.role == "semi" and 0 < age < 0.5:   # 配角：空心殘影往上帶一下就消失
                q = age / 0.5
                env = q / 0.2 if q < 0.2 else (1 - (q - 0.2) / 0.8) ** 2
                go = (1 - (1 - q) ** 3) * g.size * 0.6
                put(canvas, g.line, self.accent, px, py - go, alpha * env * 0.5, sc, rot)
                put(canvas, g.line, self.accent, px, py - go * 1.7, alpha * env * 0.26, sc, rot)
        for g, age, wait, p, px, py, sc, rot in poses:
            pre = wait * (1 - clamp(p * 2.4))
            put(canvas, g.ink, (190, 194, 206), x + g.x, y + g.y + (1 - wait) * fs * 0.16, alpha * pre * 0.8)
            if age <= 0:
                continue
            a = alpha * (0.16 + 0.84 * p)
            ca = g.size * (0.05 if g.role == "hero" else 0.022) * (1 - 0.8 * inout(p))   # 很細的色散，最後只留一絲
            fringe = clamp((ca - 0.5) / 0.35)
            if fringe > 0.02:
                put(canvas, g.ink, (0, 236, 255), px - ca, py + ca * 0.5, a * 0.6 * fringe, sc, rot)
                put(canvas, g.ink, (255, 30, 90), px + ca, py - ca * 0.5, a * 0.6 * fringe, sc, rot)
            put(canvas, g.ink, INK, px, py, a, sc, rot)

    def draw_cut(self, canvas, x, y, tt, leave, all_on):
        """換句像剪接：模糊帶過 / 橫向錯位 / 往上淡出，輪流用。"""
        q = clamp(leave / LEAVE)
        if q >= 1:
            return
        if self.snap is None:
            self.snap = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
            self.draw(self.snap, x, y, tt, 9.0, all_on=all_on)
        im, e = self.snap, inout(q)
        if self.cut == "blur":
            im = im.convert("RGBa").filter(ImageFilter.GaussianBlur(0.4 + e * self.fs * 0.22)).convert("RGBA")
        elif self.cut == "glitch":
            rnd = random.Random(f"{self.text}{int(q * 9)}")
            out, yy = Image.new("RGBA", im.size, (0, 0, 0, 0)), 0
            while yy < im.height:
                h = max(2, int(self.fs * (0.05 + 0.22 * rnd.random())))
                dx = int((rnd.random() - 0.5) * self.fs * 1.5 * e * (1 if rnd.random() < 0.7 else 0))
                out.paste(im.crop((0, yy, im.width, min(im.height, yy + h))), (dx, yy))
                yy += h
            im = out
        else:
            out = Image.new("RGBA", im.size, (0, 0, 0, 0))
            out.paste(im, (0, -int(self.fs * 0.34 * e)))
            im = out
        a = 1 - e if self.cut != "glitch" else 1 - clamp((q - 0.5) / 0.5)
        if a < 0.996:
            im = im.copy()
            im.putalpha(ImageChops.multiply(im.getchannel("A"), Image.new("L", im.size, int(255 * a))))
        canvas.alpha_composite(im)
