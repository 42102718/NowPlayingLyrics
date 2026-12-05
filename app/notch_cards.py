"""膠囊展開後可以翻的頁 (卡片)：月曆、今天聽了什麼、天氣、電腦狀態、直播資訊。
每個 draw_* 畫在展開的畫布上 (寬 EXP_W、內容高 EXP_H，單位用 n.d() 換算)，可以點的地方寫進 hit。"""
import datetime as dt
import os
import time

from PIL import ImageFont

import cards as C

WEEK = "一二三四五六日"
RED_DAY = (255, 120, 110)
BLUE = (110, 180, 255)

# (key, 名稱)；main 是原本的播放頁
CARDS = [("main", "播放"), ("calendar", "月曆"), ("today", "今天聽了"), ("weather", "天氣"), ("system", "電腦"), ("stream", "直播")]
DEFAULT_ON = {"calendar": True, "today": True, "weather": True, "system": False, "stream": True}
STREAM_LABEL = {"sing": "唱歌台", "chat": "聊天台", "draw": "畫畫台", "game": "遊戲台"}

_emoji = {}


def emoji_font(size):
    if size not in _emoji:
        p = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "seguiemj.ttf")
        _emoji[size] = ImageFont.truetype(p, size) if os.path.exists(p) else None
    return _emoji[size]


def draw_emoji(dr, xy, ch, size, anchor="mm"):
    f = emoji_font(size)
    if f is None:
        return
    try:
        dr.text(xy, ch, font=f, anchor=anchor, embedded_color=True)
    except Exception:
        dr.text(xy, ch, font=f, anchor=anchor, fill=(255, 255, 255, 230))


def enabled(config):
    on = {**DEFAULT_ON, **(config.get("notch_cards") or {})}
    out = ["main"]
    for k, _ in CARDS[1:]:
        if not on.get(k):
            continue
        if k == "stream" and (config.get("stream") or {}).get("mode", "off") == "off":
            continue  # 直播頁只在開台時出現
        out.append(k)
    return out


