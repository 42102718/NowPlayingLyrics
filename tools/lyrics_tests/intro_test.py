"""伴奏「聽片頭自動對齊」的測試：用假的播放器音量表模擬各種情況 (不用網路、不用真的播歌)。
python tools/lyrics_tests/intro_test.py"""
import asyncio, os, sys, tempfile, time, types, warnings
warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "app"))
import server, song_align

fails = []


def check(name, cond, info=""):
    print(("OK  " if cond else "BAD ") + name + (f"  ({info})" if info else ""))
    if not cond:
        fails.append(name)


sent = []


async def fake_bc(m):
    sent.append(m)
server.broadcast = fake_bc

LINES = [{"t": 1.0 + 4 * i, "text": f"l{i}"} for i in range(40)]


class Player:
    """假的播放器：時間照真的時間走 (可以加速)，前 intro 秒完全無聲。"""
    def __init__(self, intro, start=0.0, speed=2.0, seek_at=None):
        self.intro, self.start, self.speed, self.seek_at = intro, start, speed, seek_at
        self.t0 = time.monotonic()

    def pos(self):
        p = self.start + (time.monotonic() - self.t0) * self.speed
        if self.seek_at and p > self.seek_at:
            p += 30  # 拖進度條
        return p

    def peak(self, app):
        return 0.0 if self.pos() < self.intro else 0.4


async def run(intro, *, start=0.0, seek_at=None, lyrics_first=True, user_rec=None, title="【カラオケ】テスト / 歌手【ガイドなし】"):
    server.ALIGN = song_align.SongAlign(os.path.join(tempfile.mkdtemp(), "a.json"))
    server.INTRO.clear()
    pl = Player(intro, start, seek_at=seek_at)
    sys.modules["audio_ctl"] = types.SimpleNamespace(peak=pl.peak)
    server.now_pos = pl.pos
    track = {"track_id": title + str(intro), "title": title, "artist": "ch", "app": "chrome.exe", "playing": True,
             "position": 0, "ts": time.time(), "duration": 200}
    server.state["track"] = track
    res = {"source": "LRCLIB", "synced": True, "lines": [dict(l) for l in LINES], "inst": True}
    if user_rec:
        lyr0 = server.ALIGN.apply({"track_id": track["track_id"], **res, "lines": [dict(l) for l in LINES]}, track)
        server.ALIGN.tap(lyr0, track, user_rec, index=0)
    if lyrics_first:
        server.state["lyrics"] = server.ALIGN.apply({"track_id": track["track_id"], **res}, track)
        await server.watch_intro(track)
    else:
        server.state["lyrics"] = None
        await server.watch_intro(track)
        server.state["lyrics"] = server.ALIGN.apply({"track_id": track["track_id"], **res}, track)
        await server.apply_intro(track["track_id"])
    lyr = server.state["lyrics"]
    return lyr["lines"][0]["t"] - LINES[0]["t"], lyr.get("align") or {}, track


async def main():
    d, a, _ = await run(4.2)
    check("片頭 4.2 秒：歌詞往後移約 3.9 秒", 3.5 < d < 4.3 and a.get("auto"), f"移 {d:.2f}s")
    d, a, _ = await run(4.2, lyrics_first=False)
    check("片頭先量到、歌詞後找到：一樣會移", 3.5 < d < 4.3, f"移 {d:.2f}s")
    d, a, _ = await run(0.3)
    check("沒有片頭 (一開始就有聲音)：不動", d == 0, f"移 {d:.2f}s")
    d, a, _ = await run(4.2, start=60)
    check("不是從頭播 (從 60 秒開始)：不量", d == 0)
    d, a, _ = await run(9.0, seek_at=3)
    check("量的時候拖了進度條：不量", d == 0)
    d, a, _ = await run(4.2, user_rec=10.0)
    check("自己對齊過：以自己的為準，不自動移", abs(d - 8.85) < 0.05, f"移 {d:.2f}s")
    # 自動移了之後按重設：下次播同一首不要再自動移
    d, a, track = await run(4.2)
    lyr = server.state["lyrics"]
    server.ALIGN.reset(lyr, track)
    lyr2 = server.ALIGN.apply({"track_id": track["track_id"], "source": "LRCLIB", "synced": True,
                               "lines": [dict(l) for l in LINES], "inst": True}, track)
    server.state["lyrics"] = lyr2
    server.INTRO[track["track_id"]] = 4.2
    await server.apply_intro(track["track_id"])
    check("按過重設：下次不再自動移", lyr2["lines"][0]["t"] == LINES[0]["t"])
    # 自動移了之後自己再點一句：以自己點的為準 (自動的點不算進去)
    d, a, track = await run(4.2)
    lyr = server.state["lyrics"]
    server.ALIGN.tap(lyr, track, 30.0, index=5)
    check("自動移過再自己點：以點的為準", abs(lyr["lines"][5]["t"] - 29.85) < 0.01 and not lyr["align"].get("auto"),
          f"第 6 句 {lyr['lines'][5]['t']}")
    # 不是伴奏 (一般歌)：apply_intro 不動
    server.state["lyrics"] = server.ALIGN.apply({"track_id": track["track_id"], "source": "x", "synced": True,
                                                 "lines": [dict(l) for l in LINES]}, track)
    server.INTRO[track["track_id"]] = 5.0
    await server.apply_intro(track["track_id"])
    check("一般歌 (不是伴奏)：不自動移", server.state["lyrics"]["lines"][0]["t"] == LINES[0]["t"])
    # 改了速度的伴奏 (scaled)：不移
    server.state["lyrics"] = server.ALIGN.apply({"track_id": track["track_id"], "source": "x", "synced": True, "inst": True,
                                                 "scaled": 1.2, "lines": [dict(l) for l in LINES]}, track)
    await server.apply_intro(track["track_id"])
    check("改速的伴奏：不自動移", server.state["lyrics"]["lines"][0]["t"] == LINES[0]["t"])
    # 第二次播 (記住了)：一開始就套用
    d, a, track = await run(6.0)
    again = server.ALIGN.apply({"track_id": "x2", "source": "LRCLIB", "synced": True, "lines": [dict(l) for l in LINES], "inst": True}, track)
    check("再播一次：一找到歌詞就已經移好", 5.3 < again["lines"][0]["t"] - LINES[0]["t"] < 6.1)
    check("有提示訊息", any(m.get("kind") == "auto" for m in sent))
    print(f"\n{'全部通過' if not fails else '失敗: ' + ', '.join(fails)}")

asyncio.run(main())
sys.exit(1 if fails else 0)
