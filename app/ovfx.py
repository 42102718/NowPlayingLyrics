"""
浮動歌詞的「舞台動畫」：把主句拆成一個一個字，每個字自己有進場、唱到、退場的動作。

  show   演出：唱到的字蹦出來，帶彩色殘影和光暈；重點字比較大，旁邊有細框和小圖形
  fly    飛入：字從四面八方飛進來排好，換句時往外散開
  bounce 彈跳：唱到的字跳一下
  neon   霓虹：沒通電的燈管字，唱到的字亮起來
  spark  煙火：唱到的字噴出小火花

原則：整句一換上來就看得到 (才來得及跟著唱)，排好之後每個字的位置固定，動作只在唱到的那一下。
所有動作都由「歌曲時間」和「換句後過了多久」直接算出來，不記狀態，所以拖動進度、暫停都不會亂。
"""
import math
import random
import unicodedata

from PIL import Image, ImageChops, ImageDraw, ImageFilter

NAMES = ("show", "fly", "bounce", "neon", "spark")
HEAD = 0.95   # 主句上方多留多少空間給動作 (字高的倍數)
ENTER = 0.55  # 進場秒數
LEAVE = 0.26  # 退場秒數


def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def out3(x):
    return 1 - (1 - clamp(x)) ** 3


def back(x, s=1.7):  # 衝過頭一點再回來
    x = clamp(x) - 1
    return 1 + (s + 1) * x ** 3 + s * x ** 2


def usable(text):
    """由右往左寫、字母會連在一起的文字 (阿拉伯文…) 拆開會壞掉，用原本的畫法。"""
    return not any(unicodedata.bidirectional(c) in ("R", "AL") or "\u0900" <= c <= "\u0dff" or "\u0e00" <= c <= "\u0eff"
                   for c in text)


def split(text):
    """拆成一個一個字；附加符號、表情符號的組合跟著前一個字。"""
    out = []
    for c in text:
        if out and (unicodedata.category(c).startswith("M") or c == "\u200d" or out[-1].endswith("\u200d")
                    or "\U0001F3FB" <= c <= "\U0001F3FF"):
            out[-1] += c
        else:
            out.append(c)
    return out


def tint(mask, color, k=1.0):
    im = Image.new("RGBA", mask.size, tuple(color[:3]) + (0,))
    im.putalpha(mask if k >= 0.996 else ImageChops.multiply(mask, Image.new("L", mask.size, int(k * 255))))
    return im


def put(canvas, mask, color, cx, cy, k=1.0, scale=1.0, rot=0.0):
    """把一張遮罩上色後，以 (cx, cy) 為中心畫上去；位置算到小數，慢慢動的時候不會一格一格跳。"""
    if k <= 0.012 or scale <= 0.02:
        return
    w, h = mask.size
    x, y = cx - w / 2, cy - h / 2
    if scale == 1.0 and rot == 0.0 and abs(x - round(x)) < 0.02 and abs(y - round(y)) < 0.02:
        px, py, m = round(x), round(y), mask
    else:
        c, s = math.cos(rot), math.sin(rot)
        nw = int((abs(w * c) + abs(h * s)) * scale) + 3
        nh = int((abs(w * s) + abs(h * c)) * scale) + 3
        px, py = math.floor(cx - nw / 2), math.floor(cy - nh / 2)
        ox, oy = cx - px, cy - py
        a, b = c / scale, s / scale
        m = mask.transform((nw, nh), Image.AFFINE, (a, b, w / 2 - a * ox - b * oy, -b, a, h / 2 + b * ox - a * oy), Image.BILINEAR)
    x0, y0 = max(0, -px), max(0, -py)
    x1, y1 = min(m.width, canvas.width - px), min(m.height, canvas.height - py)
    if x1 <= x0 or y1 <= y0:
        return
    if (x0, y0, x1, y1) != (0, 0, m.width, m.height):
        m = m.crop((x0, y0, x1, y1))
    canvas.alpha_composite(tint(m, color, k), (px + x0, py + y0))


_dots = {}


def dot(r):
    """柔邊小圓點 (火花)。"""
    r = max(1, int(r))
    if r not in _dots:
        n = r * 2 + 3
        im = Image.new("L", (n * 4, n * 4), 0)
        ImageDraw.Draw(im).ellipse((6, 6, n * 4 - 7, n * 4 - 7), fill=255)
        _dots[r] = im.resize((n, n), Image.LANCZOS)
    return _dots[r]


_shapes = {}


