"""伴奏自動對時實測：播一首伴奏 / 卡拉 OK (最好從頭播)，這個程式會
  1. 找原曲的 Apple 試聽片段、問雲端片段在原曲的哪裡
  2. 只錄那個播放器的聲音 (不存檔、不上傳)，每 8 秒跟片段比一次和弦
  3. 印出算出來的「歌詞要移幾秒、速度差多少」和分數
只印數字，不印歌詞。
  python tools/lyrics_tests/autoalign_live.py            (預設問本機 wrangler dev :8788)
  CLOUD_URL=https://hummi-fix.hummi-fix.workers.dev python ...
  加 --save 會把錄到的和弦走向 (不是聲音) 存成 .npz 給離線調參數用"""
import asyncio, os, sys, threading, time, warnings
warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "app"))
import numpy as np
import server
import auto_align as AA
import procloop
from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M

URL = os.environ.get("CLOUD_URL", "http://127.0.0.1:8788")


async def playing():
    mgr = await M.request_async()
    for s in mgr.get_sessions():
        if s.get_playback_info().playback_status == 4:
            return s, await s.try_get_media_properties_async()
    return None, None


def pos_of(s):
    from datetime import datetime, timezone
    tl = s.get_timeline_properties()
    p = tl.position.total_seconds()
    if tl.last_updated_time.year > 1601 and s.get_playback_info().playback_status == 4:
        p += (datetime.now(timezone.utc) - tl.last_updated_time).total_seconds()
    return p, tl.end_time.total_seconds()


async def main():
    s, p = await playing()
    if not s:
        raise SystemExit("現在沒有在播放的東西")
    app = s.source_app_user_model_id
    pos, dur = pos_of(s)
    track = {"title": p.title, "artist": p.artist, "album": p.album_title or "", "duration": dur, "track_id": p.title,
             "source": "x", "app": app}
    print(f"播放器 {app}　長度 {dur:.0f}s　現在 {pos:.0f}s")
    lyr, inst = await server.resolve_lyrics(track, "video")
    if not lyr.get("synced"):
        raise SystemExit("找不到同步歌詞")
    print("伴奏" if lyr.get("inst") else "不是伴奏 (照樣測)", "歌詞來源", lyr.get("source"), "縮放", lyr.get("scaled"))
    k = float(lyr.get("scaled") or 1.0)
    orig = [(l["t"] / k, l["text"]) for l in server._sung(lyr["lines"])]
    title, singer = server._auto_song(track, lyr)
    an = AA.Anchors(server.lyrics.session, URL, server._fnorm, server.UA)
    anc = await an.get(title, singer, dur, orig)
    if not anc:
        raise SystemExit("找不到原曲試聽片段")
    print("片段在原曲", anc["ds"])
    exe = procloop.exe_for_app(app)
    pid = procloop.root_pid(exe) if exe else None
    if not pid:
        import audio_ctl
        pid = audio_ctl.session_pid(app)
    lis = AA.Listener(pid, lambda: pos_of(s)[0], lambda: s.get_playback_info().playback_status == 4)
    threading.Thread(target=lis.run, daemon=True).start()
    t0 = time.monotonic()
    B = None
    while time.monotonic() - t0 < dur + 30:
        await asyncio.sleep(8)
        x, p0 = lis.audio()
        if x is None or len(x) < AA.SR * 34:
            continue
        tt = time.perf_counter()
        B = AA.chroma(x)
        peaks = AA.match(anc["A"], B)
        cost = time.perf_counter() - tt
        best = AA.combine([(sc, z, p0 + c, r, sh) for sc, z, c, r, sh in peaks], anc["ds"], 0.0, k)
        top = [(round(sc, 2), round(z, 1), round(p0 + c, 1), r, sh) for sc, z, c, r, sh in peaks[:3]]
        print(f"[{p0 + len(x) / AA.SR:5.0f}s] 計算 {cost * 1000:.0f}ms　前幾名 (分數, z, 片段在伴奏第幾秒, 速度, 移調) {top}　→ "
              f"{'a=%s b=%+.2f' % (best[0], best[1]) if best else '還沒有'}", flush=True)
        if "--save" in sys.argv:
            np.savez(os.path.join(HERE, ".autoalign_%d.npz" % int(t0)), A=anc["A"], B=B, p0=p0, ds=np.array(anc["ds"]), k=k)
    lis.stop = True
    await (await server.lyrics.session()).close()

asyncio.run(main())
