"""換歌時歌詞馬上就在：

1. LyricStore：找過的歌詞存在這台電腦，下次播同一首不用再上網找 (沒網路也看得到)。
2. SpotifyQueue (可選，要使用者自己連接)：用 Spotify 官方的 Web API 問「接下來播什麼」，趁這首還在播先把下一首的歌詞找好。
   - Windows 的媒體資訊只給「現在這首」，沒有下一首，所以只有這個辦法。
   - 使用者在 Spotify 開發者網頁建一個免費的應用程式，把 Client ID 貼進來 (不是密碼，沒有 Client Secret)，在瀏覽器裡按同意 (PKCE)。
   - 只要「讀取播放狀態」這一個權限：不能控制播放、看不到歌單和個人資料。
   - 登入憑證用 Windows 的帳號加密 (DPAPI) 存在這台電腦，別的電腦、別的使用者打不開；不寫進設定檔、記錄、診斷檔。
"""
import asyncio
import base64
import ctypes
import ctypes.wintypes as wt
import hashlib
import json
import re
import secrets
import sqlite3
import threading
import time
import urllib.parse
from pathlib import Path

KEEP_SONGS = 1500        # 最多記幾首 (大約 6 MB)
FRESH_S = 45 * 86400     # 存超過這麼久就重新找一次 (網站上可能有更好的版本)；找不到才用舊的
SAME_LEN = 3.0           # 長度差超過幾秒就當成別的版本


class LyricStore:
    """找好的同步歌詞 (原本的時間、還沒套對齊)。AI 聽寫的、手動選的另外有自己的檔案，不放這裡。
    用 SQLite：一次只寫一首，存再多首也不會卡到畫面。壞掉就重新開始存 (本來就都找得回來)。"""

    def __init__(self, path, version=""):
        self.path, self.version = Path(path), version
        self.lock = threading.Lock()
        try:
            self.db = self._open()
        except sqlite3.DatabaseError as e:
            print("[store] 歌詞存檔讀不了，重新開始存:", repr(e)[:120], flush=True)
            for ext in ("", "-wal", "-shm"):
                Path(str(self.path) + ext).unlink(missing_ok=True)
            self.db = self._open()

    def _open(self):
        db = sqlite3.connect(self.path, check_same_thread=False, timeout=2, isolation_level=None)
        try:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=NORMAL")
            db.execute("CREATE TABLE IF NOT EXISTS songs (k TEXT PRIMARY KEY, at REAL, dur REAL, ver TEXT, res TEXT)")
            db.execute("SELECT k FROM songs LIMIT 1").fetchone()
        except sqlite3.DatabaseError:
            db.close()
            raise
        return db

    def get(self, key, duration, stale=False):
        """stale=True：放太久的、舊版 Hummi 找的也給 (上網找不到時的備案)。"""
        if not duration:
            return None
        try:
            with self.lock:
                r = self.db.execute("SELECT at, dur, ver, res FROM songs WHERE k=?", (key,)).fetchone()
            if not r or abs(r[1] - duration) > SAME_LEN:
                return None
            if not stale and (time.time() - r[0] > FRESH_S or r[2] != self.version):  # 更新 Hummi 後重新找：找歌詞的方法可能變好了
                return None
            return json.loads(r[3])
        except (sqlite3.Error, ValueError) as e:
            print("[store]", repr(e)[:120], flush=True)
            return None

    def put(self, key, duration, res):
        if not (duration and res and res.get("synced") and res.get("lines")) or res.get("ai") or res.get("override") or res.get("est"):
            return False
        try:
            text = json.dumps(res, ensure_ascii=False, separators=(",", ":"))
            with self.lock:
                self.db.execute("INSERT OR REPLACE INTO songs VALUES (?,?,?,?,?)", (key, time.time(), float(duration), self.version, text))
                self.db.execute("DELETE FROM songs WHERE k IN (SELECT k FROM songs ORDER BY at DESC LIMIT -1 OFFSET ?)", (KEEP_SONGS,))
            return True
        except (sqlite3.Error, TypeError, ValueError) as e:
            print("[store]", repr(e)[:120], flush=True)
            return False

    def drop(self, key):
        try:
            with self.lock:
                self.db.execute("DELETE FROM songs WHERE k=?", (key,))
        except sqlite3.Error as e:
            print("[store]", repr(e)[:120], flush=True)


# ───────────────── Windows 加密 (綁這台電腦的這個使用者) ─────────────────
class _BLOB(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.c_void_p)]


