"""找到的歌詞「完不完整、時間準不準」的檢查。
每一首：照播放器的樣子跑一次完整的找歌詞流程，再把結果拿去跟所有來源的同一首歌比：
  - 有兩個以上網站一致的版本，找到的卻跟它不一樣 (漏句、中間空一段、時間偏掉) → BAD
  - 歌詞比歌早結束很多 (只有半首) → BAD
  - 中間空超過 25 秒、而且別的來源在那段有歌詞 → BAD
只印統計數字 (句數、秒數)，不印歌詞內容。

python tools/lyrics_tests/complete.py            # 全部
python tools/lyrics_tests/complete.py zh ja      # 只跑某幾類 (zh / ja / ko / en / traps / world)
"""
import asyncio, os, sys, time, warnings
warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "app"))
sys.path.insert(0, HERE)
import server

# (類別, 播放器歌名, 播放器歌手, 專輯)
EXTRA = [
    ("zh", "光", "陳粒", "如也"), ("zh", "奇妙能力歌", "陳粒", "如也"), ("zh", "易燃易爆炸", "陳粒", "小夢大半"),
    ("zh", "告白氣球", "周杰倫", ""), ("zh", "七里香", "周杰倫", ""), ("zh", "晴天", "周杰倫", ""),
    ("zh", "江南", "林俊傑", ""), ("zh", "修煉愛情", "林俊傑", ""), ("zh", "光年之外", "G.E.M. 鄧紫棋", ""),
    ("zh", "消愁", "毛不易", ""), ("zh", "演員", "薛之謙", ""), ("zh", "突然好想你", "五月天", ""), ("zh", "溫柔", "五月天", ""),
    ("zh", "愛人錯過", "告五人", ""), ("zh", "魚仔", "盧廣仲", ""), ("zh", "浪子回頭", "茄子蛋", ""), ("zh", "如果可以", "韋禮安", ""),
    ("zh", "年少有為", "李榮浩", ""), ("zh", "十年", "陳奕迅", ""), ("zh", "富士山下", "陳奕迅", ""), ("zh", "吻別", "張學友", ""),
    ("zh", "紅色高跟鞋", "蔡健雅", ""), ("zh", "遇見", "孫燕姿", ""), ("zh", "勇氣", "梁靜茹", ""), ("zh", "曖昧", "楊丞琳", ""),
    ("zh", "說謊", "林宥嘉", ""), ("zh", "王妃", "蕭敬騰", ""), ("zh", "聽海", "張惠妹", ""), ("zh", "飛鳥和蟬", "任然", ""),
    ("zh", "大魚", "周深", ""), ("zh", "我曾", "隔壁老樊", ""), ("zh", "听夜雨", "礼越", ""), ("zh", "四季予你", "程響", ""),
    ("zh", "有點甜", "汪蘇瀧", ""), ("zh", "往後餘生", "王貳浪", ""), ("zh", "可能", "程響", ""), ("zh", "孤勇者", "陳奕迅", ""),
    ("zh", "後來", "劉若英", ""), ("zh", "小酒窩", "林俊傑", ""), ("zh", "不為誰而作的歌", "林俊傑", ""),
    ("ja", "残響散歌", "Aimer", ""), ("ja", "カタオモイ", "Aimer", ""), ("ja", "Ref:rain", "Aimer", "Penny Rain"),
    ("ja", "アイドル", "YOASOBI", ""), ("ja", "白日", "King Gnu", ""), ("ja", "Pretender", "Official髭男dism", ""),
    ("ja", "水平線", "back number", ""), ("ja", "マリーゴールド", "あいみょん", ""), ("ja", "ドライフラワー", "優里", ""),
    ("ja", "新時代", "Ado", ""), ("ja", "怪獣の花唄", "Vaundy", ""), ("ja", "夜に駆ける", "YOASOBI", ""),
    ("ko", "밤편지", "IU", ""), ("ko", "Ditto", "NewJeans", ""), ("ko", "봄날", "BTS", ""), ("ko", "Hype Boy", "NewJeans", ""),
    ("ko", "봄여름가을겨울 (Still Life)", "BIGBANG", ""), ("ko", "LOVE DIVE", "IVE", ""),
    ("en", "Perfect", "Ed Sheeran", ""), ("en", "Someone Like You", "Adele", ""), ("en", "lovely", "Billie Eilish, Khalid", ""),
    ("en", "drivers license", "Olivia Rodrigo", ""), ("en", "Cruel Summer", "Taylor Swift", ""), ("en", "Die With A Smile", "Lady Gaga, Bruno Mars", ""),
    ("en", "Blinding Lights", "The Weeknd", ""), ("en", "Shape of You", "Ed Sheeran", ""),
]


CATS = {"zh", "ja", "ko", "en", "traps", "world"}


def cases(only):
    names = [x for x in only if x not in CATS]  # 不是分類的參數 = 只跑歌名含這些字的歌 (重跑沒過的幾首用)
    only = {x for x in only if x in CATS}
    if names and not only:
        only = set(CATS)
    out = list(EXTRA)
    if not only or "traps" in only:
        import traps
        out += [("traps", t, a, al) for cat, t, a, al, ct, ca, want in traps.CASES if want == "found"]
    if not only or "world" in only:
        import world
        out += [("world", t, a, "") for cc, t, a, ct, ca in world.CASES]
    out = [c for c in out if not only or c[0] in only]
    return [c for c in out if not names or any(n.lower() in c[1].lower() for n in names)]


