"""伴奏 / 卡拉 OK 自動對時 (使用者什麼都不用按)。

歌詞的時間是照「原曲」標的；伴奏影片的片頭長度、速度常常跟原曲不一樣，歌詞就整段早了或晚了。
這裡用三樣東西自動算出伴奏要怎麼移：

  1. 原曲的 30 秒試聽片段 (Apple 公開的 iTunes 試聽，免金鑰)：
     ・雲端 (Hummi 自己的伺服器，Whisper) 聽這 30 秒在唱哪幾句 → 知道片段在原曲歌詞的第幾秒 (d)
     ・Hummi 這邊算片段的「和弦走向」(chroma，每 0.1 秒 12 個音高的能量)
  2. 正在播的伴奏：只錄那個播放器的聲音 (Process Loopback，不錄麥克風、遊戲、Discord)，也算和弦走向。
     聲音只在這台電腦裡比對，不會上傳。
  3. 兩邊和弦走向對齊 (可以差幾個半音、快慢差 6% 以內) → 片段在伴奏的第幾秒 (c)

伴奏的時間 = a × 原曲時間 + b：a = 速度比，b = c − a·d。
副歌會重複，所以 c、d 可能各有好幾個候選；組合起來挑跟「片頭長度」估計最接近的那個。
"""
import io
import json
import re
import time
import urllib.parse

import numpy as np

SR = 16000
FPS = 10                 # 和弦走向每秒幾格
NFFT = 4096
HOP = SR // FPS
SMOOTH = 5               # 幾格平均 (0.5 秒)：人聲、編曲的差別比較不影響
RATES = np.round(np.arange(0.94, 1.0601, 0.01), 3)
GOOD = 0.04             # 跟最高分差這麼多以內都算「一樣好」
AMBIG = 2.5             # 第二近的只比最近的遠不到這麼多秒：分不出來
MIN_SCORE = 0.68         # 和弦+能量相似度至少要這麼高 (實測：真的位置 0.86，像但不是的 ≤0.61)
MARGIN = 0.10            # 而且要比「代表別的移動量」的位置高這麼多 (實測：Lemon 0.86 對 0.57 → 套用；
                         # 晴天整首同一組和弦 0.83 對 0.78 → 分不出來，不猜，退回量片頭)
MAX_FROM_PRIOR = 25.0    # 算出來的移動量跟片頭估計差超過這麼多秒：當成對錯
_BAD_WORDS = re.compile(r"karaoke|カラオケ|伴奏|instrumental|\binst\b|off ?vocal|cover|カバー|翻唱|live|ライブ|現場|现场|"
                        r"remix|オルゴール|music ?box|piano|ピアノ|鋼琴|钢琴|guitar|ギター|acoustic|ver\.|version|"
                        r"bgm|8d|slowed|sped|tribute|originally performed|in the style of|女声|女聲|男声|男聲|女版|男版|完整版|dj|dj版|"
                        r"搖滾版|摇滚版|抖音|翻自|改編|改编|合唱版|純音樂|纯音乐", re.I)
_KANA = re.compile(r"[぀-ヿ]")
_HANGUL = re.compile(r"[가-힯]")


# ───────────────────────── 和弦走向 ─────────────────────────
_FB = None


def _filterbank():
    global _FB
    if _FB is None:
        f = np.fft.rfftfreq(NFFT, 1 / SR)
        m = (f > 55) & (f < 4200)
        pc = np.zeros(len(f), int)
        pc[m] = (np.round(12 * np.log2(f[m] / 440.0)) % 12).astype(int)
        fb = np.zeros((len(f), 12), np.float32)
        fb[np.nonzero(m)[0], pc[m]] = 1.0
        _FB = fb
    return _FB


NE = 3                   # 另外 3 欄：低音、中低音、高音 (鼓、hi-hat) 的能量起伏
WE = 0.6                 # 能量起伏在分數裡的比重 (和弦一直重複的歌，靠段落的能量變化分辨是第幾輪)
_BANDS = [(40, 160), (160, 500), (3000, 7800)]


