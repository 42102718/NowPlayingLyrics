"""每首歌各自的「歌詞對齊」：唱到某一句開始時按一下，整首歌詞跟著那一刻對齊，下次播這首自動套用。

時間換算：顯示用的時間 = a × 原本的時間 + b
  - b：整首提早 / 延後 (伴奏前面多了片頭、別的版本前奏比較長…)
  - a：速度 (伴奏改速、翻奏比原曲快一點)。只有在歌曲前後兩段都按過 (相隔 30 秒以上) 才會算，平常是 1
按好幾次：每一次都是一個「這句其實在這時候開始」的點，用全部的點一起算 (按歪一次不會整個跑掉)；
跟其他點對不上的舊點會丟掉 (以最新按的為準)。
記住的時候連同歌詞版本 (來源、句數、第一句時間) 一起記：換了別的歌詞版本，舊的對齊就不套用。
"""
import json
import statistics
import threading
from pathlib import Path

REACT = 0.15    # 聽到才按，手通常慢一點點：往前補 0.15 秒
MAX_PTS = 6     # 一首歌最多記幾個點
TOL = 0.8       # 點跟整體算出來的差超過這麼多秒：當成按錯 / 已經過時，丟掉最舊的
SPAN = 30       # 兩個點相隔這麼多秒以上才算速度
A_MIN, A_MAX = 0.9, 1.1
PRIOR = 0.5   # 見 resolve()
MAX_JUMP = 30  # 一次要移超過這麼多秒：多半是點錯句子，不改


def sung(lines):
    """有字的句子 (跳過間奏的空白行)：回傳 [(index, 時間)]。"""
    return [(i, l["t"]) for i, l in enumerate(lines or [])
            if l.get("t") is not None and (l.get("text") or "").strip()]


def signature(lyr, raw_lines):
    s = sung(raw_lines)
    first = round(s[0][1], 1) if s else 0
    return f"{lyr.get('source') or ''}|{len(s)}|{first}"


def transform(lines, a, b, a0=1.0, b0=0.0):
    """原本套用 (a0, b0) 的歌詞改成套用 (a, b)：直接改每一句 (呼叫的人要先確定這些句子是自己的、不是快取裡的)。"""
    if (a, b) == (a0, b0):
        return lines
    for n in lines:
        if n.get("t") is not None:
            raw = (n["t"] - b0) / a0
            n["t"] = round(a * raw + b, 3)
        if n.get("w"):
            n["w"] = [[round(a * ((w[0] - b0) / a0) + b, 3), w[1] * a / a0, w[2]] for w in n["w"]]
    return lines


def own(lyr):
    """歌詞的句子跟快取共用：要改時間前先複製一份 (翻譯已經寫進去的會一起帶過來)。"""
    if not lyr["align"].get("own"):
        lyr["lines"] = [dict(l) for l in lyr["lines"]]
        lyr["align"]["own"] = True


def wmedian(vals):
    """加權中位數 (越後面的越重：以最新按的為準，但舊的點還是幫忙抵銷手抖)。"""
    vs = sorted((v, k + 1) for k, v in enumerate(vals))
    half, acc = sum(w for _, w in vs) / 2, 0
    for v, w in vs:
        acc += w
        if acc >= half:
            return v
    return vs[-1][0]


def fit(pts):
    """pts = [[原本的時間, 應該的時間, 是不是指定的句子], ...] (舊 → 新)。回傳 (a, b, 用到的點)。"""
    pts = list(pts)
    while True:
        a, b = 1.0, wmedian([p[1] - p[0] for p in pts])
        xs = [p[0] for p in pts]
        if len(pts) >= 2 and max(xs) - min(xs) >= SPAN:
            n = len(pts)
            mx, my = sum(xs) / n, sum(p[1] for p in pts) / n
            sxx = sum((x - mx) ** 2 for x in xs)
            sxy = sum((p[0] - mx) * (p[1] - my) for p in pts)
            a = min(A_MAX, max(A_MIN, sxy / sxx))
            if abs(a - 1) < 0.004:  # 差不到 0.4%：當成速度一樣 (多半是按的誤差)
                a = 1.0
            b = wmedian([p[1] - a * p[0] for p in pts])
        worst = max(abs(a * p[0] + b - p[1]) for p in pts)
        if worst <= TOL or len(pts) == 1:
            return a, b, pts
        pts = pts[1:]  # 對不上：丟掉最舊的，以最新按的為準