async def duration_of(title, artist):
    """這首歌的長度：各來源「同歌名同歌手」的長度取中位數 (播放器會給，這裡只能用查的)。"""
    L = server.lyrics
    try:
        cs = await L.search(server.clean_title(title), server.clean_artist(artist))
    except Exception:
        return 0
    ds = [(c["source"], c["duration"]) for c in cs if c.get("duration") and 60 < c["duration"] < 900
          and server.title_matches(server.clean_title(title), c.get("title"))]
    if not ds:
        return 0
    # 取「最多不同網站都有」的長度 (差 2 秒內算同一個)；同一個網站的複製品只算一票 (酷狗常有 8 份一樣的短版)
    def score(d):
        near = [(s, x) for s, x in ds if abs(x - d) <= 2]
        return (len({s for s, x in near}), len(near))
    best = max((d for s, d in ds), key=score)
    near = sorted(x for s, x in ds if abs(x - best) <= 2)
    return near[len(near) // 2]


async def versions(title, artist, duration, mine):
    """所有來源裡、跟找到的是同一首的歌詞 (每份：來源, 句子)。"""
    L = server.lyrics
    cands, seen = [], set()
    for t, a in server.title_variants(title, artist, music=True)[:3]:
        try:
            for c in L.rank(await L.search(t, a, limit=12, duration=duration), t, a, duration):
                if (c["source"], c["id"]) not in seen:
                    seen.add((c["source"], c["id"]))
                    cands.append(c)
        except Exception:
            pass
    got = await asyncio.gather(*(L.fetch(c) for c in cands[:14]), return_exceptions=True)
    out = []
    for c, r in zip(cands, got):
        if isinstance(r, dict) and r.get("synced"):
            ls = server._sung(r["lines"])
            if len(ls) >= 4 and server._same_song(mine, ls):
                out.append((c["source"], ls))
    return out


def same_version(a, b):
    n_ok, t_ok = server._agree(a, b)
    return n_ok and t_ok is not False


async def main():
    only = set(sys.argv[1:])
    todo = cases(only)
    bad, t0 = [], time.time()
    for cat, title, artist, album in todo:
        server.lyrics.cache.clear()
        dur = await duration_of(title, artist) or 200
        track = {"title": title, "artist": artist, "album": album, "duration": dur, "source": "Spotify",
                 "app": "Spotify.exe", "track_id": title + artist}
        t1 = time.time()
        try:
            res, inst = await server.resolve_lyrics(track, server.media_kind(track))
        except Exception as e:
            res = {"error": repr(e)}
        took = time.time() - t1
        if not res.get("synced"):
            print(f"--  [{cat:5}] {title[:26]:28} / {artist[:16]:18} 沒有同步歌詞 ({res.get('source')})")
            continue
        mine = server._sung(res["lines"])
        vs = await versions(title, artist, dur, mine)
        problems = []
        # 大多數網站一致的版本
        fam = lambda x: "tencent" if x in ("kugou", "qq") else x  # 酷狗、QQ 同一家：算一票
        best, votes = None, 1
        for src, ls in vs:
            v = {fam(s2) for s2, ls2 in vs if ls2 is ls or same_version(ls, ls2)}
            if len(v) > votes:
                best, votes = ls, len(v)
        agree_srcs = {fam(s) for s, ls in vs if same_version(mine, ls)}
        half = best is not None and server._incomplete([{**l} for l in best], dur) and not server._incomplete(res["lines"], dur)
        if best is not None and not half and not same_version(mine, best) and len(agree_srcs) < votes:  # 多數那份只有半首：不算錯
            ta, tb = server._time_at(mine, server._FRACS), server._time_at(best, server._FRACS)
            d = sorted(y - x for x, y in zip(ta, tb))
            off = f"{d[len(d) // 2]:+.1f}s" if d else "?"
            problems.append(f"跟 {votes} 個網站的版本不同 (字數 {server._text_len(mine)} / 多數 {server._text_len(best)}，"
                            f"句數 {len(mine)} / {len(best)}，時間差 {off}，空白 {server._holes(mine, dur):.0f}s / {server._holes(best, dur):.0f}s)")
        if server._incomplete(res["lines"], dur):
            problems.append(f"只到 {mine[-1]['t']:.0f}s / 全長 {dur:.0f}s")
        ts = [l["t"] for l in mine]
        if best is not None and votes >= 2:
            for a, b in zip(ts, ts[1:]):
                if b - a > 25 and sum(1 for l in best if a + 3 < l["t"] < b - 3) >= 2:
                    problems.append(f"{a:.0f}s～{b:.0f}s 沒有字，但多數網站的版本有")
                    break
        tag = "BAD" if problems else "OK "
        if problems:
            bad.append(f"{cat}: {title} / {artist}")
        print(f"{tag} [{cat:5}] {title[:26]:28} / {artist[:16]:18} {str(res.get('source'))[:12]:12} {len(mine):3} 句 "
              f"{took:4.1f}s 對照 {len(vs)} 份" + ("　" + "；".join(problems) if problems else ""), flush=True)
    print(f"\n{len(todo) - len(bad)}/{len(todo)} OK ({time.time() - t0:.0f}s)")
    for b in bad:
        print("  BAD", b)
    await (await server.lyrics.session()).close()

if __name__ == "__main__":
    asyncio.run(main())
