"""聽歌辨識實測：錄正在播的播放器 (只錄那個程式，不錄麥克風、遊戲) 12 秒，送到 AudD 認是哪首歌、播到第幾秒。
用來試伴奏 / 卡拉 OK / 翻唱影片認不認得出來，以及回傳的秒數準不準。
  python tools/lyrics_tests/recognize_test.py            (錄正在播的 Chrome / Spotify…)
  AUDD_TOKEN=xxx python ...                              (沒給就用 AudD 文件裡的 test)
只印歌名、歌手、秒數，不存錄音。"""
import asyncio, io, json, os, sys, time, urllib.request, uuid, wave
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "app"))
import numpy as np
import procloop
from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M

SECS = 12


async def playing():
    mgr = await M.request_async()
    for s in mgr.get_sessions():
        if s.get_playback_info().playback_status == 4:
            p = await s.try_get_media_properties_async()
            return s, p
    return None, None


def record(app_id, secs):
    exe = procloop.exe_for_app(app_id)
    pid = procloop.root_pid(exe) if exe else None
    if not pid:
        raise SystemExit(f"找不到 {app_id} 的程序")
    cap = procloop.ProcessLoopback(pid)
    cap.start()
    buf = []
    t = time.time()
    while time.time() - t < secs:
        buf.append(cap.read(0.25))
    cap.close()
    return np.concatenate(buf)


def wav(x):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(procloop.SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return b.getvalue()


def audd(data, token):
    bd = uuid.uuid4().hex
    body = (f"--{bd}\r\nContent-Disposition: form-data; name=\"api_token\"\r\n\r\n{token}\r\n"
            f"--{bd}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.wav\"\r\nContent-Type: audio/wav\r\n\r\n").encode() \
        + data + f"\r\n--{bd}--\r\n".encode()
    r = urllib.request.Request("https://api.audd.io/", data=body, headers={"Content-Type": f"multipart/form-data; boundary={bd}"})
    with urllib.request.urlopen(r, timeout=30) as x:
        return json.loads(x.read())


async def main():
    s, p = await playing()
    if not s:
        raise SystemExit("現在沒有在播放的東西")
    app = s.source_app_user_model_id
    print(f"播放器：{app}　標題：{p.title}　頻道/歌手：{p.artist}")
    tl = s.get_timeline_properties()
    pos0 = tl.position.total_seconds()
    from datetime import datetime, timezone
    if tl.last_updated_time.year > 1601:
        pos0 += (datetime.now(timezone.utc) - tl.last_updated_time).total_seconds()
    x = await asyncio.to_thread(record, app, SECS)
    peak = float(np.abs(x).max()) if len(x) else 0
    print(f"錄了 {len(x) / procloop.SR:.1f} 秒 (開始時播到 {pos0:.1f} 秒，音量峰值 {peak:.3f})")
    t = time.time()
    tf = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".audd_token")  # 自己的金鑰放這個檔案 (不 commit)
    token = os.environ.get("AUDD_TOKEN") or (open(tf, encoding="utf-8").read().strip() if os.path.exists(tf) else "test")
    print("金鑰：", "自己的" if token != "test" else "文件裡的 test")
    d = audd(wav(x), token)
    r = d.get("result")
    if d.get("status") != "success":
        print("AudD 錯誤：", d.get("error"))
    elif not r:
        print(f"認不出來 ({time.time() - t:.1f} 秒)")
    else:
        mm, ss = (r.get("timecode") or "0:0").split(":")[-2:]
        tc = int(mm) * 60 + int(ss)
        print(f"認出來：{r.get('title')} / {r.get('artist')}　原曲第 {tc} 秒 (影片第 {pos0:.0f} 秒 → 差 {pos0 - tc:+.0f} 秒)　{time.time() - t:.1f} 秒")

asyncio.run(main())