def shape(kind, size):
    """演出用的小圖形：四角星、圓圈、十字、方塊、三角形。回傳 (圖形, 影子)。"""
    key = (kind, size)
    if key not in _shapes:
        q, n = 4, size + 8
        im = Image.new("L", (n * q, n * q), 0)
        d = ImageDraw.Draw(im)
        c, r = n * q / 2, size * q / 2
        lw = max(q, int(size * q * 0.09))
        if kind == "star":
            d.polygon([(c + (r if i % 2 == 0 else r * 0.3) * math.sin(i * math.pi / 4),
                        c - (r if i % 2 == 0 else r * 0.3) * math.cos(i * math.pi / 4)) for i in range(8)], fill=255)
        elif kind == "ring":
            d.ellipse((c - r, c - r, c + r, c + r), outline=255, width=lw)
        elif kind == "plus":
            d.rectangle((c - r * .8, c - lw / 2, c + r * .8, c + lw / 2), fill=255)
            d.rectangle((c - lw / 2, c - r * .8, c + lw / 2, c + r * .8), fill=255)
        elif kind == "box":
            r *= 0.62
            d.rectangle((c - r, c - r, c + r, c + r), fill=255)
        else:
            d.polygon([(c + r * .8 * math.sin(i * math.tau / 3), c - r * .8 * math.cos(i * math.tau / 3)) for i in range(3)], outline=255, width=lw)
        m = im.resize((n, n), Image.LANCZOS)
        _shapes[key] = m, m.filter(ImageFilter.GaussianBlur(1.6)).point(lambda v: min(255, v * 2))
    return _shapes[key]


class Unit:
    __slots__ = ("ch", "x", "y", "w", "size", "big", "t", "ink", "shadow", "glow", "halo", "rnd")