def _dpapi(data, protect):
    crypt, k32 = ctypes.WinDLL("crypt32"), ctypes.WinDLL("kernel32")
    fn = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    fn.argtypes = [ctypes.POINTER(_BLOB), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(_BLOB)]
    fn.restype = wt.BOOL
    k32.LocalFree.argtypes = [ctypes.c_void_p]
    k32.LocalFree.restype = ctypes.c_void_p
    buf = ctypes.create_string_buffer(data, len(data))
    out = _BLOB()
    if not fn(ctypes.byref(_BLOB(len(data), ctypes.addressof(buf))), None, None, None, None, 1, ctypes.byref(out)):  # 1 = 不跳視窗
        raise OSError("DPAPI")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        k32.LocalFree(out.pbData)


# ───────────────── Spotify 接下來播什麼 ─────────────────
AUTH = "https://accounts.spotify.com/authorize"
TOKEN = "https://accounts.spotify.com/api/token"
QUEUE = "https://api.spotify.com/v1/me/player/queue"
SCOPE = "user-read-playback-state"
AHEAD = 2                # 先準備後面幾首 (多一首：按跳過也來得及)


def _same(a, b):
    f = lambda s: re.sub(r"\s+", " ", s or "").strip().casefold()  # noqa: E731
    return f(a) == f(b)


