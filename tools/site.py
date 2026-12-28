"""介紹網站 (site/)。唱盤直接用程式裡的 web/deck、web/vendor，不另外放一份。
  python tools/site.py          在這台電腦上預覽 http://127.0.0.1:8790
  python tools/site.py build    把要放上網的檔案集合到 site-dist/"""
import functools, http.server, os, shutil, sys
ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SHARED = ("deck", "vendor")

class H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()
    def translate_path(self, path):
        top = path.split("?")[0].strip("/").split("/")[0]
        self.directory = os.path.join(ROOT, "web" if top in SHARED else "site")
        return super().translate_path(path)

class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 256   # 一次要一百多格鏡頭，預設的 5 會擋掉連線
    daemon_threads = True

def build():
    out = os.path.join(ROOT, "site-dist")
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(os.path.join(ROOT, "site"), out)
    for d in SHARED:
        shutil.copytree(os.path.join(ROOT, "web", d), os.path.join(out, d))
    n = [os.path.join(r, f) for r, _, fs in os.walk(out) for f in fs]
    print(f"{len(n)} 個檔案，{sum(map(os.path.getsize, n)) / 1e6:.1f} MB → {out}")

if __name__ == "__main__":
    if sys.argv[1:] == ["build"]:
        build()
    else:
        Server(("127.0.0.1", 8790), H).serve_forever()
