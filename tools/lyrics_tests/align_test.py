"""「按一下對齊」的測試：模擬各種按法 (準、手慢、按錯、改速、換版本、微調、重設、記住)。不用網路。
python tools/lyrics_tests/align_test.py"""
import os, random, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "app"))
import song_align as SA
sys.stdout.reconfigure(encoding="utf-8")

random.seed(7)
fails = []


def check(name, cond, info=""):
    print(("OK  " if cond else "BAD ") + name + (f"  ({info})" if info else ""))
    if not cond:
        fails.append(name)


def song(n=40, start=12.0, gap=4.0, src="lrclib"):
    lines, t = [], start
    for i in range(n):
        if i == 20:
            lines.append({"t": t, "text": ""})  # 間奏空白行
            t += 15
        lines.append({"t": round(t, 2), "text": f"line{i}", "w": [[t, 0.5, "a"], [t + 0.5, 0.5, "b"]]})
        t += gap + random.uniform(-0.6, 0.6)
    return {"track_id": "x", "source": src, "synced": True, "lines": lines}


def fresh(store, lyr, track):
    cache = [dict(l) for l in lyr["lines"]]
    return store.apply({**lyr, "lines": cache}, track), cache


def err(lyr, truth):
    """對齊後每句跟「真正的時間」差多少 (最大)。"""
    return max(abs(l["t"] - truth(r["t"])) for l, r in zip(lyr["lines"], BASE["lines"]) if l["text"])


def press(store, lyr, track, true_t, late=0.15, index=None):
    """真正在 true_t 開始唱，使用者晚 late 秒按。"""
    return store.tap(lyr, track, true_t + late, index)


tmp = tempfile.mkdtemp()
path = os.path.join(tmp, "a.json")
tr = {"title": "歌", "artist": "人"}
BASE = song()
sung = [l for l in BASE["lines"] if l["text"]]

# 1. 伴奏前面多 7 秒：按第一句 (手慢 0.15)
st = SA.SongAlign(path)
lyr, cache = fresh(st, BASE, tr)
shift = lambda t: t + 7
r = press(st, lyr, tr, shift(sung[0]["t"]), index=lyr["lines"].index(next(l for l in lyr["lines"] if l["text"])))
check("片頭多 7 秒，按一下就對", err(lyr, shift) < 0.05, f"誤差 {err(lyr, shift):.3f}s")
check("快取裡的歌詞沒被改到", cache[0]["t"] == BASE["lines"][0]["t"])
check("逐字時間一起移", abs(lyr["lines"][0]["w"][0][0] - shift(BASE["lines"][0]["w"][0][0])) < 0.01)

# 2. 沒指定哪一句：偏差小於半句，自動找最近的那句
st = SA.SongAlign(os.path.join(tmp, "b.json"))
lyr, _ = fresh(st, BASE, tr)
sh = lambda t: t - 1.3
press(st, lyr, tr, sh(sung[10]["t"]))
check("早 1.3 秒，按一下 (找最近的句子)", err(lyr, sh) < 0.05, f"誤差 {err(lyr, sh):.3f}s")

# 3. 手按的誤差：每次 ±0.25 秒，按 5 次 → 中位數
st = SA.SongAlign(os.path.join(tmp, "c.json"))
lyr, _ = fresh(st, BASE, tr)
sh = lambda t: t + 2.0
for k in (3, 8, 13, 18, 25):
    press(st, lyr, tr, sh(sung[k]["t"]), late=0.15 + random.uniform(-0.25, 0.25))
e = err(lyr, sh)
check("按 5 次、每次手抖 ±0.25 秒", e < 0.2 and lyr["align"]["a"] == 1.0, f"誤差 {e:.3f}s a={lyr['align']['a']}")

# 4. 按錯一次 (按到別句)，再按對：以新的為準
st = SA.SongAlign(os.path.join(tmp, "d.json"))
lyr, _ = fresh(st, BASE, tr)
sh = lambda t: t + 0.8
press(st, lyr, tr, sh(sung[5]["t"]) + 3.5)   # 按錯：晚了 3.5 秒
press(st, lyr, tr, sh(sung[9]["t"]))        # 再按對
e = err(lyr, sh)
check("按錯一次再按對", e < 0.2, f"誤差 {e:.3f}s 點={lyr['align']['n']}")

# 5. 伴奏改速 (慢 4%) + 片頭 3 秒：前段、後段各按一下
st = SA.SongAlign(os.path.join(tmp, "e.json"))
lyr, _ = fresh(st, BASE, tr)
sp = lambda t: t * 1.04 + 3
press(st, lyr, tr, sp(sung[1]["t"]), index=[i for i, l in enumerate(lyr["lines"]) if l["text"]][1])
e1 = err(lyr, sp)
idx35 = [i for i, l in enumerate(lyr["lines"]) if l["text"]][35]
press(st, lyr, tr, sp(sung[35]["t"]), index=idx35)
e2 = err(lyr, sp)
check("改速 4%：前後各按一下後速度也對", e2 < 0.1 and abs(lyr["align"]["a"] - 1.04) < 0.005,
      f"只按一下 {e1:.2f}s → 兩下 {e2:.3f}s a={lyr['align']['a']:.4f}")