def sig(n, card, now):
    """這頁的內容變了沒 (膠囊沒在動時，靠這個決定要不要重畫)。"""
    if card == "calendar":
        return (dt.date.today(), n.cal_month, n.cal_sel)
    if card == "today":
        st = n.runtime.get("stats")
        return int(now // 20) if st else 0
    if card == "weather":
        w = n.runtime.get("weather")
        return (w.at, w.busy, w.cwa_at) if w else 0
    if card in ("system", "stream"):
        return int(time.time())
    return 0


def want(n, card):
    """翻到這頁時：需要背景資料的先開始準備。"""
    if card == "weather" and n.runtime.get("weather"):
        n.runtime["weather"].want()
    if card == "system" and n.runtime.get("system"):
        n.runtime["system"].want()


def draw(n, card, layer, dr, w, h, hit, now, t):
    want(n, card)
    {"calendar": draw_calendar, "today": draw_today, "weather": draw_weather,
     "system": draw_system, "stream": draw_stream}[card](n, layer, dr, w, h, hit, now, t)


def _title(n, dr, x, y, text, color=(255, 255, 255, 150)):
    from notch import ui_font
    dr.text((x, y), text, font=ui_font(text, n.d(12), 600), fill=color, anchor="lm")


# ───────────────────────── 月曆 ─────────────────────────
def draw_calendar(n, layer, dr, w, h, hit, now, t):
    from notch import fit, ui_font
    d = n.d
    pad = d(20)
    today = dt.date.today()
    sel = n.cal_sel or today
    ac = n.accent(t) if t else (185, 166, 255)
    # 左邊：選到的那天
    num = str(sel.day)
    nf = ui_font(num, d(46), 700)
    dr.text((pad, d(46)), num, font=nf, fill=(255, 255, 255, 250), anchor="lm")
    nx = pad + nf.getlength(num) + d(10)
    mt = f"{sel.month} 月"
    dr.text((nx, d(35)), mt, font=ui_font(mt, d(14), 600), fill=(255, 255, 255, 235), anchor="lm")
    wk = ("今天 · " if sel == today else "") + "星期" + "一二三四五六日"[sel.weekday()]
    dr.text((nx, d(57)), wk, font=ui_font(wk, d(12), 500), fill=(255, 255, 255, 150), anchor="lm")
    lt = C.lunar_text(sel)
    if lt:
        dr.text((pad, d(90)), lt, font=ui_font(lt, d(13), 500), fill=(255, 255, 255, 185), anchor="lm")
    hol = C.holiday(sel)
    if hol:
        ht = hol[0] + (" · 放假" if hol[1] else "")
        dr.text((pad, d(112)), ht, font=ui_font(ht, d(13), 700), fill=(RED_DAY if hol[1] else ac) + (255,), anchor="lm")
    nh = C.next_holiday(sel)
    if nh:
        days = (nh[0] - today).days
        when = "明天" if days == 1 else (f"{days} 天後" if days > 1 else "")
        _title(n, dr, pad, d(144), "下一個假日")
        line = f"{nh[0].month}/{nh[0].day} {nh[1]}" + (f" · {when}" if when else "")
        f, line = fit(line, d(13), d(178), 600)
        dr.text((pad, d(165)), line, font=f, fill=(255, 255, 255, 230), anchor="lm")
    # 右邊：整個月
    y0, m0 = n.cal_month or (today.year, today.month)
    gx0, gx1 = pad + d(196), w - pad
    head = f"{y0} 年 {m0} 月"
    dr.text((gx0, d(22)), head, font=ui_font(head, d(13), 700), fill=(255, 255, 255, 240), anchor="lm")
    ax = gx1 - d(8)
    for name, ch, x in (("cal_next", "›", ax), ("cal_prev", "‹", ax - d(30))):
        dr.text((x, d(21)), ch, font=ui_font(ch, d(20), 600), fill=(255, 255, 255, 200), anchor="mm")
        hit[name] = (x - d(14), d(6), x + d(14), d(36))
    if (y0, m0) != (today.year, today.month) or n.cal_sel:
        tx = ax - d(62)
        lab = "今天"
        tf = ui_font(lab, d(11), 600)
        tw = tf.getlength(lab) + d(14)
        dr.rounded_rectangle((tx - tw / 2, d(13), tx + tw / 2, d(31)), radius=d(9), fill=(255, 255, 255, 30))
        dr.text((tx, d(22)), lab, font=tf, fill=(255, 255, 255, 230), anchor="mm")
        hit["cal_today"] = (tx - tw / 2 - d(4), d(8), tx + tw / 2 + d(4), d(36))
    grid = C.month_grid(y0, m0)
    cw = (gx1 - gx0) / 7
    for i, wd in enumerate("日一二三四五六"):
        col = RED_DAY + (170,) if i == 0 else (255, 255, 255, 120)
        dr.text((gx0 + cw * (i + 0.5), d(46)), wd, font=ui_font(wd, d(10), 600), fill=col, anchor="mm")
    top, bottom = d(60), d(184)
    rh = (bottom - top) / len(grid)
    for r, week in enumerate(grid):
        for c, day in enumerate(week):
            if day is None:
                continue
            cx, cy = gx0 + cw * (c + 0.5), top + rh * (r + 0.5)
            hol = C.holiday(day)
            rad = min(cw, rh) * 0.46
            if day == today:
                dr.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=ac + (255,))
                col = (20, 20, 30, 255)
            else:
                if day == n.cal_sel:
                    dr.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), outline=(255, 255, 255, 170), width=max(1, d(1.2)))
                col = RED_DAY + (255,) if (hol and hol[1]) or c == 0 else \
                    (255, 255, 255, 150) if c == 6 else (255, 255, 255, 225)
            s = str(day.day)
            dr.text((cx, cy), s, font=ui_font(s, d(11), 700 if day == today else 600), fill=col, anchor="mm")
            if hol and not hol[1] and day != today:  # 不放假的節日：下面一個小點
                dr.ellipse((cx - d(1.5), cy + rad - d(3), cx + d(1.5), cy + rad), fill=ac + (220,))
            hit["day:" + day.isoformat()] = (cx - cw / 2, cy - rh / 2, cx + cw / 2, cy + rh / 2)


