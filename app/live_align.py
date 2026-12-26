"""第一次播的歌：有歌詞文字、沒有時間。先照歌曲長度估計每句的時間，再一邊聽一邊修正。

- 還沒聽到人聲：第一句一直往後等 (不會在前奏就開始跑歌詞)
- 聽到的字跟歌詞比對 (只往前走；重複的副歌選最近的那一段)，對到的句子用聽到的時間
- 還沒唱到的句子：照剛剛的速度往後推；一段時間沒聽到人聲 (間奏) 就讓下一句等著
整首聽完之後，ai_lyrics 會再精確對一次並存起來，下次播就是準的。
"""
import statistics

import numpy as np

MATCH, MISS, SKIP_HEARD, SKIP_LYRIC, JUMP = 2.0, -1.0, -0.6, -0.5, 10.0
LATE = 0.4    # 下一句寧可晚一點點，不要太早跳過去
QUIET = 4.0   # 這麼多秒沒聽到字：當成間奏


def _weights(plain, norm):
    return [len([c for c in norm(l["text"]) if c.strip()]) + 2.5 for l in plain]


def _spread(w, a, b):
    """把 [a, b] 照字數分給每一句，回傳每句的開始時間。"""
    total, acc, out = sum(w) or 1, 0.0, []
    for x in w:
        out.append(a + (b - a) * acc / total)
        acc += x
    return out


def estimate(plain, duration, norm):
    """什麼都還沒聽到時的估計：前奏約 8% (最多 22 秒)，唱到歌曲的 94%。"""
    return _spread(_weights(plain, norm), min(22.0, duration * 0.08), duration * 0.94)


def match(lyric, heard):
    """歌詞字串 ↔ 聽到的字串，回傳對到的 [(歌詞第幾個字, 聽到的第幾個字)]。
    聽到的全部都要用掉，歌詞可以只用到一半 (後面還沒唱)。跳過歌詞要扣分但有上限 (從中間開始聽也對得到)。"""
    n, m = len(lyric), len(heard)
    if not n or not m:
        return []
    ids = {}
    L = np.array([ids.setdefault(c, len(ids)) for c in lyric])
    k = np.arange(n + 1, dtype=np.float32) * -SKIP_LYRIC
    H = np.maximum(-k, -JUMP)
    H[0] = 0.0
    src = np.zeros((m + 1, n + 1), dtype=np.int32)   # 這一格是從左邊哪一格跳過來的 (自己 = 沒有跳)
    diag = np.zeros((m + 1, n + 1), dtype=bool)
    src[0] = 0
    idx = np.arange(n + 1)
    for j in range(1, m + 1):
        s = np.where(L == ids.get(heard[j - 1], -1), MATCH, MISS)
        up = H + SKIP_HEARD
        T = up.copy()
        d = H[:-1] + s
        better = d > up[1:]
        T[1:][better] = d[better]
        diag[j, 1:] = better
        # 往右跳過歌詞：每個字扣一點，或一次扣 JUMP
        a = T + k
        ca = np.maximum.accumulate(a)
        ia = np.maximum.accumulate(np.where(a >= ca, idx, 0))
        cb = np.maximum.accumulate(T)
        ib = np.maximum.accumulate(np.where(T > np.concatenate(([-1e9], cb[:-1])), idx, 0))
        va, vb = ca - k, cb - JUMP
        H = np.where(va >= vb, va, vb)
        src[j] = np.where(va >= vb, ia, ib)
    i, j, out = int(np.argmax(H)), m, []
    while j > 0:
        i = int(src[j, i])
        if diag[j, i]:
            if lyric[i - 1] == heard[j - 1]:
                out.append((i - 1, j - 1))
            i -= 1
        j -= 1
        if i <= 0:
            break
    return out[::-1]