def resolve(pts, starts, a, b):
    """沒指定是哪一句的點：重新決定各自是哪一句。
    每個點都可能是附近任何一句的開頭；挑「讓所有點最一致」的整體偏移 (新按的比較重)，再照它配句子。
    偏差剛好半句左右時，只按一下分不出來；多按幾下 (句子間隔不會都一樣) 就分得出來。"""
    if all(p[2] for p in pts):
        return pts
    cands = set()
    for p in pts:
        if p[2]:
            cands.add(round(p[1] - a * p[0], 3))
        else:
            cands.update(round(p[1] - a * x, 3) for x in starts if abs(p[1] - (a * x + b)) < 15)

    new = pts[-1]
    local = None if new[2] else min(starts, key=lambda x: abs(new[1] - (a * x + b)))  # 最新這一下照現在的畫面最近的那句

    def cost(c):
        tot = 0.0
        for k, p in enumerate(pts):
            r = abs(p[1] - (a * p[0] + c)) if p[2] else min(abs(p[1] - (a * x + c)) for x in starts)
            tot += (k + 1) * min(r, 1.0)
        if local is not None and min(starts, key=lambda x: abs(new[1] - (a * x + c))) != local:
            tot += PRIOR  # 要推翻「最新這一下就是眼前最近的那句」：要夠多其他點支持
        return tot
    best = min(cands, key=lambda c: (round(cost(c), 2), abs(c - b)))
    out = []
    for p in pts:
        if not p[2]:
            p = [min(starts, key=lambda x: abs(p[1] - (a * x + best))), p[1], 0]
        out.append(p)
    return out


