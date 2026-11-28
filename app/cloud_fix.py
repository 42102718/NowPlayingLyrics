"""雲端共用修正：大家手動換的歌詞版本、按「對齊」調好的時間，分享給其他使用者。

伺服器在 cloud/fix (Cloudflare Worker)。很多人 (不同網路) 修得差不多才算數。
送出去的只有：歌名 + 歌手的雜湊 (看不到歌名)、哪個網站的第幾號歌詞、時間要移幾秒、隨機的安裝 ID。
不送歌詞內容、不送帳號或任何個人資料。設定裡可以關掉。
連不上伺服器時什麼都不影響 (照原本的方式找歌詞)。"""
import asyncio
import hashlib
import json
import time
import uuid

import aiohttp

URL = "https://hummi-fix.hummi-fix.workers.dev"
TIMEOUT = 2.5      # 查詢最多等幾秒 (等不到就先用自己找的，不拖慢)
TTL = 1800         # 查過的記 30 分鐘
DOWN_S = 300       # 連不上：5 分鐘內不再試
REF_KEYS = {"lrclib": ("id",), "netease": ("id",), "qq": ("id",), "kugou": ("id", "key"),
            "lyricsplus": ("title", "artist", "q_title", "q_artist")}


class CloudFix:
    def __init__(self, config, norm, ua, save_config):
        self.config, self.norm, self.ua, self.save_config = config, norm, ua, save_config
        self.cache = {}     # k -> (時間, 結果)
        self.down_until = 0.0
        self.http = None
        self.url = URL

    # ───── 設定 ─────
    def cfg(self):
        c = self.config.setdefault("cloud", {})
        if not c.get("id"):
            c["id"] = uuid.uuid4().hex
            self.save_config()
        return c

    def enabled(self):
        return bool(self.cfg().get("enabled", True)) and "REPLACE" not in self.url

    def key(self, title, artist):
        s = self.norm(title or "") + "\u0000" + self.norm(artist or "")
        return hashlib.sha1(s.encode("utf-8")).hexdigest()[:24]

    @staticmethod
    def ref(c):
        """手動選的歌詞版本 → 別人的 Hummi 抓得到同一份的最少資料 (不含歌詞內容)。"""
        src = c.get("source")
        if src not in REF_KEYS:
            return None
        r = {"source": src}
        for k in REF_KEYS[src]:
            if c.get(k) not in (None, ""):
                r[k] = c[k] if isinstance(c[k], (int, float)) else str(c[k])[:120]
        if src != "lyricsplus" and "id" not in r:
            return None
        return json.dumps(r, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    async def _session(self):
        if self.http is None or self.http.closed:
            self.http = aiohttp.ClientSession(headers={"User-Agent": self.ua},
                                              timeout=aiohttp.ClientTimeout(total=TIMEOUT + 2))
        return self.http

    def _headers(self, admin=True):
        h = {"content-type": "application/json"}
        if admin and self.cfg().get("admin"):
            h["x-hummi-admin"] = str(self.cfg()["admin"])
        return h

    # ───── 查詢 / 上傳 ─────
    async def get(self, title, artist):
        """大家對這首的修正：{"pick": {"ref": {...}, "n"}, "align": {"sig", "a", "b", "n"}}；沒有 / 關掉 / 連不上 → None。"""
        if not self.enabled() or time.time() < self.down_until:
            return None
        k = self.key(title, artist)
        hit = self.cache.get(k)
        if hit and time.time() - hit[0] < TTL:
            return hit[1]
        try:
            http = await self._session()
            async with http.get(f"{self.url}/v1/fix", params={"k": k},
                                timeout=aiohttp.ClientTimeout(total=TIMEOUT)) as r:
                if r.status != 200:
                    raise RuntimeError(f"HTTP {r.status}")
                d = await r.json()
        except Exception as e:
            print("[cloud] 查詢失敗", repr(e)[:120], flush=True)
            self.down_until = time.time() + DOWN_S
            return None
        d = d if (d.get("pick") or d.get("align")) else None
        self.cache[k] = (time.time(), d)
        return d

    async def vote(self, title, artist, kind, val, a=None, b=None, admin=True):
        """送出自己的修正 (val 空字串 = 收回)。失敗就算了。
        admin=False：程式自動算的 (不是人按的)，管理員的電腦算的也只算一票，要別人算出一樣的才算數。"""
        if not self.enabled():
            return None
        k = self.key(title, artist)
        body = {"k": k, "kind": kind, "val": val, "id": self.cfg()["id"]}
        if kind == "align" and val:
            body.update(a=round(float(a), 4), b=round(float(b), 3))
        try:
            http = await self._session()
            async with http.post(f"{self.url}/v1/vote", data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                 headers=self._headers(admin)) as r:
                d = await r.json(content_type=None)
            if r.status == 200:
                fix = d.get("fix") or {}
                self.cache[k] = (time.time(), fix if (fix.get("pick") or fix.get("align")) else None)
                print(f"[cloud] 送出 {kind} {'收回' if not val else ''}", flush=True)
                return d
            print("[cloud] 送出失敗", r.status, d.get("error"), flush=True)
        except Exception as e:
            print("[cloud] 送出失敗", repr(e)[:120], flush=True)
        return None

    async def close(self):
        if self.http is not None:
            await self.http.close()


class AlignUploader:
    """按「對齊」常常連按好幾下：最後一下過了一陣子 (或換歌時) 才送出，只送最後的結果。"""

    def __init__(self, cloud, delay=20.0):
        self.cloud, self.delay = cloud, delay
        self.pending = None   # (track_id, title, artist, sig, a, b)
        self.task = None

    def set(self, track, align, g):
        if not align:
            return
        moved = align.get("a", 1) != 1 or abs(align.get("b", 0)) >= 0.05
        b = align.get("b", 0) - (align.get("g", g) if moved else 0)  # 扣掉這台電腦「所有歌一起調」的偏移
        machine = align.get("auto") == "audio"  # 聽伴奏自動算的：也分享 (別人算出一樣的就成立)
        val = align["sig"] if moved and (not align.get("auto") or machine) else ""
        self.pending = (track["track_id"], track["title"], track["artist"], val, align.get("a", 1.0), b, not machine)
        if self.task:
            self.task.cancel()
        self.task = asyncio.ensure_future(self._later())

    async def _later(self):
        try:
            await asyncio.sleep(self.delay)
        except asyncio.CancelledError:
            return
        await self.flush()

    async def flush(self, track_id=None):
        """換歌了：馬上送出上一首的。"""
        p = self.pending
        if not p or (track_id is not None and p[0] == track_id):
            return
        self.pending = None
        if self.task and self.task is not asyncio.current_task():
            self.task.cancel()
        self.task = None
        _, title, artist, val, a, b, admin = p
        await self.cloud.vote(title, artist, "align", val, a, b, admin=admin)
