"""錯誤記錄與診斷檔。

- app.log：每一行加時間；上一次的留成 app.prev.log (程式當掉重開也看得到當掉前發生什麼)，超過 4 MB 就換新的一份。
- 沒接住的錯誤 (主執行緒、其他執行緒、asyncio) 連同完整的錯誤位置寫進 app.log。
- 程式整個當掉 (Python 底層 / DLL) 時 faulthandler 會把位置寫進 crash.log。
- 「上次沒有正常結束」：啟動時留一個記號，正常結束時刪掉；下次開的時候還在就代表當掉或被強制關掉。
- 匯出診斷檔：把上面這些 + 設定 (金鑰、權杖、ID 都拿掉) + 電腦環境打包成一個 zip 放到桌面。
  不會自動上傳，使用者自己決定要不要傳給開發者。"""
import faulthandler
import json
import os
import platform
import re
import sys
import threading
import time
import traceback
import zipfile
from datetime import datetime

MAX_LOG = 4 * 1024 * 1024
_crash_file = None
state = {"dir": None, "last_unclean": False, "flag_left": False, "errors": 0, "second": False}
_mutex = None


def _another_instance(data_dir):
    """同一個資料夾已經有一個 Hummi 在跑 (使用者又點了一次圖示)：這個馬上會結束，不能動到正在用的記錄檔。"""
    global _mutex
    try:
        import ctypes
        import hashlib
        k = ctypes.windll.kernel32
        k.CreateMutexW.restype = ctypes.c_void_p
        name = "Local\\Hummi-" + hashlib.sha1(os.path.abspath(data_dir).lower().encode()).hexdigest()[:16]
        _mutex = k.CreateMutexW(None, False, name)
        return k.GetLastError() == 183  # ERROR_ALREADY_EXISTS
    except Exception:
        return False


class _Log:
    """取代 sys.stdout / sys.stderr：每行前面加時間，太大就換一份。"""

    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.f = open(path, "w", encoding="utf-8", buffering=1)
        self.bol = True
        self.encoding = "utf-8"

    def write(self, s):
        if not s:
            return 0
        with self.lock:
            try:
                out = []
                for part in s.splitlines(keepends=True):
                    if self.bol:
                        out.append(time.strftime("%H:%M:%S "))
                    out.append(part)
                    self.bol = part.endswith("\n")
                self.f.write("".join(out))
                if self.f.tell() > MAX_LOG:
                    self.f.close()
                    old = self.path + ".1"
                    try:
                        os.replace(self.path, old)
                    except OSError:
                        pass
                    self.f = open(self.path, "w", encoding="utf-8", buffering=1)
            except Exception:
                pass
        return len(s)

    def flush(self):
        try:
            self.f.flush()
        except Exception:
            pass

    def isatty(self):
        return False

    def reconfigure(self, **_):
        pass

    def fileno(self):
        return self.f.fileno()


def _report(kind, exc_type, exc, tb):
    state["errors"] += 1
    try:
        print(f"[錯誤] {kind}:\n" + "".join(traceback.format_exception(exc_type, exc, tb)).rstrip(), flush=True)
    except Exception:
        pass