def align(plain, words, until, duration, norm, lead=2.5):
    """words：目前聽到的 [(開始秒, 字)]；until：聽到第幾秒。回傳每句的開始時間 (遞增)。"""
    w = _weights(plain, norm)
    est = estimate(plain, duration, norm)
    lyric, owner, first = [], [], []
    for i, l in enumerate(plain):
        first.append(len(lyric))
        for c in norm(l["text"]):
            if c.strip():
                lyric.append(c)
                owner.append(i)
    heard, at = [], []
    for t, x in words:
        for c in norm(x):
            if c.strip():
                heard.append(c)
                at.append(t)
    last_word = words[-1][0] if words else -1e9
    hits = {}
    for a, b in match(lyric, heard):
        hits.setdefault(owner[a], []).append((a, at[b]))
    known, tail = {}, None
    for i, hs in sorted(hits.items()):
        total = (first[i + 1] if i + 1 < len(first) else len(lyric)) - first[i]
        if len(hs) >= max(2, min(total * 0.3, 6)) or len(hs) == total:
            a, t = hs[0]
            known[i] = max(0.0, t - (a - first[i]) * 0.18)
            tail = (i, hs[-1][0], hs[-1][1])
    end = max(duration * 0.94, 1.0)
    if not known:
        t0 = est[0]
        if until is not None:   # 聽著，但還沒認出任何一句
            if until - last_word > QUIET:
                t0 = max(t0 if last_word < 0 else 0, until + lead)
            else:               # 有人在唱：從聽到的第一個字開始算
                t0 = words[0][0]
        return _mono(_spread(w, t0, max(end, t0 + 1.2 * len(plain))))
    ks = sorted(known)
    times = [None] * len(plain)
    for i in ks:
        times[i] = known[i]
    # 第一個對到的之前：往回推 (多半是從中間開始聽)
    if ks[0] > 0:
        k0 = ks[0]
        a0 = min(est[0], known[k0] * 0.5)
        for i, t in enumerate(_spread(w[:k0], a0, known[k0])):
            times[i] = t
    for a, b in zip(ks, ks[1:]):
        if b - a > 1:
            for i, t in zip(range(a, b), _spread(w[a:b], known[a], known[b])):
                times[i] = t
    # 還沒唱到的：前面幾句照最近的速度，更後面平均分到歌曲結束
    pace = [(known[b] - known[a]) / w[a] for a, b in zip(ks, ks[1:]) if b == a + 1 and known[b] > known[a]][-6:]
    pace = min(max(statistics.median(pace), 0.12), 0.6) if len(pace) >= 2 else 0.27
    i, a, t = tail
    n_i = (first[i + 1] if i + 1 < len(first) else len(lyric)) - first[i]
    nxt = max(t + 0.3, t + (first[i] + n_i - a + 1.5) * pace + LATE)
    if until is not None and until >= t and until - max(last_word, t) > QUIET:
        nxt = max(nxt, until + lead)   # 沒聽到人聲：下一句先等著
    rest = list(range(i + 1, len(plain)))
    near, cur = rest[:3], nxt
    for j in near:
        times[j] = cur
        cur += w[j] * pace
    if rest[3:]:
        for j, tj in zip(rest[3:], _spread([w[j] for j in rest[3:]], cur, max(end, cur + 1.2 * len(rest)))):
            times[j] = tj
    return _mono(times)


def _mono(times):
    for i in range(1, len(times)):
        if times[i] < times[i - 1] + 0.05:
            times[i] = times[i - 1] + 0.05
    return [round(t, 2) for t in times]


def settle(new, old, pos, hold=3.0):
    """畫面不要一直倒退：剛換到下一句、新的算法說還要再等一下下，就留在這一句；差很多才真的退回去。"""
    if not old or len(old) != len(new):
        return new
    a, b = index(old, pos), index(new, pos)
    if b < a and a - b == 1 and new[a] - pos < hold:
        new = list(new)
        new[a] = min(old[a], pos)
        return _mono(new)
    return new


def merge(words, got, a, b):
    """這次聽到 [a, b) 的字：換掉同一段以前聽到的。這次沒聽出來的部分留著以前的 (不然歌詞會突然大跳)。"""
    if not got:
        return words
    lo, hi = max(a, got[0][0] - 0.3), min(b, got[-1][0] + 0.3)
    return sorted([w for w in words if not lo <= w[0] <= hi] + got, key=lambda w: w[0])


class Tracker:
    """一首歌邊聽邊對的狀態。要跳很遠 (超過 2 句) 時，連續兩次都這樣認為才跳。"""

    def __init__(self, plain, duration, norm):
        self.plain, self.duration, self.norm = plain, duration, norm
        self.words = []
        self.times = [round(t, 2) for t in estimate(plain, duration, norm)]
        self.doubt = None

    def hear(self, got, a, b, pos):
        """聽了 [a, b)，現在播到 pos。回傳每句的時間。"""
        self.words = merge(self.words, got, a, b)
        new = settle(align(self.plain, self.words, b, self.duration, self.norm), self.times, pos)
        want = index(new, pos)
        if abs(want - index(self.times, pos)) > 2 and (self.doubt is None or abs(want - self.doubt) > 2):
            self.doubt = want
        else:
            self.doubt, self.times = None, new
        return self.times


def index(times, pos):
    """這個時間在第幾句 (-1 = 還沒開始)。"""
    return int(np.searchsorted(times, pos, side="right")) - 1