def calendar_click(n, name):
    today = dt.date.today()
    y, m = n.cal_month or (today.year, today.month)
    if name in ("cal_prev", "cal_next"):
        m += -1 if name == "cal_prev" else 1
        if m < 1:
            y, m = y - 1, 12
        elif m > 12:
            y, m = y + 1, 1
        n.cal_month = (y, m)
        return True
    if name == "cal_today":
        n.cal_month, n.cal_sel = None, None
        return True
    if name.startswith("day:"):
        dd = dt.date.fromisoformat(name[4:])
        n.cal_sel = None if dd == today else dd
        return True
    return False


# ───────────────────────── 今天聽了什麼 ─────────────────────────
def draw_today(n, layer, dr, w, h, hit, now, t):
    from notch import fit, ui_font
    d = n.d
    pad = d(20)
    st = n.runtime.get("stats")
    s = st.summary() if st else None
    ac = n.accent(t) if t else (185, 166, 255)
    if not s or (s["sec"] < 30 and not any(v for _, v in s["week"])):
        msg = "今天還沒聽歌"
        dr.text((w / 2, d(80)), msg, font=ui_font(msg, d(15), 600), fill=(255, 255, 255, 210), anchor="mm")
        sub = "播歌的時候，這裡會記下今天聽了幾首、多久 (只存在這台電腦)"
        f, sub = fit(sub, d(12), w - 2 * pad, 400)
        dr.text((w / 2, d(108)), sub, font=f, fill=(255, 255, 255, 120), anchor="mm")
        return
    _title(n, dr, pad, d(22), "今天聽了")
    num = str(s["plays"])
    nf = ui_font(num, d(40), 700)
    dr.text((pad, d(56)), num, font=nf, fill=(255, 255, 255, 250), anchor="lm")
    unit = "首"
    dr.text((pad + nf.getlength(num) + d(6), d(63)), unit, font=ui_font(unit, d(14), 600), fill=(255, 255, 255, 200), anchor="lm")
    dur = C.fmt_dur(s["sec"])
    dr.text((pad + nf.getlength(num) + d(30), d(63)), dur, font=ui_font(dur, d(14), 600), fill=ac + (255,), anchor="lm")
    # 最常聽的歌手
    arts = s["artists"]
    if arts:
        top = arts[0][1] or 1
        y = d(98)
        colw = d(212)
        for name, sec in arts:
            f, nm = fit(name, d(12), d(96), 600)
            dr.text((pad, y), nm, font=f, fill=(255, 255, 255, 225), anchor="lm")
            bx0 = pad + d(104)
            bx1 = bx0 + (colw - d(104) - d(46)) * max(0.04, sec / top)
            dr.rounded_rectangle((bx0, y - d(3), bx1, y + d(3)), radius=d(3), fill=ac + (200,))
            m = f"{round(sec / 60)} 分"
            dr.text((pad + colw, y), m, font=ui_font(m, d(11), 500), fill=(255, 255, 255, 140), anchor="rm")
            y += d(22)
    if s["top_song"] and s["top_song"][2] > 1:
        ts = f"重複最多：{s['top_song'][0]} ({s['top_song'][2]} 次)"
        f, ts = fit(ts, d(11), d(212), 500)
        dr.text((pad, d(172)), ts, font=f, fill=(255, 255, 255, 130), anchor="lm")
    # 右邊：最近 7 天
    x0, x1 = pad + d(236), w - pad
    _title(n, dr, x0, d(22), "最近 7 天")
    week = s["week"]
    mx = max(v for _, v in week) or 1
    bw = (x1 - x0) / 7
    base, topy = d(152), d(52)
    for i, (day, v) in enumerate(week):
        cx = x0 + bw * (i + 0.5)
        bh = max(d(3), (base - topy) * v / mx)
        col = ac + (255,) if i == 6 else (255, 255, 255, 70)
        dr.rounded_rectangle((cx - bw * 0.28, base - bh, cx + bw * 0.28, base), radius=d(3), fill=col)
        lab = "今" if i == 6 else WEEK[day.weekday()]
        dr.text((cx, d(168)), lab, font=ui_font(lab, d(10), 600), fill=(255, 255, 255, 200 if i == 6 else 120), anchor="mm")
    hi = max(range(7), key=lambda i: week[i][1])
    if week[hi][1] >= 60:
        v = week[hi][1] / 3600
        lab = f"{v:.1f} 小時" if v >= 1 else f"{round(week[hi][1] / 60)} 分"
        cx = x0 + bw * (hi + 0.5)
        by = base - (base - topy) * week[hi][1] / mx
        dr.text((cx, by - d(8)), lab, font=ui_font(lab, d(9), 600), fill=(255, 255, 255, 170), anchor="mm")