def setup(data_dir, to_file):
    """程式一開始就叫。to_file=False 時 (有主控台) 只裝錯誤攔截，不改輸出。"""
    global _crash_file
    state["dir"] = data_dir
    log = os.path.join(data_dir, "app.log")
    if _another_instance(data_dir):
        state["second"] = True
        if to_file:
            sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
        return
    # 上一次當掉的證據 (要在換檔之前看)：底層當掉的記錄、或記錄裡有沒接住的錯誤
    crashed = False
    try:
        cp = os.path.join(data_dir, "crash.log")
        # crash.log 有東西不一定是當掉：.NET (視窗元件) 平常就會丟出再自己接住「記憶體存取錯誤」，
        # faulthandler 在 Windows 上也會記下來。只有它是在程式停下來那一刻寫的 (跟 app.log 最後一行差不到 3 秒) 才算。
        if os.path.exists(cp) and os.path.getsize(cp) > 0 and os.path.exists(log):
            crashed = abs(os.path.getmtime(log) - os.path.getmtime(cp)) < 3
        if not crashed and os.path.exists(log):
            with open(log, encoding="utf-8", errors="replace") as f:
                f.seek(max(0, os.path.getsize(log) - 200_000))
                crashed = "[錯誤] 主程式" in f.read()  # 主程式沒接住的錯誤會讓程式結束；其他執行緒的錯誤不會
    except OSError:
        pass
    if to_file:
        for a, b in [(log + ".1", None), (log, os.path.join(data_dir, "app.prev.log"))]:
            try:
                if b:
                    os.replace(a, b)
                else:
                    os.remove(a)
            except OSError:
                pass
        sys.stdout = sys.stderr = _Log(log)
    # 上次有沒有正常結束
    mark = os.path.join(data_dir, "running.flag")
    state["flag_left"] = os.path.exists(mark)  # 沒正常結束 (也可能只是關機時被 Windows 關掉)
    state["last_unclean"] = state["flag_left"] and crashed  # 確定是當掉才提醒使用者
    try:
        with open(mark, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
    except OSError:
        pass
    # 底層當掉：寫 crash.log (上一份留成 crash.prev.log)
    try:
        cp = os.path.join(data_dir, "crash.log")
        if os.path.exists(cp) and os.path.getsize(cp) > 0:
            os.replace(cp, os.path.join(data_dir, "crash.prev.log"))
        _crash_file = open(cp, "w", encoding="utf-8")
        faulthandler.enable(_crash_file, all_threads=True)
    except Exception:
        pass
    sys.excepthook = lambda t, e, tb: _report("主程式", t, e, tb)
    threading.excepthook = lambda a: _report(f"執行緒 {a.thread.name if a.thread else '?'}", a.exc_type, a.exc_value, a.exc_traceback)
    if state["flag_left"]:
        print("[診斷] 上次 Hummi 沒有正常結束" + (" (有錯誤記錄，可能當掉了)" if crashed else " (可能是關機時被關掉)"), flush=True)


def asyncio_handler(loop, ctx):
    """asyncio 背景工作沒接住的錯誤。"""
    exc = ctx.get("exception")
    msg = ctx.get("message", "")
    if exc is not None:
        if type(exc).__name__ in ("ConnectionResetError", "ClientConnectionResetError", "CancelledError"):
            return  # 網頁關掉時的連線中斷：不是錯誤
        _report(f"背景工作 ({msg})", type(exc), exc, exc.__traceback__)
    else:
        print("[asyncio]", msg, flush=True)


def clean_exit():
    """正常結束時叫：刪掉「執行中」的記號。"""
    if state["second"]:
        return
    try:
        os.remove(os.path.join(state["dir"], "running.flag"))
    except Exception:
        pass


SECRET_KEYS = re.compile(r"(^|_)(token|key|secret|password|admin|email|id|cookie)$", re.I)


def _redact(o):
    if isinstance(o, dict):
        return {k: ("<已移除>" if SECRET_KEYS.search(str(k)) and v not in ("", None, False, True) else _redact(v))
                for k, v in o.items()}
    if isinstance(o, list):
        return [_redact(x) for x in o]
    return o


_LOG_SECRETS = re.compile(r"(?i)(token|key|secret|password)([=:\s\"']+)[A-Za-z0-9_\-\.]{8,}")
_OAUTH = re.compile(r"(?i)oauth:[A-Za-z0-9]{6,}")


def _clean_log(text):
    text = _LOG_SECRETS.sub(lambda m: m.group(1) + m.group(2) + "<已移除>", text)
    text = _OAUTH.sub("oauth:<已移除>", text)
    home = os.path.expanduser("~")
    return text.replace(home, "%USERPROFILE%") if home and len(home) > 3 else text


def export(config, version, extra=None):
    """做一個診斷檔 zip 放到桌面 (沒有桌面就放資料夾裡)，回傳路徑。"""
    d = state["dir"]
    desk = os.path.join(os.path.expanduser("~"), "Desktop")
    out_dir = desk if os.path.isdir(desk) else d
    path = os.path.join(out_dir, f"Hummi-診斷檔-{datetime.now():%Y%m%d-%H%M}.zip")
    info = {
        "hummi": version,
        "windows": platform.platform(),
        "python": sys.version.split()[0],
        "frozen": bool(getattr(sys, "frozen", False)),
        "time": datetime.now().isoformat(timespec="seconds"),
        "last_exit_not_clean": state["flag_left"],
        "last_exit_crashed": state["last_unclean"],
        "errors_this_run": state["errors"],
        **(extra or {}),
    }
    sys.stdout.flush()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("說明.txt", "這是 Hummi 的診斷檔，給開發者找問題用。\n"
                   "裡面有：程式記錄 (含最近播放的歌名)、設定 (金鑰、權杖、ID 都已移除)、電腦的 Windows 版本。\n"
                   "沒有歌詞、聲音、帳號密碼。不會自動上傳，要不要傳給開發者由你決定。\n")
        z.writestr("system.json", json.dumps(info, ensure_ascii=False, indent=2, default=str))
        z.writestr("config.json", json.dumps(_redact(config), ensure_ascii=False, indent=2, default=str))
        for name in ("app.log", "app.log.1", "app.prev.log", "crash.log", "crash.prev.log"):
            p = os.path.join(d, name)
            try:
                if os.path.exists(p) and os.path.getsize(p) > 0:
                    with open(p, encoding="utf-8", errors="replace") as f:
                        z.writestr(name, _clean_log(f.read()[-3_000_000:]))
            except Exception as e:
                z.writestr(name + ".error.txt", repr(e))
    return path