def _movavg(e, n):
    k = np.ones(n, np.float32) / n
    pad = np.pad(e, ((n // 2, n - n // 2 - 1), (0, 0)), mode="edge")
    return np.stack([np.convolve(pad[:, j], k, mode="valid") for j in range(e.shape[1])], 1)


def chroma(x):
    """16 kHz 單聲道 → (幀數, 12 + NE)：
    前 12 欄 = 和弦走向 (每格平均過、減平均、長度 1)；後 NE 欄 = 各頻段能量跟前後 8 秒比起來大聲還是小聲 (大約 -1 ~ 1)。
    沒聲音的格子是 0。"""
    x = np.asarray(x, np.float32)
    if len(x) < NFFT:
        return np.zeros((0, 12 + NE), np.float32)
    fr = np.lib.stride_tricks.sliding_window_view(x, NFFT)[::HOP] * np.hanning(NFFT).astype(np.float32)
    S = np.abs(np.fft.rfft(fr, axis=1)).astype(np.float32) ** 2
    C = S @ _filterbank()
    loud = C.sum(1)
    C = np.log1p(C / (np.median(loud[loud > 0]) if (loud > 0).any() else 1.0) * 100)
    if SMOOTH > 1 and len(C) >= SMOOTH:
        C = _movavg(C, SMOOTH)
    C -= C.mean(1, keepdims=True)
    n = np.linalg.norm(C, axis=1, keepdims=True)
    quiet = (loud < 1e-9)[:, None] | (n < 1e-6)
    C = np.where(quiet, 0, C / np.maximum(n, 1e-6))
    f = np.fft.rfftfreq(NFFT, 1 / SR)
    E = np.stack([np.log(S[:, (f >= lo) & (f < hi)].sum(1) + 1e-7) for lo, hi in _BANDS], 1)
    E = _movavg(E, SMOOTH) - _movavg(E, FPS * 8)
    E = np.tanh(E / 1.5)
    E = np.where(quiet, 0, E)
    return np.concatenate([C, E], 1).astype(np.float32)


def decode(data):
    """試聽片段 (m4a / mp3) → 16 kHz 單聲道。"""
    import av
    c = av.open(io.BytesIO(data))
    try:
        r = av.AudioResampler(format="flt", layout="mono", rate=SR)
        out = []
        for f in c.decode(audio=0):
            for y in r.resample(f):
                out.append(y.to_ndarray().ravel())
        for y in r.resample(None):
            out.append(y.to_ndarray().ravel())
    finally:
        c.close()
    return np.concatenate(out) if out else np.zeros(0, np.float32)


def _stretch(A, r):
    """片段在時間上拉長 r 倍 (伴奏比原曲慢 r 倍)。"""
    n = int(round(len(A) * r))
    idx = np.clip(np.arange(n) / r, 0, len(A) - 1)
    i0 = np.floor(idx).astype(int)
    i1 = np.minimum(i0 + 1, len(A) - 1)
    w = (idx - i0)[:, None]
    return (A[i0] * (1 - w) + A[i1] * w).astype(np.float32)


def match(A, B, rates=RATES):
    """片段 A 在伴奏 B 裡的位置。回傳 [(分數, z, c 秒, r, 移幾個半音)]，分數高的在前，彼此相隔 2 秒以上。
    分數 = 和弦相似度 + WE × 能量起伏相似度。c = 片段開頭在伴奏的第幾秒 (B 的第 0 格算 0 秒)。
    只看片段整段都在 B 裡面的位置。"""
    out = []
    if len(A) < FPS * 10 or len(B) < len(A) * 1.07 + FPS * 15:  # 至少要有 15 秒的位置可以比，才分得出對手
        return out
    nb = len(B)
    L = 1 << int(np.ceil(np.log2(nb + len(A) * 1.1 + 1)))
    FB = np.fft.rfft(B[:, :12], L, axis=0)
    FBe = np.fft.rfft(B[:, 12:], L, axis=0)
    for r in rates:
        Ar = _stretch(A, float(r))
        na = len(Ar)
        valid = nb - na + 1
        if valid <= 0:
            continue
        act = (np.abs(Ar[:, :12]).sum(1) > 0).sum()
        if act < na * 0.6:
            continue
        FA = np.conj(np.fft.rfft(Ar[:, :12], L, axis=0))
        en = np.fft.irfft((FBe * np.conj(np.fft.rfft(Ar[:, 12:], L, axis=0))).sum(1), L)[:valid] / (act * 0.35 * NE)
        for s in range(12):
            # B 的第 (k+s) 個音高 對 A 的第 k 個 → 伴奏升了 s 個半音
            spec = (FB * np.roll(FA, s, axis=1)).sum(1)
            sc = np.fft.irfft(spec, L)[:valid] / act + WE * en
            out.append((float(sc.max()), float(r), s, sc))
    out.sort(key=lambda x: -x[0])
    peaks = []
    for sc0, r, s, sc in out[:6]:
        med = float(np.median(sc))
        mad = float(np.median(np.abs(sc - med))) * 1.4826 + 1e-6
        for i in np.argsort(-sc)[:300]:  # 同一組 (速度, 調) 裡的其他高點 (副歌、重複的和弦)
            v = float(sc[i])
            if v < sc0 - 0.15:
                break
            c2 = i / FPS
            if all(abs(c2 - p[2]) > 2 for p in peaks):
                peaks.append((v, (v - med) / mad, c2, r, s))
    peaks.sort(key=lambda x: -x[0])
    return peaks[:16]


# ───────────────────────── 試聽片段在原曲的哪裡 ─────────────────────────
def locate(segs, lines, norm):
    """雲端聽出來的段落 [[開始, 結束, 文字]] 對歌詞 [(原曲時間, 文字)] → [(d, 權重)]：片段開頭在原曲第幾秒。
    副歌重複的話會有好幾個 d。"""
    import difflib
    L = [(t, norm(x)) for t, x in lines if norm(x)]
    cand = []
    for s0, _e, text in segs:
        t = norm(text)
        if len(t) < 3:
            continue
        best = []
        for i, (lt, lx) in enumerate(L):
            nx = L[i + 1][1] if i + 1 < len(L) else ""
            r = max(difflib.SequenceMatcher(None, t, lx).ratio(),
                    difflib.SequenceMatcher(None, t, lx + nx).ratio() * 0.97)
            best.append((r, lt))
        best.sort(reverse=True)
        if not best or best[0][0] < 0.5:
            continue
        top = [b for b in best if b[0] >= best[0][0] - 0.05]
        for r, lt in top:
            cand.append((lt - s0, r / len(top)))
    votes = []
    for x, _ in cand:
        near = [(y, w) for y, w in cand if abs(y - x) < 0.6]
        w = sum(w for _, w in near)
        d = sum(y * w for y, w in near) / w
        if all(abs(d - v[0]) > 2 for v in votes):
            votes.append((d, w))
    votes.sort(key=lambda v: -v[1])
    return [(round(d, 2), round(w, 2)) for d, w in votes if w >= 0.6][:4]


def combine(peaks, ds, prior, k=1.0):
    """和弦位置 (c) × 歌詞位置 (d) 的組合 → (a, b, 分數, z, 移調)：伴奏時間 = a × 歌詞原本時間 + b。
    prior = 現在用的移動量 (片頭長度估計；沒有就 0)。k = 歌詞原本有沒有按長度縮放過 (原本時間 = 原曲時間 × k)。
    和弦一直重複的歌會有好幾個一樣好的位置：挑最接近 prior 的；但第二近的也差不多近 (分不出來) 就不猜。"""
    cands = []
    for sc, z, c, r, s in peaks:
        if sc < MIN_SCORE:
            continue
        for d, w in ds:
            b = c - r * d
            if abs(b - prior) <= MAX_FROM_PRIOR:
                cands.append((sc + min(w, 3) * 0.02 - (0.03 if s else 0), b, r, sc, z, s))
    if not cands:
        return None
    top = max(x[0] for x in cands)
    good = sorted([x for x in cands if x[0] >= top - GOOD], key=lambda x: abs(x[1] - prior))
    first = good[0]
    for x in good[1:]:
        if abs(x[1] - first[1]) > 1.0 and abs(x[1] - prior) < abs(first[1] - prior) + AMBIG:
            return None  # 兩個位置一樣好、離片頭估計又差不多近：分不出來
    v, b, r, sc, z, s = first
    for sc2, _z, c2, r2, _s in peaks:  # 對手：怎麼配歌詞位置都不是這個移動量的高點
        if sc2 > sc - MARGIN and all(abs((c2 - r2 * d) - b) > 1.5 for d, _w in ds):
            return None
    return (round(r / k, 4), round(b, 3), v, sc, z, s)


def preview_terms(title, artist):
    return f"{title} {artist}".strip()


def pick_preview(results, title, artist, dur, norm):
    """iTunes 搜尋結果裡挑原曲 (不是伴奏、翻唱、Live)：歌名對得上、長度差不多。"""
    tn, an = norm(title), norm(artist or "")
    out = []
    for x in results:
        name, who = x.get("trackName") or "", x.get("artistName") or ""
        coll = (x.get("collectionName") or "").lower()
        if not x.get("previewUrl") or _BAD_WORDS.search(name) or _BAD_WORDS.search(who) or "karaoke" in coll or "カラオケ" in coll:
            continue
        nn = norm(re.sub(r"\s*[\(（\[【].*?[\)）\]】]\s*", "", name)) or norm(name)
        if not tn or not (tn == nn or (len(tn) >= 2 and (tn in nn or nn in tn))):
            continue
        od = (x.get("trackTimeMillis") or 0) / 1000
        if dur and od and not 0.72 <= dur / od <= 1.35:
            continue
        am = bool(an) and (an in norm(who) or norm(who) in an)
        out.append((not am, abs(np.log(dur / od)) if dur and od else 1, x))
    out.sort(key=lambda t: (t[0], t[1]))
    if any(not t[0] for t in out):  # 有原唱的版本就只用原唱的 (同名的別人的歌、翻唱不要)
        out = [t for t in out if not t[0]]
    return [x for _, _, x in out[:3]]


def countries(title, artist):
    s = f"{title}{artist}"
    if _KANA.search(s):
        return ["JP", "TW"]
    if _HANGUL.search(s):
        return ["KR", "US"]
    if re.search(r"[一-鿿]", s):
        return ["TW", "HK", "JP"]
    return ["US", "TW"]


class Anchors:
    """找原曲的試聽片段、問雲端它在原曲的哪裡、算它的和弦走向 (每首記在記憶體裡)。"""

    def __init__(self, session, url, norm, ua):
        self.session, self.url, self.norm, self.ua = session, url, norm, ua
        self.cache = {}

    async def _json(self, u, **kw):
        s = await self.session()
        async with s.get(u, headers={"User-Agent": self.ua}, timeout=8, **kw) as r:
            return json.loads(await r.read())

    async def get(self, title, artist, dur, lines):
        """lines = [(原曲時間, 文字)]。回傳 {"A": 和弦走向, "ds": [(d, 權重)], "u": 片段網址} 或 None。"""
        key = (self.norm(title), self.norm(artist or ""), round(dur or 0))
        if key in self.cache:
            return self.cache[key]
        res = None
        tried = set()
        # 伴奏的「歌手」常是上傳的頻道：帶歌手找不到就只用歌名找 (歌詞對不對得上會再檢查)
        for cc, term in [(cc, term) for term in dict.fromkeys([preview_terms(title, artist), title])
                         for cc in countries(title, artist)]:
            try:
                d = await self._json("https://itunes.apple.com/search?" + urllib.parse.urlencode(
                    {"term": term, "media": "music", "entity": "song", "limit": 15, "country": cc}))
            except Exception as e:
                print("[autoalign] iTunes", repr(e)[:100], flush=True)
                continue
            for x in pick_preview(d.get("results") or [], title, artist, dur, self.norm):
                u = x["previewUrl"]
                tid = x.get("trackId") or u  # 同一首在各國商店的網址不同
                if tid in tried or len(tried) >= 4:
                    continue
                tried.add(tid)
                try:
                    s = await self.session()
                    async with s.post(self.url + "/v1/hear", json={"u": u}, headers={"User-Agent": self.ua}, timeout=60) as r:
                        segs = (await r.json(content_type=None)).get("segs") or []
                    ds = locate(segs, lines, self.norm)
                    if not ds:
                        print(f"[autoalign] 試聽片段跟歌詞對不上 ({x.get('trackName')} / {x.get('artistName')})", flush=True)
                        continue
                    async with s.get(u, headers={"User-Agent": self.ua}, timeout=15) as r:
                        data = await r.read()
                    import asyncio
                    A = await asyncio.to_thread(lambda: chroma(decode(data)))
                    res = {"A": A, "ds": ds, "u": u}
                    print(f"[autoalign] 原曲片段：{x.get('trackName')} / {x.get('artistName')}，在原曲 {ds} 秒", flush=True)
                    break
                except Exception as e:
                    print("[autoalign] 片段", repr(e)[:120], flush=True)
            if res or len(tried) >= 4:
                break
        self.cache[key] = res
        return res


class Listener:
    """錄正在播的播放器 (只錄那個程式)，記下每段聲音對應播放器的第幾秒。
    暫停、拖進度條就重來 (這次播放連續的一段才能比)。在自己的執行緒裡跑。"""

    MAX_S = 420

    def __init__(self, pid, pos_fn, playing_fn):
        self.pid, self.pos_fn, self.playing_fn = pid, pos_fn, playing_fn
        self.blocks, self.p0, self.n = [], None, 0
        self.stop = False
        import threading
        self.lock = threading.Lock()

    def run(self):
        import ctypes
        ctypes.windll.ole32.CoInitializeEx(None, 0)
        from procloop import ProcessLoopback
        cap = ProcessLoopback(self.pid)
        cap.start()
        try:
            last = None
            while not self.stop:
                a = cap.read(0.25)
                pos, playing = self.pos_fn(), self.playing_fn()
                now = time.monotonic()
                with self.lock:
                    if not playing or pos is None:
                        self.blocks, self.p0, self.n, last = [], None, 0, None
                        continue
                    if self.p0 is not None and last is not None:
                        exp = self.p0 + (self.n + len(a)) / SR
                        if abs(pos - exp) > 1.2:  # 拖了進度條 / 卡住：重來
                            self.blocks, self.p0, self.n = [], None, 0
                    if self.p0 is None:
                        self.p0 = pos - len(a) / SR
                    self.blocks.append(a)
                    self.n += len(a)
                    last = now
                    if self.n > self.MAX_S * SR:
                        drop = self.blocks.pop(0)
                        self.p0 += len(drop) / SR
                        self.n -= len(drop)
        finally:
            cap.close()

    def audio(self):
        with self.lock:
            if not self.blocks:
                return None, None
            return np.concatenate(self.blocks), self.p0