# ───────────────────────── 天氣 ─────────────────────────
def current(wx, cfg):
    """現在的天氣：有氣象署的實測就用實測的溫度和天氣描述，圖示跟著描述。"""
    data = wx.data
    name, icon = C.wmo(data["code"], data["day"])
    cwa = wx.cwa if wx.cwa and wx.cwa.get("name") == cfg.get("name") else None
    obs = (cwa or {}).get("obs") or {}
    today = ((cwa or {}).get("today") or [None])[0]
    if obs.get("weather"):
        name = obs["weather"]
    elif today and today.get("wx"):
        name = today["wx"]
    return {"cwa": cwa, "obs": obs, "today": today, "name": name,
            "icon": C.wx_icon(name, data["day"]) or icon,
            "temp": obs.get("temp") if obs.get("temp") is not None else data["temp"]}


def now_weather(n):
    """膠囊常駐的天氣：(圖示, "18°", 城市)。還沒設定城市、還沒抓到時是 None；資料太舊會在背景更新。"""
    cfg = n.config.get("weather") or {}
    wx = n.runtime.get("weather")
    if not cfg.get("lat") or wx is None:
        return None
    wx.want()
    if not wx.data or wx.data.get("name") != cfg.get("name"):
        return None
    cur = current(wx, cfg)
    return cur["icon"], f"{round(cur['temp'])}°", cfg.get("name") or ""