class SpotifyQueue:
    """status：off 沒連接 / wait 等使用者在瀏覽器按同意 / on 連好了 / expired 要重新連接 / error (看 msg)"""

    def __init__(self, path, port, session):
        self.path = Path(path)
        self.redirect = f"http://127.0.0.1:{port}/spotify/callback"
        self.session = session          # async () -> aiohttp.ClientSession
        self.client_id = self.refresh = ""
        self.access, self.access_until = "", 0.0
        self.pending = None             # 正在等同意：{"id", "state", "verifier", "until"}
        self.pause_until = 0.0
        self.msg = ""
        self.status = "off"
        self.lock = asyncio.Lock()
        try:
            d = json.loads(_dpapi(self.path.read_bytes(), False))
            self.client_id, self.refresh = d["client_id"], d["refresh"]
            self.status = "on"
        except FileNotFoundError:
            pass
        except Exception:
            self.status, self.msg = "expired", "登入資料讀不了，請重新連接"

    def view(self):
        if self.pending and time.time() > self.pending["until"]:
            self.pending, self.status, self.msg = None, "on" if self.refresh else "off", "" if self.refresh else "等太久沒有按同意，請再試一次"
        return {"status": self.status, "msg": self.msg, "redirect": self.redirect}

    def _save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_bytes(_dpapi(json.dumps({"client_id": self.client_id, "refresh": self.refresh}).encode(), True))
        tmp.replace(self.path)

    # ───── 連接 ─────
    def begin(self, client_id):
        """回傳要在瀏覽器打開的網址；Client ID 格式不對 → None。"""
        cid = (client_id or "").strip() or self.client_id
        if not re.fullmatch(r"[0-9a-fA-F]{32}", cid):
            self.msg = "Client ID 是 32 個英文數字，請整串複製"
            if self.status != "on":
                self.status = "error"
            return None
        verifier = secrets.token_urlsafe(64)
        self.pending = {"id": cid, "state": secrets.token_urlsafe(24), "verifier": verifier, "until": time.time() + 600}
        self.status, self.msg = "wait", ""
        ch = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        return AUTH + "?" + urllib.parse.urlencode({
            "client_id": cid, "response_type": "code", "redirect_uri": self.redirect, "scope": SCOPE,
            "state": self.pending["state"], "code_challenge_method": "S256", "code_challenge": ch})

    async def finish(self, query):
        """瀏覽器帶著結果回來。回傳 (成功, 給使用者看的話)。"""
        p = self.pending
        if not p or time.time() > p["until"] or not secrets.compare_digest(str(query.get("state") or "").encode(), p["state"].encode()):
            return False, "這個連結已經過期了，請回 Hummi 再按一次「連接」。"
        self.pending = None

        def fail(m):
            self.status, self.msg = ("on" if self.refresh else "error"), m
            return False, m
        if query.get("error") or not query.get("code"):
            return fail("沒有按同意，所以沒有連接。")
        try:
            http = await self.session()
            async with http.post(TOKEN, data={"grant_type": "authorization_code", "code": query["code"], "redirect_uri": self.redirect,
                                              "client_id": p["id"], "code_verifier": p["verifier"]}) as r:
                d = await r.json(content_type=None)
                if r.status != 200 or not d.get("refresh_token"):
                    print("[spotify] 連接失敗", r.status, str((d or {}).get("error"))[:60], flush=True)
                    return fail("Spotify 沒有接受，請檢查 Client ID 和 Redirect URI 有沒有貼對。")
        except Exception as e:
            print("[spotify]", type(e).__name__, flush=True)
            return fail("連不上 Spotify，請稍後再試。")
        self.client_id, self.refresh = p["id"], d["refresh_token"]
        self._token(d)
        self.status, self.msg, self.pause_until = "on", "", 0.0
        self._save()
        return True, "連好了！可以關掉這一頁，回到 Hummi。"

    def disconnect(self):
        self.client_id = self.refresh = self.access = self.msg = ""
        self.access_until, self.pending, self.status = 0.0, None, "off"
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass

    def _token(self, d):
        self.access, self.access_until = d.get("access_token") or "", time.time() + float(d.get("expires_in") or 3600) - 60

    async def _renew(self):
        http = await self.session()
        old = self.refresh
        async with http.post(TOKEN, data={"grant_type": "refresh_token", "refresh_token": old, "client_id": self.client_id}) as r:
            d = await r.json(content_type=None) or {}
            if self.refresh != old:
                return False  # 這段時間使用者重新連接 / 中斷了
            if r.status == 200 and d.get("access_token"):
                self._token(d)
                if d.get("refresh_token") and d["refresh_token"] != self.refresh:  # 會換新的，舊的馬上失效
                    self.refresh = d["refresh_token"]
                    self._save()
                return True
            if d.get("error") == "invalid_grant":  # 過期 (半年) 或使用者取消了授權
                self.disconnect()
                self.status, self.msg = "expired", "連接過期了，請重新連接"
            elif d.get("error") == "invalid_client":
                self.pause_until, self.msg = time.time() + 3600, "Spotify 不認得這個 Client ID，請重新連接"
            else:
                self._wait(r)
            return False

    def _wait(self, r, least=60):
        try:
            s = float(r.headers.get("Retry-After") or 0)
        except ValueError:
            s = 0
        self.pause_until = time.time() + max(least, min(s, 86400))

    @staticmethod
    def _cover(t):
        """封面網址：640 像素那張。只收 Spotify 自己的圖片主機。"""
        ims = [x for x in (t.get("album") or {}).get("images") or [] if x.get("url")]
        ims.sort(key=lambda x: abs((x.get("width") or 0) - 640))
        for x in ims:
            u = urllib.parse.urlsplit(str(x["url"]))
            if u.scheme == "https" and (u.hostname or "").endswith((".scdn.co", ".spotifycdn.com")):
                return str(x["url"])
        return ""

    # ───── 問接下來播什麼 ─────
    async def upcoming(self, title, artist):
        """現在播的是 title / artist：回傳後面幾首 [{"title","artist","album","duration"}]；不知道 → []。
        使用者可能在手機上播別的：跟這台電腦正在播的對不起來就不算。"""
        if not self.refresh or time.time() < self.pause_until:
            return []
        async with self.lock:
            try:
                for again in (True, False):
                    if (not self.access or time.time() > self.access_until) and not await self._renew():
                        return []
                    http = await self.session()
                    async with http.get(QUEUE, headers={"Authorization": f"Bearer {self.access}"}) as r:
                        if r.status == 401 and again:
                            self.access = ""
                            continue
                        if r.status == 403:
                            self.pause_until, self.msg = time.time() + 3600, "Spotify 不給這個帳號讀取播放佇列 (要 Premium)"
                            return []
                        if r.status != 200:
                            self._wait(r)
                            return []
                        d = await r.json(content_type=None) or {}
                        break
                else:
                    return []
            except Exception as e:
                print("[spotify]", type(e).__name__, flush=True)   # 只印種類：訊息裡可能有網址參數
                self.pause_until = time.time() + 60
                return []
        self.msg = ""
        names = lambda t: [a.get("name") or "" for a in t.get("artists") or []]  # noqa: E731
        cur = d.get("currently_playing") or {}
        if not _same(cur.get("name"), title) or (artist and names(cur) and not any(_same(n, artist) or n.casefold() in artist.casefold() for n in names(cur) if n)):
            return []
        out = []
        for i, t in enumerate(d.get("queue") or []):
            a = names(t)
            if t.get("type", "track") != "track" or not t.get("name") or not a or not t.get("duration_ms"):
                continue
            # Windows 媒體資訊只給第一位歌手：用一樣的寫法，換歌時才對得上
            it = {"title": t["name"], "artist": a[0], "album": (t.get("album") or {}).get("name") or "", "duration": t["duration_ms"] / 1000,
                  "art": self._cover(t), "first": i == 0}   # first = 真的是下一首 (單曲重複時，下一首還是現在這首)
            if not (_same(it["title"], title) and _same(it["artist"], artist)) and not any(_same(it["title"], x["title"]) and _same(it["artist"], x["artist"]) for x in out):
                out.append(it)
            if len(out) >= AHEAD:
                break
        return out