class FxLine:
    """一句主歌詞。x、y 都相對於這一句的左上角；h 跟原本的一行一樣高，重點字往上長。"""

    def __init__(self, kind, text, size, max_w, pick_font, color, white, seed=0):
        self.kind, self.text = kind, text
        self.color = color                      # 專輯色 (設定成白色時就是白)
        self.lit = (255, 255, 255) if kind in ("show", "neon") else color
        self.glow_c = (190, 205, 255) if white or min(color) > 250 else color
        self.off = tuple(int(c * 0.42 + 96 * 0.58) for c in color)  # 沒通電的燈管
        chars = split(text)
        rnd = random.Random(f"{seed}|{text}")
        big = self.pick_big(chars, rnd) if kind == "show" else set()
        for _ in range(4):  # 太長就縮小到放得下
            w, units = self.arrange(chars, big, size, pick_font)
            if w <= max_w or size <= 12:
                break
            size = max(12, min(size - 1, int(size * max_w / w)))
        self.size, self.w, self.units = size, int(w) + 2, units
        asc, desc = pick_font(text or " ", size).getmetrics()
        self.asc, self.h = asc, asc + desc
        cache = {}
        for u in units:
            u.y = asc
            u.rnd = [rnd.random() for _ in range(6)]
            # 位置取整數、零頭畫進字裡 (分四格)：字距一樣準，靜止時直接貼上，清楚又省
            u.x, frac = math.floor(u.x), round((u.x - math.floor(u.x)) * 4) / 4
            k = (u.ch, u.size, frac)
            if k not in cache:
                cache[k] = self.sprites(u.ch, u.size, pick_font, frac)
            u.ink, u.shadow, u.glow, u.halo = cache[k]
        self.deco = rnd.random()
        self.orn, last = [], -9                 # 哪幾個重點字會蹦出小圖形
        for i, u in enumerate(units):
            if u.big and i - last >= (6 if i and units[i - 1].big else 2):
                self.orn.append(u)
                last = i

    @staticmethod
    def pick_big(chars, rnd):
        """挑幾個字放大：中日韓一次挑 1～2 個字，英文整個單字一起。"""
        words, cur = [], []
        for i, c in enumerate(chars):
            if c.isspace():
                cur = []
            elif ord(c[0]) >= 0x2e80:
                words.append([i])
                cur = []
            else:
                if not cur:
                    words.append(cur)
                cur.append(i)
        words = [w for w in words if len(w) > 2 or ord(chars[w[0]][0]) >= 0x2e80]
        out, i = set(), rnd.randint(0, 2)
        while i < len(words):
            out.update(words[i])
            if ord(chars[words[i][0]][0]) >= 0x2e80 and i + 1 < len(words) and rnd.random() < 0.5 and words[i + 1][0] == words[i][0] + 1:
                i += 1
                out.update(words[i])
            i += rnd.randint(3, 5)
        return out

    @staticmethod
    def arrange(chars, big, size, pick_font):
        """同一種大小的連續字一起量寬度 (英文字母的間距才會對)。"""
        units, x, i = [], 0.0, 0
        while i < len(chars):
            j = i
            while j < len(chars) and (j in big) == (i in big):
                j += 1
            sz = int(size * (1.24 if i in big else 1.0))
            run = ""
            for k in range(i, j):
                f0 = pick_font(run, sz).getlength(run) if run else 0.0
                run += chars[k]
                f1 = pick_font(run, sz).getlength(run)
                if not chars[k].isspace():
                    u = Unit()
                    u.ch, u.size, u.big, u.t = chars[k], sz, i in big, 0.0
                    u.w = f1 - f0
                    u.x = x + f0 + u.w / 2
                    units.append(u)
            x += pick_font(run, sz).getlength(run)
            i = j
        return x, units

    def sprites(self, ch, size, pick_font, frac=0.0):
        """這個字的各層遮罩：字、影子、光暈 (窄 / 寬)。中心 = 字寬的一半、基線。"""
        from overlay import draw_text
        f = pick_font(ch, size)
        asc, desc = f.getmetrics()
        m = max(8, int(size * 0.62))
        w = f.getlength(ch)
        half = int(math.ceil(w / 2)) + m + 1
        up = max(asc, desc) + m
        W, H = half * 2, up * 2
        at = (half - w / 2 + frac, up - asc)

        def mask(dy=0, stroke=0.0):
            im = Image.new("L", (W, H), 0)
            draw_text(ImageDraw.Draw(im), (at[0], at[1] + dy), ch, f, fill=255, **({"stroke_width": stroke, "stroke_fill": 255} if stroke else {}))
            return im
        ink = mask()
        soft = mask(max(1, size // 18), max(1, size // 16)).filter(ImageFilter.GaussianBlur(max(2.0, size / 7))).point(lambda v: v * 150 // 255)
        ol = mask(0, max(1.35, size / 21)).filter(ImageFilter.GaussianBlur(0.6)).point(lambda v: v * 205 // 255)
        shadow = ImageChops.screen(soft, ol)
        glow = halo = None
        if self.kind in ("show", "neon", "spark"):
            glow = mask(0, max(1, size / 18)).filter(ImageFilter.GaussianBlur(size / 11)).point(lambda v: v * 200 // 255)
            halo = mask(0, max(1, size / 9)).filter(ImageFilter.GaussianBlur(size / 4.6)).point(lambda v: v * 165 // 255)
        return ink, shadow, glow, halo

    def set_times(self, start, dur, words=None):
        """每個字什麼時候唱到：有逐字時間就用，沒有就照寬度平均分 (跟原本的掃光一樣快)。"""
        if words:
            marks, n = [], 0
            for w in words:
                s = "".join(str(w[2]).split())
                if s:
                    marks.append((n, len(s), float(w[0]), max(0.05, float(w[1] or 0.25))))
                    n += len(s)
            if n == sum(len(u.ch) for u in self.units):
                i = at = 0
                for u in self.units:
                    while i + 1 < len(marks) and at >= marks[i + 1][0]:
                        i += 1
                    o, k, t, d = marks[i]
                    u.t = t + d * (at - o) / k
                    at += len(u.ch)
                return
        span = self.w + self.size * 1.4
        for u in self.units:
            u.t = start + dur * max(0.0, u.x - u.w / 2 + self.size * 0.35) / span

    # ───── 畫 ─────
    def moving(self, tt, enter, playing=True):
        """現在有沒有東西在動 (沒有就不用重畫)。"""
        tail = {"show": 0.6, "spark": 1.0, "neon": 0.35, "bounce": 0.6, "fly": 0.35}[self.kind]
        return enter < ENTER + 0.3 or playing and (any(-0.02 <= tt - u.t < tail for u in self.units) or any(0 <= tt - u.t < 1.75 for u in self.orn))

    def draw(self, canvas, x, y, tt, enter, leave=None, all_on=False):
        """(x, y) = 這一句的左上角；enter = 換上來幾秒了；leave = 開始退場幾秒了。"""
        fs, kind = self.size, self.kind
        q = clamp(leave / LEAVE) if leave is not None else 0.0
        if q >= 1:
            return
        n = max(1, len(self.units))
        rows = []
        for i, u in enumerate(self.units):
            age = 9.0 if all_on else tt - u.t        # 唱到之後幾秒 (負的 = 還沒)
            lit = clamp(age / 0.12) if age > 0 else 0.0
            cx, cy = x + u.x, y + u.y
            a, sc, rot, dx, dy = 1.0, 1.0, 0.0, 0.0, 0.0
            r = u.rnd
            e = enter - 0.07 - 0.18 * i / n          # 進場：等上一句讓開，前面的字先到
            if kind == "fly":
                p = back(e / 0.42, 1.2)
                ang = r[0] * math.tau
                far = (1 - p) * fs * (0.9 + r[1] * 1.5)
                dx, dy = math.cos(ang) * far * 1.5, math.sin(ang) * far * 0.75
                rot, sc = (1 - p) * (r[2] - 0.5) * 2.6, 1 + (1 - p) * 0.75
                a = clamp(e / 0.22)
                if 0 < age < 0.3:
                    sc *= 1 + 0.12 * math.sin(math.pi * age / 0.3)
                if q:
                    g = q * q
                    dx, dy = -math.cos(ang) * fs * 1.7 * g, -fs * (0.5 + 0.7 * r[4]) * g
                    rot, sc = (0.5 - r[2]) * 1.8 * g, 1 - 0.45 * g
            elif kind == "bounce":
                p = back(e / 0.36, 1.5)
                dy, a = (1 - p) * fs * 0.55, clamp(e / 0.2)
                if 0 < age < 0.52:
                    k = age / 0.52
                    up = math.sin(math.pi * min(1, k / 0.68)) if k < 0.68 else -0.12 * math.sin(math.pi * (k - 0.68) / 0.32)
                    dy -= fs * 0.36 * up
                    sc = 1 + 0.13 * max(0, up)
                if q:
                    dy, sc = -fs * 0.95 * q, 1 - 0.2 * q
            elif kind == "neon":
                a = 1.0 if enter > 0.6 else clamp((enter - 0.12) / 0.08) * (0.25 if any(lo <= enter - 0.12 - r[3] * 0.09 < hi for lo, hi in ((0.06, 0.11), (0.17, 0.21), (0.27, 0.36))) else 1.0)
            elif kind == "show":
                p = out3(e / 0.36)
                dy, a = (1 - p) * fs * (0.62 if i % 2 else 0.3), clamp(e / 0.2)
                if 0 <= age < 0.34:                  # 唱到：從大到小砸下來
                    sc = 1 + 0.42 * (1 - out3(age / 0.34))
                    rot = (r[2] - 0.5) * 0.34 * (1 - out3(age / 0.34))
                if q:
                    dx, dy = (u.x / max(1, self.w) - 0.5) * fs * 1.2 * q, -fs * (0.55 + 0.5 * r[1]) * q
                    sc = 1 + 0.12 * q
            else:
                p = out3(e / 0.4)
                dy, a = (1 - p) * fs * 0.45, clamp(e / 0.25)
                if 0 < age < 0.3:
                    sc = 1 + 0.16 * math.sin(math.pi * age / 0.3)
                if q:
                    dy = -fs * 0.8 * q
            a *= (1 - q) ** 1.8
            rows.append((u, cx + dx, cy + dy, a, sc, rot, lit, age))

        flash = lambda age, d: (1 - clamp(age / d)) if age >= 0 else 0.0
        if kind == "show":
            self.draw_deco(canvas, x, y, tt, enter, q, all_on)
        # 一層一層畫 (先全部影子、再全部光暈、最後字)，旁邊字的影子才不會蓋到前一個字
        for u, cx, cy, a, sc, rot, lit, age in rows:
            put(canvas, u.shadow, (8, 8, 14), cx, cy, a, sc, rot)
        if kind in ("show", "neon", "spark"):
            wide, near = {"show": (0.5, 0.75), "neon": (1.0, 1.0), "spark": (0.0, 0.35)}[kind]
            for u, cx, cy, a, sc, rot, lit, age in rows:
                if lit > 0:
                    f = flash(age, 0.55)
                    put(canvas, u.halo, self.glow_c, cx, cy, a * lit * min(1, wide + 0.5 * f), sc, rot)
                    put(canvas, u.glow, self.glow_c, cx, cy, a * lit * min(1, near + 0.4 * f), sc, rot)
        if kind == "spark":
            self.draw_sparks(canvas, rows, q)
        for u, cx, cy, a, sc, rot, lit, age in rows:
            if kind == "show" and 0 <= age < 0.3:    # 彩色殘影：紅往左、青往右，很快合在一起
                f = (1 - age / 0.3) ** 1.5
                put(canvas, u.ink, (255, 70, 110), cx - fs * 0.11 * f, cy, a * 0.85 * f, sc, rot)
                put(canvas, u.ink, (60, 235, 255), cx + fs * 0.11 * f, cy, a * 0.85 * f, sc, rot)
            put(canvas, u.ink, self.off if kind == "neon" else UNSUNG, cx, cy, a if lit < 1 else 0.0, sc, rot)
            put(canvas, u.ink, self.lit, cx, cy, a * lit, sc, rot)

    def draw_deco(self, canvas, x, y, tt, enter, q, all_on):
        """演出的細框和小圖形。都畫在字的後面，亮度壓低，不跟字搶。"""
        fs = self.size
        k = out3((enter - 0.05) / 0.5)
        a = 0.62 * k * (1 - q)
        x0, x1 = x - fs * 0.22, x + self.w + fs * 0.22
        y0, y1 = y - fs * 0.16, y + self.h + fs * 0.0
        x0, x1 = max(2, x0), min(canvas.width - 3, x1)
        if a > 0.02 and x1 > x0:
            ln = fs * (0.3 + 0.35 * k)
            lw = max(1, round(fs / 26))
            box = (int(x0) - 3, int(y0) - 3, int(x1) + 4, int(y1) + 4)
            m = Image.new("L", (box[2] - box[0], box[3] - box[1]), 0)
            d = ImageDraw.Draw(m)
            L, T, R, B = x0 - box[0], y0 - box[1], x1 - box[0], y1 - box[1]
            flip = self.deco < 0.5                   # 只畫對角的兩個角，不要整個框住
            for cx, cy, sx, sy in ((L, T, 1, 1), (R, B, -1, -1)) if flip else ((R, T, -1, 1), (L, B, 1, -1)):
                d.line((cx, cy, cx + sx * ln, cy), fill=255, width=lw)
                d.line((cx, cy, cx, cy + sy * ln * 0.7), fill=255, width=lw)
            # 長細線：從角落往另一邊畫過去
            far = (R - L) * 0.55 * k
            if flip:
                d.line((L + ln * 1.35, T, L + ln * 1.35 + far, T), fill=105, width=lw)
            else:
                d.line((R - ln * 1.35, T, R - ln * 1.35 - far, T), fill=105, width=lw)
            c = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
            put(canvas, m, (8, 8, 14), c[0] + 1, c[1] + 1, a * 0.7)
            put(canvas, m, (255, 255, 255), *c, a)
        if all_on:
            return
        for u in self.orn:                           # 重點字唱到時，上面蹦出一個小圖形
            age, r = tt - u.t, u.rnd
            if not 0 <= age < 1.7:
                continue
            p = back(age / 0.35, 2.2)
            kind = ("star", "star", "ring", "plus", "box", "tri")[int(r[4] * 6)]
            m, sh = shape(kind, max(9, int(fs * (0.4 + 0.2 * r[5]))))
            cx = clamp(x + u.x + (r[0] - 0.35) * fs * 1.1, m.width / 2, canvas.width - m.width / 2)
            cy = y - fs * (0.2 + 0.2 * r[1]) - age * fs * 0.06
            al = clamp((1.7 - age) / 0.7) * (1 - q)
            put(canvas, sh, (8, 8, 14), cx, cy, al * 0.5, max(0.03, p), r[2] * 1.2 + age * 0.5)
            put(canvas, m, self.glow_c if kind != "star" else (255, 255, 255), cx, cy, al * 0.95, max(0.03, p), r[2] * 1.2 + age * 0.5)

    def draw_sparks(self, canvas, rows, q):
        fs = self.size
        pale = tuple(int(c * 0.35 + 255 * 0.65) for c in self.glow_c)
        for i, (u, cx, cy, a, sc, rot, lit, age) in enumerate(rows):
            if not 0 <= age < 0.95:
                continue
            rnd = random.Random(int(u.rnd[0] * 1e9))
            for j in range(14):
                life = 0.5 + rnd.random() * 0.45
                ang = -math.pi / 2 + (rnd.random() - 0.5) * 2.5
                v = fs * (2.0 + rnd.random() * 2.6)
                r0, pick = rnd.random(), rnd.random()
                if age >= life:
                    continue
                t = age
                drag = (1 - math.exp(-3.2 * t)) / 3.2
                px = cx + math.cos(ang) * v * drag * 1.25
                py = cy - self.asc * 0.8 + math.sin(ang) * v * drag + fs * 1.15 * t * t
                k = (1 - t / life) ** 0.8 * (1 - q)
                size = fs * (0.05 + 0.055 * r0)
                col = (255, 255, 255) if pick < 0.3 else pale if pick < 0.65 else self.glow_c
                d = dot(max(1, size))
                put(canvas, d, (8, 8, 14), px + 0.6, py + 0.8, k * 0.45, 1.25)
                put(canvas, d, col, px, py, k, 0.7 + 0.5 * (1 - t / life))


UNSUNG = (198, 201, 211)