def draw_weather(n, layer, dr, w, h, hit, now, t):
    from notch import fit, ui_font
    d = n.d
    pad = d(20)
    cfg = n.config.get("weather") or {}
    wx = n.runtime.get("weather")
    if not cfg.get("lat"):
        msg = "還沒設定城市"
        dr.text((w / 2, d(66)), msg, font=ui_font(msg, d(15), 600), fill=(255, 255, 255, 220), anchor="mm")
        sub = "在 Hummi 設定 → 膠囊 填你住的城市，這裡就會顯示天氣"
        f, sub = fit(sub, d(12), w - 2 * pad, 400)
        dr.text((w / 2, d(92)), sub, font=f, fill=(255, 255, 255, 130), anchor="mm")
        lab = "打開設定"
        lf = ui_font(lab, d(12), 700)
        bw = lf.getlength(lab) + d(28)
        bx, by = w / 2 - bw / 2, d(116)
        dr.rounded_rectangle((bx, by, bx + bw, by + d(28)), radius=d(14), fill=(255, 255, 255, 40))
        dr.text((w / 2, by + d(14)), lab, font=lf, fill=(255, 255, 255, 240), anchor="mm")
        hit["weather_setup"] = (bx, by, bx + bw, by + d(28))
        return
    data = wx.data if wx else None
    if not data or data.get("name") != cfg.get("name"):
        msg = (wx.error if wx and wx.error else "") or "讀取天氣中…"
        dr.text((w / 2, d(90)), msg, font=ui_font(msg, d(13), 500), fill=(255, 255, 255, 150), anchor="mm")
        return
    cur = current(wx, cfg)
    cwa, obs, today, name, icon, cur_t = cur["cwa"], cur["obs"], cur["today"], cur["name"], cur["icon"], cur["temp"]
    alerts = (cwa or {}).get("alerts") or []
    draw_emoji(dr, (pad + d(30), d(56)), icon, d(48))
    temp = f"{round(cur_t)}°"
    tf = ui_font(temp, d(40), 700)
    dr.text((pad + d(70), d(56)), temp, font=tf, fill=(255, 255, 255, 250), anchor="lm")
    if obs.get("humidity") is not None:  # 氣象站實測：顯示濕度 (體感是 Open-Meteo 模型算的，跟實測對不起來)
        line = f"{name} · 濕度 {round(obs['humidity'])}%"
    else:
        line = f"{name} · 體感 {round(data['feel'])}°"
    f, line = fit(line, d(13), d(200), 600)
    dr.text((pad, d(104)), line, font=f, fill=(255, 255, 255, 225), anchor="lm")
    if today and today.get("min") is not None and today.get("max") is not None:
        line = f"今天 {round(today['min'])}° – {round(today['max'])}°" + (f" · 降雨 {round(today['pop'])}%" if today.get("pop") is not None else "")
    else:
        line = f"今天 {round(data['min'])}° – {round(data['max'])}°"
        if data.get("rain") is not None:
            line += f" · 降雨 {data['rain']}%"
    dr.text((pad, d(126)), line, font=ui_font(line, d(12), 500), fill=(255, 255, 255, 160), anchor="lm")
    if alerts:  # 天氣特報：紅色一行
        al = "、".join(f"{a['phenomena']}{a.get('significance') or ''}" for a in alerts[:2])
        f, al = fit(al, d(12), d(205), 700)
        dr.text((pad, d(148)), al, font=f, fill=(255, 120, 110, 255), anchor="lm")
    upd = time.strftime("%H:%M", time.localtime(wx.at)) if wx and wx.at else ""
    if cwa:
        foot = (f"{obs['station']}站 · " if obs.get("station") else cfg.get("name", "") + " · ") + f"氣象署 {upd}"
    else:
        foot = cfg.get("name", "") + (f" · {upd} 更新" if upd else "")
    f, foot = fit(foot, d(11), d(200), 500)
    dr.text((pad, d(170)), foot, font=f, fill=(255, 255, 255, 110), anchor="lm")
    # 右邊：接下來 6 小時
    hours = data.get("hours") or []
    # 接下來幾小時是 Open-Meteo 的模型：有氣象站實測時，照「實測和模型現在差幾度」校正 (差太多就不動)
    bias = obs["temp"] - data["temp"] if obs.get("temp") is not None and abs(obs["temp"] - data["temp"]) <= 8 else 0
    x0, x1 = pad + d(220), w - pad
    _title(n, dr, x0, d(22), "接下來幾小時")
    if hours:
        cw = (x1 - x0) / len(hours)
        for i, hr in enumerate(hours):
            cx = x0 + cw * (i + 0.5)
            lab = f"{hr['h']}時"
            dr.text((cx, d(50)), lab, font=ui_font(lab, d(10), 600), fill=(255, 255, 255, 140), anchor="mm")
            draw_emoji(dr, (cx, d(80)), C.wmo(hr["code"], hr["day"])[1], d(20))
            tt = f"{round(hr['t'] + bias)}°"
            dr.text((cx, d(112)), tt, font=ui_font(tt, d(13), 600), fill=(255, 255, 255, 235), anchor="mm")
            if hr.get("p") is not None and hr["p"] >= 10:
                pp = f"{hr['p']}%"
                dr.text((cx, d(134)), pp, font=ui_font(pp, d(10), 600), fill=BLUE + (230,), anchor="mm")