class SongAlign:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            self.data = {}

    def _save(self):
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)
        except Exception as e:
            print("[align] save", repr(e), flush=True)

    @staticmethod
    def key(track):
        return f"{track.get('title') or ''}\u0000{track.get('artist') or ''}"

    def apply(self, lyr, track):
        """剛找到的歌詞 (時間是原本的)：有記住的對齊就套上。lyr 會被改 (換成新的 lines、加上 align)。
        AI 聽出來的歌詞本來就是照這首的聲音對的，不用對齊。"""
        if not lyr or not lyr.get("synced") or not lyr.get("lines") or lyr.get("ai"):
            return lyr
        sig = signature(lyr, lyr["lines"])
        rec = self.data.get(self.key(track))
        a, b = 1.0, 0.0
        ok = bool(rec and rec.get("sig") == sig and "a" in rec)
        lyr["align"] = {"a": 1.0, "b": 0.0, "sig": sig, "n": len(rec["pts"]) if ok else 0}
        if ok:
            own(lyr)
            a, b = rec["a"], rec["b"]
            transform(lyr["lines"], a, b)
            lyr["align"].update(a=a, b=round(b, 3), g=rec.get("g", 0), auto=rec.get("auto") or False)
        return lyr

    def _set(self, lyr, track, a, b, pts, g=None, auto=False):
        cur = lyr["align"]
        g = cur.get("g", 0) if g is None else g
        if (a, b) != (cur["a"], cur["b"]):
            own(lyr)
            transform(lyr["lines"], a, b, cur["a"], cur["b"])
        k = self.key(track)
        with self.lock:
            if pts and (a != 1.0 or abs(b) >= 0.05):
                self.data[k] = {"sig": cur["sig"], "a": a, "b": round(b, 3), "pts": pts, "g": g, **({"auto": auto} if auto else {})}
            else:
                self.data.pop(k, None)
                pts = []
            self._save()
        lyr["align"] = {**cur, "a": a, "b": round(b, 3), "n": 0 if auto else len(pts), "g": g, "auto": auto}

    def tap(self, lyr, track, target, index=None, g=0.0):
        """target = 這一刻在歌詞時鐘上的時間 (播放位置 + 全部歌曲共用的偏移 g)；index = 指定是哪一句 (沒給就找最近的一句)。
        g 記下來：上傳到 LRCLIB 時要扣掉 (那是這台電腦的偏好，不是這首歌真正的時間)。
        回傳 (對到的句子 index, 新的 align)；點的句子離現在超過 MAX_JUMP 秒回傳 (index, None) (多半是點錯，不改)；
        沒有同步歌詞回傳 None。"""
        if not lyr or not lyr.get("synced") or not lyr.get("align"):
            return None
        s = sung(lyr["lines"])
        if not s:
            return None
        target -= REACT
        cur = lyr["align"]
        starts = [round((t - cur["b"]) / cur["a"], 3) for _, t in s]  # 每句原本的開始時間
        fixed = index is not None and any(i == index for i, _ in s)
        if fixed:
            raw = round((lyr["lines"][index]["t"] - cur["b"]) / cur["a"], 3)
            if abs(target - lyr["lines"][index]["t"]) > MAX_JUMP:
                return index, None  # 點的那句離現在太遠：當成點錯
        else:
            raw = min(starts, key=lambda x: abs(target - (cur["a"] * x + cur["b"])))
        rec = self.data.get(self.key(track))
        old = [list(p) + [1] * (3 - len(p)) for p in (rec["pts"] if rec and rec.get("sig") == cur["sig"] and not rec.get("auto") else [])]
        pts = [p for p in old if abs(p[1] - target) > 1.0] + [[raw, round(target, 3), int(fixed)]]
        pts = pts[-MAX_PTS:]
        a, b = cur["a"], cur["b"]
        for _ in range(2):  # 配句子 → 算對齊 → 用新的對齊再配一次
            pts = resolve(pts, starts, a, b)
            a, b, pts = fit(pts)
        self._set(lyr, track, a, b, pts, g)
        x = pts[-1][0] if pts else raw  # 這次按的對到哪一句
        index = min(s, key=lambda p: abs((p[1] - cur["b"]) / cur["a"] - x))[0] if not fixed else index
        return index, lyr["align"]

    def nudge(self, lyr, track, delta):
        """整首再提早 / 延後一點 (按的點一起移，之後再按也不會跑回去)。"""
        if not lyr or not lyr.get("align"):
            return None
        cur = lyr["align"]
        rec = self.data.get(self.key(track))
        pts = [[p[0], round(p[1] + delta, 3), 1] for p in (rec["pts"] if rec and rec.get("sig") == cur["sig"] else [])]
        if not pts:  # 還沒按過：記一個虛擬點 (第一句)，讓這個調整記得住
            s = sung(lyr["lines"])
            if not s:
                return None
            raw = (s[0][1] - cur["b"]) / cur["a"]
            pts = [[round(raw, 3), round(cur["a"] * raw + cur["b"] + delta, 3), 1]]
        self._set(lyr, track, cur["a"], cur["b"] + delta, pts)
        return lyr["align"]

    def auto(self, lyr, track, b):
        """自動對齊 (伴奏的片頭長度是聽聲音抓的)：整首往後移 b 秒。使用者自己對齊過的就不動 (以使用者為準)。
        回傳有沒有改。"""
        if not lyr or not lyr.get("align"):
            return False
        cur = lyr["align"]
        rec = self.data.get(self.key(track))
        if rec and rec.get("sig") == cur["sig"] and rec.get("auto") != True:
            return False  # 使用者對齊過、按過「重設這首」(不要自動移)、或已經用了大家對好的時間
        s = sung(lyr["lines"])
        if not s or (cur.get("auto") and abs(cur["b"] - b) < 0.25 and cur["a"] == 1.0):
            return False
        raw = round((s[0][1] - cur["b"]) / cur["a"], 3)
        self._set(lyr, track, 1.0, round(b, 3), [[raw, round(raw + b, 3), 1]], g=0.0, auto=True)
        return True

    def cloud(self, lyr, track, a, b):
        """大家對好的時間 (雲端共用修正)：這首自己沒對齊過才用；比聽片頭抓的準，會蓋掉自動的。回傳有沒有改。"""
        if not lyr or not lyr.get("align"):
            return False
        cur = lyr["align"]
        rec = self.data.get(self.key(track))
        if rec and rec.get("sig") == cur["sig"] and not rec.get("auto"):
            return False  # 自己對齊過、或按過「重設這首」
        if cur.get("auto") == "cloud" and abs(cur["a"] - a) < 1e-4 and abs(cur["b"] - b) < 0.05:
            return False
        s = sung(lyr["lines"])
        if not s:
            return False
        raw = round((s[0][1] - cur["b"]) / cur["a"], 3)
        self._set(lyr, track, a, round(b, 3), [[raw, round(a * raw + b, 3), 1]], g=0.0, auto="cloud")
        return True

    def audio(self, lyr, track, a, b):
        """聽伴奏、跟原曲試聽片段比和弦算出來的對齊 (auto_align)：比聽片頭準，會蓋掉片頭的；
        自己對齊過、按過重設、或已經用大家對好的時間就不動。回傳有沒有改。"""
        if not lyr or not lyr.get("align"):
            return False
        cur = lyr["align"]
        rec = self.data.get(self.key(track))
        if rec and rec.get("sig") == cur["sig"] and rec.get("auto") not in (True, "audio"):
            return False
        if cur.get("auto") == "cloud":
            return False
        if cur.get("auto") == "audio" and abs(cur["a"] - a) < 1e-3 and abs(cur["b"] - b) < 0.1:
            return False
        s = sung(lyr["lines"])
        if not s:
            return False
        raw = round((s[0][1] - cur["b"]) / cur["a"], 3)
        self._set(lyr, track, a, round(b, 3), [[raw, round(a * raw + b, 3), 1]], g=0.0, auto="audio")
        return True

    def reset(self, lyr, track):
        if not lyr or not lyr.get("align"):
            with self.lock:
                if self.data.pop(self.key(track), None) is not None:
                    self._save()
            return None
        was_auto = lyr["align"].get("auto")
        self._set(lyr, track, 1.0, 0.0, [])
        if was_auto:  # 取消自動對齊：記住，下次播這首也不要自動移
            with self.lock:
                self.data[self.key(track)] = {"sig": lyr["align"]["sig"], "no_auto": True}
                self._save()
        return lyr["align"]


def true_lines(lyr):
    """上傳用：對齊過的歌詞扣掉「全部歌曲共用的偏移」，變回這首錄音真正的時間 (複製一份，不動到畫面上的)。"""
    al = lyr.get("align") or {}
    g = al.get("g", 0) if (al.get("a", 1) != 1 or abs(al.get("b", 0)) >= 0.05) else 0
    lines = [dict(l) for l in lyr.get("lines") or []]
    return transform(lines, 1.0, -g) if g else lines