# 6. 記住：重開 (重新讀檔)、同一版本自動套用
st2 = SA.SongAlign(os.path.join(tmp, "e.json"))
lyr2, _ = fresh(st2, BASE, tr)
check("重開後同一首自動套用", err(lyr2, sp) < 0.1, f"誤差 {err(lyr2, sp):.3f}s")
# 換了別的歌詞版本：不套用
other = song(src="netease")
lyr3 = st2.apply({**other, "lines": [dict(l) for l in other["lines"]]}, tr)
check("換別的歌詞版本：不套用舊的對齊", lyr3["align"]["a"] == 1.0 and lyr3["align"]["b"] == 0
      and lyr3["lines"][0]["t"] == other["lines"][0]["t"])
# 別首歌不受影響
lyr4 = st2.apply({**BASE, "lines": [dict(l) for l in BASE["lines"]]}, {"title": "別首", "artist": "人"})
check("別首歌不受影響", lyr4["align"]["b"] == 0)

# 7. 微調、重設
st = SA.SongAlign(os.path.join(tmp, "f.json"))
lyr, _ = fresh(st, BASE, tr)
st.nudge(lyr, tr, 0.5); st.nudge(lyr, tr, 0.5)
check("還沒按過也能微調 +1 秒", abs(lyr["lines"][0]["t"] - BASE["lines"][0]["t"] - 1.0) < 0.01)
lyrb, _ = fresh(SA.SongAlign(os.path.join(tmp, "f.json")), BASE, tr)
check("微調也記得住", abs(lyrb["lines"][0]["t"] - BASE["lines"][0]["t"] - 1.0) < 0.01)
press(st, lyr, tr, sung[12]["t"] + 1.0)   # 微調後再按：不跑掉
check("微調後再按一下不跑掉", err(lyr, lambda t: t + 1.0) < 0.05)
st.reset(lyr, tr)
check("重設回原本", err(lyr, lambda t: t) < 0.01 and lyr["align"]["n"] == 0)
lyrc, _ = fresh(SA.SongAlign(os.path.join(tmp, "f.json")), BASE, tr)
check("重設後重開也是原本", lyrc["align"]["b"] == 0)

# 8. 沒同步歌詞 / AI 歌詞：不處理
st = SA.SongAlign(os.path.join(tmp, "g.json"))
plain = st.apply({"source": "x", "synced": False, "lines": [{"t": None, "text": "a"}]}, tr)
check("沒同步歌詞：按了不會壞", st.tap(plain, tr, 10) is None)
ai = st.apply({"source": "AI", "synced": True, "ai": "heard", "lines": [dict(l) for l in BASE["lines"]]}, tr)
check("AI 聽出來的歌詞不對齊", st.tap(ai, tr, 10) is None)

# 9. 翻譯：對齊後翻譯還在
st = SA.SongAlign(os.path.join(tmp, "h.json"))
lyr, _ = fresh(st, BASE, tr)
for l in lyr["lines"]:
    l["tr"] = "翻"
press(st, lyr, tr, sung[3]["t"] + 2)
check("對齊後翻譯還在", all(l.get("tr") == "翻" for l in lyr["lines"]))

# 9b. 點錯很遠的句子 (差 30 秒以上)：不改
st = SA.SongAlign(os.path.join(tmp, "far.json"))
lyr, _ = fresh(st, BASE, tr)
r = st.tap(lyr, tr, sung[30]["t"], index=lyr["lines"].index(next(l for l in lyr["lines"] if l["text"])))
check("點到差 30 秒以上的句子：當成點錯、不改", r and r[1] is None and lyr["align"]["b"] == 0)

# 10. 隨機壓力：各種偏移、速度、手抖，按 3 次 (分散在前中後)
worst = 0
for trial in range(300):
    off = random.uniform(-10, 10)
    k = random.choice([1.0, 1.0, 1.0, random.uniform(0.94, 1.06)])
    f = lambda t: t * k + off
    st = SA.SongAlign(os.path.join(tmp, f"r{trial}.json"))
    lyr, _ = fresh(st, BASE, tr)
    idxs = [i for i, l in enumerate(lyr["lines"]) if l["text"]]
    for j in (2, 18, 36):   # 指定句子 (在多行畫面點那一句 / 第一次按)
        press(st, lyr, tr, f(sung[j]["t"]), late=0.15 + random.uniform(-0.2, 0.2), index=idxs[j])
    worst = max(worst, err(lyr, f))
check("300 種隨機情況 (偏移 ±10 秒、改速 ±6%、手抖)：按 3 次後", worst < 0.4, f"最大誤差 {worst:.3f}s")

print(f"\n{'全部通過' if not fails else '失敗: ' + ', '.join(fails)}")
sys.exit(1 if fails else 0)