# ───────────────────────── 電腦狀態 ─────────────────────────
def draw_system(n, layer, dr, w, h, hit, now, t):
    from notch import ui_font
    d = n.d
    pad = d(20)
    sy = n.runtime.get("system")
    if sy is None or not sy.ok:
        msg = "這台電腦讀不到系統資訊"
        dr.text((w / 2, d(90)), msg, font=ui_font(msg, d(13), 500), fill=(255, 255, 255, 150), anchor="mm")
        return
    ac = n.accent(t) if t else (185, 166, 255)
    cpu = sy.cpu[-1] if sy.cpu else None
    _title(n, dr, pad, d(22), "CPU")
    v = f"{cpu:.0f}%" if cpu is not None else "—"
    dr.text((pad, d(52)), v, font=ui_font(v, d(30), 700), fill=(255, 255, 255, 250), anchor="lm")
    # 最近 60 秒的折線
    gx0, gx1, gy0, gy1 = pad, pad + d(200), d(78), d(140)
    dr.rounded_rectangle((gx0, gy0, gx1, gy1), radius=d(8), fill=(255, 255, 255, 10))
    gm = (gy0 + gy1) / 2  # 50% 的淡淡參考線：低使用率時也看得出圖在哪
    dr.line([(gx0 + d(8), gm), (gx1 - d(8), gm)], fill=(255, 255, 255, 22), width=1)
    pts = sy.cpu[-60:]
    if len(pts) >= 2:
        step = (gx1 - gx0) / 59
        xs = [gx1 - step * (len(pts) - 1 - i) for i in range(len(pts))]
        ys = [gy1 - d(4) - (gy1 - gy0 - d(8)) * min(100, p) / 100 for p in pts]
        x = gx0 + d(6)  # 剛開始量、還不滿 60 秒：前面沒資料的地方畫一條虛線接過去，不要空一大塊
        while x < xs[0] - d(2):
            dr.line([(x, ys[0]), (min(x + d(4), xs[0]), ys[0])], fill=ac + (110,), width=max(1, d(1.2)))
            x += d(8)
        dr.polygon([(xs[0], gy1)] + list(zip(xs, ys)) + [(xs[-1], gy1)], fill=ac + (50,))
        dr.line(list(zip(xs, ys)), fill=ac + (255,), width=max(2, d(1.6)), joint="curve")
    else:
        dr.text(((gx0 + gx1) / 2, (gy0 + gy1) / 2), "量測中…", font=ui_font("量", d(11), 500), fill=(255, 255, 255, 110), anchor="mm")
    if sy.boot:
        up = time.time() - sy.boot
        dd, hh = int(up // 86400), int(up % 86400 // 3600)
        txt = f"已開機 {dd} 天 {hh} 小時" if dd else f"已開機 {hh} 小時 {int(up % 3600 // 60)} 分"
        dr.text((pad, d(166)), txt, font=ui_font(txt, d(11), 500), fill=(255, 255, 255, 120), anchor="lm")
    # 右邊：記憶體、網路
    x0, x1 = pad + d(236), w - pad
    _title(n, dr, x0, d(22), "記憶體")
    if sy.mem:
        used, total = sy.mem
        mt = f"{used / 2 ** 30:.1f} / {total / 2 ** 30:.0f} GB"
        dr.text((x0, d(46)), mt, font=ui_font(mt, d(14), 600), fill=(255, 255, 255, 235), anchor="lm")
        frac = used / max(1, total)
        dr.rounded_rectangle((x0, d(62), x1, d(68)), radius=d(3), fill=(255, 255, 255, 40))
        col = (255, 105, 97) if frac > 0.9 else (255, 176, 32) if frac > 0.75 else ac
        dr.rounded_rectangle((x0, d(62), x0 + max(d(6), (x1 - x0) * frac), d(68)), radius=d(3), fill=col + (255,))
    _title(n, dr, x0, d(96), "網路")
    down, upl = sy.net
    for i, (arrow, val) in enumerate((("↓", down), ("↑", upl))):
        y = d(120 + 22 * i)
        dr.text((x0, y), arrow, font=ui_font(arrow, d(13), 700), fill=(BLUE if i == 0 else (255, 176, 32)) + (255,), anchor="lm")
        tx = C.fmt_rate(val)
        dr.text((x0 + d(18), y), tx, font=ui_font(tx, d(13), 600), fill=(255, 255, 255, 230), anchor="lm")


# ───────────────────────── 直播 ─────────────────────────
def draw_stream(n, layer, dr, w, h, hit, now, t):
    from notch import fit, ui_font
    d = n.d
    pad = d(20)
    fn = n.runtime.get("stream_info")
    info = fn() if fn else None
    if not info:
        return
    ac = n.accent(t) if t else (185, 166, 255)
    head = info.get("label") or "直播中"
    dr.text((pad, d(24)), head, font=ui_font(head, d(15), 700), fill=(255, 255, 255, 245), anchor="lm")
    if info.get("since"):
        el = int(time.time() - info["since"])
        tm = f"開台 {el // 3600}:{el % 3600 // 60:02d}:{el % 60:02d}"
        dr.ellipse((w - pad - ui_font(tm, d(12), 600).getlength(tm) - d(16), d(20), w - pad - ui_font(tm, d(12), 600).getlength(tm) - d(8), d(28)),
                   fill=(255, 69, 58, 255))
        dr.text((w - pad, d(24)), tm, font=ui_font(tm, d(12), 600), fill=(255, 255, 255, 200), anchor="rm")
    blocks = [(str(info.get("done", 0)), "今天唱了" if info.get("sing") else "今天播了"), (str(info.get("pending", 0)), "等待中")]
    bw = (w - 2 * pad - d(12)) / 2
    for i, (num, lab) in enumerate(blocks):
        x = pad + i * (bw + d(12))
        dr.rounded_rectangle((x, d(42), x + bw, d(98)), radius=d(12), fill=(255, 255, 255, 14))
        dr.text((x + d(14), d(70)), num, font=ui_font(num, d(28), 700), fill=(ac if i == 0 else (255, 255, 255)) + (255,), anchor="lm")
        dr.text((x + bw - d(14), d(70)), lab, font=ui_font(lab, d(12), 600), fill=(255, 255, 255, 150), anchor="rm")
    nxt = info.get("next")
    if nxt:
        _title(n, dr, pad, d(118), "下一首")
        line = nxt["query"] + (f"　({nxt['user']} 點的)" if nxt.get("user") else "")
        f, line = fit(line, d(14), w - 2 * pad, 600)
        dr.text((pad, d(140)), line, font=f, fill=(255, 255, 255, 240), anchor="lm")
    elif not info.get("open"):
        msg = "沒有開放點歌" if info.get("mode") != "game" else "遊戲台不開放點歌"
        dr.text((pad, d(128)), msg, font=ui_font(msg, d(13), 500), fill=(255, 255, 255, 140), anchor="lm")
    else:
        msg = "還沒有人點歌"
        dr.text((pad, d(128)), msg, font=ui_font(msg, d(13), 500), fill=(255, 255, 255, 140), anchor="lm")
    if info.get("chat"):
        f, ct = fit("聊天室：" + info["chat"], d(11), w - 2 * pad, 500)
        dr.text((pad, d(170)), ct, font=f, fill=(255, 255, 255, 110), anchor="lm")
