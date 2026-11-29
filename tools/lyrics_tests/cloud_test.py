"""雲端共用修正的整合測試：Hummi ↔ 本機的測試伺服器 (cloud/fix 用 wrangler dev 開在 8788，管理密碼 testadmin)。
  cd cloud/fix && npx wrangler d1 execute hummi-fix --local --file=schema.sql
  npx wrangler dev --local --port 8788 --var ADMIN:testadmin --var SALT:s
  python tools/lyrics_tests/cloud_test.py
測：大家選的版本會被用上、大家對好的時間會被套用、自己的優先、扣掉「所有歌一起調」、關掉 / 連不上都不影響。
只印統計，不印歌詞。"""
import asyncio, os, sys, tempfile, time, uuid, warnings
warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "app"))
import server, song_align, cloud_fix

ok = bad = 0
def check(name, cond, info=""):
    global ok, bad
    print(("OK  " if cond else "BAD ") + name + ("" if cond else f"   {info}"), flush=True)
    ok += bool(cond); bad += not cond


async def main():
    server.config["cloud"] = {"enabled": True, "id": uuid.uuid4().hex, "admin": os.environ.get("CLOUD_ADMIN", "testadmin")}
    server.config["offset"] = 0.0
    server.ALIGN = song_align.SongAlign(os.path.join(tempfile.mkdtemp(), "a.json"))
    server.init_share()
    C = server.CLOUD
    C.url = os.environ.get("CLOUD_URL", "http://127.0.0.1:8788")  # 測真的伺服器：設 CLOUD_URL 和 CLOUD_ADMIN
    server.CLOUD_UP.delay = 0.2
    tag = uuid.uuid4().hex[:6]  # 每次測試用不同的「歌名」，伺服器上的舊資料不影響
    L = server.lyrics

    # ── 1. 換版本：有人把這首換成第 2 個搜尋結果 → 別人播的時候用那一份
    other = None
    for title, artist, dur in [("晴天", "周杰倫", 269), ("Lemon", "米津玄師", 255), ("小幸運", "田馥甄", 265),
                               ("告白氣球", "周杰倫", 215), ("說好不哭", "周杰倫", 222)]:
        try:
            cands = L.rank(await L.search(title, artist), title, artist, None, strict=False)
        except Exception as e:  # 網路不穩：換下一首試，不要整個測試當掉
            print("  搜尋失敗，換下一首", repr(e))
            continue
        cands = [c for c in cands if c.get("source") == "lrclib"]
        tr = {"title": title, "artist": artist, "album": "", "duration": dur, "track_id": "x1", "source": "Spotify", "app": "Spotify.exe"}
        L.cache.clear()
        auto_res, _ = await server.resolve_lyrics(tr)
        if not auto_res.get("synced"):
            continue
        sig_auto = song_align.signature(auto_res, auto_res["lines"])
        for c in cands[:8]:
            r = await L.fetch(c)
            if r and r.get("synced"):  # 清掉作詞作曲那幾行之後還是不一樣的版本
                r = server.traditionalize({**r, "lines": server.clean_lines(r["lines"], title, artist)})
            if r and r.get("synced") and song_align.signature(r, r["lines"]) != sig_auto:
                other = c; break
        if other:
            break
    print("  測試用的歌：", title, "版本數", len(cands))
    # 送到伺服器的歌名每次都不一樣：之前中途當掉的測試留下的投票 (別的安裝 ID 投的，收不回) 不影響這次
    tr = {**tr, "title": f"{title} {tag}"}
    C.cache.clear()
    check("找得到另一個版本來測", other is not None)
    if other:
        check("還沒人修：查不到", await C.get(tr["title"], artist) is None)
        await C.vote(tr["title"], artist, "pick", C.ref(other))
        C.cache.clear()
        fix = await C.get(tr["title"], artist)
        check("修了之後查得到", fix and fix.get("pick"), fix)
        res = await server.cloud_pick(fix, tr, auto_res)
        want = await L.fetch(other)
        want = server.traditionalize({**want, "lines": server.clean_lines(want["lines"], title, artist)})
        check("用的是大家選的那一份", res.get("cloud") and len(res["lines"]) > 0
              and abs(song_align.sung(res["lines"])[0][1] - song_align.sung(want["lines"])[0][1]) < 0.01, res.get("source"))
        res2 = await server.cloud_pick(fix, tr, {**auto_res, "override": True})
        check("自己手動選過的不換", not res2.get("cloud"))
        await C.vote(tr["title"], artist, "pick", "")
        C.cache.clear()
        check("收回後查不到", await C.get(tr["title"], artist) is None)

    # ── 2. 對齊：A 對好 → B 播同一首自動套用
    tr2 = {**tr, "track_id": "x2"}
    server.config["offset"] = 0.5  # A 的「所有歌一起調」是 +0.5：上傳時要扣掉
    lyrA = server.ALIGN.apply({"track_id": "x2", **auto_res, "lines": [dict(l) for l in auto_res["lines"]]}, tr2)
    s = song_align.sung(lyrA["lines"])
    i0, t0 = s[3]
    true_shift = 2.0  # 這首歌詞其實晚 2 秒
    for i, t in s[3:6]:
        server.ALIGN.tap(lyrA, tr2, t + true_shift + 0.5 + song_align.REACT, i, 0.5)
    bA = lyrA["align"]["b"]
    check("A 對齊後 b 包含自己的偏移 (≈2.5)", abs(bA - 2.5) < 0.1, bA)
    server.CLOUD_UP.set(tr2, lyrA["align"], 0.5)
    await server.CLOUD_UP.flush()
    C.cache.clear()
    fix2 = await C.get(tr2["title"], artist)
    check("上傳的時間扣掉了 A 的偏移 (≈2.0)", fix2 and abs(fix2["align"]["b"] - 2.0) < 0.1, fix2)
    # B：另一台電腦 (新的對齊檔)
    server.ALIGN = song_align.SongAlign(os.path.join(tempfile.mkdtemp(), "b.json"))
    server.config["offset"] = 0.0
    lyrB = server.ALIGN.apply({"track_id": "x2", **auto_res, "lines": [dict(l) for l in auto_res["lines"]]}, tr2)
    check("B 套用大家對好的時間", server.cloud_align(fix2, tr2, lyrB) and abs(lyrB["align"]["b"] - 2.0) < 0.1, lyrB.get("align"))
    check("B 的歌詞真的移了 2 秒", abs(song_align.sung(lyrB["lines"])[3][1] - (t0 + 2.0)) < 0.15)
    check("快取的原本歌詞沒被改到", abs(song_align.sung(auto_res["lines"])[3][1] - t0) < 0.001)
    check("聽片頭的自動對齊不會蓋掉大家對好的", not server.ALIGN.auto(lyrB, tr2, 5.0))
    # B 再播一次 (沒網路也記得)
    lyrB2 = server.ALIGN.apply({"track_id": "x2", **auto_res, "lines": [dict(l) for l in auto_res["lines"]]}, tr2)
    check("B 下次播 (不用再查) 也記得", abs(lyrB2["align"]["b"] - 2.0) < 0.1 and lyrB2["align"].get("auto") == "cloud", lyrB2["align"])
    # B 自己按對齊：以 B 為準，之後大家的也不蓋掉 B 的
    s2 = song_align.sung(lyrB2["lines"])
    server.ALIGN.tap(lyrB2, tr2, s2[5][1] + 1.0 + song_align.REACT, s2[5][0], 0.0)
    check("B 自己按的優先", lyrB2["align"].get("auto") in (False, None) and lyrB2["align"]["n"] >= 1, lyrB2["align"])
    lyrB3 = server.ALIGN.apply({"track_id": "x2", **auto_res, "lines": [dict(l) for l in auto_res["lines"]]}, tr2)
    check("B 對齊過之後大家的不蓋掉", not server.cloud_align(fix2, tr2, lyrB3))
    # B 按「重設這首」取消大家的：下次也不套
    server.ALIGN = song_align.SongAlign(os.path.join(tempfile.mkdtemp(), "c.json"))
    lyrC = server.ALIGN.apply({"track_id": "x2", **auto_res, "lines": [dict(l) for l in auto_res["lines"]]}, tr2)
    server.cloud_align(fix2, tr2, lyrC)
    server.ALIGN.reset(lyrC, tr2)
    lyrC2 = server.ALIGN.apply({"track_id": "x2", **auto_res, "lines": [dict(l) for l in auto_res["lines"]]}, tr2)
    check("按了「重設這首」下次不再套大家的", not server.cloud_align(fix2, tr2, lyrC2) and lyrC2["align"]["b"] == 0)
    # 版本不一樣不套
    other_sig = {**fix2, "align": {**fix2["align"], "sig": "別的版本"}}
    server.ALIGN = song_align.SongAlign(os.path.join(tempfile.mkdtemp(), "d.json"))
    lyrD = server.ALIGN.apply({"track_id": "x2", **auto_res, "lines": [dict(l) for l in auto_res["lines"]]}, tr2)
    check("歌詞版本不同不套用", not server.cloud_align(other_sig, tr2, lyrD))
    # 收回對齊 (重設 → a=1 b=0)
    server.CLOUD_UP.set(tr2, {"sig": lyrA["align"]["sig"], "a": 1.0, "b": 0.0, "g": 0}, 0.0)
    await server.CLOUD_UP.flush()
    C.cache.clear()
    check("重設後收回上傳的對齊", await C.get(tr2["title"], artist) is None)
    # 連按好幾下只送最後一次
    sent = []
    orig = C.vote
    async def spy(*a, **k): sent.append(a); return None
    C.vote = spy
    for b in (1.0, 1.5, 2.0):
        server.CLOUD_UP.set(tr2, {"sig": "s", "a": 1.0, "b": b, "g": 0}, 0.0)
        await asyncio.sleep(0.05)
    await asyncio.sleep(0.4)
    check("連按 3 下只送 1 次 (最後的)", len(sent) == 1 and sent[0][5] == 2.0, sent)
    sent.clear()
    server.CLOUD_UP.set({**tr2, "track_id": "y"}, {"sig": "s", "a": 1.0, "b": 3.0, "g": 0}, 0.0)
    await server.CLOUD_UP.flush("z")
    check("換歌時馬上送出上一首的", len(sent) == 1)
    sent.clear()
    server.CLOUD_UP.set({**tr2, "track_id": "y"}, {"sig": "s", "a": 1.0, "b": 0.0, "g": 0, "auto": True}, 0.0)
    await server.CLOUD_UP.flush("z")
    check("自動的 (聽片頭) 不當成修正送出", len(sent) == 1 and sent[0][3] == "", sent)
    C.vote = orig

    # ── 3. 關掉 / 連不上
    server.config["cloud"]["enabled"] = False
    C.cache.clear()
    check("關掉後不查", await C.get(tr2["title"], artist) is None and await C.vote(tr2["title"], artist, "pick", "") is None)
    server.config["cloud"]["enabled"] = True
    C.url = "http://127.0.0.1:1"
    t = time.time()
    r = await C.get("whatever " + tag, "x")
    check("連不上：很快放棄、不出錯", r is None and time.time() - t < 3.5, time.time() - t)
    t = time.time()
    r = await C.get("whatever2 " + tag, "x")
    check("連不上之後 5 分鐘內不再試 (不拖慢)", r is None and time.time() - t < 0.05)
    check("網頁拿不到安裝 ID 和管理密碼", server.public_config()["cloud"] == {"enabled": True})
    check("ref 不含歌詞內容", all(k in ("source", "id", "key", "title", "artist", "q_title", "q_artist")
                                for k in __import__("json").loads(cloud_fix.CloudFix.ref({"source": "lrclib", "id": 5, "lines": [1], "text": "x"}))))
    check("不支援的來源不送", cloud_fix.CloudFix.ref({"source": "import", "text": "abc"}) is None)
    print(f"\n{ok} OK / {bad} BAD")
    await C.close()
    await (await L.session()).close()

asyncio.run(main())
