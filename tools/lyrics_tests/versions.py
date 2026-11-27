"""同一首歌不同版本 (粵語版 / 國語版) 不能配錯；標題寫「[原曲歌手:…］」的伴奏要找得到原曲。
只印統計，不印歌詞。要連網路，約 1 分鐘。
python tools/lyrics_tests/versions.py"""
import asyncio, os, sys, warnings
warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "app"))
import server

ok = bad = 0
def check(name, cond, info=""):
    global ok, bad
    print(("OK  " if cond else "BAD ") + name + ("" if cond else f"   {info}"), flush=True)
    ok += bool(cond); bad += not cond


def tr(t, a, d):
    return {"title": t, "artist": a, "album": "", "duration": d, "track_id": t, "source": "Spotify", "app": "Spotify.exe"}


async def main():
    L = server.lyrics
    S = lambda r: server._sung(r["lines"])  # noqa: E731
    # 李佳薇〈甲乙丙丁〉：國語版、粵語版長度幾乎一樣，酷狗的粵語版歌名沒寫「粵語版」
    ref = {}
    for c in await L.search("甲乙丙丁", "李佳薇"):
        if c.get("source") == "netease" and c.get("title") in ("甲乙丙丁 (粤语版)", "甲乙丙丁 (你我怎么两清)"):
            ref["粵語" if "粤语" in c["title"] else "國語"] = await L.fetch(c)
    check("找得到兩個版本當標準答案", len(ref) == 2, list(ref))
    for t, want in [("甲乙丙丁Strangers", "國語"), ("甲乙丙丁Strangers - 粵語版", "粵語"), ("甲乙丙丁 (粵語版)", "粵語")]:
        L.cache.clear()
        r, _ = await server.resolve_lyrics(tr(t, "李佳薇", 209))
        got = [k for k, v in ref.items() if r.get("synced") and server._same_song(S(r), S(v))]
        check(f"{t} → {want}版", got == [want], got)
    # 標題版本字樣
    check("版本字樣：粵語版", server.version_tags("甲乙丙丁Strangers - 粵語版") == {"cant"})
    check("版本字樣：沒寫", server.version_tags("甲乙丙丁Strangers") == set())
    check("版本字樣：Live 不會被 Olive 誤認", server.version_tags("Olive") == set() and server.version_tags("晴天 (Live)") == {"live"})
    # 「[原曲歌手:…］」(括號不成對)
    for t, singer, base in [("長良川艶歌(カラオケ)[原曲歌手:五木ひろし］", "五木ひろし", "長良川艶歌"),
                            ("天城越え（カラオケ）［原曲歌手:石川さゆり］", "石川さゆり", "天城越え")]:
        check(f"拆出原唱 {singer}", server.orig_singer(t)[1] == singer and server.inst_title({"title": t, "artist": "歌っちゃ王"}) == base,
              (server.orig_singer(t), server.inst_title({"title": t, "artist": "x"})))
    L.cache.clear()
    r, inst = await server.resolve_lyrics(tr("長良川艶歌(カラオケ)[原曲歌手:五木ひろし］", "歌っちゃ王", 280))
    check("長良川艶歌 伴奏找得到原曲的同步歌詞", r.get("synced") and inst == "長良川艶歌", (r.get("source"), inst))
    print(f"\n{ok} OK / {bad} BAD")
    await (await L.session()).close()

asyncio.run(main())
