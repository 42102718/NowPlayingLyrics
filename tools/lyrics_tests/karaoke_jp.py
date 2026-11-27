"""日文伴奏 / 卡拉 OK 影片的測試 (YouTube 上常見的標題樣子)：
- 認得出是伴奏，從標題拆出原本的歌名和原唱 (頻道名稱不是原唱)
- 找到的是原曲的歌詞 (跟直接查原曲找到的是同一首)
- 長度只差幾秒 (前面多了片頭) 不會被拉長
只印統計數字，不印歌詞。要連網路，約 3～5 分鐘。
python tools/lyrics_tests/karaoke_jp.py"""
import asyncio, os, sys, time, warnings
warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "app"))
import server
# (播放器歌名, 歌手/頻道, 原曲歌名, 原唱, 來源 yt=YouTube sp=Spotify, 片頭多幾秒[, 原曲長度])
C = [
 ("【カラオケ】マリーゴールド / あいみょん【歌詞付き・ガイドなし】", "カラオケ歌っちゃ王", "マリーゴールド", "あいみょん", "yt", 4, 307),  # 原曲 5:07 (網站上有短版，長度不能用查的)
 ("【ニコカラ】アイドル / YOASOBI【off vocal】", "ニコカラ職人", "アイドル", "YOASOBI", "yt", 6),
 ("Lemon (Instrumental)", "米津玄師", "Lemon", "米津玄師", "sp", 0),
 ("残響散歌 (Instrumental)", "Aimer", "残響散歌", "Aimer", "sp", 0),
 ("【カラオケ】新時代 - Ado【原曲キー】", "カラオケ JOY", "新時代", "Ado", "yt", 3),
 ("【カラオケ】Pretender / Official髭男dism【原曲キー±0】", "JOYSOUND", "Pretender", "Official髭男dism", "yt", 5),
 ("ドライフラワー / 優里 (カラオケ) 歌詞付き", "karaoke ch", "ドライフラワー", "優里", "yt", 2),
 ("【歌なし】怪獣の花唄 / Vaundy【オフボーカル】", "歌なし倉庫", "怪獣の花唄", "Vaundy", "yt", 8),
 ("カタオモイ - Aimer (Karaoke Version)", "Sing King", "カタオモイ", "Aimer", "yt", 3),
 ("【-2キー】水平線 / back number【カラオケ】", "キー変更カラオケ", "水平線", "back number", "yt", 4),
 ("【ガイドメロディ付き】Ref:rain / Aimer【カラオケ】", "ガイド付きカラオケ", "Ref:rain", "Aimer", "yt", 5),
 ("【カラオケ】唱 / Ado【ガイドなし・字幕付き】", "カラオケ歌っちゃ王", "唱", "Ado", "yt", 4),
 ("【カラオケ】 怪物 / YOASOBI 【歌詞付きフル】", "x karaoke", "怪物", "YOASOBI", "yt", 6),
 ("夜に駆ける (Instrumental)", "YOASOBI", "夜に駆ける", "YOASOBI", "sp", 0),
 ("白日 (off vocal)", "King Gnu", "白日", "King Gnu", "sp", 0),
 ("【カラオケ】ベテルギウス / 優里", "カラオケ歌っちゃ王", "ベテルギウス", "優里", "yt", 4),
 ("【カラオケ】うっせぇわ / Ado【ガイドなし】", "カラオケ歌っちゃ王", "うっせぇわ", "Ado", "yt", 3),
 ("【カラオケ】青と夏 / Mrs. GREEN APPLE【ガイドなし】", "カラオケ歌っちゃ王", "青と夏", "Mrs. GREEN APPLE", "yt", 4),
 ("【ニコカラ】千本桜【off vocal】", "ニコカラ", "千本桜", "黒うさP", "yt", 5),
 ("【カラオケ】シル・ヴ・プレジデント / P丸様。【ガイドなし】", "カラオケ歌っちゃ王", "シル・ヴ・プレジデント", "P丸様。", "yt", 3),
]
async def main():
    L = server.lyrics
    bad = []
    for t, a, ot, oa, src, intro, *known in C:
        L.cache.clear()
        ref, _ = await server.resolve_lyrics({"title": ot, "artist": oa, "album": "", "duration": 0, "source": "Spotify", "app": "Spotify.exe", "track_id": ot}, "music")
        od = 0
        try:
            cs = await L.search(ot, oa)
            ds = sorted(c["duration"] for c in cs if c.get("duration") and server.title_matches(ot, c.get("title")))
            od = ds[len(ds)//2] if ds else 0
        except Exception: pass
        od = known[0] if known else od
        dur = (od or 200) + intro
        tr = {"title": t, "artist": a, "album": "", "duration": dur, "track_id": t,
              "source": "瀏覽器" if src == "yt" else "Spotify", "app": "chrome.exe" if src == "yt" else "Spotify.exe"}
        L.cache.clear()
        kind = server.media_kind(tr)
        res, inst = await server.resolve_lyrics(tr, kind)
        same = "?"
        if res.get("synced") and ref.get("synced"):
            same = "同一首" if server._same_song(server._sung(ref["lines"]), server._sung(res["lines"])) else "不同歌!"
        f = lambda r: (r.get("lines") or [{}])[0].get("t") if r.get("synced") else None
        first_ref = next((l["t"] for l in ref.get("lines", []) if (l.get("text") or "").strip()), None) if ref.get("synced") else None
        first_res = next((l["t"] for l in res.get("lines", []) if (l.get("text") or "").strip()), None) if res.get("synced") else None
        ok = bool(res.get("synced")) and same != "不同歌!" and inst == ot and not (res.get("scaled") and abs(dur - od) < 15)
        if not ok:
            bad.append(ot)
        print(("OK  " if ok else "BAD ") + f"{ot[:14]:16} kind={kind:5} inst={inst!r:22.22} {str(res.get('source'))[:10]:10} synced={bool(res.get('synced'))!s:5} "
              f"scaled={res.get('scaled')} 原曲{od:.0f}s→{dur:.0f}s 第一句 原{first_ref} / 現{first_res} {same}", flush=True)
    print(chr(10) + f"{len(C) - len(bad)}/{len(C)} OK" + ("" if not bad else "  BAD: " + ", ".join(bad)))
    await (await L.session()).close()
asyncio.run(main())
