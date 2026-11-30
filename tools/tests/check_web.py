"""網頁 (web/*.html、*.js) 的 JavaScript 有沒有語法錯誤：一個打錯的括號就會讓整個主視窗空白。
用 node --check 檢查每一段 <script>。  python tools/tests/check_web.py"""
import glob, os, re, subprocess, sys, tempfile
sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
bad = 0
files = sorted(glob.glob(os.path.join(ROOT, "web", "*.html")) + glob.glob(os.path.join(ROOT, "web", "*.js")))
with tempfile.TemporaryDirectory() as tmp:
    for f in files:
        src = open(f, encoding="utf-8").read()
        if f.endswith(".js"):
            blocks = [src]
        else:  # 只看寫在頁面裡的 <script> (不是 src= 外部檔、不是 JSON)
            blocks = [m.group(2) for m in re.finditer(r"<script(\s[^>]*)?>(.*?)</script>", src, re.S)
                      if not re.search(r"\bsrc=|type=\"(application/json|importmap)\"", m.group(1) or "")]
        for i, js in enumerate(blocks):
            mod = "type=\"module\"" in src or "import " in js[:200]
            p = os.path.join(tmp, f"{os.path.basename(f)}.{i}.{'mjs' if mod else 'js'}")
            open(p, "w", encoding="utf-8").write(js)
            r = subprocess.run(["node", "--check", p], capture_output=True, text=True, encoding="utf-8")
            ok = r.returncode == 0
            bad += not ok
            print(("OK  " if ok else "BAD ") + f"{os.path.basename(f)} script {i + 1}/{len(blocks)}")
            if not ok:
                print(r.stderr.strip()[:800])
print("\n全部通過" if not bad else f"\n{bad} 段有語法錯誤")
sys.exit(1 if bad else 0)
